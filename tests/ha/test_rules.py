"""What is shown when, from the guide: each rule, and what happens at one moment."""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import groupby, pairwise
import json
import random
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.jobs import JobSource
from custom_components.pixoo_claude.line import LONGEST_WAIT, Level
from custom_components.pixoo_claude.pixelkit.model import (
    MessagePage,
    OverheadPage,
    PhotoPage,
    RadarPage,
    RainPage,
)
from custom_components.pixoo_claude.rotation import SHORTEST_PIECE
from custom_components.pixoo_claude.sources import SensorSource
from homeassistant.helpers import entity_registry as er

from .conftest import page, sensor
from .test_entities import act
from .test_flights import KNOT, Plane, Sky, flights
from .test_photos import STILL, album, gallery, watch  # noqa: F401 - a fixture
from .test_rain import Weather, day, put, rain
from .test_v1_bugs import usage_entity

# ruff: noqa: F811


class Show:
    """Names what the panel shows, from its uploads."""

    def __init__(self, home):
        self.home = home

    def name(self, shown):
        if isinstance(shown, MessagePage):
            return shown.title
        if isinstance(shown, OverheadPage):
            return "Overhead"
        kinds = {RadarPage: "Radar", RainPage: "Rain", PhotoPage: "Photos"}
        name = kinds.get(type(shown), shown.title or "Sensors")
        return f"{name}!" if getattr(shown, "highlight", False) else name

    def visits(self, since=0.0):
        """Return (start, end, name) of everything that was on the panel."""
        starts = []
        for upload in self.home.panel.uploads:
            name = self.name(self.home.painter.pages[upload.frames[0]])
            if not starts or starts[-1][1] != name:
                starts.append((upload.at, name))
        ends = [at for at, _ in starts[1:]] + [self.home.clock.now()]
        return [
            (at, end, name)
            for (at, name), end in zip(starts, ends, strict=True)
            if end > since
        ]

    def names(self, since=0.0):
        return [name for _, _, name in self.visits(since)]

    def seconds(self, name, since=0.0):
        """Return how long each visit of a page took."""
        return [
            round(end - max(at, since))
            for at, end, other in self.visits(since)
            if other == name
        ]


@pytest.fixture
def show(home):
    return Show(home)


def simple(name, **data):
    """Return a page with one sensor of the same name, and the sensor."""
    key = name.upper()
    levels = {k: data.pop(k) for k in ("warn", "critical", "hold_minutes") if k in data}
    return (
        sensor(f"sensor.{name.lower()}", key=key, **levels),
        page(name, "sensors", sensors=[key], **data),
    )


async def set_up(hass, home, *groups, **options):
    """Load pages. Each group is one page with its sensors, or one subentry."""
    subentries = []
    for group in groups:
        subentries += [group] if isinstance(group, dict) else group
    for item in subentries:
        entity_id = item["data"].get("entity_id", "")
        if entity_id.startswith("sensor.") and hass.states.get(entity_id) is None:
            hass.states.async_set(entity_id, "10")
    await home.set_up(*subentries, **{"show_clock": False, **options})


PRINTER = {"state_entity": "sensor.printer", "active_states": ["running"]}


# How often


async def test_the_main_page_gets_most_of_the_screen(hass, home, show):
    hass.states.async_set("sensor.printer", "running")
    await set_up(
        hass,
        home,
        page("Printer", "job", how_often="main", dwell=30, **PRINTER),
        simple("A"),
        simple("B"),
    )
    await home.wait(300)
    assert show.names()[:6] == ["Printer", "A", "Printer", "B", "Printer", "A"]
    await home.state("sensor.printer", "idle")
    await home.wait(20)
    start = home.clock.now()
    await home.wait(60)
    names = [name for name in show.names(start) if name != "Printer"]
    assert "Printer" in show.names(start)
    assert names[:2] in (["A", "B"], ["B", "A"]), "a finished job has normal turns"


async def test_a_page_every_five_minutes(hass, home, show):
    await set_up(
        hass,
        home,
        simple("Clock", how_often="minutes", every_minutes=5),
        simple("A"),
        simple("B"),
    )
    await home.wait(1300)
    starts = [at for at, _, name in show.visits() if name == "Clock"]
    assert len(starts) == 5
    assert all(300 <= b - a <= 309 for a, b in pairwise(starts))
    names = [name for name in show.names() if name != "Clock"]
    assert all(a != b for a, b in pairwise(names))


async def test_a_reload_does_not_bring_all_pages_with_minutes(hass, home, show):
    await set_up(
        hass,
        home,
        simple("Clock", how_often="minutes", every_minutes=60),
        simple("A"),
        simple("B"),
    )
    await home.wait(60)
    start = home.clock.now()
    hass.config_entries.async_update_entry(home.entry, options={"page_seconds": 9})
    await hass.async_block_till_done()
    await home.wait(60)
    assert "Clock" not in show.names(start + 1)


async def test_a_page_only_for_its_events(hass, home, show):
    await set_up(
        hass,
        home,
        simple("Quiet", how_often="events", warn=50, critical=90),
        simple("A"),
    )
    await home.wait(60)
    assert show.names() == ["A"]
    await home.state("sensor.quiet", 60)
    assert show.names()[-1] == "Quiet!"
    await home.wait(60)
    assert show.names() == ["A", "Quiet!", "A"]


async def test_no_page_left_gives_the_panel_back(hass, home, show):
    session = usage_entity(hass, "session_usage_percent", state="10")
    await set_up(hass, home, simple("Quiet", how_often="events"), claude_enabled=False)
    await home.wait(60)
    assert home.panel.uploads == []
    assert home.panel.channel == 1
    assert session


async def test_an_event_from_the_divoom_channel(hass, home, show):
    await set_up(hass, home, simple("Quiet", how_often="events", warn=50))
    await home.wait(60)
    await home.state("sensor.quiet", 60)
    assert show.names() == ["Quiet!"]
    await home.wait(60)
    assert len(home.panel.commands("Channel/SetIndex")) == 2, "and back again"


# Critical


async def test_a_value_that_stays_critical_repeats(hass, home, show):
    await set_up(hass, home, simple("A", critical=50), simple("B"))
    start = home.clock.now()
    await home.state("sensor.a", 80)
    await home.wait(1900)
    alerts = [(at, end) for at, end, name in show.visits(start) if name == "A!"]
    assert [round(end - at) for at, end in alerts[:3]] == [60, 60, 60]
    assert [round(b[0] - a[0]) for a, b in pairwise(alerts)] == [600] * 3
    assert show.names(start).count("A") > 50, "in between it has its normal turns"


async def test_without_repeat_it_takes_over_once(hass, home, show):
    await set_up(hass, home, simple("A", critical=50), simple("B"), alert_cooldown=0)
    for _ in range(2):
        start = home.clock.now()
        await home.state("sensor.a", 80)
        await home.wait(1300)
        assert show.names(start).count("A!") == 1
        await home.state("sensor.a", 10)


async def test_a_long_alert_leaves_time_for_the_pages(hass, home, show):
    await set_up(
        hass, home, simple("A", critical=50), simple("B"),
        alert_seconds=600, alert_cooldown=10,
    )  # fmt: skip
    start = home.clock.now()
    await home.state("sensor.a", 80)
    await home.wait(4800)
    alerts = sum(show.seconds("A!", start))
    assert alerts <= (home.clock.now() - start) / 2 + 600, "but for the first one"


async def test_a_blip_does_not_hide_a_real_alarm(hass, home, show):
    await set_up(hass, home, simple("A", critical=50), simple("B"))
    hass.states.async_set("sensor.a", "80")
    await home.wait(2)
    hass.states.async_set("sensor.a", "10")
    await home.wait(40)
    assert show.seconds("A!") == [5]
    start = home.clock.now()
    hass.states.async_set("sensor.a", "80")
    await home.wait(70)
    (alarm,) = [at for at, _, name in show.visits(start) if name == "A!"]
    assert 59 <= alarm - start <= 62


async def alarm_long_ago(hass, home, *groups, good=3 * 3600, **options):
    """A has an alarm for a minute, and is good since then."""
    await set_up(hass, home, simple("A", critical=50), *groups, **options)
    hass.states.async_set("sensor.a", "80")
    await home.wait(60)
    hass.states.async_set("sensor.a", "10")
    await home.wait(good)


@pytest.mark.parametrize("repeat", [0, 10])
@pytest.mark.parametrize("length", [40, 90])
async def test_an_alarm_of_long_ago_is_forgotten(hass, home, show, repeat, length):
    await alarm_long_ago(hass, home, simple("B"), alert_cooldown=repeat)
    start = home.clock.now()
    hass.states.async_set("sensor.a", "80")
    await home.wait(length)
    hass.states.async_set("sensor.a", "10")
    await home.wait(200)
    (alarm,) = [at for at, _, name in show.visits(start) if name == "A!"]
    assert alarm - start <= 1


@pytest.mark.parametrize(("good", "wait"), [(599, 60), (601, 0)])
async def test_good_for_ten_minutes_across_a_reload(hass, home, show, good, wait):
    await alarm_long_ago(hass, home, simple("B"), good=300, alert_cooldown=0)
    good_from = home.clock.now() - 300
    loading = hass.async_create_task(
        hass.config_entries.async_reload(home.entry.entry_id)
    )
    while not loading.done():
        await home.clock.advance(1)
    await home.wait(good_from + good - home.clock.now())
    start = home.clock.now()
    hass.states.async_set("sensor.a", "80")
    await home.wait(100)
    (alarm,) = [at for at, _, name in show.visits(start) if name == "A!"]
    assert alarm - start == pytest.approx(wait, abs=1)


async def test_a_sensor_that_is_away_is_not_good(hass, home, show):
    await alarm_long_ago(hass, home, simple("B"), good=300, alert_cooldown=0)
    hass.states.async_set("sensor.a", "unavailable")
    await home.wait(3600)
    start = home.clock.now()
    hass.states.async_set("sensor.a", "80")
    await home.wait(100)
    (alarm,) = [at for at, _, name in show.visits(start) if name == "A!"]
    assert alarm - start == pytest.approx(60, abs=1)


async def test_a_short_alarm_right_after_another_page(hass, home, show):
    await alarm_long_ago(hass, home, simple("Oven", critical=50), simple("B"))
    hass.states.async_set("sensor.oven", "80")
    await home.wait(65)
    start = home.clock.now()
    hass.states.async_set("sensor.a", "80")
    await home.wait(45)
    hass.states.async_set("sensor.a", "10")
    await home.wait(100)
    assert show.seconds("A!", start) == [pytest.approx(45, abs=1)]


@pytest.mark.parametrize("length", [120, 600])
async def test_an_alarm_during_a_critical_message(hass, home, show, length):
    await alarm_long_ago(hass, home, simple("B"))
    start = home.clock.now()
    await act(
        hass, "show_message", title="Print failed", severity="critical", duration=length
    )
    await home.wait(5)
    hass.states.async_set("sensor.a", "80")
    await home.wait(length + 100)
    alarm = next(at for at, _, name in show.visits(start) if name == "A!")
    assert alarm - start == pytest.approx(60, abs=1)
    assert sum(show.seconds("Print failed", start)) == pytest.approx(length, abs=2)


async def test_critical_ignores_the_condition_until_it_is_closed(hass, home, show):
    hass.states.async_set("input_boolean.film", "on")
    only_if = [
        {"condition": "state", "entity_id": "input_boolean.film", "state": "off"}
    ]
    await set_up(hass, home, simple("A", critical=50, only_if=only_if), simple("B"))
    await home.wait(60)
    assert show.names() == ["B"]
    start = home.clock.now()
    await home.state("sensor.a", 80)
    await home.wait(100)
    assert {"A!", "A"} <= set(show.names(start))
    await home.wait(520)
    assert show.names()[-1] == "A!"
    await act(hass, "next_page")
    start = home.clock.now() + 2
    await home.wait(1300)
    assert set(show.names(start)) == {"B"}, "closed, so the condition counts again"


async def test_two_alerts_come_one_after_the_other(hass, home, show):
    await set_up(
        hass, home, simple("A", critical=50), simple("B", critical=50), simple("C")
    )
    start = home.clock.now()
    hass.states.async_set("sensor.b", "80")
    await home.wait(3)
    hass.states.async_set("sensor.a", "80")
    await home.wait(140)
    visits = [name for name in show.names(start) if name.endswith("!")]
    assert visits == ["B!", "A!"]
    assert show.seconds("B!") == [60]
    assert show.seconds("A!") == [60]


async def test_a_sensor_on_two_pages_takes_over_once(hass, home, show):
    hass.states.async_set("sensor.a", "10")
    await set_up(
        hass,
        home,
        sensor("sensor.a", key="A", critical=50),
        page("One", "sensors", sensors=["A"]),
        page("Two", "sensors", sensors=["A"]),
    )
    await home.state("sensor.a", 80)
    await home.wait(300)
    assert [name for name in show.names() if name.endswith("!")] == ["One!"]


async def test_a_critical_message_goes_before_events(hass, home, show):
    await set_up(hass, home, simple("A"))
    await act(hass, "show_message", title="Bins", duration=20)
    await home.wait(5)
    await act(hass, "show_message", title="Leak", duration=40, severity="critical")
    await home.wait(70)
    assert show.names() == ["A", "Bins", "Leak", "Bins", "A"]
    assert show.seconds("Leak") == [40]
    assert sum(show.seconds("Bins")) == 20


@pytest.mark.parametrize(
    ("pages", "seconds", "repeat"),
    [(1, 60, 10), (4, 60, 10), (2, 60, 1), (3, 60, 0), (2, 300, 10), (3, 120, 2)],
)
async def test_others_get_at_least_half_of_the_time(
    hass, home, show, pages, seconds, repeat
):
    names = [f"R{number}" for number in range(pages)]
    await set_up(
        hass, home, *(simple(name, critical=50) for name in names), simple("B"),
        alert_seconds=seconds, alert_cooldown=repeat,
    )  # fmt: skip
    start = home.clock.now()
    for name in names:
        hass.states.async_set(f"sensor.{name.lower()}", "80")
    await home.wait(5)
    await act(hass, "show_message", title="Bins", duration=10)
    await home.wait(6 * pages * seconds + 600)
    took = sum(sum(show.seconds(f"{name}!", start)) for name in names)
    length = home.clock.now() - start
    assert took <= length / 2 + pages * seconds
    assert all(show.seconds(f"{name}!", start)[0] == seconds for name in names)
    assert show.seconds("Bins") == [10]
    assert sum(show.seconds("B", start)) > 0.05 * length


@pytest.mark.parametrize("pages", [1, 3])
@pytest.mark.parametrize("away", ["dark", "offline"])
async def test_after_the_dark_every_red_value_is_new(hass, home, show, pages, away):
    names = [f"R{number}" for number in range(pages)]
    await set_up(hass, home, *(simple(n, critical=50) for n in names), simple("B"))
    for name in names:
        hass.states.async_set(f"sensor.{name.lower()}", "80")
    await home.wait(60 * pages - 5)
    worker = home.entry.runtime_data.controller
    if away == "dark":
        await worker.async_set_screen(False)
    home.panel.offline = away == "offline"
    await home.wait(8 * 3600)
    home.panel.offline = False
    if away == "dark":
        await worker.async_set_screen(True)
    count, start = len(home.panel.uploads), home.clock.now()
    await home.wait(60 * pages + 40)
    back = home.panel.uploads[count].at
    assert back - start <= 26
    alerts = [visit for visit in show.visits(back) if visit[2].endswith("!")]
    assert [name for _, _, name in alerts] == [f"{name}!" for name in names]
    assert show.name(home.painter.pages[home.panel.uploads[count].frames[0]]) == "R0!"
    assert all(b[0] == a[1] for a, b in pairwise(alerts)), "one after another"


@pytest.mark.parametrize("seconds", [15, 60, 600])
@pytest.mark.parametrize("how", ["over", "closed", "in front"])
async def test_a_message_that_gets_worse_comes_at_once(hass, home, show, seconds, how):
    await set_up(hass, home, simple("A"), simple("B"))
    for _ in range(2):  # the second one is a repeat already
        await act(hass, "show_message", title="Door", duration=seconds)
        await home.wait(seconds + 1 if how == "over" else seconds - 5)
        if how == "closed":
            await act(hass, "next_page")
    await act(
        hass, "show_message", title="door", text="!", duration=20, severity="critical"
    )
    await home.wait(2)
    assert home.page.text == "!"


@pytest.mark.parametrize("others", [0, 2])
async def test_a_second_value_on_a_page_comes_at_once(hass, home, show, others):
    names = [f"R{number}" for number in range(others)]
    await set_up(
        hass,
        home,
        sensor("sensor.x", key="X", critical=50),
        sensor("sensor.y", key="Y", critical=50),
        page("Both", "sensors", sensors=["X", "Y"]),
        *(simple(name, critical=50) for name in names),
        simple("B"),
    )
    for name in ["x", *map(str.lower, names)]:
        hass.states.async_set(f"sensor.{name}", "80")
    await home.wait(60 * (others + 1) + 5)
    assert not show.names()[-1].endswith("!")
    start = home.clock.now()
    hass.states.async_set("sensor.y", "80")
    await home.wait(1)
    assert show.names()[-1] == "Both!"
    await home.wait(70)
    assert show.seconds("Both!", start) == [60]


@pytest.mark.parametrize(
    ("on", "off", "repeat", "most"),
    [
        (2, 8, 10, 0.02),
        (2, 8, 0, 0.02),
        (30, 30, 10, 0.08),
        (30, 30, 1, 0.52),
        (55, 5, 10, 0.12),
        (61, 1, 10, 0.55),
    ],
)
async def test_a_flapping_sensor_does_not_own_the_panel(
    hass, home, show, on, off, repeat, most
):
    await set_up(
        hass, home, simple("A", critical=50), simple("B"), alert_cooldown=repeat
    )
    start = home.clock.now()
    while home.clock.now() < start + 3600:
        hass.states.async_set("sensor.a", "80")
        await home.wait(on)
        hass.states.async_set("sensor.a", "10")
        await home.wait(off)
    assert sum(show.seconds("A!", start)) <= most * (home.clock.now() - start)


@pytest.mark.parametrize("after", [1, 3, 8, 30, 58, 62, 300])
async def test_loading_again_neither_loses_nor_repeats_an_alarm(
    hass, home, show, after
):
    await set_up(hass, home, simple("A", critical=50), simple("B"))
    start = home.clock.now()
    hass.states.async_set("sensor.a", "80")
    await home.wait(after)
    loading = hass.async_create_task(
        hass.config_entries.async_reload(home.entry.entry_id)
    )
    while not loading.done():
        await home.clock.advance(1)
    await home.wait(start + 900 - home.clock.now())
    alerts = [at - start for at, _, name in show.visits(start) if name == "A!"]
    assert sum(show.seconds("A!", start)) == pytest.approx(120, abs=6)
    assert alerts[0] == 0
    assert alerts[-1] == pytest.approx(600, abs=6)
    assert len(alerts) == 2, "one takeover, and its repeat"


@pytest.mark.parametrize(("every", "gone"), [(60, 12), (120, 15), (300, 30)])
async def test_bad_wifi_brings_no_more_alarms(hass, home, show, every, gone):
    await set_up(hass, home, simple("A", critical=50), simple("B"))
    start = home.clock.now()
    hass.states.async_set("sensor.a", "80")
    while home.clock.now() < start + 3600:
        await home.wait(every - gone)
        home.panel.offline = True
        await home.wait(gone)
        home.panel.offline = False
    assert sum(show.seconds("A!", start)) <= 6 * 60 + 30


async def test_a_panel_with_nothing_to_show_is_not_away(hass, home, show):
    await set_up(hass, home, simple("A", critical=50, how_often="events"))
    hass.states.async_set("sensor.a", "80")
    await home.wait(70)
    hass.states.async_set("sensor.a", "10")
    worker = home.entry.runtime_data.controller
    await worker.async_set_screen(False)
    await home.wait(30)
    await worker.async_set_screen(True)
    await home.wait(200)
    count = len(home.panel.uploads)
    hass.states.async_set("sensor.a", "80")
    await home.wait(50)
    assert len(home.panel.uploads) == count, "it has to be red for a minute"
    await home.wait(20)
    assert len(home.panel.uploads) > count


async def test_a_short_critical_message_is_shown_once(hass, home, show):
    await set_up(hass, home, simple("A"))
    await act(hass, "show_message", title="Leak", duration=2, severity="critical")
    await home.wait(120)
    assert show.seconds("Leak") == [2]


async def test_the_messages_of_one_title_get_worse(hass, home, show):
    """The short one took the place of the long one, and must not hold it."""
    await set_up(hass, home, simple("A"))
    await act(hass, "show_message", title="Door", duration=600)
    await home.wait(30)
    await act(hass, "show_message", title="Door", duration=15)
    await home.wait(1)
    await act(hass, "show_message", title="Door", text="!", severity="critical")
    await home.wait(1)
    assert home.page.text == "!"


@pytest.mark.parametrize("severity", ["info", "critical"])
async def test_a_message_that_repeats_itself_does_not_own_the_panel(
    hass, home, show, severity
):
    """A counter, written again every ten seconds."""
    await set_up(hass, home, simple("A", critical=50), simple("B"))
    start = home.clock.now()
    for number in range(60):
        await act(
            hass, "show_message", title="Power", text=str(number), duration=15,
            severity=severity,
        )  # fmt: skip
        if number == 3:
            hass.states.async_set("sensor.a", "80")
        await home.wait(4)
        if number == 1:
            assert home.page.text == "1", "the newest text"
        await home.wait(6)
    length = home.clock.now() - start
    assert 0.3 * length < sum(show.seconds("Power", start)) <= length / 2 + 15
    assert show.seconds("A!", start) == [60]
    assert sum(show.seconds("B", start)) > 0.1 * length


async def test_a_usage_limit_is_never_critical(hass, home, show):
    session = usage_entity(hass, "session_usage_percent", state="80")
    await set_up(hass, home, simple("A"))
    start = home.clock.now()
    await home.state(session, 99)
    await home.wait(1800)
    assert show.names(start).count("Claude!") == 1
    assert show.seconds("Claude!") == [8]


# Events


async def test_amber_at_most_once_in_ten_minutes(hass, home, show):
    await set_up(hass, home, simple("A", warn=50, critical=90), simple("B"))
    start = home.clock.now()
    for _ in range(20):
        for value in (60, 40):
            await home.state("sensor.a", value)
            await home.wait(24)
    assert show.names(start).count("A!") == 2, "in twenty minutes"


async def test_amber_that_is_gone_is_not_shown(hass, home, show):
    await set_up(hass, home, simple("A", warn=50), simple("B"))
    await act(hass, "show_message", title="Bins", duration=20)
    await home.wait(2)
    await home.state("sensor.a", 60)
    await home.state("sensor.a", 10)
    await home.wait(60)
    assert "A!" not in show.names()


async def test_amber_after_a_restart_is_no_news(hass, home, show):
    hass.states.async_set("sensor.a", "unavailable")
    await set_up(hass, home, simple("A", warn=50), simple("B"))
    await home.state("sensor.a", 60)
    await home.wait(60)
    assert "A!" not in show.names()


async def test_events_of_a_hidden_page_are_not_shown(hass, home, show):
    hass.states.async_set("input_boolean.film", "on")
    session = usage_entity(hass, "session_usage_percent", state="40")
    hidden = [{"condition": "state", "entity_id": "input_boolean.film", "state": "off"}]
    await set_up(
        hass,
        home,
        page(
            "Plan",
            "usage",
            only_if=hidden,
            meters=[{"entity_id": session, "label": "x"}],
        ),
        simple("A", warn=50, only_if=hidden),
        simple("B"),
        claude_enabled=False,
    )
    await home.state("sensor.a", 60)
    await home.state(session, 80)
    await home.wait(60)
    assert show.names() == ["B"]


async def test_the_rotation_goes_on_between_many_messages(hass, home, show):
    await set_up(hass, home, simple("A"), simple("B"), simple("C"))
    for number in range(20):
        await act(hass, "show_message", title=f"m{number}", duration=10)
        await home.wait(15)
    names = [name for name in show.names() if name in "ABC"]
    turns = [name for name, after in pairwise([*names, ""]) if name != after]
    assert set(turns) == {"A", "B", "C"}
    order = "ABC"
    assert all(order[(order.index(a) + 1) % 3] == b for a, b in pairwise(turns))


async def test_a_page_goes_on_where_it_was(hass, home, show):
    await set_up(hass, home, simple("A", dwell=20), simple("B", dwell=20))
    await home.wait(4)
    await act(hass, "show_message", title="Bins", duration=10)
    await home.wait(60)
    assert show.names()[:4] == ["A", "Bins", "A", "B"]
    assert sum(show.seconds("A")[:2]) == 20


# Rain


async def test_rain_comes_in_front_an_hour_before(hass, home, show):
    await hass.config.async_set_time_zone("UTC")
    weather = Weather()
    weather.hours = day(9, [0, 0, 0, 2, 0, 2] + [0] * 40)
    await put(hass, weather)
    await set_up(hass, home, rain(how_often="events"), simple("A"), page_seconds=10)
    await home.wait(7000)
    assert show.names() == ["A"], "it is near, but nothing happens yet"
    start = home.clock.now()
    await home.wait(300)
    assert show.names(start) == ["A", "Rain", "A"]
    start = home.clock.now()
    await home.wait(5 * 3600)
    assert show.names(start) == ["A"], "the second shower is no news so soon"


async def test_rain_is_near_within_three_hours(hass, home, show):
    await hass.config.async_set_time_zone("UTC")
    weather = Weather()
    weather.hours = day(9, [0, 0, 0, 0, 2] + [0] * 40)
    await put(hass, weather)
    found = page("Rain", "rain", entity_id="weather.example_town")
    await set_up(hass, home, found, simple("A"))
    await home.wait(3500)
    assert show.names() == ["A"]
    await home.wait(200)
    assert "Rain" in show.names()


# Aircraft


async def test_the_radar_shows_an_aircraft_coming(hass, home, show):
    sky = Sky(hass, home)
    await set_up(hass, home, flights(sky, how_often="events"), simple("A"))
    sky.planes = [Plane("ZZ1", -12, 0, 90)]
    start = home.clock.now()
    await sky.fly(200)
    assert show.names(start) == ["A", "Radar", "Overhead", "A"]
    assert 25 <= show.seconds("Radar")[0] <= 31


async def test_an_aircraft_that_turns_away_takes_the_radar_with_it(hass, home, show):
    sky = Sky(hass, home)
    await set_up(hass, home, flights(sky, how_often="events"), simple("A"))
    plane = Plane("ZZ1", -8, 0, 90)
    sky.planes = [plane]
    while show.names()[-1] != "Radar":
        await sky.fly(1, every=1)
        assert home.clock.now() < 1100
    plane.east, plane.north = plane.at(sky.now)
    plane.heading = 0
    plane.north -= plane.knots * KNOT * sky.now
    sky.update()
    await home.wait(1)
    assert show.names()[-1] == "A", "at once"
    await sky.fly(200)
    assert show.names().count("Radar") == 1
    assert "Overhead" not in show.names()


async def test_after_a_radar_the_next_one_waits_but_not_the_aircraft(hass, home, show):
    """One turned away. A minute later another one flies over."""
    sky = Sky(hass, home)
    await set_up(hass, home, flights(sky, how_often="events"), simple("A"))
    speed = 250 * KNOT
    sky.planes = [Plane("ZZ1", -5, 0, 90)]
    while show.names()[-1] != "Radar":
        await sky.fly(1, every=1)
        assert home.clock.now() < 1100
    sky.planes = [Plane("ZZ2", -speed * (sky.now + 60), 0, 90)]
    sky.update()
    await sky.fly(120)
    assert show.names() == ["A", "Radar", "A", "Overhead", "A"]


async def until_name(sky, show, name, limit=100):
    for _ in range(limit):
        if show.names()[-1:] == [name]:
            return
        await sky.fly(1, every=1)
    raise AssertionError(f"{name} never came")


@pytest.mark.parametrize("what", ["alert", "message", "usage"])
async def test_the_radar_gives_way_and_only_the_aircraft_follows(
    hass, home, show, what
):
    sky = Sky(hass, home)
    session = usage_entity(hass, "session_usage_percent", state="40")
    await set_up(
        hass, home, flights(sky, how_often="events"), simple("A", critical=50),
        alert_seconds=10,
    )  # fmt: skip
    sky.planes = [Plane("ZZ1", -8, 0, 90)]
    await until_name(sky, show, "Radar")
    start = home.clock.now()
    if what == "alert":
        hass.states.async_set("sensor.a", "80")
    elif what == "usage":
        hass.states.async_set(session, "80")
    else:
        await act(hass, "show_message", title="Bins", duration=5)
    await sky.fly(100)
    names = show.names(start + 1)
    assert names[0] == {"alert": "A!", "message": "Bins", "usage": "Claude!"}[what]
    assert "Radar" not in names
    assert names.count("Overhead") == 1, "there is nothing in front when it is there"


@pytest.mark.parametrize(("seconds", "back"), [(5, True), (40, False)])
async def test_an_aircraft_comes_back_if_it_is_still_overhead(
    hass, home, show, seconds, back
):
    sky = Sky(hass, home)
    await set_up(hass, home, flights(sky, how_often="events"), simple("A"))
    sky.planes = [Plane("ZZ1", -8, 0, 90, knots=130)]
    await until_name(sky, show, "Overhead", 200)
    start = home.clock.now()
    await home.wait(1)
    await act(hass, "show_message", title="Bins", duration=seconds)
    await sky.fly(100)
    names = show.names(start)
    assert names[:3] == ["Overhead", "Bins", "Overhead" if back else "A"]
    assert names.count("Overhead") == 1 + back
    assert all(length >= 3 for length in show.seconds("Overhead", start)[1:])


async def test_an_old_flights_page_keeps_the_radar_in_its_turns(hass, home, show):
    sky = Sky(hass, home)
    sky.planes = [Plane("ZZ1", -20, 30, 90, knots=0)]
    sky.update()
    await set_up(hass, home, flights(sky), simple("A"))
    await sky.fly(40)
    assert show.names()[:3] == ["Radar", "A", "Radar"]


# Jobs


async def run_job(hass, home, *more, **settings):
    hass.states.async_set("sensor.printer", "running")
    await set_up(hass, home, page("Printer", "job", **PRINTER, **settings), *more)


def ends(show, since):
    """Return when the end of the job was in front: it comes with a burst."""
    painter = show.home.painter
    found = [
        upload.at
        for upload in show.home.panel.uploads
        if upload.at >= since
        and painter.pages[upload.frames[0]].title == "Printer"
        and upload.frames[0] not in painter.stills
    ]
    return [
        at for at, before in zip(found, [0, *found], strict=False) if at - before > 5
    ]


async def test_a_finished_job_after_the_night(hass, home, show):
    await run_job(hass, home, simple("A"))
    await home.wait(1200)
    light = {"entity_id": "light.panel_screen"}
    await hass.services.async_call("light", "turn_off", light, blocking=True)
    await home.state("sensor.printer", "idle")
    await home.wait(6 * 3600)
    start = home.clock.now()
    await hass.services.async_call("light", "turn_on", light, blocking=True)
    await home.wait(590)
    (shown,) = ends(show, start)
    assert shown - start < 2
    assert show.names(start).count("Printer") > 20
    await home.wait(30)
    start = home.clock.now()
    await home.wait(60)
    assert show.names(start) == ["A"]


async def test_a_job_that_ended_half_a_day_ago_is_forgotten(hass, home, show):
    await run_job(hass, home, simple("A"))
    home.panel.offline = True
    await home.state("sensor.printer", "idle")
    await home.wait(12 * 3600 + 60)
    home.panel.offline = False
    await home.wait(30)
    assert show.names()[-1] == "A"
    start = home.clock.now()
    await home.wait(120)
    assert show.names(start) == ["A"]


async def test_the_end_of_a_job_waits_for_an_alert(hass, home, show):
    await run_job(hass, home, simple("A", critical=50))
    await home.state("sensor.a", 80)
    start = home.clock.now()
    await home.state("sensor.printer", "failed")
    await home.wait(90)
    (shown,) = ends(show, start)
    assert 50 <= shown - start <= 58
    assert show.seconds("A!") == [60]


async def test_the_end_of_a_job_is_shown_once_across_a_reload(hass, home, show):
    await run_job(hass, home, simple("A"), how_often="events")
    await home.state("sensor.printer", "idle")
    await home.wait(20)
    assert len(ends(show, 0)) == 1
    start = home.clock.now()
    hass.config_entries.async_update_entry(home.entry, options={"show_clock": False})
    await hass.async_block_till_done()
    await home.wait(60)
    assert ends(show, start) == []
    assert "Printer" in show.names(start), "it still has its normal turns"
    await home.wait(600)
    start = home.clock.now()
    await home.wait(60)
    assert show.names(start) == ["A"]


@pytest.mark.parametrize("seen", [True, False])
async def test_a_finished_job_survives_a_restart(hass, hass_storage, home, show, seen):
    from custom_components.pixoo_claude import _MEMORIES

    await run_job(hass, home, simple("A"))
    if seen:
        await home.state("sensor.printer", "idle")
        await home.wait(20)
    await hass.config_entries.async_unload(home.entry.entry_id)
    (stored,) = [hass_storage[key] for key in hass_storage if "pixoo" in key]
    assert "sensor.printer" not in json.dumps(stored)
    # Home Assistant stops. Whatever was only in memory is gone.
    hass.data[_MEMORIES].clear()
    hass.states.async_set("sensor.printer", "idle")
    await home.wait(60)
    start = home.clock.now()
    assert await hass.config_entries.async_setup(home.entry.entry_id)
    await hass.async_block_till_done()
    await home.wait(60)
    assert len(ends(show, start)) == (0 if seen else 1)
    assert "Printer" in show.names(start + 20)
    await home.wait(700)
    start = home.clock.now()
    await home.wait(60)
    assert show.names(start) == ["A"]


def job(**changes):
    return {"running": False, "ended": None, "seconds_shown": 0, "was_shown": False,
            "outcome": "idle", **changes}  # fmt: skip


@pytest.mark.parametrize(
    "saved",
    [
        {"P": job(ended="2026-12-01T08:59:00")},  # without a zone
        {"P": job(ended="soon")},
        {"P": job(ended="9999-12-31T23:59:59+00:00", seconds_shown=["x"])},
        {"P": job(ended="0001-01-01T00:00:00")},
        {"P": [1]},
        [1, 2],
        "x",
        None,
    ],
)
async def test_a_damaged_file_of_jobs_stops_nothing(
    hass, hass_storage, home, show, saved
):
    hass.states.async_set("sensor.printer", "idle")
    hass.states.async_set("sensor.a", "1")
    printer = {**page("Printer", "job", **PRINTER), "subentry_id": "P"}
    hass_storage["pixoo_claude.E.jobs"] = {
        "version": 1, "minor_version": 1, "key": "pixoo_claude.E.jobs", "data": saved,
    }  # fmt: skip
    with patch.object(MockConfigEntry, "__init__", with_id(MockConfigEntry, "E")):
        await home.set_up(printer, *simple("A"))
    await home.wait(20)
    assert "A" in show.names()


def with_id(kind, entry_id):
    original = kind.__init__

    def init(self, **data):
        original(self, **{**data, "entry_id": entry_id})

    return init


async def test_the_file_of_a_removed_panel_is_deleted(hass, hass_storage, home):
    await run_job(hass, home)
    assert any("pixoo" in key for key in hass_storage)
    await hass.config_entries.async_remove(home.entry.entry_id)
    assert not any("pixoo" in key for key in hass_storage)


# Actions


async def test_next_page_closes_an_alert_until_the_value_was_good(hass, home, show):
    await set_up(hass, home, simple("A", critical=50), simple("B"))
    hass.states.async_set("sensor.a", "80")
    await home.wait(3)
    await act(hass, "next_page")
    await home.wait(1)
    assert show.names()[-1] == "A!", "too soon, that was by accident"
    await home.wait(3)
    await act(hass, "next_page")
    start = home.clock.now() + 1
    await home.wait(1500)
    assert "A!" not in show.names(start)
    assert "A" in show.names(start), "still in red, in its normal turn"
    await home.state("sensor.a", 10)
    await home.wait(10)
    await home.state("sensor.a", 80)
    await home.wait(70)
    assert show.names()[-1] == "A!" or "A!" in show.names(start)


async def test_next_page_closes_what_is_in_front(hass, home, show):
    await set_up(hass, home, simple("A", dwell=60), simple("B", dwell=60))
    await act(hass, "show_message", title="Bins", duration=60)
    await home.wait(2)
    await act(hass, "next_page")
    await home.wait(2)
    assert show.names() == ["A", "Bins", "A"]
    await act(hass, "show_page", page="B", duration=300)
    await home.wait(4)
    await act(hass, "next_page")
    await home.wait(4)
    await act(hass, "next_page")
    await home.wait(4)
    assert show.names()[3:] == ["B", "A", "B"]


async def test_show_page_takes_the_place_of_the_rotation(hass, home, show):
    sky = Sky(hass, home)
    await set_up(
        hass,
        home,
        flights(sky, how_often="events"),
        simple("A", critical=50),
        simple("B"),
        simple("C"),
        alert_seconds=10,
    )
    await act(hass, "show_page", page="C", duration=120)
    start = home.clock.now()
    await home.wait(10)
    await act(hass, "show_message", title="Bins", duration=10)
    await home.wait(20)
    await home.state("sensor.a", 80)
    await home.wait(20)
    sky.planes = [Plane("ZZ1", -5 - 0.129 * sky.now, 0, 90)]
    await sky.fly(150)
    names = show.names(start + 1)
    assert names[:7] == ["C", "Bins", "C", "A!", "C", "Radar", "Overhead"]
    assert abs(sum(show.seconds("C", start)[:4]) - 120) <= 2, "only its own time counts"
    assert names[7] == "C"
    assert names[8] == "A", "the rotation goes on where it was"


async def test_what_happened_while_the_panel_was_off(hass, home, show):
    session = usage_entity(hass, "session_usage_percent", state="40")
    await set_up(
        hass, home, simple("A", warn=50, critical=90), simple("B", critical=50)
    )
    home.panel.offline = True
    await home.wait(200)
    await act(hass, "show_message", title="Bins", duration=600)
    await home.state("sensor.a", 60)
    await home.state(session, 80)
    await home.state("sensor.b", 80)
    await home.wait(300)
    home.panel.offline = False
    start = home.clock.now()
    await home.wait(200)
    fronts = [name for name in show.names(start) if name not in ("A", "B", "Claude")]
    assert fronts == ["B!"], "only what is still critical"


async def test_a_message_survives_a_short_outage(hass, home, show):
    await set_up(hass, home, simple("A"))
    home.panel.offline = True
    await home.wait(20)
    await act(hass, "show_message", title="Bins", duration=10)
    await home.wait(20)
    home.panel.offline = False
    await home.wait(60)
    assert show.seconds("Bins") == [10]


# Seeing why


async def page_sensor(hass, home):
    er.async_get(hass).async_update_entity("sensor.panel_page", disabled_by=None)
    await hass.config_entries.async_reload(home.entry.entry_id)
    await hass.async_block_till_done()
    await home.wait(2)


async def test_the_page_sensor_says_what_and_why(hass, home, show, gallery):
    gallery.add(1, 2)
    await set_up(hass, home, album(), simple("A", critical=50), page_seconds=10)
    entry = er.async_get(hass).async_get("sensor.panel_page")
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get("sensor.panel_page") is None
    unloading = hass.async_create_task(page_sensor(hass, home))
    while not unloading.done():
        await home.clock.advance(1)
    seen = set()
    for _ in range(30):
        await watch(home, 1)
        state = hass.states.get("sensor.panel_page")
        seen.add((state.state, state.attributes["reason"]))
    assert seen == {("Photos", "turn"), ("A", "turn")}
    await home.state("sensor.a", 80)
    state = hass.states.get("sensor.panel_page")
    assert (state.state, state.attributes["reason"]) == ("A", "critical")
    await act(hass, "show_message", title="Anna is here", severity="critical")
    await home.wait(65)
    state = hass.states.get("sensor.panel_page")
    assert (state.state, state.attributes["reason"]) == ("Message", "message")
    light = {"entity_id": "light.panel_screen"}
    await hass.services.async_call("light", "turn_off", light, blocking=True)
    await home.wait(1)
    state = hass.states.get("sensor.panel_page")
    assert (state.state, state.attributes["reason"]) == ("unknown", None)


async def test_diagnostics_say_why(hass, home, show):
    hass.states.async_set("sensor.printer", "idle")
    hass.states.async_set("input_boolean.film", "on")
    film = {"condition": "state", "entity_id": "input_boolean.film", "state": "off"}
    await set_up(
        hass,
        home,
        simple("A"),
        simple("B"),
        simple("Rare", how_often="minutes", every_minutes=60),
        simple("Quiet", how_often="events"),
        simple("Hidden", only_if=[film]),
        simple("Lost", only_if=[{**film, "entity_id": "input_boolean.gone"}]),
        page("Printer", "job", **PRINTER),
    )
    await home.wait(12)
    result = await async_get_config_entry_diagnostics(hass, home.entry)
    assert [item["why"] for item in result["pages"]] == [
        "shown: turn",
        "waits: has its turns",
        "waits: shown every some minutes",
        "waits: only shown when something happens",
        "hidden: the condition is not met",
        "hidden: the condition has a fault",
        "hidden: nothing to show",
    ]


# Faults


@pytest.mark.parametrize(
    ("owner", "method"),
    [
        (JobSource, "observe"),
        (JobSource, "page"),
        (SensorSource, "observe"),
        (SensorSource, "is_critical"),
        (SensorSource, "reading"),
    ],
)
async def test_one_fault_stops_nothing_else(
    hass, home, show, monkeypatch, owner, method
):
    good: Callable = getattr(owner, method)

    def broken(self, *args):
        if owner is SensorSource and self.config.entity_id != "sensor.bad":
            return good(self, *args)
        raise RuntimeError("not today")

    monkeypatch.setattr(owner, method, broken)
    hass.states.async_set("sensor.printer", "running")
    await set_up(
        hass,
        home,
        simple("Bad", critical=5),
        page("Printer", "job", **PRINTER),
        simple("A"),
        simple("B", critical=50),
    )
    await home.wait(200)
    assert {"A", "B"} <= set(show.names())
    await home.state("sensor.b", 80)
    await home.wait(70)
    assert "B!" in show.names()
    await act(hass, "show_message", title="Bins", duration=5)
    await home.wait(70)
    assert "Bins" in show.names()


# Everything at once

ALARM = 3
LEVELS = {
    "message": Level.EVENT,
    "amber": Level.EVENT,
    "usage": Level.EVENT,
    "finished": Level.EVENT,
    "radar": Level.AIRCRAFT,
    "overhead": Level.AIRCRAFT,
    "show_page": Level.ASKED,
}
"""Alarms cover all of them. Everything else is the rotation."""


@dataclass
class Visit:
    """Something that was on the panel, and what waited for it at that moment."""

    at: float
    name: str
    reason: str
    event: str
    level: int
    waiting: int
    repeat: bool
    seconds: float = 0.0


async def half_an_hour(hass, home, chance, seconds, repeat):
    """Let everything happen at random. Return (visits, messages, presses, alarms)."""
    sky = Sky(hass, home)
    session = usage_entity(hass, "session_usage_percent", state="10")
    hass.states.async_set("sensor.printer", "idle")

    def often(*more):
        return chance.choice(["round", "round", *more])

    await set_up(
        hass,
        home,
        flights(sky, how_often="events"),
        page("Printer", "job", how_often=often("main"), dwell=12, **PRINTER),
        simple("A", critical=90, warn=50, how_often=often("minutes"), every_minutes=5),
        simple("B", critical=90, dwell=4),
        simple("C", critical=90, how_often=often("main")),
        simple("D", dwell=20),
        alert_seconds=seconds,
        alert_cooldown=repeat,
    )
    director = home.entry.runtime_data.director
    visits, original = [], director.shown

    def shown(slot, now):
        name = slot.page.title if slot.reason == "message" else slot.name
        level = LEVELS.get(slot.reason, -1)
        if slot.event.startswith("alarm"):
            level = ALARM
        alarm = director._alarms.front
        ready = [item.level for item in director._line._ready(now)]
        waiting = ALARM if alarm else max(ready, default=-1)
        repeat = level == ALARM and not alarm.new
        visits.append(Visit(now, name, slot.reason, slot.event, level, waiting, repeat))
        original(slot, now)

    director.shown = shown
    messages, presses, alarms, red = {}, [], [], {}

    def set_value(name, value):
        """Change a sensor, and note from when until when it is critical."""
        hass.states.async_set(f"sensor.{name.lower()}", value)
        if value == "95":
            red.setdefault(name, home.clock.now())
        elif name in red:
            alarms.append((name, red.pop(name), home.clock.now()))

    happenings = ["a", "b", "c", "message", "message", "leak", "usage", "job", "plane"]
    happenings += ["again", "again", "again leak"]
    end = home.clock.now() + 1800
    while home.clock.now() < end:
        now = home.clock.now()
        title = f"{len(messages)}"
        match chance.choice([*["quiet"] * 6, *happenings, "page", "next"]):
            case "a":
                set_value("A", chance.choice(["10", "60", "95"]))
            case "b" | "c" as name:
                set_value(name.upper(), chance.choice(["10", "95"]))
            case "again" | "again leak" as title:
                critical = "critical" if "leak" in title else "info"
                await act(
                    hass, "show_message", title=title, text=str(now), duration=20,
                    severity=critical,
                )  # fmt: skip
            case "message":
                messages[title] = now, chance.choice([5, 15, 45])
                await act(
                    hass, "show_message", title=title, duration=messages[title][1]
                )
            case "leak":
                title = f"leak {title}"
                messages[title] = now, 15
                await act(
                    hass, "show_message", title=title, duration=15, severity="critical"
                )
            case "usage":
                hass.states.async_set(session, str(chance.randint(1, 100)))
            case "job":
                state = chance.choice(["running", "idle", "failed"])
                hass.states.async_set("sensor.printer", state)
            case "plane":
                far = chance.uniform(5, 12) + 250 * KNOT * sky.now
                sky.planes = [Plane(f"P{now}", -far, chance.choice([0, 0.9]), 90)]
            case "page":
                await act(hass, "show_page", page=chance.choice("ABCD"), duration=30)
            case "next":
                presses.append(now)
                await act(hass, "next_page")
        await sky.fly(chance.choice([1, 3, 10, 30]))
    for name in "ABC":
        set_value(name, "10")
    await sky.fly(400)
    for visit, after in pairwise(visits):
        visit.seconds = after.at - visit.at
    return visits[:-1], messages, presses, alarms


@pytest.mark.parametrize("seed", range(10))
async def test_whatever_happens_the_rules_hold(hass, home, seed):
    chance = random.Random(seed)
    # The usual settings, and odd ones.
    seconds, repeat = (60, 10) if seed < 4 else (
        chance.choice([5, 20, 60, 300]), chance.choice([0, 1, 5]))  # fmt: skip
    visits, messages, presses, alarms = await half_an_hour(
        hass, home, chance, seconds, repeat
    )
    shown = {}
    for visit in visits:
        assert visit.level >= visit.waiting, f"{visit} covers something higher"
        shown[visit.name] = shown.get(visit.name, 0) + visit.seconds

    length = visits[-1].at - visits[0].at
    repeats = sum(visit.seconds for visit in visits if visit.repeat)
    assert repeats <= length / 2 + max(seconds, 45), "all repeats together"

    # A new alarm waits only for alarms that are new too.
    for name, start, end in alarms:
        own = [v.at for v in visits if v.name == name and v.reason == "critical"]
        red_until = max(
            (e for n, _, e in alarms if n == name and e <= start), default=0
        )
        if any(at < start for at in own) and start - red_until < 600:
            continue  # it returns, or repeats
        shown_at = min([end, *(at for at in own if at >= start)])
        late = sum(
            max(0, min(shown_at, visit.at + visit.seconds) - max(start, visit.at))
            for visit in visits
            if visit.level != ALARM or visit.repeat
        )
        assert late <= 5, f"{name} turned red at {start}"

    # There is something else before each repeat, and one takeover a minute at most.
    for before, visit in pairwise(visits):
        if visit.repeat and visit.event != before.event:
            assert before.level != ALARM, visit
    for name in "ABC":
        own = {v.event: v.at for v in reversed(visits) if v.name == name
               and v.reason == "critical"}  # fmt: skip
        times = sorted(own.values())
        assert all(b - a >= min(60, seconds) - 1 for a, b in pairwise(times)), name

    for title, (sent, duration) in messages.items():
        if title not in shown:
            # Only when more important or earlier things took all of ten minutes.
            wait = [v for v in visits if sent < v.at < sent + LONGEST_WAIT]
            assert all(visit.level >= Level.EVENT for visit in wait), title
            continue
        first = next(visit.at for visit in visits if visit.name == title)
        assert first >= sent, "in order of arrival, and only once"
        assert shown[title] <= duration + 1
        if not any(press > first for press in presses):
            assert shown[title] >= duration - SHORTEST_PIECE

    events = [v for v in visits if v.reason in ("amber", "usage", "finished")]
    for event in {visit.event for visit in events}:
        parts = [visit for visit in events if visit.event == event]
        assert sum(visit.seconds for visit in parts) <= 12.6, "the time of its page"

    for visit, after in pairwise(visits):
        short = visit.seconds < SHORTEST_PIECE - 0.01
        end = visit.at + visit.seconds
        pressed = any(end - 1.5 <= press <= end + 0.1 for press in presses)
        # A job page has nothing to show any more some time after the end.
        gone = visit.reason == "radar" or (visit.name, visit.event) == ("Printer", "")
        if short and not pressed and not gone:
            covered = after.level > visit.level or (visit.repeat and not after.repeat)
            assert covered or visit.reason == "show_page", visit

    # The round never changes its order: B and D are always there and take turns.
    always = [v for v in visits if v.reason == "turn" and v.name in "BD"]
    for name, parts in groupby(always, key=lambda visit: visit.name):
        assert sum(visit.seconds for visit in parts) <= {"B": 4, "D": 20}[name] + 1
    for name in "BD":
        waited = 0.0
        for visit in visits:
            waited = 0.0 if visit.name == name else waited
            if visit.level == -1 and visit.name != name:
                waited += visit.seconds
            assert waited < 180, f"{name} got no turn, at {visit.at}"
