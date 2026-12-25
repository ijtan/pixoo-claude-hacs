"""Lightning, from the sensors of the Blitzortung integration.

Its distance sensor changes at each strike, and carries the place of the strike as the
attributes ``lat`` and ``lon``. Those are used, because the place can then be seen from
this home, also when that integration looks around another place. Older versions have
no such attributes. For them there is the number itself, with that of the azimuth
sensor, which is written just before it.

The map of Home Assistant gets an entity for each strike, too. They are not used: many
people switch them off or keep them out of their database, as that integration advises.

This is for looking at. It is no storm warning, and Blitzortung does not allow to use it as one.
Where strikes are tells where somebody lives, so nothing of it is logged.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
import math

from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    UnitOfLength,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import DistanceConverter

from .flights import Point, seen_from
from .sources import to_number, usable

LIGHTNING_DOMAIN = "blitzortung"
DISTANCE, AZIMUTH = "-distance", "-azimuth"
"""How the unique ids of the wanted sensors end. The entry id stands before it."""

LASTS = 900.0
"""Seconds a strike is on the map."""
FRESH = 300.0
"""Seconds a strike counts for what the page says."""
MOST = 300
"""Strikes that are kept. A large storm has more, and then the oldest go."""


def find_lightning(hass: HomeAssistant) -> dict[str, str | None]:
    """Return the distance sensors, each with the azimuth sensor that belongs to it."""
    registry = er.async_get(hass)
    found: dict[str, str | None] = {}
    for entity in registry.entities.values():
        if (
            entity.platform == LIGHTNING_DOMAIN
            and entity.domain == "sensor"
            and entity.unique_id.endswith(DISTANCE)
            and entity.disabled_by is None
        ):
            other = entity.unique_id.removesuffix(DISTANCE) + AZIMUTH
            found[entity.entity_id] = registry.async_get_entity_id(
                "sensor", LIGHTNING_DOMAIN, other
            )
    return found


@dataclass(frozen=True, slots=True)
class Bolt:
    """One strike, as seen from home."""

    at: float
    """Clock time."""
    east: float
    north: float
    """Kilometres."""

    @property
    def far(self) -> float:
        """Return the distance from home in kilometres."""
        return math.hypot(self.east, self.north)


class StrikeSource:
    """Remembers the strikes of the last minutes."""

    def __init__(
        self,
        hass: HomeAssistant,
        home: Point,
        reach: float,
        kept: deque[Bolt],
        now: Callable[[], float],
        on_strike: Callable[[], None],
    ) -> None:
        """Go on with what a previous load left in ``kept``."""
        self._hass = hass
        self._home = home
        self._reach = reach
        self._kept = kept
        self._now = now
        self._on_strike = on_strike
        self._sensors: dict[str, str | None] = {}
        self._last: dict[str, object] = {}
        self._stop: CALLBACK_TYPE | None = None

    def start(self) -> None:
        """Begin to listen. Each strike is one change, and the next one hides it.

        This may be called again, for sensors that came later or have a new name.
        """
        sensors = find_lightning(self._hass)
        if self._stop is not None and sensors == self._sensors:
            return
        self.stop()
        self._sensors = sensors
        if not sensors:
            return
        for entity_id in self._sensors:
            if (state := usable(self._hass.states.get(entity_id))) is not None:
                self._read(state)
        self._stop = async_track_state_change_event(
            self._hass, list(self._sensors), self._changed
        )

    def stop(self) -> None:
        """Stop listening."""
        if self._stop is not None:
            self._stop()
            self._stop = None

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if usable(new) is None or new is None:
            return
        if old is not None and old.state == STATE_UNAVAILABLE:
            # The connection is back, and the last strike is told once more.
            self._last[new.entity_id] = self._what(new)
            return
        if self._read(new):
            self._on_strike()

    def _what(self, state: State) -> object:
        """Return what makes a strike differ from the one before."""
        place = state.attributes.get("lat"), state.attributes.get("lon")
        return place if None not in place else state.state

    def _read(self, state: State) -> bool:
        """Take note of a strike. Return True if it is near enough to be shown."""
        what = self._what(state)
        if self._last.get(state.entity_id) == what:
            return False  # only a name or a unit was changed
        self._last[state.entity_id] = what
        if (place := self._place(state)) is None:
            return False
        age = (dt_util.utcnow() - state.last_updated).total_seconds()
        bolt = Bolt(self._now() - max(0.0, age), *place)
        if bolt.far > self._reach or age >= LASTS:
            return False
        # Two sensors may tell of the same strike, and a reload of what is known.
        if any(
            math.dist((bolt.east, bolt.north), (old.east, old.north)) < 0.01
            and abs(bolt.at - old.at) < FRESH
            for old in self._kept
        ):
            return False
        self._kept.append(bolt)
        while len(self._kept) > MOST:
            self._kept.popleft()
        return True

    def _place(self, state: State) -> tuple[float, float] | None:
        """Return how far east and north of home it was, in kilometres."""
        lat = to_number(state.attributes.get("lat"))
        lon = to_number(state.attributes.get("lon"))
        if lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180:
            return seen_from(self._home, (lat, lon))
        far = to_number(state.state)
        other = self._sensors.get(state.entity_id)
        turn = usable(self._hass.states.get(other)) if other else None
        azimuth = to_number(turn.state) if turn else None
        if far is None or azimuth is None:
            return None
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if unit in DistanceConverter.VALID_UNITS:
            far = DistanceConverter.convert(far, unit, UnitOfLength.KILOMETERS)
        angle = math.radians(azimuth)
        return math.sin(angle) * far, math.cos(angle) * far

    def bolts(self, now: float) -> tuple[Bolt, ...]:
        """Return the strikes that are still on the map, oldest first."""
        while self._kept and now - self._kept[0].at >= LASTS:
            self._kept.popleft()
        return tuple(bolt for bolt in self._kept if now - bolt.at < LASTS)
