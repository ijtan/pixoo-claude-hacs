"""A value and how far it is between two limits."""

from __future__ import annotations

from ..canvas import Box
from ..fonts import SMALL
from ..model import WidgetKind
from ..parts import draw_bar
from .base import Cell, Slot, widget
from .frame import draw_row, draw_tile, row_bar, tile_bar
from .hero import draw_limits, hero_foot, hero_value


@widget(WidgetKind.BAR, Slot.HERO, Slot.ROW, Slot.TILE)
def bar(cell: Cell) -> None:
    """Draw the value with a bar below it."""
    slot = Slot.of(cell.box)
    place: Box | None
    if slot is Slot.HERO:
        place, foot = hero_value(cell)
        if cell.note:
            hero_foot(cell, foot)
        elif foot.h >= SMALL.height:
            draw_limits(cell, Box(foot.x, foot.y - 2, foot.w, SMALL.height))
    elif slot is Slot.TILE:
        place = tile_bar(draw_tile(cell, foot=True))
    else:
        place = row_bar(cell, draw_row(cell, foot=5))
    if place is not None:
        share = None if cell.missing else cell.share
        ticks = cell.ticks if slot is Slot.HERO else cell.next_tick
        draw_bar(cell.canvas, place, share, cell.fill, cell.theme, ticks=ticks)
