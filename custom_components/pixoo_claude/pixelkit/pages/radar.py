"""Every aircraft around home, on a round scope."""

from __future__ import annotations

from itertools import product
import math
from typing import TYPE_CHECKING

from ..canvas import SAFE, SIZE, Box
from ..flights import city_name, flight_name, known
from ..fonts import MEDIUM, SMALL
from ..numbers import finite
from ..text import fit, unit_text
from ..theme import BLACK, dim

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..fonts import Glyph
    from ..model import Flight, RadarPage, Style
    from ..theme import Colour, Theme

_CX, _CY, _R = 31.5, 21.5, 21.5
"""Middle and size of the scope. Home is the four lamps in the middle."""
_ROUTE_Y, _NAME_Y = 47, 57
_SWEEP = 5
"""Moving frames: the beam goes round once."""

_UP: Glyph = (
    "....#....",
    "....#....",
    "...###...",
    "..#####..",
    "#########",
    "##..#..##",
    "....#....",
    "...###...",
    "..#####..",
)
_DIAGONAL: Glyph = (
    ".......##",
    "####..###",
    ".#######.",
    "...####..",
    "....###..",
    ".###.###.",
    "..##..##.",
    "...#..##.",
    ".......#.",
)
"""A small aircraft, nose up and nose to the upper right."""
_ARROW: Glyph = ("...#...", "....#..", "#######", "....#..", "...#...")


def frames(page: RadarPage) -> int:
    """How many moving frames this page wants before the still."""
    return _SWEEP if page.flights else 0


def draw(
    canvas: Canvas, page: RadarPage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the scope, and name the nearest aircraft below it, or the one coming."""
    del style  # no room for the clock
    reach = max(0.1, finite(page.reach) or 50.0)
    seen = [
        (far, bearing, flight)
        for flight in page.flights
        if (far := finite(flight.distance)) is not None
        and (bearing := finite(flight.bearing)) is not None
        and 0 <= far <= reach
    ]
    seen.sort(key=lambda item: (not item[2].coming, item[0]))

    _scope(canvas, theme, None if phase is None else phase * 72 + 36)
    unit = unit_text(page.unit).upper()
    if reach < 999.5:  # a longer number would reach into the scope
        canvas.text(SAFE.x, SAFE.y, _number(reach), SMALL, theme.muted)
        canvas.text(SAFE.x, SAFE.y + 6, unit, SMALL, theme.muted)
    if seen:
        canvas.rightward(SAFE.right, SAFE.y, str(len(seen)), SMALL, theme.ok)

    crowd = len(seen)
    for index, (far, bearing, flight) in reversed(list(enumerate(seen))):
        angle = math.radians(bearing)
        # The picture of the nearest one stays whole at the outer ring.
        away = min(far / reach * (_R - 2), _R - (2 if index else 5))
        x, y = _CX + math.sin(angle) * away, _CY - math.cos(angle) * away
        if index:
            _blip(canvas, x, y, flight, theme.ok, crowd)
        else:
            _nearest(canvas, x, y, flight, theme.ink)
    if not seen:
        canvas.centred(SAFE, _ROUTE_Y + 3, "CLEAR SKY", MEDIUM, theme.muted)
        return
    _caption(canvas, theme, seen[0][2], seen[0][0], unit)


def _number(value: float) -> str:
    """One decimal below ten, none above."""
    return f"{value:.1f}".removesuffix(".0") if value < 9.95 else f"{value:.0f}"


def _scope(canvas: Canvas, theme: Theme, sweep: float | None) -> None:
    """Draw the two rings, home, and the beam while it turns."""
    faint = dim(theme.ok, 0.36)
    for y in range(round(_CY + _R) + 1):
        for x in range(SIZE):
            dx, dy = x - _CX, y - _CY
            far = math.hypot(dx, dy)
            if sweep is not None and far < _R - 0.5:
                behind = (sweep - math.degrees(math.atan2(dx, -dy))) % 360
                if behind < 60:
                    canvas.put(x, y, dim(theme.ok, 0.34 * (1 - behind / 60) + 0.04))
            if abs(far - _R) < 0.5 or abs(far - _R / 2) < 0.5:
                canvas.put(x, y, faint)
    canvas.fill(Box(31, 21, 2, 2), theme.ink)


def _inside(x: int, y: int) -> bool:
    return math.hypot(x - _CX, y - _CY) < _R + 0.5


def _blip(
    canvas: Canvas, x: float, y: float, flight: Flight, colour: Colour, crowd: int
) -> None:
    """Draw a dot with a tail that shows where it came from.

    Dots shrink and tails go in a crowd, so that forty dots stay forty dots.
    """
    size, tail = (3, 6) if crowd <= 8 else (2, 4) if crowd <= 20 else (2, 0)
    left, top = round(x - (size - 1) / 2), round(y - (size - 1) / 2)
    heading = finite(flight.heading)
    if heading is not None:
        turn = math.radians(heading)
        for step in range(1, tail + 1):
            at = (round(x - math.sin(turn) * step), round(y + math.cos(turn) * step))
            if _inside(*at) and canvas.get(*at) != colour:
                canvas.put(*at, dim(colour, 0.75 - step * 0.07))
    for j in range(size):
        for i in range(size):
            if _inside(left + i, top + j):
                canvas.put(left + i, top + j, colour)


def _nearest(
    canvas: Canvas, x: float, y: float, flight: Flight, colour: Colour
) -> None:
    """Draw a small aircraft with a dark edge that keeps it apart from others."""
    heading = finite(flight.heading)
    rows = ("###", "###", "###") if heading is None else _turned(heading)
    left, top = round(x) - len(rows) // 2, round(y) - len(rows) // 2
    lit = {
        (left + i, top + j)
        for j, row in enumerate(rows)
        for i, cell in enumerate(row)
        if cell == "#"
    }
    for px, py in lit:
        for dx, dy in product((-1, 0, 1), repeat=2):
            if _inside(px + dx, py + dy):
                canvas.put(px + dx, py + dy, BLACK)
    for px, py in lit:
        if _inside(px, py):
            canvas.put(px, py, colour)


def _turned(heading: float) -> Glyph:
    """Return the small aircraft in the nearest of 8 directions."""
    eighth = round(heading / 45) % 8
    rows = _DIAGONAL if eighth % 2 else _UP
    for _ in range(eighth // 2):
        rows = tuple("".join(column) for column in zip(*rows[::-1], strict=True))
    return rows


def _caption(
    canvas: Canvas, theme: Theme, flight: Flight, far: float, unit: str
) -> None:
    """Write where the nearest one goes, and below that its name and distance."""
    start = known(flight.origin.code)[:4]
    end = known(flight.destination.code)[:4]
    name = flight_name(flight)
    airline = known(flight.airline)
    if start and end:
        width = MEDIUM.width(start) + MEDIUM.width(end) + 13
        x = SAFE.x + (SAFE.w - width) // 2
        x = canvas.text(x, _ROUTE_Y, start, MEDIUM, theme.ink)
        canvas.bitmap(x + 3, _ROUTE_Y + 1, _ARROW, theme.accent)
        canvas.text(x + 13, _ROUTE_Y, end, MEDIUM, theme.ink)
    elif start or end:
        airport, word = (flight.origin, "FROM") if start else (flight.destination, "TO")
        room = SAFE.w - MEDIUM.width(word) - 4
        place = city_name(airport, room, MEDIUM)
        if not place or place.endswith("."):
            place = start or end
        x = SAFE.x + (room - MEDIUM.width(place)) // 2
        x = canvas.text(x, _ROUTE_Y, word, MEDIUM, theme.muted)
        canvas.text(x + 4, _ROUTE_Y, place, MEDIUM, theme.ink)
    else:
        text, font = fit(name or airline or "NO NAME", (MEDIUM, SMALL), SAFE.w)
        name = airline if name else ""
        canvas.centred(SAFE, _ROUTE_Y + 7 - font.height, text, font, theme.ink)

    canvas.rightward(SAFE.right, _NAME_Y, unit, SMALL, theme.muted)
    right = SAFE.right - SMALL.width(unit) - 2
    distance = _number(far)
    canvas.rightward(right, _NAME_Y, distance, SMALL, theme.ink)
    room = right - SMALL.width(distance) - 4 - SAFE.x
    text, _ = fit(name or airline, (SMALL,), room)
    canvas.text(SAFE.x, _NAME_Y, text, SMALL, theme.muted)
