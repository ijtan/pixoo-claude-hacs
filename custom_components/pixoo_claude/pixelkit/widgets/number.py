"""Just the value, as big as it fits."""

from __future__ import annotations

from ..icons import ICON_SIZE, get_icon, scaled
from ..model import WidgetKind
from .base import Cell, Slot, widget
from .frame import draw_row, draw_tile, draw_value
from .hero import hero_label


@widget(WidgetKind.NUMBER, *Slot)
def number(cell: Cell) -> None:
    """Draw the value alone. The one widget that fits every slot."""
    slot = Slot.of(cell.box)
    if slot is Slot.ROW:
        draw_row(cell)
    elif slot is Slot.HERO:
        box = hero_label(cell)
        rows = get_icon(cell.reading.icon)
        if rows is not None:
            head, box = box.cut_top(ICON_SIZE * 2, 5)
            x = head.x + (head.w - 2 * ICON_SIZE) // 2
            cell.canvas.bitmap(x, head.y, scaled(rows, 2), cell.symbol)
        draw_value(cell, box)
    else:
        draw_tile(cell, icon=True)
