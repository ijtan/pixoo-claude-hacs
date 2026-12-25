"""Rules that make a page look planned. Each one was broken once."""

from __future__ import annotations

from dataclasses import replace
from itertools import pairwise
import math
from typing import Any

from layout_check import problems
from pixelkit import THEME_NAMES, icons, render
from pixelkit.canvas import Box, Canvas, Mark
from pixelkit.model import (
    Ahead,
    Airport,
    ClockPage,
    Falling,
    Flight,
    JobPage,
    Layout,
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
from pixelkit.pages import compose
from pixelkit.parts import draw_graph
from pixelkit.skies import BIG_SIZE, SMALL_SIZE, inks, picture
from pixelkit.theme import get_theme
from preview import judge
import pytest

DARK = get_theme("dark")
CLOCK = Style(clock="16:42")
LEFT = Style(clock="16:42", show_remaining=True)
WARM = (20.0, 20.5, 21.0, 21.4)


def marks(page: Page, style: Style = CLOCK) -> list[Mark]:
    """Everything written on a page."""
    return compose(page, style).marks


def words(page: Page, style: Style = CLOCK) -> list[str]:
    """Every text on a page."""
    return [mark.what for mark in marks(page, style)]


def numbers(page: Page, style: Style = CLOCK) -> list[Mark]:
    """The numbers of a page below its header, without small print."""
    return [
        mark
        for mark in marks(page, style)
        if mark.what.strip("-.").isdigit() and mark.box.h >= 7 and mark.box.y > 6
    ]


def colours(canvas: Canvas, box: Box) -> set[tuple[int, int, int]]:
    """All colours inside a box."""
    return {
        canvas.get(x, y)
        for y in range(box.y, box.bottom)
        for x in range(box.x, box.right)
    }


def sensors(*readings: Reading, layout: Layout = Layout.AUTO) -> SensorPage:
    """A page with a title."""
    return SensorPage("Home", readings, layout)


# --- graphs ------------------------------------------------------------------


def graph_rows(history: tuple[float, ...], least: float | None) -> int:
    """How many rows the line of a graph covers."""
    canvas = Canvas()
    draw_graph(canvas, Box(2, 2, 60, 17), history, (255, 0, 0), DARK, least=least)
    rows = [y for y in range(64) for x in range(64) if canvas.get(x, y) == (255, 0, 0)]
    return max(rows) - min(rows) + 1


def test_small_change_of_a_big_value_fills_the_graph() -> None:
    """5 hPa is weather, although it is half a percent of the value."""
    assert graph_rows((1008, 1010, 1013), 4.0) == 17


def test_noise_stays_flat() -> None:
    """A tenth of a degree must not look like a mountain."""
    assert graph_rows((21.0, 21.1, 21.0), 1.0) <= 3
    assert graph_rows((1000, 1001, 1000), None) <= 3


def test_ends_of_a_graph_are_marked_as_lowest_and_highest() -> None:
    """They stand below its two ends but are not the values there."""
    page = sensors(Reading("a", "Attic", 21.4, unit="°C", history=(21, 18.5, 23.5, 21)))
    pictures = [mark for mark in marks(page) if mark.what == "icon"]
    assert [mark.colours[0] for mark in pictures] == [DARK.cool, DARK.warm]
    assert {"18.5", "23.5"} <= set(words(page))


def test_ends_use_the_unit_of_the_number() -> None:
    """Watts under watts."""
    page = sensors(Reading("a", "House", 0.53, unit="kW", history=(0.34, 0.9, 0.53)))
    assert {"530", "340", "900"} <= set(words(page))


# --- units -------------------------------------------------------------------


@pytest.mark.parametrize("watts", [28, 530, 980])
def test_below_a_kilowatt_the_number_keeps_its_size(watts: int) -> None:
    """The house does not shrink when it crosses 1 kW."""
    page = sensors(
        Reading("a", "House", watts / 1000, unit="kW", history=(0.3, 0.9)),
        Reading("b", "PC", 174, unit="W"),
        Reading("c", "Server", 28, unit="W"),
        layout=Layout.HERO,
    )
    house = next(mark for mark in numbers(page) if mark.what == str(watts))
    assert (house.box.y, house.box.h) == (13, 14)
    assert "W" in words(page)
    assert "kW" not in words(page)


def test_long_units_go_for_all_readings_alike() -> None:
    """No "8UG/M3" next to a bare 14."""
    page = sensors(
        Reading("a", "PM2.5", 8, unit="µg/m³"),
        Reading("b", "PM10", 14, unit="µg/m³"),
        layout=Layout.GRID,
    )
    assert not [word for word in words(page) if "/" in word]


def test_money_has_its_sign_in_front() -> None:
    """$187, not 187$."""
    found = words(sensors(Reading("a", "Stock", 187, unit="$")))
    assert found.index("$") < found.index("187")


# --- sizes and lines -----------------------------------------------------------


MIXED = (
    Reading("a", "Office", 26.3, unit="°C", history=WARM),
    Reading("b", "Humidity", 58, unit="%"),
    Reading("c", "Steps", 12873, maximum=15000),
    Reading("d", "Oven", remaining_s=4320, value=40, unit="%", icon="oven"),
)


@pytest.mark.parametrize("count", [2, 3, 4])
@pytest.mark.parametrize("layout", [Layout.ROWS, Layout.GRID])
def test_numbers_side_by_side_have_one_size(layout: Layout, count: int) -> None:
    """Sizes are agreed for the page, not for each cell."""
    found = numbers(sensors(*MIXED[:count], layout=layout))
    if layout is Layout.GRID and count == 3:
        found = [mark for mark in found if mark.box.y > 34]  # the wide one is a row
    assert len({mark.box.h for mark in found}) == 1


@pytest.mark.parametrize(
    "right",
    [
        Reading("b", "Window", text="open", icon="window"),
        Reading("b", "Humidity", 48, unit="%"),
        Reading("b", "Plain", 48),
        Reading("b", "Old", 48, unit="%", stale_s=9000),
        Reading("b", "Timer", remaining_s=1440, icon="oven"),
    ],
    ids=lambda reading: reading.label,
)
@pytest.mark.parametrize("count", [2, 3, 4])
def test_neighbours_stand_on_one_line(right: Reading, count: int) -> None:
    """Graph, bar, picture or nothing below: the values share a baseline."""
    left = Reading("a", "Temp", 21, unit="°C", history=WARM)
    readings = {2: (left, right), 3: (left, left, right), 4: (left, left, left, right)}
    page = sensors(*readings[count], layout=Layout.GRID)
    canvas = compose(page, CLOCK)
    last = [
        mark
        for mark in canvas.marks
        if mark.box.h >= 7
        and mark.box.y > {2: 12, 3: 36, 4: 36}[count]
        and mark.what in ("21", "48", "24", "OPEN")
    ]
    assert len(last) >= 2
    assert len({mark.box.bottom for mark in last}) == 1


@pytest.mark.parametrize("stale_s", [0, 9000, 300_000])
@pytest.mark.parametrize("layout", [Layout.ROWS, Layout.GRID])
@pytest.mark.parametrize("count", [2, 3, 4])
def test_an_old_value_leaves_its_neighbours_alone(
    layout: Layout, count: int, stale_s: int
) -> None:
    """The age beside one value made the numbers of the whole page small."""
    first = Reading("a", "House", 530, unit="W", icon="house")
    others = [
        Reading(str(place), "Attic", 21, unit="°C", icon="thermometer")
        for place in range(1, count)
    ]

    def neighbours(reading: Reading) -> list[int]:
        shown = marks(sensors(reading, *others, layout=layout))
        return [mark.box.h for mark in shown if mark.what == "21"]

    sizes = neighbours(first)
    assert len(sizes) == count - 1
    assert neighbours(replace(first, available=False, stale_s=stale_s)) == sizes


def test_words_agree_on_a_size() -> None:
    """CLOSED does not shrink next to OPEN. Both go below their labels."""
    page = sensors(
        Reading("a", "Front", text="closed", icon="door"),
        Reading("b", "Garage", text="open", icon="door_open"),
        Reading("c", "Window", text="tilted", icon="window"),
    )
    heights = {m.what: m.box.h for m in marks(page) if m.what != "icon"}
    assert heights["CLOSED"] == heights["OPEN"] == heights["TILTED"] == 7
    assert "WINDOW" in heights  # not "WINDO."


@pytest.mark.parametrize(
    "page",
    [
        UsagePage("Claude", (Meter("Session", 38, 16_770),)),
        sensors(Reading("a", "Attic", 21, unit="°C", history=WARM)),
        sensors(Reading("a", "Disk", 73, unit="%", widget=WidgetKind.BAR)),
        sensors(Reading("a", "Meter", 73, icon="bolt")),
        sensors(Reading("a", "Pizza", remaining_s=754, value=63, unit="%")),
        sensors(Reading("a", "Pizza", remaining_s=754)),
        JobPage("Washer", "running", remaining_s=754, icon="washer"),
    ],
    ids=["usage", "graph", "bar", "number", "timer-bar", "timer", "job"],
)
def test_the_big_number_never_hops(page: Page) -> None:
    """On each page with one value it stands at the same height."""
    big = max(numbers(page), key=lambda mark: mark.box.h)
    assert (big.box.y, big.box.h) == (13, 21)


def test_two_rows_stand_like_two_meters() -> None:
    """A climate page and a usage page put their numbers on the same rows."""
    usage = UsagePage("Claude", (Meter("Session", 38, 900), Meter("Week", 62, 900)))
    climate = sensors(
        Reading("a", "Office", 26, unit="°C", history=WARM),
        Reading("b", "Air", 58, unit="%"),
    )
    tops = [
        [mark.box.y for mark in numbers(page) if mark.box.h == 14]
        for page in (usage, climate)
    ]
    assert tops[0] == tops[1] == [13, 40]


# --- usage -------------------------------------------------------------------


def four(*used: float) -> UsagePage:
    """Two brands with two meters each."""
    names = (("Session", "claude"), ("Week", "claude"), ("5 hours", "codex"))
    return UsagePage(
        "AI",
        tuple(
            Meter(label, value, 2_400, brand=brand)
            for (label, brand), value in zip(
                (*names, ("Week", "codex")), used, strict=True
            )
        ),
    )


@pytest.mark.parametrize("used", [0, 7, 62, 100])
@pytest.mark.parametrize("style", [CLOCK, LEFT])
def test_no_meter_loses_its_name(used: float, style: Style) -> None:
    """Whatever the number, the label stays."""
    found = words(four(used, used, used, used), style)
    assert sorted(set(found) & {"SESSION", "WEEK", "5 HOURS"}) == [
        "5 HOURS", "SESSION", "WEEK",
    ]  # fmt: skip
    assert found.count("WEEK") == 2


def test_brands_get_a_column_each() -> None:
    """Meters of one brand stand below each other, also when they come mixed."""
    page = four(38, 62, 12, 45)
    a, b, c, d = page.meters
    for order in ((a, b, c, d), (a, c, b, d)):
        where = {
            (mark.what, mark.box.x < 32)
            for mark in marks(UsagePage("AI", order))
            if mark.what in ("38", "62", "12", "45")
        }
        assert where == {("38", True), ("62", True), ("12", False), ("45", False)}


def bar(style: Style) -> set[tuple[int, int, int]]:
    """Colours in the middle of the first bar of a page with a used-up meter."""
    page = UsagePage("Claude", (Meter("Session", 100, 4_350), Meter("Week", 5, 900)))
    return colours(compose(page, style), Box(4, 31, 56, 3))


def test_used_up_looks_empty_when_the_page_shows_what_is_left() -> None:
    """A full bar would mean "all left" right above one that means just that."""
    page = UsagePage("Claude", (Meter("Session", 100, 4_350), Meter("Week", 5, 900)))
    assert bar(LEFT) == {(0, 0, 0)}
    assert bar(CLOCK) == {DARK.critical}
    assert "OUT" in words(page, LEFT)
    assert "FULL" in words(page)
    assert "FULL" not in words(page, LEFT)


def test_an_old_value_is_not_called_full() -> None:
    """Its age is what matters."""
    page = UsagePage(
        "Claude", (Meter("Session", 100, stale_s=11_000), Meter("Week", None))
    )
    assert "3H AGO" in words(page)
    assert not {"FULL", "OUT"} & set(words(page))


# --- calm and alarm ------------------------------------------------------------


def test_calm_rows_carry_no_alarm_colours() -> None:
    """One quiet tick at most."""
    row = Reading("a", "NAS", 44, unit="°C", maximum=60, warn=48, critical=55)
    canvas = compose(sensors(row, row, row, row, layout=Layout.ROWS), CLOCK)
    assert not colours(canvas, Box(0, 0, 64, 64)) & {DARK.warn, DARK.critical}


def test_an_alert_arrives_lit() -> None:
    """The first picture is the bright one, and the critter stands still."""
    meter = Meter("Session", 91, 900, severity=Severity.CRITICAL)
    result = render(UsagePage("Claude", (meter,)), CLOCK)
    lit, low, *_ = [frame.tobytes() for frame in result.burst]
    assert lit == result.still.tobytes() != low


@pytest.mark.parametrize("name", THEME_NAMES)
def test_calm_colours_are_far_from_the_alarm_colours(name: str) -> None:
    """Measured in OKLab, where 2 is just visible side by side."""
    theme = get_theme(name)
    tints = [theme.tint(accent) for accent in ("blue", "cyan", "green")]
    for calm in (theme.ok, theme.accent, theme.title, *filter(None, tints)):
        assert distance(calm, theme.warn) > 10
        assert distance(calm, theme.critical) > 10
    assert distance(theme.warn, theme.critical) > 15
    assert distance(theme.ok, theme.ink) > 10
    assert distance(theme.brand("claude"), theme.warn) > 8


def distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    """Difference between two colours as people see it."""
    return 100 * math.dist(oklab(a), oklab(b))


def oklab(colour: tuple[int, int, int]) -> tuple[float, float, float]:
    """Convert from sRGB (https://bottosson.github.io/posts/oklab/)."""
    r, g, b = (
        v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        for v in (part / 255 for part in colour)
    )
    x = (0.4122214708 * r + 0.5363325363 * g + 0.0514459945 * b) ** (1 / 3)
    y = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    z = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * x + 0.7936177850 * y - 0.0040720468 * z,
        1.9779984951 * x - 2.4285922050 * y + 0.4505937099 * z,
        0.0259040371 * x + 0.7827717662 * y - 0.8086757660 * z,
    )


# --- jobs, dots, icons ----------------------------------------------------------


@pytest.mark.parametrize("remaining", [None, 5_400])
@pytest.mark.parametrize("end", ["", "17:32"])
def test_a_job_never_says_twice_that_it_runs(remaining: float | None, end: str) -> None:
    """And not at all when the time left says so."""
    page = JobPage("Dishwasher", "running", None, remaining, end, icon="dish")
    found = words(page)
    assert found.count("RUNNING") == (0 if remaining else 1)
    assert ("ENDS" in found) == bool(end)
    big = max(m.box.w for m in marks(page) if m.what == "icon")
    assert big >= 16


def test_page_line_is_off_unless_wanted() -> None:
    """When it is on, it only uses the last row."""
    page = UsagePage("Claude", (Meter("Session", 38, 900), Meter("Week", 62, 900)))
    plain = compose(page, Style(page_index=1, page_count=4)).image
    wanted = compose(page, Style(page_index=1, page_count=4, show_dots=True)).image
    assert plain.crop((0, 63, 64, 64)).getbbox() is None
    assert wanted.crop((0, 63, 64, 64)).getbbox() is not None
    assert plain.crop((0, 0, 64, 63)).tobytes() == wanted.crop((0, 0, 64, 63)).tobytes()


def test_icons_use_two_colours_at_most() -> None:
    """'#' for the reading's colour, 'o' for the quiet part."""
    for name, rows in icons.ICONS.items():
        assert set("".join(rows)) <= {"#", "o", "."}, name
        assert "#" in "".join(rows), name


@pytest.mark.parametrize(
    ("value", "warn", "critical", "wanted"),
    [
        (50, 60, 80, Severity.OK),
        (60, 60, 80, Severity.WARN),
        (81, 60, 80, Severity.CRITICAL),
        (15, 20, 10, Severity.WARN),
        (9, 20, 10, Severity.CRITICAL),
        (9, 20, None, Severity.OK),
    ],
)
def test_preview_judges_a_reading(
    value: float, warn: float, critical: float | None, wanted: Severity
) -> None:
    """The order of the levels tells which side is bad."""
    reading = {"value": value, "warn": warn, "critical": critical}
    assert judge(reading) is wanted


# --- flights --------------------------------------------------------------------

LONDON, TOKYO = Airport("LHR", "London"), Airport("HND", "Tokyo")
NEAR = Flight("ZZ1", "ZZZ1", "Example Air", origin=LONDON, destination=TOKYO)


def around(count: int, reach: float) -> RadarPage:
    """Aircraft spread evenly over the scope."""
    flights = tuple(
        Flight(
            f"ZZ{place}",
            heading=place * 100 % 360,
            distance=reach * math.sqrt((place + 0.5) / count),
            bearing=place * 137.5 % 360,
        )
        for place in range(count)
    )
    return RadarPage("Radar", flights, reach)


@pytest.mark.parametrize("reach", [20, 50, 100, 200])
@pytest.mark.parametrize("count", [1, 5, 15, 40])
def test_dots_stay_apart_on_the_scope(count: int, reach: float) -> None:
    """A crowd is still a number of dots and not a green cloud."""
    canvas = compose(around(count, reach), CLOCK)
    scope = Box(0, 0, 64, 44)
    lit = {
        (x, y)
        for y in range(scope.bottom)
        for x in range(12, 52)  # not the count in the corner
        if canvas.get(x, y) == DARK.ok
    }
    groups = 0
    while lit:
        groups += 1
        edge = [lit.pop()]
        while edge:
            x, y = edge.pop()
            for near in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if near in lit:
                    lit.remove(near)
                    edge.append(near)
    assert groups >= 0.7 * (count - 1)
    assert str(count) in words(around(count, reach))


def test_radar_names_the_nearest_and_its_route() -> None:
    """The route is the large line, because a number says little to people."""
    far = Flight("ZZ2", origin=TOKYO, destination=LONDON, distance=30, bearing=9)
    page = RadarPage("Radar", (far, replace(NEAR, distance=4.2, bearing=90)), 50)
    found = marks(page)
    height = {mark.what: mark.box.h for mark in found}
    assert height["LHR"] == height["HND"] == 7
    assert height["ZZ1"] == height["4.2"] == 5
    assert "ZZ2" not in height
    where = {mark.what: mark.box.x for mark in found}
    assert where["LHR"] < where["HND"]


@pytest.mark.parametrize(
    ("flight", "wanted"),
    [
        (Flight(callsign="T7ABC"), {"T7ABC"}),
        (Flight("N/A", "N/A", "Example"), {"EXAMPLE"}),
        (Flight(), {"NO NAME"}),
        (Flight("ZZ1", destination=TOKYO), {"TO", "TOKYO", "ZZ1"}),
        (Flight("ZZ1", origin=TOKYO), {"FROM", "TOKYO", "ZZ1"}),
        (Flight("ZZ1", origin=Airport("HND")), {"FROM", "HND", "ZZ1"}),
    ],
)
def test_radar_without_a_whole_route(flight: Flight, wanted: set[str]) -> None:
    """What is known takes the place of what is not."""
    page = RadarPage("Radar", (replace(flight, distance=9, bearing=0),), 50)
    assert wanted <= set(words(page))
    assert "N/A" not in words(page)


def test_radar_shows_only_what_is_in_range() -> None:
    """Areas are square, the scope is round."""
    page = RadarPage("Radar", (replace(NEAR, distance=51, bearing=45),), 50)
    assert {"CLEAR SKY", "50", "KM"} == set(words(page))


@pytest.mark.parametrize(
    ("home", "wanted"),
    [("LHR", ["TO", "TOKYO"]), ("HND", ["FROM", "LONDON"]), ("", ["TO", "TOKYO"])],
)
def test_overhead_names_the_city_that_is_not_here(home: str, wanted: list[str]) -> None:
    """Nobody needs to be told where they live."""
    found = words(OverheadPage("Overhead", NEAR, home))
    assert found[found.index(wanted[0]) + 1] == wanted[1]


def test_overhead_without_a_route_names_the_aircraft() -> None:
    """No dashes where the route would be."""
    page = OverheadPage("Overhead", Flight(callsign="T7ABC", origin=Airport("N/A")))
    big = max(marks(page), key=lambda mark: mark.box.h * (mark.what != "icon"))
    assert (big.what, big.box.h) == ("T7ABC", 14)
    assert "---" not in words(page)


def test_overhead_is_not_a_page_of_the_rotation() -> None:
    """So it has no dot, like a message. The radar has one."""
    style = Style(page_index=1, page_count=4, show_dots=True)
    line = (0, 63, 64, 64)
    assert compose(OverheadPage("O", NEAR), style).image.crop(line).getbbox() is None
    assert compose(around(5, 50), style).image.crop(line).getbbox() is not None


@pytest.mark.parametrize(
    ("feet", "unit", "shown"),
    [
        (35_000, "ft", "35 000 FT"),
        (6350, "ft", "6400 FT"),
        (35_000, "m", "10 700 M"),
        (32_808.4, "m", "10 000 M"),
        (3280, "m", "1000 M"),
        (3200, "m", "980 M"),
        (0, "m", "0 M"),
        (-90, "m", "0 M"),
    ],
)
def test_altitude(feet: float, unit: str, shown: str) -> None:
    """Whole hundreds, and metres in tens below a thousand."""
    page = OverheadPage("O", Flight(altitude_ft=feet), altitude_unit=unit)
    row = [mark for mark in marks(page) if mark.box.y in (55, 57)]
    found = [mark.what for mark in sorted(row, key=lambda mark: mark.box.x)]
    assert " ".join(found) == shown


@pytest.mark.parametrize("heading", range(0, 360, 45))
def test_only_the_tail_wears_the_colour_of_the_airline(heading: int) -> None:
    """On some headings a wingtip did too."""
    page = OverheadPage("O", replace(NEAR, airline_code="KM", heading=heading))
    canvas = compose(page, CLOCK)
    tail = [
        (x, y)
        for y in range(12, 46)
        for x in range(35, 64)
        if canvas.get(x, y) == (235, 40, 50)
    ]
    assert tail
    assert max(math.dist(a, b) for a in tail for b in tail) < 15


# Rain


def rain(**changes: Any) -> RainPage:
    """Rain from 16:00 to 18:00, seen at noon."""
    hours = tuple(
        RainHour(hour, 0.5 * (hour in (16, 17)), hour in (16, 17))
        for hour in range(12, 24)
    )
    page = RainPage("Rain", Falling.RAIN, time="16:00", amount=3.2, hours=hours)
    return replace(page, **changes)


def test_the_time_is_the_largest_thing() -> None:
    """It must be read from across the room."""
    found = {mark.what: mark.box.h for mark in marks(rain())}
    assert found["16:00"] == 14
    assert found["RAIN AT"] == found["3.2"] == 7
    assert "RAIN UNTIL" in words(rain(now=True))


@pytest.mark.parametrize("kind", list(Falling))
@pytest.mark.parametrize("now", [True, False])
def test_what_falls_is_a_word(kind: Falling, now: bool) -> None:
    """The picture alone is too small for it."""
    title = words(rain(kind=kind, now=now))[1]
    assert title.split()[0] == kind.upper()
    assert title.split()[1] in (("UNTIL", "TILL") if now else ("AT",))


@pytest.mark.parametrize("theme", THEME_NAMES)
def test_tomorrow_does_not_look_like_today(theme: str) -> None:
    """Another first word, and the time in another colour."""
    style = Style(theme=theme)
    today, tomorrow = marks(rain(), style), marks(rain(day="tomorrow"), style)
    assert today[1].what == "RAIN AT"
    assert tomorrow[1].what == "TOMORROW"
    assert "RAIN" in [mark.what for mark in tomorrow]
    first, second = (
        next(mark.colours[0] for mark in found if mark.what == "16:00")
        for found in (today, tomorrow)
    )
    assert math.dist(first, second) > 60


def test_an_end_tomorrow_names_the_day() -> None:
    """Otherwise 7:00 could be this morning."""
    found = words(rain(now=True, time="7:00", day="tomorrow"))
    assert {"RAIN UNTIL", "7:00", "TOMORROW"} <= set(found)


@pytest.mark.parametrize(
    ("changes", "wanted", "unwanted"),
    [
        ({"heavy": True}, "HEAVY", "THUNDER"),
        ({"heavy": False}, "LIGHT", "HEAVY"),
        ({}, "3.2", "LIGHT"),
        ({"heavy": True, "thunder": True}, "THUNDER", "HEAVY"),
        ({"amount": None, "chance": 80}, "80", "3.2"),
        ({"amount": 0.02}, "<0.1", "0"),
        ({"amount": 0.02, "unit": "in"}, "0.02", "MM"),
        ({"amount": 1.23, "unit": "in"}, "1.2", "1.23"),
        ({"amount": 12.6}, "13", "12.6"),
        ({"amount": 9.97}, "10", "10.0"),
        ({"now": True, "time": ""}, "NOW", "RAIN UNTIL"),
        ({"kind": None, "dry_hours": 12}, "DRY FOR", "RAIN AT"),
    ],
)
def test_facts_about_rain(changes: dict[str, Any], wanted: str, unwanted: str) -> None:
    """Only what helps, and numbers without noise."""
    found = words(rain(**changes))
    assert wanted in found
    assert unwanted not in found


def heights(page: RainPage) -> list[int]:
    """Lit rows in the middle of each bar of a page with 12 hours."""
    canvas = compose(page, CLOCK)
    return [
        sum(canvas.get(3 + 5 * bar, y) != (0, 0, 0) for y in range(40, 56))
        for bar in range(12)
    ]


def test_bars() -> None:
    """Dry is a line, drizzle is low, and nobody knows is a gap."""
    levels = (0, 0.1, 0.9, None, 0.05, 0.5, 1, 7, 0, 0, 0, 0)
    counts = (False, False, False, False, *(True,) * 8)
    hours = tuple(
        RainHour(hour, level, wet)
        for hour, (level, wet) in enumerate(zip(levels, counts, strict=True))
    )
    assert heights(rain(hours=hours)) == [1, 2, 3, 0, 2, 8, 16, 16, 2, 2, 2, 2]


@pytest.mark.parametrize(
    ("hours", "lines"),
    [
        ((22, 23, 0, 1, 2, 3), 1),
        ((0, 1, 2, 2, 3, 4), 0),  # the end of summer time
        ((0, 1, 3, 4, 5, 6), 0),
    ],
)
def test_midnight_is_a_line(hours: tuple[int, ...], lines: int) -> None:
    """And an hour that comes twice is not."""
    page = rain(hours=tuple(RainHour(hour) for hour in hours))
    canvas = compose(page, CLOCK)
    assert sum(canvas.get(x, 40) != (0, 0, 0) for x in range(64)) == lines


@pytest.mark.parametrize("count", [1, 6, 12, 18, 24, 48])
def test_the_axis_is_readable(count: int) -> None:
    """Enough hours to find your place, with room between them."""
    hours = tuple(RainHour((9 + index) % 24) for index in range(count))
    axis = [mark for mark in marks(rain(hours=hours)) if mark.box.y == 57]
    assert min(1, count // 6) <= len(axis) <= 5
    for before, after in pairwise(axis):
        assert after.box.x - before.box.right >= 3


# --- clock ---------------------------------------------------------------------


def test_the_time_is_larger_than_on_any_other_page() -> None:
    """It is the whole reason for the page, and nothing repeats it."""
    found = {mark.what: mark.box.h for mark in marks(ClockPage("C", "16:42", "Wed 24"))}
    assert found == {"16:42": 24, "WED 24": 14}


def test_the_clock_never_moves() -> None:
    """One picture a minute, and no seconds."""
    page = ClockPage("C", "16:42", "Wed 24", passed=0.7, light=((0.3, 0.7),))
    assert render(page, CLOCK).burst == ()


@pytest.mark.parametrize("name", THEME_NAMES)
def test_the_sun_goes_down(name: str) -> None:
    """By day it shines on the line, and by night it does not."""
    theme = get_theme(name)
    seen = []
    for passed in (0.5, 0.9):
        page = ClockPage("C", "12:00", passed=passed, light=((0.3, 0.7),))
        canvas = compose(page, Style(theme=name))
        left = 2 + round(passed * 56)
        seen.append(canvas.get(left + 1, 56))
    assert seen == [theme.sun, theme.muted]
    assert distance(theme.sun, theme.muted) > 0.1


def test_the_line_makes_room_for_the_temperature() -> None:
    """Both stay, and neither touches the other."""
    page = ClockPage("C", "9:05", passed=1, light=((0, 1),), temperature=-12.4)
    canvas = compose(page, CLOCK)
    text = next(mark for mark in canvas.marks if mark.what == "-12°")
    assert text.box.right == 62
    gap = Box(text.box.x - 4, 53, 4, 7)
    assert colours(canvas, gap) == {(0, 0, 0)}


# --- weather -------------------------------------------------------------------


@pytest.mark.parametrize("small", [False, True])
def test_every_weather_has_its_own_picture(small: bool) -> None:
    """15 conditions are 15 pictures, and two of them change with the sun."""
    size = SMALL_SIZE if small else BIG_SIZE
    seen = {}
    for sky in Sky:
        for night in (False, True):
            rows = picture(sky, night=night, small=small)
            assert (len(rows[0]), len(rows)) == size
            assert {len(row) for row in rows} == {size[0]}
            assert set("".join(rows)) <= {".", *inks(DARK)}
            seen[sky, night] = rows
    assert seen[Sky.SUNNY, True] == seen[Sky.CLEAR_NIGHT, True]
    assert len(set(seen.values())) == 16
    for night in (False, True):
        letters = "".join(seen[Sky.PARTLY_CLOUDY, night])
        assert ("m" in letters) is night
        assert ("s" in letters) is not night


@pytest.mark.parametrize("value", [-28, -9, 0, 8, 28, 104])
def test_the_temperature_is_large(value: float) -> None:
    """Also with a sign or a third digit, right next to the picture."""
    page = WeatherPage("W", Sky.WINDY, temperature=value)
    text = next(mark for mark in marks(page) if mark.what == str(value))
    assert text.box.h >= 20


def test_high_and_low_have_their_colours() -> None:
    """And a column for the night has one number."""
    ahead = (Ahead("today", high=17), Ahead("night", night=True, low=6))
    found = {
        mark.what: mark.colours[0] for mark in marks(WeatherPage("W", ahead=ahead))
    }
    assert (found["17°"], found["6°"]) == (DARK.warm, DARK.cool)


def test_without_a_forecast_the_weather_is_a_word() -> None:
    """The room is there, and the picture may need it."""
    assert "FOG" in words(WeatherPage("W", Sky.FOG, temperature=3))
    ahead = (Ahead("today", Sky.FOG, high=4),)
    assert "FOG" not in words(WeatherPage("W", Sky.FOG, temperature=3, ahead=ahead))


# --- a week that runs out ----------------------------------------------------

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def usage_layouts(day: str) -> dict[str, UsagePage]:
    """Return a week that runs out in each way a usage page is divided."""
    session = Meter("Session", 38, 16770)
    week = Meter("Week", 71, 291600, 19, runs_out=day)
    codex = Meter("Week", 45, 270000, -10, brand="codex", runs_out=day)
    hours = Meter("5 hours", 12, 9000, brand="codex")
    return {
        "one": UsagePage("Claude", (week,)),
        "two": UsagePage("Claude", (session, week)),
        "three": UsagePage("Claude", (session, week, Meter("Extra", 12))),
        "four": UsagePage("AI", (session, week, hours, codex)),
        "many": UsagePage("AI", (session, week, Meter("Extra", 12), codex)),
        "accounts": UsagePage(
            "AI", (replace(week, owner="Alex"), replace(week, owner="Work"))
        ),
    }


@pytest.mark.parametrize("left", [False, True])
@pytest.mark.parametrize("day", DAYS)
def test_a_week_that_runs_out_names_the_day_in_every_layout(
    day: str, left: bool
) -> None:
    """Whole, in amber, and next to its own number."""
    for name, page in usage_layouts(day).items():
        style = Style(clock="16:42", show_remaining=left)
        canvas = compose(page, style)
        assert problems(canvas) == [], name
        found = [mark for mark in canvas.marks if mark.what.endswith(day.upper())]
        weeks = sum(bool(meter.runs_out) for meter in page.meters)
        assert len(found) == weeks, name
        assert {mark.colours[0] for mark in found} == {DARK.warn}, name
        text = " ".join(words(page, style))
        assert text.count("OUT") == weeks, name


def test_a_full_or_old_week_does_not_run_out() -> None:
    """It has something else to say."""
    for week in (
        Meter("Week", 100, 291600, runs_out="Thu"),
        Meter("Week", 71, 291600, runs_out="Thu", stale_s=9000),
        Meter("Week", None, runs_out="Thu"),
    ):
        assert "THU" not in " ".join(words(UsagePage("Claude", (week,))))


def test_a_small_meter_keeps_its_reset_time() -> None:
    """The warning takes the place of its name, not of the time."""
    page = usage_layouts("Thu")["three"]
    assert {"OUT", "THU", "3d", "SESSION"} <= set(words(page))
    assert "WEEK" not in words(page)
