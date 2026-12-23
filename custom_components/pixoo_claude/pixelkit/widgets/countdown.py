"""Time left, counting down."""

from __future__ import annotations

from ..canvas import Box
from ..model import WidgetKind
from ..numbers import duration
from ..parts import draw_bar
from .base import Cell, Slot, widget
from .frame import TALL, draw_row, draw_tile, draw_value
from .hero import hero_label


@widget(WidgetKind.COUNTDOWN, *Slot)
def countdown(cell: Cell) -> None:
    """Draw the time left, and how far along it is when the value says so."""
    slot = Slot.of(cell.box)
    ways = duration(cell.reading.remaining_s)
    share = None if cell.value is None else cell.share
    place: Box | None
    if slot is Slot.HERO:
        box = hero_label(cell)
        foot = 0 if share is None else 15
        draw_value(cell, Box(box.x, box.y, box.w, box.h - foot), ways)
        place = Box(box.x, box.bottom - 11, box.w, 9)
    elif slot is Slot.ROW:
        place = draw_row(cell, ways, foot=0 if share is None else 5)
        if place is not None and cell.box.h < TALL:
            place = Box(place.x, place.y, place.w, 4)
    else:
        with_bar = share is not None and slot is Slot.TILE
        place = draw_tile(cell, ways, foot=4 if with_bar else 0, icon=True)
    if place is not None and share is not None:
        draw_bar(cell.canvas, place, share, cell.fill, cell.theme)
