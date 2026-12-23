"""All widgets. To add one, write its file and import it here."""

from __future__ import annotations

from ..model import WidgetKind
from ..parts import has_graph
from . import bar, countdown, gauge, number, sparkline, status
from .base import REGISTRY, Cell, Slot, widget

__all__ = ["REGISTRY", "Cell", "Slot", "choose", "draw_cell", "widget"]

_LOADED = (bar, countdown, gauge, number, sparkline, status)


def choose(cell: Cell) -> WidgetKind:
    """Pick a widget for a reading from its data and its slot."""
    reading = cell.reading
    if reading.remaining_s is not None:
        return WidgetKind.COUNTDOWN
    if cell.value is None and (cell.word or reading.text is not None):
        return WidgetKind.STATUS
    slot = Slot.of(cell.box)
    percent = reading.unit.strip() == "%"
    roomy = slot in (Slot.HERO, Slot.TILE) or cell.box.h >= 20
    if roomy and has_graph(reading.history) and not percent:
        return WidgetKind.SPARKLINE
    if cell.range is not None:
        return WidgetKind.GAUGE if slot is Slot.HERO else WidgetKind.BAR
    return WidgetKind.SPARKLINE if has_graph(reading.history) else WidgetKind.NUMBER


def draw_cell(cell: Cell) -> None:
    """Draw a reading with the widget it asks for, or the nearest that fits."""
    kind = cell.reading.widget
    if kind not in REGISTRY:
        kind = choose(cell)
    slot = Slot.of(cell.box)
    while slot not in REGISTRY[kind].slots:
        kind = REGISTRY[kind].fallback
    REGISTRY[kind].draw(cell)
