"""Aircraft around home, from the Flightradar24 integration.

Positions arrive about every 20 seconds, in which an airliner moves two
kilometres. So each aircraft is moved along its heading between updates, and the
moment it is overhead is predicted from that.

Nothing in here may be logged or put in diagnostics: positions, bounds and even
distances tell where somebody lives.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
import math
from typing import Any

from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import DistanceConverter

from .const import (
    ALTITUDE_UNITS,
    CONF_ALTITUDE_UNIT,
    CONF_ENTITY_ID,
    CONF_OVERHEAD_KM,
    CONF_RADAR_KM,
    CONF_ZOOM_IN,
    DEFAULT_OVERHEAD_KM,
)
from .pixelkit.model import Airport, Flight, OverheadPage, RadarPage
from .sources import Memory, to_number, usable

FLIGHT_DOMAIN = "flightradar24"
IN_AREA = f"_{FLIGHT_DOMAIN}_in_area"
"""How the unique id of the wanted sensor ends. The entry id stands before it."""

EARTH_KM = 6371.0
KNOT = 1.852 / 3600
"""Kilometres per second."""
DEFAULT_RADAR_KM = 50.0
"""When neither the user nor the sensor says how large the area is."""
HOVERS = 5 * KNOT
"""Below this speed an aircraft counts as standing still in the air."""

MAX_AGE = 90.0
"""Seconds an aircraft is followed without a new position. Some updates get lost."""
RADAR_STEP = 10.0
"""Seconds after which aircraft have moved enough to look again."""
COMING_STEP = 5.0
"""The same while one is coming, as it moves faster on the closer radar."""
ZOOMS = (2, 3, 4, 6, 8, 10, 15, 20, 30, 50, 75, 100, 150, 200, 300, 500)
"""How far the closer radar may reach, in the unit of the page."""
ZOOM_ROOM = 1.1
"""How much farther it reaches than the aircraft is away, so that it is well inside."""
SHORTEST_PASS = 12.0
LONGEST_PASS = 30.0
"""How long one aircraft is shown, however fast or slow it goes by."""
SAME_AGAIN = 600.0
"""Seconds an aircraft must have been gone before it counts as a new pass."""
REST = 120.0
"""Seconds from one takeover to the next, so a busy airport leaves room for pages."""
LEAD = 30.0
"""Seconds before an aircraft is overhead in which the radar shows it coming."""
SHORTEST_LEAD = 5.0
"""With less than this to go, the radar is not worth it."""
LOCAL_KM = 60.0
"""An airport this near is the local one."""

type Point = tuple[float, float]


# The map


def _vector(point: Point) -> tuple[float, float, float]:
    lat, lon = map(math.radians, point)
    return (
        math.cos(lat) * math.cos(lon),
        math.cos(lat) * math.sin(lon),
        math.sin(lat),
    )


def seen_from(home: Point, point: Point) -> tuple[float, float]:
    """Return how many kilometres east and north of home a point is."""
    lat_a, lon_a = map(math.radians, home)
    lat_b, lon_b = map(math.radians, point)
    east = math.cos(lat_b) * math.sin(lon_b - lon_a)
    north = math.cos(lat_a) * math.sin(lat_b) - math.sin(lat_a) * math.cos(
        lat_b
    ) * math.cos(lon_b - lon_a)
    up = math.sin(lat_a) * math.sin(lat_b) + math.cos(lat_a) * math.cos(
        lat_b
    ) * math.cos(lon_b - lon_a)
    flat = math.hypot(east, north)
    if flat == 0:
        return 0.0, 0.0
    far = EARTH_KM * math.atan2(flat, up)
    return east / flat * far, north / flat * far


def read_area(bounds: object) -> tuple[Point, float] | None:
    """Return the middle of "north,south,west,east", and how far it reaches.

    The corners lie on one line through the point the user entered, so the middle
    of that line is exact. The mean of the degrees is kilometres off in a wide area.
    """
    numbers = [to_number(part) for part in str(bounds or "").split(",")]
    if len(numbers) != 4 or None in numbers:
        return None
    north, south, west, east = (number or 0.0 for number in numbers)
    if not (-90 <= south < north <= 90 and -180 <= west <= 180 and -180 <= east <= 180):
        return None
    corners = zip(_vector((south, west)), _vector((north, east)), strict=True)
    x, y, z = (a + b for a, b in corners)
    if (flat := math.hypot(x, y)) == 0:
        return None
    middle = (math.degrees(math.atan2(z, flat)), math.degrees(math.atan2(y, x)))
    return middle, math.hypot(*seen_from(middle, (north, east))) / math.sqrt(2)


# Finding the sensors


def find_sensors(hass: HomeAssistant) -> dict[str, float | None]:
    """Return the usable sensors and the reach of their areas, widest first."""
    found: dict[str, float | None] = {}
    for entity in er.async_get(hass).entities.values():
        if (
            entity.platform == FLIGHT_DOMAIN
            and entity.domain == "sensor"
            and entity.unique_id.endswith(IN_AREA)
            and entity.disabled_by is None
        ):
            state = hass.states.get(entity.entity_id)
            area = read_area(state.attributes.get("bounds")) if state else None
            found[entity.entity_id] = area[1] if area else None
    return dict(sorted(found.items(), key=lambda item: -(item[1] or 0)))


# Following the aircraft


@dataclass(slots=True)
class Track:
    """One aircraft at its last known position."""

    flight: Flight
    point: Point
    at: tuple[float, float]
    """Kilometres east and north of home."""
    speed: tuple[float, float]
    """Kilometres per second east and north."""
    seen: float
    """Clock time of the position."""
    home: str = ""
    """Code of the local airport, if the route starts or ends there."""

    @property
    def hovers(self) -> bool:
        """Whether it may well stay where it is."""
        return math.hypot(*self.speed) < HOVERS

    def where(self, now: float) -> tuple[float, float]:
        """Return where it should be by now."""
        age = max(0.0, now - self.seen)
        return self.at[0] + self.speed[0] * age, self.at[1] + self.speed[1] * age

    def far(self, now: float) -> float:
        """Return the distance from home in kilometres."""
        return math.hypot(*self.where(now))


@dataclass(frozen=True, slots=True)
class Pass:
    """When an aircraft is overhead, in clock time."""

    start: float
    end: float
    miss: float
    """Kilometres between home and its nearest point."""


def predict(track: Track, radius: float) -> Pass | None:
    """Return when an aircraft that keeps its heading is within a radius."""
    (x, y), (vx, vy) = track.at, track.speed
    if track.hovers:
        far = math.hypot(x, y)
        if far > radius:
            return None
        return Pass(track.seen, track.seen + LONGEST_PASS, far)
    speed = math.hypot(vx, vy)
    nearest = -(x * vx + y * vy) / speed**2
    miss = math.hypot(x + vx * nearest, y + vy * nearest)
    if miss > radius:
        return None
    half = math.sqrt(radius**2 - miss**2) / speed
    half = min(LONGEST_PASS / 2, max(SHORTEST_PASS / 2, half))
    middle = track.seen + nearest
    return Pass(middle - half, middle + half, miss)


@dataclass(slots=True)
class Passes:
    """What was shown on one panel, so that nothing is shown twice."""

    last_near: dict[str, float] = field(default_factory=dict)
    """Aircraft that had their turn, and when they were last overhead."""
    rest_until: float = float("-inf")
    radar_rest_until: float = float("-inf")


def _text(data: Mapping[str, Any], *keys: str) -> str:
    """Return the first of these fields that says something."""
    for key in keys:
        text = str(data.get(key) or "").strip()
        if text and text.casefold() not in ("n/a", "none", "null", "unknown"):
            return text
    return ""


def _point(data: Mapping[str, Any], prefix: str = "") -> Point | None:
    lat = to_number(data.get(f"{prefix}latitude"))
    lon = to_number(data.get(f"{prefix}longitude"))
    if lat is None or lon is None or not (abs(lat) <= 90 and abs(lon) <= 180):
        return None
    return lat, lon


def _on_ground(data: Mapping[str, Any]) -> bool:
    flag = to_number(data.get("on_ground"))
    if flag is None:
        altitude = to_number(data.get("altitude"))
        return altitude is not None and altitude <= 0
    return flag != 0


def _airport(data: Mapping[str, Any], end: str) -> Airport:
    return Airport(
        _text(data, f"airport_{end}_code_iata", f"airport_{end}_code_icao"),
        _text(data, f"airport_{end}_city", f"airport_{end}_name"),
    )


class FlightSource:
    """Follows the aircraft of one flights page."""

    def __init__(
        self,
        hass: HomeAssistant,
        key: str,
        title: str,
        data: Mapping[str, Any],
        memory: Memory,
    ) -> None:
        """Pick up where a previous load left off."""
        self._hass = hass
        self.title = title
        self.entity_id = str(data.get(CONF_ENTITY_ID) or "")
        self._radar_km = to_number(data.get(CONF_RADAR_KM))
        self._zoom_in = bool(data.get(CONF_ZOOM_IN, True))
        radius = to_number(data.get(CONF_OVERHEAD_KM))
        self._radius = DEFAULT_OVERHEAD_KM if radius is None else max(0.0, radius)
        self._altitude_choice = str(data.get(CONF_ALTITUDE_UNIT))
        self._tracks: dict[str, Track] = memory.keep(
            f"flights:{key}", self.entity_id, dict
        )
        self._passes = memory.keep("passes", None, Passes)
        self._state: State | None = None
        self._reach = DEFAULT_RADAR_KM

    @property
    def _unit(self) -> str:
        """Return the unit of distances. Home Assistant can change it at any time."""
        return self._hass.config.units.length_unit

    @property
    def _altitude_unit(self) -> str:
        if self._altitude_choice in ALTITUDE_UNITS:
            return self._altitude_choice
        # Also for pages from before there was a choice.
        return "m" if self._unit == UnitOfLength.KILOMETERS else "ft"

    # Reading the sensor

    def observe(self, now: float) -> bool:
        """Take note of the newest positions. False when the sensor is away."""
        state = usable(self._hass.states.get(self.entity_id))
        flights = state.attributes.get("flights") if state else None
        if state is None or not isinstance(flights, list | tuple):
            self._state = None
            self._tracks.clear()
            return False
        if state is not self._state:
            self._state = state
            self._read(state, flights, now)
        self._forget(now)
        return True

    def _read(self, state: State, flights: Iterable[object], now: float) -> None:
        config = self._hass.config
        area = read_area(state.attributes.get("bounds"))
        home, reach = area or ((config.latitude, config.longitude), DEFAULT_RADAR_KM)
        self._reach = self._radar_km or reach
        # The sensor writes a state only when something moved, so this is its age.
        age = max(0.0, (dt_util.utcnow() - state.last_updated).total_seconds())
        tracks: dict[str, Track] = {}
        for number, data in enumerate(flights):
            if not isinstance(data, Mapping) or _on_ground(data):
                continue
            if (point := _point(data)) is None:
                continue
            # Without any name it can still be drawn. It is never overhead.
            key = _text(data, "id", "callsign", "aircraft_registration") or f"?{number}"
            track = self._track(data, home, point, now - age)
            old = self._tracks.get(key)
            if old is not None and old.point == point and not track.hovers:
                # The feed repeats a position until it hears from the aircraft again.
                track.seen = old.seen
            tracks[key] = track
        self._tracks.clear()
        self._tracks.update(tracks)

    def _track(
        self, data: Mapping[str, Any], home: Point, point: Point, seen: float
    ) -> Track:
        heading = to_number(data.get("heading"))
        knots = to_number(data.get("ground_speed"))
        speed = (0.0, 0.0)
        if heading is not None and knots is not None and 0 < knots < 2000:
            turn = math.radians(heading)
            speed = (math.sin(turn) * knots * KNOT, math.cos(turn) * knots * KNOT)
        flight = Flight(
            number=_text(data, "flight_number"),
            callsign=_text(data, "callsign", "aircraft_registration"),
            airline=_text(data, "airline_short", "airline"),
            airline_code=_text(data, "airline_iata"),
            aircraft_code=_text(data, "aircraft_code"),
            aircraft=_text(data, "aircraft_model"),
            origin=_airport(data, "origin"),
            destination=_airport(data, "destination"),
            altitude_ft=to_number(data.get("altitude")),
            climb_fpm=to_number(data.get("vertical_speed")),
            heading=heading,
        )
        return Track(
            flight, point, seen_from(home, point), speed, seen, _local(data, home)
        )

    def _forget(self, now: float) -> None:
        """Keep an aircraft on the list while it is near, and drop old ones."""
        near = self._passes.last_near
        for key, track in self._airborne(now):
            if key in near and track.far(now) <= self._radius:
                near[key] = now
        for key in [key for key, last in near.items() if now - last >= SAME_AGAIN]:
            del near[key]

    def _airborne(self, now: float) -> Iterator[tuple[str, Track]]:
        """Return the aircraft whose position is not too old."""
        for key, track in self._tracks.items():
            if now - track.seen < MAX_AGE:
                yield key, track

    # The radar

    def _shown(self, kilometres: float) -> float:
        return DistanceConverter.convert(
            kilometres, UnitOfLength.KILOMETERS, self._unit
        )

    def radar(
        self, now: float, aircraft: str = "", zoom: float | None = None
    ) -> RadarPage | None:
        """Return the page, also with a clear sky. None when nobody knows.

        The aircraft that is coming is the one it names. A zoom is how far the
        radar reaches then, in the unit of the page.
        """
        if not self.observe(now):
            return None
        reach = self._shown(self._reach)
        if zoom is not None:
            reach = min(reach, zoom)
        if (track := self._tracks.get(aircraft)) is not None:
            # Never leave out the one it is about: the range may be chosen small, and
            # an update may put it farther away than it was thought to be.
            far = self._shown(track.far(now))
            reach = reach if far <= reach else _closest(far)
        flights = []
        for key, track in self._airborne(now):
            east, north = track.where(now)
            if self._shown(far := math.hypot(east, north)) > reach:
                continue
            flights.append(
                replace(
                    track.flight,
                    # Rounded, so that the same picture is not drawn again.
                    distance=round(self._shown(far), 1),
                    bearing=round(math.degrees(math.atan2(east, north))) % 360,
                    altitude_ft=None,
                    climb_fpm=None,
                    coming=key == aircraft,
                )
            )
        return RadarPage(self.title, tuple(flights), round(reach, 1), self._unit)

    def zoom(self, aircraft: str, now: float) -> float | None:
        """Return how far the radar reaches while this aircraft comes.

        It is chosen once. Would it follow the aircraft, that seemed to stand still.
        """
        track = self._tracks.get(aircraft)
        if not self._zoom_in or track is None:
            return None
        return _closest(self._shown(track.far(now)))

    # Overhead

    def _expected(self, now: float) -> Iterator[tuple[Pass, str, Track]]:
        """Return the passes that are not over and were not shown."""
        if self._radius <= 0:
            return
        for key, track in self._airborne(now):
            if key.startswith("?") or key in self._passes.last_near:
                continue
            crossing = predict(track, self._radius)
            if crossing is not None and now < crossing.end:
                yield crossing, key, track

    def overhead(self, now: float) -> tuple[str, float, OverheadPage] | None:
        """Return the aircraft that is overhead now, and until when to show it."""
        if now < self._passes.rest_until:
            return None
        crossing, key, track = min(
            (item for item in self._expected(now) if item[0].start <= now),
            key=lambda item: item[0].miss,
            default=(None, "", None),
        )
        if crossing is None or track is None:
            return None
        page = OverheadPage(self.title, track.flight, track.home, self._altitude_unit)
        return key, max(crossing.end, now + SHORTEST_PASS / 2), page

    def coming(self, now: float) -> str | None:
        """Return the next aircraft that will be overhead soon enough to announce."""
        if now < max(self._passes.rest_until, self._passes.radar_rest_until):
            return None
        soon = [
            (crossing.start, key)
            for crossing, key, _ in self._expected(now)
            if now + SHORTEST_LEAD <= crossing.start <= now + LEAD
        ]
        return min(soon, default=(0.0, None))[1]

    def still_comes(self, key: str, now: float) -> bool:
        """Return whether an aircraft on the radar is still on its way.

        Each update moves the moment a little, which is no reason to leave.
        """
        return any(
            key == other and crossing.start <= now + 2 * LEAD
            for crossing, other, _ in self._expected(now)
        )

    def radar_shown(self, now: float) -> None:
        """Do not announce another one for some time, also if this one turns away."""
        self._passes.radar_rest_until = now + REST

    def gave_way(self, key: str, now: float) -> None:
        """Do not show this pass any more, because something else went first."""
        self._passes.last_near[key] = now

    def overhead_page(self, key: str, before: OverheadPage) -> OverheadPage:
        """Return the page with the newest facts, or as it was when it left."""
        track = self._tracks.get(key)
        page = replace(before, altitude_unit=self._altitude_unit)
        return replace(page, flight=track.flight) if track else page

    def was_shown(self, key: str, now: float) -> None:
        """Do not show this pass again, and give the pages some time."""
        self._passes.last_near[key] = now
        self._passes.rest_until = now + REST

    def next_change(self, now: float) -> float | None:
        """Return when to look again: aircraft move, and one may be overhead."""
        if next(self._airborne(now), None) is None:
            return None
        times = [now + RADAR_STEP]
        for crossing, _, _ in self._expected(now):
            if self._zoom_in and crossing.start - LEAD <= now < crossing.start:
                times.append(now + COMING_STEP)
            start = max(crossing.start, self._passes.rest_until)
            if now < start < crossing.end:
                times.append(start)
            if (lead := crossing.start - LEAD) > now:
                times.append(lead)
        return min(times)


def _closest(far: float) -> float:
    """Return the reach of the closest radar that shows something this far away."""
    room = far * ZOOM_ROOM
    return next((zoom for zoom in ZOOMS if zoom >= room), room)


def _local(data: Mapping[str, Any], home: Point) -> str:
    """Return the code of the airport at this end of the route, if there is one."""
    ends = []
    for end in ("origin", "destination"):
        point = _point(data, f"airport_{end}_")
        code = _airport(data, end).code
        if point is not None and code:
            ends.append((math.hypot(*seen_from(home, point)), code))
    far, code = min(ends, default=(math.inf, ""))
    return code if far <= LOCAL_KM else ""
