"""Something with an end: a print, a wash, a timer."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import Box
from ..fonts import HUGE, LARGE, MEDIUM, SMALL, WORD, XLARGE
from ..icons import BIG_CHECK, FLAG, ICON_SIZE, get_icon, scaled
from ..model import Severity
from ..numbers import Ways, duration, finite, percent
from ..parts import (
    draw_bar,
    draw_icon,
    draw_label,
    fit_value,
    has_icon,
    numerals_up_to,
)
from ..text import clean, fit, label_text, wrap
from ..widgets import Cell
from .chrome import BLINK, BODY, draw_header, is_lit

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import JobPage, Style
    from ..theme import Colour, Theme


ENDS = "ENDS"
"""Says that the clock time below it is not the time now."""


def frames(page: JobPage) -> int:
    """How many moving frames this page wants before the still."""
    return BLINK if page.severity >= Severity.CRITICAL else 0


def draw(
    canvas: Canvas, page: JobPage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the page, or one frame of its burst."""
    calm = page.severity == Severity.OK
    tint = theme.accent if calm else theme.status(page.severity)
    progress = finite(page.progress)
    share = None if progress is None else min(100.0, max(0.0, progress)) / 100
    if calm and not page.done and share is None:
        # The picture is shown big, so the header has room for the clock.
        draw_header(canvas, style, theme, page.title)
        _open_ended(canvas, page, theme)
        return
    draw_header(canvas, style, theme, page.title, icon=page.icon, tint=tint)
    if page.done:
        _done(canvas, page, theme)
        return

    top, rest = BODY.cut_top(XLARGE.height, 4)
    bar, rest = rest.cut_top(7, 4)
    if share is None or (share == 0 and not calm):
        # An empty bar would claim that it has only just begun.
        top = Box(top.x, top.y, top.w, bar.bottom - top.y)
    else:
        draw_bar(canvas, bar, share, tint if is_lit(phase) else theme.off(tint), theme)
    if calm and share is not None:
        _running(canvas, page, theme, top, rest, share)
    else:
        _word(canvas, top, page.state or "problem", theme, tint)
        _reason(canvas, page.detail, rest, theme)


def _running(
    canvas: Canvas,
    page: JobPage,
    theme: Theme,
    top: Box,
    rest: Box,
    share: float,
) -> None:
    """Draw the time left on top, then the facts."""
    left = finite(page.remaining_s)
    timed = left is not None and left > 0
    done = Ways((((str(percent(share * 100)), "%"),),))
    _number(canvas, top, duration(left) if timed else done, theme)

    # Percent on the left, the clock time it ends on the right. Alone, either
    # goes in the middle.
    facts, foot = rest.cut_top(MEDIUM.height, 4)
    known = fit_value(done, (MEDIUM,), 24) if timed else None
    end = label_text(page.finish_at)
    space = facts.w - (known.width + 4 if known else 0)
    end, font = fit(end, (MEDIUM, SMALL), space - 10)
    end_width = font.width(end) + 10 if end else 0
    if known is not None:
        x = facts.x if end else facts.x + (facts.w - known.width) // 2
        known.draw(canvas, x, facts.y, theme.ink, theme.muted)
    if end:
        spare = facts.w - end_width
        x = facts.x + (spare if known else spare // 2)
        canvas.bitmap(x, facts.y, FLAG, theme.muted)
        y = facts.y + (facts.h - font.height) // 2
        canvas.text(x + 10, y, end, font, theme.ink)

    if page.readings:
        _readings(canvas, page, foot, theme)
        return
    # The time left already says that it runs.
    text = page.detail or ("" if timed else page.state)
    y = foot.bottom - SMALL.height
    draw_label(canvas, foot.x, y, foot.w, text, theme.muted, centre=True)


def _number(canvas: Canvas, box: Box, ways: Ways, theme: Theme) -> None:
    """Draw a time or percentage in the middle of a box, as big as fits."""
    value = fit_value(ways, numerals_up_to(box.h), box.w)
    x = box.x + (box.w - value.width) // 2
    y = box.y + (box.h - value.height) // 2
    value.draw(canvas, x, y, theme.ink, theme.muted)


def _open_ended(canvas: Canvas, page: JobPage, theme: Theme) -> None:
    """Draw a running job whose progress nobody knows.

    There is no bar, because an empty one would claim that it has just begun.
    A big picture of the machine fills that place.
    """
    left = finite(page.remaining_s)
    timed = left is not None and left > 0
    last = Box(BODY.x, BODY.bottom - 8, BODY.w, 8)
    crowded = bool(page.readings or (page.detail and timed))
    if page.readings:
        _readings(canvas, page, last, theme)
    elif crowded:
        y = last.bottom - SMALL.height
        draw_label(canvas, last.x, y, last.w, page.detail, theme.muted, centre=True)

    size = 2 * ICON_SIZE
    end = clean(page.finish_at).upper()
    if timed:
        top = Box(BODY.x, BODY.y, BODY.w, HUGE.height)
        _number(canvas, top, duration(left), theme)
        y = top.bottom + (2 if crowded else 7)
        _picture_and_end(canvas, page, Box(BODY.x, y, BODY.w, size), end, theme)
        return
    word = page.state or ("" if end else "--")
    if not end:
        factor = 2 if crowded else 3
        size = factor * ICON_SIZE if has_icon(page.icon) else 0
        room = BODY.h - (10 if crowded else 0)
        text, font = fit(clean(word).upper(), (WORD, MEDIUM, SMALL), BODY.w)
        y = BODY.y + (room - size - (5 if size else 0) - font.height) // 2
        x = BODY.x + (BODY.w - size) // 2
        draw_icon(canvas, x, y, page.icon, theme.accent, theme.muted, factor)
        y += size + 5 if size else 0
        canvas.centred(BODY, y, text, font, theme.ink)
        return
    # Only the clock time is known: what it is on top, when it ends below.
    icon = size + 5 if has_icon(page.icon) else 0
    text, font = fit(clean(word).upper(), (MEDIUM, SMALL), BODY.w - icon)
    x = BODY.x + (BODY.w - icon - font.width(text)) // 2
    draw_icon(canvas, x, BODY.y, page.icon, theme.accent, theme.muted, 2)
    y = BODY.y + (size - font.height) // 2
    canvas.text(x + icon, y, text, font, theme.ink)
    y = BODY.y + size + (2 if crowded else 6)
    canvas.centred(BODY, y, ENDS, SMALL, theme.muted)
    fonts = [f for f in (LARGE if crowded else XLARGE, MEDIUM) if f.has(end)]
    text, font = fit(end, fonts or (SMALL,), BODY.w)
    canvas.centred(
        BODY, y + SMALL.height + (1 if crowded else 4), text, font, theme.ink
    )


def _picture_and_end(
    canvas: Canvas, page: JobPage, box: Box, end: str, theme: Theme
) -> None:
    """Draw the machine on the left and its end on the right. Alone: centred."""
    icon = box.h if has_icon(page.icon) else 0
    fonts = [f for f in (LARGE, MEDIUM, SMALL) if f.has(end)]
    text, font = fit(end, fonts, box.w - icon - 6)
    wide = max(font.width(text), SMALL.width(ENDS)) if end else 0
    gap = 6 if icon and wide else 0
    x = box.x + (box.w - icon - gap - wide) // 2
    draw_icon(canvas, x, box.y, page.icon, theme.accent, theme.muted, 2)
    if not wide:
        return
    x += icon + gap
    canvas.text(x, box.y, ENDS, SMALL, theme.muted)
    canvas.text(x, box.bottom - font.height, text, font, theme.ink)


def _word(canvas: Canvas, box: Box, word: str, theme: Theme, ink: Colour) -> None:
    """One word in the middle, as big as fits."""
    text, font = fit(clean(word).upper(), (WORD, MEDIUM, SMALL), box.w)
    canvas.centred(box, box.y + (box.h - font.height) // 2, text, font, ink)


def _reason(canvas: Canvas, detail: str, box: Box, theme: Theme) -> None:
    """Why it stopped, over as many lines as it needs."""
    text = clean(detail)
    lines, whole = wrap(text, MEDIUM, box.w, 2)
    font, step = MEDIUM, 10
    if not whole:
        lines, _ = wrap(text.upper(), SMALL, box.w, 3)
        font, step = SMALL, 7
    used = len(lines) * step - (step - font.height)
    y = box.y + max(0, (box.h - used) // 2)
    for index, line in enumerate(lines):
        canvas.centred(box, y + index * step, line, font, theme.ink)


def _readings(canvas: Canvas, page: JobPage, box: Box, theme: Theme) -> None:
    """Up to three small values on the last line."""
    readings = page.readings[:3]
    for reading, place in zip(readings, box.columns(len(readings), 4), strict=True):
        cell = Cell(canvas, place, reading, theme)
        rows = get_icon(reading.icon)
        side = len(rows[0]) + 2 if rows else 0
        y = place.bottom - 8
        if cell.word:
            text, font = fit(cell.word.upper(), (MEDIUM, SMALL), place.w - side)
            width = font.width(text)
        else:
            value = fit_value(cell.ways, (MEDIUM, SMALL), place.w - side)
            width = value.width
        x = place.x + (place.w - side - width) // 2
        if rows:
            draw_icon(canvas, x, y, reading.icon, cell.symbol, theme.muted)
        if cell.word:
            canvas.text(x + side, y + 7 - font.height, text, font, cell.ink)
        else:
            value.draw(canvas, x + side, y + 7 - value.height, cell.ink, cell.quiet)


def _done(canvas: Canvas, page: JobPage, theme: Theme) -> None:
    """Draw a big tick, or a warning sign if it ended badly."""
    good = page.severity == Severity.OK
    tint = theme.status(page.severity)
    rows = BIG_CHECK if good else scaled(get_icon("alert") or ("",), 2)
    picture, rest = BODY.cut_top(16, 5)
    x = picture.x + (picture.w - len(rows[0])) // 2
    canvas.bitmap(x, picture.y + (16 - len(rows)) // 2, rows, tint, theme.muted)
    word, rest = rest.cut_top(WORD.height, 0)
    _word(canvas, word, page.state or "done", theme, tint)
    detail = page.detail or page.finish_at
    y = rest.bottom - SMALL.height - 1
    draw_label(canvas, rest.x, y, rest.w, detail, theme.muted, centre=True)
