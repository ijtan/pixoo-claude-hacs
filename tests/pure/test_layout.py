"""Nasty input must still give a tidy picture."""

from __future__ import annotations

import itertools
import math
import random

from layout_check import problems
from pixelkit import MAX_FRAMES, THEME_NAMES, render
from pixelkit.canvas import SAFE, Box, Canvas
from pixelkit.icons import ICON_NAMES
from pixelkit.model import (
    Ahead,
    Airport,
    ClockPage,
    Falling,
    Flight,
    JobPage,
    Layout,
    MessagePage,
    Meter,
    OverheadPage,
    Page,
    RadarPage,
    RainHour,
    RainPage,
    Reading,
    SensorPage,
    Severity,
    Sky,
    Style,
    UsagePage,
    WeatherPage,
    WidgetKind,
)
from pixelkit.pages import compose, count_frames
from pixelkit.pages.sensors import _slots
from pixelkit.theme import get_theme
from pixelkit.widgets import Cell, Slot, draw_cell
import pytest

NUMBERS = [
    None, math.nan, math.inf, -math.inf, 0, -0.0, 0.004, 0.9215800000000487, 5,
    9.96, 20.132519, 99.6, 100, -43.8, -0.4, 999.95, 1234.5, 9999.9, 10_000, 1e6,
    1e9, -1e9, 1e300, -1e300,
]  # fmt: skip
UNITS = [
    "",
    "%",
    "°C",
    "°F",
    "W",
    "kW",
    "kWh",
    "ppm",
    "µg/m³",
    "€/kWh",
    "minutes",
    "毛",
]
LABELS = [
    "", " ", "A", "NAS", "Living room", "Dishwasher", "WWWWWWWWWWWWWWWW",
    "Sweaters-12-names-115pct-A1_12 names", "Għarb Żejtun", "Größe", "Кухня",
    "毛衣", "🌡️ Küche", "a\nb\tc", "Supercalifragilisticexpialidocious", "....",
]  # fmt: skip
HISTORIES: list[tuple[float | None, ...]] = [
    (),
    (None, None),
    (5.0,),
    (5.0, 5.0, 5.0),
    (1.0, None, None, 3.0),
    tuple(float(i % 7) for i in range(300)),
    (1e308, -1e308, math.nan, math.inf),
    (0.0,) * 40 + (6000.0,) + (0.0,) * 40,
]
SECONDS = [
    None,
    math.nan,
    -5,
    0,
    1,
    59,
    60,
    3599,
    3600,
    86399,
    86400,
    8.6e6,
    1e9,
    1e300,
]


PLAIN = Style()


def check(page: Page, style: Style = PLAIN) -> None:
    """Every frame of a page is tidy, and the burst ends on the still."""
    for phase in (None, *range(count_frames(page))):
        found = problems(compose(page, style, phase))
        assert not found, (page, phase, found)
    result = render(page, style)
    assert result.still.size == (64, 64)
    assert result.still.mode == "RGB"
    assert len(result.burst) <= MAX_FRAMES
    if result.burst:
        assert result.burst[-1].tobytes() == result.still.tobytes()


def boxes() -> list[Box]:
    """Every box any layout gives to a widget."""
    body = Box(SAFE.x, SAFE.y + 11, SAFE.w, SAFE.h - 11)
    found = {
        box
        for area in (SAFE, body)
        for layout in (Layout.HERO, Layout.ROWS, Layout.GRID)
        for count in (1, 2, 3, 4)
        if not (area is body and count == 4 and layout is not Layout.HERO)
        for box in _slots(layout, count, area)
    }
    return sorted(found, key=lambda b: (b.h, b.w, b.x, b.y))


def test_boxes_cover_every_slot() -> None:
    """The boxes below include all kinds of slot."""
    assert {Slot.of(box) for box in boxes()} == set(Slot)


def random_reading(dice: random.Random, kind: WidgetKind) -> Reading:
    """Any mixture of odd values."""
    return Reading(
        key="x",
        label=dice.choice(LABELS),
        value=dice.choice(NUMBERS),
        text=dice.choice([None, None, "open", "Partly cloudy", "", "毛衣", "on"]),
        unit=dice.choice(UNITS),
        precision=dice.choice([None, None, 0, 1, 2, 9, -1]),
        minimum=dice.choice([None, 0, 10, math.nan, -1e9]),
        maximum=dice.choice([None, 0, 60, 100, math.inf, 1e9]),
        warn=dice.choice([None, 50, -5, 1e9, math.nan]),
        critical=dice.choice([None, 80, 0]),
        severity=dice.choice(list(Severity)),
        available=dice.random() > 0.2,
        stale_s=dice.choice([None, None, None, 5, 7300, 1e9]),
        remaining_s=dice.choice(SECONDS),
        history=dice.choice(HISTORIES),
        icon=dice.choice(["none", "no-such-icon", *ICON_NAMES]),
        accent=dice.choice(["auto", "cyan", "no-such-colour"]),
        widget=kind,
    )


@pytest.mark.parametrize("kind", list(WidgetKind))
def test_every_widget_in_every_slot(kind: WidgetKind) -> None:
    """A widget stays inside its box, whatever the reading."""
    dice = random.Random(kind.value)
    theme = get_theme("dark")
    for box in boxes():
        for _ in range(30):
            reading = random_reading(dice, kind)
            canvas = Canvas()
            draw_cell(Cell(canvas, box, reading, theme, icons=dice.random() > 0.5))
            found = problems(canvas)
            assert not found, (box, reading, found)
            drawn = canvas.image.getbbox() or (box.x, box.y, box.x, box.y)
            outside = (
                drawn[0] < box.x
                or drawn[1] < box.y
                or drawn[2] > box.right
                or drawn[3] > box.bottom
            )
            assert not outside, (box, reading, drawn)


@pytest.mark.parametrize("value", NUMBERS)
@pytest.mark.parametrize("unit", UNITS)
def test_numbers(value: float | None, unit: str) -> None:
    """Every number with every unit fits every slot."""
    for layout, count in itertools.product(list(Layout)[1:], (1, 2, 3, 4)):
        readings = tuple(
            Reading(key=str(i), label="Shelf", value=value, unit=unit, maximum=100)
            for i in range(count)
        )
        check(SensorPage("Test", readings, layout), Style(clock="16:42"))


def test_random_sensor_pages() -> None:
    """Mixed readings on one page."""
    dice = random.Random(1)
    for _ in range(120):
        readings = tuple(
            random_reading(dice, dice.choice(list(WidgetKind)))
            for _ in range(dice.randint(0, 6))
        )
        page = SensorPage(
            dice.choice(LABELS),
            readings,
            dice.choice(list(Layout)),
            dice.random() > 0.8,
        )
        clock = dice.choice(["", "16:42", "12:59 PM", "毛"])
        check(page, Style(clock=clock, page_index=3, page_count=dice.randint(0, 20)))


def test_random_usage_pages() -> None:
    """Any number of meters in any state."""
    dice = random.Random(2)
    used = [None, math.nan, 0, 0.4, 1, 38, 99.6, 100, 101, 1e9, -5]
    for _ in range(300):
        owners = dice.choices(LABELS, k=2)
        meters = tuple(
            Meter(
                label=dice.choice(LABELS),
                used=dice.choice(used),
                resets_in_s=dice.choice(SECONDS),
                pace=dice.choice([None, math.nan, -200, -19.9, 0, 12, 1e9]),
                severity=dice.choice(list(Severity)),
                stale_s=dice.choice([None, None, 11_000]),
                brand=dice.choice(["claude", "codex", "", "Other"]),
                owner=dice.choice(["", "", *owners]),
            )
            for _ in range(dice.randint(0, 5))
        )
        brand = dice.choice(["claude", "codex", ""])
        page = UsagePage(dice.choice(LABELS), meters, brand, dice.random() > 0.7)
        check(page, Style(clock="16:42", show_remaining=dice.random() > 0.5))


@pytest.mark.parametrize("first", LABELS)
@pytest.mark.parametrize("second", ["", "A", "Private", "Living room", "毛衣"])
def test_two_accounts(first: str, second: str) -> None:
    """Any two names fit beside the picture, with one or two meters each."""
    for used, resets, count in ((38, 9000, 2), (100, 286_000, 1), (None, None, 1)):
        meters = tuple(
            Meter(label, used, resets, owner=owner)
            for owner in (first, second or "Work")
            for label in ("Session", "Week")[:count]
        )
        check(UsagePage("Usage", meters))


def test_random_job_pages() -> None:
    """Jobs with any part missing."""
    dice = random.Random(3)
    for _ in range(150):
        page = JobPage(
            title=dice.choice(LABELS),
            state=dice.choice(["printing", "", "failed", "waiting for filament", "毛"]),
            progress=dice.choice(NUMBERS),
            remaining_s=dice.choice(SECONDS),
            finish_at=dice.choice(["", "17:40", "12:40 PM", "tomorrow at 12:40"]),
            detail=dice.choice(LABELS),
            icon=dice.choice(["none", "printer"]),
            severity=dice.choice(list(Severity)),
            done=dice.random() > 0.7,
            readings=tuple(
                random_reading(dice, WidgetKind.AUTO) for _ in range(dice.randint(0, 4))
            ),
        )
        check(page, Style(clock=dice.choice(["", "16:42"])))


def random_flight(dice: random.Random, reach: float) -> Flight:
    """An aircraft of which any fact may be missing or odd."""
    codes = ["", "N/A", "OSL", "WWW", "ENGM", "TOOLONG", "毛"]
    names = [*LABELS, "N/A", "Santiago de Compostela", "San Jose / Alajuela (SJO)"]

    def end() -> Airport:
        return Airport(dice.choice(codes), dice.choice(names))

    return Flight(
        number=dice.choice(["", "N/A", "ZZ1", "ZZ9999W", *LABELS]),
        callsign=dice.choice(["", "T7ABC", "WWWWWWWWWW"]),
        airline=dice.choice(names),
        airline_code=dice.choice(["", "KM", "no such"]),
        aircraft_code=dice.choice(["", "N/A", "A20N", "B77W", "WWWWWWWW"]),
        aircraft=dice.choice(names),
        origin=end(),
        destination=end(),
        altitude_ft=dice.choice([*NUMBERS, 37_000]),
        climb_fpm=dice.choice([*NUMBERS, 1500, -1500]),
        heading=dice.choice([None, math.nan, -90, 0, 45, 359.9, 721, 1e9]),
        distance=dice.choice([*NUMBERS, *(reach * dice.random() for _ in range(30))]),
        bearing=dice.choice([None, math.nan, *(dice.random() * 360 for _ in "123456")]),
    )


def test_random_flight_pages() -> None:
    """Any number of aircraft at any range."""
    dice = random.Random(4)
    for _ in range(150):
        reach = dice.choice([1, 20, 50, 100, 200, 12_345, 0, math.nan])
        flights = tuple(
            random_flight(dice, reach if reach == reach else 50)  # noqa: PLR0124
            for _ in range(dice.choice([0, 1, 5, 15, 40, 300]))
        )
        unit = dice.choice(["km", "mi"])
        check(RadarPage("R", flights, reach, unit), Style(clock="16:42"))
        page = OverheadPage(
            "O",
            random_flight(dice, 5),
            dice.choice(["", "OSL"]),
            dice.choice(["ft", "m", "?"]),
        )
        check(page, Style(clock=dice.choice(["", "16:42", "12:59 PM"])))


def test_the_nearest_aircraft_never_touches_the_words() -> None:
    """Wherever it is on the scope, and whichever way it flies."""
    for bearing, heading, far in itertools.product(
        range(0, 360, 5), range(0, 360, 45), (1, 100, 199)
    ):
        flight = Flight("ZZ1", heading=heading, distance=far, bearing=bearing)
        found = problems(compose(RadarPage("R", (flight,), 200), PLAIN))
        assert not found, (bearing, heading, far, found)


def test_random_rain_pages() -> None:
    """Any forecast, with any part of it missing."""
    dice = random.Random(5)
    levels = [None, math.nan, 0, 0.004, 0.2, 0.7, 1, 5, -1, math.inf]
    days = ["", "", "tomorrow", "tonight", "Wednesday", *LABELS]
    for _ in range(400):
        first = dice.randint(0, 23)
        hours = tuple(
            RainHour(
                (first + index) % 24,
                dice.choice(levels),
                dice.random() > 0.5,
                dice.choice(list(Falling)),
                dice.random() > 0.8,
            )
            for index in range(dice.choice([0, 1, 5, 6, 12, 13, 24, 36, 48, 200]))
        )
        page = RainPage(
            "R",
            kind=dice.choice([None, *Falling]),
            now=dice.random() > 0.5,
            time=dice.choice(["", "7:00", "20:00", "20:48", "12:40 PM", "毛"]),
            day=dice.choice(days),
            amount=dice.choice(NUMBERS),
            unit=dice.choice(["mm", "in"]),
            chance=dice.choice(NUMBERS),
            heavy=dice.choice([None, True, False]),
            thunder=dice.random() > 0.5,
            hours=hours,
            dry_hours=dice.choice([0, 1, 12, 48, 9999]),
        )
        clock = dice.choice(["", "16:42", "12:59 PM"])
        check(page, Style(clock=clock, page_index=1, page_count=3, show_dots=True))


TIMES = [f"{hour}:{minute:02}" for hour in range(24) for minute in (0, 11, 48)]


@pytest.mark.parametrize("half", ["", "AM", "PM", "vorm."])
def test_every_time(half: str) -> None:
    """Any time fits, and so does any date."""
    dice = random.Random(half)
    days = [f"{name} {day}" for name in ("Wed", "Mon", "Nov") for day in (1, 11, 28)]
    days += ["28 Mar", "30 Nov", *LABELS]
    lights: list[tuple[tuple[float, float], ...]]
    lights = [(), ((0, 1),), ((0.3, 0.7),), ((0, 0.02), (0.1, 1)), ((-1, 9),)]
    for time in [*TIMES, *LABELS]:
        page = ClockPage(
            "C",
            time,
            dice.choice(days),
            half,
            dice.choice([None, 0, 0.004, 0.31, 0.5, 0.7, 0.999, 1, 7, math.nan]),
            dice.choice(lights),
            dice.choice(NUMBERS),
        )
        check(page, Style(clock="16:42", page_count=3, show_dots=True))


@pytest.mark.parametrize("sky", [None, *Sky])
def test_every_weather(sky: Sky | None) -> None:
    """Any picture beside any number, with anything ahead."""
    dice = random.Random(str(sky))
    names = ["today", "night", "Wed", "Mon", *LABELS]
    for value in NUMBERS:
        for count in (0, 1, 2, 3, 5):
            ahead = tuple(
                Ahead(
                    dice.choice(names),
                    dice.choice([None, *Sky]),
                    dice.random() > 0.5,
                    dice.choice([None, 7, -12, 104, *NUMBERS]),
                    dice.choice([None, None, -9, 88, *NUMBERS]),
                )
                for _ in range(count)
            )
            page = WeatherPage("W", sky, dice.random() > 0.5, value, ahead)
            check(page, Style(clock="16:42", page_count=3, show_dots=True))


TEXTS = [*LABELS, "3.4 kW for 5 minutes", "word " * 80, "Ω" * 90]


@pytest.mark.parametrize("title", TEXTS, ids=range(len(TEXTS)))
def test_messages(title: str) -> None:
    """Titles and texts of any length."""
    for text, icon in itertools.product(TEXTS, ("none", "bolt")):
        check(MessagePage(title, text, icon, Severity.WARN))


@pytest.mark.parametrize("theme", [*THEME_NAMES, "no-such-theme"])
def test_themes_keep_the_layout(theme: str) -> None:
    """Colours never move anything."""
    page = UsagePage("Claude", (Meter("Session", 38, 16_770), Meter("Week", 62)))
    here = compose(page, Style(theme=theme)).marks
    there = compose(page, Style()).marks
    assert [mark.pixels for mark in here] == [mark.pixels for mark in there]
