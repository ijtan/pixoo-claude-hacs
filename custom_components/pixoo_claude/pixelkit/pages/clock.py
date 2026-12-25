"""The time, large enough to read from the other side of the room."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import SAFE, Box
from ..fonts import CLOCK, CLOCK_NARROW, MEDIUM, SMALL, WORD
from ..numbers import degrees, finite
from ..text import fit, label_text
from ..theme import BLACK, dim

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import ClockPage
    from ..theme import Theme

_DATE_Y, _FOOT_Y = 31, 53
_LINE = 2
"""Rows of the line of the day."""
_SUN = 4
_GAP = 4


def draw(canvas: Canvas, page: ClockPage, theme: Theme) -> None:
    """Draw the time, the date, and the day as a line with the sun on it."""
    _time(canvas, page, theme)
    date, font = fit(label_text(page.date), (WORD, MEDIUM, SMALL), SAFE.w)
    canvas.centred(
        SAFE, _DATE_Y + (WORD.height - font.height) // 2, date, font, theme.accent
    )
    foot = Box(SAFE.x, _FOOT_Y, SAFE.w, MEDIUM.height)
    if (value := finite(page.temperature)) is not None:
        text = degrees(value)
        canvas.rightward(foot.right, foot.y, text, MEDIUM, theme.ink)
        foot, _ = foot.cut_left(foot.w - MEDIUM.width(text) - _GAP)
    if (passed := finite(page.passed)) is not None:
        _day(canvas, foot, min(1.0, max(0.0, passed)), page.light, theme)


def _time(canvas: Canvas, page: ClockPage, theme: Theme) -> None:
    time, half = label_text(page.time), label_text(page.half)
    font = CLOCK_NARROW if half else CLOCK
    room = SAFE.w - (SMALL.width(half) + 2 if half else 0)
    if not font.has(time) or font.width(time) > room:
        time, font = fit(time, (WORD, MEDIUM, SMALL), room)
    if not half:
        canvas.centred(SAFE, SAFE.y, time, font, theme.ink)
        return
    # Time and half are centred together, with the half where its own place is.
    x = SAFE.x + (room - font.width(time)) // 2
    end = canvas.text(x, SAFE.y, time, font, theme.ink)
    half, small = fit(half, (SMALL,), SAFE.right - end - 2)
    canvas.text(end + 2, SAFE.y, half, small, theme.muted)


def _day(
    canvas: Canvas,
    box: Box,
    passed: float,
    light: tuple[tuple[float, float], ...],
    theme: Theme,
) -> None:
    """Draw midnight to midnight, lit while the sun is up, and where it is now."""
    y = box.y + (box.h - _LINE) // 2
    canvas.fill(Box(box.x, y, box.w, _LINE), theme.track)
    for start, end in light:
        left, right = (
            box.x + round(min(1.0, max(0.0, share)) * box.w) for share in (start, end)
        )
        canvas.fill(Box(left, y, right - left, _LINE), dim(theme.sun, 0.55))
    up = any(start <= passed < end for start, end in light)
    sun = Box(box.x + round(passed * (box.w - _SUN)), y - 1, _SUN, _SUN)
    canvas.fill(Box(sun.x - 1, y, _SUN + 2, _LINE), BLACK)
    canvas.pill(sun, theme.sun if up else theme.muted)
