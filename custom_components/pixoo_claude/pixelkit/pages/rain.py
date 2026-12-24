"""Rain that is coming: when, how much, and the hours around it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import SAFE, Box
from ..fonts import MEDIUM, SMALL, WORD, XLARGE
from ..icons import ICON_SIZE, ICONS
from ..model import Falling, RainHour
from ..numbers import finite
from ..parts import draw_bar
from ..text import fit, label_text, unit_text
from ..theme import dim
from .chrome import HEADER_GAP

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..canvas import Canvas
    from ..fonts import Glyph
    from ..model import RainPage, Style
    from ..theme import Colour, Theme

_TIME_Y, _FACTS_Y = 13, 30
_BARS = Box(SAFE.x, 40, SAFE.w, 16)
_AXIS_Y = 57
_GROWTH = (0.25, 0.5, 0.75)
"""Height of the bars in each moving frame."""

_MOST_BARS = 15
_GROUPS = (1, 2, 3, 4, 6, 12)
"""Hours that may share a bar when there are many."""
_WIDEST = 10
"""Columns for a bar and the gap after it."""
_LABEL_ROOM = 13
"""Columns from one hour on the axis to the next."""

_THUNDER: Glyph = (
    "..ooo...",
    ".ooooo..",
    "oooooooo",
    "oooooooo",
    "...##...",
    "..###...",
    "...##...",
    "..#.....",
)
_HAIL: Glyph = (
    "..ooo...",
    ".ooooo..",
    "oooooooo",
    "oooooooo",
    "........",
    ".##..##.",
    ".##..##.",
    "........",
)
_SLEET: Glyph = (
    "..ooo...",
    ".ooooo..",
    "oooooooo",
    "oooooooo",
    "....#.#.",
    ".#...#..",
    "#.#.#.#.",
    ".#......",
)
_PICTURES: dict[Falling, Glyph] = {
    Falling.RAIN: ICONS["rain"],
    Falling.SLEET: _SLEET,
    Falling.SNOW: ICONS["snow"],
    Falling.HAIL: _HAIL,
    Falling.THUNDER: _THUNDER,
}


def frames(page: RainPage) -> int:
    """How many moving frames this page wants before the still."""
    return len(_GROWTH) if any(hour.level for hour in page.hours) else 0


def draw(
    canvas: Canvas, page: RainPage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the moment as the largest thing, and the hours below it."""
    if page.kind is None:
        _dry(canvas, page, style, theme)
    elif page.time:
        _moment(canvas, page, page.kind, style, theme)
    else:
        _whole_day(canvas, page, page.kind, style, theme)
    if page.hours:
        _chart(canvas, page.hours, theme, 1 if phase is None else _GROWTH[phase])


def _tint(kind: Falling, theme: Theme, *, heavy: bool = False) -> Colour:
    if heavy or kind is Falling.THUNDER:
        return theme.warn
    # Snow is pale. White itself is for text.
    return theme.muted if kind is Falling.SNOW else theme.accent


def _header(
    canvas: Canvas,
    style: Style,
    theme: Theme,
    picture: Glyph,
    tint: Colour,
    titles: Sequence[str],
    ink: Colour,
) -> None:
    """Draw a header with larger words than usual, as they are half the message."""
    canvas.bitmap(SAFE.x, SAFE.y, picture, tint, theme.muted)
    x = SAFE.x + ICON_SIZE + HEADER_GAP
    room = SAFE.right - x
    text, font = next(
        (
            (title, font)
            for font in (MEDIUM, SMALL)
            for title in titles
            if font.width(title) <= room
        ),
        fit(titles[-1], (SMALL,), room),
    )
    end = canvas.text(x, SAFE.y + (font is SMALL), text, font, ink)
    clock = label_text(style.clock)
    if clock and end + 4 + SMALL.width(clock) <= SAFE.right:
        canvas.rightward(SAFE.right, SAFE.y + 1, clock, SMALL, theme.ink)


def _moment(
    canvas: Canvas, page: RainPage, kind: Falling, style: Style, theme: Theme
) -> None:
    """Say when it starts, or when it stops."""
    word = kind.upper()
    day = label_text(page.day)
    # Another day must not look like today: it comes first, and the time is tinted.
    other_day = bool(day) and not page.now
    if other_day:
        titles = [day]
    else:
        titles = [f"{word} UNTIL", f"{word} TILL"] if page.now else [f"{word} AT"]
    tint = _tint(kind, theme)
    ink = theme.accent if other_day else theme.ink
    _header(canvas, style, theme, _PICTURES[kind], tint, titles, ink)
    time = label_text(page.time)
    font = XLARGE if XLARGE.has(time) and XLARGE.width(time) <= SAFE.w else MEDIUM
    text, font = fit(time, (font, SMALL), SAFE.w)
    canvas.text(SAFE.x, _TIME_Y, text, font, theme.accent if day else theme.ink)
    if day and page.now:
        text, font = fit(day, (MEDIUM, SMALL), SAFE.w)
        canvas.text(SAFE.x, _FACTS_Y, text, font, theme.accent)
        return
    _facts(canvas, page, theme, _FACTS_Y, word if other_day else "")


def _whole_day(
    canvas: Canvas, page: RainPage, kind: Falling, style: Style, theme: Theme
) -> None:
    """Say what falls on a day without a time, or that it does not end."""
    day = "NOW" if page.now else label_text(page.day) or "TODAY"
    ink = theme.ink if page.now or day == "TODAY" else theme.accent
    tint = _tint(kind, theme)
    _header(canvas, style, theme, _PICTURES[kind], tint, [day], ink)
    word = "STORM" if kind is Falling.THUNDER else kind.upper()
    if page.hours:
        canvas.text(SAFE.x, _TIME_Y, word, WORD, theme.ink)
        _facts(canvas, page, theme, _FACTS_Y)
        return
    canvas.text(SAFE.x, 17, word, WORD, theme.ink)
    _facts(canvas, page, theme, 38)
    if (chance := finite(page.chance)) is not None:
        chance = min(100.0, max(0.0, chance))
        draw_bar(canvas, Box(SAFE.x, 53, SAFE.w, 6), chance / 100, tint, theme)


def _dry(canvas: Canvas, page: RainPage, style: Style, theme: Theme) -> None:
    """Say that nothing is coming."""
    picture, tint = ICONS["cloud"], theme.muted
    if page.dry_hours > 0:
        _header(canvas, style, theme, picture, tint, ["DRY FOR"], theme.ink)
        digits = str(min(999, page.dry_hours))
        x = canvas.text(SAFE.x, _TIME_Y, digits, XLARGE, theme.ok)
        canvas.text(x + 3, _TIME_Y + 7, "HOURS", MEDIUM, theme.muted)
        return
    _header(canvas, style, theme, picture, tint, ["TODAY"], theme.ink)
    canvas.centred(SAFE, _TIME_Y if page.hours else 27, "DRY", WORD, theme.ok)


# How much


def _amount(value: float, unit: str) -> str:
    """Write an amount as short as it can be: 0.13 in, 3.2 mm, 14 mm."""
    small = 2 if unit == "in" else 1
    decimals = 0 if value >= 9.95 else 1 if value >= 0.995 else small
    text = f"{min(value, 999):.{decimals}f}"
    if float(text) == 0:
        return f"<{10**-small:.{small}f}"
    return text.removesuffix(".0")


def _facts(
    canvas: Canvas, page: RainPage, theme: Theme, y: int, word: str = ""
) -> None:
    """Write how much falls, and a word when it is more or less than usual."""
    x, right = SAFE.x, SAFE.right
    amount, chance = finite(page.amount), finite(page.chance)
    if amount is not None and amount > 0:
        digits, letters = _amount(amount, page.unit), unit_text(page.unit).upper()
    elif chance is not None:
        digits, letters = f"{min(100, max(0, chance)):.0f}", "%"
    else:
        digits = letters = ""
    loud = page.thunder or bool(page.heavy)
    if word:
        # The day took the place of what falls, so that stands here.
        used = MEDIUM.width(digits) + SMALL.width(letters) + 5 if digits else 0
        name = "THUNDER" if page.thunder else word
        text, font = fit(name, (MEDIUM, SMALL), SAFE.w - used)
        ink = theme.warn if loud else theme.ink
        x = canvas.text(x, y + (7 - font.height), text, font, ink) + 4
    if digits:
        x = canvas.text(x, y, digits, MEDIUM, theme.ink)
        x = canvas.text(x + 1, y + 2, letters, SMALL, theme.muted)
    if word:
        return
    kind_says_it = page.kind is Falling.THUNDER
    if page.thunder and not kind_says_it:
        note = "THUNDER"
    else:
        note = {None: "", True: "HEAVY", False: "LIGHT"}[page.heavy]
    if not page.hours and digits and letters != "%" and chance is not None:
        # The bar below shows the chance, so say that number too.
        note = f"{min(100, max(0, chance)):.0f}%"
    if not note:
        return
    ink = theme.warn if note in ("THUNDER", "HEAVY") else theme.muted
    if not digits:
        canvas.text(SAFE.x, y, note, MEDIUM, ink)
        return
    text, font = fit(note, (MEDIUM, SMALL), right - x - 4)
    canvas.rightward(right, y + (7 - font.height), text, font, ink)


# The hours


def _bars(hours: Sequence[RainHour]) -> tuple[int, list[Sequence[RainHour]]]:
    """Put hours together until there is room for all of them."""
    size = next(
        (size for size in _GROUPS if len(hours) <= size * _MOST_BARS), _GROUPS[-1]
    )
    groups = [hours[start : start + size] for start in range(0, len(hours), size)]
    return size, groups[:_MOST_BARS]


def _is_next_day(before: int, hour: int) -> bool:
    """Tell midnight from an hour that the end of summer time repeats."""
    return before - hour > 12


def _chart(
    canvas: Canvas, hours: Sequence[RainHour], theme: Theme, growth: float
) -> None:
    """Draw a bar for each hour, and the time below."""
    size, groups = _bars(hours)
    pitch = min(_WIDEST, (SAFE.w + 1) // len(groups))
    step = next((step for step in (3, 6, 12) if step * pitch / size >= _LABEL_ROOM), 24)
    floor = _BARS.bottom - 1
    before = groups[0][0].hour
    tomorrow = False
    free = SAFE.x
    for index, group in enumerate(groups):
        box = Box(_BARS.x + index * pitch, _BARS.y, pitch - 1, _BARS.h)
        midnight = None
        label = None
        for hour in group:
            if _is_next_day(before, hour.hour):
                midnight = hour
            before = hour.hour
            if hour.hour % step == 0 and label is None:
                label = hour.hour
        if midnight is not None:
            tomorrow = True
            if index:
                for y in range(_BARS.y, floor + 1, 2):
                    canvas.put(box.x - 1, y, dim(theme.muted, 0.6))
        _bar(canvas, box, group, theme, growth)
        if label is None:
            continue
        text = str(label)
        x = box.x + (box.w - SMALL.width(text)) // 2
        if x >= free and x + SMALL.width(text) <= SAFE.right:
            ink = theme.muted if tomorrow else theme.ink
            free = canvas.text(x, _AXIS_Y, text, SMALL, ink) + 3


def _bar(
    canvas: Canvas,
    box: Box,
    group: Sequence[RainHour],
    theme: Theme,
    growth: float,
) -> None:
    """Draw the worst of some hours as one bar."""
    known = [
        (level, hour) for hour in group if (level := finite(hour.level)) is not None
    ]
    if not known:
        return  # a hole says that nobody knows
    counting = [item for item in known if item[1].counts]
    level, hour = max(counting or known, key=lambda item: item[0])
    height = round(min(1.0, max(0.0, level)) * box.h * growth)
    if hour.counts:
        colour = _tint(hour.kind, theme, heavy=hour.heavy)
        height = max(2, height)
    else:
        colour, height = theme.track, max(1, min(height, 3))
    canvas.fill(Box(box.x, box.bottom - height, box.w, height), colour)
