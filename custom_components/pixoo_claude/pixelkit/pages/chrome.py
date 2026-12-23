"""What pages have in common: header, page dots and attention effects."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import SAFE, SIZE, Box
from ..critter import WIDTH as CRITTER_WIDTH
from ..critter import draw_critter
from ..fonts import SMALL
from ..icons import ICON_SIZE
from ..parts import draw_icon, draw_label, has_icon
from ..text import label_text

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import Style
    from ..theme import Colour, Theme

HEADER = 8
HEADER_GAP = 3
BODY = Box(SAFE.x, SAFE.y + HEADER + HEADER_GAP, SAFE.w, SAFE.h - HEADER - HEADER_GAP)
"""Where content goes below a header."""

_TEXT_DROP = 1
_BRAND_ICONS = {"codex": "prompt"}

HOP = (-2, 0, -2)
"""Critter height in each moving frame. It lands for the still."""


def draw_brand(
    canvas: Canvas, x: int, y: int, brand: str, theme: Theme, lift: int = 0
) -> int:
    """Draw the picture that stands for a brand. Returns its width."""
    if brand.lower() == "claude":
        draw_critter(canvas, x, y + lift)
        return CRITTER_WIDTH
    icon = brand.lower() if has_icon(brand.lower()) else "gauge"
    draw_icon(canvas, x, y, _BRAND_ICONS.get(brand.lower(), icon), theme.brand(brand))
    return ICON_SIZE


def draw_header(
    canvas: Canvas,
    style: Style,
    theme: Theme,
    title: str,
    *,
    brand: str = "",
    icon: str = "none",
    tint: Colour | None = None,
    lift: int = 0,
) -> None:
    """Draw picture, title and clock along the top."""
    x, right = SAFE.x, SAFE.right
    y = SAFE.y + _TEXT_DROP
    picture = ICON_SIZE + 3 if brand or has_icon(icon) else 0
    clock = label_text(style.clock)
    # A whole title matters more than the clock.
    room = right - x - picture - SMALL.width(clock) - 4
    if clock and SMALL.width(label_text(title)) <= room:
        canvas.rightward(right, y, clock, SMALL, theme.muted)
        right -= SMALL.width(clock) + 4
    if brand:
        x += draw_brand(canvas, x, SAFE.y, brand, theme, lift) + 3
    elif draw_icon(canvas, x, SAFE.y, icon, tint or theme.accent):
        x += ICON_SIZE + 3
    draw_label(canvas, x, y, right - x, title, theme.title)


def draw_dots(canvas: Canvas, style: Style, theme: Theme) -> None:
    """Show which page this is, on the very last row."""
    count = style.page_count
    if not 1 < count <= 12:
        return
    x = (SIZE - (4 * count - 2)) // 2
    for index in range(count):
        colour = theme.muted if index == style.page_index % count else theme.track
        canvas.fill(Box(x + 4 * index, SIZE - 1, 2, 1), colour)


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
