"""Pixel fonts, drawn for this project. Nothing here comes from another font.

Sizes follow the panel: its pixels are about 4 mm apart, so SMALL capitals are
2 cm tall and MEDIUM ones nearly 3 cm. SMALL is for labels in capitals. Digits
for hero numbers are generated from strokes two or three pixels thick, because
single-pixel strokes look thin from across a room.

All fonts are proportional, so "M" and "W" get the width they need.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cached_property
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

type Glyph = tuple[str, ...]
"""Rows from the top. '#' is lit."""


@dataclass(frozen=True)
class Font:
    """A set of glyphs with a common capital height."""

    name: str
    height: int
    """Rows from the top of a capital to the baseline."""
    gap: int
    """Dark columns between glyphs."""
    space: int
    glyphs: Mapping[str, Glyph]
    descent: int = 0
    """Rows a lower-case tail may use below the baseline."""

    def glyph(self, char: str) -> Glyph:
        """Rows for a character. Unknown ones use the capital, then '?'."""
        for key in (char, char.upper(), "?", "-"):
            if key in self.glyphs:
                return self.glyphs[key]
        return ("",)

    def has(self, text: str) -> bool:
        """Whether every character can be drawn as it is, without fallback."""
        return all(char == " " or char in self.glyphs for char in text)

    def advance(self, char: str) -> int:
        """Lit width of one character."""
        return self.space if char == " " else len(self.glyph(char)[0])

    def width(self, text: str) -> int:
        """Lit width of a string."""
        if not text:
            return 0
        return sum(map(self.advance, text)) + self.gap * (len(text) - 1)

    def depth(self, text: str) -> int:
        """Rows used below the baseline by this string."""
        if not self.descent:
            return 0
        lowest = 0
        for char in text:
            if char == " ":
                continue
            rows = self.glyph(char)
            used = max((i for i, row in enumerate(rows) if "#" in row), default=0)
            lowest = max(lowest, used + 1 - self.height)
        return lowest

    @cached_property
    def doubled(self) -> Font:
        """The same font at twice the size, for short words."""
        return Font(
            name=f"{self.name}x2",
            height=self.height * 2,
            gap=self.gap * 2,
            space=self.space * 2,
            glyphs={
                char: tuple(
                    "".join(c * 2 for c in row) for row in rows for _ in range(2)
                )
                for char, rows in self.glyphs.items()
            },
            descent=self.descent * 2,
        )


def _sheet(*blocks: str) -> dict[str, Glyph]:
    """Read glyphs drawn side by side: a line of names, then rows of pixels."""
    glyphs: dict[str, Glyph] = {}
    for block in blocks:
        lines = [line.split() for line in block.strip().splitlines()]
        names, rows = lines[0], lines[1:]
        for index, name in enumerate(names):
            glyphs[name] = tuple(row[index] for row in rows)
    return glyphs


_SMALL = _sheet(
    """
    A   B   C   D   E   F   G   H   I J   K   L   M
    .#. ##. .## ##. ### ### .## #.# # ..# #.# #.. #...#
    #.# #.# #.. #.# #.. #.. #.. #.# # ..# #.# #.. ##.##
    ### ##. #.. #.# ##. ##. #.# ### # ..# ##. #.. #.#.#
    #.# #.# #.. #.# #.. #.. #.# #.# # #.# #.# #.. #...#
    #.# ##. .## ##. ### #.. .## #.# # .#. #.# ### #...#
    """,
    """
    N    O   P   Q    R   S   T   U   V   W     X   Y   Z
    #..# ### ##. ###. ##. .## ### #.# #.# #...# #.# #.# ###
    ##.# #.# #.# #.#. #.# #.. .#. #.# #.# #...# #.# #.# ..#
    #.## #.# ##. #.#. ##. .#. .#. #.# #.# #.#.# .#. .#. .#.
    #..# #.# #.. ###. #.# ..# .#. #.# #.# #.#.# #.# .#. #..
    #..# ### #.. ..## #.# ##. .#. ### .#. .#.#. #.# .#. ###
    """,
    """
    0   1   2   3   4   5   6   7   8   9
    ### .#. ### ### #.# ### ### ### ### ###
    #.# ##. ..# ..# #.# #.. #.. ..# #.# #.#
    #.# .#. ### .## ### ### ### ..# ### ###
    #.# .#. #.. ..# ..# ..# #.# .#. #.# ..#
    ### ### ### ### ..# ### ### .#. ### ###
    """,
    """
    a   b   c   d   h   i k   l m     n   o   r   s   t   u   v   w     x   z
    ... #.. ... ..# #.. # #.. # ..... ... ... ... ... .#. ... ... ..... ... ...
    ... #.. ... ..# #.. . #.# # ..... ... ... ... ... ### ... ... ..... ... ...
    .## ##. .## .## ##. # ##. # ####. ##. ### #.# .## .#. #.# #.# #.#.# #.# ##.
    #.# #.# #.. #.# #.# # #.# # #.#.# #.# #.# ##. .#. .#. #.# #.# #.#.# .#. .#.
    .## ##. .## .## #.# # #.# # #.#.# #.# ### #.. ##. .## .## .#. .#.#. #.# .##
    """,
    """
    %   °  - +   = . , : ! ? / ' " ( ) < > * # _ ~ & @ $ £ €
    #.# ## .. ... ... . .# . # ### ..# # #.# .# #. ..# #.. ... #.# ... .... .#. ### .## .## .###
    ..# ## .. .#. ### . .. # # ..# ..# # #.# #. .# .#. .#. #.# ### ... .#.# #.# #.# ##. #.. ##..
    .#. .. ## ### ... . .. . # .#. .#. . ... #. .# #.. ..# .#. #.# ... #.#. .## #.# .#. ##. ###.
    #.. .. .. .#. ### . .# # . ... #.. . ... #. .# .#. .#. #.# ### ... .... #.# #.. .## #.. ##..
    #.# .. .. ... ... # #. . # .#. #.. . ... .# #. ..# #.. ... #.# ### .... .## ### ##. ### .###
    """,
)

_MEDIUM = _sheet(
    """
    A    B    C    D    E    F    G    H    I   J    K    L    M
    .##. ###. .##. ###. #### #### .##. #..# ### ..## #..# #... #...#
    #..# #..# #..# #..# #... #... #..# #..# .#. ...# #.#. #... ##.##
    #..# #..# #... #..# #... #... #... #..# .#. ...# ##.. #... #.#.#
    #### ###. #... #..# ###. ###. #.## #### .#. ...# ##.. #... #.#.#
    #..# #..# #... #..# #... #... #..# #..# .#. ...# #.#. #... #...#
    #..# #..# #..# #..# #... #... #..# #..# .#. #..# #.#. #... #...#
    #..# ###. .##. ###. #### #... .##. #..# ### .##. #..# #### #...#
    """,
    """
    N    O    P    Q    R    S    T     U    V     W     X    Y     Z
    #..# .##. ###. .##. ###. .### ##### #..# #...# #...# #..# #...# ####
    ##.# #..# #..# #..# #..# #... ..#.. #..# #...# #...# #..# #...# ...#
    ##.# #..# #..# #..# #..# #... ..#.. #..# #...# #...# .##. .#.#. ..#.
    #.## #..# ###. #..# ###. .##. ..#.. #..# #...# #.#.# .##. ..#.. ..#.
    #.## #..# #... #..# #.#. ...# ..#.. #..# .#.#. #.#.# .##. ..#.. .#..
    #..# #..# #... #.#. #..# ...# ..#.. #..# .#.#. #.#.# #..# ..#.. #...
    #..# .##. #... .#.# #..# ###. ..#.. .##. ..#.. .#.#. #..# ..#.. ####
    """,
    """
    0    1   2    3    4    5    6    7    8    9
    .##. .#. .##. ###. #..# #### .##. #### .##. .##.
    #..# ##. #..# ...# #..# #... #... ...# #..# #..#
    #..# .#. ...# ...# #..# ###. #... ...# #..# #..#
    #..# .#. ..#. .##. #### ...# ###. ..#. .##. .###
    #..# .#. .#.. ...# ...# ...# #..# ..#. #..# ...#
    #..# .#. #... ...# ...# #..# #..# .#.. #..# ...#
    .##. ### #### ###. ...# .##. .##. .#.. .##. .##.
    """,
    """
    a    b    c    d    e    f   g    h    i j  k    l  m
    .... #... .... ...# .... .## .... #... # .# #... #. .....
    .... #... .... ...# .... .#. .... #... . .. #... #. .....
    .##. ###. .### .### .##. ### .### ###. # .# #..# #. ####.
    ...# #..# #... #..# #..# .#. #..# #..# # .# #.#. #. #.#.#
    .### #..# #... #..# #### .#. #..# #..# # .# ##.. #. #.#.#
    #..# #..# #... #..# #... .#. #..# #..# # .# #.#. #. #.#.#
    .### ###. .### .### .### .#. .### #..# # .# #..# .# #.#.#
    .... .... .... .... .... ... ...# .... . .# .... .. .....
    .... .... .... .... .... ... .##. .... . #. .... .. .....
    """,
    """
    n    o    p    q    r   s    t   u    v     w     x    y    z
    .... .... .... .... ... .... .#. .... ..... ..... .... .... ....
    .... .... .... .... ... .... .#. .... ..... ..... .... .... ....
    ###. .##. ###. .### #.# .### ### #..# #...# #...# #..# #..# ####
    #..# #..# #..# #..# ##. #... .#. #..# #...# #.#.# #..# #..# ..#.
    #..# #..# #..# #..# #.. .##. .#. #..# .#.#. #.#.# .##. #..# .#..
    #..# #..# #..# #..# #.. ...# .#. #..# .#.#. #.#.# #..# #..# #...
    #..# .##. ###. .### #.. ###. .## .### ..#.. .#.#. #..# .### ####
    .... .... #... ...# ... .... ... .... ..... ..... .... ...# ....
    .... .... #... ...# ... .... ... .... ..... ..... .... .##. ....
    """,
    """
    %     °   -   +     =    .  , :  ! ?    /    ' "   (  )  <   >   *   # _ ~ & @ $ £ €
    ##..# .#. ... ..... .... . .. . # .##. ...# # #.# .# #. ... ... ... .#.#. .... ..... .#... .###. ..#.. ..##. ..###
    ##..# #.# ... ..... .... . .. . # #..# ...# # #.# #. .# ..# #.. ... .#.#. .... ..... #.#.. #...# .#### .#..# .#...
    ...#. .#. ... ..#.. #### . .. # # ...# ..#. . ... #. .# .#. .#. #.# ##### .... .#..# #.#.. #.### #.#.. .#... ####.
    ..#.. ... ### ..#.. .... . .. . # ..#. ..#. . ... #. .# #.. ..# .#. .#.#. .... #.##. .#... #.#.# .###. ###.. .#...
    .#... ... ... ##### #### . .. # # .#.. .#.. . ... #. .# .#. .#. #.# ##### .... ..... #.#.# #.### ..#.# .#... ####.
    #..## ... ... ..#.. .... . .# . . .... #... . ... #. .# ..# #.. ... .#.#. .... ..... #..#. #.... ####. .#... .#...
    #..## ... ... ..#.. .... # #. . # .#.. #... . ... .# #. ... ... ... .#.#. #### ..... .##.# .###. ..#.. ##### ..###
    """,
)

_SEGMENTS = {
    "0": "abcdef",
    "2": "abged",
    "3": "abgcd",
    "4": "fgbc",
    "5": "afgcd",
    "6": "afgedc",
    "7": "abc",
    "8": "abcdefg",
    "9": "abcdfg",
}


def _digit(name: str, width: int, height: int, stroke: int) -> Glyph:
    """Draw a digit from thick strokes, with its outer corners rounded."""
    grid = [[False] * width for _ in range(height)]
    middle = (height - stroke) // 2

    def fill(x0: int, y0: int, x1: int, y1: int, on: bool = True) -> None:
        for y in range(y0, y1):
            for x in range(x0, x1):
                grid[y][x] = on

    on = _SEGMENTS[name]
    right = width - stroke
    if "a" in on:
        fill(0, 0, width, stroke)
    if "d" in on:
        fill(0, height - stroke, width, height)
    if "g" in on:
        fill(0, middle, width, middle + stroke)
    if "f" in on:
        fill(0, 0, stroke, middle + stroke)
    if "b" in on:
        fill(right, 0, width, middle + stroke)
    if "e" in on:
        fill(0, middle, stroke, height)
    if "c" in on:
        fill(right, middle, width, height)

    # Round a corner only where two strokes meet there.
    corners = (
        ("af", 0, 0, 1, 1),
        ("ab", width - 1, 0, -1, 1),
        ("ed", 0, height - 1, 1, -1),
        ("cd", width - 1, height - 1, -1, -1),
    )
    for pair, x, y, dx, dy in corners:
        if set(pair) <= set(on):
            for i in range(stroke - 1):
                for j in range(stroke - 1 - i):
                    grid[y + j * dy][x + i * dx] = False
    return tuple("".join("#" if lit else "." for lit in row) for row in grid)


def _numerals(name: str, width: int, height: int, stroke: int, gap: int) -> Font:
    """Draw a digits-only font with the few symbols a number needs."""
    glyphs = {digit: _digit(digit, width, height, stroke) for digit in _SEGMENTS}
    flag = stroke
    one = []
    for y in range(height):
        lit = stroke + (flag if stroke - 1 <= y < 2 * stroke - 1 else 0)
        if y < stroke - 1:
            lit = stroke + y
        one.append("." * (stroke + flag - lit) + "#" * lit)
    glyphs["1"] = tuple(one)

    def rows(wide: int, *spans: tuple[int, int]) -> Glyph:
        return tuple(
            ("#" if any(a <= y < b for a, b in spans) else ".") * wide
            for y in range(height)
        )

    middle = (height - stroke) // 2
    glyphs["-"] = rows(max(4, width - 2 * (stroke - 1)), (middle, middle + stroke))
    glyphs["."] = rows(stroke, (height - stroke, height))
    third = height // 4
    glyphs[":"] = rows(
        stroke, (third, third + stroke), (height - third - stroke, height - third)
    )
    return Font(name, height, gap, stroke * 2, glyphs)


SMALL = Font("small", 5, 1, 2, _SMALL)
MEDIUM = Font("medium", 7, 1, 3, _MEDIUM, descent=2)
LARGE = _numerals("large", 6, 10, 2, 1)
XLARGE = _numerals("xlarge", 8, 14, 2, 2)
HUGE = _numerals("huge", 12, 21, 3, 3)
TALL = _numerals("tall", 9, 20, 3, 2)
"""Nearly as tall as HUGE, for a third character next to a picture."""
CLOCK = _numerals("clock", 12, 24, 3, 2)
CLOCK_NARROW = _numerals("clock-narrow", 10, 24, 3, 2)
"""Leaves room for AM and PM."""
WORD = replace(
    MEDIUM.doubled,
    glyphs={
        **MEDIUM.doubled.glyphs,
        # Doubling turns the small ring into four blocks, so draw it anew.
        "°": (".###.", "##.##", "#...#", "##.##", ".###.", *["....."] * 13),
    },
)
"""Letters as tall and as heavy as XLARGE digits."""
