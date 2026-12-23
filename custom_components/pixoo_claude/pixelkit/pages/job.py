"""Something with an end: a print, a wash, a timer."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import Box
from ..fonts import MEDIUM, SMALL, WORD, XLARGE
from ..icons import BIG_CHECK, FLAG, get_icon, scaled
from ..model import Severity
from ..numbers import Ways, duration, finite, percent
from ..parts import draw_bar, draw_icon, draw_label, fit_value, numerals_up_to
from ..text import clean, fit, label_text, wrap
from ..widgets import Cell
from .chrome import BODY, draw_header

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import JobPage, Style
    from ..theme import Colour, Theme


def frames(page: JobPage) -> int:
    """How many moving frames this page wants before the still."""
    return 3 if page.severity >= Severity.CRITICAL else 0


def draw(
    canvas: Canvas, page: JobPage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the page, or one frame of its burst."""
    lit = phase is None or phase % 2 == 1
    calm = page.severity == Severity.OK
    tint = theme.accent if calm else theme.status(page.severity)
    draw_header(canvas, style, theme, page.title, icon=page.icon, tint=tint)
    if page.done:
        _done(canvas, page, theme)
        return

    progress = finite(page.progress)
    share = None if progress is None else min(100.0, max(0.0, progress)) / 100
    top, rest = BODY.cut_top(XLARGE.height, 4)
    bar, rest = rest.cut_top(7, 4)
    if share is None or (share == 0 and not calm):
        # An empty bar would claim that it has only just begun.
        end = bar.bottom
        if calm and not page.finish_at.strip():
            end = rest.y + MEDIUM.height  # nor are there any facts to show
        top = Box(top.x, top.y, top.w, end - top.y)
    else:
        draw_bar(canvas, bar, share, tint if lit else theme.track, theme)
    if calm:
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
    share: float | None,
) -> None:
    """Draw the time left on top, then the facts."""
    left = finite(page.remaining_s)
    timed = left is not None and left > 0
    done = None
    if share is not None:
        done = Ways((((str(percent(share * 100)), "%"),),))
    big = duration(left) if timed else done
    if big is None:
        _word(canvas, top, page.state or "--", theme, theme.ink)
    else:
        value = fit_value(big, numerals_up_to(top.h), top.w)
        x = top.x + (top.w - value.width) // 2
        y = top.y + (top.h - value.height) // 2
        value.draw(canvas, x, y, theme.ink, theme.muted)

    # Percent on the left, the clock time it ends on the right. Alone, either
    # goes in the middle.
    facts, foot = rest.cut_top(MEDIUM.height, 4)
    known = fit_value(done, (MEDIUM,), 24) if done and timed else None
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
    text = page.detail or (page.state if big is not None else "")
    y = foot.bottom - SMALL.height
    draw_label(canvas, foot.x, y, foot.w, text, theme.muted, centre=True)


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
            draw_icon(canvas, x, y, reading.icon, cell.symbol)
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
    canvas.bitmap(x, picture.y + (16 - len(rows)) // 2, rows, tint)
    word, rest = rest.cut_top(WORD.height, 0)
    _word(canvas, word, page.state or "done", theme, tint)
    detail = page.detail or page.finish_at
    y = rest.bottom - SMALL.height - 1
    draw_label(canvas, rest.x, y, rest.w, detail, theme.muted, centre=True)
