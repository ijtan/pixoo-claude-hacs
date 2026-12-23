"""Text, numbers and the critter."""

from __future__ import annotations

from pixelkit import fonts, icons, numbers, text
from pixelkit.canvas import Canvas
from pixelkit.critter import SPRITE, draw_critter
from pixelkit.model import Meter, Style, UsagePage
from pixelkit.pages import compose
import pytest

FONTS = [fonts.SMALL, fonts.MEDIUM, fonts.LARGE, fonts.XLARGE, fonts.HUGE, fonts.WORD]


@pytest.mark.parametrize("font", FONTS, ids=lambda font: font.name)
def test_glyphs_are_rectangles(font: fonts.Font) -> None:
    """No glyph has ragged rows or the wrong height."""
    for char, rows in font.glyphs.items():
        assert len({len(row) for row in rows}) == 1, char
        assert len(rows) in (font.height, font.height + font.descent), char
        assert any("#" in row for row in rows), char
        assert set("".join(rows)) <= {"#", "."}, char


@pytest.mark.parametrize("font", FONTS, ids=lambda font: font.name)
def test_glyphs_differ(font: fonts.Font) -> None:
    """Digits cannot be mistaken for one another."""
    digits = [font.glyphs[digit] for digit in "0123456789"]
    assert len(set(digits)) == 10


@pytest.mark.parametrize("font", [fonts.SMALL, fonts.MEDIUM])
def test_wanted_characters_exist(font: fonts.Font) -> None:
    """Everything a sensor is likely to need has its own glyph."""
    assert font.has("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789°%-.,:/+€£$!?()<>")
    assert fonts.MEDIUM.has("abcdefghijklmnopqrstuvwxyz")


def test_icons_are_square() -> None:
    """All icons are 8x8."""
    for name, rows in icons.ICONS.items():
        assert len(rows) == 8, name
        assert all(len(row) == 8 for row in rows), name


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("Għarb Żejtun", "Gharb Zejtun"),
        ("Größe", "Grosse"),
        ("Кухня", "Kuhnya"),
        ("°C", "°C"),
        ("µg/m³", "ug/m3"),
        ("毛衣-12", "?-12"),
        ("🌡️ Kitchen", "Kitchen"),
        ("a\n b\u00a0c", "a b c"),
        ("“quoted” \u2013 text…", '"quoted" - text...'),
        (None, ""),
        (12, "12"),
    ],
)
def test_clean(raw: object, shown: str) -> None:
    """Text becomes drawable, and unknown writing becomes one mark."""
    assert text.clean(raw) == shown
    assert fonts.MEDIUM.has(text.clean(raw))


@pytest.mark.parametrize(
    ("raw", "width", "shown"),
    [
        ("LIVING ROOM", 30, "LIVING"),
        ("TEMPERATURE", 30, "TEMP"),
        ("WASHING MACHINE", 30, "WASH"),
        ("SUPERCALIFRAGILISTIC", 30, "SUPERCA."),
        ("NAS", 2, ""),
    ],
)
def test_shorten(raw: str, width: int, shown: str) -> None:
    """Words go before letters, and nothing is cut without a dot."""
    assert text.shorten(raw, fonts.SMALL, width) == shown


@pytest.mark.parametrize(
    ("names", "width", "shown"),
    [
        (["Alex", "Work"], 28, ["ALEX", "WORK"]),
        (["Personal", "Work"], 28, ["PERSON.", "WORK"]),
        # Alike at the start, or once they are cut.
        (["Alex", "Alex Work"], 28, ["ALEX", "WORK"]),
        (["Alex Example", "Alex Sample"], 28, ["EXAMPL.", "SAMPLE"]),
        (["Personality", "Personalities"], 28, ["PERSON.", "PERSO. 2"]),
        (["Alex", "alex", "Sam"], 28, ["ALEX", "ALEX 2", "SAM"]),
        (["毛衣", "手袋"], 28, ["1", "2"]),
        (["", "Alex"], 28, ["1", "ALEX"]),
        ([], 28, []),
    ],
)
def test_tell_apart(names: list[str], width: int, shown: list[str]) -> None:
    """Names stay short and never look the same."""
    assert text.tell_apart(names, fonts.SMALL, width) == shown


def test_wrap_leaves_no_word_alone() -> None:
    """Lines come out even."""
    lines, whole = text.wrap("3.4 kW for 5 minutes", fonts.MEDIUM, 60, 2)
    assert whole
    assert lines == ["3.4 kW for", "5 minutes"]


@pytest.mark.parametrize(
    ("value", "unit", "precision", "shown"),
    [
        (0.9215800000000487, "kW", None, "922W"),
        (0.9215800000000487, "kW", 2, "922W"),
        (0.9994, "kW", None, "999W"),
        (0.9996, "kW", None, "1.0kW"),
        (1.24, "kW", None, "1.24kW"),
        (-0.45, "kW", None, "-450W"),
        (0, "kW", None, "0W"),
        (0.35, "kWh", None, "350Wh"),
        (0.35, "MWh", None, "350kWh"),
        (0.5, "m", None, "0.5m"),
        (67.4, "%", 0, "67%"),
        (-18.5, "°C", 0, "-19°"),
        (18.5, "°C", 0, "19°"),
        (-1450.0, "W", None, "-1450W"),
        (1234.56, "$", 0, "$1235"),
        (-5, "€", None, "-€5"),
        (20.132519, "°C", None, "20.1°"),
        (21.0, "°C", 1, "21.0°"),
        (-0.04, "°C", 1, "0.0°"),
        (-43.8, "°C", None, "-43.8°"),
        (1234.0, "W", None, "1234W"),
        (1e9, "W", None, "1.0GW"),
        (None, "W", None, "--"),
        (float("nan"), "W", None, "--"),
    ],
)
def test_number(value: float, unit: str, precision: int | None, shown: str) -> None:
    """The best way to write a value."""
    assert numbers.joined(numbers.number(value, unit, precision).good[0]) == shown


def test_wanted_precision_is_kept() -> None:
    """A decimal the user asked for is not dropped just to look bigger."""
    good = numbers.number(21.46, "°C", 1).good
    assert {way[0][0] for way in good} == {"21.5"}


@pytest.mark.parametrize(
    ("seconds", "shown", "coarse"),
    [
        (16_770, "4h39m", "4h"),
        (450_000, "5d5h", "5d"),
        (432_000, "5d0h", "5d"),
        (3_600, "1h00m", "1h"),
        (754, "12m", "12m"),
        (30, "<1m", "<1m"),
        (0, "0m", "0m"),
        (-40, "0m", "0m"),
        (1e9, ">99d", ">99d"),
        (None, "--", "--"),
    ],
)
def test_duration(seconds: float | None, shown: str, coarse: str) -> None:
    """Times count down in the two largest units."""
    assert numbers.joined(numbers.duration(seconds).good[0]) == shown
    assert numbers.coarse(seconds) == coarse


@pytest.mark.parametrize(
    ("used", "shown"),
    [(0, 0), (0.2, 1), (47.5, 48), (99.7, 99), (100, 100), (180, 100)],
)
def test_percent_ends_are_exact(used: float, shown: int) -> None:
    """0 and 100 mean exactly that."""
    assert numbers.percent(used) == shown


def test_critter_is_unchanged() -> None:
    """Its shape needs the owner's agreement to change."""
    assert SPRITE == (
        " oooooooo ",
        " oooooooo ",
        "oobooooboo",
        "oooooooooo",
        " oooooooo ",
        " oooooooo ",
        " o o  o o ",
        " o o  o o ",
    )
    canvas = Canvas()
    draw_critter(canvas, 0, 0)
    assert canvas.get(1, 0) == (217, 119, 87)
    assert canvas.get(2, 2) == (0, 0, 0)


def bar_end(used: float, remaining: bool) -> tuple[int, tuple[int, int, int]]:
    """Length and colour of the fill for one meter."""
    page = UsagePage("Claude", (Meter("Session", used, 600),))
    canvas = compose(page, Style(show_remaining=remaining))
    row = [canvas.get(x, 42) for x in range(2, 62)]
    fill = row[1]
    return row.count(fill), fill


def test_remaining_changes_the_fill_but_not_the_colour() -> None:
    """The bar shrinks as quota goes, and both ways round agree on colour."""
    used, colour = bar_end(20, remaining=False)
    left, same = bar_end(20, remaining=True)
    assert (used, left) == (12, 48)
    assert colour == same
