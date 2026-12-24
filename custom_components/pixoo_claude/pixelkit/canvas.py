"""A 64x64 picture, boxes to divide it, and a record of what was drawn."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PIL import Image

from .theme import BLACK

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .fonts import Font, Glyph
    from .theme import Colour

SIZE = 64
MARGIN = 2
"""Dark pixels kept free of text along every edge."""


@dataclass(frozen=True, slots=True)
class Box:
    """A rectangle of whole pixels."""

    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        """First column after the box."""
        return self.x + self.w

    @property
    def bottom(self) -> int:
        """First row below the box."""
        return self.y + self.h

    def touches(self, other: Box) -> bool:
        """Whether the two share a pixel."""
        return (
            self.x < other.right
            and other.x < self.right
            and self.y < other.bottom
            and other.y < self.bottom
        )

    def cut_top(self, height: int, gap: int = 0) -> tuple[Box, Box]:
        """Split into a top part and the rest below a gap."""
        top = Box(self.x, self.y, self.w, height)
        used = height + gap
        return top, Box(self.x, self.y + used, self.w, max(0, self.h - used))

    def cut_left(self, width: int, gap: int = 0) -> tuple[Box, Box]:
        """Split into a left part and the rest right of a gap."""
        left = Box(self.x, self.y, width, self.h)
        used = width + gap
        return left, Box(self.x + used, self.y, max(0, self.w - used), self.h)

    def rows(self, count: int, gap: int) -> list[Box]:
        """Split into equal rows. Spare pixels widen the gaps, not the rows."""
        height = (self.h - gap * (count - 1)) // count
        return [
            Box(self.x, self.y + offset, self.w, height)
            for offset in _spread(self.h, height, count)
        ]

    def columns(self, count: int, gap: int) -> list[Box]:
        """Split into equal columns. Spare pixels widen the gaps."""
        width = (self.w - gap * (count - 1)) // count
        return [
            Box(self.x + offset, self.y, width, self.h)
            for offset in _spread(self.w, width, count)
        ]


def _spread(total: int, size: int, count: int) -> list[int]:
    if count == 1:
        return [0]
    return [round(i * (total - size) / (count - 1)) for i in range(count)]


SAFE = Box(MARGIN, MARGIN, SIZE - 2 * MARGIN, SIZE - 2 * MARGIN)
"""Where content goes."""


@dataclass(frozen=True, slots=True)
class Mark:
    """One thing drawn that nothing else may touch, for the layout check."""

    what: str
    box: Box
    pixels: tuple[tuple[int, int], ...]
    colours: tuple[Colour, ...]
    """One for each of the pixels."""
    clean: bool
    """Whether it was drawn on an even background."""


class Canvas:
    """The picture being drawn."""

    def __init__(self) -> None:
        """Start with every LED off."""
        self.image = Image.new("RGB", (SIZE, SIZE), BLACK)
        self.marks: list[Mark] = []
        pixels = self.image.load()
        assert pixels is not None
        self._pixels = pixels

    def get(self, x: int, y: int) -> Colour:
        """Read one pixel."""
        value = self._pixels[x, y]
        assert isinstance(value, tuple)
        return (value[0], value[1], value[2])

    def put(self, x: int, y: int, colour: Colour) -> None:
        """Set one pixel. Outside the panel is ignored."""
        if 0 <= x < SIZE and 0 <= y < SIZE:
            self._pixels[x, y] = colour

    def fill(self, box: Box, colour: Colour) -> None:
        """Fill a box."""
        for y in range(box.y, box.bottom):
            for x in range(box.x, box.right):
                self.put(x, y, colour)

    def pill(self, box: Box, colour: Colour) -> None:
        """Fill a box with its four corner pixels left dark."""
        for y in range(box.y, box.bottom):
            inset = 1 if y in (box.y, box.bottom - 1) and box.h > 2 else 0
            for x in range(box.x + inset, box.right - inset):
                self.put(x, y, colour)

    def bitmap(
        self, x: int, y: int, rows: Glyph, colour: Colour, second: Colour | None = None
    ) -> None:
        """Draw a picture and record it: '#' in the first colour, 'o' in the second."""
        self.picture(x, y, rows, {"#": colour, "o": second or colour})

    def picture(self, x: int, y: int, rows: Glyph, inks: Mapping[str, Colour]) -> None:
        """Draw a picture whose letters each have a colour, and record it."""
        lit = {
            (x + i, y + j): inks[cell]
            for j, row in enumerate(rows)
            for i, cell in enumerate(row)
            if cell in inks
        }
        self._stamp("icon", Box(x, y, len(rows[0]), len(rows)), lit)

    def text(self, x: int, y: int, text: str, font: Font, colour: Colour) -> int:
        """Draw text with its top left at x, y. Returns the column after it."""
        if not text:
            return x
        lit = []
        cursor = x
        for char in text:
            if char != " ":
                lit += [
                    (cursor + i, y + j)
                    for j, row in enumerate(font.glyph(char))
                    for i, cell in enumerate(row)
                    if cell == "#"
                ]
            cursor += font.advance(char) + font.gap
        end = cursor - font.gap
        box = Box(x, y, end - x, font.height + font.depth(text))
        self._stamp(text, box, dict.fromkeys(lit, colour))
        return end

    def centred(self, box: Box, y: int, text: str, font: Font, colour: Colour) -> None:
        """Draw text centred between the sides of a box."""
        self.text(box.x + (box.w - font.width(text)) // 2, y, text, font, colour)

    def rightward(
        self, right: int, y: int, text: str, font: Font, colour: Colour
    ) -> None:
        """Draw text that ends just before column ``right``."""
        self.text(right - font.width(text), y, text, font, colour)

    def _stamp(
        self, what: str, box: Box, lit: Mapping[tuple[int, int], Colour]
    ) -> None:
        under = {
            self.get(x, y)
            for y in range(max(0, box.y), min(SIZE, box.bottom))
            for x in range(max(0, box.x), min(SIZE, box.right))
        }
        pixels, colours = tuple(lit), tuple(lit.values())
        self.marks.append(Mark(what, box, pixels, colours, len(under) <= 1))
        for (x, y), colour in lit.items():
            self.put(x, y, colour)
