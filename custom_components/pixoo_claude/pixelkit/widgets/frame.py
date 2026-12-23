"""The common skeletons, so that all widgets on a page line up.

Rows put words on the left and the value on the right. Tiles and chips put the
label on top and centre everything. A widget asks for ``foot`` rows and gets
back the box to draw its bar or graph in. When the value is old, its age takes
that place and the widget gets None.

Every size is noted in ``cell.agreed``, so that cells side by side end up with
the same one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import Box
from ..fonts import HUGE, LARGE, MEDIUM, SMALL, WORD, XLARGE
from ..icons import ICON_SIZE
from ..parts import (
    ICON_GAP,
    draw_icon,
    draw_label,
    fit_value,
    has_icon,
    numerals_up_to,
)
from ..text import fit, label_text, shorter_names

if TYPE_CHECKING:
    from ..fonts import Font
    from ..numbers import Ways
    from .base import Cell

TALL = 20
"""Rows at least this high put the bar or graph below, over the full width."""
BANNER = 30
"""Rows at least this high show a word with its picture above."""
WORDS_GAP = 3
"""Dark columns between the words and the value of a row."""


def draw_value(
    cell: Cell,
    box: Box,
    ways: Ways | None = None,
    *,
    align: str = "centre",
    sit: bool = False,
) -> Box:
    """Draw the value or its word, as big as fits. Returns the area it took.

    ``sit`` puts it on the lowest row of the box instead of in the middle.
    """
    agreed = cell.agreed
    if cell.word and ways is None:
        room = min(box.h, agreed.word)
        fonts = [f for f in (WORD, MEDIUM, SMALL) if f.height <= room] or [SMALL]
        text, font = fit(cell.word.upper(), fonts, box.w)
        agreed.word = min(agreed.word, font.height)
        width, height = font.width(text), font.height
        x = box.right - width if align == "right" else box.x + (box.w - width) // 2
        y = box.bottom - height if sit else box.y + (box.h - height) // 2
        cell.canvas.text(x, y, text, font, cell.ink)
    else:
        sizes = numerals_up_to(min(box.h, agreed.digits))
        value = fit_value(ways or cell.ways, sizes, box.w)
        if not cell.missing:  # a dash says nothing about the room others need
            agreed.digits = min(agreed.digits, value.height)
            agreed.numbers = True
        width, height = value.width, value.height
        x = box.right - width if align == "right" else box.x + (box.w - width) // 2
        y = box.bottom - height if sit else box.y + (box.h - height) // 2
        value.draw(cell.canvas, x, y, cell.ink, cell.quiet)
    return Box(x, y, width, height)


# --- rows --------------------------------------------------------------------


def _share(
    cell: Cell, ways: Ways | None, width: int, least: int, height: int
) -> tuple[int, int, str]:
    """Width and height for the value, and the label that goes with it.

    A label may lose whole words before the value gets small, but a smaller
    value beats a label cut inside a word. ``least`` is the width that anything
    else on the left needs.
    """
    agreed = cell.agreed
    height = min(height, agreed.word if cell.word and ways is None else agreed.digits)
    label = label_text(cell.reading.label)
    names = shorter_names(label)
    ways = ways or (None if cell.word else cell.ways)
    fonts = [f for f in (XLARGE, LARGE, MEDIUM, SMALL) if f.height <= height]
    if ways is None:
        fonts = [f for f in (WORD, MEDIUM, SMALL) if f.height <= height]
    for font in fonts:
        for name in names if font.height >= LARGE.height else names[:1]:
            words = max(SMALL.width(name), least)
            # Small letters may come one column closer. Big digits may not.
            tight = font.height < LARGE.height
            for gap in (WORDS_GAP, WORDS_GAP - 1) if tight else (WORDS_GAP,):
                free = width - words - gap if words else width
                if _fits(cell, ways, font, free):
                    return free, font.height, name
    if len(names) > 1:
        # Not even small letters leave room for the whole name.
        for name in names[1:]:
            free = width - max(SMALL.width(name), least) - WORDS_GAP
            for font in fonts:
                if _fits(cell, ways, font, free):
                    return free, font.height, name
    return width // 2, height, label


def _fits(cell: Cell, ways: Ways | None, font: Font, free: int) -> bool:
    if ways is None:
        return font.width(cell.word.upper()) <= free
    value = fit_value(ways, numerals_up_to(font.height), free)
    return value.width <= free and value.font is font and value.parts in ways.good


def draw_row(cell: Cell, ways: Ways | None = None, foot: int = 0) -> Box | None:
    """Draw the words and the value of a row. Returns where the foot goes."""
    if cell.box.h >= BANNER and cell.word and ways is None:
        _banner(cell)
        return None
    if cell.box.h >= TALL:
        return _tall_row(cell, ways, foot)
    canvas, box, theme = cell.canvas, cell.box, cell.theme
    if cell.icons:
        column, box = box.cut_left(ICON_SIZE, ICON_GAP - ICON_SIZE)
        y = column.y + (column.h - ICON_SIZE) // 2
        icon = cell.reading.icon
        draw_icon(canvas, column.x, y, icon, cell.symbol, theme.muted)
    least = 0
    if foot or cell.note:
        least = max(16, SMALL.width(cell.note.upper()))
    if _stacked(cell, box, ways):
        return None
    limit = min(box.h, LARGE.height)
    room, height, label = _share(cell, ways, box.w, least, limit)
    place = Box(box.right - room, box.y + (box.h - height) // 2, room, height)
    area = draw_value(cell, place, ways, align="right")
    left = max(0, area.x - box.x - WORDS_GAP + 1)
    if foot or cell.note:
        draw_label(canvas, box.x, box.y, left, label, theme.muted)
        below = Box(box.x, box.y + 7, left - 1, box.h - 7)
        if cell.note:
            draw_label(canvas, below.x, below.y, left, cell.note, theme.muted)
            return None
        return below if left >= 9 else None
    y = box.y + (box.h - SMALL.height) // 2
    draw_label(canvas, box.x, y, left, label, theme.muted)
    return None


def _stacked(cell: Cell, box: Box, ways: Ways | None) -> bool:
    """Draw a word below its label, if this page does that.

    Beside their labels, words such as CLOSED only fit in small letters. When
    all rows hold words and one of them does not fit, all go below.
    """
    agreed, theme = cell.agreed, cell.theme
    if not cell.word or ways is not None or box.h < SMALL.height + 1 + MEDIUM.height:
        return False
    label = label_text(cell.reading.label)
    if MEDIUM.width(cell.word.upper()) + WORDS_GAP + SMALL.width(label) > box.w:
        agreed.stacked = True
    if agreed.numbers or not agreed.stacked or not label or cell.note:
        return False
    draw_label(cell.canvas, box.x, box.y, box.w, label, theme.muted)
    text, font = fit(cell.word.upper(), (MEDIUM, SMALL), box.w)
    cell.canvas.text(box.x, box.bottom - font.height, text, font, cell.ink)
    return True


def row_bar(cell: Cell, place: Box | None) -> Box | None:
    """Where a bar goes in the foot of a row."""
    if place is None:
        return None
    if cell.box.h >= BANNER:
        return Box(place.x, cell.box.y + XLARGE.height + 5, place.w, 7)
    if cell.box.h >= TALL:
        return place
    return Box(place.x, place.y, place.w, 4)


def _tall_row(cell: Cell, ways: Ways | None, foot: int) -> Box | None:
    canvas, box, theme, agreed = cell.canvas, cell.box, cell.theme, cell.agreed
    line, rest = box, None
    if foot and not cell.note:
        height = min(XLARGE.height, box.h - foot - 1)
        line = Box(box.x, box.y, box.w, height)
        rest = Box(box.x, box.bottom - foot, box.w, foot)
    icon = ICON_GAP if wants_icon(cell) and not cell.note else 0
    if not icon:
        agreed.icons = False
    least = SMALL.width(cell.note.upper())
    room, height, label = _share(cell, ways, line.w, least, line.h)
    if agreed.icons:
        # A picture is welcome, but not at the cost of the value or the name.
        beside = _share(cell, ways, line.w - icon, least, line.h)
        if beside[1:] == (height, label):
            room = beside[0]
        else:
            agreed.icons = False
    place = Box(line.right - room, line.y + (line.h - height) // 2, room, height)
    area = draw_value(cell, place, ways, align="right")
    x, left = line.x, max(0, area.x - line.x - WORDS_GAP + 1)
    if cell.note:
        y = line.y + (line.h - 13) // 2
        draw_label(canvas, x, y, left, label, theme.muted)
        draw_label(canvas, x, y + 8, left, cell.note, theme.muted)
        return None
    if agreed.icons:
        y = line.y + (line.h - ICON_SIZE) // 2
        draw_icon(canvas, x, y, cell.reading.icon, cell.symbol, theme.muted)
        x, left = x + ICON_GAP, left - ICON_GAP
    fonts = [f for f in (MEDIUM, SMALL) if f.height <= agreed.label]
    text, font = fit(label, fonts, left)
    agreed.label = min(agreed.label, font.height)
    y = line.y + (line.h - font.height) // 2
    canvas.text(x, y, text, font, theme.muted)
    return rest


def _banner(cell: Cell) -> None:
    """Draw a word over the full width, with picture and label above it."""
    canvas, box, theme = cell.canvas, cell.box, cell.theme
    size = 2 * ICON_SIZE
    head = Box(box.x, box.y, box.w, size)
    text = label_text(cell.note or cell.reading.label)
    icon = size + 5 if wants_icon(cell) else 0
    text, font = fit(text, (MEDIUM, SMALL), box.w - icon)
    x = box.x + (box.w - icon - font.width(text)) // 2
    draw_icon(canvas, x, head.y, cell.reading.icon, cell.symbol, theme.muted, 2)
    y = head.y + (size - font.height) // 2
    canvas.text(x + icon, y, text, font, theme.muted)
    draw_value(cell, Box(box.x, head.bottom, box.w, box.h - size), sit=True)


# --- tiles -------------------------------------------------------------------


def draw_tile(
    cell: Cell,
    ways: Ways | None = None,
    foot: bool = False,
    *,
    icon: bool = False,
) -> Box | None:
    """Draw a tile or chip, centred. Returns where the foot goes.

    Tiles have fixed places for label, value and foot, whatever they hold, so
    that the numbers of two neighbours stand on one line.
    """
    if cell.box.h < TALL:
        _chip(cell, ways)
        return None
    canvas, box, theme, agreed = cell.canvas, cell.box, cell.theme, cell.agreed
    draw_label(
        canvas, box.x, box.y, box.w, cell.reading.label, theme.muted, centre=True
    )
    picture = icon and wants_icon(cell) and not cell.note
    agreed.foot = agreed.foot or foot or picture or bool(cell.note)
    tall = box.h >= 2 * TALL
    digits = HUGE.height if tall else LARGE.height
    room = box.h - SMALL.height
    if not agreed.foot:
        draw_value(cell, Box(box.x, box.y + SMALL.height + 2, box.w, room - 2), ways)
        return None
    low = min(16 if tall else 7, room - digits - 3)
    above = (room - digits - low + 1) // 2
    line = Box(box.x, box.y + SMALL.height + above, box.w, digits)
    draw_value(cell, line, ways, sit=True)
    below = Box(box.x + 1, box.bottom - low, box.w - 2, low)
    if cell.note:
        y = below.y + (below.h - SMALL.height) // 2
        draw_label(canvas, below.x, y, below.w, cell.note, theme.muted, centre=True)
        return None
    if foot:
        return below
    scale = 2 if tall else 1
    size = scale * ICON_SIZE
    if picture and line.bottom + 2 <= box.bottom - size:
        x = box.x + (box.w - size) // 2
        name = cell.reading.icon
        y = box.bottom - size
        draw_icon(canvas, x, y, name, cell.symbol, theme.muted, scale)
    return None


def tile_bar(place: Box | None) -> Box | None:
    """Where a bar goes in the foot of a tile: in the middle of it."""
    if place is None:
        return None
    thick = 6 if place.h > 8 else 4
    y = place.y + (place.h - thick + 1) // 2
    return Box(place.x, y, place.w, thick)


def _chip(cell: Cell, ways: Ways | None) -> None:
    canvas, box, theme = cell.canvas, cell.box, cell.theme
    label = label_text(cell.reading.label)
    if label:
        head, box = box.cut_top(SMALL.height, 2)
        # Chips stand close together, so their labels keep a little more apart.
        side = 1 if box.w < 24 else 0
        width = head.w - 2 * side
        x = head.x + side
        draw_label(canvas, x, head.y, width, label, theme.muted, centre=True)
    draw_value(cell, box, ways)


def wants_icon(cell: Cell) -> bool:
    """Whether the reading has a picture."""
    return has_icon(cell.reading.icon)
