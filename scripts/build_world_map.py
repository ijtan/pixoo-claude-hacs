"""Make the small world map of the rain map page from Natural Earth.

Natural Earth is in the public domain, see
https://www.naturalearthdata.com/about/terms-of-use/. Its files are not part of this
project. Download them once and run this again, for a newer version or other limits::

    python scripts/build_world_map.py folder-with-zip-files

``--get`` downloads the files that are missing in that folder.

The map has cells of 5 by 5 degrees that can each be read alone. The format is
explained in ``custom_components/pixoo_claude/worldmap.py``, which reads it.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Iterator
from itertools import pairwise
import math
from pathlib import Path
import struct
import urllib.request
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "custom_components" / "pixoo_claude" / "world.map"

SOURCE = "https://naciscdn.org/naturalearth/10m"
LAND = ("physical/ne_10m_land", "physical/ne_10m_minor_islands")
LAKES = ("physical/ne_10m_lakes",)
TOWNS = ("cultural/ne_10m_urban_areas",)
RIVERS = (
    "physical/ne_10m_rivers_lake_centerlines",
    "physical/ne_10m_rivers_europe",
    "physical/ne_10m_rivers_north_america",
    "physical/ne_10m_rivers_australia",
)

MAGIC = b"PXMAP1"
CELL = 5
"""Degrees."""
UNITS = 1250
"""Steps along the side of a cell: about 450 metres."""
WATER, LAND_KIND, COUNTRY, TOWN, RIVER = range(5)

FINE, ROUGH, LINES = 0.005, 0.008, 0.01
"""How far a simpler outline may be off, in degrees of latitude."""
LEAST_LAKE_KM2 = 10
LEAST_TOWN_KM2 = 10
SOUTH_END = -60
"""Antarctica has no weather radar, and a long coast."""

type Point = tuple[float, float]
type Line = list[Point]


def read_shapes(path: Path) -> Iterator[list[Line]]:
    """Return the parts of each polygon or line of a zipped shapefile."""
    with ZipFile(path) as archive:
        name = next(name for name in archive.namelist() if name.endswith(".shp"))
        data = archive.read(name)
    at = 100
    while at < len(data):
        (size,) = struct.unpack_from(">i", data, at + 4)
        body = data[at + 8 : at + 8 + 2 * size]
        at += 8 + 2 * size
        if struct.unpack_from("<i", body)[0] == 0:
            continue
        parts, count = struct.unpack_from("<2i", body, 36)
        starts = struct.unpack_from(f"<{parts}i", body, 44)
        flat = struct.unpack_from(f"<{2 * count}d", body, 44 + 4 * parts)
        points = list(zip(flat[::2], flat[1::2], strict=True))
        ends = (*starts[1:], count)
        yield [points[a:b] for a, b in zip(starts, ends, strict=True)]


def signed_area(ring: Line) -> float:
    """Return square degrees. An outline is negative and a hole is positive."""
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise(ring)) / 2


def square_km(ring: Line) -> float:
    """Return about how large a ring is."""
    shrink = math.cos(math.radians(ring[len(ring) // 2][1]))
    return abs(signed_area(ring)) * 111.2**2 * shrink


def simplify(line: Line, off: float) -> Line:
    """Leave out points that make no difference (Douglas and Peucker)."""
    if len(line) < 3:
        return line
    shrink = max(0.05, math.cos(math.radians(line[0][1])))
    flat = [(x * shrink, y) for x, y in line]
    first = flat[0]
    last = len(line) - 1
    if line[0] == line[-1]:
        far = max(range(last), key=lambda i: math.dist(flat[i], first))
        kept, spans = {0, far, last}, [(0, far), (far, last)]
    else:
        kept, spans = {0, last}, [(0, last)]
    while spans:
        a, b = spans.pop()
        (ax, ay), (bx, by) = flat[a], flat[b]
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        worst, where = off * off, 0
        for i in range(a + 1, b):
            px, py = flat[i][0] - ax, flat[i][1] - ay
            t = min(1.0, max(0.0, (px * dx + py * dy) / length)) if length else 0.0
            miss = (px - t * dx) ** 2 + (py - t * dy) ** 2
            if miss > worst:
                worst, where = miss, i
        if where:
            kept.add(where)
            spans += [(a, where), (where, b)]
    return [line[i] for i in sorted(kept)]


def halve(ring: Line, axis: int, edge: float, side: int) -> list[Line]:
    """Return the pieces of a ring that are on one side of a line.

    Each piece stands alone. One long outline that runs back and forth along the edge
    would be simpler to make, but leaves a thin line there when it is painted.
    """

    def inside(point: Point) -> bool:
        return (point[axis] - edge) * side >= 0

    start = next((i for i, point in enumerate(ring) if not inside(point)), None)
    if start is None:
        return [ring]
    ring = ring[start:] + ring[:start]
    chains: list[Line] = []
    for a, b in pairwise((*ring, ring[0])):
        if inside(a) != inside(b):
            part = (edge - a[axis]) / (b[axis] - a[axis])
            other = a[1 - axis] + part * (b[1 - axis] - a[1 - axis])
            crossing = (edge, other) if axis == 0 else (other, edge)
            if inside(b):
                chains.append([crossing])
            else:
                chains[-1].append(crossing)
        if inside(b):
            chains[-1].append(b)
    # Along the edge, inside and outside of the ring take turns.
    flat = sorted(
        (chain[end][1 - axis], index, end)
        for index, chain in enumerate(chains)
        for end in (0, -1)
    )
    partner = {}
    for one, two in zip(flat[::2], flat[1::2], strict=True):
        partner[one[1:]], partner[two[1:]] = two[1:], one[1:]
    pieces = []
    left = set(range(len(chains)))
    while left:
        first = index = min(left)
        piece: Line = []
        end = -1
        while True:
            left.discard(index)
            piece += chains[index] if end == -1 else chains[index][::-1]
            index, end = partner[index, end]
            end = -1 if end == 0 else 0
            if index == first:
                break
        pieces.append(piece)
    return pieces


def between(rings: list[Line], axis: int, low: float) -> list[Line]:
    """Return the pieces of some rings in one row or column of cells."""
    above = [piece for ring in rings for piece in halve(ring, axis, low, 1)]
    return [piece for ring in above for piece in halve(ring, axis, low + CELL, -1)]


def cells_of(low: float, high: float, start: float) -> range:
    """Return the numbers of the cells between two degrees."""
    return range(
        int((low - start) // CELL),
        int(min(-start * 2 - 1e-9, high - start) // CELL) + 1,
    )


def cut_ring(ring: Line) -> Iterator[tuple[tuple[int, int], Line]]:
    """Return the pieces of a ring in each cell."""
    for column in cells_of(min(x for x, _ in ring), max(x for x, _ in ring), -180):
        strips = between([ring], 0, column * CELL - 180)
        heights = [y for strip in strips for _, y in strip]
        if not heights:
            continue
        for row in cells_of(min(heights), max(heights), -90):
            for piece in between(strips, 1, row * CELL - 90):
                yield (column, row), piece


def cut_line(line: Line) -> Iterator[tuple[tuple[int, int], Line]]:
    """Return the parts of a line, each in the cell where it is (nearly) inside."""
    here: tuple[int, int] | None = None
    run: Line = []
    for a, b in pairwise(line):
        x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        cell = int((x + 180) // CELL), int((y + 90) // CELL)
        if cell != here:
            if here is not None:
                yield here, run
            here, run = cell, [a]
        run.append(b)
    if here is not None:
        yield here, run


def number(value: int) -> bytes:
    """Write a number, 7 bits in each byte, with the sign in the last bit."""
    value = value * 2 if value >= 0 else -value * 2 - 1
    result = bytearray()
    while value > 127:
        result.append(value & 127 | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def packed(kind: int, cell: tuple[int, int], points: Line) -> bytes:
    """Write one outline or line, as steps from point to point."""
    west, south = cell[0] * CELL - 180, cell[1] * CELL - 90
    steps = [
        (round((x - west) * UNITS / CELL), round((y - south) * UNITS / CELL))
        for x, y in points
    ]
    steps = [step for i, step in enumerate(steps) if i == 0 or step != steps[i - 1]]
    if kind != RIVER and len(set(steps)) < 3:
        # An islet that is smaller than a step is still an islet.
        x, y = steps[0]
        steps = [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1)]
    if len(steps) < 2:
        return b""
    result = bytearray([kind]) + number(len(steps))
    before = (0, 0)
    for x, y in steps:
        result += number(x - before[0]) + number(y - before[1])
        before = (x, y)
    return bytes(result)


def build(folder: Path) -> bytes:
    """Return the whole map."""

    def shapes(names: tuple[str, ...]) -> Iterator[Line]:
        for name in names:
            for parts in read_shapes(folder / f"{name.rsplit('/')[-1]}.zip"):
                yield from parts

    def outline(ring: Line, inside: int, outside: int) -> int:
        return inside if signed_area(ring) < 0 else outside

    surfaces = [
        (outline(ring, LAND_KIND, WATER), ring)
        for ring in shapes(LAND)
        if max(y for _, y in ring) > SOUTH_END
    ]
    surfaces += [
        (outline(ring, WATER, LAND_KIND), ring)
        for ring in shapes(LAKES)
        if square_km(ring) >= LEAST_LAKE_KM2
    ]
    towns = [
        (outline(ring, TOWN, COUNTRY), ring)
        for ring in shapes(TOWNS)
        if square_km(ring) >= LEAST_TOWN_KM2
    ]
    cells: dict[tuple[int, int], bytearray] = defaultdict(bytearray)
    for group, off in ((surfaces, FINE), (towns, ROUGH)):
        # Painted in this order: an island in a lake comes after the lake.
        for kind, ring in sorted(group, key=lambda item: -abs(signed_area(item[1]))):
            for cell, piece in cut_ring(simplify(ring, off)[:-1]):
                cells[cell] += packed(kind, cell, piece)
    for line in shapes(RIVERS):
        for cell, piece in cut_line(simplify(line, LINES)):
            cells[cell] += packed(RIVER, cell, piece)

    columns, rows = 360 // CELL, 180 // CELL
    body = bytearray()
    starts = []
    for index in range(columns * rows):
        starts.append(len(body))
        if content := cells.get((index % columns, index // columns)):
            body += zlib.compress(bytes(content), 9)
    starts.append(len(body))
    return MAGIC + struct.pack(f"<{len(starts)}I", *starts) + bytes(body)


def main() -> None:
    """Read the arguments and write the map."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("folder", type=Path, help="where the zip files are")
    parser.add_argument("--get", action="store_true", help="download what is missing")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    options = parser.parse_args()
    if options.get:
        options.folder.mkdir(parents=True, exist_ok=True)
        for name in (*LAND, *LAKES, *TOWNS, *RIVERS):
            path = options.folder / f"{name.rsplit('/')[-1]}.zip"
            if not path.exists():
                print("Downloading", path.name)
                with urllib.request.urlopen(f"{SOURCE}/{name}.zip") as answer:
                    path.write_bytes(answer.read())
    data = build(options.folder)
    options.output.write_bytes(data)
    print(f"{options.output}: {len(data) / 1000:.0f} kB")


if __name__ == "__main__":
    main()
