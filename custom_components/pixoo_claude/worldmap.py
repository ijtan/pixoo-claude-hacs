"""The map below the rain: water, land, towns and rivers around home.

It comes from a file of this integration, ``world.map``, so nobody is asked and
nothing is told. The data is Natural Earth, which is in the public domain, made small
by ``scripts/build_world_map.py``.

The file has a head, where each cell starts, and the cells. A cell is 5 by 5 degrees
and packed on its own, so only a few kilobytes are read. In it are outlines, to be
painted one after the other, and rivers. Each is a kind, how many points, and the
steps from point to point, from the south-west corner of the cell on.

What is drawn here tells where somebody lives. It must not be logged.
"""

from __future__ import annotations

from collections.abc import Iterator
from itertools import pairwise
import math
from pathlib import Path
import struct
import zlib

from PIL import Image, ImageDraw

from .flights import Point
from .mapview import View
from .pixelkit.canvas import SIZE
from .pixelkit.model import Ground
from .pixelkit.rainmap import ROWS

FILE = Path(__file__).with_name("world.map")
MAGIC = b"PXMAP1"
CELL = 5
"""Degrees along each side."""
UNITS = 1250
"""Steps along each side: about 450 metres."""
COLUMNS, LINES = 360 // CELL, 180 // CELL
WATER, LAND, COUNTRY, TOWN, RIVER = range(5)

FINER = 4
"""Outlines are painted this much larger, to see how full each lamp is."""
LONGEST_EDGE = UNITS // 10
"""Longer lines are bent when the globe is made flat, so they get more points."""
SMALL = 3
"""Lamps. An island below this size must not get lost between them."""


def _cells(view: View) -> set[int]:
    """Return the cells that a view touches."""
    found = set()
    for x in range(0, SIZE + 1, 4):
        for y in (*range(0, ROWS, 4), ROWS):
            lat, lon = view.place(x, y)
            row = min(LINES - 1, int((lat + 90) // CELL))
            found.add(row * COLUMNS + int((lon + 180) // CELL) % COLUMNS)
    return found


def _numbers(data: bytes) -> Iterator[int]:
    """Return the numbers of a cell. They have 7 bits in each byte."""
    value = shift = 0
    for byte in data:
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            yield value
            value = shift = 0


def _signed(value: int) -> int:
    return -(value + 1) // 2 if value & 1 else value // 2


def _between(a: tuple[int, int], b: tuple[int, int]) -> Iterator[tuple[float, float]]:
    """Return the way from one point to the next, without the first."""
    parts = max(abs(b[0] - a[0]), abs(b[1] - a[1])) // LONGEST_EDGE + 1
    for part in range(1, parts + 1):
        yield a[0] + (b[0] - a[0]) * part / parts, a[1] + (b[1] - a[1]) * part / parts


def _shapes(data: bytes, cell: int) -> Iterator[tuple[int, list[Point]]]:
    """Return the kind and the points, in degrees, of all that is in a cell."""
    south, west = cell // COLUMNS * CELL - 90, cell % COLUMNS * CELL - 180
    numbers = _numbers(data)
    for kind in numbers:
        x = y = 0
        steps = []
        for _ in range(_signed(next(numbers))):
            x += _signed(next(numbers))
            y += _signed(next(numbers))
            steps.append((x, y))
        if kind == RIVER:
            way: list[tuple[float, float]] = list(steps[:1])
        else:
            way = []
            steps.append(steps[0])  # an outline goes back to where it began
        for a, b in pairwise(steps):
            way += _between(a, b)
        yield (
            kind,
            [(south + y * CELL / UNITS, west + x * CELL / UNITS) for x, y in way],
        )


def _read_cells(cells: set[int]) -> dict[int, bytes]:
    with FILE.open("rb") as file:
        if file.read(len(MAGIC)) != MAGIC:
            raise ValueError("not a map")
        starts = struct.unpack(
            f"<{COLUMNS * LINES + 1}I", file.read(4 * (COLUMNS * LINES + 1))
        )
        base = file.tell()
        result = {}
        for cell in sorted(cells):
            if size := starts[cell + 1] - starts[cell]:
                file.seek(base + starts[cell])
                result[cell] = zlib.decompress(file.read(size))
        return result


def read_ground(view: View) -> bytes:
    """Return what is below each lamp of the map, row by row. Reads a file."""
    size = (SIZE * FINER, ROWS * FINER)
    surface = Image.new("L", size)
    towns = Image.new("L", size)
    rivers = Image.new("L", (SIZE, ROWS))
    paint, paint_town, paint_river = map(ImageDraw.Draw, (surface, towns, rivers))
    islets = []
    for cell, data in _read_cells(_cells(view)).items():
        for kind, points in _shapes(data, cell):
            flat = [view.lamp(point) for point in points]
            if kind == RIVER:
                paint_river.line(flat, fill=255)
                continue
            large = [(x * FINER, y * FINER) for x, y in flat]
            if kind in (COUNTRY, TOWN):
                paint_town.polygon(large, fill=255 if kind == TOWN else 0)
                continue
            paint.polygon(large, fill=255 if kind == LAND else 0)
            if kind == LAND:
                xs, ys = zip(*flat, strict=True)
                if max(max(xs) - min(xs), max(ys) - min(ys)) < SMALL:
                    middle = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
                    islets.append((math.floor(middle[0]), math.floor(middle[1])))

    box = Image.Resampling.BOX
    land = surface.resize((SIZE, ROWS), box).tobytes()
    town = towns.resize((SIZE, ROWS), box).tobytes()
    river = rivers.tobytes()
    ground = bytearray(
        Ground.WATER
        if land[at] < 128
        else Ground.RIVER
        if river[at]
        else Ground.TOWN
        if town[at] >= 128
        else Ground.LAND
        for at in range(SIZE * ROWS)
    )
    for x, y in islets:
        around = [
            (i, j)
            for i in range(max(0, x - 1), min(SIZE, x + 2))
            for j in range(max(0, y - 1), min(ROWS, y + 2))
        ]
        if (x, y) in around and all(
            ground[j * SIZE + i] == Ground.WATER for i, j in around
        ):
            ground[y * SIZE + x] = Ground.LAND
    return bytes(ground)
