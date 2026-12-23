"""A state in one word: open, off, normal."""

from __future__ import annotations

from ..canvas import Box
from ..fonts import WORD
from ..icons import ICON_SIZE
from ..model import WidgetKind
from ..parts import draw_icon, has_icon
from .base import Cell, Slot, widget
from .frame import draw_row, draw_tile, draw_value
from .hero import hero_note


@widget(WidgetKind.STATUS, *Slot)
def status(cell: Cell) -> None:
    """Draw a picture of the state and its word."""
    slot = Slot.of(cell.box)
    if slot is Slot.ROW:
        draw_row(cell)
    elif slot is Slot.HERO:
        box = hero_note(cell)
        if has_icon(cell.reading.icon):
            factor = 3 if box.h >= 3 * ICON_SIZE + 5 + WORD.height else 2
            size = ICON_SIZE * factor
            top = box.y + (box.h - size - 5 - WORD.height) // 2
            x = box.x + (box.w - size) // 2
            icon, theme = cell.reading.icon, cell.theme
            draw_icon(cell.canvas, x, top, icon, cell.symbol, theme.muted, factor)
            box = Box(box.x, top + size + 5, box.w, WORD.height)
        draw_value(cell, box)
    else:
        draw_tile(cell, icon=True)
