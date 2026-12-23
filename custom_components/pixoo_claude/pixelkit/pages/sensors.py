"""One to four readings, each with its own widget."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from ..canvas import SAFE, Box
from ..fonts import MEDIUM
from ..model import Layout, Severity
from ..parts import has_icon
from ..widgets import Cell, draw_cell
from .chrome import BODY, CLOSING, draw_corners, draw_header

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import Reading, SensorPage, Style
    from ..theme import Theme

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
    return 3 if any(map(_alarming, page.readings[:4])) else 0


def _slots(layout: Layout, count: int, body: Box) -> list[Box]:
    """Divide the body between the readings."""
    if count == 1:
        return [body]
    if layout is Layout.HERO:
        chips = 15
        top, foot = body.cut_top(body.h - chips - 4, 4)
        return [top, *foot.columns(count - 1, 4 if count == 3 else 3)]
    if layout is Layout.GRID:
        if count == 2:
            return body.columns(2, 4)
        upper, lower = body.rows(2, 4)
        # Two dark columns between tiles, so that a label gets all of its half.
        right = lower.columns(2, 2)
        return [upper, *right] if count == 3 else [*upper.columns(2, 2), *right]
    return body.rows(count, 4)


def draw(
    canvas: Canvas, page: SensorPage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the page, or one frame of its burst."""
    readings = page.readings[:4]
    count = len(readings)
    lit = phase is None or page.highlight or phase % 2 == 1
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
    if header:
        draw_header(canvas, style, theme, title)
    icons = layout is Layout.ROWS and any(has_icon(r.icon) for r in readings)
    for reading, box in zip(readings, _slots(layout, count, body), strict=True):
        cell = Cell(
            canvas=canvas,
            box=box,
            reading=replace(reading, label="") if header and count == 1 else reading,
            theme=theme,
            lit=lit or not _alarming(reading),
            icons=icons,
            titled=header and count == 1,
        )
        draw_cell(cell)
    if page.highlight and phase is not None:
        draw_corners(canvas, theme.accent, CLOSING[phase])
