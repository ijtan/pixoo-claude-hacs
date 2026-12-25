"""Rain in the hours to come, from the forecast of any weather entity."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import math
from typing import Any

from homeassistant.components.weather.const import ATTR_CONDITION_POURING
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfPrecipitationDepth
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import DistanceConverter

from .const import (
    CONF_AHEAD_HOURS,
    CONF_ENTITY_ID,
    CONF_LEAST_MM,
    DEFAULT_AHEAD_HOURS,
    DEFAULT_LEAST_MM,
)
from .forecast import (
    CONDITIONS,
    HOUR,
    HOURLY,
    MM,
    NIGHT_ENDS,
    Forecast,
    ForecastReader,
    Piece,
    until_next_hour,
)
from .pixelkit.model import Falling, RainHour, RainPage
from .sources import Memory, to_number, usable

LONGEST_GUESS = timedelta(hours=2)
"""How long the current weather stands in for hours the forecast leaves out."""
FAR = timedelta(days=5)
SHORTEST_CHART = 6
SOON = HOUR
"""Rain that starts within this time is about to start."""
QUIET_AFTER_NEWS = 3 * 3600.0
"""Seconds after which rain can be news again, so a forecast that changes its mind
does not bring the page forward each time."""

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


@dataclass(slots=True)
class News:
    """Whether rain was about to start, and when that was last told."""

    soon: bool | None = None
    quiet_until: float = float("-inf")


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
        self.title = title
        self.entity_id = str(data.get(CONF_ENTITY_ID) or "")
        ahead = to_number(data.get(CONF_AHEAD_HOURS)) or DEFAULT_AHEAD_HOURS
        self._ahead = max(1, min(48, int(ahead)))
        least = to_number(data.get(CONF_LEAST_MM))
        self._least = DEFAULT_LEAST_MM if least is None else max(0.01, least)
        self.reader = ForecastReader(
            hass,
            entry,
            title,
            self.entity_id,
            memory.keep(f"rain:{key}", self.entity_id, dict),
            on_update,
        )
        self._news = memory.keep(f"rain news:{key}", self.entity_id, News)

    def observe(self, now: float) -> None:
        """Read the forecast in the background when it is time to."""
        self.reader.observe(now)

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
        known = self.reader.forecast(now)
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
            state = usable(self.reader.state())
            condition = state.state.casefold() if state else ""
            before = Piece(moment, pieces[0].start, condition=condition)
            pieces = [before, *pieces]
        return pieces

    def is_news(self, now: float) -> bool:
        """Return True once when rain is about to start.

        Only a forecast by the hour can tell. Like all events, it does not count
        when it was so from the start.
        """
        known = self.reader.forecast(now)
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
        if (due := self.reader.next_read()) is not None:
            times.append(due)
        if (known := self.reader.forecast(now)) is not None:
            moment = dt_util.utcnow()
            times.append(now + until_next_hour())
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
