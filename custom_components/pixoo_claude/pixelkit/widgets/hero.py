"""Shared by the widgets that can fill the whole panel."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import Box
from ..fonts import MEDIUM, SMALL
from ..parts import draw_label

if TYPE_CHECKING:
    from .base import Cell


def hero_label(cell: Cell) -> Box:
    """Draw the label, or the age of an old value, on top. Returns the rest."""
    label = "" if cell.titled else cell.reading.label
    text = cell.note or label
    if not text:
        return cell.box
    head, rest = cell.box.cut_top(MEDIUM.height, 4)
    draw_label(
        cell.canvas,
        head.x,
        head.y,
        head.w,
        text,
        cell.theme.muted,
        centre=True,
        fonts=(MEDIUM, SMALL),
    )
    return rest
