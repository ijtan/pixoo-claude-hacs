"""A value and where it has been."""

from __future__ import annotations

from ..canvas import Box
from ..fonts import SMALL
from ..model import WidgetKind
from ..numbers import finite, number
from ..parts import draw_graph, fit_value, has_graph
from .base import Cell, Slot, widget
from .frame import TALL, draw_row, draw_tile, draw_value
from .hero import hero_label


@widget(WidgetKind.SPARKLINE, Slot.HERO, Slot.ROW, Slot.TILE)
def sparkline(cell: Cell) -> None:
    """Draw the value with its history below it, or alone without history."""
    slot = Slot.of(cell.box)
    graph = has_graph(cell.reading.history)
    place: Box | None
    if slot is Slot.HERO:
        box = hero_label(cell)
        if not graph:
            draw_value(cell, box)
            return
        top, rest = box.cut_top(21 if box.h >= 45 else 14, 4)
        draw_value(cell, top)
        place = _extremes(cell, rest)
    elif slot is Slot.TILE:
        place = draw_tile(cell, foot=7 if graph else 0)
    else:
        tall = cell.box.h >= TALL
        foot = max(9, cell.box.h - 17) if tall else 5
        place = draw_row(cell, foot=foot if graph else 0)
    if place is not None and graph:
        draw_graph(
            cell.canvas,
            place,
            cell.reading.history,
            cell.fill,
            cell.theme,
            # In a tile the graph is too low for a level to be told apart.
            levels=cell.levels if place.h >= 9 else (),
            tip=None if cell.stale else cell.ink,
        )


def _extremes(cell: Cell, box: Box) -> Box:
    """Write the lowest and highest value under a big graph."""
    known = [v for v in map(finite, cell.reading.history) if v is not None]
    graph = Box(box.x, box.y, box.w, box.h - SMALL.height - 2)
    y = graph.bottom + 2
    muted = cell.theme.muted
    for value, right in ((min(known), False), (max(known), True)):
        ways = number(value, "", cell.reading.precision)
        shown = fit_value(ways, (SMALL,), box.w // 2 - 2)
        x = box.right - shown.width if right else box.x
        shown.draw(cell.canvas, x, y, muted, muted)
    return graph
