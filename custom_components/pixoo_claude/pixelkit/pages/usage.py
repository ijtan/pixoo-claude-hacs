"""Usage meters: how much is left, and when it comes back."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from typing import TYPE_CHECKING

from ..canvas import SAFE, Box
from ..fonts import HUGE, LARGE, MEDIUM, SMALL, XLARGE
from ..model import Severity
from ..numbers import MISSING, Ways, age, coarse, duration, finite, percent
from ..parts import draw_bar, draw_icon, draw_label, fit_value
from ..text import fit, label_text
from .chrome import (
    BODY,
    CLOSING,
    HOP,
    draw_brand,
    draw_corners,
    draw_header,
)

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import Meter, Style, UsagePage
    from ..theme import Colour, Theme


@dataclass(frozen=True, slots=True)
class _Face:
    """A meter turned into what to draw."""

    label: str
    number: Ways
    """The percentage."""
    time: Ways | None
    """The time to the reset."""
    note: str
    """Shown in place of the time: idle, no data, or an age."""
    brief: str
    """The time or note in a few letters."""
    share: float | None
    pace: float | None
    full: bool
    ink: Colour
    fill: Colour
    side: Colour
    """Colour of the time or note."""


def _face(meter: Meter, style: Style, theme: Theme, lit: bool) -> _Face:
    used = finite(meter.used)
    left = finite(meter.resets_in_s)
    old = finite(meter.stale_s)
    label = label_text(meter.label)
    if used is None:
        note = "no data" if old is None else age(old)
        return _Face(
            label, MISSING, None, note.upper(), "" if old is None else coarse(old),
            None, None, False, theme.muted, theme.muted, theme.muted,
        )  # fmt: skip
    whole = percent(used)
    full = whole >= 100
    shown = 100 - whole if style.show_remaining else whole
    pace = finite(meter.pace)
    due = None
    if pace is not None and not full and old is None:
        due = min(100.0, max(0.0, used - pace)) / 100
        due = 1 - due if style.show_remaining else due
    severity = Severity.CRITICAL if full else meter.severity
    ink, fill = theme.value(severity), theme.status(severity)
    side = theme.muted
    if old is not None:
        ink, fill, due = theme.muted, theme.faded, None
    elif severity >= Severity.CRITICAL and not lit:
        fill = theme.track
    time: Ways | None = None
    if old is not None:
        note, brief = age(old).upper(), coarse(old)
    elif left is None:
        note = brief = "idle" if whole == 0 else ""
        note = note.upper()
    elif left <= 0:
        note, brief = "RESET DUE", "now"
    else:
        note, brief = "", coarse(left)
        time = duration(left)
    return _Face(
        label=label,
        number=Ways((((str(shown), "%"),),)),
        time=time,
        note=note,
        brief=brief,
        # A full bar means "all used", also when the page counts down to zero.
        share=1.0 if full else shown / 100,
        pace=due,
        full=full,
        ink=ink,
        fill=fill,
        side=side,
    )


def frames(page: UsagePage) -> int:
    """How many moving frames this page wants before the still."""
    meters = page.meters[:4]
    if page.highlight:
        return len(CLOSING)
    if any(_alarming(meter) for meter in meters):
        return 3
    brands = [page.brand, *(meter.brand for meter in meters)]
    alive = any(finite(m.used) is not None and m.stale_s is None for m in meters)
    return len(HOP) if alive and "claude" in map(str.lower, brands) else 0


def _alarming(meter: Meter) -> bool:
    used = finite(meter.used)
    return (
        used is not None
        and meter.stale_s is None
        and (used >= 100 or meter.severity >= Severity.CRITICAL)
    )


def draw(
    canvas: Canvas, page: UsagePage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the page, or one frame of its burst."""
    lit = phase is None or page.highlight or phase % 2 == 1
    lift = 0 if phase is None else HOP[phase % 2]
    faces = [_face(meter, style, theme, lit) for meter in page.meters[:4]]
    brands = [meter.brand.lower() for meter in page.meters[:4]]
    if not faces:
        draw_header(canvas, style, theme, page.title, brand=page.brand)
        canvas.centred(BODY, BODY.y + 20, "NO DATA", MEDIUM, theme.muted)
        return
    if len(faces) == 1:
        title = page.meters[0].label or page.title
        draw_header(canvas, style, theme, title, brand=page.brand, lift=lift)
        _single(canvas, BODY, faces[0], theme)
    elif len(faces) == 4 or (len(set(brands)) > 1 and len(faces) > 2):
        _groups(canvas, faces, brands, theme, lift)
    else:
        draw_header(canvas, style, theme, page.title, brand=page.brand, lift=lift)
        if len(faces) == 2:
            for box, face in zip(BODY.rows(2, 5), faces, strict=True):
                _half(canvas, box, face, theme)
        else:
            for box, face in zip(BODY.rows(3, 4), faces, strict=True):
                _line(canvas, box, face, theme)
    if page.highlight and phase is not None:
        draw_corners(canvas, theme.brand(page.brand), CLOSING[phase])


def _single(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw one meter over the whole page."""
    top, rest = box.cut_top(HUGE.height, 5)
    bar, foot = rest.cut_top(8, 5)
    ways = face.time if face.full and face.time else face.number
    value = fit_value(ways, (HUGE, XLARGE, LARGE, MEDIUM), top.w)
    x = top.x + (top.w - value.width) // 2
    unit = face.ink if face.full else theme.muted
    value.draw(canvas, x, top.y + (top.h - value.height) // 2, face.ink, unit)
    draw_bar(canvas, bar, face.share, face.fill, theme, pace=face.pace)
    if face.full:
        canvas.centred(foot, foot.y + 1, "FULL", MEDIUM, face.ink)
    elif face.time:
        time = fit_value(face.time, (LARGE, MEDIUM, SMALL), foot.w)
        x = foot.x + (foot.w - time.width) // 2
        time.draw(canvas, x, foot.y, theme.ink, face.side)
    elif face.note:
        text, font = fit(face.note, (MEDIUM, SMALL), foot.w)
        canvas.centred(foot, foot.y + 1, text, font, face.side)


def _half(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw one of two meters: words left, number right, bar below."""
    if face.full:
        _half_full(canvas, box, face, theme)
        return
    line, rest = box.cut_top(XLARGE.height, 3)
    # The number leaves room for the label.
    label_width = min(SMALL.width(face.label), 34)
    fonts = (XLARGE, LARGE, MEDIUM)
    value = fit_value(face.number, fonts, line.w - label_width - 4)
    y = line.bottom - value.height
    value.draw(canvas, line.right - value.width, y, face.ink, theme.muted)
    left = line.w - value.width - 3
    draw_label(canvas, line.x, line.y, left, face.label, theme.muted)
    if face.time:
        time = fit_value(face.time, (MEDIUM, SMALL), left)
        time.draw(canvas, line.x, line.bottom - time.height, theme.ink, face.side)
    elif face.note:
        text, font = fit(face.note, (MEDIUM, SMALL), left)
        canvas.text(line.x, line.bottom - font.height, text, font, face.side)
    draw_bar(
        canvas,
        Box(rest.x, rest.y, rest.w, 5),
        face.share,
        face.fill,
        theme,
        pace=face.pace,
    )


def _half_full(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw a used-up meter, where the wait is the message."""
    head, rest = box.cut_top(SMALL.height, 2)
    word = "FULL"
    canvas.rightward(head.right, head.y, word, SMALL, face.ink)
    room = head.w - SMALL.width(word) - 4
    draw_label(canvas, head.x, head.y, room, face.label, theme.muted)
    line, bar = rest.cut_top(LARGE.height, 2)
    if face.time:
        draw_icon(canvas, line.x, line.y + 1, "timer", face.ink)
        value = fit_value(face.time, (LARGE, MEDIUM), line.w - 12)
        value.draw(canvas, line.right - value.width, line.y, face.ink, face.ink)
    elif face.note:
        text, font = fit(face.note, (MEDIUM, SMALL), line.w)
        canvas.rightward(line.right, line.y + 1, text, font, face.ink)
    draw_bar(canvas, bar, 1.0, face.fill, theme)


def _line(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw a compact meter: label and number, then bar and time."""
    side = 19
    y = box.y + (box.h - 13) // 2
    text = "FULL" if face.full else ""
    if text:
        canvas.rightward(box.right, y, text, MEDIUM, face.ink)
        used = MEDIUM.width(text)
    else:
        value = fit_value(face.number, (MEDIUM,), side)
        value.draw(canvas, box.right - value.width, y, face.ink, theme.muted)
        used = value.width
    draw_label(canvas, box.x, y + 1, box.w - used - 3, face.label, theme.muted)
    foot = Box(box.x, y + 8, box.w, 5)
    brief = face.brief or ""
    if brief:
        canvas.rightward(foot.right, foot.y, brief, SMALL, face.side)
    draw_bar(
        canvas, Box(foot.x, foot.y, foot.w - side, 4), face.share, face.fill, theme,
        pace=face.pace,
    )  # fmt: skip


def _groups(
    canvas: Canvas, faces: list[_Face], brands: list[str], theme: Theme, lift: int
) -> None:
    """Up to four compact meters, with each brand's picture beside its own."""
    boxes = SAFE.rows(len(faces), 2)
    index = 0
    for brand, members in groupby(brands):
        count = len(list(members))
        first, last = boxes[index], boxes[index + count - 1]
        middle = first.y + (last.bottom - first.y - 8) // 2
        draw_brand(canvas, first.x, middle, brand, theme, lift)
        for offset in range(count):
            box = boxes[index + offset]
            _line(canvas, box.cut_left(10, 4)[1], faces[index + offset], theme)
        index += count
