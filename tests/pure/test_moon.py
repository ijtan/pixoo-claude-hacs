"""The moon and eclipses: which side is lit, which way is up, and the words."""

from __future__ import annotations

import random

from layout_check import problems
from pixelkit.model import MoonPage, Shade, Style
from pixelkit.pages import compose
from pixelkit.theme import BLACK, THEMES, dim
import pytest

DARK = THEMES["dark"]
LEFT, RIGHT, TOP, BELOW = (12, 26), (51, 26), (31, 7), (31, 46)


def words(page: MoonPage) -> list[str]:
    """What is written on it."""
    return [mark.what for mark in compose(page, Style()).marks]


def bright(page: MoonPage, spot: tuple[int, int]) -> int:
    """How much light a lamp gives."""
    return sum(compose(page, Style()).get(*spot))


@pytest.mark.parametrize(
    ("lit", "word"),
    [
        (1, "FULL MOON"), (0.99, "FULL MOON"), (0.97, "97% LIT"), (0.54, "HALF MOON"),
        (0.5, "HALF MOON"), (0.4, "40% LIT"), (0.03, "3% LIT"), (0.01, "NEW MOON"),
        (0, "NEW MOON"), (7, "FULL MOON"), (-1, "NEW MOON"), (float("nan"), "NEW MOON"),
    ],
)  # fmt: skip
def test_its_name(lit: float, word: str) -> None:
    assert words(MoonPage("Moon", lit)) == [word]


@pytest.mark.parametrize(
    ("sunward", "light", "night"),
    [(90, RIGHT, LEFT), (270, LEFT, RIGHT), (0, TOP, BELOW), (180, BELOW, TOP)],
)
def test_the_lit_side(
    sunward: float, light: tuple[int, int], night: tuple[int, int]
) -> None:
    page = MoonPage("Moon", 0.3, sunward)
    assert bright(page, light) > 2 * bright(page, night) > 0


def test_it_is_upside_down_in_the_south() -> None:
    """The dark plains are above in the north, and below in the south."""

    def plains(north: float) -> float:
        canvas = compose(MoonPage("Moon", 1, north=north), Style())
        sea = dim(DARK.moon, 0.6)
        rows = [y for y in range(52) for x in range(64) if canvas.get(x, y) == sea]
        return sum(rows) / len(rows)

    assert plains(0) < 24
    assert plains(180) > 29


def test_more_light_means_more_lamps() -> None:
    lamps = []
    for part in range(11):
        canvas = compose(MoonPage("Moon", part / 10), Style())
        lamps.append(
            sum(sum(canvas.get(x, y)) > 250 for x in range(64) for y in range(52))
        )
    assert lamps == sorted(lamps)
    assert lamps[0] < 20
    assert abs(lamps[5] - lamps[10] / 2) < 40


@pytest.mark.parametrize("covered", [0.01, 0.5, 0.999, 1])
def test_the_sun_always_comes_with_a_warning(covered: float) -> None:
    page = MoonPage("Moon", 0, shade=Shade(0.4, 0.2, 1.02, covered, sun=True))
    assert "NEVER LOOK AT IT" in words(page)
    assert words(page)[:2] == ["ECLIPSE", f"{min(99, round(covered * 100))}%"] or (
        covered == 1 and words(page)[1] == "100%"
    )


def test_a_red_moon_needs_no_warning() -> None:
    page = MoonPage("Moon", 1, shade=Shade(0, 0, 2.7, 1))
    assert words(page) == ["ECLIPSE", "100%"]
    red, green, blue = compose(page, Style()).get(31, 40)
    assert red > 2 * green > 2 * blue


def test_a_covered_sun_leaves_a_ring() -> None:
    canvas = compose(MoonPage("Moon", 0, shade=Shade(0, 0, 1.04, 1, sun=True)), Style())
    assert canvas.get(31, 20) == BLACK
    assert any(canvas.get(x, 20) != BLACK for x in range(10, 15))


def test_all_of_it_fits() -> None:
    """Whatever the time and the theme."""
    dice = random.Random(9)
    for number in range(120):
        shade = None
        if number % 3 == 0:
            shade = Shade(
                dice.uniform(-2, 2), dice.uniform(-2, 2), dice.uniform(0.9, 2.8),
                dice.random(), sun=dice.random() > 0.5,
            )  # fmt: skip
        page = MoonPage(
            "Moon", dice.random(), dice.uniform(0, 360), dice.uniform(0, 360),
            dice.choice(["", "0:05", "20:40", "8:40 PM", "12:58 AM"]), shade,
        )  # fmt: skip
        style = Style(dice.choice(list(THEMES)), page_count=4, show_dots=True)
        assert problems(compose(page, style)) == []


@pytest.mark.parametrize("time", ["20:40", "8:40 PM", "12:58 AM"])
def test_when_it_rises(time: str) -> None:
    """Never shortened."""
    assert words(MoonPage("Moon", 0.6, rises=time)) == ["RISES", time]
