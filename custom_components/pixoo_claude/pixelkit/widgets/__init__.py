"""All widgets. To add one, write its file and import it here."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from ..canvas import Canvas
from ..model import WidgetKind
from ..parts import has_graph
from . import bar, countdown, gauge, number, sparkline, status
from .base import REGISTRY, Agreed, Cell, Slot, widget

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = [
    "REGISTRY",
    "Cell",
    "Slot",
    "choose",
    "draw_cell",
    "draw_cells",
    "resolve",
    "widget",
]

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


def resolve(cell: Cell) -> WidgetKind:
    """Say which widget will draw a reading: the wanted one, or one that fits."""
    kind = cell.reading.widget
    if kind not in REGISTRY:
        kind = choose(cell)
    slot = Slot.of(cell.box)
    while slot not in REGISTRY[kind].slots:
        kind = REGISTRY[kind].fallback
    return kind


def draw_cell(cell: Cell) -> None:
    """Draw a reading."""
    REGISTRY[resolve(cell)].draw(cell)


def draw_cells(cells: Sequence[Cell]) -> None:
    """Draw the readings of a page in sizes that agree.

    Boxes of the same shape share their font sizes: each is drawn unseen first,
    and the smallest size that any of them needed counts for all. The first
    round only finds out whether there is room for pictures.

    A value that is old is measured as if it were not. Its age takes room, and
    that must not make the numbers next to it small.
    """
    shared: dict[tuple[Slot, int], Agreed] = {}
    for cell in cells:
        shared.setdefault((Slot.of(cell.box), cell.box.h), Agreed())
    for _ in range(2):
        for agreed in shared.values():
            agreed.settle()
        for cell in cells:
            agreed = shared[Slot.of(cell.box), cell.box.h]
            fresh = replace(cell.reading, stale_s=None)
            draw_cell(replace(cell, canvas=Canvas(), agreed=agreed, reading=fresh))
            # The age goes where tiles have their foot, on one line for all.
            agreed.foot = agreed.foot or bool(cell.note)
    for cell in cells:
        agreed = shared[Slot.of(cell.box), cell.box.h]
        draw_cell(replace(cell, agreed=replace(agreed)))
