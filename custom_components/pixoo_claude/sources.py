"""Turns Home Assistant states into readings, meters and jobs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import MAXYEAR, MINYEAR, datetime, timedelta
import math
from typing import Any, Self

from homeassistant.components.weather.const import (
    ATTR_WEATHER_TEMPERATURE,
    ATTR_WEATHER_TEMPERATURE_UNIT,
    DOMAIN as WEATHER_DOMAIN,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State, split_entity_id
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.translation import async_translate_state
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CONF_ALERT_STATES,
    CONF_COLOR,
    CONF_CRITICAL,
    CONF_DIRECTION,
    CONF_ENTITY_ID,
    CONF_HISTORY_HOURS,
    CONF_HOLD_MINUTES,
    CONF_ICON,
    CONF_LABEL,
    CONF_LEVEL_UNIT,
    CONF_MARGIN,
    CONF_MAX,
    CONF_MIN,
    CONF_PRECISION,
    CONF_THRESHOLD,
    CONF_UNIT,
    CONF_VALUE_TYPE,
    CONF_WARN,
    CONF_WIDGET,
    CONF_ZERO_IS_OFF,
    DEFAULT_HISTORY_HOURS,
    LOW_IS_BAD,
    VALUE_TYPE_PERCENTAGE,
)
from .judge import Judge, Limits, safe_margin
from .pixelkit.model import Reading, Severity, WidgetKind
from .units import Convert, converter

NO_VALUE = frozenset({STATE_UNAVAILABLE, STATE_UNKNOWN, "none", ""})
SECONDS_PER_UNIT = {
    "ms": 0.001,
    "s": 1.0,
    "sec": 1.0,
    "min": 60.0,
    "h": 3600.0,
    "hr": 3600.0,
    "d": 86400.0,
}
HISTORY_WIDGETS = frozenset({WidgetKind.AUTO, WidgetKind.NUMBER, WidgetKind.SPARKLINE})


# Plain conversions


def usable(state: State | None) -> State | None:
    """Return the state if it says anything."""
    if state is None or state.state.strip().casefold() in NO_VALUE:
        return None
    return state


def to_number(text: object) -> float | None:
    """Return a finite number, or None."""
    try:
        number = float(text)  # type: ignore[arg-type]
    except TypeError, ValueError, OverflowError:
        return None
    return number if math.isfinite(number) else None


def current_unit(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the unit of an entity, "" for none, or None when it is not known.

    The registry knows it while the entity is away. A unit chosen by the user goes
    first there, because the rest is only updated when Home Assistant starts.
    """
    state = hass.states.get(entity_id)
    if state is not None:
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if unit is not None or usable(state) is not None:
            return str(unit or "")
    if (entry := er.async_get(hass).async_get(entity_id)) is None:
        return None
    options: Mapping[str, Any] = entry.options.get("sensor") or {}
    return options.get(ATTR_UNIT_OF_MEASUREMENT) or entry.unit_of_measurement or None


def _unit_of(state: State) -> str:
    return str(state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) or "")


def number_of(hass: HomeAssistant, entity_id: str | None) -> float | None:
    """Return the current number of an entity, or None."""
    state = usable(hass.states.get(entity_id)) if entity_id else None
    return to_number(state.state) if state else None


def temperature_of(
    hass: HomeAssistant, entity_id: str, wanted: str | None = None
) -> float | None:
    """Return the temperature of a sensor or a weather entity, in the wanted unit."""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or state.state == STATE_UNAVAILABLE:
        return None
    if split_entity_id(entity_id)[0] == WEATHER_DOMAIN:
        value = to_number(state.attributes.get(ATTR_WEATHER_TEMPERATURE))
        unit = state.attributes.get(ATTR_WEATHER_TEMPERATURE_UNIT)
    else:
        value, unit = to_number(state.state), _unit_of(state)
    known = TemperatureConverter.VALID_UNITS
    if value is None or wanted == unit or wanted not in known or unit not in known:
        return value
    return TemperatureConverter.convert(value, unit, wanted)


def whole_minute(moment: datetime) -> datetime:
    """Drop the seconds, so a picture changes at most once a minute."""
    return moment.replace(second=0, microsecond=0)


def seconds_until(target: datetime) -> float:
    """Return the time left, counted in whole minutes and never below zero.

    Some integrations report the same moment a second earlier or later on every
    update. Rounding the target keeps that from changing the picture.
    """
    target = whole_minute(target + timedelta(seconds=30))
    return max(0.0, (target - whole_minute(dt_util.utcnow())).total_seconds())


def duration(state: State | None) -> float | None:
    """Return a duration in seconds, or None when the state is not one."""
    if (state := usable(state)) is None:
        return None
    number = to_number(state.state)
    per_unit = SECONDS_PER_UNIT.get(_unit_of(state).casefold())
    return None if number is None or per_unit is None else number * per_unit


def end_time(state: State | None) -> datetime | None:
    """Return when something ends, from a timestamp, a duration or a timer.

    Some sources use the first or last day of the calendar for "never". There is
    nothing to count down to, and no room to calculate with it.
    """
    try:
        moment = _end_time(state)
    except OverflowError:
        return None
    if moment is None or not MINYEAR < moment.year < MAXYEAR:
        return None
    return moment


def _end_time(state: State | None) -> datetime | None:
    if (state := usable(state)) is None:
        return None
    domain = split_entity_id(state.entity_id)[0]
    if domain == "timer":
        return _parse_moment(state.attributes.get("finishes_at"))
    if (
        state.attributes.get(ATTR_DEVICE_CLASS) == "timestamp"
        or domain == "input_datetime"
    ):
        return _parse_moment(state.state)
    if to_number(state.state) is None:
        return _parse_moment(state.state)
    seconds = duration(state)
    return None if seconds is None else state.last_reported + timedelta(seconds=seconds)


def _parse_moment(text: object) -> datetime | None:
    if isinstance(text, datetime):
        moment: datetime | None = text
    else:
        try:
            moment = dt_util.parse_datetime(str(text))
        except ValueError:
            return None
    if moment is None:
        return None
    # A time without a zone is local time in Home Assistant.
    return dt_util.as_utc(moment)


def is_countdown(state: State) -> bool:
    """Return True for states that are a moment in time."""
    return state.attributes.get(ATTR_DEVICE_CLASS) == "timestamp" or split_entity_id(
        state.entity_id
    )[0] in ("input_datetime", "timer")


def state_text(hass: HomeAssistant, state: State) -> str:
    """Return a state as the user sees it, such as "Open" for a door."""
    entry = er.async_get(hass).async_get(state.entity_id)
    return async_translate_state(
        hass,
        state.state,
        split_entity_id(state.entity_id)[0],
        entry.platform if entry else None,
        entry.translation_key if entry else None,
        state.attributes.get(ATTR_DEVICE_CLASS),
    )


def _precision(hass: HomeAssistant, state: State) -> int | None:
    """Return the number of decimals chosen for this entity, if any."""
    entry = er.async_get(hass).async_get(state.entity_id)
    options = entry.options.get("sensor") if entry else None
    if not options:
        return None
    # Only what the user chose. An integration's suggestion would force "44.0"
    # into a small tile where the widget knows that "44" reads better.
    precision = options.get("display_precision")
    return precision if isinstance(precision, int) else None


# What survives a reload of the config entry


@dataclass(slots=True)
class Memory:
    """Alert, job and turn state, so changing an option does not repeat alerts."""

    paused: bool = False
    kept: dict[str, tuple[object, Any]] = field(default_factory=dict)

    def keep[T](self, key: str, made_from: object, make: Callable[[], T]) -> T:
        """Return the kept object, or a new one when its settings changed."""
        known = self.kept.get(key)
        if known is not None and known[0] == made_from:
            return known[1]  # type: ignore[no-any-return]
        made = make()
        self.kept[key] = (made_from, made)
        return made


@dataclass(slots=True)
class LastValue:
    """The last good value of an entity."""

    value: float | None = None
    text: str | None = None
    at: datetime | None = None
    unit: str | None = None
    """The first unit seen, for levels that were stored without one."""

    def age(self) -> float | None:
        """Return the age in seconds, in whole minutes."""
        if self.at is None:
            return None
        age = whole_minute(dt_util.utcnow()) - whole_minute(self.at)
        return max(0.0, age.total_seconds())


# Sensors


@dataclass(frozen=True, slots=True)
class SensorConfig:
    """One monitored sensor, read from its subentry."""

    key: str
    entity_id: str
    label: str
    unit: str
    minimum: float | None
    maximum: float | None
    percentage: bool
    """Version 1 percentage mode: the state is the percentage, 0 to 100."""
    precision: int | None
    widget: WidgetKind
    icon: str
    accent: str
    limits: Limits
    level_unit: str | None
    """The unit of the levels and the range. None when it was not stored."""
    zero_is_off: bool
    history_hours: float

    @classmethod
    def from_subentry(cls, subentry: ConfigSubentry) -> Self:
        """Read a subentry. Unknown or broken values fall back to the default."""
        data = subentry.data
        percentage = (
            data.get(CONF_VALUE_TYPE, VALUE_TYPE_PERCENTAGE) == VALUE_TYPE_PERCENTAGE
        )
        minimum = 0.0 if percentage else to_number(data.get(CONF_MIN))
        maximum = 100.0 if percentage else to_number(data.get(CONF_MAX))
        entity_id = str(data.get(CONF_ENTITY_ID, ""))
        try:
            widget = WidgetKind(data.get(CONF_WIDGET, WidgetKind.AUTO))
        except ValueError:
            widget = WidgetKind.AUTO
        precision = to_number(data.get(CONF_PRECISION))
        return cls(
            key=subentry.subentry_id,
            entity_id=entity_id,
            label=str(data.get(CONF_LABEL) or subentry.title or entity_id),
            unit=str(data.get(CONF_UNIT) or "").strip(),
            minimum=minimum,
            maximum=maximum,
            percentage=percentage,
            precision=None if precision is None else int(precision),
            widget=widget,
            icon=str(data.get(CONF_ICON) or "none"),
            accent=str(data.get(CONF_COLOR) or "auto"),
            limits=_read_limits(data, minimum, maximum),
            level_unit=data.get(CONF_LEVEL_UNIT),
            zero_is_off=bool(data.get(CONF_ZERO_IS_OFF, False)),
            history_hours=to_number(data.get(CONF_HISTORY_HOURS))
            or DEFAULT_HISTORY_HOURS,
        )


def _read_limits(
    data: Mapping[str, Any], minimum: float | None, maximum: float | None
) -> Limits:
    warn = to_number(data.get(CONF_WARN))
    critical = to_number(data.get(CONF_CRITICAL))
    if CONF_CRITICAL not in data and CONF_WARN not in data:
        # Written by version 1, where 0 or less meant "no alert".
        threshold = to_number(data.get(CONF_THRESHOLD)) or 0.0
        critical = threshold if threshold > 0 else None
    low_is_bad = data.get(CONF_DIRECTION) == LOW_IS_BAD
    return Limits(
        warn=warn,
        critical=critical,
        low_is_bad=low_is_bad,
        margin=safe_margin(
            [level for level in (warn, critical) if level is not None],
            wanted=to_number(data.get(CONF_MARGIN)),
            low_is_bad=low_is_bad,
            minimum=minimum,
            maximum=maximum,
        ),
        hold_s=max(0.0, to_number(data.get(CONF_HOLD_MINUTES)) or 0.0) * 60,
        alert_states=frozenset(
            str(state).casefold() for state in data.get(CONF_ALERT_STATES) or ()
        ),
    )


class SensorSource:
    """Follows one monitored sensor."""

    def __init__(
        self, hass: HomeAssistant, config: SensorConfig, memory: Memory
    ) -> None:
        """Pick up where a previous load left off."""
        self._hass = hass
        self.config = config
        self.judge = memory.keep(
            f"judge:{config.key}",
            (config.entity_id, config.limits, config.zero_is_off),
            lambda: Judge(config.limits),
        )
        self._last = memory.keep(f"last:{config.key}", config.entity_id, LastValue)

    @property
    def wants_history(self) -> bool:
        """Return True when a trend line may be drawn. Words have none."""
        return self.config.widget in HISTORY_WIDGETS and self._last.value is not None

    def _is_off(self, state: State) -> bool:
        return self.config.zero_is_off and to_number(state.state) == 0

    def _current(self) -> State | None:
        """Return the state if it is usable for this sensor."""
        state = usable(self._hass.states.get(self.config.entity_id))
        if state is None or to_number(state.state) is not None:
            return state
        expects_number = (
            ATTR_UNIT_OF_MEASUREMENT in state.attributes
            or "state_class" in state.attributes
        )
        return None if expects_number else state

    def observe(self, now: float) -> None:
        """Take note of the current state."""
        state = self._current()
        if state is None:
            self.judge.lost(now)
            return
        value = to_number(state.state)
        if value is not None and self._last.unit is None:
            self._last.unit = _unit_of(state)
        if self._is_off(state):
            self.judge.observe(None, "", now)
        else:
            to_level = self._to_level(state)
            self.judge.observe(to_level(value) if to_level else value, state.state, now)
        self._last.at = dt_util.utcnow()
        self._last.value = value
        self._last.text = None if value is not None else state_text(self._hass, state)

    @property
    def _level_unit(self) -> str | None:
        stored = self.config.level_unit
        return self._last.unit if stored is None else stored

    def _to_level(self, state: State) -> Convert | None:
        """Return how to go from the unit of the state to that of the levels."""
        native, wanted = _unit_of(state), self._level_unit
        return converter(
            native,
            native if wanted is None else wanted,
            state.attributes.get(ATTR_DEVICE_CLASS),
        )

    def unit_problem(self) -> tuple[str, str] | None:
        """Return the old and the new unit when the levels cannot follow."""
        limits = self.config.limits
        state = self._current()
        if (
            state is None
            or to_number(state.state) is None
            or (limits.warn is None and limits.critical is None)
            or self._to_level(state) is not None
        ):
            return None
        return self._level_unit or "", _unit_of(state)

    def _in_one_unit(
        self,
        state: State,
        value: float | None,
        history: tuple[float | None, ...],
        levels: tuple[float | None, ...],
    ) -> tuple[float | None, tuple[float | None, ...], tuple[float | None, ...]]:
        """Bring the value and the levels together after the unit changed."""
        to_level = self._to_level(state)
        from_level = converter(
            self._level_unit or "",
            _unit_of(state),
            state.attributes.get(ATTR_DEVICE_CLASS),
        )
        if to_level is None or from_level is None:
            return value, history, levels
        if self.config.unit:
            # The user wrote this unit next to these levels, so the value follows.
            return to_level(value), tuple(map(to_level, history)), levels
        return value, history, tuple(map(from_level, levels))

    def is_critical(self, now: float) -> bool | None:
        """Return whether the sensor is critical, or None when it is not known."""
        if self._current() is None:
            return None
        return self.judge.severity(now) is Severity.CRITICAL

    def reading(self, now: float, history: tuple[float | None, ...] = ()) -> Reading:
        """Return what to draw. Works for every state an entity can have."""
        config = self.config
        limits = config.limits
        raw = self._hass.states.get(config.entity_id)
        state = self._current()
        value = self._last.value if state is None else to_number(state.state)
        native = _unit_of(raw) if raw is not None else ""
        minimum, maximum = config.minimum, config.maximum
        warn, critical = limits.warn, limits.critical
        if raw is not None and native and self._level_unit not in (None, native):
            value, history, levels = self._in_one_unit(
                raw, value, history, (minimum, maximum, warn, critical)
            )
            minimum, maximum, warn, critical = levels
        unit = config.unit or native
        if not unit and config.percentage:
            unit = "%"
        if unit == "%" and minimum is None and maximum is None:
            minimum, maximum = 0.0, 100.0
        base: dict[str, Any] = {
            "key": config.key,
            "label": config.label,
            "unit": unit,
            "minimum": minimum,
            "maximum": maximum,
            "warn": warn,
            "critical": critical,
            "icon": config.icon,
            "accent": config.accent,
            "widget": config.widget,
            "history": history,
        }
        if state is None:
            return Reading(
                **base,
                value=value,
                text=self._last.text,
                available=False,
                stale_s=self._last.age(),
            )

        if self._is_off(state):
            return Reading(**{**base, "unit": ""}, text="off")

        severity = self.judge.severity(now)
        if is_countdown(state):
            target = end_time(state)
            if target is not None:
                return Reading(
                    **{**base, "unit": ""},
                    remaining_s=seconds_until(target),
                    severity=severity,
                )
        if value is None:
            return Reading(
                **{**base, "unit": ""},
                text=state_text(self._hass, state),
                severity=severity,
            )
        remaining = None
        if config.widget is WidgetKind.COUNTDOWN:
            target = end_time(state)
            remaining = None if target is None else seconds_until(target)
        precision = config.precision
        if precision is None:
            precision = _precision(self._hass, state)
        return Reading(
            **base,
            value=value,
            precision=precision,
            remaining_s=remaining,
            severity=severity,
        )
