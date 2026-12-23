"""What pages have in common: header, page dots and attention effects."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import SAFE, SIZE, Box
from ..critter import WIDTH as CRITTER_WIDTH, draw_critter
from ..fonts import SMALL
from ..icons import ICON_SIZE
from ..parts import draw_icon, draw_label, has_icon
from ..text import label_text, tell_apart
from ..theme import BLACK

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..canvas import Canvas
    from ..model import Style
    from ..theme import Colour, Theme

HEADER = 8
HEADER_GAP = 3
BODY = Box(SAFE.x, SAFE.y + HEADER + HEADER_GAP, SAFE.w, SAFE.h - HEADER - HEADER_GAP)
"""Where content goes below a header."""

_TEXT_DROP = 1
_BRAND_ICONS = {"codex": "prompt"}

WALK = ((-8, 0), (-5, -1), (-2, 0), (0, -1))
"""Where the critter is in each moving frame: it walks in and stops."""
BLINK = 4
"""Moving frames of an alert: lit, low, lit, low. Then the still."""


def is_lit(phase: int | None) -> bool:
    """Whether a blinking part is at full brightness in this frame."""
    return phase is None or phase % 2 == 0


def draw_brand(
    canvas: Canvas,
    x: int,
    y: int,
    brand: str,
    theme: Theme,
    step: tuple[int, int] = (0, 0),
) -> int:
    """Draw the picture that stands for a brand. Returns its width."""
    if brand.lower() == "claude":
        draw_critter(canvas, x + step[0], y + step[1])
        return CRITTER_WIDTH
    icon = brand.lower() if has_icon(brand.lower()) else "gauge"
    icon = _BRAND_ICONS.get(brand.lower(), icon)
    draw_icon(canvas, x, y, icon, theme.brand(brand), theme.muted)
    return ICON_SIZE


def name_titles(names: Sequence[str]) -> list[str]:
    """Shorten names so that each fits a header with a picture, and none look alike."""
    return tell_apart(names, SMALL, SAFE.w - CRITTER_WIDTH - 3)


def draw_header(
    canvas: Canvas,
    style: Style,
    theme: Theme,
    title: str,
    *,
    brand: str = "",
    icon: str = "none",
    tint: Colour | None = None,
    step: tuple[int, int] = (0, 0),
    spare: bool = False,
) -> None:
    """Draw picture, title and clock along the top.

    A ``spare`` picture is left out when title and clock need its room.
    """
    x, right = SAFE.x, SAFE.right
    y = SAFE.y + _TEXT_DROP
    picture = ICON_SIZE + 3 if brand or has_icon(icon) else 0
    clock = label_text(style.clock)
    needed = SMALL.width(label_text(title)) + (SMALL.width(clock) + 4 if clock else 0)
    if spare and picture + needed > right - x:
        icon, picture = "none", 0
    # A whole title matters more than the clock.
    room = right - x - picture - SMALL.width(clock) - 4
    if clock and SMALL.width(label_text(title)) <= room:
        canvas.rightward(right, y, clock, SMALL, theme.ink)
        right -= SMALL.width(clock) + 4
    if brand:
        x += draw_brand(canvas, x, SAFE.y, brand, theme, step) + 3
    elif draw_icon(canvas, x, SAFE.y, icon, tint or theme.accent, theme.muted):
        x += ICON_SIZE + 3
    ink = theme.brand(brand) if brand else theme.title
    draw_label(canvas, x, y, right - x, title, ink)


def draw_dots(canvas: Canvas, style: Style, theme: Theme) -> None:
    """Show which page this is: a line along the bottom edge, one part per page.

    A full-width line reads as the panel's own edge. Loose dots there look like
    the top of something that was cut off.
    """
    count = style.page_count
    if not style.show_dots or not 1 < count <= 12:
        return
    y = SIZE - 1
    for index, part in enumerate(Box(0, y, SIZE, 1).columns(count, 2)):
        colour = theme.muted if index == style.page_index % count else theme.track
        for x in range(part.x, part.right):
            # A pace pin may end right above: leave it some air.
            near = range(max(0, x - 1), min(SIZE, x + 2))
            if all(canvas.get(at, y - 1) == BLACK for at in near):
                canvas.put(x, y, colour)


def draw_corners(canvas: Canvas, colour: Colour, length: int) -> None:
    """Draw a frame on the panel's edge, growing from its corners."""
    last = SIZE - 1
    for i in range(min(length, SIZE // 2)):
        for x, y in ((i, 0), (0, i)):
            canvas.put(x, y, colour)
            canvas.put(last - x, y, colour)
            canvas.put(x, last - y, colour)
            canvas.put(last - x, last - y, colour)


CLOSING = (10, 21, 32, 21, 10)
"""Length of the frame's arms in each frame of a milestone burst."""
