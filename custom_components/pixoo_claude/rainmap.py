"""The rain map: rain on the radar around home, and lightning.

What is near and how near it is tells where somebody lives. Nothing of it goes into
the log or the diagnostics.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
import logging
import math
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import DistanceConverter

from .const import (
    CONF_LIGHTNING,
    CONF_NEAR_KM,
    DEFAULT_NEAR_KM,
    LEAST_NEAR_KM,
    MOST_NEAR_KM,
)
from .mapview import View
from .pixelkit.canvas import SIZE
from .pixelkit.model import RainMapPage, Strike
from .pixelkit.rainmap import BLANK, MIDDLE, ROWS
from .rain import QUIET_AFTER_NEWS
from .rainradar import Look, Looks, RadarReader
from .sources import Memory, to_number
from .strikes import FRESH, LASTS, Bolt, StrikeSource
from .worldmap import read_ground

_LOGGER = logging.getLogger(__name__)

CLOSE_KM = 10.0
"""A strike within this distance is named also when there is rain."""
LOOK_FOR_SENSORS = 600.0
"""Seconds. The other integration may be set up later, or start later."""


@dataclass(slots=True)
class News:
    """Whether rain was near, and when that was last told."""

    near: bool | None = None
    quiet_until: float = -math.inf


class RainMapSource:
    """Follows the rain and the lightning of one page."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        key: str,
        title: str,
        data: Mapping[str, Any],
        memory: Memory,
        now: Callable[[], float],
        on_update: Callable[[], None],
    ) -> None:
        """Pick up where a previous load left off."""
        self._hass = hass
        self._entry = entry
        self._key = key
        self.title = title
        self._memory = memory
        self._now = now
        self._on_update = on_update
        near = to_number(data.get(CONF_NEAR_KM)) or DEFAULT_NEAR_KM
        self._reach = max(LEAST_NEAR_KM, min(MOST_NEAR_KM, near))
        self._wants_lightning = bool(data.get(CONF_LIGHTNING))
        self._started = False
        self._sensors_due = -math.inf
        self._move()

    def _move(self) -> None:
        """Begin at the place where Home Assistant is now."""
        config = self._hass.config
        self._home = home = (config.latitude, config.longitude)
        view = View(home, self._reach)
        made_from = (home, self._reach)
        keep = self._memory.keep
        self._ground: bytes | None = None
        self._ground_asked = False
        self._view = view
        self.reader = RadarReader(
            self._hass,
            self._entry,
            self.title,
            view,
            keep(f"rain map:{self._key}", made_from, Looks),
            self._now,
            self._on_update,
        )
        self._strikes = StrikeSource(
            self._hass,
            home,
            self._reach,
            keep(f"strikes:{self._key}", made_from, deque),
            self._now,
            self._on_update,
        )
        self._news = keep(f"rain map news:{self._key}", made_from, News)

    def start(self) -> None:
        """Begin to listen for lightning, as soon as somebody looks."""
        self._started = True
        self._sensors_due = -math.inf

    def stop(self) -> None:
        """Stop listening."""
        self._started = False
        self._strikes.stop()

    def observe(self, now: float) -> None:
        """Look at the radar in the background when it is time to."""
        config = self._hass.config
        if (config.latitude, config.longitude) != self._home:
            started = self._started
            self.stop()
            self._move()
            if started:
                self.start()
        if not self._ground_asked:
            self._ground_asked = True
            self._entry.async_create_background_task(
                self._hass, self._async_read_ground(self._view), "pixoo_claude map"
            )
        if self._started and self._wants_lightning and now >= self._sensors_due:
            self._sensors_due = now + LOOK_FOR_SENSORS
            self._strikes.start()
        self.reader.observe(now)

    async def _async_read_ground(self, view: View) -> None:
        try:
            ground = await self._hass.async_add_executor_job(read_ground, view)
        except Exception as err:
            _LOGGER.warning(
                "%s: the map cannot be read, so only rain is shown: %s",
                self.title,
                type(err).__name__,
            )
            ground = BLANK
        if view is self._view:
            self._ground = ground
            self._on_update()

    # The page

    def _look(self) -> Look | None:
        looks = self.reader.looks()
        return looks[-1] if looks else None

    def page(self, now: float) -> RainMapPage | None:
        """Return the page, also when it is dry. None when nobody knows."""
        looks = self.reader.looks()
        bolts = self._strikes.bolts(now) if self._wants_lightning else ()
        if self._ground is None or not (looks or bolts):
            return None
        look = looks[-1] if looks else None
        rain = look.distance if look else None
        fresh = [bolt for bolt in bolts if now - bolt.at < FRESH]
        nearest = min(fresh or bolts, key=lambda bolt: bolt.far, default=None)
        told = nearest is not None and (
            rain is None or (nearest in fresh and nearest.far <= CLOSE_KM)
        )
        unit = self._hass.config.units.length_unit

        def shown(kilometres: float) -> float:
            return DistanceConverter.convert(kilometres, UnitOfLength.KILOMETERS, unit)

        # Rounded, so that the same picture is not drawn again.
        return RainMapPage(
            self.title,
            self._ground,
            look.echoes if look else b"",
            tuple(old.echoes for old in looks[:-1]),
            distance=None
            if rain is None
            else max(1.0, round(shown(rain)))
            if rain
            else 0.0,
            snow=look is not None and look.snow,
            strikes=self._dots(bolts, now),
            strike_distance=max(1.0, round(shown(nearest.far)))
            if told and nearest is not None
            else None,
            star=self._dot(nearest, now) if fresh and nearest is not None else None,
            reach=round(shown(self._reach)),
            unit=str(unit),
        )

    def _dot(self, bolt: Bolt, now: float) -> Strike:
        x, y = MIDDLE
        lamp = self._view.lamp_km
        return Strike(
            math.floor(x + bolt.east / lamp),
            math.floor(y - bolt.north / lamp),
            min(2, int((now - bolt.at) // FRESH)),
        )

    def _dots(self, bolts: tuple[Bolt, ...], now: float) -> tuple[Strike, ...]:
        """Return one strike for each lamp, the youngest there."""
        found: dict[tuple[int, int], Strike] = {}
        for bolt in bolts:
            dot = self._dot(bolt, now)
            if 0 <= dot.x < SIZE and 0 <= dot.y < ROWS:
                old = found.get((dot.x, dot.y))
                if old is None or dot.age < old.age:
                    found[dot.x, dot.y] = dot
        return tuple(found[at] for at in sorted(found))

    # What happened

    def is_news(self, now: float) -> bool:
        """Return True once when rain or snow came near. Lightning never is news.

        Like all events, it does not count when it was so from the start.
        """
        if (look := self._look()) is None:
            return False
        news, before = self._news, self._news.near
        news.near = look.distance is not None
        if not news.near or before is not False or now < news.quiet_until:
            return False
        news.quiet_until = now + QUIET_AFTER_NEWS
        return True

    def is_near(self, _now: float) -> bool | None:
        """Return whether rain or snow is near. None when nobody knows."""
        look = self._look()
        return None if look is None else look.distance is not None

    def next_change(self, now: float) -> float | None:
        """Return when to look again: a new picture is due, or a strike gets old."""
        times = [
            bolt.at + age
            for bolt in self._strikes.bolts(now)
            for age in (FRESH, 2 * FRESH, LASTS)
        ]
        if (due := self.reader.next_change(now)) is not None:
            times.append(due)
        return min((time for time in times if time > now), default=None)
