"""When the sun is up at home."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from homeassistant.const import SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET
from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_event_date, is_up
from homeassistant.util import dt as dt_util

LOOK_AGAIN = timedelta(minutes=5)
DAY_MINUTES = 24 * 60

type Light = tuple[tuple[float, float], ...]
"""Parts of a day, 0 at midnight and 1 at the next."""


def share_of_day(moment: datetime) -> float:
    """Return where a time on the clock at home is between two midnights."""
    local = dt_util.as_local(moment)
    return (60 * local.hour + local.minute) / DAY_MINUTES


class Daylight:
    """Knows about the sun, and works it out only now and then."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start without knowing anything."""
        self._hass = hass
        self._light: tuple[object, Light] | None = None
        self._up: tuple[object, bool] | None = None

    def _place(self) -> tuple[object, ...]:
        config = self._hass.config
        return config.latitude, config.longitude, config.elevation, config.time_zone

    def is_night(self) -> bool:
        """Return True while the sun is down."""
        now = dt_util.utcnow()
        step = int(now.timestamp() // LOOK_AGAIN.total_seconds())
        known = (step, self._place())
        if self._up is None or self._up[0] != known:
            self._up = known, is_up(self._hass, now)
        return not self._up[1]

    def light(self, day: date) -> Light:
        """Return when it is light on a day at home."""
        known = (day, self._place())
        if self._light is None or self._light[0] != known:
            self._light = known, self._find_light(day)
        return self._light[1]

    def _find_light(self, day: date) -> Light:
        rise = get_astral_event_date(self._hass, SUN_EVENT_SUNRISE, day)
        fall = get_astral_event_date(self._hass, SUN_EVENT_SUNSET, day)
        if rise is None or fall is None:
            # Near the poles it stays light or dark for weeks.
            noon = datetime.combine(day, time(12), dt_util.get_default_time_zone())
            return ((0.0, 1.0),) if is_up(self._hass, dt_util.as_utc(noon)) else ()
        # Only the hour counts: far from Greenwich the events are those of the day
        # before or after, which are a minute or two apart.
        start, end = share_of_day(rise), share_of_day(fall)
        return ((start, end),) if start < end else ((0.0, end), (start, 1.0))
