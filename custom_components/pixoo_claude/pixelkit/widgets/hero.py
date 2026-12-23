"""One reading over the whole panel: where its parts go.

The number is always 21 rows high at the same place, on usage pages too, so
that it does not hop when the pages rotate. The bar has its own place below it,
and whatever explains the number goes under that.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from ..canvas import Box
from ..fonts import HUGE, LARGE, MEDIUM, SMALL
from ..icons import ICON_SIZE
from ..numbers import number
from ..parts import draw_icon, draw_label, fit_value, has_icon, numerals_up_to
from .frame import draw_value

if TYPE_CHECKING:
    from ..numbers import Ways
    from .base import Cell

HOME = 49
"""Rows below a page header."""
VALUE = HUGE.height
GAP = 5
BAR = 8


def hero_box(cell: Cell) -> Box:
    """Room for the number and what is below it. Draws the label if needed."""
    box = cell.box
    if not cell.titled and cell.reading.label:
        return hero_note(replace(cell, reading=replace(cell.reading, stale_s=None)))
    if box.h > HOME:  # no header: stay where the number is on other pages
        return Box(box.x, box.bottom - HOME, box.w, HOME)
    return box


def hero_note(cell: Cell) -> Box:
    """Draw the age of an old value, or the label, on top. Returns the rest.

    For the widgets whose picture fills everything below the header.
    """
    text = cell.note or ("" if cell.titled else cell.reading.label)
    if not text:
        return cell.box
    head, rest = cell.box.cut_top(MEDIUM.height, 4)
    fonts = (MEDIUM, SMALL)
    muted = cell.theme.muted
    draw_label(
        cell.canvas, head.x, head.y, head.w, text, muted, centre=True, fonts=fonts
    )
    return rest


def hero_value(cell: Cell, ways: Ways | None = None) -> tuple[Box, Box]:
    """Draw the number. Returns the places for a bar and for the rest."""
    top, below = hero_box(cell).cut_top(VALUE, GAP)
    draw_value(cell, top, ways)
    return below.cut_top(BAR, GAP)


def hero_foot(cell: Cell, box: Box, ways: Ways | None = None) -> None:
    """Draw the age of an old value, or else a second value, below the bar."""
    canvas, theme = cell.canvas, cell.theme
    if box.h < SMALL.height:
        return
    if cell.note:
        fonts = (MEDIUM, SMALL) if box.h >= MEDIUM.height else (SMALL,)
        y = box.y + min(1, box.h - fonts[0].height)
        draw_label(
            canvas, box.x, y, box.w, cell.note, theme.muted, centre=True, fonts=fonts
        )
    elif ways is not None:
        shown = fit_value(ways, numerals_up_to(min(box.h, LARGE.height)), box.w)
        x = box.x + (box.w - shown.width) // 2
        shown.draw(canvas, x, box.y, theme.ink, theme.muted)


def hero_picture(cell: Cell, bar: Box, foot: Box) -> None:
    """Draw the reading's picture, or its age, below a number without a bar."""
    if cell.note:
        hero_foot(cell, Box(bar.x, bar.y + 4, bar.w, foot.bottom - bar.y - 4))
        return
    size = 2 * ICON_SIZE
    if has_icon(cell.reading.icon) and bar.y + 2 + size <= cell.box.bottom:
        x = bar.x + (bar.w - size) // 2
        icon, theme = cell.reading.icon, cell.theme
        draw_icon(cell.canvas, x, bar.y + 2, icon, cell.symbol, theme.muted, 2)


def draw_limits(cell: Cell, box: Box) -> None:
    """Write what the two ends of a big bar or dial stand for."""
    if cell.range is None:
        return
    muted = cell.theme.muted
    for limit, right in zip(cell.range, (False, True), strict=True):
        shown = fit_value(number(limit), (SMALL,), box.w // 2 - 2)
        x = box.right - shown.width if right else box.x
        shown.draw(cell.canvas, x, box.y, muted, muted)
