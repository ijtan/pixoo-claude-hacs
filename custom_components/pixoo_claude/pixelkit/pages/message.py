"""An alert, or a message from an automation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..canvas import SAFE, SIZE, Box
from ..fonts import MEDIUM, SMALL, WORD
from ..icons import ICON_SIZE, get_icon, scaled
from ..model import Severity
from ..text import clean, wrap
from .chrome import BLINK, is_lit

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..fonts import Font
    from ..model import MessagePage, Style
    from ..theme import Theme

_INNER = Box(SAFE.x, SAFE.y + 3, SAFE.w, SAFE.h - 6)
_GAP = 5
"""Dark rows between picture, title and text."""


@dataclass(frozen=True, slots=True)
class _Block:
    """Lines of text in one font."""

    lines: list[str]
    font: Font
    whole: bool

    @property
    def step(self) -> int:
        return {WORD.name: 17, MEDIUM.name: 10}.get(self.font.name, 7)

    @property
    def height(self) -> int:
        if not self.lines:
            return 0
        tail = self.font.depth(self.lines[-1])
        return (len(self.lines) - 1) * self.step + self.font.height + tail


def _block(text: str, font: Font, lines: int) -> _Block:
    words = text if font is MEDIUM and text != text.upper() else text.upper()
    return _Block(*_wrapped(words, font, lines))


def _wrapped(text: str, font: Font, lines: int) -> tuple[list[str], Font, bool]:
    shown, whole = wrap(text, font, _INNER.w, lines)
    # Big words are only worth it when none has to be split.
    split = any(line.endswith("-") and line not in text for line in shown)
    return shown, font, whole and not split


def _plan(title: str, text: str, picture: int) -> tuple[int, _Block, _Block]:
    """Pick the biggest sizes with which everything fits.

    The picture goes before any word does.
    """
    trials = (
        (WORD, 1, MEDIUM, 2),
        (MEDIUM, 1, MEDIUM, 3),
        (WORD, 1, SMALL, 3),
        (MEDIUM, 2, SMALL, 4),
        (SMALL, 2, SMALL, 6),
    )
    best: tuple[int, _Block, _Block] | None = None
    for size in dict.fromkeys((picture, 0)):
        for title_font, title_lines, text_font, text_lines in trials:
            head = _block(title, title_font, title_lines)
            body = _block(text, text_font, text_lines)
            parts = [part for part in (size, head.height, body.height) if part]
            fits = sum(parts) + _GAP * (len(parts) - 1) <= _INNER.h
            if fits:
                best = (size, head, body)
                if head.whole and body.whole:
                    return best
    assert best is not None
    return best


def frames(page: MessagePage) -> int:
    """How many moving frames this page wants before the still."""
    return BLINK if page.severity > Severity.OK else 0


def draw(
    canvas: Canvas, page: MessagePage, style: Style, theme: Theme, phase: int | None
) -> None:
    """Draw the page, or one frame of its burst."""
    tint = theme.accent if page.severity == Severity.OK else theme.status(page.severity)
    edge = tint if is_lit(phase) else theme.off(tint)
    canvas.fill(Box(0, 0, SIZE, 2), edge)
    canvas.fill(Box(0, SIZE - 2, SIZE, 2), edge)

    icon = get_icon(page.icon)
    if icon is None and page.severity > Severity.OK:
        icon = get_icon("alert")
    title = clean(page.title).upper()
    size, head, body = _plan(title, clean(page.text), 2 * ICON_SIZE if icon else 0)

    parts = [part for part in (size, head.height, body.height) if part]
    y = _INNER.y + (_INNER.h - sum(parts) - _GAP * (len(parts) - 1)) // 2
    if icon is not None and size:
        x = _INNER.x + (_INNER.w - size) // 2
        canvas.bitmap(x, y, scaled(icon, 2), tint, theme.muted)
        y += size + _GAP
    for block, ink in ((head, tint), (body, theme.ink)):
        for index, line in enumerate(block.lines):
            canvas.centred(_INNER, y + index * block.step, line, block.font, ink)
        if block.lines:
            y += block.height + _GAP
