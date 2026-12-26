"""Forms: the panel, its options, sensors and pages."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio as vol

from homeassistant.components.sensor.const import (
    DOMAIN as SENSOR_DOMAIN,
    SensorDeviceClass,
)
from homeassistant.components.weather.const import DOMAIN as WEATHER_DOMAIN
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import UnitOfLength, UnitOfPrecipitationDepth
from homeassistant.core import HomeAssistant, callback, split_entity_id
from homeassistant.data_entry_flow import AbortFlow, Required, section
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    EntityWithDeviceFilterSelectorConfig,
    MediaSelector,
    MediaSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    StateSelector,
    StateSelectorConfig,
    TextSelector,
)
from homeassistant.util.unit_conversion import DistanceConverter

from .client import PixooClient, PixooError
from .clock import usual_time_format
from .conditions import (
    RawConditionSelector,
    TriggerConditionError,
    async_validate,
    from_old_settings,
    problem_text,
)
from .const import (
    ALTITUDE_AUTO,
    ALTITUDE_UNITS,
    CONF_ACTIVE_STATES,
    CONF_AHEAD_HOURS,
    CONF_ALBUM,
    CONF_ALBUM_PARENT,
    CONF_ALERT_COOLDOWN,
    CONF_ALERT_PRIORITY,
    CONF_ALERT_SECONDS,
    CONF_ALERT_STATES,
    CONF_ALTITUDE_UNIT,
    CONF_BARS_PER_PAGE,
    CONF_CLAUDE_ENABLED,
    CONF_CLOUD_WHEN_IDLE,
    CONF_CODEX_ENABLED,
    CONF_COLOR,
    CONF_COMBINE_USAGE,
    CONF_COUNTS_LEFT,
    CONF_CRITICAL,
    CONF_DANCE,
    CONF_DATE_FORMAT,
    CONF_DETAIL_ENTITY,
    CONF_DIRECTION,
    CONF_DONE_MINUTES,
    CONF_DWELL,
    CONF_ECLIPSES,
    CONF_ENTITY_ID,
    CONF_EVENINGS,
    CONF_EVERY_MINUTES,
    CONF_FINISH_ENTITY,
    CONF_FLASH_THRESHOLD,
    CONF_HIGHLIGHTS,
    CONF_HISTORY_HOURS,
    CONF_HOLD_MINUTES,
    CONF_HOW_OFTEN,
    CONF_ICON,
    CONF_INVERT,
    CONF_IP_ADDRESS,
    CONF_KIND,
    CONF_LABEL,
    CONF_LAYOUT,
    CONF_LEAST_MM,
    CONF_LEVEL_UNIT,
    CONF_LIGHTNING,
    CONF_MARGIN,
    CONF_MAX,
    CONF_METERS,
    CONF_MIN,
    CONF_NAME,
    CONF_NEAR_KM,
    CONF_ONLY_IF,
    CONF_OVERHEAD_KM,
    CONF_PAGE_DOTS,
    CONF_PAGE_SECONDS,
    CONF_PHOTOS_WHEN,
    CONF_PRECISION,
    CONF_PROGRESS_ENTITY,
    CONF_RADAR_KM,
    CONF_REMAINING_ENTITY,
    CONF_RESET_ENTITY,
    CONF_SENSORS,
    CONF_SHOW_CLOCK,
    CONF_SHOW_ENTITY,
    CONF_SHOW_STATES,
    CONF_STATE_ENTITY,
    CONF_TEMPERATURE_ENTITY,
    CONF_THEME,
    CONF_THRESHOLD,
    CONF_TIME_FORMAT,
    CONF_TITLE,
    CONF_UNIT,
    CONF_VALUE_TYPE,
    CONF_WARN,
    CONF_WIDGET,
    CONF_ZERO_IS_OFF,
    CONF_ZOOM_IN,
    DATE_DAY_MONTH,
    DATE_MONTH_DAY,
    DATE_WEEKDAY,
    DEFAULT_AHEAD_HOURS,
    DEFAULT_DONE_MINUTES,
    DEFAULT_HISTORY_HOURS,
    DEFAULT_LEAST_MM,
    DEFAULT_MOON_SECONDS,
    DEFAULT_NEAR_KM,
    DEFAULT_OPTIONS,
    DEFAULT_OVERHEAD_KM,
    DOMAIN,
    EVENINGS_EVERY,
    EVENINGS_FULL,
    HIGH_IS_BAD,
    KIND_CLOCK,
    KIND_FLIGHTS,
    KIND_JOB,
    KIND_MOON,
    KIND_PHOTOS,
    KIND_RAIN,
    KIND_RAIN_MAP,
    KIND_SENSORS,
    KIND_USAGE,
    KIND_WEATHER,
    LOW_IS_BAD,
    MAX_PER_PAGE,
    PHOTOS_IN_TURN,
    PHOTOS_WHEN_IDLE,
    SUBENTRY_PAGE,
    SUBENTRY_SENSOR,
    TIME_12,
    TIME_24,
    VALUE_TYPE_PERCENTAGE,
    VALUE_TYPE_RAW,
)
from .flights import find_sensors
from .forecast import forecast_kinds, forecast_rank
from .photos import (
    CONTENT_ID,
    IMAGE_ENTITIES,
    AwayError,
    async_can_load,
    async_find_parent,
    async_has_albums,
    async_look,
)
from .pixelkit import ACCENT_NAMES, ICON_NAMES, THEME_NAMES
from .pixelkit.model import Layout, WidgetKind
from .rainradar import WEBSITE, async_is_covered
from .rotation import (
    Often,
    choices,
    default_choice,
    default_minutes,
    stored_choice,
)
from .sources import current_unit, to_number, usable
from .strikes import find_lightning
from .units import converter

DEFAULT_NAME = "Pixoo"
JOB_SENSORS = 2
NUMBER_DOMAINS = frozenset({"counter", "input_number", "number", "sensor"})

SECTION_ALERTS = "alerts"
SECTION_LOOK = "look"
SECTION_WHEN = "when"
SECTION_EXTRA = "extra"
SECTION_METERS = tuple(f"meter_{number}" for number in range(1, MAX_PER_PAGE + 1))


# Form fields


def _choice(options: list[str], translation_key: str) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=options,
            mode=SelectSelectorMode.DROPDOWN,
            translation_key=translation_key,
        )
    )


def _number(
    low: float | None = None,
    high: float | None = None,
    unit: str | None = None,
    step: float | None = 1,
) -> NumberSelector:
    config = NumberSelectorConfig(
        mode=NumberSelectorMode.BOX, step="any" if step is None else step
    )
    if low is not None:
        config["min"] = low
    if high is not None:
        config["max"] = high
    if unit is not None:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


ANY_NUMBER = _number(step=None)
ICON_CHOICE = _choice(["none", *ICON_NAMES], "icon")


def _flat(user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Return the input without its sections. Empty text counts as not given."""
    result: dict[str, Any] = {}
    for key, value in user_input.items():
        if isinstance(value, Mapping):
            result.update(_flat(value))
            continue
        text = value.strip() if isinstance(value, str) else value
        if text not in ("", None):
            result[key] = text
    return result


def _in_sections(schema: vol.Schema, values: Mapping[str, Any]) -> dict[str, Any]:
    """Return flat values in the shape of a form with sections."""
    result: dict[str, Any] = {}
    for marker, field in schema.schema.items():
        key = str(marker)
        if isinstance(field, section):
            result[key] = _in_sections(field.schema, values)
        elif key in values:
            result[key] = values[key]
    return result


def _fields(schema: vol.Schema) -> set[str]:
    """Return the names of all fields of a form, also those in sections."""
    found: set[str] = set()
    for marker, field in schema.schema.items():
        found |= _fields(field.schema) if isinstance(field, section) else {str(marker)}
    return found


def _entity_name(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    return state.name if state else entity_id


def _clean_host(host: str) -> str:
    """Return an address in the one way it is stored."""
    return host.strip().lower().removesuffix(":80")


async def _cannot_reach(hass: HomeAssistant, host: str) -> str | None:
    """Return an error key when no panel answers at this address."""
    try:
        await PixooClient(async_get_clientsession(hass), host).async_probe()
    except ValueError:
        return "invalid_host"
    except PixooError:
        return "cannot_connect"
    return None


# The panel


class PixooClaudeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a panel, or change its address."""

    VERSION = 1
    MINOR_VERSION = 2

    def _abort_if_known(self, host: str) -> None:
        for entry in self._async_current_entries():
            if _clean_host(entry.data[CONF_IP_ADDRESS]) == host:
                raise AbortFlow("already_configured")

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a name and an address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = _clean_host(user_input[CONF_IP_ADDRESS])
            name = user_input[CONF_NAME].strip() or DEFAULT_NAME
            self._abort_if_known(host)
            if error := await _cannot_reach(self.hass, host):
                errors["base"] = error
            else:
                return self.async_create_entry(
                    title=name, data={CONF_NAME: name, CONF_IP_ADDRESS: host}
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): TextSelector(),
                vol.Required(CONF_IP_ADDRESS): TextSelector(),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = _clean_host(user_input[CONF_IP_ADDRESS])
            if host != _clean_host(entry.data[CONF_IP_ADDRESS]):
                self._abort_if_known(host)
            if error := await _cannot_reach(self.hass, host):
                errors["base"] = error
            else:
                return self.async_update_and_abort(
                    entry, data_updates={CONF_IP_ADDRESS: host}
                )
        schema = vol.Schema({vol.Required(CONF_IP_ADDRESS): TextSelector()})
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or entry.data
            ),
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PixooClaudeOptionsFlow:
        """Return the options form."""
        return PixooClaudeOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return what can be added to a panel."""
        return {SUBENTRY_SENSOR: SensorFlow, SUBENTRY_PAGE: PageFlow}


OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CLAUDE_ENABLED): BooleanSelector(),
        vol.Required(CONF_CODEX_ENABLED): BooleanSelector(),
        vol.Required(CONF_COMBINE_USAGE): BooleanSelector(),
        vol.Required(CONF_INVERT): BooleanSelector(),
        vol.Required(CONF_PAGE_SECONDS): _number(2, 600, "s"),
        vol.Required(CONF_BARS_PER_PAGE): _number(1, MAX_PER_PAGE),
        vol.Required(CONF_CLOUD_WHEN_IDLE): BooleanSelector(),
        vol.Required(SECTION_ALERTS): section(
            vol.Schema(
                {
                    vol.Required(CONF_ALERT_PRIORITY): BooleanSelector(),
                    vol.Required(CONF_ALERT_SECONDS): _number(5, 3600, "s"),
                    vol.Required(CONF_ALERT_COOLDOWN): _number(0, 1440, "min"),
                    vol.Required(CONF_HIGHLIGHTS): BooleanSelector(),
                    vol.Required(CONF_FLASH_THRESHOLD): _number(50, 100, "%"),
                }
            )
        ),
        vol.Required(SECTION_LOOK): section(
            vol.Schema(
                {
                    vol.Required(CONF_THEME): _choice(list(THEME_NAMES), "theme"),
                    vol.Required(CONF_SHOW_CLOCK): BooleanSelector(),
                    vol.Required(CONF_PAGE_DOTS): BooleanSelector(),
                    vol.Required(CONF_DANCE): BooleanSelector(),
                }
            )
        ),
    }
)
WHOLE_OPTIONS = (
    CONF_PAGE_SECONDS,
    CONF_BARS_PER_PAGE,
    CONF_ALERT_SECONDS,
    CONF_ALERT_COOLDOWN,
    CONF_FLASH_THRESHOLD,
)


class PixooClaudeOptionsFlow(OptionsFlow):
    """Choices for the whole panel. Works while the panel is off."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        options = self.config_entry.options
        if user_input is not None:
            changed = _flat(user_input)
            for key in WHOLE_OPTIONS:
                changed[key] = int(changed[key])
            return self.async_create_entry(data={**options, **changed})
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA,
                _in_sections(OPTIONS_SCHEMA, {**DEFAULT_OPTIONS, **options}),
            ),
        )


# Sensors


class SensorFlow(ConfigSubentryFlow):
    """Add or change one monitored sensor."""

    def __init__(self) -> None:
        """Start empty."""
        self._data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask which entity to show."""
        return await self._pick_entity("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Start from the stored settings."""
        if not self._data:
            self._data = dict(self._get_reconfigure_subentry().data)
            if self._data.get(CONF_VALUE_TYPE) == VALUE_TYPE_PERCENTAGE:
                # Version 1 ignored these two in percentage mode.
                self._data[CONF_MIN], self._data[CONF_MAX] = 0, 100
        return await self._pick_entity("reconfigure", user_input)

    async def _pick_entity(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        if user_input is not None:
            self._data.pop(CONF_LABEL, None)
            self._data.update(_flat(user_input))
            return await self.async_step_details()
        schema = vol.Schema(
            {
                vol.Required(CONF_ENTITY_ID): EntitySelector(),
                vol.Optional(CONF_LABEL): TextSelector(),
            }
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, self._data),
            last_step=False,
        )

    def _speaks_words(self) -> bool:
        """Return True for an entity whose states are words, not numbers.

        An entity that is away does not show which. Then what is stored counts,
        and after that the kind of entity.
        """
        entity_id = self._data[CONF_ENTITY_ID]
        if current_unit(self.hass, entity_id):
            return False
        state = self.hass.states.get(entity_id)
        if state is not None and usable(state) is not None:
            return to_number(state.state) is None
        if self._data.get(CONF_ALERT_STATES) or (
            state and "options" in state.attributes
        ):
            return True
        if any(self._data.get(key) is not None for key in (CONF_WARN, CONF_CRITICAL)):
            return False
        return split_entity_id(entity_id)[0] not in NUMBER_DOMAINS

    def _details_schema(self) -> vol.Schema:
        entity_id = self._data[CONF_ENTITY_ID]
        unit = current_unit(self.hass, entity_id) or None
        in_words = self._speaks_words()
        alerts: dict[vol.Marker, Any]
        if in_words:
            alerts = {
                vol.Optional(CONF_ALERT_STATES): StateSelector(
                    StateSelectorConfig(entity_id=entity_id, multiple=True)
                ),
            }
        else:
            level = _number(step=None, unit=unit)
            alerts = {
                vol.Required(CONF_DIRECTION, default=HIGH_IS_BAD): _choice(
                    [HIGH_IS_BAD, LOW_IS_BAD], "direction"
                ),
                vol.Optional(CONF_WARN): level,
                vol.Optional(CONF_CRITICAL): level,
                vol.Optional(CONF_MARGIN): _number(0, step=None, unit=unit),
            }
        alerts[vol.Optional(CONF_HOLD_MINUTES, default=0)] = _number(
            0, 1440, "min", None
        )
        look: dict[vol.Marker, Any] = {
            vol.Required(CONF_ICON, default="none"): ICON_CHOICE,
            vol.Required(CONF_COLOR, default="auto"): _choice(
                list(ACCENT_NAMES), "color"
            ),
        }
        if not in_words:
            look |= {
                vol.Optional(CONF_UNIT): TextSelector(),
                vol.Optional(CONF_PRECISION): _number(0, 4),
                vol.Optional(CONF_MIN): ANY_NUMBER,
                vol.Optional(CONF_MAX): ANY_NUMBER,
                vol.Required(
                    CONF_HISTORY_HOURS, default=DEFAULT_HISTORY_HOURS
                ): _number(1, 168, "h"),
                vol.Required(CONF_ZERO_IS_OFF, default=False): BooleanSelector(),
            }
        return vol.Schema(
            {
                vol.Required(CONF_WIDGET, default=WidgetKind.AUTO.value): _choice(
                    [kind.value for kind in WidgetKind], "widget"
                ),
                vol.Required(SECTION_ALERTS): section(vol.Schema(alerts)),
                vol.Required(SECTION_LOOK): section(
                    vol.Schema(look), {"collapsed": True}
                ),
            }
        )

    async def async_step_details(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask how to show it. Everything here may stay as it is."""
        if user_input is None:
            self._follow_unit()
        schema = self._details_schema()
        errors: dict[str, str] = {}
        shown: Mapping[str, Any] = self._data
        if user_input is not None:
            shown = _flat(user_input)
            if error := _sensor_error(shown):
                errors["base"] = error
            else:
                details = {**self._hidden(schema), **shown}
                unit = current_unit(self.hass, self._data[CONF_ENTITY_ID])
                if CONF_CRITICAL in _fields(schema) and unit is not None:
                    details[CONF_LEVEL_UNIT] = unit
                return self._save(details)
        return self.async_show_form(
            step_id="details",
            data_schema=self.add_suggested_values_to_schema(
                schema, _in_sections(schema, shown)
            ),
            errors=errors,
            description_placeholders={
                "name": self._data.get(CONF_LABEL)
                or _entity_name(self.hass, self._data[CONF_ENTITY_ID])
            },
        )

    def _follow_unit(self) -> None:
        """Offer the stored levels in the unit the entity has today."""
        data = self._data
        old = data.get(CONF_LEVEL_UNIT)
        new = current_unit(self.hass, data[CONF_ENTITY_ID])
        if old is None or new is None or old == new:
            return
        state = self.hass.states.get(data[CONF_ENTITY_ID])
        device_class = state.attributes.get("device_class") if state else None
        if (convert := converter(old, new, device_class)) is None:
            return
        zero = convert(0) or 0
        for key in (CONF_WARN, CONF_CRITICAL, CONF_MARGIN, CONF_MIN, CONF_MAX):
            if (level := convert(to_number(data.get(key)))) is None:
                continue
            if key == CONF_MARGIN:
                level = abs(level - zero)  # a distance, not a point on the scale
            data[key] = float(f"{level:.6g}")
        data[CONF_LEVEL_UNIT] = new
        # It was written for the old numbers, in whatever spelling.
        data.pop(CONF_UNIT, None)

    def _hidden(self, schema: vol.Schema) -> dict[str, Any]:
        """Return the stored settings this form has no field for."""
        if self.source != SOURCE_RECONFIGURE:
            return {}
        stored = self._get_reconfigure_subentry().data
        if stored.get(CONF_ENTITY_ID) != self._data[CONF_ENTITY_ID]:
            return {}
        return {key: stored[key] for key in stored.keys() - _fields(schema)}

    def _save(self, details: Mapping[str, Any]) -> SubentryFlowResult:
        entity_id = self._data[CONF_ENTITY_ID]
        label = self._data.get(CONF_LABEL, "")
        high = details.get(CONF_DIRECTION, HIGH_IS_BAD) == HIGH_IS_BAD
        data = {
            **details,
            CONF_ENTITY_ID: entity_id,
            CONF_LABEL: label,
            # Version 1 reads these two, so a downgrade still shows the sensor.
            CONF_VALUE_TYPE: VALUE_TYPE_RAW,
            CONF_THRESHOLD: details.get(CONF_CRITICAL, 0) if high else 0,
        }
        title = label or _entity_name(self.hass, entity_id)
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=title,
                data=data,
            )
        return self.async_create_entry(title=title, data=data)


def _sensor_error(data: Mapping[str, Any]) -> str | None:
    low, high = data.get(CONF_MIN), data.get(CONF_MAX)
    if low is not None and high is not None and high <= low:
        return "invalid_range"
    warn, critical = data.get(CONF_WARN), data.get(CONF_CRITICAL)
    if warn is not None and critical is not None:
        low_is_bad = data.get(CONF_DIRECTION) == LOW_IS_BAD
        if (critical > warn) if low_is_bad else (critical < warn):
            return "levels_swapped"
    return None


# Pages


def _when_section(kind: str) -> section:
    """Return the fields that every page has, with what makes sense for this kind."""
    return section(
        vol.Schema(
            {
                vol.Required(
                    CONF_HOW_OFTEN, default=default_choice(kind).value
                ): _choice([choice.value for choice in choices(kind)], CONF_HOW_OFTEN),
                Required(
                    CONF_EVERY_MINUTES,
                    default=default_minutes(kind),
                    visible={"field": CONF_HOW_OFTEN, "value": Often.MINUTES.value},
                ): _number(1, 1440, "min"),
                vol.Optional(CONF_DWELL): _number(2, 600, "s"),
                vol.Optional(CONF_ONLY_IF): RawConditionSelector(),
            }
        )
    )


FIELD_RADAR = "radar_range"
FIELD_OVERHEAD = "overhead_distance"
FLIGHT_DISTANCES = {FIELD_RADAR: CONF_RADAR_KM, FIELD_OVERHEAD: CONF_OVERHEAD_KM}
"""Fields in the user's unit, and where they are kept in kilometres."""
FIELD_LEAST = "least_rain"
FIELD_NEAR = "near_distance"
NEAR_KILOMETRES, NEAR_MILES = (15, 100, int(DEFAULT_NEAR_KM)), (10, 60, 20)
"""The least, the most and the usual distance of rain that is near."""

WEATHER_CHOICE = EntitySelector(
    EntitySelectorConfig(
        filter=EntityWithDeviceFilterSelectorConfig(domain=WEATHER_DOMAIN)
    )
)
THERMOMETER = EntityWithDeviceFilterSelectorConfig(
    domain=SENSOR_DOMAIN, device_class=SensorDeviceClass.TEMPERATURE
)


def _from_km(kilometres: float, unit: str) -> float:
    return DistanceConverter.convert(kilometres, UnitOfLength.KILOMETERS, unit)


class PageFlow(ConfigSubentryFlow):
    """Add or change one page."""

    def __init__(self) -> None:
        """Start empty."""
        self._data: dict[str, Any] = {}
        self._told_no_radar = False

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for the kind of page."""
        return self.async_show_menu(
            step_id="user",
            menu_options=[
                KIND_SENSORS,
                KIND_USAGE,
                KIND_JOB,
                KIND_FLIGHTS,
                KIND_RAIN,
                KIND_RAIN_MAP,
                KIND_PHOTOS,
                KIND_CLOCK,
                KIND_WEATHER,
                KIND_MOON,
            ],
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Open the form of the stored page."""
        subentry = self._get_reconfigure_subentry()
        self._data = {
            **subentry.data,
            CONF_TITLE: subentry.title,
            CONF_HOW_OFTEN: stored_choice(subentry.data).value,
        }
        if entity_id := self._data.pop(CONF_SHOW_ENTITY, None):
            # Saved before 2.3.0. The editor shows the same as a condition.
            self._data[CONF_ONLY_IF] = from_old_settings(
                subentry.data, self.hass.states.get(entity_id)
            )
        self._data.pop(CONF_SHOW_STATES, None)
        steps = {
            KIND_USAGE: self.async_step_usage,
            KIND_JOB: self.async_step_job,
            KIND_FLIGHTS: self.async_step_flights,
            KIND_RAIN: self.async_step_rain,
            KIND_RAIN_MAP: self.async_step_rain_map,
            KIND_PHOTOS: self.async_step_photos,
            KIND_CLOCK: self.async_step_clock,
            KIND_WEATHER: self.async_step_weather,
            KIND_MOON: self.async_step_moon,
        }
        step = steps.get(self._data.get(CONF_KIND, ""), self.async_step_sensors)
        return await step()

    def _sensor_choice(self) -> SelectSelector | None:
        """Return a list of the monitored sensors, or None without any."""
        options = [
            SelectOptionDict(value=subentry.subentry_id, label=subentry.title)
            for subentry in self._get_entry().subentries.values()
            if subentry.subentry_type == SUBENTRY_SENSOR
        ]
        if not options:
            return None
        return SelectSelector(
            SelectSelectorConfig(
                options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN
            )
        )

    def _known_sensors(self) -> list[str]:
        """Return the chosen sensors that still exist."""
        return [
            sensor_id
            for sensor_id in self._data.get(CONF_SENSORS) or ()
            if sensor_id in self._get_entry().subentries
        ]

    async def async_step_sensors(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick sensors and a layout."""
        choice = self._sensor_choice()
        if choice is None:
            return self.async_abort(reason="no_sensors")
        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Required(CONF_SENSORS): choice,
                vol.Required(CONF_LAYOUT, default=Layout.AUTO.value): _choice(
                    [layout.value for layout in Layout], "layout"
                ),
                vol.Required(SECTION_WHEN): _when_section(KIND_SENSORS),
            }
        )
        errors: dict[str, str] = {}
        shown: Mapping[str, Any] = {**self._data, CONF_SENSORS: self._known_sensors()}
        if user_input is not None:
            shown = _flat(user_input)
            chosen = shown.get(CONF_SENSORS) or []
            if CONF_TITLE not in shown:
                errors[CONF_TITLE] = "title_needed"
            elif not chosen:
                errors[CONF_SENSORS] = "pick_sensor"
            elif len(chosen) > MAX_PER_PAGE:
                errors[CONF_SENSORS] = "too_many_sensors"
            else:
                return await self._continue(KIND_SENSORS, shown, schema, user_input)
        return self._page_form(
            KIND_SENSORS, schema, _in_sections(schema, shown), errors
        )

    async def async_step_usage(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick up to four percentages and when they reset."""
        fields: dict[vol.Marker, Any] = {vol.Required(CONF_TITLE): TextSelector()}
        for number, name in enumerate(SECTION_METERS):
            marker = vol.Required if number == 0 else vol.Optional
            fields[vol.Required(name)] = section(
                vol.Schema(
                    {
                        marker(CONF_ENTITY_ID): EntitySelector(),
                        vol.Optional(CONF_LABEL): TextSelector(),
                        vol.Optional(CONF_RESET_ENTITY): EntitySelector(),
                        vol.Required(
                            CONF_COUNTS_LEFT, default=False
                        ): BooleanSelector(),
                    }
                ),
                {"collapsed": number > 0},
            )
        fields[vol.Required(SECTION_WHEN)] = _when_section(KIND_USAGE)
        schema = vol.Schema(fields)
        if user_input is not None:
            data = _flat(
                {
                    key: value
                    for key, value in user_input.items()
                    if key not in SECTION_METERS
                }
            )
            meters = [_flat(user_input.get(name) or {}) for name in SECTION_METERS]
            data[CONF_METERS] = [
                {CONF_LABEL: _entity_name(self.hass, meter[CONF_ENTITY_ID]), **meter}
                for meter in meters
                if CONF_ENTITY_ID in meter
            ]
            if CONF_TITLE in data:
                return await self._continue(KIND_USAGE, data, schema, user_input)
            return self._page_form(
                KIND_USAGE, schema, user_input, {CONF_TITLE: "title_needed"}
            )
        shown = _in_sections(schema, self._data)
        for name in SECTION_METERS:
            shown[name] = {}
        shown.update(
            zip(SECTION_METERS, self._data.get(CONF_METERS) or (), strict=False)
        )
        return self._page_form(KIND_USAGE, schema, shown, {})

    async def async_step_job(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick the entities that describe a job."""
        extra: dict[vol.Marker, Any] = {
            vol.Required(CONF_ICON, default="none"): ICON_CHOICE,
            vol.Optional(CONF_DETAIL_ENTITY): EntitySelector(),
            vol.Required(CONF_DONE_MINUTES, default=DEFAULT_DONE_MINUTES): _number(
                0, 1440, "min"
            ),
        }
        if (choice := self._sensor_choice()) is not None:
            extra[vol.Optional(CONF_SENSORS)] = choice
        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Optional(CONF_STATE_ENTITY): EntitySelector(),
                vol.Optional(CONF_PROGRESS_ENTITY): EntitySelector(),
                vol.Optional(CONF_REMAINING_ENTITY): EntitySelector(),
                vol.Optional(CONF_FINISH_ENTITY): EntitySelector(),
                vol.Required(SECTION_EXTRA): section(
                    vol.Schema(extra), {"collapsed": True}
                ),
                vol.Required(SECTION_WHEN): _when_section(KIND_JOB),
            }
        )
        errors: dict[str, str] = {}
        shown: Mapping[str, Any] = {**self._data, CONF_SENSORS: self._known_sensors()}
        if user_input is not None:
            shown = _flat(user_input)
            needed = (
                CONF_STATE_ENTITY,
                CONF_PROGRESS_ENTITY,
                CONF_REMAINING_ENTITY,
                CONF_FINISH_ENTITY,
            )
            if CONF_TITLE not in shown:
                errors[CONF_TITLE] = "title_needed"
            elif not any(key in shown for key in needed):
                errors["base"] = "job_needs_entity"
            elif len(shown.get(CONF_SENSORS) or ()) > JOB_SENSORS:
                errors["base"] = "too_many_job_sensors"
            else:
                return await self._continue(KIND_JOB, shown, schema, user_input)
        return self._page_form(KIND_JOB, schema, _in_sections(schema, shown), errors)

    def _flight_sensor_choice(self, unit: str) -> tuple[SelectSelector, str] | None:
        """Return the sensors with aircraft and the one to suggest.

        Two entries of that integration give their sensors the same name, so the
        size of the area is what tells them apart.
        """
        sensors = find_sensors(self.hass)
        stored = self._data.get(CONF_ENTITY_ID)
        if stored:
            sensors.setdefault(stored, None)
        if not sensors:
            return None
        names = {}
        for entity_id, reach in sensors.items():
            size = ""
            if reach is not None:
                size = f"{_from_km(reach, unit):.3g} {unit}, "
            names[entity_id] = (
                f"{_entity_name(self.hass, entity_id)} ({size}{entity_id})"
            )
        choice = SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value=entity_id, label=name)
                    for entity_id, name in names.items()
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
        return choice, stored or next(iter(sensors))

    async def async_step_flights(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick the sensor with the aircraft, and what counts as overhead."""
        unit = self.hass.config.units.length_unit
        if (found := self._flight_sensor_choice(unit)) is None:
            return self.async_abort(reason="no_flight_sensors")
        choice, suggested = found
        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Required(CONF_ENTITY_ID): choice,
                vol.Optional(FIELD_RADAR): _number(1, 500, unit, None),
                vol.Required(CONF_ZOOM_IN, default=True): BooleanSelector(),
                vol.Required(
                    FIELD_OVERHEAD,
                    default=round(_from_km(DEFAULT_OVERHEAD_KM, unit), 1),
                ): _number(0, 20, unit, None),
                vol.Required(CONF_ALTITUDE_UNIT, default=ALTITUDE_AUTO): _choice(
                    [ALTITUDE_AUTO, *ALTITUDE_UNITS], "altitude_unit"
                ),
                vol.Required(SECTION_WHEN): _when_section(KIND_FLIGHTS),
            }
        )
        errors: dict[str, str] = {}
        if user_input is None:
            shown = {CONF_TITLE: "Flights", CONF_ENTITY_ID: suggested, **self._data}
            for field, key in FLIGHT_DISTANCES.items():
                if (stored := self._data.get(key)) is not None:
                    shown[field] = float(f"{_from_km(stored, unit):.4g}")
        else:
            shown = _flat(user_input)
            if CONF_TITLE in shown:
                for field, key in FLIGHT_DISTANCES.items():
                    if (given := shown.pop(field, None)) is not None:
                        # Kept in one unit, whatever Home Assistant shows later.
                        shown[key] = round(
                            DistanceConverter.convert(
                                given, unit, UnitOfLength.KILOMETERS
                            ),
                            3,
                        )
                return await self._continue(KIND_FLIGHTS, shown, schema, user_input)
            errors[CONF_TITLE] = "title_needed"
        return self._page_form(
            KIND_FLIGHTS, schema, _in_sections(schema, shown), errors
        )

    def _weather_entity(self) -> str | None:
        """Return the stored weather entity, or the one with the best forecast."""
        if stored := self._data.get(CONF_ENTITY_ID):
            return str(stored)
        found = self.hass.states.async_all(WEATHER_DOMAIN)
        found.sort(key=lambda state: forecast_rank(forecast_kinds(state)))
        return found[0].entity_id if found else None

    async def async_step_rain(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick the weather entity, and what counts as rain."""
        if (suggested := self._weather_entity()) is None:
            return self.async_abort(reason="no_weather")
        unit = self.hass.config.units.accumulated_precipitation_unit
        inches = unit == UnitOfPrecipitationDepth.INCHES
        step, most, digits = (0.01, 1, 2) if inches else (0.1, 20, 1)

        def shown_least(stored: float) -> float:
            given = DistanceConverter.convert(
                stored, UnitOfPrecipitationDepth.MILLIMETERS, unit
            )
            return max(step, round(given, digits))

        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Required(CONF_ENTITY_ID): WEATHER_CHOICE,
                vol.Required(CONF_AHEAD_HOURS, default=DEFAULT_AHEAD_HOURS): _number(
                    1, 48, "h"
                ),
                vol.Required(
                    FIELD_LEAST, default=shown_least(DEFAULT_LEAST_MM)
                ): _number(step, most, unit, step),
                vol.Required(SECTION_WHEN): _when_section(KIND_RAIN),
            }
        )
        errors: dict[str, str] = {}
        if user_input is None:
            shown = {CONF_TITLE: "Rain", CONF_ENTITY_ID: suggested, **self._data}
            if (stored := self._data.get(CONF_LEAST_MM)) is not None:
                shown[FIELD_LEAST] = shown_least(stored)
        else:
            shown = _flat(user_input)
            state = self.hass.states.get(shown[CONF_ENTITY_ID])
            if CONF_TITLE not in shown:
                errors[CONF_TITLE] = "title_needed"
            elif usable(state) is not None and not forecast_kinds(state):
                errors[CONF_ENTITY_ID] = "no_forecast"
            else:
                shown[CONF_AHEAD_HOURS] = int(shown[CONF_AHEAD_HOURS])
                shown[CONF_LEAST_MM] = round(
                    DistanceConverter.convert(
                        shown.pop(FIELD_LEAST),
                        unit,
                        UnitOfPrecipitationDepth.MILLIMETERS,
                    ),
                    3,
                )
                return await self._continue(KIND_RAIN, shown, schema, user_input)
        return self._page_form(KIND_RAIN, schema, _in_sections(schema, shown), errors)

    async def _sees_no_radar(self) -> bool:
        """Return True, once, when no radar is listed for a home that is new here.

        The list is not exact, so this is a word of warning and no refusal.
        """
        if self.source == SOURCE_RECONFIGURE or self._told_no_radar:
            return False
        config = self.hass.config
        covered = await async_is_covered(self.hass, (config.latitude, config.longitude))
        # When nobody knows, there is nothing to say.
        self._told_no_radar = covered is False
        return self._told_no_radar

    async def async_step_rain_map(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask how near rain must be, and whether lightning is drawn."""
        unit = self.hass.config.units.length_unit
        miles = unit != UnitOfLength.KILOMETERS
        has_lightning = bool(find_lightning(self.hass))
        least, most, usual = NEAR_MILES if miles else NEAR_KILOMETRES
        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Required(FIELD_NEAR, default=usual): _number(least, most, unit),
                vol.Required(CONF_LIGHTNING, default=has_lightning): BooleanSelector(),
                vol.Required(SECTION_WHEN): _when_section(KIND_RAIN_MAP),
            }
        )
        errors: dict[str, str] = {}
        if user_input is None:
            shown = {CONF_TITLE: "Rain map", **self._data}
            if (stored := self._data.get(CONF_NEAR_KM)) is not None:
                near = round(_from_km(stored, unit))
                shown[FIELD_NEAR] = max(least, min(most, near))
        else:
            shown = _flat(user_input)
            if CONF_TITLE not in shown:
                errors[CONF_TITLE] = "title_needed"
            elif (
                shown[CONF_LIGHTNING]
                and not has_lightning
                and not self._data.get(CONF_LIGHTNING)
            ):
                errors[CONF_LIGHTNING] = "no_lightning"
            elif await self._sees_no_radar():
                errors["base"] = "no_radar"
            else:
                shown[CONF_NEAR_KM] = round(
                    DistanceConverter.convert(
                        shown.pop(FIELD_NEAR), unit, UnitOfLength.KILOMETERS
                    ),
                    3,
                )
                return await self._continue(KIND_RAIN_MAP, shown, schema, user_input)
        return self._page_form(
            KIND_RAIN_MAP, schema, _in_sections(schema, shown), errors
        )

    async def async_step_clock(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose how to write the time and the date."""
        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Required(
                    CONF_TIME_FORMAT, default=usual_time_format(self.hass)
                ): _choice([TIME_24, TIME_12], "time_format"),
                vol.Required(CONF_DATE_FORMAT, default=DATE_WEEKDAY): _choice(
                    [DATE_WEEKDAY, DATE_DAY_MONTH, DATE_MONTH_DAY], "date_format"
                ),
                vol.Optional(CONF_TEMPERATURE_ENTITY): EntitySelector(
                    EntitySelectorConfig(
                        filter=[
                            THERMOMETER,
                            EntityWithDeviceFilterSelectorConfig(domain=WEATHER_DOMAIN),
                        ]
                    )
                ),
                vol.Required(SECTION_WHEN): _when_section(KIND_CLOCK),
            }
        )
        errors: dict[str, str] = {}
        shown = {CONF_TITLE: "Clock", **self._data}
        if user_input is not None:
            shown = _flat(user_input)
            if CONF_TITLE in shown:
                return await self._continue(KIND_CLOCK, shown, schema, user_input)
            errors[CONF_TITLE] = "title_needed"
        return self._page_form(KIND_CLOCK, schema, _in_sections(schema, shown), errors)

    async def async_step_weather(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick the weather entity, and a thermometer of one's own."""
        if (suggested := self._weather_entity()) is None:
            return self.async_abort(reason="no_weather")
        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Required(CONF_ENTITY_ID): WEATHER_CHOICE,
                vol.Optional(CONF_TEMPERATURE_ENTITY): EntitySelector(
                    EntitySelectorConfig(filter=THERMOMETER)
                ),
                vol.Required(SECTION_WHEN): _when_section(KIND_WEATHER),
            }
        )
        errors: dict[str, str] = {}
        shown = {CONF_TITLE: "Weather", CONF_ENTITY_ID: suggested, **self._data}
        if user_input is not None:
            shown = _flat(user_input)
            if CONF_TITLE in shown:
                return await self._continue(KIND_WEATHER, shown, schema, user_input)
            errors[CONF_TITLE] = "title_needed"
        return self._page_form(
            KIND_WEATHER, schema, _in_sections(schema, shown), errors
        )

    async def async_step_moon(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose the evenings, and whether eclipses count."""
        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Required(CONF_EVENINGS, default=EVENINGS_FULL): _choice(
                    [EVENINGS_FULL, EVENINGS_EVERY], "evenings"
                ),
                vol.Required(CONF_ECLIPSES, default=True): BooleanSelector(),
                vol.Required(
                    CONF_TIME_FORMAT, default=usual_time_format(self.hass)
                ): _choice([TIME_24, TIME_12], "time_format"),
                vol.Required(SECTION_WHEN): _when_section(KIND_MOON),
            }
        )
        errors: dict[str, str] = {}
        shown = self._data or {CONF_TITLE: "Moon", CONF_DWELL: DEFAULT_MOON_SECONDS}
        if user_input is not None:
            shown = _flat(user_input)
            if CONF_TITLE in shown:
                return await self._continue(KIND_MOON, shown, schema, user_input)
            errors[CONF_TITLE] = "title_needed"
        return self._page_form(KIND_MOON, schema, _in_sections(schema, shown), errors)

    async def async_step_photos(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick an album and when to show it."""
        stored = self._data.get(CONF_ALBUM)
        if stored is None and not await async_has_albums(self.hass):
            return self.async_abort(reason="no_photos")
        schema = vol.Schema(
            {
                vol.Required(CONF_TITLE): TextSelector(),
                vol.Required(CONF_ALBUM): MediaSelector(
                    MediaSelectorConfig(accept=["directory"])
                ),
                vol.Required(SECTION_WHEN): _when_section(KIND_PHOTOS),
            }
        )
        errors: dict[str, str] = {}
        shown: Mapping[str, Any] = {CONF_TITLE: "Photos", **self._data}
        if user_input is not None:
            # An album is a mapping too, but no section of the form.
            album = user_input[CONF_ALBUM]
            shown = {
                **_flat({k: v for k, v in user_input.items() if k != CONF_ALBUM}),
                CONF_ALBUM: album,
            }
            if CONF_TITLE not in shown:
                errors[CONF_TITLE] = "title_needed"
            elif stored and stored[CONTENT_ID] == album[CONTENT_ID]:
                # Not looked at again, so the rest can change while it is away.
                shown[CONF_ALBUM_PARENT] = self._data.get(CONF_ALBUM_PARENT)
                return await self._continue(KIND_PHOTOS, shown, schema, user_input)
            else:
                parent = await async_find_parent(self.hass, album)
                if (error := await self._album_error(album[CONTENT_ID])) is None:
                    shown[CONF_ALBUM_PARENT] = parent
                    return await self._continue(KIND_PHOTOS, shown, schema, user_input)
                errors[CONF_ALBUM] = error
        return self._page_form(KIND_PHOTOS, schema, _in_sections(schema, shown), errors)

    async def _album_error(self, media_id: str) -> str | None:
        """Return an error key when no photos can be found there."""
        if media_id.startswith(IMAGE_ENTITIES + "/") or media_id == IMAGE_ENTITIES:
            return "no_pictures"
        try:
            look = await async_look(self.hass, media_id, None)
        except AwayError:
            return "album_away"
        if not look.items:
            return "no_pictures"
        return None if await async_can_load(self.hass, look) else "photos_away"

    def _page_form(
        self,
        kind: str,
        schema: vol.Schema,
        shown: Mapping[str, Any],
        errors: dict[str, str],
        problem: str = "",
    ) -> SubentryFlowResult:
        return self.async_show_form(
            step_id=kind,
            data_schema=self.add_suggested_values_to_schema(schema, shown),
            errors=errors,
            description_placeholders={"problem": problem, "rainviewer": WEBSITE},
        )

    async def _continue(
        self,
        kind: str,
        given: Mapping[str, Any],
        schema: vol.Schema,
        user_input: Mapping[str, Any],
    ) -> SubentryFlowResult:
        """Check the condition, then ask when a job runs."""
        data = dict(given)
        if not data.get(CONF_ONLY_IF):
            data.pop(CONF_ONLY_IF, None)
        else:
            error, problem = "", ""
            try:
                await async_validate(self.hass, data[CONF_ONLY_IF])
            except TriggerConditionError:
                error = "condition_trigger"
            except (vol.Invalid, HomeAssistantError) as err:
                error, problem = "condition_fault", problem_text(err)
            if error:
                return self._page_form(
                    kind, schema, user_input, {"base": error}, problem
                )
        if kind == KIND_PHOTOS:
            # Version 2.2.0 reads this one, so a downgrade shows the same.
            idle = data.get(CONF_HOW_OFTEN) == Often.IDLE
            data[CONF_PHOTOS_WHEN] = PHOTOS_WHEN_IDLE if idle else PHOTOS_IN_TURN
        if data.get(CONF_STATE_ENTITY) == self._data.get(CONF_STATE_ENTITY):
            states = self._data.get(CONF_ACTIVE_STATES)
        else:
            states = None
        self._data = {CONF_KIND: kind, **data}
        if states:
            self._data[CONF_ACTIVE_STATES] = states
        if CONF_STATE_ENTITY in data:
            return await self.async_step_states()
        return self._save()

    async def async_step_states(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask in which states the job runs."""
        entity_id = self._data[CONF_STATE_ENTITY]
        schema = vol.Schema(
            {
                vol.Required(CONF_ACTIVE_STATES): StateSelector(
                    StateSelectorConfig(entity_id=entity_id, multiple=True)
                )
            }
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_ACTIVE_STATES]:
                self._data.update(user_input)
                return self._save()
            errors[CONF_ACTIVE_STATES] = "pick_state"
        return self.async_show_form(
            step_id="states",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._data
            ),
            errors=errors,
            description_placeholders={"job": _entity_name(self.hass, entity_id)},
        )

    def _save(self) -> SubentryFlowResult:
        data = dict(self._data)
        title = data.pop(CONF_TITLE)
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=title,
                data=data,
            )
        return self.async_create_entry(title=title, data=data)
