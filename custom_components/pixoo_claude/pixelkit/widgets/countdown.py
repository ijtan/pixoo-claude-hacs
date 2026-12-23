"""Time left, counting down."""

from __future__ import annotations

from ..canvas import Box
from ..model import WidgetKind
from ..numbers import Ways, duration, percent
from ..parts import draw_bar
from .base import Cell, Slot, widget
from .frame import draw_row, draw_tile, row_bar, tile_bar
from .hero import hero_foot, hero_picture, hero_value


@widget(WidgetKind.COUNTDOWN, *Slot)
def countdown(cell: Cell) -> None:
    """Draw the time left, and how far along it is when the value says so."""
    slot = Slot.of(cell.box)
    place: Box | None
    ways = duration(cell.reading.remaining_s)
    share = None if cell.value is None else cell.share
    if slot is Slot.HERO:
        place, foot = hero_value(cell, ways)
        if share is None:
            hero_picture(cell, place, foot)
        else:
            hero_foot(cell, foot, Ways((((str(percent(share * 100)), "%"),),)))
    elif slot is Slot.ROW:
        place = row_bar(cell, draw_row(cell, ways, foot=0 if share is None else 5))
    else:
        with_bar = share is not None and slot is Slot.TILE
        place = tile_bar(draw_tile(cell, ways, foot=with_bar, icon=True))
    if place is not None and share is not None:
        draw_bar(cell.canvas, place, share, cell.fill, cell.theme)
