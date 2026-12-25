"""Forecasts of any weather entity, for the pages that need one.

Forecasts are no part of a state. They come from the action `weather.get_forecasts`,
the public way to read them, which also works after the other integration was
reloaded. Weather integrations keep what they fetched, so asking costs little.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
import logging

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
    ATTR_FORECAST_TEMP,
    ATTR_FORECAST_TEMP_LOW,
    ATTR_FORECAST_TIME,
    ATTR_WEATHER_PRECIPITATION_UNIT,
    ATTR_WEATHER_TEMPERATURE_UNIT,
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
from homeassistant.util.unit_conversion import DistanceConverter, TemperatureConverter

from .pixelkit.model import Falling
from .sources import to_number

_LOGGER = logging.getLogger(__name__)

HOURLY = "hourly"
TWICE_DAILY = "twice_daily"
DAILY = "daily"
FORECASTS = {
    HOURLY: WeatherEntityFeature.FORECAST_HOURLY,
    TWICE_DAILY: WeatherEntityFeature.FORECAST_TWICE_DAILY,
    DAILY: WeatherEntityFeature.FORECAST_DAILY,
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
NIGHT_ENDS = 5
"""Before this hour people still call it tonight."""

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
    temperature: float | None = None
    """The highest of a day and the lowest of a night, in the unit of the entity."""
    low: float | None = None
    """The lowest of a whole day."""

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
    degrees: str = ""
    """The unit of its temperatures."""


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
            to_number(item.get(ATTR_FORECAST_TEMP)),
            to_number(item.get(ATTR_FORECAST_TEMP_LOW)),
        )
    pieces = [found[start] for start in sorted(found)]
    if kind == DAILY:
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
    return replace(piece, start=midnight(day), end=midnight(day + timedelta(days=1)))


def midnight(day: date) -> datetime:
    """Return when a day begins at home, in UTC."""
    return dt_util.as_utc(dt_util.start_of_local_day(day))


def until_next_hour() -> float:
    """Return the seconds until the clock at home strikes, and a little more."""
    local = dt_util.now()
    return 3600 - 60 * local.minute - local.second + 0.05


class ForecastReader:
    """Keeps the best forecast of an entity that is of one of some kinds."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        title: str,
        entity_id: str,
        known: dict[str, Forecast],
        on_update: Callable[[], None],
        kinds: Sequence[str] = tuple(FORECASTS),
    ) -> None:
        """Go on with what a previous load left in ``known``."""
        self._hass = hass
        self._entry = entry
        self._title = title
        self._entity_id = entity_id
        self.known = known
        self._on_update = on_update
        self._wanted = kinds
        self._due = float("-inf")
        self._reading = False
        self._failed = False

    def state(self) -> State | None:
        """Return the state of a weather entity that works.

        Its state may be unknown while there is a forecast all the same.
        """
        state = self._hass.states.get(self._entity_id)
        return None if state is None or state.state == STATE_UNAVAILABLE else state

    def observe(self, now: float) -> None:
        """Read the forecast in the background when it is time to."""
        if self.state() is None:
            self._due = now  # as soon as it is back
            return
        if self._reading or now < self._due:
            return
        if not self._kinds():
            self._due = now + RETRY_AFTER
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
                    # Its text may hold the name of the entity, and that a town.
                    "%s: could not read the forecast, will keep trying: %s",
                    self._title,
                    type(err).__name__,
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
        for kind in self._kinds():
            unit = self._unit()
            answer = await self._hass.services.async_call(
                WEATHER_DOMAIN,
                SERVICE_GET_FORECASTS,
                {ATTR_ENTITY_ID: self._entity_id, "type": kind},
                blocking=True,
                return_response=True,
            )
            whole = (answer or {}).get(self._entity_id)
            items = whole.get("forecast") if isinstance(whole, Mapping) else None
            pieces = read_forecast(items, kind, unit)
            moment = dt_util.utcnow()
            old = self.forecast(now)
            if any(piece.end > moment for piece in pieces):
                if old is not None and old.kind == kind:
                    # Some forecasts begin with the next hour. This one is known.
                    current = [
                        piece
                        for piece in old.pieces
                        if piece.start <= moment < piece.end <= pieces[0].start
                    ]
                    pieces = (*current, *pieces)
                self.known["last"] = Forecast(
                    kind, pieces, unit, now, self.temperature_unit()
                )
                return True
            if old is not None and old.kind == kind:
                return False  # an older one is better than one with less detail
        return False

    def _kinds(self) -> list[str]:
        """Return the wanted forecasts that the entity has."""
        return [kind for kind in forecast_kinds(self.state()) if kind in self._wanted]

    def temperature_unit(self) -> str:
        """Return the unit the entity writes temperatures in."""
        state = self.state()
        unit = state.attributes.get(ATTR_WEATHER_TEMPERATURE_UNIT) if state else None
        if unit in TemperatureConverter.VALID_UNITS:
            return str(unit)
        return self._hass.config.units.temperature_unit

    def _unit(self) -> str:
        """Return the unit the entity writes amounts in."""
        state = self.state()
        unit = state.attributes.get(ATTR_WEATHER_PRECIPITATION_UNIT) if state else None
        if unit in DistanceConverter.VALID_UNITS:
            return str(unit)
        return self._hass.config.units.accumulated_precipitation_unit

    def forecast(self, now: float) -> Forecast | None:
        """Return the last forecast, unless it is too old."""
        known = self.known.get("last")
        return known if known is not None and now - known.read_at < KEEP else None

    def next_read(self) -> float | None:
        """Return when to look again, or None while that is not known."""
        return None if self.state() is None or self._reading else self._due
