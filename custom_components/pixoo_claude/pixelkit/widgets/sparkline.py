"""A value and where it has been."""

from __future__ import annotations

from ..canvas import Box
from ..fonts import SMALL
from ..icons import LOWEST
from ..model import WidgetKind
from ..numbers import finite, number, smaller_unit
from ..parts import draw_graph, draw_label, fit_value, has_graph
from .base import Cell, Slot, widget
from .frame import TALL, draw_row, draw_tile
from .hero import hero_picture, hero_value


@widget(WidgetKind.SPARKLINE, Slot.HERO, Slot.ROW, Slot.TILE)
def sparkline(cell: Cell) -> None:
    """Draw the value with its history below it, or alone without history."""
    slot = Slot.of(cell.box)
    graph = has_graph(cell.reading.history)
    place: Box | None
    if slot is Slot.HERO:
        bar, foot = hero_value(cell)
        if not graph:
            hero_picture(cell, bar, foot)
            return
        place = Box(bar.x, bar.y - 1, bar.w, cell.box.bottom - bar.y + 1)
        place = _ends(cell, place)
    elif slot is Slot.TILE:
        place = draw_tile(cell, foot=graph)
    else:
        rows = 5
        if cell.box.h >= TALL:
            # Under a number of 14 rows; close to it where rows are scarce.
            rows = cell.box.h - (15 if cell.box.h < 26 else 17)
        place = draw_row(cell, foot=rows if graph else 0)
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
            least=cell.least,
        )


def _ends(cell: Cell, box: Box) -> Box:
    """Write the lowest and highest value, or the age, under a big graph.

    The small triangles say that these are not the values at its two ends.
    """
    canvas, theme = cell.canvas, cell.theme
    graph = Box(box.x, box.y, box.w, box.h - SMALL.height - 2)
    y = graph.bottom + 2
    if cell.note:
        draw_label(canvas, box.x, y, box.w, cell.note, theme.muted, centre=True)
        return graph
    known = [v for v in map(finite, cell.reading.history) if v is not None]
    # In the unit of the big number: watts under watts.
    factor, _, changed = smaller_unit(cell.value, cell.reading.unit)
    digits = 0 if changed else cell.reading.precision
    warmth = cell.reading.unit.strip().startswith("°")
    for value, highest in ((min(known), False), (max(known), True)):
        ink = (theme.warm if highest else theme.cool) if warmth else theme.muted
        mark = tuple(reversed(LOWEST)) if highest else LOWEST
        shown = fit_value(number(value * factor, "", digits), (SMALL,), box.w // 2 - 9)
        x = box.right - shown.width if highest else box.x + len(mark[0]) + 2
        shown.draw(canvas, x, y, ink, ink)
        at = x - len(mark[0]) - 2
        canvas.bitmap(at, y + 1, mark, ink)
    return graph
