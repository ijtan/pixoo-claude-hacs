"""A value and how far it is between two limits."""

from __future__ import annotations

from ..canvas import Box
from ..model import WidgetKind
from ..parts import draw_bar
from .base import Cell, Slot, widget
from .frame import TALL, draw_row, draw_tile, draw_value
from .hero import hero_label


@widget(WidgetKind.BAR, Slot.HERO, Slot.ROW, Slot.TILE)
def bar(cell: Cell) -> None:
    """Draw the value with a bar below it."""
    slot = Slot.of(cell.box)
    if slot is Slot.HERO:
        box = hero_label(cell)
        thick = 9
        draw_value(cell, Box(box.x, box.y, box.w, box.h - thick - 6))
        place: Box | None = Box(box.x, box.bottom - thick - 2, box.w, thick)
    elif slot is Slot.TILE:
        place = draw_tile(cell, foot=4)
    else:
        place = draw_row(cell, foot=5)
        if place is not None and cell.box.h < TALL:
            place = Box(place.x, place.y, place.w, 4)
    if place is not None:
        share = None if cell.missing else cell.share
        draw_bar(cell.canvas, place, share, cell.fill, cell.theme, ticks=cell.ticks)
