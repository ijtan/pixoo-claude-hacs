"""What ends up on the panel for a configuration and a set of states."""

from datetime import timedelta

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude.drawing import draw
from custom_components.pixoo_claude.jobs import JobSource
from custom_components.pixoo_claude.pixelkit.model import (
    JobPage,
    Layout,
    SensorPage,
    Severity,
    Style,
    UsagePage,
    WidgetKind,
)
from custom_components.pixoo_claude.sources import SensorSource
from custom_components.pixoo_claude.units import converter
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .conftest import page, sensor
from .fakes import Painter
from .test_v1_bugs import usage_entity


def soon(**delta):
    return (dt_util.utcnow() + timedelta(**delta)).isoformat()


def codex_entity(hass, key, state=None, *, uid=None):
    entry = hass.config_entries.async_get_entry("codex")
    if entry is None:
        entry = MockConfigEntry(
            domain="codex_usage", entry_id="codex", unique_id="account-1"
        )
        entry.add_to_hass(hass)
    entity = er.async_get(hass).async_get_or_create(
        "sensor", "codex_usage", uid or f"account-1_{key}", config_entry=entry
    )
    if state is not None:
        hass.states.async_set(entity.entity_id, state)
    return entity.entity_id


# Sensors


@pytest.mark.parametrize(
    ("state", "attributes", "expected"),
    [
        ("12.5", {"unit_of_measurement": "W"}, {"value": 12.5, "unit": "W"}),
        ("-3", {}, {"value": -3.0}),
        ("45", {"unit_of_measurement": "%"}, {"minimum": 0.0, "maximum": 100.0}),
        ("heating", {}, {"text": "heating", "value": None}),
        ("unknown", {}, {"available": False, "value": None}),
        ("Invalid value", {"state_class": "measurement"}, {"available": False}),
        ("", {}, {"available": False}),
        (
            "2026-12-01T11:30:20+00:00",
            {"device_class": "timestamp"},
            {"remaining_s": 9000.0, "value": None},
        ),
        (
            "2026-12-01T07:00:00+00:00",
            {"device_class": "timestamp"},
            {"remaining_s": 0.0},
        ),
        ("not a time", {"device_class": "timestamp"}, {"text": "not a time"}),
    ],
)
async def test_any_state_becomes_a_reading(hass, home, state, attributes, expected):
    hass.states.async_set("sensor.a", state, attributes)
    hass.states.async_set("sensor.b", "1")
    await home.set_up(sensor("sensor.a"), sensor("sensor.b"))
    reading = home.page.readings[0]
    for key, value in expected.items():
        assert getattr(reading, key) == value, key


async def test_missing_entity_keeps_its_place(hass, home):
    hass.states.async_set("sensor.b", "2")
    await home.set_up(sensor("sensor.gone"), sensor("sensor.b"))
    assert [r.available for r in home.page.readings] == [False, True]


async def test_binary_sensor_words_come_from_home_assistant(hass, home):
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "binary_sensor", {})
    hass.states.async_set("binary_sensor.door", "on", {"device_class": "door"})
    await home.set_up(sensor("binary_sensor.door", alert_states=["on"]))
    reading = home.page.readings[0]
    assert (reading.text, reading.severity) == ("Open", Severity.CRITICAL)


async def test_countdown_from_a_duration(hass, home):
    hass.states.async_set("sensor.a", "1.5", {"unit_of_measurement": "h"})
    await home.set_up(sensor("sensor.a", widget="countdown"))
    assert home.page.readings[0].remaining_s == 5400
    await home.wait(600)
    assert home.page.readings[0].remaining_s == 4800


async def test_countdown_from_a_timer(hass, home):
    hass.states.async_set("timer.tea", "active", {"finishes_at": soon(minutes=5)})
    await home.set_up(sensor("timer.tea"))
    assert home.page.readings[0].remaining_s == 300
    await home.state("timer.tea", "idle")
    assert home.page.readings[0].text == "idle"


async def test_zero_means_off(hass, home):
    hass.states.async_set("sensor.disk", "0", {"unit_of_measurement": "°C"})
    await home.set_up(
        sensor("sensor.disk", zero_is_off=True, critical=5, direction="low")
    )
    reading = home.page.readings[0]
    assert (reading.text, reading.value, reading.unit) == ("off", None, "")
    assert reading.severity is Severity.OK


async def test_short_spike_is_ignored_with_a_hold_time(hass, home):
    hass.states.async_set("sensor.power", "50")
    hass.states.async_set("sensor.other", "1")
    await home.set_up(
        sensor("sensor.power", critical=60, hold_minutes=5),
        sensor("sensor.other"),
        bars_per_page=1,
    )
    start = home.clock.now()
    await home.state("sensor.power", 90)
    await home.wait(240)
    await home.state("sensor.power", 50)
    await home.state("sensor.power", 90)
    await home.wait(280)
    shown = home.seen_since(start)
    assert not any(p.highlight for p in shown)
    assert all(r.severity is Severity.OK for p in shown for r in p.readings)
    await home.wait(20)
    assert home.page.highlight
    assert home.page.readings[0].severity is Severity.CRITICAL


@pytest.mark.parametrize(("gap", "alert"), [(5, True), (120, False)])
async def test_short_dropouts_do_not_restart_the_hold(hass, home, gap, alert):
    """A sensor that dropped out every few minutes never reached its alert."""
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a", critical=60, hold_minutes=5))
    for _ in range(5):
        hass.states.async_set("sensor.a", "80")
        await home.wait(200)
        hass.states.async_set("sensor.a", "unavailable")
        await home.wait(gap)
    hass.states.async_set("sensor.a", "80")
    await home.wait(10)
    assert (home.page.readings[0].severity is Severity.CRITICAL) is alert


# Alerts


async def test_critical_takes_over_once_with_its_whole_page(hass, home):
    for name in "abcd":
        hass.states.async_set(f"sensor.{name}", "10")
    await home.set_up(
        *(sensor(f"sensor.{name}", critical=50) for name in "abcd"), alert_seconds=30
    )
    start = home.clock.now()
    await home.state("sensor.d", 60)
    assert [r.label for r in home.page.readings] == ["sensor.c", "sensor.d"]
    assert home.page.highlight
    await home.wait(20)
    assert home.page.highlight
    await home.wait(20)
    assert not home.page.highlight
    again = home.clock.now()
    await home.wait(120)
    shown = home.seen_since(again)
    assert not any(p.highlight for p in shown), "only once"
    assert {p.readings[0].label for p in shown} == {"sensor.a", "sensor.c"}
    assert home.clock.now() > start
    await home.state("sensor.d", 10)
    await home.wait(600)
    await home.state("sensor.d", 60)
    assert home.page.highlight, "a new alert counts again"


@pytest.mark.parametrize("spike", [0.3, 1, 3, 4.5])
async def test_alert_that_clears_soon_leaves_soon(hass, home, spike):
    """A spike of one second held the page for the whole alert time."""
    for name in "abc":
        hass.states.async_set(f"sensor.{name}", "10")
    await home.set_up(
        *(sensor(f"sensor.{name}", critical=50) for name in "abc"), alert_seconds=30
    )
    # Not home.state(), which waits for six seconds.
    hass.states.async_set("sensor.c", "60")
    await home.wait(spike)
    assert home.page.readings[0].label == "sensor.c"
    hass.states.async_set("sensor.c", "10")
    await home.wait(10 - spike)
    assert home.page.readings[0].label == "sensor.a"


def takeovers(home, since):
    """Return the alert pages shown since a moment, one for each takeover."""
    shown = [
        (upload.at, home.painter.pages[upload.frames[0]])
        for upload in home.panel.uploads
        if upload.at >= since
    ]
    return [
        (moment, current)
        for index, (moment, current) in enumerate(shown)
        if current.highlight and not (index and shown[index - 1][1].highlight)
    ]


@pytest.mark.parametrize("away", ["dark", "offline"])
@pytest.mark.parametrize("still_critical", [True, False])
async def test_alerts_nobody_could_see_do_not_queue(hass, home, away, still_critical):
    """A night of crossings held the panel for an hour and a half."""
    for name in "abcd":
        hass.states.async_set(f"sensor.{name}", "10")
    await home.set_up(*(sensor(f"sensor.{name}", critical=60) for name in "abcd"))
    worker = home.entry.runtime_data.controller

    async def reachable(yes):
        if away == "dark":
            await worker.async_set_screen(yes)
        else:
            home.panel.offline = not yes

    await reachable(False)
    for _ in range(30):
        for value in (80, 10):
            for name in "ab":
                hass.states.async_set(f"sensor.{name}", str(value))
            await home.wait(60)
    if still_critical:
        for name in "ab":
            hass.states.async_set(f"sensor.{name}", "80")
    await home.wait(5)
    start = home.clock.now()
    await reachable(True)
    await home.wait(300)
    assert len(takeovers(home, start)) == still_critical, "a and b share a page"
    others = [
        upload.at - start
        for upload in home.panel.uploads
        if upload.at >= start
        and home.painter.pages[upload.frames[0]].readings[0].label == "sensor.c"
    ]
    assert others[0] < 30 + 60 + 10


async def test_flapping_sensor_does_not_own_the_panel(hass, home):
    for name in "ab":
        hass.states.async_set(f"sensor.{name}", "10")
    await home.set_up(
        sensor("sensor.a", critical=60), sensor("sensor.b"), bars_per_page=1
    )
    start = home.clock.now()
    count = len(home.panel.uploads)
    for _ in range(300):
        for value in (80, 10):
            hass.states.async_set("sensor.a", str(value))
            await home.wait(2)
    shown = home.seen_since(start)
    assert 1 <= len(takeovers(home, start)) <= 2
    assert sum(p.readings[0].label == "sensor.b" for p in shown) > 50
    assert any(
        p.readings[0].severity is Severity.CRITICAL and not p.highlight for p in shown
    ), "it still turns red"
    assert len(home.panel.uploads) - count < 600


async def test_alert_that_comes_back_and_stays_takes_over_soon(hass, home):
    """It was good for a moment, so it takes over once it lasted a minute."""
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a", critical=60), alert_cooldown=2)
    start = home.clock.now()
    await home.state("sensor.a", 80)
    await home.state("sensor.a", 10)
    await home.state("sensor.a", 80)
    await home.wait(110)
    moments = [moment - start for moment, _ in takeovers(home, start)]
    assert len(moments) == 2
    assert 72 <= moments[1] <= 74


async def test_a_second_value_on_a_page_in_front(hass, home):
    for name in "ab":
        hass.states.async_set(f"sensor.{name}", "10")
    await home.set_up(sensor("sensor.a", critical=60), sensor("sensor.b", critical=60))
    await home.state("sensor.a", 80)
    await home.wait(35)
    await home.state("sensor.b", 80)
    await home.wait(10)
    await home.wait(40)
    assert home.page.highlight, "it has its full time too"
    await home.wait(10)
    assert not home.page.highlight
    await home.wait(480)
    assert len(takeovers(home, 0)) == 1, "and does not take over once more"
    await home.wait(40)
    assert len(takeovers(home, 0)) == 2, "ten minutes after the first, for both"


@pytest.mark.parametrize("stored", [{}, {"level_unit": "W"}])
async def test_levels_follow_a_new_unit(hass, home, stored):
    """The alert of a 3000 W sensor went quiet when it began to report 3.4 kW."""
    hass.states.async_set("sensor.a", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.b", "900", {"unit_of_measurement": "W"})
    await home.set_up(
        sensor("sensor.a", critical=3000, min_value=0, max_value=5000, **stored),
        sensor("sensor.b", critical=500, direction="low", unit="Watt", **stored),
    )
    await home.state("sensor.a", 3.4, unit_of_measurement="kW")
    await home.state("sensor.b", 0.6, unit_of_measurement="kW")
    a, b = home.page.readings
    assert a.severity is Severity.CRITICAL
    assert (a.value, a.unit, a.critical, a.maximum) == (3.4, "kW", 3.0, 5.0)
    assert b.severity is Severity.OK
    assert (b.value, b.unit, b.critical) == (600, "Watt", 500), "the user's own unit"
    await home.state("sensor.a", 2.9, unit_of_measurement="kW")
    assert home.page.readings[0].severity is Severity.CRITICAL, "the margin counts"
    await home.state("sensor.a", 2.0, unit_of_measurement="kW")
    assert home.page.readings[0].severity is Severity.OK


@pytest.mark.parametrize(
    ("old", "new", "device_class", "value", "expected"),
    [
        ("°C", "°F", None, 25, 77),
        ("°C", "°F", "temperature_delta", 10, 18),
        ("kWh", "Wh", "energy", 2, 2000),
        ("", "%", "power_factor", 0.5, 50),
        ("km/kWh", "kWh/100km", "energy_distance", 0, None),
    ],
)
def test_units_that_convert(old, new, device_class, value, expected):
    convert = converter(old, new, device_class)
    assert convert is not None
    assert convert(value) == (None if expected is None else pytest.approx(expected))
    assert convert(None) is None


@pytest.mark.parametrize(
    ("old", "new", "device_class"),
    [
        ("W", "°C", None),
        ("", "%", None),
        ("ppm", "μg/m³", None),
        ("W", "VA", "power"),
        ("W", "", "power"),
    ],
)
def test_units_that_do_not_convert(old, new, device_class):
    assert converter(old, new, device_class) is None


async def test_a_value_that_turns_amber_comes_in_front_once(hass, home):
    for name in "ab":
        hass.states.async_set(f"sensor.{name}", "10")
    await home.set_up(
        sensor("sensor.a"), sensor("sensor.b", warn=50, critical=90), bars_per_page=1
    )
    start = home.clock.now()
    await home.state("sensor.b", 60)
    assert home.page.highlight
    assert home.page.readings[0].severity is Severity.WARN
    await home.wait(4)
    assert not home.page.highlight, "for its normal time"
    await home.wait(1200)
    assert len(takeovers(home, start)) == 1, "it stays amber, which is no news"


async def test_takeover_can_be_switched_off(hass, home):
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a", warn=40, critical=50), alert_priority=False)
    await home.state("sensor.a", 45)
    assert not home.page.highlight
    await home.state("sensor.a", 60)
    assert not home.page.highlight
    assert home.page.readings[0].severity is Severity.CRITICAL


async def test_alert_that_blinks_out_does_not_come_back(hass, home):
    """An unavailable source must not repeat an alert when it returns."""
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a", critical=50), alert_seconds=10)
    await home.state("sensor.a", 60)
    await home.wait(20)
    start = home.clock.now()
    await home.state("sensor.a", "unavailable")
    await home.state("sensor.a", 60)
    await home.wait(30)
    assert not any(p.highlight for p in home.seen_since(start))


async def test_reload_does_not_repeat_an_alert(hass, home):
    hass.states.async_set("sensor.a", "60")
    await home.set_up(sensor("sensor.a", critical=50), alert_seconds=10)
    await home.wait(20)
    start = home.clock.now()
    hass.config_entries.async_update_entry(home.entry, options={"page_seconds": 9})
    await hass.async_block_till_done()
    await home.wait(30)
    assert not any(p.highlight for p in home.seen_since(start))


# Usage


async def test_claude_and_codex_pages(hass, home):
    usage_entity(hass, "session_usage_percent", state="30")
    usage_entity(hass, "week_usage_percent", state="60")
    usage_entity(hass, "week_usage_pace", state="-7.9")
    usage_entity(hass, "session_reset_time", state=soon(hours=2, seconds=1))
    codex_entity(hass, "five_hour_usage", "0.0")
    codex_entity(hass, "five_hour_reset", soon(hours=5))
    codex_entity(hass, "weekly_usage", "76.0")
    # An extra limit whose id also ends in a known key.
    codex_entity(hass, "", "99", uid="account-1_spark_five_hour_usage")
    await home.set_up()
    await home.wait(20)
    pages = {p.brand: p for p in home.seen_since(0)}
    claude, codex = pages["claude"], pages["codex"]
    assert [m.used for m in claude.meters] == [30, 60]
    assert claude.meters[0].resets_in_s == 7200
    assert claude.meters[1].pace == -7.9
    assert [m.used for m in codex.meters] == [0, 76]
    assert codex.meters[0].resets_in_s is None, "an unused window has no reset"
    assert codex.meters[1].severity is Severity.WARN


async def test_claude_and_codex_on_one_page(hass, home):
    usage_entity(hass, "session_usage_percent", state="30")
    usage_entity(hass, "week_usage_percent", state="60")
    codex_entity(hass, "five_hour_usage", "10")
    codex_entity(hass, "weekly_usage", "76")
    await home.set_up(combine_usage=True)
    assert [m.brand for m in home.page.meters] == ["claude"] * 2 + ["codex"] * 2
    count = len(home.panel.uploads)
    await home.wait(50)
    assert len(home.panel.uploads) == count


async def test_unused_session_does_not_hide_a_full_week(hass, home):
    session = usage_entity(hass, "session_usage_percent", state="0")
    week = usage_entity(hass, "week_usage_percent", state="96")
    await home.set_up(cloud_when_idle=True)
    assert home.page.meters[1].used == 96
    await home.state(week, 20)
    await home.wait(20)
    assert home.panel.channel == 1
    start = home.clock.now()
    await home.state(session, 1)
    assert home.seen_since(start)


async def test_unavailable_usage_shows_the_last_value_and_its_age(hass, home):
    session = usage_entity(hass, "session_usage_percent", state="40")
    await home.set_up()
    await home.wait(300)
    await home.state(session, "unavailable")
    await home.wait(60)
    meter = home.page.meters[0]
    assert meter.used == 40
    assert meter.stale_s is not None
    assert meter.stale_s >= 300


async def test_milestones_highlight_once(hass, home):
    session = usage_entity(hass, "session_usage_percent", state="60")
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    await home.wait(60)
    assert not any(p.highlight for p in home.seen_since(0)), "not at the start"

    async def highlights(value):
        start = home.clock.now()
        await home.state(session, value)
        await home.wait(40)
        return sum(p.highlight for p in home.seen_since(start))

    assert await highlights(74) == 0
    assert await highlights(75) == 1
    assert await highlights(74) == 0
    assert await highlights(76) == 0
    assert await highlights(90) == 1
    assert await highlights(95) == 1
    assert await highlights(100) == 1
    assert await highlights(2) == 0
    assert await highlights(55) == 1


async def test_paid_extra_usage_appears_with_a_full_limit(hass, home):
    session = usage_entity(hass, "session_usage_percent", state="90")
    usage_entity(hass, "week_usage_percent", state="50")
    usage_entity(hass, "extra_usage_enabled", state="True")
    usage_entity(hass, "extra_usage_credits", state="240")
    usage_entity(hass, "extra_usage_limit", state="500")
    await home.set_up()
    assert len(home.page.meters) == 2
    await home.state(session, 100)
    assert home.page.meters[2].used == 48


async def test_usage_page_made_by_the_user(hass, home):
    hass.states.async_set("sensor.data_left", "30")
    hass.states.async_set("sensor.data_reset", soon(days=3))
    await home.set_up(
        page(
            "Mobile",
            "usage",
            meters=[
                {
                    "entity_id": "sensor.data_left",
                    "label": "Data",
                    "reset_entity": "sensor.data_reset",
                    "counts_left": True,
                }
            ],
        )
    )
    assert isinstance(home.page, UsagePage)
    meter = home.page.meters[0]
    assert (meter.label, meter.used, meter.resets_in_s) == ("Data", 70, 3 * 86400)


async def test_new_usage_integration_is_picked_up(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    usage_entity(hass, "session_usage_percent", state="30")
    await home.wait(6)
    await hass.async_block_till_done()
    await home.wait(20)
    assert any(isinstance(p, UsagePage) for p in home.seen_since(0))


# Pages made by the user


async def test_sensor_page_keeps_order_and_leaves_the_rest_automatic(hass, home):
    for number, name in enumerate("abc"):
        hass.states.async_set(f"sensor.{name}", str(number))
    await home.set_up(
        sensor("sensor.a", key="A"),
        sensor("sensor.b", key="B"),
        sensor("sensor.c", key="C"),
        page("Rack", "sensors", sensors=["C", "gone", "A"], layout="grid"),
    )
    await home.wait(10)
    pages = home.seen_since(0)
    assert pages[0].title == "Rack"
    assert pages[0].layout is Layout.GRID
    assert [r.label for r in pages[0].readings] == ["sensor.c", "sensor.a"]
    assert [r.label for r in pages[1].readings] == ["sensor.b"]


async def test_page_has_its_own_time_and_condition(hass, home):
    hass.states.async_set("sensor.a", "1")
    hass.states.async_set("sensor.b", "2")
    hass.states.async_set("input_boolean.guests", "off")
    await home.set_up(
        sensor("sensor.a", key="A"),
        sensor("sensor.b"),
        page(
            "Guests",
            "sensors",
            sensors=["A"],
            dwell=20,
            show_entity="input_boolean.guests",
            show_states=["on"],
        ),
    )
    await home.wait(60)
    assert {p.title for p in home.seen_since(0)} == {""}
    await home.state("input_boolean.guests", "on")
    start = home.clock.now()
    await home.wait(56)
    times = [
        (round(u.at), home.painter.names[u.frames[0]])
        for u in home.panel.uploads
        if u.at >= start
    ]
    first = next(at for at, name in times if name == "Guests")
    after = next(at for at, name in times if at > first and name != "Guests")
    assert after - first == 20


# Jobs


async def test_job_from_start_to_done(hass, home):
    hass.states.async_set("sensor.printer", "idle")
    hass.states.async_set("sensor.progress", "unknown")
    hass.states.async_set("sensor.left", "2", {"unit_of_measurement": "h"})
    hass.states.async_set("sensor.a", "1")
    await home.set_up(
        sensor("sensor.a"),
        page(
            "Printer",
            "job",
            state_entity="sensor.printer",
            active_states=["running", "pause"],
            progress_entity="sensor.progress",
            remaining_entity="sensor.left",
            done_minutes=10,
        ),
    )
    await home.wait(20)
    assert not any(isinstance(p, JobPage) for p in home.seen_since(0))
    await home.state("sensor.printer", "running")
    await home.state("sensor.progress", 40)
    await home.wait(10)
    job = [p for p in home.seen_since(0) if isinstance(p, JobPage)][-1]
    assert (job.state, job.progress, job.done) == ("running", 40, False)
    assert job.remaining_s == 7200
    assert job.finish_at == "3:00", "09:00 UTC plus two hours, in local time"

    await home.state("sensor.printer", "finish")
    await home.wait(20)
    job = [p for p in home.seen_since(0) if isinstance(p, JobPage)][-1]
    assert (job.done, job.progress, job.remaining_s) == (True, 100, None)
    await home.wait(600)
    start = home.clock.now()
    await home.wait(30)
    assert not any(isinstance(p, JobPage) for p in home.seen_since(start))


@pytest.mark.parametrize(
    ("states", "word"),
    [(["finish"], "finish"), (["ready"], ""), (["finish", "idle"], "")],
)
async def test_a_done_job_never_shows_an_idle_state(hass, home, states, word):
    """A dishwasher that had finished said READY."""
    hass.states.async_set("sensor.washer", "running")
    await home.set_up(
        page("Washer", "job", state_entity="sensor.washer", active_states=["running"])
    )
    for state in states:
        await home.state("sensor.washer", state)
        await home.wait(20)
    assert home.page.done
    assert home.page.state == word, "empty lets the page say DONE"


@pytest.mark.parametrize(
    ("outcome", "shown", "severity"),
    [("failed", True, Severity.CRITICAL), ("cancelled", False, None)],
)
async def test_job_that_did_not_finish(hass, home, outcome, shown, severity):
    hass.states.async_set("sensor.printer", "running")
    await home.set_up(
        page("Printer", "job", state_entity="sensor.printer", active_states=["running"])
    )
    assert isinstance(home.page, JobPage)
    start = home.clock.now()
    await home.state("sensor.printer", outcome)
    await home.wait(20)
    pages = home.seen_since(start)
    assert bool(pages) is shown
    if shown:
        assert (pages[-1].severity, pages[-1].done) == (severity, False)


async def test_job_with_only_a_finish_time(hass, home):
    hass.states.async_set("sensor.end", "unknown")
    await home.set_up(
        page("Dishes", "job", finish_entity="sensor.end", done_minutes=1),
        cloud_when_idle=True,
    )
    assert home.panel.uploads == []
    await home.state("sensor.end", soon(minutes=30), device_class="timestamp")
    assert home.page.remaining_s == 1800
    await home.wait(1830)
    assert home.page.done
    await home.wait(120)
    assert home.panel.channel == 1


@pytest.mark.parametrize(
    ("last", "end", "done"), [(40, 0, False), (99, 0, True), (60, 100, True)]
)
async def test_job_with_only_progress(hass, home, last, end, done):
    """A print cancelled at 40 % was shown as done."""
    hass.states.async_set("sensor.progress", str(last))
    await home.set_up(page("Print", "job", progress_entity="sensor.progress"))
    start = home.clock.now()
    await home.state("sensor.progress", end)
    await home.wait(20)
    shown = home.seen_since(start)
    assert bool(shown) is done
    assert all(p.done for p in shown)


async def test_finish_time_of_the_last_job_is_not_used(hass, home):
    hass.states.async_set("sensor.printer", "running")
    hass.states.async_set("sensor.end", soon(hours=-9), {"device_class": "timestamp"})
    hass.states.async_set("sensor.left", "1.5", {"unit_of_measurement": "h"})
    await home.set_up(
        page(
            "Print",
            "job",
            state_entity="sensor.printer",
            active_states=["running"],
            finish_entity="sensor.end",
            remaining_entity="sensor.left",
        )
    )
    assert home.page.remaining_s == 5400
    await home.state("sensor.end", soon(hours=2), device_class="timestamp")
    assert home.page.remaining_s == 7200, "a finish time ahead goes first"


async def test_paused_job_does_not_count_down(hass, home):
    hass.states.async_set("sensor.printer", "running")
    hass.states.async_set("sensor.left", "60", {"unit_of_measurement": "min"})
    await home.set_up(
        page(
            "Print",
            "job",
            state_entity="sensor.printer",
            active_states=["running", "pause"],
            remaining_entity="sensor.left",
        )
    )
    await home.state("sensor.printer", "pause")
    await home.wait(1800)
    assert (home.page.remaining_s, home.page.finish_at) == (3600, "")


async def test_pause_that_was_not_chosen_is_not_the_end(hass, home):
    """A paused print was shown as done, 100 %."""
    hass.states.async_set("sensor.printer", "running")
    hass.states.async_set("sensor.progress", "40")
    await home.set_up(
        page(
            "Print",
            "job",
            state_entity="sensor.printer",
            active_states=["running"],
            progress_entity="sensor.progress",
        )
    )
    await home.state("sensor.printer", "paused")
    await home.wait(1800)
    assert (home.page.state, home.page.progress) == ("paused", 40)
    assert not home.page.done
    await home.state("sensor.printer", "finish")
    await home.wait(10)
    assert home.page.done


async def test_job_survives_a_short_gap(hass, home):
    hass.states.async_set("sensor.printer", "running")
    await home.set_up(
        page(
            "Printer", "job", state_entity="sensor.printer", active_states=["running"]
        ),
    )
    await home.state("sensor.printer", "unavailable")
    assert isinstance(home.page, JobPage)
    assert not home.page.done
    await home.wait(700)
    assert home.panel.channel == 1


async def test_sensors_on_a_job_page_appear_with_the_job(hass, home):
    hass.states.async_set("sensor.printer", "running")
    hass.states.async_set("sensor.nozzle", "215")
    await home.set_up(
        sensor("sensor.nozzle", key="N"),
        page(
            "Printer",
            "job",
            state_entity="sensor.printer",
            active_states=["running"],
            sensors=["N"],
        ),
    )
    await home.wait(30)
    assert all(isinstance(p, JobPage) for p in home.seen_since(0))
    assert home.page.readings[0].value == 215


# Rules


async def test_picture_changes_at_most_once_a_minute_by_itself(hass, home):
    session = usage_entity(hass, "session_usage_percent", state="40")
    reset = usage_entity(hass, "session_reset_time", state=soon(hours=3))
    await home.set_up()
    count = len(home.panel.uploads)
    for number in range(60):
        # The source moves its reset time by a second on every update.
        hass.states.async_set(reset, soon(hours=3, seconds=number % 2 - number * 10))
        await home.wait(10)
    assert len(home.panel.uploads) - count <= 11
    assert session


@pytest.mark.parametrize("options", [{}, {"page_dots": True}])
async def test_page_dots_are_a_choice(hass, home, monkeypatch, options):
    styles = []

    async def paint(self, page, style):
        styles.append(style)
        return await original(self, page, style)

    original = Painter.__call__
    monkeypatch.setattr(Painter, "__call__", paint)
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"), **options)
    assert {style.show_dots for style in styles} == {bool(options)}


async def test_worker_ignores_entities_it_does_not_use(hass, home):
    await home.set_up(sensor("sensor.a"))
    await home.wait(10)
    drawn = home.painter.drawn
    hass.bus.async_fire(EVENT_STATE_CHANGED, {})
    hass.states.async_set("sensor.unrelated", "1")
    await home.wait(1)
    assert home.painter.drawn == drawn


async def test_old_and_broken_settings_still_load(hass, home):
    hass.states.async_set("sensor.a", "5")
    await home.set_up(
        sensor(
            "sensor.a",
            widget="hologram",
            precision="many",
            min_value="low",
            critical="x",
            key="A",
        ),
        page("Odd", "sensors", sensors=["A"], layout="spiral", dwell=None),
        page("Empty", "sensors"),
        page("Unknown", "poem"),
        page("Nothing", "usage"),
    )
    assert isinstance(home.page, SensorPage)
    assert home.page.readings[0].widget is WidgetKind.AUTO


# Values nobody expects

STRANGE = [
    ("9999-12-31T23:59:59+00:00", {"device_class": "timestamp"}),
    ("9998-12-31T23:59:59+00:00", {"device_class": "timestamp"}),
    ("0001-01-01T00:00:00+00:00", {"device_class": "timestamp"}),
    ("0001-01-01 00:00:00", {"device_class": "timestamp"}),
    ("2026-13-45T99:00:00", {"device_class": "timestamp"}),
    ("1e308", {"unit_of_measurement": "h"}),
    ("-1e308", {"unit_of_measurement": "d"}),
    ("9e9", {"unit_of_measurement": "h"}),
    ("7" * 255, {"unit_of_measurement": "s"}),
    ("5", {"unit_of_measurement": 7, "device_class": ["x"]}),
]


@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Pacific/Pago_Pago"])
@pytest.mark.parametrize(("state", "attributes"), STRANGE)
async def test_strange_value_leaves_the_other_pages_alone(
    hass, home, caplog, state, attributes, zone
):
    """A sensor that says "never" as the year 9999 blanked the panel."""
    await hass.config.async_set_time_zone(zone)
    hass.states.async_set("sensor.ok", "10")
    hass.states.async_set("sensor.odd", state, attributes)
    hass.states.async_set("sensor.used", "50")
    await home.set_up(
        sensor("sensor.ok"),
        sensor("sensor.odd", widget="countdown", critical=5),
        page(
            "Usage",
            "usage",
            meters=[
                {"entity_id": "sensor.used", "label": "x", "reset_entity": "sensor.odd"}
            ],
        ),
        page("End", "job", finish_entity="sensor.odd"),
        page(
            "Left",
            "job",
            state_entity="sensor.used",
            active_states=["50"],
            remaining_entity="sensor.odd",
        ),
        bars_per_page=1,
    )
    await home.wait(100)  # the first minute may be a takeover
    labels = {
        r.label
        for p in home.seen_since(0)
        if isinstance(p, SensorPage)
        for r in p.readings
    }
    assert labels == {"sensor.ok", "sensor.odd"}
    assert {type(p) for p in home.seen_since(0)} >= {SensorPage, UsagePage, JobPage}
    assert "Traceback" not in caplog.text
    for shown in home.seen_since(0):
        draw(shown, Style())


async def test_one_broken_page_is_skipped_and_logged_once(
    hass, home, caplog, monkeypatch
):
    def broken(self, now, readings):
        raise RuntimeError("no page today")

    monkeypatch.setattr(JobSource, "page", broken)
    hass.states.async_set("sensor.ok", "10")
    hass.states.async_set("sensor.printer", "running")
    await home.set_up(
        sensor("sensor.ok"),
        page("Print", "job", state_entity="sensor.printer", active_states=["running"]),
    )
    await home.state("sensor.ok", 11)
    await home.wait(120)
    assert home.page.readings[0].value == 11
    assert caplog.text.count("Traceback") == 1
    assert "Print cannot be shown" in caplog.text


async def test_one_broken_sensor_leaves_its_neighbour_alone(
    hass, home, caplog, monkeypatch
):
    good = SensorSource.observe

    def observe(self, now):
        if self.config.entity_id == "sensor.bad":
            raise RuntimeError("no value today")
        good(self, now)

    monkeypatch.setattr(SensorSource, "observe", observe)
    hass.states.async_set("sensor.ok", "10")
    await home.set_up(sensor("sensor.ok", critical=20), sensor("sensor.bad"))
    await home.state("sensor.ok", 30)
    assert home.page.readings[0].severity is Severity.CRITICAL
    await home.wait(120)
    assert caplog.text.count("Traceback") == 1
