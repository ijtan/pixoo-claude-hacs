"""The moon as it looks from home tonight, and eclipses while they last."""

from __future__ import annotations

from itertools import product
from math import cos, hypot, radians, sin, sqrt
from typing import TYPE_CHECKING

from ..canvas import SAFE, SIZE
from ..fonts import MEDIUM, SMALL
from ..numbers import finite, percent
from ..text import fit, label_text
from ..theme import BLACK, dim

if TYPE_CHECKING:
    from collections.abc import Callable

    from ..canvas import Canvas
    from ..model import MoonPage, Shade
    from ..theme import Colour, Theme

_MIDDLE = (SIZE - 1) / 2
_MOON_Y, _MOON_R = 26.5, 24.0
_SUN_Y, _SUN_R = 20.5, 18.5
_FOOT_Y = SAFE.bottom - MEDIUM.height
_SUN_NAME_Y = 44
_FULL, _NEW = 0.985, 0.02
"""From how much light people call it full, and up to which new."""
_HALF = (0.46, 0.54)

_SEAS = (
    (-0.30, 0.50, 0.34), (0.25, 0.48, 0.23), (0.42, 0.18, 0.27), (0.80, 0.33, 0.14),
    (0.72, -0.08, 0.20), (0.50, -0.25, 0.13), (-0.68, 0.18, 0.30), (-0.54, -0.12, 0.25),
    (-0.62, -0.42, 0.14), (-0.22, -0.36, 0.24),
)  # fmt: skip
"""The dark plains of the moon, seen with its north above: right, up and reach."""
_CRATER = (-0.14, -0.70, 0.07)
_STARS = ((4, 9), (9, 47), (3, 30), (59, 5), (55, 49), (61, 24))
_PARTS = (-0.25, 0.25)
"""Each lamp is looked at in four places, so round edges look round."""

type Look = Callable[[float, float], Colour]
"""The colour of a point on a disc with radius 1: right and up."""


def draw(canvas: Canvas, page: MoonPage, theme: Theme) -> None:
    """Draw the moon with a word about it, or what is left of the sun."""
    shade = page.shade
    if shade is not None and shade.sun:
        _disc(canvas, _SUN_Y, _SUN_R, _sun(shade, theme))
        _outline(canvas, shade, theme)
        _name(canvas, _SUN_NAME_Y, "ECLIPSE", _covered(shade), theme)
        text, font = fit("NEVER LOOK AT IT", (SMALL,), SAFE.w)
        canvas.centred(SAFE, SAFE.bottom - font.height, text, font, theme.warn)
        return
    for x, y in _STARS:
        canvas.put(x, y, dim(theme.muted, 0.7))
    _disc(canvas, _MOON_Y, _MOON_R, _moon(page, theme))
    if shade is not None:
        _name(canvas, _FOOT_Y, "ECLIPSE", _covered(shade), theme)
    elif page.rises:
        _name(canvas, _FOOT_Y, "RISES", label_text(page.rises), theme)
    else:
        canvas.centred(SAFE, _FOOT_Y, _word(_share(page.lit)), MEDIUM, theme.ink)


def _share(value: float | None) -> float:
    return min(1.0, max(0.0, finite(value) or 0.0))


def _covered(shade: Shade) -> str:
    return f"{percent(100 * _share(shade.covered))}%"


def _word(lit: float) -> str:
    if lit >= _FULL:
        return "FULL MOON"
    if lit <= _NEW:
        return "NEW MOON"
    if _HALF[0] <= lit <= _HALF[1]:
        return "HALF MOON"
    return f"{percent(100 * lit)}% LIT"


def _name(canvas: Canvas, y: int, word: str, value: str, theme: Theme) -> None:
    """Draw what it is on the left, and the number on the right."""
    end = canvas.text(SAFE.x, y, word, MEDIUM, theme.muted)
    text, font = fit(value, (MEDIUM, SMALL), SAFE.right - end - 3)
    canvas.rightward(SAFE.right, y + MEDIUM.height - font.height, text, font, theme.ink)


def _disc(canvas: Canvas, middle: float, radius: float, look: Look) -> None:
    """Draw a round thing. Lamps on its edge are as bright as the part it covers."""
    first, last = int(middle - radius), int(middle + radius) + 1
    left = int(_MIDDLE - radius)
    for y, x in product(range(first, last + 1), range(left, SIZE - left)):
        found = []
        for down, along in product(_PARTS, _PARTS):
            right, up = (x + along - _MIDDLE) / radius, (middle - y - down) / radius
            inside = right * right + up * up <= 1
            found.append(look(right, up) if inside else BLACK)
        red, green, blue = (
            round(sum(part) / len(found)) for part in zip(*found, strict=True)
        )
        if any((red, green, blue)):
            canvas.put(x, y, (red, green, blue))


def _mix(one: Colour, other: Colour, share: float) -> Colour:
    red, green, blue = (
        round(a + (b - a) * share) for a, b in zip(one, other, strict=True)
    )
    return red, green, blue


def _outline(canvas: Canvas, shade: Shade, theme: Theme) -> None:
    """Draw the edge of the moon before the sun.

    It is dotted, for the eye cannot see it. When all is covered, it is the light
    around the sun, which is all that is left.
    """
    total = percent(100 * _share(shade.covered)) == 100
    colour = dim(theme.moon, 0.7) if total else theme.track
    radius = shade.size * _SUN_R + (1 if total else 0)
    dots = 360 if total else 36
    for number in range(dots):
        angle = radians(number * 360 / dots)
        x = round(_MIDDLE + shade.right * _SUN_R + radius * sin(angle))
        y = round(_SUN_Y - shade.up * _SUN_R - radius * cos(angle))
        if 0 <= x < SIZE and 0 <= y < _SUN_NAME_Y - 1 and canvas.get(x, y) == BLACK:
            canvas.put(x, y, colour)


def _moon(page: MoonPage, theme: Theme) -> Look:
    """Return the colours of the moon: its plains, its night side and the shadow."""
    lit, shade = _share(page.lit), page.shade
    sunward, north = radians(page.sunward), radians(page.north)
    sea, night, crater = dim(theme.moon, 0.6), theme.track, theme.ink

    def look(right: float, up: float) -> Colour:
        toward = right * sin(sunward) + up * cos(sunward)
        across = right * cos(sunward) - up * sin(sunward)
        if toward < (1 - 2 * lit) * sqrt(max(0.0, 1 - across * across)):
            return night
        x = right * cos(north) - up * sin(north)
        y = right * sin(north) + up * cos(north)
        colour = theme.moon
        if hypot(x - _CRATER[0], y - _CRATER[1]) < _CRATER[2]:
            colour = crater
        else:
            # Neighbours run together, so they look like plains and not like spots.
            deep = sum(
                max(0.0, 1 - ((x - a) ** 2 + (y - b) ** 2) / c**2) for a, b, c in _SEAS
            )
            colour = _mix(colour, sea, min(1.0, 1.7 * deep))
        if shade is None or hypot(right - shade.right, up - shade.up) > shade.size:
            return colour
        red, green, blue = colour
        return round(red * 0.66), round(green * 0.26), round(blue * 0.12)

    return look


def _sun(shade: Shade, theme: Theme) -> Look:
    """Return the colour of the sun, and black where the moon is before it."""

    def look(right: float, up: float) -> Colour:
        hidden = hypot(right - shade.right, up - shade.up) <= shade.size
        return BLACK if hidden else theme.sun

    return look
