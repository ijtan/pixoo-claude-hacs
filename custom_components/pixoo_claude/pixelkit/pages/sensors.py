"""One to four readings, each with its own widget."""

from __future__ import annotations

from dataclasses import replace
from itertools import pairwise
from typing import TYPE_CHECKING

from ..canvas import SAFE, Box
from ..fonts import MEDIUM
from ..model import Layout, Severity, WidgetKind
from ..parts import has_icon
from ..theme import BLACK
from ..widgets import Cell, draw_cells, resolve
from .chrome import BLINK, BODY, CLOSING, draw_corners, draw_header, is_lit

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import Reading, SensorPage, Style
    from ..theme import Theme

_PICTURED = (WidgetKind.NUMBER, WidgetKind.STATUS, WidgetKind.GAUGE)
"""Widgets that show the picture themselves, and big."""
_AUTO = {1: Layout.HERO, 2: Layout.ROWS, 3: Layout.ROWS, 4: Layout.GRID}


def _alarming(reading: Reading) -> bool:
    return (
        reading.severity >= Severity.CRITICAL
        and reading.available
        and reading.stale_s is None
    )


def frames(page: SensorPage) -> int:
    """How many moving frames this page wants before the still."""
    if page.highlight:
        return len(CLOSING)
    return BLINK if any(map(_alarming, page.readings[:4])) else 0


def _slots(layout: Layout, count: int, body: Box) -> list[Box]:
    """Divide the body between the readings."""
    if count == 1:
        return [body]
    if layout is Layout.HERO:
        chips = 15
        top, foot = body.cut_top(body.h - chips - 3, 3)
        return [top, *foot.columns(count - 1, 4 if count == 3 else 1)]
    if layout is Layout.GRID:
        if count == 2:
            return body.columns(2, 4)
        if count == 3:
            # The wide one is a tall row, the tiles below need a little more.
            upper, lower = body.cut_top(body.h - 3 - 24, 3)
        else:
            upper, lower = body.rows(2, 4)
        # Two dark columns between tiles, so that a label gets all of its half.
        right = lower.columns(2, 2)
        return [upper, *right] if count == 3 else [*upper.columns(2, 2), *right]
    # Two rows stand where the two meters of a usage page do.
    return body.rows(count, 5 if count == 2 else 4)


def _dividers(canvas: Canvas, boxes: list[Box], theme: Theme) -> None:
    """Draw a thin line between boxes that stand side by side.

    It only appears where it keeps clear of everything else. Wide labels push
    its top end down, for all lines alike.
    """
    pairs = [(a, b) for a, b in pairwise(boxes) if a.y == b.y and a.right <= b.x]
    for drop in (1, 7) if any(left.h < 20 for left, _ in pairs) else (8,):
        lines = [_clear_line(canvas, left, right, drop) for left, right in pairs]
        if None not in lines:
            for line in filter(None, lines):
                canvas.fill(line, theme.track)
            return


def _clear_line(canvas: Canvas, left: Box, right: Box, drop: int) -> Box | None:
    """Find the column between two boxes that nothing comes near."""
    top = left.y + drop
    middle = (left.right + right.x) // 2
    for x in (middle, middle - 1):
        dark = all(
            canvas.get(near, y) == BLACK
            for near in (x - 1, x, x + 1)
            for y in range(top, left.bottom)
        )
        around = Box(x - 1, top, 4, left.bottom - top)
        crowded = any(mark.box.touches(around) for mark in canvas.marks)
        if dark and not crowded:
            return Box(x, top, 1, left.bottom - top)
    return None


def draw(
    canvas: Canvas, page: SensorPage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the page, or one frame of its burst."""
    readings = page.readings[:4]
    count = len(readings)
    lit = page.highlight or is_lit(phase)
    layout = page.layout
    if layout is Layout.AUTO:
        layout = _AUTO.get(count, Layout.ROWS)
    if count == 0:
        draw_header(canvas, style, theme, page.title)
        canvas.centred(BODY, BODY.y + 20, "NO DATA", MEDIUM, theme.muted)
        return

    title = page.title
    if count == 1:
        title = readings[0].label or title
    # Four readings need every row, and their labels say enough.
    full = count == 4 and layout is not Layout.HERO
    header = not full and bool(title.strip() or style.clock)
    body = BODY if header else SAFE
    boxes = _slots(layout, count, body)
    # A column for pictures is worth its width when most rows have one.
    pictures = sum(has_icon(reading.icon) for reading in readings)
    icons = layout is Layout.ROWS and 2 * pictures >= count
    cells = [
        Cell(
            canvas=canvas,
            box=box,
            reading=replace(reading, label="") if header and count == 1 else reading,
            theme=theme,
            lit=lit or not _alarming(reading),
            icons=icons,
            titled=header and count == 1,
            bare=layout is Layout.HERO and count == 4 and index > 0,
        )
        for index, (reading, box) in enumerate(zip(readings, boxes, strict=True))
    ]
    if header:
        icon, tint = "none", None
        if count == 1 and resolve(cells[0]) not in _PICTURED:
            icon, tint = readings[0].icon, cells[0].symbol
        draw_header(canvas, style, theme, title, icon=icon, tint=tint, spare=True)
    draw_cells(cells)
    if count > 2 or layout is Layout.GRID:
        _dividers(canvas, boxes, theme)
    if page.highlight and phase is not None:
        draw_corners(canvas, theme.accent, CLOSING[phase])
