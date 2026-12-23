"""The common skeletons, so that all widgets on a page line up.

Rows put words on the left and the value on the right. Tiles and chips put the
label on top and centre everything. A widget asks for ``foot`` rows and gets
back the box to draw its bar or graph in. When the value is old, its age takes
that place and the widget gets None.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import Box
from ..fonts import LARGE, MEDIUM, SMALL, WORD
from ..icons import ICON_SIZE
from ..parts import (
    ICON_GAP,
    draw_icon,
    draw_label,
    fit_value,
    has_icon,
    numerals_up_to,
)
from ..text import fit, label_text

if TYPE_CHECKING:
    from ..numbers import Ways
    from .base import Cell

TALL = 20
"""Rows at least this high put the bar or graph below, over the full width."""
WORDS_GAP = 3
"""Dark columns between the words and the value of a row."""


def draw_value(
    cell: Cell, box: Box, ways: Ways | None = None, *, align: str = "centre"
) -> Box:
    """Draw the value or its word, as big as fits. Returns the area it took."""
    if cell.word and ways is None:
        fonts = [f for f in (WORD, MEDIUM, SMALL) if f.height <= box.h] or [SMALL]
        text, font = fit(cell.word.upper(), fonts, box.w)
        width, height = font.width(text), font.height
        x = box.right - width if align == "right" else box.x + (box.w - width) // 2
        y = box.y + (box.h - height) // 2
        cell.canvas.text(x, y, text, font, cell.ink)
    else:
        value = fit_value(ways or cell.ways, numerals_up_to(box.h), box.w)
        width, height = value.width, value.height
        x = box.right - width if align == "right" else box.x + (box.w - width) // 2
        y = box.y + (box.h - height) // 2
        value.draw(cell.canvas, x, y, cell.ink, cell.quiet)
    return Box(x, y, width, height)


def _share(
    cell: Cell, ways: Ways | None, width: int, words: int, height: int
) -> tuple[int, int]:
    """Width and height for the value, so that the words stay whole.

    A smaller value beats a shortened label. If even that is not enough, the
    value keeps half of the row.
    """
    free = width - words - WORDS_GAP if words else width
    ways = ways or (None if cell.word else cell.ways)
    for font in (WORD, LARGE, MEDIUM, SMALL):
        if font.height > height:
            continue
        if ways is None:
            fits = font is not LARGE and font.width(cell.word.upper()) <= free
        else:
            value = fit_value(ways, numerals_up_to(font.height), free)
            fits = value.width <= free and value.parts in ways.good
        if fits:
            return free, font.height
    return max(free, width // 2), height


def draw_row(cell: Cell, ways: Ways | None = None, foot: int = 0) -> Box | None:
    """Draw the words and the value of a row. Returns where the foot goes."""
    if cell.box.h >= TALL:
        return _tall_row(cell, ways, foot)
    canvas, box, theme = cell.canvas, cell.box, cell.theme
    if cell.icons:
        column, box = box.cut_left(ICON_SIZE, ICON_GAP - ICON_SIZE)
        y = column.y + (column.h - ICON_SIZE) // 2
        draw_icon(canvas, column.x, y, cell.reading.icon, cell.symbol)
    label = label_text(cell.reading.label)
    words = max(SMALL.width(label), 16 if foot or cell.note else 0)
    room, height = _share(cell, ways, box.w, words, min(box.h, LARGE.height))
    place = Box(box.right - room, box.y + (box.h - height) // 2, room, height)
    area = draw_value(cell, place, ways, align="right")
    left = max(0, area.x - box.x - WORDS_GAP)
    if foot or cell.note:
        draw_label(canvas, box.x, box.y, left, label, theme.muted)
        below = Box(box.x, box.y + 7, left, box.h - 7)
        if cell.note:
            draw_label(canvas, below.x, below.y, left, cell.note, theme.muted)
            return None
        return below if left >= 8 else None
    y = box.y + (box.h - SMALL.height) // 2
    draw_label(canvas, box.x, y, left, label, theme.muted)
    return None


def _tall_row(cell: Cell, ways: Ways | None, foot: int) -> Box | None:
    canvas, box, theme = cell.canvas, cell.box, cell.theme
    if foot and not cell.note:
        line, rest = box.cut_top(box.h - foot - 3, 3)
    else:
        line, rest = box, None
    label = label_text(cell.reading.label)
    words = max(SMALL.width(label), SMALL.width(cell.note.upper()))
    room, height = _share(cell, ways, line.w, words, line.h)
    place = Box(line.right - room, line.y + (line.h - height) // 2, room, height)
    area = draw_value(cell, place, ways, align="right")
    x, left = line.x, max(0, area.x - line.x - WORDS_GAP)
    if cell.note:
        y = line.y + (line.h - 13) // 2
        draw_label(canvas, x, y, left, label, theme.muted)
        draw_label(canvas, x, y + 8, left, cell.note, theme.muted)
        return None
    if wants_icon(cell) and SMALL.width(label) + ICON_GAP <= left:
        y = line.y + (line.h - ICON_SIZE) // 2
        draw_icon(canvas, x, y, cell.reading.icon, cell.symbol)
        x, left = x + ICON_GAP, left - ICON_GAP
    text, font = fit(label, (MEDIUM, SMALL), left)
    y = line.y + (line.h - font.height) // 2
    canvas.text(x, y, text, font, theme.muted)
    return rest


def draw_tile(
    cell: Cell, ways: Ways | None = None, foot: int = 0, *, icon: bool = False
) -> Box | None:
    """Draw a tile or chip, centred. Returns where the foot goes."""
    canvas, box, theme = cell.canvas, cell.box, cell.theme
    label = label_text(cell.reading.label)
    if label:
        head, box = box.cut_top(SMALL.height, 2 if box.h < TALL else 3)
        # Chips stand close together, so their labels keep a little more apart.
        side = 1 if box.w < 24 else 0
        width = head.w - 2 * side
        draw_label(
            canvas, head.x + side, head.y, width, label, theme.muted, centre=True
        )
    note = cell.note if box.h >= 15 else ""
    below: Box | None = None
    if note:
        foot = SMALL.height
    if foot:
        below = Box(box.x + 1, box.bottom - foot, box.w - 2, foot)
        box = Box(box.x, box.y, box.w, box.h - foot - 3)
    if icon and wants_icon(cell) and box.h >= ICON_SIZE + 2 + SMALL.height:
        gap = 3 if box.h >= ICON_SIZE + 3 + MEDIUM.height else 2
        # Keep picture and value together, in the middle of what is left.
        spare = max(0, box.h - ICON_SIZE - gap - LARGE.height) // 2
        x = box.x + (box.w - ICON_SIZE) // 2
        draw_icon(canvas, x, box.y + spare, cell.reading.icon, cell.symbol)
        top = box.y + spare + ICON_SIZE + gap
        box = Box(box.x, top, box.w, min(LARGE.height, box.bottom - top))
    draw_value(cell, box, ways)
    if note and below is not None:
        draw_label(canvas, below.x, below.y, below.w, note, theme.muted, centre=True)
        return None
    return below


def wants_icon(cell: Cell) -> bool:
    """Whether the reading has a picture."""
    return has_icon(cell.reading.icon)
