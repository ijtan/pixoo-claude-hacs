"""Usage meters: how much is left, and when it comes back."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from typing import TYPE_CHECKING

from ..canvas import SAFE, SIZE, Box
from ..critter import WIDTH as CRITTER_WIDTH
from ..fonts import HUGE, LARGE, MEDIUM, SMALL, WORD, XLARGE
from ..model import Severity
from ..numbers import MISSING, Ways, age, coarse, duration, finite, percent
from ..parts import draw_bar, draw_label, fit_value
from ..text import fit, label_text, tell_apart
from .chrome import (
    BLINK,
    BODY,
    CLOSING,
    WALK,
    draw_brand,
    draw_corners,
    draw_header,
    is_lit,
)

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import Meter, Style, UsagePage
    from ..theme import Colour, Theme


COLUMN = 28
"""Width of one of two columns."""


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
    word: str = ""
    """What to call it when it is used up."""
    hollow: bool = False
    """Nothing left: draw the outline of the bar only."""
    left: bool = False
    """The number is what remains, not what was used."""
    warning: str = ""
    """The day it runs out, long before the reset."""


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
    full = whole >= 100 and old is None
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
        fill = theme.off(fill)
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
        # A full bar means "all used" on one page and "all left" on the other.
        share=shown / 100,
        pace=due,
        full=full,
        ink=ink,
        fill=fill,
        side=side,
        word="OUT" if style.show_remaining else "FULL",
        hollow=full and style.show_remaining,
        left=style.show_remaining,
        warning=(
            f"OUT {label_text(meter.runs_out)}"
            if meter.runs_out and not full and old is None
            else ""
        ),
    )


def frames(page: UsagePage) -> int:
    """How many moving frames this page wants before the still."""
    meters = page.meters[:4]
    if page.highlight:
        return len(CLOSING)
    if any(_alarming(meter) for meter in meters):
        return BLINK
    brands = [page.brand, *(meter.brand for meter in meters)]
    alive = any(finite(m.used) is not None and m.stale_s is None for m in meters)
    return len(WALK) if alive and "claude" in map(str.lower, brands) else 0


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
    lit = page.highlight or is_lit(phase)
    # It stands still during an alert: cheerful steps would not suit it.
    calm = not page.highlight and not any(map(_alarming, page.meters[:4]))
    step = WALK[phase] if phase is not None and calm else (0, 0)
    faces = [_face(meter, style, theme, lit) for meter in page.meters[:4]]
    brands = [meter.brand.lower() for meter in page.meters[:4]]
    owners = [meter.owner for meter in page.meters[:4]]
    if not faces:
        draw_header(canvas, style, theme, page.title, brand=page.brand)
        canvas.centred(BODY, BODY.y + 20, "NO DATA", MEDIUM, theme.muted)
        return
    if len(faces) == 1:
        title = page.meters[0].label or page.title
        if owners[0]:
            title = f"{page.title} {page.meters[0].label}"
        draw_header(canvas, style, theme, title, brand=page.brand, step=step)
        _single(canvas, BODY, faces[0], theme)
    elif len(set(owners)) > 1 or (len(set(brands)) > 1 and len(faces) > 2):
        if not _account_columns(canvas, faces, brands, owners, theme, step):
            _groups(canvas, faces, brands, theme, step)
    else:
        draw_header(canvas, style, theme, page.title, brand=page.brand, step=step)
        if len(faces) == 4:
            _square(canvas, BODY, [faces[::2], faces[1::2]], theme)
        elif len(faces) == 2:
            for box, face in zip(BODY.rows(2, 5), faces, strict=True):
                _half(canvas, box, face, theme)
        else:
            _three(canvas, faces, theme)
    if page.highlight and phase is not None:
        draw_corners(canvas, theme.brand(page.brand), CLOSING[phase])


def _single(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw one meter over the whole page."""
    top, rest = box.cut_top(HUGE.height, 5)
    bar, foot = rest.cut_top(8, 5)
    ways = face.time if face.full and face.time else face.number
    value = fit_value(ways, (HUGE, XLARGE, LARGE, MEDIUM), top.w)
    x = top.x + (top.w - value.width) // 2
    y = top.y + (top.h - value.height) // 2
    if face.left and not face.full and value.font is HUGE:
        # The one page with room to say which way the number counts.
        extra = SMALL.width("LEFT") - WORD.width("%")
        x -= extra // 2
        at = x + value.width - WORD.width("%")
        canvas.text(at, y + value.height - 5, "LEFT", SMALL, theme.muted)
    unit = face.ink if face.full else theme.muted
    value.draw(canvas, x, y, face.ink, unit)
    _bar(canvas, bar, face, theme)
    if face.full:
        canvas.centred(foot, foot.y + 1, face.word, MEDIUM, face.ink)
    elif face.warning:
        canvas.centred(foot, foot.y + 1, face.warning, MEDIUM, theme.warn)
    elif face.time:
        time = fit_value(face.time, (LARGE, MEDIUM, SMALL), foot.w)
        x = foot.x + (foot.w - time.width) // 2
        time.draw(canvas, x, foot.y, theme.ink, face.side)
    elif face.note:
        text, font = fit(face.note, (MEDIUM, SMALL), foot.w)
        canvas.centred(foot, foot.y + 1, text, font, face.side)


def _half(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw one of two meters: words left, number right, bar below."""
    line, rest = box.cut_top(XLARGE.height, 3)
    # When it is used up, the wait is the message and takes the number's place.
    waits = face.full and face.time is not None
    label_width = min(SMALL.width(face.label), 34)
    room = line.w - label_width - (3 if waits else 4)
    ways = face.time if waits and face.time else face.number
    value = fit_value(ways, (XLARGE, LARGE, MEDIUM), room)
    y = line.bottom - value.height
    unit = face.ink if waits else theme.muted
    value.draw(canvas, line.right - value.width, y, face.ink, unit)
    left = line.w - value.width - 3
    draw_label(canvas, line.x, line.y, left, face.label, theme.muted)
    if face.full:
        text, font = fit(face.word, (MEDIUM, SMALL), left)
        canvas.text(line.x, line.bottom - font.height, text, font, face.ink)
    elif face.warning:
        _runs_out(canvas, line.x, line.bottom, left, face, theme)
    elif face.time:
        time = fit_value(face.time, (MEDIUM, SMALL), left)
        time.draw(canvas, line.x, line.bottom - time.height, theme.ink, face.side)
    elif face.note:
        text, font = fit(face.note, (MEDIUM, SMALL), left)
        canvas.text(line.x, line.bottom - font.height, text, font, face.side)
    _bar(canvas, Box(rest.x, rest.y, rest.w, 5), face, theme)


def _three(canvas: Canvas, faces: list[_Face], theme: Theme) -> None:
    """Draw three meters as a table: label over bar and time, then the number."""
    boxes = BODY.rows(3, 5)
    values = []
    for face in faces:
        waits = face.full and face.time is not None
        ways = face.time if waits and face.time else face.number
        values.append((fit_value(ways, (LARGE, MEDIUM), 27), waits))
    asides = [face.word if face.full else face.brief for face in faces]
    # Columns as wide as the widest entry, so that all three bars are equal.
    left = BODY.w - max(value.width for value, _ in values) - 4
    aside = max(map(SMALL.width, asides))
    length = left - (aside + 3 if aside else 0)
    for box, face, (value, waits), text in zip(
        boxes, faces, values, asides, strict=True
    ):
        x, y = BODY.right - value.width, box.y + 1 + LARGE.height - value.height
        value.draw(canvas, x, y, face.ink, face.ink if waits else theme.muted)
        _name(canvas, box.x, box.y, left, face, theme)
        foot = Box(box.x, box.y + 7, length, 5)
        if text:
            ink = face.ink if face.full else face.side
            canvas.rightward(box.x + left, foot.y, text, SMALL, ink)
        _bar(canvas, foot, face, theme)


def _line(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw a compact meter: label and number, then bar and time."""
    side = 19
    y = box.y + (box.h - 13) // 2
    foot = Box(box.x, y + 8, box.w, 5)
    waits = face.full and face.time is not None
    ways = face.time if waits and face.time else face.number
    value = fit_value(ways, (MEDIUM, SMALL), side)
    unit = face.ink if waits else theme.muted
    top = y + MEDIUM.height - value.height
    value.draw(canvas, box.right - value.width, top, face.ink, unit)
    left = box.w - value.width - 3
    _name(canvas, box.x, y + 1, left, face, theme)
    brief, ink = (face.word, face.ink) if face.full else (face.brief, face.side)
    if brief:
        canvas.rightward(foot.right, foot.y, brief, SMALL, ink)
    _bar(canvas, Box(foot.x, foot.y, foot.w - side - 1, 4), face, theme)


def _block(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw a meter in half the width: label, number with its time, bar.

    The time stands right above the end of its own bar, so there is no doubt
    which meter it belongs to.
    """
    _name(canvas, box.x, box.y, box.w, face, theme)
    line = Box(box.x, box.y + 7, box.w, LARGE.height)
    if face.full and face.time:
        value = fit_value(face.time, (LARGE, MEDIUM), line.w)
        value.draw(canvas, line.x, line.bottom - value.height, face.ink, face.ink)
        room = line.w - value.width - 3
        if SMALL.width(face.word) <= room:
            y = line.bottom - SMALL.height
            canvas.rightward(line.right, y, face.word, SMALL, face.ink)
    else:
        brief = face.brief
        side = SMALL.width(brief)
        value = fit_value(face.number, (LARGE,), line.w)
        if side and value.width + 3 + side > line.w:
            # The bar already says "percent", nothing else says the time.
            bare = tuple(((digits, ""),) for ((digits, _),) in face.number.good)
            value = fit_value(Ways(bare), (LARGE,), line.w)
        if value.width + 3 + side > line.w and brief.endswith("m"):
            # Two digits next to "40m" would read as one number.
            brief, side = "<1h", SMALL.width("<1h")
        value.draw(canvas, line.x, line.y, face.ink, theme.muted)
        if value.width + 3 + side <= line.w:
            y = line.bottom - SMALL.height
            canvas.rightward(line.right, y, brief, SMALL, face.side)
    _bar(canvas, Box(box.x, line.bottom + 2, box.w, 4), face, theme)


def _tall(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    """Draw the only meter of a column, with a line for each part."""
    draw_label(canvas, box.x, box.y, box.w, face.label, theme.muted)
    waits = face.full and face.time is not None
    ways = face.time if waits and face.time else face.number
    value = fit_value(ways, (XLARGE, LARGE, MEDIUM), box.w)
    unit = face.ink if waits else theme.muted
    value.draw(canvas, box.x, box.y + 9, face.ink, unit)
    line = box.y + 28
    if face.warning:
        _runs_out(canvas, box.x, line + MEDIUM.height, box.w, face, theme)
    elif face.time and not face.full:
        time = fit_value(face.time, (MEDIUM, SMALL), box.w)
        time.draw(canvas, box.x, line, theme.ink, face.side)
    else:
        ink = face.ink if face.full else face.side
        text, font = fit(face.word if face.full else face.note, (MEDIUM, SMALL), box.w)
        canvas.text(box.x, line, text, font, ink)
    _bar(canvas, Box(box.x, box.y + 39, box.w, 5), face, theme)


def _runs_out(
    canvas: Canvas, x: int, bottom: int, width: int, face: _Face, theme: Theme
) -> None:
    """Draw the warning with its lower edge above ``bottom``."""
    font = MEDIUM if MEDIUM.width(face.warning) <= width else SMALL
    word, _, day = face.warning.partition(" ")
    y = bottom - font.height
    canvas.text(x, y, word, font, theme.warn)
    # In two parts, because the gap is then one narrower and OUT MON fits half a page.
    canvas.text(x + font.width(f"{word} "), y, day, font, theme.warn)


def _name(
    canvas: Canvas, x: int, y: int, width: int, face: _Face, theme: Theme
) -> None:
    """Draw the label of a small meter.

    There is no other room for the warning. A day in place of the reset time would
    be taken for the day of the reset.
    """
    if face.warning:
        _runs_out(canvas, x, y + SMALL.height, width, face, theme)
    else:
        draw_label(canvas, x, y, width, face.label, theme.muted)


def _bar(canvas: Canvas, box: Box, face: _Face, theme: Theme) -> None:
    draw_bar(
        canvas, box, face.share, face.fill, theme, pace=face.pace, hollow=face.hollow
    )


def _square(
    canvas: Canvas, body: Box, columns: list[list[_Face]], theme: Theme
) -> None:
    """Draw meters in two columns with a thin line between them."""
    width, height = COLUMN, 23
    single = max(map(len, columns)) == 1
    for side, faces in zip((body.x, body.right - width), columns, strict=True):
        if single:
            _tall(canvas, Box(side, body.y + 2, width, body.h - 2), faces[0], theme)
            continue
        for index, face in enumerate(faces):
            y = body.y + index * (body.h - height)
            _block(canvas, Box(side, y, width, height), face, theme)
    canvas.fill(Box(SIZE // 2 - 1, body.y, 1, body.h), theme.track)


def _account_columns(
    canvas: Canvas,
    faces: list[_Face],
    brands: list[str],
    owners: list[str],
    theme: Theme,
    step: tuple[int, int],
) -> bool:
    """Draw one column per account below its picture or name. False if too many."""
    accounts = list(zip(brands, owners, strict=True))
    names = list(dict.fromkeys(accounts))
    columns = [
        [face for face, account in zip(faces, accounts, strict=True) if account == name]
        for name in names
    ]
    if len(names) != 2 or max(map(len, columns)) > 2:
        return False
    _square(canvas, BODY, columns, theme)
    (left, first), (right, second) = names
    if left == right:
        _name_header(canvas, left, [first, second], theme, step)
        return True
    for name, x in zip((left, right), (BODY.x + 9, BODY.right - 18), strict=True):
        draw_brand(canvas, x, SAFE.y, name, theme, step)
    return True


def _name_header(
    canvas: Canvas, brand: str, owners: list[str], theme: Theme, step: tuple[int, int]
) -> None:
    """Draw the names of two accounts, with the picture they share in between."""
    gap, picture = 3, CRITTER_WIDTH
    room = SAFE.w - picture - 2 * gap
    names: list[str] = []
    for width in range(COLUMN, room // 2 - 1, -1):
        names = tell_apart(owners, SMALL, width)
        if sum(map(SMALL.width, names)) <= room:
            break
    left, right = names
    y, ink = SAFE.y + 1, theme.brand(brand)
    canvas.text(SAFE.x, y, left, SMALL, ink)
    canvas.rightward(SAFE.right, y, right, SMALL, ink)
    # In the middle, unless a long name needs the room.
    x = max((SIZE - picture) // 2, SAFE.x + SMALL.width(left) + gap)
    x = min(x, SAFE.right - SMALL.width(right) - gap - picture)
    # Between two names there is no room to walk, so it hops.
    draw_brand(canvas, x, SAFE.y, brand, theme, (0, step[1]))


def _groups(
    canvas: Canvas,
    faces: list[_Face],
    brands: list[str],
    theme: Theme,
    step: tuple[int, int],
) -> None:
    """Up to four compact meters, with each brand's picture beside its own."""
    boxes = SAFE.rows(len(faces), 2)
    index = 0
    for brand, members in groupby(brands):
        count = len(list(members))
        first, last = boxes[index], boxes[index + count - 1]
        middle = first.y + (last.bottom - first.y - 8) // 2
        draw_brand(canvas, first.x, middle, brand, theme, step)
        for offset in range(count):
            box = boxes[index + offset]
            _line(canvas, box.cut_left(10, 4)[1], faces[index + offset], theme)
        index += count
