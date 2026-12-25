"""What the rain map page is made of."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from .canvas import SIZE

ROWS = 53
"""Rows of the map. The caption is below it."""
MIDDLE = (32, 26)
"""The corner between the four lamps of home: columns and rows before it."""
RING = 15
"""Lamps from home to the ring."""


class Ground(IntEnum):
    """What is below a lamp of the map."""

    WATER = 0
    LAND = 1
    TOWN = 2
    RIVER = 3


class Echo(IntEnum):
    """What the radar sees above a lamp of the map."""

    NONE = 0
    LIGHT = 1
    RAIN = 2
    HEAVY = 3
    SNOW = 4
    HEAVY_SNOW = 5


@dataclass(frozen=True, slots=True)
class Strike:
    """Lightning at one lamp of the map."""

    x: int
    y: int
    age: int = 0
    """0 in the first minutes, then 1, and 2 before it goes."""


@dataclass(frozen=True, slots=True)
class RainMapPage:
    """Rain around home, as the radar sees it."""

    title: str
    """Not drawn. The map needs the room."""
    ground: bytes
    """A ``Ground`` for each lamp, row by row from the north-west."""
    echoes: bytes = b""
    """An ``Echo`` for each lamp. Empty when nobody knows."""
    before: tuple[bytes, ...] = ()
    """The same some time ago, oldest first. They are played before the still."""
    distance: float | None = None
    """To the nearest rain. 0 when it rains here, and None when none is near."""
    snow: bool = False
    """Whether that is snow."""
    strikes: tuple[Strike, ...] = ()
    strike_distance: float | None = None
    """To the nearest strike, when that is what the caption should say."""
    star: Strike | None = None
    """The strike that the caption is about, or the newest one."""
    reach: float = 30
    """Distance from home to the ring."""
    unit: str = "km"


BLANK = bytes(SIZE * ROWS)
"""A map with nothing on it."""
