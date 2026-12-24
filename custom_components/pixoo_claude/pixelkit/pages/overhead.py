"""The aircraft above the house: its route, and which way it flies."""

from __future__ import annotations

from functools import cache
import math
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

from ..canvas import SAFE, Box
from ..flights import TAIL, city_name, flight_name, known, livery, type_name
from ..fonts import MEDIUM, SMALL, WORD
from ..icons import ICON_SIZE
from ..numbers import finite
from ..parts import draw_label
from ..text import fit, label_text
from .chrome import BODY

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..fonts import Glyph
    from ..model import Airport, Flight, OverheadPage, Style
    from ..theme import Colour, Theme

_AWAY = (16, 10, 5, 2)
"""Pixels the aircraft still has to go in each moving frame."""
_PLACE = Box(37, 12, 25, 32)
"""Where the aircraft is drawn, clear of the widest codes."""
_WINGSPAN = 25
_BODY: Colour = (190, 196, 210)
_FOOT = 0.3048
_CLIMBS = 250
"""Feet per minute from which it counts as climbing or sinking."""
_THOUSANDS = 3
"""Dark columns between thousands and hundreds."""

_SHAPES = (
    ((0, -10), (1.6, -7.5), (1.6, 8), (0, 9.5), (-1.6, 8), (-1.6, -7.5)),
    ((1, -3.5), (10.5, 3.5), (10.5, 5.5), (1, 2.5)),
    ((-1, -3.5), (-10.5, 3.5), (-10.5, 5.5), (-1, 2.5)),
    ((1, 6), (4.6, 8.6), (4.6, 10), (1, 9)),
    ((-1, 6), (-4.6, 8.6), (-4.6, 10), (-1, 9)),
)
"""An airliner from above, nose up, as shapes around its middle."""
_UP: Glyph = ("..#..", ".###.", "#####")
_DOWN: Glyph = _UP[::-1]


def frames(page: OverheadPage) -> int:
    """How many moving frames this page wants before the still."""
    del page
    return len(_AWAY)


def draw(
    canvas: Canvas, page: OverheadPage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the route as two big codes, and the aircraft on its real heading."""
    flight = page.flight
    colours = livery(flight.airline_code)
    airline = known(flight.airline)
    name = flight_name(flight)
    ends = [known(end.code)[:4] for end in (flight.origin, flight.destination)]

    place = _PLACE
    if any(ends):
        _header(canvas, style, theme, airline or name or "AIRCRAFT", colours)
        _route(canvas, page, ends, theme)
    else:
        # No route: private, military or not known yet. Name it instead.
        _header(canvas, style, theme, airline if name and airline else "", colours)
        text, font = fit(name or airline or "NO NAME", (WORD, MEDIUM), SAFE.w)
        canvas.centred(SAFE, BODY.y, text, font, theme.ink)
        place = Box(18, BODY.y + font.height + 2, 29, 26)

    heading = finite(flight.heading)
    away = 0 if phase is None else _AWAY[phase]
    _aircraft(canvas, place, 90 if heading is None else heading, away, colours[0])

    used = _altitude(canvas, flight, page.altitude_unit, theme)
    room = SAFE.w - used - (4 if used else 0)
    kind = type_name(flight)
    if SMALL.width(kind) > room:
        kind = kind.removesuffix("NEO").split("-")[0].split(" ")[0]
    if SMALL.width(kind) <= room:
        canvas.text(SAFE.x, 57, kind, SMALL, theme.muted)


def _header(
    canvas: Canvas,
    style: Style,
    theme: Theme,
    title: str,
    colours: tuple[Colour, Colour],
) -> None:
    """Draw a header with a tail fin where the icon goes."""
    title = title or "OVERHEAD"
    x, right, y = SAFE.x + ICON_SIZE + 3, SAFE.right, SAFE.y + 1
    canvas.bitmap(SAFE.x, SAFE.y, TAIL, *colours)
    clock = label_text(style.clock)
    if clock and SMALL.width(title) <= right - x - SMALL.width(clock) - 4:
        canvas.rightward(right, y, clock, SMALL, theme.ink)
        right -= SMALL.width(clock) + 4
    draw_label(canvas, x, y, right - x, title, theme.title)


def _far_end(page: OverheadPage) -> tuple[Airport, str]:
    """Return the end that is not here, and the word in front of it."""
    flight = page.flight
    here = known(page.home)
    arrives = here and known(flight.destination.code) == here
    if arrives or not known(flight.destination.code):
        return flight.origin, "FROM"
    return flight.destination, "TO"


def _route(canvas: Canvas, page: OverheadPage, ends: list[str], theme: Theme) -> None:
    """Write both codes, and the name of the city that is not here."""
    home = known(page.home)
    for y, code in zip((BODY.y, BODY.y + 17), ends, strict=True):
        quiet = not code or (code == home and ends[0] != ends[1])
        text, font = fit(code or "---", (WORD, MEDIUM), 34)
        down = (WORD.height - font.height) // 2
        canvas.text(BODY.x, y + down, text, font, theme.muted if quiet else theme.ink)
    end, word = _far_end(page)
    if city := city_name(end, SAFE.w - SMALL.width(word) - 3):
        x = canvas.text(SAFE.x, 47, word, SMALL, theme.muted)
        canvas.text(x + 3, 47, city, SMALL, theme.ink)


def _altitude(canvas: Canvas, flight: Flight, unit: str, theme: Theme) -> int:
    """Write the altitude, with an arrow while it changes. Returns its width."""
    feet = finite(flight.altitude_ft)
    if feet is None or not -2000 < feet < 100_000:
        return 0
    value, step = feet, 100
    if unit == "m":
        value = feet * _FOOT
        step = 100 if value >= 995 else 10
    number = max(0, round(value / step) * step)
    letters = "M" if unit == "m" else "FT"
    right, y = SAFE.right, 55
    canvas.rightward(right, y + 2, letters, SMALL, theme.muted)
    x = right - SMALL.width(letters) - 1
    # A narrow gap for the thousands, once there are five digits to read.
    parts = [f"{number // 1000}", f"{number % 1000:03d}"]
    for part in reversed(parts if number >= 10_000 else [str(number)]):
        x -= MEDIUM.width(part)
        canvas.text(x, y, part, MEDIUM, theme.ink)
        x -= _THOUSANDS
    x += _THOUSANDS
    climb = finite(flight.climb_fpm) or 0
    if abs(climb) >= _CLIMBS:
        x -= 7
        canvas.bitmap(x, y + 2, _UP if climb > 0 else _DOWN, theme.accent)
    return right - x


@cache
def _from_above(eighth: int) -> Glyph:
    """Return an airliner from above, turned by eighths of a circle."""
    turn = math.radians(eighth * 45)
    over = 8
    side = _WINGSPAN * over
    zoom = side / 21.5
    picture = Image.new("L", (side, side))
    pen = ImageDraw.Draw(picture)
    for shape in _SHAPES:
        pen.polygon(
            [
                (
                    (x * math.cos(turn) - y * math.sin(turn)) * zoom + side / 2,
                    (x * math.sin(turn) + y * math.cos(turn)) * zoom + side / 2,
                )
                for x, y in shape
            ],
            fill=255,
        )
    small = picture.resize((_WINGSPAN, _WINGSPAN), Image.Resampling.BOX).tobytes()
    return tuple(
        "".join("#" if level > 118 else "." for level in small[row : row + _WINGSPAN])
        for row in range(0, len(small), _WINGSPAN)
    )


def _aircraft(
    canvas: Canvas, box: Box, heading: float, away: int, tail: Colour
) -> None:
    """Draw the aircraft in a box, ``away`` pixels before its place."""
    eighth = round(heading / 45) % 8
    turn = math.radians(eighth * 45)
    left = box.x + (box.w - _WINGSPAN) // 2 - round(math.sin(turn) * away)
    top = box.y + (box.h - _WINGSPAN) // 2 + round(math.cos(turn) * away)
    middle = (_WINGSPAN - 1) / 2
    for j, row in enumerate(_from_above(eighth)):
        for i, cell in enumerate(row):
            x, y = left + i, top + j
            inside = box.x <= x < box.right and box.y <= y < box.bottom
            if cell != "#" or not inside:
                continue
            # The tail third wears the colour of the airline.
            ahead = (i - middle) * math.sin(turn) - (j - middle) * math.cos(turn)
            aside = (i - middle) * math.cos(turn) + (j - middle) * math.sin(turn)
            canvas.put(x, y, tail if ahead < -6 and abs(aside) < 8 else _BODY)
