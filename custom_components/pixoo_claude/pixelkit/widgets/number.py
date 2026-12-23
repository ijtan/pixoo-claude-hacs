"""Just the value, as big as it fits."""

from __future__ import annotations

from ..model import WidgetKind
from .base import Cell, Slot, widget
from .frame import draw_row, draw_tile
from .hero import hero_picture, hero_value


@widget(WidgetKind.NUMBER, *Slot)
def number(cell: Cell) -> None:
    """Draw the value alone. The one widget that fits every slot."""
    slot = Slot.of(cell.box)
    if slot is Slot.ROW:
        draw_row(cell)
    elif slot is Slot.HERO:
        hero_picture(cell, *hero_value(cell))
    else:
        draw_tile(cell, icon=True)
