"""Where things are on the rain map. Only mathematics.

Home is in the middle, north is up, and a lamp is as many kilometres everywhere. So
distance and direction from home are true, in Quito as in Tromsø. The tiles of the
radar are not like that: they are Mercator maps, whose scale changes with latitude.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass
from functools import cached_property
import math

from .flights import EARTH_KM, Point, seen_from
from .pixelkit.canvas import SIZE
from .pixelkit.rainmap import MIDDLE, RING, ROWS

TILE = 256
"""Pixels along each side of a tile."""
MOST_ZOOM = 7
"""The provider has nothing finer."""
EQUATOR_KM = 2 * math.pi * EARTH_KM
MERCATOR_END = 85.05
"""Degrees. There are no tiles beyond."""
SPOTS = ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75))
"""Where in a lamp the radar is looked up."""


def place_at(home: Point, east: float, north: float) -> Point:
    """Return the place that is so many kilometres east and north of home."""
    far = math.hypot(east, north) / EARTH_KM
    if far == 0:
        return home
    lat, lon = map(math.radians, home)
    turn = math.atan2(east, north)
    sine = math.sin(lat) * math.cos(far) + math.cos(lat) * math.sin(far) * math.cos(
        turn
    )
    there = math.asin(max(-1.0, min(1.0, sine)))
    along = lon + math.atan2(
        math.sin(turn) * math.sin(far) * math.cos(lat),
        math.cos(far) - math.sin(lat) * math.sin(there),
    )
    return math.degrees(there), (math.degrees(along) + 540) % 360 - 180


@dataclass(frozen=True, slots=True, order=True)
class Tile:
    """The address of a tile."""

    zoom: int
    x: int
    y: int


@dataclass(frozen=True)
class View:
    """The part of the world around a home that the panel shows."""

    home: Point
    reach: float
    """Kilometres from home to the ring."""

    @property
    def lamp_km(self) -> float:
        """Return how many kilometres a lamp is."""
        return self.reach / RING

    def place(self, x: float, y: float) -> Point:
        """Return the latitude and longitude of a spot on the panel."""
        return place_at(
            self.home,
            (x - MIDDLE[0]) * self.lamp_km,
            (MIDDLE[1] - y) * self.lamp_km,
        )

    def lamp(self, point: Point) -> tuple[float, float]:
        """Return the spot on the panel of a latitude and longitude."""
        east, north = seen_from(self.home, point)
        return MIDDLE[0] + east / self.lamp_km, MIDDLE[1] - north / self.lamp_km

    @cached_property
    def zoom(self) -> int:
        """Return the zoom at which a pixel is finer than a lamp."""
        around = EQUATOR_KM * math.cos(math.radians(self.home[0]))
        wanted = math.log2(max(1e-9, around) / TILE / (0.7 * self.lamp_km))
        return max(0, min(MOST_ZOOM, math.ceil(wanted)))

    def pixel(self, point: Point) -> tuple[int, int] | None:
        """Return the pixel of a place, counted over all tiles of the world."""
        lat, lon = point
        if abs(lat) > MERCATOR_END:
            return None
        size = TILE << self.zoom
        north = math.asinh(math.tan(math.radians(lat))) / math.pi
        x = int((lon + 180) / 360 * size) % size
        return x, min(size - 1, max(0, int((1 - north) / 2 * size)))

    def pixel_place(self, x: int, y: int) -> Point:
        """Return the middle of a pixel."""
        size = TILE << self.zoom
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 0.5) / size))))
        return lat, (x + 0.5) / size * 360 - 180

    @cached_property
    def _lookup(self) -> tuple[tuple[Tile, ...], array[int]]:
        pixels = [
            self.pixel(self.place(x + dx, y + dy))
            for y in range(ROWS)
            for x in range(SIZE)
            for dx, dy in SPOTS
        ]
        found = sorted({(x // TILE, y // TILE) for x, y in filter(None, pixels)})
        start = {at: number * TILE * TILE for number, at in enumerate(found)}
        spots = array(
            "l",
            (
                -1
                if pixel is None
                else start[pixel[0] // TILE, pixel[1] // TILE]
                + pixel[1] % TILE * TILE
                + pixel[0] % TILE
                for pixel in pixels
            ),
        )
        return tuple(Tile(self.zoom, x, y) for x, y in found), spots

    @property
    def tiles(self) -> tuple[Tile, ...]:
        """Return the tiles that this view needs, one to four of them.

        The first time this takes a while, so it is no work for the event loop.
        """
        return self._lookup[0]

    @property
    def spots(self) -> array[int]:
        """Return the pixels to look at, ``SPOTS`` for each lamp, row by row.

        They are counted through all ``tiles``. Where there is no tile it is -1.
        """
        return self._lookup[1]
