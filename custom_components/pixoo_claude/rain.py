"""Rain in the hours to come, from the forecast of any weather entity.

Forecasts are no part of a state. They come from the action `weather.get_forecasts`,
the public way to read them, which also works after the other integration was
reloaded. Weather integrations keep what they fetched, so asking costs little.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
import logging
import math
from typing import Any

from homeassistant.components.weather.const import (
    ATTR_CONDITION_HAIL,
    ATTR_CONDITION_LIGHTNING,
    ATTR_CONDITION_LIGHTNING_RAINY,
    ATTR_CONDITION_POURING,
    ATTR_CONDITION_RAINY,
    ATTR_CONDITION_SNOWY,
    ATTR_CONDITION_SNOWY_RAINY,
    ATTR_FORECAST_CONDITION,
    ATTR_FORECAST_IS_DAYTIME,
    ATTR_FORECAST_PRECIPITATION,
    ATTR_FORECAST_PRECIPITATION_PROBABILITY,
    ATTR_FORECAST_TIME,
    ATTR_WEATHER_PRECIPITATION_UNIT,
    DOMAIN as WEATHER_DOMAIN,
    SERVICE_GET_FORECASTS,
    WeatherEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    STATE_UNAVAILABLE,
    UnitOfPrecipitationDepth,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import DistanceConverter

from .const import (
    CONF_AHEAD_HOURS,
    CONF_ENTITY_ID,
    CONF_LEAST_MM,
    DEFAULT_AHEAD_HOURS,
    DEFAULT_LEAST_MM,
)
from .pixelkit.model import Falling, RainHour, RainPage
from .sources import Memory, to_number, usable

_LOGGER = logging.getLogger(__name__)

HOURLY = "hourly"
FORECASTS = {
    HOURLY: WeatherEntityFeature.FORECAST_HOURLY,
    "twice_daily": WeatherEntityFeature.FORECAST_TWICE_DAILY,
    "daily": WeatherEntityFeature.FORECAST_DAILY,
}
"""Kinds of forecast, best first."""

MM = UnitOfPrecipitationDepth.MILLIMETERS

READ_EVERY = 600.0
RETRY_AFTER = 60.0
"""Seconds to the next read, after one that worked and one that did not."""
LONGEST_READ = 60.0
KEEP = 6 * 3600.0
"""How long a forecast is used while no newer one comes."""

HOUR = timedelta(hours=1)
LONGEST_PIECE = timedelta(hours=6)
LONGEST_GUESS = timedelta(hours=2)
"""How long the current weather stands in for hours the forecast leaves out."""
FAR = timedelta(days=5)
SHORTEST_CHART = 6
SOON = HOUR
"""Rain that starts within this time is about to start."""
QUIET_AFTER_NEWS = 3 * 3600.0
"""Seconds after which rain can be news again, so a forecast that changes its mind
does not bring the page forward each time."""
NIGHT_ENDS = 5
"""Before this hour people still call it tonight."""

ENOUGH_CHANCE = 50.0
"""Percent from which it counts when nobody says how much."""
LITTLE_CHANCE = 30.0
"""Percent below which an amount does not count."""
WET_DAY_MM = 1.0
HEAVY_DAY_MM = 20.0
LIGHT_MM, HEAVY_MM = 2.5, 7.6
LIGHT_SNOW_MM, HEAVY_SNOW_MM = 1.0, 2.5
"""In an hour. Snow is measured as water, and 1 mm of that is 1 cm of snow."""
FULL_BAR_MM = 10.0

CONDITIONS = {
    ATTR_CONDITION_RAINY: Falling.RAIN,
    ATTR_CONDITION_POURING: Falling.RAIN,
    ATTR_CONDITION_SNOWY: Falling.SNOW,
    ATTR_CONDITION_SNOWY_RAINY: Falling.SLEET,
    ATTR_CONDITION_HAIL: Falling.HAIL,
    ATTR_CONDITION_LIGHTNING_RAINY: Falling.THUNDER,
}
"""Weather in which something falls."""
KINDS = {**CONDITIONS, ATTR_CONDITION_LIGHTNING: Falling.THUNDER}
"""What falls, once that is known. Lightning alone may be dry."""


# Reading a forecast


@dataclass(frozen=True, slots=True)
class Piece:
    """What the forecast says about some time, mostly an hour."""

    start: datetime
    end: datetime
    amount: float | None = None
    """Millimetres in all of it."""
    chance: float | None = None
    condition: str = ""
    night: bool = False

    @property
    def kind(self) -> Falling:
        """What falls, if anything does."""
        return KINDS.get(self.condition, Falling.RAIN)

    @property
    def rate(self) -> float | None:
        """Millimetres in an hour."""
        if self.amount is None:
            return None
        return self.amount * (HOUR / (self.end - self.start))


@dataclass(frozen=True, slots=True)
class Forecast:
    """The last forecast that was read."""

    kind: str
    pieces: tuple[Piece, ...]
    unit: str
    read_at: float


@dataclass(slots=True)
class News:
    """Whether rain was about to start, and when that was last told."""

    soon: bool | None = None
    quiet_until: float = float("-inf")


def forecast_kinds(state: State | None) -> list[str]:
    """Return the forecasts an entity offers, best first."""
    features = to_number(state.attributes.get(ATTR_SUPPORTED_FEATURES)) if state else 0
    return [kind for kind, flag in FORECASTS.items() if int(features or 0) & flag]


def forecast_rank(kinds: Sequence[str]) -> int:
    """Return how good the best of some forecasts is, 0 for the best."""
    return list(FORECASTS).index(kinds[0]) if kinds else len(FORECASTS)


def _moment(value: object) -> datetime | None:
    """Return a time in UTC. Without a zone it is the time at home, as in the frontend."""
    found = value if isinstance(value, datetime) else None
    if found is None and isinstance(value, str):
        found = dt_util.parse_datetime(value)
        if found is None and (day := dt_util.parse_date(value)) is not None:
            found = datetime.combine(day, time())
    if found is None:
        return None
    try:
        return dt_util.as_utc(found)
    except OverflowError:
        return None


def read_forecast(items: object, kind: str, unit: str) -> tuple[Piece, ...]:
    """Return what a forecast says, in order and without what cannot be read."""
    found: dict[datetime, Piece] = {}
    for item in items if isinstance(items, list | tuple) else ():
        if not isinstance(item, Mapping):
            continue
        start = _moment(item.get(ATTR_FORECAST_TIME))
        if start is None:
            continue
        amount = to_number(item.get(ATTR_FORECAST_PRECIPITATION))
        if amount is not None:
            amount = max(0.0, DistanceConverter.convert(amount, unit, MM))
        chance = to_number(item.get(ATTR_FORECAST_PRECIPITATION_PROBABILITY))
        found[start] = Piece(
            start,
            start,
            amount,
            None if chance is None else min(100.0, max(0.0, chance)),
            str(item.get(ATTR_FORECAST_CONDITION) or "").casefold(),
            item.get(ATTR_FORECAST_IS_DAYTIME) is False,
        )
    pieces = [found[start] for start in sorted(found)]
    if kind == "daily":
        return tuple(_whole_day(piece) for piece in pieces)
    longest = LONGEST_PIECE if kind == HOURLY else timedelta(hours=14)
    length = HOUR if kind == HOURLY else timedelta(hours=12)
    result = []
    for number, piece in enumerate(pieces):
        if number + 1 < len(pieces):
            # Some forecasts go on in steps of 3 or 6 hours.
            length = min(longest, pieces[number + 1].start - piece.start)
        result.append(replace(piece, end=piece.start + length))
    return tuple(result)


def _whole_day(piece: Piece) -> Piece:
    """Stretch a piece over its day at home, whatever hour it was given."""
    day = dt_util.as_local(piece.start).date()
    if piece.start.time() == time() and dt_util.as_local(piece.start).hour > 12:
        # Midnight in UTC stands for the date, not for the evening before it.
        day = piece.start.date()
    return replace(piece, start=_midnight(day), end=_midnight(day + timedelta(days=1)))


def _midnight(day: date) -> datetime:
    return dt_util.as_utc(dt_util.start_of_local_day(day))


# Judging it


def _is_heavy(piece: Piece) -> bool | None:
    """Return None for ordinary rain and False for light rain."""
    rate = piece.rate
    if rate is None:
        return True if piece.condition == ATTR_CONDITION_POURING else None
    snow = piece.kind is Falling.SNOW
    light, heavy = (LIGHT_SNOW_MM, HEAVY_SNOW_MM) if snow else (LIGHT_MM, HEAVY_MM)
    return True if rate >= heavy else False if rate < light else None


def _level(piece: Piece) -> float | None:
    """Return the height of a bar. Small amounts must still differ from none."""
    if (rate := piece.rate) is not None:
        return round(min(1.0, math.sqrt(rate / FULL_BAR_MM)), 2)
    if piece.chance is not None:
        return piece.chance / 100
    if piece.condition in CONDITIONS:
        return 1.0 if piece.condition == ATTR_CONDITION_POURING else 0.5
    return 0.0 if piece.condition else None


def _day_word(moment: datetime, now: datetime) -> str:
    """Return a word for the day of a moment, or nothing when it is today."""
    there, here = dt_util.as_local(moment), dt_util.as_local(now)
    days = (there.date() - here.date()).days
    if days <= 0:
        return ""
    if days == 1:
        return "tomorrow"
    return there.strftime("%A")


def _night_word(moment: datetime, now: datetime, *, night: bool = False) -> str:
    """Return the same for a time on the clock: 2:00 is still tonight.

    In the small hours the night that comes after the day is not tonight yet.
    ``night`` is for a whole night, whatever hour it is said to begin.
    """
    word = _day_word(moment, now)
    if word == "tomorrow" and dt_util.as_local(moment).hour < NIGHT_ENDS:
        return word if dt_util.as_local(now).hour < NIGHT_ENDS else "tonight"
    if night and not word:
        later = moment > now and dt_util.as_local(now).hour < NIGHT_ENDS
        return word if later else "tonight"
    return word


def _clock_time(moment: datetime) -> str:
    local = dt_util.as_local(moment)
    return f"{local.hour}:{local.minute:02d}"


class RainSource:
    """Follows the forecast of one rain page."""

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
        self._entry = entry
        self.title = title
        self.entity_id = str(data.get(CONF_ENTITY_ID) or "")
        ahead = to_number(data.get(CONF_AHEAD_HOURS)) or DEFAULT_AHEAD_HOURS
        self._ahead = max(1, min(48, int(ahead)))
        least = to_number(data.get(CONF_LEAST_MM))
        self._least = DEFAULT_LEAST_MM if least is None else max(0.01, least)
        self._on_update = on_update
        self._known: dict[str, Forecast] = memory.keep(
            f"rain:{key}", self.entity_id, dict
        )
        self._news = memory.keep(f"rain news:{key}", self.entity_id, News)
        self._due = float("-inf")
        self._reading = False
        self._failed = False

    # Reading

    def _state(self) -> State | None:
        """Return the state of a weather entity that works.

        Its state may be unknown while there is a forecast all the same.
        """
        state = self._hass.states.get(self.entity_id)
        return None if state is None or state.state == STATE_UNAVAILABLE else state

    def observe(self, now: float) -> None:
        """Read the forecast in the background when it is time to."""
        if self._state() is None:
            self._due = now  # as soon as it is back
            return
        if self._reading or now < self._due:
            return
        self._reading = True
        self._due = now + READ_EVERY
        self._entry.async_create_background_task(
            self._hass, self._async_read(now), "pixoo_claude forecast"
        )

    async def _async_read(self, now: float) -> None:
        try:
            async with asyncio.timeout(LONGEST_READ):
                worked = await self._async_read_best(now)
        except Exception as err:
            worked = False
            if not self._failed:
                self._failed = True
                _LOGGER.warning(
                    "%s: could not read the forecast, will keep trying: %s",
                    self.title,
                    err or type(err).__name__,
                )
        finally:
            self._reading = False
        if worked:
            self._failed = False
        else:
            self._due = now + RETRY_AFTER
        self._on_update()

    async def _async_read_best(self, now: float) -> bool:
        """Read the best forecast there is. False when there is none."""
        for kind in forecast_kinds(self._state()):
            unit = self._unit()
            answer = await self._hass.services.async_call(
                WEATHER_DOMAIN,
                SERVICE_GET_FORECASTS,
                {ATTR_ENTITY_ID: self.entity_id, "type": kind},
                blocking=True,
                return_response=True,
            )
            whole = (answer or {}).get(self.entity_id)
            items = whole.get("forecast") if isinstance(whole, Mapping) else None
            pieces = read_forecast(items, kind, unit)
            moment = dt_util.utcnow()
            old = self._forecast(now)
            if any(piece.end > moment for piece in pieces):
                if old is not None and old.kind == kind:
                    # Some forecasts begin with the next hour. This one is known.
                    current = [
                        piece
                        for piece in old.pieces
                        if piece.start <= moment < piece.end <= pieces[0].start
                    ]
                    pieces = (*current, *pieces)
                self._known["last"] = Forecast(kind, pieces, unit, now)
                return True
            if old is not None and old.kind == kind:
                return False  # an older one is better than one with less detail
        return False

    def _unit(self) -> str:
        """Return the unit the entity writes amounts in."""
        state = self._state()
        unit = state.attributes.get(ATTR_WEATHER_PRECIPITATION_UNIT) if state else None
        if unit in DistanceConverter.VALID_UNITS:
            return str(unit)
        return self._hass.config.units.accumulated_precipitation_unit

    def _forecast(self, now: float) -> Forecast | None:
        """Return the last forecast, unless it is too old."""
        known = self._known.get("last")
        return known if known is not None and now - known.read_at < KEEP else None

    # The page

    def _is_wet(self, piece: Piece, whole_day: bool = False) -> bool:
        """Return whether it is enough to be called rain."""
        if (rate := piece.rate) is not None:
            if whole_day:
                enough = (piece.amount or 0) >= max(WET_DAY_MM, self._least)
            else:
                enough = rate >= self._least - 1e-6
            return enough and (piece.chance is None or piece.chance >= LITTLE_CHANCE)
        if piece.chance is not None:
            return piece.chance >= ENOUGH_CHANCE
        return piece.condition in CONDITIONS

    def page(self, now: float) -> RainPage | None:
        """Return the page, also when it stays dry. None when nobody knows."""
        known = self._forecast(now)
        if known is None:
            return None
        moment = dt_util.utcnow()
        pieces = self._pieces(known, moment)
        if not pieces:
            return None
        if known.kind != HOURLY:
            return self._day_page(known, pieces, moment)
        return self._hour_page(known, pieces, moment)

    def _pieces(self, known: Forecast, moment: datetime) -> list[Piece]:
        """Return the forecast from this moment on."""
        pieces = [piece for piece in known.pieces if piece.end > moment]
        if (
            known.kind == HOURLY
            and pieces
            and moment < pieces[0].start <= moment + LONGEST_GUESS
        ):
            state = usable(self._state())
            condition = state.state.casefold() if state else ""
            before = Piece(moment, pieces[0].start, condition=condition)
            pieces = [before, *pieces]
        return pieces

    def is_news(self, now: float) -> bool:
        """Return True once when rain is about to start.

        Only a forecast by the hour can tell. Like all events, it does not count
        when it was so from the start.
        """
        known = self._forecast(now)
        if known is None or known.kind != HOURLY:
            return False
        moment = dt_util.utcnow()
        wet = next((p for p in self._pieces(known, moment) if self._is_wet(p)), None)
        soon = wet is not None and moment < wet.start <= moment + SOON
        news, before = self._news, self._news.soon
        news.soon = soon
        if not soon or before is not False or now < news.quiet_until:
            return False
        news.quiet_until = now + QUIET_AFTER_NEWS
        return True

    def _hour_page(
        self, known: Forecast, pieces: Sequence[Piece], moment: datetime
    ) -> RainPage | None:
        until = moment + self._ahead * HOUR
        chart = self._chart(pieces, moment)
        first = next(
            (
                index
                for index, piece in enumerate(pieces)
                if piece.start <= until and self._is_wet(piece)
            ),
            None,
        )
        if first is None:
            dry = min(until, pieces[-1].end) - max(moment, pieces[0].start)
            if (hours := int(dry / HOUR + 0.02)) < 1:
                return None
            return RainPage(self.title, hours=chart, dry_hours=hours)
        last = first
        while last + 1 < len(pieces) and self._is_wet(pieces[last + 1]):
            last += 1
        spell = pieces[first : last + 1]
        raining = spell[0].start <= moment
        change: datetime | None = spell[0].start
        if raining:
            change = spell[-1].end if last + 1 < len(pieces) else None
            if change and change - moment > FAR:
                change = None  # a weekday could be this one or the next
        return self._describe(
            RainPage(
                self.title,
                now=raining,
                time=_clock_time(change) if change else "",
                day=_night_word(change, moment) if change else "",
                hours=chart,
            ),
            known,
            spell,
        )

    def _day_page(
        self, known: Forecast, pieces: Sequence[Piece], moment: datetime
    ) -> RainPage:
        until = moment + self._ahead * HOUR
        for piece in pieces:
            if piece.start <= until and self._is_wet(piece, whole_day=True):
                day = (
                    _night_word(piece.start, moment, night=True)
                    if piece.night
                    else _day_word(piece.start, moment)
                )
                page = RainPage(self.title, day=day)
                page = self._describe(page, known, [piece])
                heavy = (piece.amount or 0) >= HEAVY_DAY_MM or (
                    piece.amount is None and _is_heavy(piece) is True
                )
                return replace(page, heavy=heavy or None)
        return RainPage(self.title)

    def _describe(
        self, page: RainPage, known: Forecast, spell: Sequence[Piece]
    ) -> RainPage:
        """Add what falls, and how much of it."""
        amounts = [piece.amount for piece in spell if piece.amount is not None]
        chances = [piece.chance for piece in spell if piece.chance is not None]
        weights = {_is_heavy(piece) for piece in spell}
        inches = known.unit == UnitOfPrecipitationDepth.INCHES
        unit = UnitOfPrecipitationDepth.INCHES if inches else MM
        amount = None
        if len(amounts) == len(spell):
            amount = round(DistanceConverter.convert(sum(amounts), MM, unit), 2)
        return replace(
            page,
            kind=spell[0].kind,
            amount=amount,
            unit=str(unit),
            chance=round(max(chances)) if chances else None,
            heavy=True if True in weights else False if weights == {False} else None,
            thunder=any(piece.kind is Falling.THUNDER for piece in spell),
        )

    def _chart(self, pieces: Iterable[Piece], moment: datetime) -> tuple[RainHour, ...]:
        """Return the hours on the clock, from this one on."""
        local = dt_util.as_local(moment).replace(minute=0, second=0, microsecond=0)
        # Counted in UTC, so that a night with 23 or 25 hours is right too.
        start = dt_util.as_utc(local)
        hours = []
        for number in range(max(SHORTEST_CHART, self._ahead)):
            begin = start + number * HOUR
            middle = max(moment, begin + HOUR / 2)
            hour = dt_util.as_local(begin).hour
            piece = next((p for p in pieces if p.start <= middle < p.end), None)
            level = None if piece is None else _level(piece)
            if piece is None or level is None:
                hours.append(RainHour(hour, None))
                continue
            wet = self._is_wet(piece)
            heavy = wet and _is_heavy(piece) is True
            hours.append(RainHour(hour, level, wet, piece.kind, heavy))
        while hours and hours[-1].level is None:
            hours.pop()
        return tuple(hours)

    def next_change(self, now: float) -> float | None:
        """Return when to look again: time passes, and forecasts get old."""
        times = []
        if self._state() is not None and not self._reading:
            times.append(self._due)
        if (known := self._forecast(now)) is not None:
            moment = dt_util.utcnow()
            local = dt_util.as_local(moment)
            times.append(now + 3600 - 60 * local.minute - local.second + 0.05)
            times += [
                now + (turn - moment).total_seconds() + 0.05
                for piece in known.pieces
                for turn in (
                    piece.start,
                    piece.start - SOON,
                    piece.start - self._ahead * HOUR,
                )
                if turn > moment
            ]
        return min(times, default=None)
