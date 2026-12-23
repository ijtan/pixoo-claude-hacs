"""Pure 64x64 widgets and pages. Entry point: ``render(page, style)``."""

from __future__ import annotations

from .icons import ICON_NAMES
from .model import Page, Rendered, Style
from .pages import compose, count_frames
from .theme import ACCENTS, THEMES

__all__ = [
    "ACCENT_NAMES",
    "FRAME_MS",
    "ICON_NAMES",
    "MAX_FRAMES",
    "THEME_NAMES",
    "render",
]

FRAME_MS = 500
"""How long each burst frame stays."""
MAX_FRAMES = 6
"""Longest burst, still included."""

THEME_NAMES: tuple[str, ...] = tuple(THEMES)
ACCENT_NAMES: tuple[str, ...] = ("auto", *ACCENTS)


def render(page: Page, style: Style | None = None) -> Rendered:
    """Draw a page. The same input always gives the same pixels."""
    style = style or Style()
    still = compose(page, style).image
    count = min(count_frames(page), MAX_FRAMES - 1) if style.animate else 0
    if not count:
        return Rendered(still)
    moving = tuple(compose(page, style, phase).image for phase in range(count))
    return Rendered(still, (*moving, still))
