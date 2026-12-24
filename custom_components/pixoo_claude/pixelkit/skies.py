"""Pictures of the weather, large and small, put together from a few parts.

Each letter in a finished picture is a colour of ``inks``. What stands in front
keeps a dark edge, so a cloud and the sun behind it stay two things.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .fonts import Glyph
from .model import Sky
from .theme import dim

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .theme import Colour, Theme

type Layer = tuple[Glyph, int, int, str]
"""A part, where its top left goes, and the letter of its colour."""

BIG_SIZE = (24, 22)
SMALL_SIZE = (12, 10)
FRONT = "C"
"""A cloud that stands in front of something."""
_EDGED = (FRONT, "!")


def inks(theme: Theme) -> dict[str, Colour]:
    """Return the colour of each letter."""
    return {
        "s": theme.sun,
        "m": theme.moon,
        "c": theme.muted,
        FRONT: theme.muted,
        "b": dim(theme.muted, 0.5),
        "r": theme.accent,
        "w": theme.ink,
        "!": theme.warn,
    }


def picture(sky: Sky, *, night: bool = False, small: bool = False) -> Glyph:
    """Return the picture for some weather."""
    if sky in (Sky.SUNNY, Sky.CLEAR_NIGHT):
        sky = Sky.CLEAR_NIGHT if night else Sky.SUNNY
    if night and sky is Sky.PARTLY_CLOUDY:
        return _SMALL_CLOUDY_NIGHT if small else _BIG_CLOUDY_NIGHT
    return (_SMALL if small else _BIG)[sky]


def _join(size: tuple[int, int], *layers: Layer) -> Glyph:
    """Put parts on top of each other."""
    width, height = size
    grid = [["."] * width for _ in range(height)]
    for rows, left, top, ink in layers:
        lit = [
            (left + i, top + j)
            for j, row in enumerate(rows)
            for i, cell in enumerate(row)
            if cell == "#"
        ]
        if ink in _EDGED:
            for x, y in lit:
                for near_y in range(max(0, y - 1), min(height, y + 2)):
                    for near_x in range(max(0, x - 1), min(width, x + 2)):
                        grid[near_y][near_x] = "."
        for x, y in lit:
            grid[y][x] = ink
    return tuple("".join(row) for row in grid)


def _part(drawing: str) -> Glyph:
    return tuple(drawing.split())


# --- large -------------------------------------------------------------------

_CLOUD = _part("""
    ........####..........
    ......########........
    .....##########.......
    .....##########.......
    ....################..
    ..###################.
    .#####################
    ######################
    ######################
    ######################
    .####################.
    ..##################..
""")
_LOW_CLOUD = _part("""
    ......####.......
    ....########.....
    ...##########....
    ...############..
    .###############.
    #################
    #################
    #################
    .###############.
""")
_SUN = _part("""
    ...####...
    .########.
    .########.
    ##########
    ##########
    ##########
    ##########
    .########.
    .########.
    ...####...
""")
_RAYS = _part("""
    ..........##..........
    ..........##..........
    ...#......##......#...
    ...##............##...
    ....##..........##....
    ......................
    ......................
    ......................
    ......................
    ......................
    ###................###
    ###................###
    ......................
    ......................
    ......................
    ......................
    ......................
    ....##..........##....
    ...##............##...
    ...#......##......#...
    ..........##..........
    ..........##..........
""")
_MOON = _part("""
    ......#####.....
    ....######......
    ...######.......
    ..######........
    .#######........
    .######.........
    .######.........
    #######.........
    #######.........
    #######.........
    #######.........
    ########........
    .########.......
    .##########...##
    ..#############.
    ...############.
    ....##########..
    ......######....
""")
_STAR = _part(".#. ### .#.")
_SPARK = _part("#")
_DROP = _part("..# .## ##. #..")
_STREAK = _part("...# ..## ..## .##. .##. ##.. #...")
_FLAKE = _part("..#.. #.#.# .###. #.#.# ..#..")
_STONE = _part("## ##")
_BOLT = _part("""
    ....####
    ...####.
    ..####..
    .######.
    ...###..
    ..###...
    ..##....
    .##.....
    .#......
""")
_WIND = _part("""
    .............###........
    ............#####.......
    ...........##...##......
    ................##......
    ...............###......
    #################.......
    ###############.........
    ........................
    ........................
    #####################...
    #######################.
    .....................###
    ......................##
    .................##...##
    ..................#####.
    ...................###..
""")
_GUST = _part("""
    ............###...
    ...........##.##..
    ..............##..
    ################..
    ##############....
    ..................
    ....##############
    ....##############
""")
_HAZE = _part("""
    ##################......
    ##################......
    ........................
    ........................
    ......##################
    ......##################
    ........................
    ........................
    ..################......
    ..################......
""")
_WARNING = _part("""
    .........##.........
    ........####........
    ........####........
    .......######.......
    .......######.......
    ......###..###......
    ......###..###......
    .....####..####.....
    .....####..####.....
    ....#####..#####....
    ....#####..#####....
    ...######..######...
    ...######..######...
    ..################..
    ..################..
    .########..########.
    .########..########.
    ####################
    ####################
""")


def _below(*layers: Layer) -> Glyph:
    """Draw a cloud with something falling out of it."""
    return _join(BIG_SIZE, (_CLOUD, 1, 0, "c"), *layers)


_BIG: Mapping[Sky, Glyph] = {
    Sky.SUNNY: _join(BIG_SIZE, (_RAYS, 1, 0, "s"), (_SUN, 7, 6, "s")),
    Sky.CLEAR_NIGHT: _join(
        BIG_SIZE,
        (_MOON, 2, 2, "m"),
        (_STAR, 17, 3, "m"),
        (_SPARK, 14, 8, "m"),
        (_SPARK, 21, 10, "m"),
    ),
    Sky.PARTLY_CLOUDY: _join(
        BIG_SIZE, (_RAYS, 2, 0, "s"), (_SUN, 8, 6, "s"), (_LOW_CLOUD, 0, 13, FRONT)
    ),
    Sky.CLOUDY: _join(BIG_SIZE, (_LOW_CLOUD, 7, 2, "b"), (_CLOUD, 0, 8, FRONT)),
    Sky.RAINY: _below(*((_DROP, x, 15, "r") for x in (4, 10, 16))),
    Sky.POURING: _below(*((_STREAK, x, 14, "r") for x in (2, 7, 12, 17))),
    Sky.SNOWY: _below(
        (_FLAKE, 2, 14, "w"), (_FLAKE, 10, 17, "w"), (_FLAKE, 18, 14, "w")
    ),
    Sky.SNOWY_RAINY: _below(
        (_DROP, 3, 14, "r"), (_FLAKE, 10, 16, "w"), (_DROP, 18, 14, "r")
    ),
    Sky.HAIL: _below(
        *((_STONE, x, 14, "w") for x in (4, 11, 18)),
        *((_STONE, x, 19, "w") for x in (7, 14)),
    ),
    Sky.LIGHTNING: _below((_BOLT, 8, 13, "!")),
    Sky.LIGHTNING_RAINY: _below(
        (_BOLT, 8, 13, "!"), (_DROP, 2, 15, "r"), (_DROP, 18, 15, "r")
    ),
    Sky.FOG: _join(BIG_SIZE, (_CLOUD[:9], 1, 0, "c"), (_HAZE, 0, 12, "c")),
    Sky.WINDY: _join(BIG_SIZE, (_WIND, 0, 3, "c")),
    Sky.WINDY_VARIANT: _join(BIG_SIZE, (_CLOUD, 1, 0, "c"), (_GUST, 2, 14, "r")),
    Sky.EXCEPTIONAL: _join(BIG_SIZE, (_WARNING, 2, 1, "!")),
}
_BIG_CLOUDY_NIGHT = _join(
    BIG_SIZE, (_MOON, 7, 0, "m"), (_STAR, 20, 2, "m"), (_LOW_CLOUD, 0, 13, FRONT)
)


# --- small -------------------------------------------------------------------

_PUFF = _part("""
    ...###.....
    ..#####....
    .########..
    ##########.
    ###########
    ###########
    .#########.
""")
_LOW_PUFF = _part("""
    ..###....
    .#####...
    ########.
    #########
    .#######.
""")
_DISC = _part(".####. ###### ###### ###### ###### .####.")
_GLINTS = _part("""
    ....##....
    .#......#.
    ..........
    ..........
    #........#
    #........#
    ..........
    ..........
    .#......#.
    ....##....
""")
_CRESCENT = _part("""
    ...###..
    ..###...
    .###....
    ###.....
    ###.....
    ####....
    .####..#
    .#######
    ..#####.
""")
_TICK = _part(".# #.")
_PAIR = _part("##")
_FLASH = _part("..## .##. #### ..#. .#..")
_BREEZE = _part("""
    ......###...
    .....#...#..
    .........#..
    #########...
    ............
    ###########.
    ...........#
    .......#...#
    ........###.
""")
_MIST = _part("""
    #########...
    ............
    ...#########
""")
_SIGN = _part("""
    .....#.....
    ....###....
    ....#.#....
    ...##.##...
    ...##.##...
    ..###.###..
    ..#######..
    .####.####.
    ###########
""")


def _under(*layers: Layer) -> Glyph:
    return _join(SMALL_SIZE, (_PUFF, 0, 0, "c"), *layers)


_SMALL: Mapping[Sky, Glyph] = {
    Sky.SUNNY: _join(SMALL_SIZE, (_GLINTS, 1, 0, "s"), (_DISC, 3, 2, "s")),
    Sky.CLEAR_NIGHT: _join(SMALL_SIZE, (_CRESCENT, 2, 0, "m"), (_SPARK, 9, 2, "m")),
    Sky.PARTLY_CLOUDY: _join(SMALL_SIZE, (_DISC, 6, 0, "s"), (_LOW_PUFF, 0, 4, FRONT)),
    Sky.CLOUDY: _join(SMALL_SIZE, (_LOW_PUFF, 3, 0, "b"), (_PUFF, 0, 3, FRONT)),
    Sky.RAINY: _under(*((_TICK, x, 8, "r") for x in (1, 5, 9))),
    Sky.POURING: _under(*((_TICK, x, 8, "r") for x in (0, 3, 6, 9))),
    Sky.SNOWY: _under(
        (_SPARK, 1, 8, "w"), (_SPARK, 5, 8, "w"), (_SPARK, 9, 8, "w"),
        (_SPARK, 3, 9, "w"), (_SPARK, 7, 9, "w"),
    ),
    Sky.SNOWY_RAINY: _under(
        (_TICK, 1, 8, "r"), (_SPARK, 5, 9, "w"), (_TICK, 8, 8, "r")
    ),
    Sky.HAIL: _under((_PAIR, 1, 8, "w"), (_PAIR, 5, 9, "w"), (_PAIR, 8, 8, "w")),
    Sky.LIGHTNING: _join(SMALL_SIZE, (_PUFF[1:], 0, 0, "c"), (_FLASH, 3, 5, "!")),
    Sky.LIGHTNING_RAINY: _join(
        SMALL_SIZE,
        (_PUFF[1:], 0, 0, "c"),
        (_FLASH, 3, 5, "!"),
        (_TICK, 0, 7, "r"),
        (_TICK, 9, 7, "r"),
    ),
    Sky.FOG: _join(SMALL_SIZE, (_PUFF[:5], 0, 0, "c"), (_MIST, 0, 7, "c")),
    Sky.WINDY: _join(SMALL_SIZE, (_BREEZE, 0, 0, "c")),
    Sky.WINDY_VARIANT: _under((_part("#######.... ..#########"), 0, 8, "r")),
    Sky.EXCEPTIONAL: _join(SMALL_SIZE, (_SIGN, 0, 0, "!")),
}  # fmt: skip
_SMALL_CLOUDY_NIGHT = _join(
    SMALL_SIZE, (_CRESCENT[:6], 4, 0, "m"), (_LOW_PUFF, 0, 5, FRONT)
)
