"""The time, the date and the light of the day, for the clock page."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DATE_FORMAT,
    CONF_TEMPERATURE_ENTITY,
    CONF_TIME_FORMAT,
    DATE_DAY_MONTH,
    DATE_MONTH_DAY,
    TIME_12,
    TIME_24,
)
from .daylight import Daylight, share_of_day
from .pixelkit.model import ClockPage
from .sources import temperature_of

TWELVE_HOUR_COUNTRIES = frozenset(
    {"AU", "BD", "CA", "CO", "EG", "IN", "MY", "NZ", "PH", "PK", "SA", "US"}
)
"""Where most clocks say 4:30 PM. From the Unicode CLDR, large countries only."""


def usual_time_format(hass: HomeAssistant) -> str:
    """Return what to suggest. The choice in a user's profile cannot be read."""
    return TIME_12 if hass.config.country in TWELVE_HOUR_COUNTRIES else TIME_24


def _date_text(local: datetime, order: object) -> str:
    if order == DATE_DAY_MONTH:
        return f"{local.day} {local:%b}"
    if order == DATE_MONTH_DAY:
        return f"{local:%b} {local.day}"
    return f"{local:%a} {local.day}"


class ClockSource:
    """Tells the time for one clock page."""

    def __init__(
        self, hass: HomeAssistant, title: str, data: Mapping[str, Any]
    ) -> None:
        """Read the settings."""
        self._hass = hass
        self.title = title
        self._twelve = data.get(CONF_TIME_FORMAT) == TIME_12
        self._order = data.get(CONF_DATE_FORMAT)
        self.entity_id = str(data.get(CONF_TEMPERATURE_ENTITY) or "")
        self._daylight = Daylight(hass)
        self.minutes = 0
        """Counts the minutes that the page showed. It also rises when summer ends."""

    def page(self, _now: float) -> ClockPage:
        """Return the page for this minute."""
        moment = dt_util.utcnow()
        self.minutes = int(moment.timestamp() // 60)
        local = dt_util.as_local(moment)
        hour, half = local.hour, ""
        if self._twelve:
            hour, half = hour % 12 or 12, "AM" if hour < 12 else "PM"
        temperature = temperature_of(self._hass, self.entity_id)
        return ClockPage(
            self.title,
            time=f"{hour}:{local.minute:02d}",
            half=half,
            date=_date_text(local, self._order),
            passed=share_of_day(moment),
            light=self._daylight.light(local.date()),
            temperature=None if temperature is None else round(temperature, 1),
        )

    def next_change(self, now: float) -> float:
        """Return when the minute that is shown ends, also if that is just past."""
        return now + 60 * (self.minutes + 1) - dt_util.utcnow().timestamp() + 0.05
