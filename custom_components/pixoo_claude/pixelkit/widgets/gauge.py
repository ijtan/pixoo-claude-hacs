"""A half dial with the value inside it."""

from __future__ import annotations

from dataclasses import replace
import math
from typing import TYPE_CHECKING

from ..canvas import Box
from ..fonts import LARGE, MEDIUM, SMALL, XLARGE
from ..icons import ICON_SIZE
from ..model import WidgetKind
from ..parts import draw_graph, draw_icon, draw_label, fit_value, has_graph
from ..theme import BLACK
from .base import Agreed, Cell, Slot, widget
from .frame import draw_tile, draw_value
from .hero import draw_limits, hero_note

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..canvas import Canvas
    from ..theme import Colour, Theme


@widget(WidgetKind.GAUGE, Slot.HERO, Slot.TILE, fallback=WidgetKind.BAR)
def gauge(cell: Cell) -> None:
    """Draw a dial from the minimum on the left to the maximum on the right."""
    if Slot.of(cell.box) is Slot.TILE:
        _tile(cell)
    else:
        _hero(cell)


def _tile(cell: Cell) -> None:
    if cell.note:
        draw_tile(cell)
        return
    box, theme = cell.box, cell.theme
    label = cell.reading.label
    draw_label(cell.canvas, box.x, box.y, box.w, label, theme.muted, centre=True)
    rest = box.cut_top(SMALL.height, 3)[1]
    radius = min(box.w // 2, rest.h)
    middle = box.x + box.w // 2
    top = rest.y + (rest.h - radius) // 2
    dial = Box(middle - radius, top, 2 * radius, radius)
    _dial(cell, dial, 3)
    height, width = _room(cell, radius - 4)
    # The dial says what kind of number it is, so its size need not agree.
    alone = replace(cell, agreed=Agreed())
    draw_value(alone, Box(middle - width // 2, dial.bottom - height, width, height))


def _hero(cell: Cell) -> None:
    fresh = replace(cell, reading=replace(cell.reading, stale_s=None))
    box = hero_note(fresh)
    graph = has_graph(cell.reading.history) and box.h >= 46
    radius = min(box.w // 2, box.h - (9 if not graph else 17))
    left = box.x + box.w // 2 - radius
    spare = box.h - radius - 7 - (10 if graph else 0)
    # A little above the middle, where the eye expects the number.
    dial = Box(left, box.y + max(0, spare // 2 - 3), 2 * radius, radius)
    thick = 6 if radius >= 26 else 5
    _dial(cell, dial, thick)
    height, width = _room(cell, radius - thick - 2)
    middle = dial.x + radius
    draw_value(cell, Box(middle - width // 2, dial.bottom - height, width, height))
    if graph:
        place = Box(box.x, box.bottom - 8, box.w, 8)
        history, theme = cell.reading.history, cell.theme
        draw_graph(cell.canvas, place, history, cell.fill, theme, least=cell.least)
    below = Box(dial.x, dial.bottom + 2, dial.w, SMALL.height)
    if cell.note:
        draw_label(
            cell.canvas, below.x, below.y, below.w, cell.note, cell.theme.muted,
            centre=True,
        )  # fmt: skip
    else:
        draw_limits(cell, below)
        y = below.y + 2
        if not graph and y + ICON_SIZE <= box.bottom:
            x = middle - ICON_SIZE // 2
            draw_icon(
                cell.canvas, x, y, cell.reading.icon, cell.symbol, cell.theme.muted
            )


def _room(cell: Cell, inner: int) -> tuple[int, int]:
    """Height and width of the biggest value that stays inside the ring.

    The ring closes in with height, so taller digits have less width.
    """
    room = (SMALL.height, 2 * inner - 2)
    for font in (XLARGE, LARGE, MEDIUM, SMALL):
        if font.height >= inner:
            continue
        width = 2 * int(math.sqrt(inner**2 - font.height**2))
        room = (font.height, width)
        if cell.word:
            wide = font.width(cell.word.upper()) > width
            if font in (MEDIUM, SMALL) and not wide:
                break
            continue
        value = fit_value(cell.ways, (font,), width)
        if value.font is font and value.parts in cell.ways.good:
            break
    return room


def _dial(cell: Cell, box: Box, thick: int) -> None:
    share = None if cell.missing else cell.share
    draw_dial(cell.canvas, box, thick, share, cell.fill, cell.theme, cell.ticks)


def draw_dial(
    canvas: Canvas,
    box: Box,
    thick: int,
    share: float | None,
    colour: Colour,
    theme: Theme,
    ticks: Iterable[tuple[float, Colour]] = (),
) -> None:
    """Draw a half ring that fills its box, lit from the left up to a share."""
    radius = box.w / 2
    marks = [(level, tint) for level, tint in ticks if 0 < level < 1]
    half = 0.6 / (math.pi * (radius - thick / 2))
    for y in range(box.y, box.bottom):
        for x in range(box.x, box.right):
            dx, dy = x + 0.5 - (box.x + radius), box.y + radius - y - 0.5
            distance = math.hypot(dx, dy)
            if not radius - thick <= distance <= radius + 0.2:
                continue
            at = 1 - math.atan2(dy, dx) / math.pi
            lit = share is not None and at <= share and share > 0
            shade = colour if lit else theme.track
            for level, tint in marks:
                if abs(at - level) <= half:
                    shade = BLACK if lit else tint
            canvas.put(x, y, shade)
