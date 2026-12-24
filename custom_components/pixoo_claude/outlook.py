"""The weather now, and the days and nights that come next."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Any

from homeassistant.components.weather.const import (
    ATTR_CONDITION_CLEAR_NIGHT,
    ATTR_WEATHER_TEMPERATURE,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_ENTITY_ID, CONF_TEMPERATURE_ENTITY
from .daylight import Daylight
from .forecast import (
    DAILY,
    HOUR,
    HOURLY,
    KINDS,
    NIGHT_ENDS,
    TWICE_DAILY,
    Forecast,
    ForecastReader,
    Piece,
    until_next_hour,
)
from .pixelkit.model import Ahead, Sky, WeatherPage
from .sources import Memory, temperature_of, to_number, usable

DAY_BEGINS, DAY_ENDS = 6, 18
"""As in forecasts for day and night. From the evening on, today's high is history."""
MOST = 3
MAY_MISS = 3 * HOUR
"""How much of a day or a night hourly forecasts may leave out."""
WET_SHARE = 0.25
"""Rain for this part of a day is what people want to know about it."""


@dataclass(frozen=True, slots=True)
class Span:
    """A day or a night."""

    label: str
    night: bool
    start: datetime
    end: datetime

    def piece_of(self, forecast: Forecast | None) -> Piece | None:
        """Return what a forecast without hours says about the middle of it."""
        middle = self.start + (self.end - self.start) / 2
        for piece in forecast.pieces if forecast else ():
            if piece.start <= middle < piece.end:
                return piece
        return None

    def hours_of(self, forecast: Forecast | None) -> list[Piece]:
        """Return its hours, or nothing when too many are missing."""
        found = [
            piece
            for piece in (forecast.pieces if forecast else ())
            if piece.start < self.end and piece.end > self.start
        ]
        if (
            not found
            or found[0].start > self.start + MAY_MISS
            or found[-1].end < self.end - MAY_MISS
        ):
            return []
        return found


def read_sky(condition: str | None) -> Sky | None:
    """Return the weather for a condition, or None for one that nobody knows."""
    try:
        return Sky((condition or "").strip().casefold())
    except ValueError:
        return None


def _at(day: date, hour: int) -> datetime:
    zone = dt_util.get_default_time_zone()
    return dt_util.as_utc(datetime.combine(day, time(hour), zone))


def coming(moment: datetime) -> Iterator[Span]:
    """Name the days and nights from now on.

    The first is the day or the night it is. After that comes the night, but only
    for today, because two nights side by side could not be told apart.
    """
    local = dt_util.as_local(moment)
    today = local.date()

    def day(ahead: int) -> Span:
        there = today + timedelta(days=ahead)
        label = "today" if ahead == 0 else f"{there:%a}"
        return Span(label, False, _at(there, DAY_BEGINS), _at(there, DAY_ENDS))

    def night(ahead: int) -> Span:
        start = today + timedelta(days=ahead)
        end = _at(start + timedelta(days=1), DAY_BEGINS)
        return Span("night", True, _at(start, DAY_ENDS), end)

    if local.hour < NIGHT_ENDS:
        yield night(-1)
        yield day(0)
    elif local.hour < DAY_ENDS:
        yield day(0)
        yield night(0)
    else:
        yield night(0)
    for ahead in range(1, MOST + 1):
        yield day(ahead)


def _main_sky(pieces: Sequence[Piece], span: Span) -> Sky | None:
    """Return the weather of most hours, or what falls if that is long enough."""
    hours: Counter[Sky] = Counter()
    wet: Counter[Sky] = Counter()
    for piece in pieces:
        if (sky := read_sky(piece.condition)) is None:
            continue
        shared = min(piece.end, span.end) - max(piece.start, span.start)
        minutes = int(shared.total_seconds() // 60)
        if sky is Sky.CLEAR_NIGHT:
            sky = Sky.SUNNY  # the same sky, and drawn with the moon in a night
        hours[sky] += minutes
        if piece.condition in KINDS:
            wet[sky] += minutes
    if not hours:
        return None
    enough = wet.total() >= WET_SHARE * hours.total()
    return (wet if wet and enough else hours).most_common(1)[0][0]


class OutlookSource:
    """Follows the weather of one weather page."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        key: str,
        title: str,
        data: Mapping[str, Any],
        memory: Memory,
        on_update: Callable[[], None],
    ) -> None:
        """Pick up where a previous load left off."""
        self._hass = hass
        self.title = title
        self.entity_id = str(data.get(CONF_ENTITY_ID) or "")
        self._thermometer = str(data.get(CONF_TEMPERATURE_ENTITY) or "")
        self._daylight = Daylight(hass)

        def reader(*kinds: str) -> ForecastReader:
            known: dict[str, Forecast] = memory.keep(
                f"weather:{key}:{kinds[0]}", self.entity_id, dict
            )
            return ForecastReader(
                hass, entry, title, self.entity_id, known, on_update, kinds
            )

        self._hours = reader(HOURLY)
        self._days = reader(TWICE_DAILY, DAILY)

    def entity_ids(self) -> set[str]:
        """Return every entity this page reads."""
        return {name for name in (self.entity_id, self._thermometer) if name}

    def observe(self, now: float) -> None:
        """Read the forecasts in the background when it is time to."""
        self._hours.observe(now)
        self._days.observe(now)

    def page(self, now: float) -> WeatherPage | None:
        """Return the page, or None when nobody knows the weather."""
        moment = dt_util.utcnow()
        hours, days = self._hours.forecast(now), self._days.forecast(now)
        current = next(
            (p for p in hours.pieces if p.start <= moment < p.end)
            if hours
            else iter(()),
            None,
        )
        unit = self._hours.temperature_unit()
        state = self._hours.state()
        condition = state.state.casefold() if state and usable(state) else ""
        if not condition and current:
            condition = current.condition
        temperature = None
        if state is not None:
            temperature = to_number(state.attributes.get(ATTR_WEATHER_TEMPERATURE))
        if temperature is None and current and hours:
            temperature = _convert(current.temperature, hours, unit)
        if not condition and temperature is None and hours is None and days is None:
            return None  # a thermometer alone is no weather
        if (own := temperature_of(self._hass, self._thermometer, unit)) is not None:
            temperature = own
        return WeatherPage(
            self.title,
            sky=read_sky(condition),
            night=condition == ATTR_CONDITION_CLEAR_NIGHT or self._daylight.is_night(),
            temperature=_rounded(temperature),
            ahead=self._ahead(hours, days, moment, unit, temperature),
        )

    def _ahead(
        self,
        hours: Forecast | None,
        days: Forecast | None,
        moment: datetime,
        unit: str,
        measured: float | None,
    ) -> tuple[Ahead, ...]:
        """Describe the next days and nights that a forecast knows about."""
        found: list[Ahead] = []
        for number, span in enumerate(coming(moment)):
            if len(found) == MOST:
                break
            rest = Span(span.label, span.night, max(span.start, moment), span.end)
            part = self._part(rest, hours, days, unit, now=number == 0)
            if part is None:
                continue
            if number == 0 and measured is not None:
                # It is known already that it gets this warm, or this cold.
                part = replace(
                    part,
                    high=None if part.high is None else max(part.high, measured),
                    low=None if part.low is None else min(part.low, measured),
                )
            found.append(part)
        if any(part.night for part in found):
            # The night says how cold it gets. Another row would say it twice.
            found = [part if part.night else replace(part, low=None) for part in found]
        return tuple(
            replace(part, high=_rounded(part.high), low=_rounded(part.low))
            for part in found
        )

    @staticmethod
    def _part(
        span: Span,
        hours: Forecast | None,
        days: Forecast | None,
        unit: str,
        *,
        now: bool,
    ) -> Ahead | None:
        whole = span.piece_of(days)
        if span.night and days and days.kind == DAILY:
            whole = None  # a day says nothing about the night after it
        pieces = span.hours_of(hours)
        known = [p.temperature for p in pieces if p.temperature is not None]
        high = low = None
        if hours and known:
            extreme = min(known) if span.night else max(known)
            high = _convert(extreme, hours, unit)
        if days and whole and whole.temperature is not None:
            high = _convert(whole.temperature, days, unit)
        if span.night:
            high, low = None, high
        elif days and whole:
            low = _convert(whole.low, days, unit)
        of_hours = _main_sky(pieces, span)
        of_days = read_sky(whole.condition) if whole else None
        # What is left of today can differ from the whole day.
        sky = (of_hours or of_days) if now or span.night else (of_days or of_hours)
        if sky is None and high is None and low is None:
            return None
        return Ahead(span.label, sky, span.night, high, low)

    def next_change(self, now: float) -> float | None:
        """Return when to look again: at every hour, and for a new forecast."""
        times = [now + until_next_hour()]
        times += [
            due
            for reader in (self._hours, self._days)
            if (due := reader.next_read()) is not None
        ]
        return min(times)


def _convert(value: float | None, forecast: Forecast, unit: str) -> float | None:
    if value is None or not forecast.degrees or forecast.degrees == unit:
        return value
    return TemperatureConverter.convert(value, forecast.degrees, unit)


def _rounded(value: float | None) -> float | None:
    """Drop what is not drawn, so that it does not draw the page again."""
    return None if value is None else round(value, 1)
