"""The Claude critter. Its shape and colours are fixed: only move it.

Changing the pixels below needs the owner's agreement.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .theme import BLACK, CRITTER

if TYPE_CHECKING:
    from .canvas import Canvas

SPRITE = (
    " oooooooo ",
    " oooooooo ",
    "oobooooboo",
    "oooooooooo",
    " oooooooo ",
    " oooooooo ",
    " o o  o o ",
    " o o  o o ",
)
WIDTH = len(SPRITE[0])
HEIGHT = len(SPRITE)

_COLOURS = {"o": CRITTER, "b": BLACK}


def draw_critter(canvas: Canvas, x: int, y: int) -> None:
    """Draw it with its top left corner at x, y."""
    for j, row in enumerate(SPRITE):
        for i, cell in enumerate(row):
            if cell in _COLOURS:
                canvas.put(x + i, y + j, _COLOURS[cell])
