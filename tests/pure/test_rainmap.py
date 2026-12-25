"""The rain map page: what it says, and what stays visible."""

from __future__ import annotations

from dataclasses import replace

from layout_check import problems
from pixelkit import THEME_NAMES
from pixelkit.canvas import SIZE, Canvas
from pixelkit.model import Style
from pixelkit.pages import rainmap
from pixelkit.rainmap import (
    BLANK,
    MIDDLE,
    RING,
    ROWS,
    Echo,
    Ground,
    RainMapPage,
    Strike,
)
from pixelkit.theme import get_theme
import pytest

DARK = get_theme("dark")
WHITE = (255, 255, 255)


def layer(value: int) -> bytes:
    """The same everywhere."""
    return bytes([value]) * (SIZE * ROWS)


def coast() -> bytes:
    """Land in the west and the sea in the east."""
    return bytes(Ground.LAND if x < 40 else Ground.WATER for x in range(SIZE)) * ROWS


def draw(page: RainMapPage, phase: int | None = None, theme: str = "dark") -> Canvas:
    """Draw the page alone."""
    canvas = Canvas()
    rainmap.draw(canvas, page, Style(), get_theme(theme), phase)
    return canvas


def words(page: RainMapPage) -> list[str]:
    """Everything written on the page."""
    return [mark.what for mark in draw(page).marks]


PAGE = RainMapPage("Rain map", coast(), BLANK)
STAR = Strike(20, 20)
PAGES = {
    "dry": PAGE,
    "near": replace(PAGE, echoes=layer(Echo.RAIN), distance=12),
    "here": replace(PAGE, echoes=layer(Echo.HEAVY), distance=0),
    "snow": replace(PAGE, echoes=layer(Echo.SNOW), distance=100, snow=True),
    "strike": replace(PAGE, strikes=(STAR,), strike_distance=26, star=STAR),
    "edge": replace(PAGE, strikes=(Strike(63, 52),), star=Strike(63, 52)),
    "miles": replace(PAGE, reach=62, unit="mi", distance=62),
    "no radar": replace(PAGE, echoes=b""),
    "broken": replace(PAGE, ground=b"123", echoes=b"1", reach=float("nan")),
    "huge": replace(PAGE, distance=1e9, strike_distance=None),
}


@pytest.mark.parametrize("theme", THEME_NAMES)
@pytest.mark.parametrize("name", PAGES)
def test_layout(name: str, theme: str) -> None:
    """Words are never cut, covered or on top of the map."""
    assert problems(draw(PAGES[name], theme=theme)) == []


@pytest.mark.parametrize("name", PAGES)
def test_home_is_always_visible(name: str) -> None:
    """Four white lamps in a dark frame, whatever falls on them."""
    canvas = draw(PAGES[name])
    x, y = MIDDLE
    for i in range(x - 2, x + 2):
        for j in range(y - 2, y + 2):
            inside = i in (x - 1, x) and j in (y - 1, y)
            assert canvas.get(i, j) == (WHITE if inside else (0, 0, 0))


def test_what_it_says() -> None:
    """The nearest of what matters, in one line."""
    assert words(PAGES["dry"]) == ["30", "KM", "NO RAIN"]
    assert words(PAGES["near"]) == ["30", "KM", "RAIN", "12 KM"]
    assert words(PAGES["here"]) == ["30", "KM", "RAIN", "HERE"]
    assert words(PAGES["snow"]) == ["30", "KM", "SNOW", "100 KM"]
    assert words(PAGES["strike"]) == ["30", "KM", "icon", "26 KM"]
    assert words(PAGES["miles"]) == ["62", "MI", "RAIN", "62 MI"]


def test_rain_is_the_clearest_thing_on_the_map() -> None:
    """The map alone is much darker than the lightest rain."""

    def brightest(page: RainMapPage) -> int:
        canvas = draw(page)
        return max(sum(canvas.get(x, y)) for x in range(20, 28) for y in range(18, 24))

    town = replace(PAGE, ground=layer(Ground.TOWN))
    assert 1.5 * brightest(town) < brightest(replace(town, echoes=layer(Echo.LIGHT)))


@pytest.mark.parametrize("echo", [Echo.LIGHT, Echo.RAIN, Echo.HEAVY, Echo.SNOW])
def test_coast_and_ring_stay_visible_through_the_rain(echo: Echo) -> None:
    """Rain over the whole map still shows where it is, and how far that is."""
    canvas = draw(replace(PAGE, echoes=layer(echo)))
    rain = canvas.get(50, 40)
    assert canvas.get(39, 45) != rain  # the last lamp of the land
    assert canvas.get(38, 45) == rain
    for x, y in ((MIDDLE[0] + RING - 1, MIDDLE[1]), (MIDDLE[0], MIDDLE[1] + RING - 1)):
        assert canvas.get(x, y) != rain
        assert canvas.get(x, y) != (0, 0, 0)


def test_the_scale_hides_no_rain_inside_the_ring() -> None:
    """Its corner is outside, so all that counts can be seen."""
    canvas = draw(replace(PAGE, ground=BLANK, echoes=layer(Echo.RAIN)))
    for y in range(ROWS):
        for x in range(SIZE):
            if (x + 0.5 - MIDDLE[0]) ** 2 + (
                y + 0.5 - MIDDLE[1]
            ) ** 2 < RING**2 and not (
                abs(x + 0.5 - MIDDLE[0]) < 2 and abs(y + 0.5 - MIDDLE[1]) < 2
            ):
                assert canvas.get(x, y)[2] > 100


def test_kinds_of_echo_look_different() -> None:
    """Five colours, in every theme."""
    for theme in THEME_NAMES:
        seen = {
            draw(replace(PAGE, echoes=layer(echo)), theme=theme).get(50, 40)
            for echo in Echo
        }
        assert len(seen) == len(Echo)


def test_older_strikes_are_darker() -> None:
    """From white to amber."""
    strikes = tuple(Strike(5 + 3 * age, 40, age) for age in range(3))
    canvas = draw(replace(PAGE, strikes=strikes))
    light = [sum(canvas.get(strike.x, strike.y)) for strike in strikes]
    assert light == sorted(light, reverse=True)
    assert canvas.get(5, 40) == WHITE


def test_burst_plays_what_led_to_now() -> None:
    """Oldest first. Lightning is only on the still."""
    before = (layer(Echo.NONE), layer(Echo.LIGHT))
    page = replace(PAGES["strike"], echoes=layer(Echo.RAIN), before=before)
    assert rainmap.frames(page) == 2
    old, middle, now = (draw(page, phase).get(50, 40) for phase in (0, 1, None))
    assert len({old, middle, now}) == 3
    assert draw(page, 1).get(STAR.x, STAR.y) != WHITE
    assert draw(page).get(STAR.x, STAR.y) == WHITE


def test_no_burst_when_nothing_moved() -> None:
    """A film of the same picture is no film."""
    rain = layer(Echo.RAIN)
    assert rainmap.frames(replace(PAGE, echoes=rain, before=(rain, rain))) == 0
    assert rainmap.frames(PAGE) == 0
    assert rainmap.frames(replace(PAGE, echoes=rain, before=(BLANK,) * 9)) == 5
