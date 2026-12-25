"""Constants for the Pixoo Claude integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "pixoo_claude"

SUBENTRY_SENSOR: Final = "monitored_sensor"
SUBENTRY_PAGE: Final = "page"

# Entry data
CONF_NAME: Final = "name"
CONF_IP_ADDRESS: Final = "ip_address"

# Entry options, version 1.1
CONF_CLAUDE_ENABLED: Final = "claude_enabled"
CONF_CLOUD_WHEN_IDLE: Final = "cloud_when_idle"
CONF_INVERT: Final = "invert"
CONF_FLASH_THRESHOLD: Final = "flash_threshold"
CONF_DANCE: Final = "dance"
CONF_PAGE_SECONDS: Final = "page_seconds"
CONF_ALERT_PRIORITY: Final = "alert_priority"
CONF_BARS_PER_PAGE: Final = "bars_per_page"
CONF_SHOW_CLOCK: Final = "show_clock"
# Entry options, version 1.2
CONF_CODEX_ENABLED: Final = "codex_enabled"
CONF_ALERT_SECONDS: Final = "alert_seconds"
CONF_ALERT_COOLDOWN: Final = "alert_cooldown"
CONF_HIGHLIGHTS: Final = "highlights"
CONF_THEME: Final = "theme"
CONF_PAGE_DOTS: Final = "page_dots"
CONF_COMBINE_USAGE: Final = "combine_usage"
# Entry options since 2.4.0
CONF_RUNS_OUT: Final = "runs_out"

DEFAULT_OPTIONS: Final[dict[str, object]] = {
    CONF_CLAUDE_ENABLED: True,
    CONF_CODEX_ENABLED: True,
    CONF_COMBINE_USAGE: False,
    CONF_CLOUD_WHEN_IDLE: False,
    CONF_INVERT: False,
    CONF_FLASH_THRESHOLD: 95,
    CONF_DANCE: False,
    CONF_PAGE_SECONDS: 8,
    CONF_ALERT_PRIORITY: True,
    CONF_ALERT_SECONDS: 60,
    CONF_ALERT_COOLDOWN: 10,
    CONF_HIGHLIGHTS: True,
    CONF_BARS_PER_PAGE: 2,
    CONF_SHOW_CLOCK: True,
    CONF_THEME: "dark",
    CONF_PAGE_DOTS: False,
    CONF_RUNS_OUT: True,
}

# Sensor subentry, version 1.1
CONF_ENTITY_ID: Final = "entity_id"
CONF_LABEL: Final = "label"
CONF_MIN: Final = "min_value"
CONF_MAX: Final = "max_value"
CONF_VALUE_TYPE: Final = "value_type"
CONF_UNIT: Final = "unit"
CONF_THRESHOLD: Final = "threshold"
CONF_ICON: Final = "icon"
CONF_COLOR: Final = "color"
# Sensor subentry, version 1.2
CONF_WIDGET: Final = "widget"
CONF_PRECISION: Final = "precision"
CONF_WARN: Final = "warn"
CONF_CRITICAL: Final = "critical"
CONF_DIRECTION: Final = "direction"
CONF_MARGIN: Final = "margin"
CONF_LEVEL_UNIT: Final = "level_unit"
CONF_HOLD_MINUTES: Final = "hold_minutes"
CONF_ALERT_STATES: Final = "alert_states"
CONF_ZERO_IS_OFF: Final = "zero_is_off"
CONF_HISTORY_HOURS: Final = "history_hours"

VALUE_TYPE_PERCENTAGE: Final = "percentage"
VALUE_TYPE_RAW: Final = "raw"
HIGH_IS_BAD: Final = "high"
LOW_IS_BAD: Final = "low"

DEFAULT_HISTORY_HOURS: Final = 24
HISTORY_POINTS: Final = 60

# Page subentry
CONF_KIND: Final = "kind"
CONF_TITLE: Final = "title"
CONF_DWELL: Final = "dwell"
CONF_HOW_OFTEN: Final = "how_often"
CONF_EVERY_MINUTES: Final = "every_minutes"
CONF_ONLY_IF: Final = "only_if"
# The condition of a page until 2.2.0. Still followed until the page is saved again.
CONF_SHOW_ENTITY: Final = "show_entity"
CONF_SHOW_STATES: Final = "show_states"
CONF_SENSORS: Final = "sensors"
CONF_LAYOUT: Final = "layout"
CONF_METERS: Final = "meters"
CONF_RESET_ENTITY: Final = "reset_entity"
CONF_COUNTS_LEFT: Final = "counts_left"
CONF_STATE_ENTITY: Final = "state_entity"
CONF_ACTIVE_STATES: Final = "active_states"
CONF_PROGRESS_ENTITY: Final = "progress_entity"
CONF_REMAINING_ENTITY: Final = "remaining_entity"
CONF_FINISH_ENTITY: Final = "finish_entity"
CONF_DETAIL_ENTITY: Final = "detail_entity"
CONF_DONE_MINUTES: Final = "done_minutes"

CONF_RADAR_KM: Final = "radar_km"
CONF_OVERHEAD_KM: Final = "overhead_km"
CONF_ALTITUDE_UNIT: Final = "altitude_unit"

CONF_AHEAD_HOURS: Final = "ahead_hours"
CONF_LEAST_MM: Final = "least_mm"

CONF_NEAR_KM: Final = "near_km"
CONF_LIGHTNING: Final = "lightning"

CONF_TEMPERATURE_ENTITY: Final = "temperature_entity"
CONF_TIME_FORMAT: Final = "time_format"
CONF_DATE_FORMAT: Final = "date_format"

CONF_EVENINGS: Final = "evenings"
CONF_ECLIPSES: Final = "eclipses"

CONF_ALBUM: Final = "album"
CONF_ALBUM_PARENT: Final = "album_parent"
# Version 2.2.0 reads this instead of how often.
CONF_PHOTOS_WHEN: Final = "photos_when"

KIND_SENSORS: Final = "sensors"
KIND_USAGE: Final = "usage"
KIND_JOB: Final = "job"
KIND_FLIGHTS: Final = "flights"
KIND_RAIN: Final = "rain"
KIND_RAIN_MAP: Final = "rain_map"
KIND_PHOTOS: Final = "photos"
KIND_CLOCK: Final = "clock"
KIND_WEATHER: Final = "weather"
KIND_MOON: Final = "moon"

TIME_24: Final = "24"
TIME_12: Final = "12"
DATE_WEEKDAY: Final = "weekday"
DATE_DAY_MONTH: Final = "day_month"
DATE_MONTH_DAY: Final = "month_day"

EVENINGS_FULL: Final = "full"
EVENINGS_EVERY: Final = "every"

PHOTOS_IN_TURN: Final = "in_turn"
PHOTOS_WHEN_IDLE: Final = "when_idle"

MAX_PER_PAGE: Final = 4
DEFAULT_EVERY_MINUTES: Final = 10.0
DEFAULT_DONE_MINUTES: Final = 10
DEFAULT_OVERHEAD_KM: Final = 1.0
ALTITUDE_AUTO: Final = "auto"
ALTITUDE_UNITS: Final = ("ft", "m")
DEFAULT_AHEAD_HOURS: Final = 3
DEFAULT_LEAST_MM: Final = 0.3
DEFAULT_NEAR_KM: Final = 30.0
LEAST_NEAR_KM: Final = 15.0
MOST_NEAR_KM: Final = 100.0
DEFAULT_MOON_SECONDS: Final = 30
"""It comes once an evening, so there must be time to see it."""

# Usage pages
MILESTONES: Final = (50, 75, 90, 95, 100)
USAGE_WARN: Final = 75
WEEK_WORTH_SHOWING: Final = 50

CHANNEL_CLOUD: Final = 1
