"""A map with home in the middle, and the rain around it."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from ..canvas import SAFE, SIZE, Box
from ..fonts import MEDIUM, SMALL
from ..icons import ICONS
from ..numbers import finite
from ..rainmap import BLANK, MIDDLE, RING, ROWS, Echo, Ground
from ..text import unit_text
from ..theme import BLACK, dim

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import Style
    from ..rainmap import RainMapPage
    from ..theme import Colour, Theme

_CAPTION_Y = 55
_MOST_FRAMES = 5
_WHITE: Colour = (255, 255, 255)


def frames(page: RainMapPage) -> int:
    """How many moving frames this page wants before the still."""
    before = page.before[-_MOST_FRAMES:]
    return len(before) if any(old != page.echoes for old in before) else 0


def draw(
    canvas: Canvas, page: RainMapPage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the map, the rain on it, and in words how near that is."""
    del style  # no room for the clock
    echoes = page.echoes
    if phase is not None:
        echoes = page.before[-_MOST_FRAMES:][phase]
    _map(canvas, _whole(page.ground), _whole(echoes), theme)
    if phase is None:
        _lightning(canvas, page, theme)
    x, y = MIDDLE
    canvas.fill(Box(x - 2, y - 2, 4, 4), BLACK)
    canvas.fill(Box(x - 1, y - 1, 2, 2), _WHITE)
    _scale(canvas, page, theme)
    _caption(canvas, page, theme)


def _mixed(a: Colour, b: Colour) -> Colour:
    return ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2, (a[2] + b[2]) // 2)


def _whole(layer: bytes) -> bytes:
    """Return a layer that surely has every lamp."""
    return layer if len(layer) == len(BLANK) else BLANK


def _on_ring(x: int, y: int) -> bool:
    far = math.hypot(x + 0.5 - MIDDLE[0], y + 0.5 - MIDDLE[1])
    return abs(far - RING) < 0.5


def _map(canvas: Canvas, ground: bytes, echoes: bytes, theme: Theme) -> None:
    """Draw land, water and rain. Coast and ring stay visible through the rain."""
    coast, ring = dim(theme.muted, 0.6), dim(theme.ok, 0.45)
    grounds: dict[int, Colour] = {
        Ground.WATER: BLACK,
        Ground.RIVER: BLACK,
        Ground.LAND: dim(theme.track, 0.6),
        Ground.TOWN: theme.track,
    }
    snow = _mixed(theme.cool, theme.ink)
    rains: dict[int, Colour] = {
        Echo.LIGHT: dim(theme.accent, 0.55),
        Echo.RAIN: theme.accent,
        Echo.HEAVY: theme.warn,
        Echo.SNOW: dim(snow, 0.6),
        Echo.HEAVY_SNOW: snow,
    }

    def is_water(x: int, y: int) -> bool:
        inside = 0 <= x < SIZE and 0 <= y < ROWS
        return inside and ground[y * SIZE + x] == Ground.WATER

    for y in range(ROWS):
        for x in range(SIZE):
            at = y * SIZE + x
            edge = not is_water(x, y) and any(
                is_water(x + dx, y + dy)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            )
            rain = rains.get(echoes[at])
            if rain is not None:
                line = edge or _on_ring(x, y)
                canvas.put(x, y, dim(rain, 0.62) if line else rain)
            elif _on_ring(x, y):
                canvas.put(x, y, ring)
            else:
                canvas.put(x, y, coast if edge else grounds.get(ground[at], BLACK))


def _lightning(canvas: Canvas, page: RainMapPage, theme: Theme) -> None:
    """Draw the strikes, the older the darker. The star is the one that counts."""
    ages = (theme.sun, dim(theme.sun, 0.7), dim(theme.sun, 0.45))
    for strike in sorted(page.strikes, key=lambda item: -item.age):
        if not (0 <= strike.x < SIZE and 0 <= strike.y < ROWS):
            continue
        colour = ages[max(0, min(2, strike.age))]
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            if (
                strike.y + dy < ROWS
                and canvas.get(
                    min(SIZE - 1, max(0, strike.x + dx)), max(0, strike.y + dy)
                )
                not in ages
            ):
                canvas.put(strike.x + dx, strike.y + dy, BLACK)
        canvas.put(strike.x, strike.y, colour)
    star = page.star
    if star is None or not (0 <= star.x < SIZE and 0 <= star.y < ROWS):
        return
    for step in range(-3, 4):
        for x, y in ((star.x + step, star.y), (star.x, star.y + step)):
            if y < ROWS:
                canvas.put(x, y, theme.sun)
    canvas.fill(Box(star.x - 1, star.y - 1, 3, min(3, ROWS - star.y + 1)), _WHITE)


def _scale(canvas: Canvas, page: RainMapPage, theme: Theme) -> None:
    """Write how far the ring is, in the corner that is farthest from it."""
    reach = finite(page.reach)
    if reach is None or not 0 < reach < 999.5:
        return
    lines = (_number(reach), unit_text(page.unit).upper())
    wide = max(SMALL.width(line) for line in lines)
    canvas.fill(Box(0, 0, SAFE.x + wide + 1, SAFE.y + 12), BLACK)
    for index, line in enumerate(lines):
        canvas.text(SAFE.x, SAFE.y + 6 * index, line, SMALL, theme.muted)


def _number(value: float) -> str:
    return f"{value:.0f}"


def _caption(canvas: Canvas, page: RainMapPage, theme: Theme) -> None:
    """Say what is near and how near, in one line."""
    unit = unit_text(page.unit).upper()
    strike, rain = finite(page.strike_distance), finite(page.distance)

    def far(distance: float) -> str:
        return f"{_number(min(999, max(1, distance)))} {unit}"

    if strike is not None:
        canvas.bitmap(SAFE.x, _CAPTION_Y - 1, ICONS["bolt"], theme.sun)
        canvas.rightward(SAFE.right, _CAPTION_Y, far(strike), MEDIUM, theme.ink)
        return
    if rain is None:
        canvas.centred(SAFE, _CAPTION_Y, "NO RAIN", MEDIUM, theme.muted)
        return
    word = "SNOW" if page.snow else "RAIN"
    canvas.text(SAFE.x, _CAPTION_Y, word, MEDIUM, theme.muted)
    if rain <= 0:
        canvas.rightward(SAFE.right, _CAPTION_Y, "HERE", MEDIUM, theme.accent)
    else:
        canvas.rightward(SAFE.right, _CAPTION_Y, far(rain), MEDIUM, theme.ink)
