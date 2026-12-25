"""The clock page: the right minute, the date, the sun and the outside."""

from datetime import datetime
from itertools import pairwise
import json

import pytest

from custom_components.pixoo_claude.clock import ClockSource
from custom_components.pixoo_claude.const import DOMAIN
from custom_components.pixoo_claude.daylight import Daylight
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.pixelkit.model import ClockPage
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util

from .conftest import page, sensor
from .fakes import at
from .test_entities import act, fire
from .test_flows import add, step
from .test_rain import suggested


def clock(**data):
    return page("Clock", "clock", **data)


@pytest.fixture
async def utc(hass):
    """Home is on a made-up spot where noon is at 12:00."""
    await hass.config.async_update(time_zone="UTC", latitude=50, longitude=0)


def pictures(home, start):
    """Return when each picture of the clock came, and the time on it."""
    return [
        (upload.at, found.time)
        for upload in home.panel.uploads
        if upload.at >= start
        and isinstance(found := home.painter.pages[upload.frames[0]], ClockPage)
    ]


# The time


async def test_it_changes_on_the_minute(home, utc):
    await home.set_up(clock())
    start = home.clock.now()
    await home.wait(300)
    found = pictures(home, start)
    assert [time for _, time in found] == ["9:01", "9:02", "9:03", "9:04", "9:05"]
    # The clock of the test shows 1000 at 9:00.
    assert all(0 <= (moment - 1000) % 60 < 0.2 for moment, _ in found)
    assert all(b - a > 59 for (a, _), (b, _) in pairwise(found)), "one a minute"


async def test_a_minute_that_ends_right_after_it_appears(hass, home, utc):
    """Values wait 5 seconds for each other. The time does not."""
    hass.states.async_set("sensor.a", "1")
    await home.set_up(clock(dwell=8), sensor("sensor.a"), page_seconds=9)
    start = home.clock.now()
    await home.wait(1200)
    found = pictures(home, start)
    late = [moment for moment, _ in found if (moment - 1000) % 60 > 57]
    assert late, "it did appear just before a minute ended"
    for moment, time in found:
        shown = dt_util.utcnow().replace(hour=9, minute=0, second=0, microsecond=0)
        passed = int((moment - 1000) // 60)
        assert time == f"{shown.hour + passed // 60}:{passed % 60:02d}"
    turns = {round(moment // 60) for moment, _ in found}
    for moment in late:
        after = [m for m, _ in found if 0 < m - moment < 4]
        assert after, "the next minute came at once"
    assert len(turns) > 10


@pytest.mark.parametrize(
    ("form", "moment", "time", "half"),
    [
        ("24", "00:05", "0:05", ""),
        ("24", "16:42", "16:42", ""),
        ("12", "00:05", "12:05", "AM"),
        ("12", "11:59", "11:59", "AM"),
        ("12", "12:00", "12:00", "PM"),
        ("12", "23:10", "11:10", "PM"),
        ("something else", "13:00", "13:00", ""),
        (None, "13:00", "13:00", ""),
    ],
)
async def test_time_formats(hass, utc, freezer, form, moment, time, half):
    freezer.move_to(f"2026-12-01T{moment}:00+00:00")
    found = ClockSource(hass, "Clock", {"time_format": form}).page(0)
    assert (found.time, found.half) == (time, half)


@pytest.mark.parametrize(
    ("order", "date"),
    [
        ("weekday", "Tue 1"),
        ("day_month", "1 Dec"),
        ("month_day", "Dec 1"),
        (None, "Tue 1"),
    ],
)
async def test_date_formats(hass, utc, freezer, order, date):
    freezer.move_to(at(9))
    assert ClockSource(hass, "Clock", {"date_format": order}).page(0).date == date


async def test_summer_time_ends_and_begins(hass, home, freezer):
    """1:59, 1:00 when clocks go back, and 1:59, 3:00 when they go forward."""
    await hass.config.async_update(time_zone="America/New_York")
    source = ClockSource(hass, "Clock", {})
    seen, counted = [], []
    for moment in (
        "2026-11-01T05:59:59+00:00",
        "2026-11-01T06:00:00+00:00",
        "2027-03-14T06:59:59+00:00",
        "2027-03-14T07:00:00+00:00",
    ):
        freezer.move_to(moment)
        seen.append(source.page(0).time)
        counted.append(source.minutes)
    assert seen == ["1:59", "1:00", "1:59", "3:00"]
    assert counted == sorted(set(counted)), "each is news"


async def test_another_time_zone_shows_at_once(hass, home, utc):
    await home.set_up(clock())
    await home.wait(10)
    assert home.page.time == "9:00"
    await hass.config.async_update(time_zone="Asia/Kolkata")
    await home.wait(0.5)
    assert home.page.time == "14:30"


async def test_a_minute_is_never_skipped(hass, utc, freezer):
    """A page built in the last instant of a minute asks to be built again."""
    freezer.move_to("2026-12-01T09:00:59.999+00:00")
    source = ClockSource(hass, "Clock", {})
    source.page(0)
    freezer.move_to("2026-12-01T09:01:00.001+00:00")
    assert source.next_change(100) == pytest.approx(100.049)


# The sun


async def light(hass, day, **home):
    await hass.config.async_update(**home)
    return Daylight(hass).light(datetime.fromisoformat(day).date())


async def test_light_of_a_day(hass):
    ((rise, fall),) = await light(
        hass, "2026-12-21", time_zone="UTC", latitude=50, longitude=0
    )
    assert (rise * 24, fall * 24) == pytest.approx((7.95, 15.98), abs=0.1)


async def test_light_far_from_greenwich(hass):
    ((rise, fall),) = await light(
        hass, "2026-12-21", time_zone="Pacific/Auckland", latitude=-40, longitude=175
    )
    assert (rise * 24, fall * 24) == pytest.approx((5.75, 20.8), abs=0.1)


async def test_light_after_midnight(hass):
    found = await light(
        hass, "2026-06-21", time_zone="Europe/Oslo", latitude=65.5, longitude=10
    )
    assert len(found) == 2, "the sun sets after midnight and rises again"
    assert (found[0][0], found[1][1]) == (0, 1)
    assert found[0][1] < found[1][0]


@pytest.mark.parametrize(
    ("day", "expected"), [("2026-06-21", ((0, 1),)), ("2026-12-21", ())]
)
async def test_light_near_the_pole(hass, day, expected):
    found = await light(hass, day, time_zone="Europe/Oslo", latitude=78, longitude=15)
    assert found == expected


# The outside


@pytest.mark.parametrize(
    ("entity_id", "state", "attributes", "shown"),
    [
        ("sensor.garden", "12.44", {"unit_of_measurement": "°C"}, 12.4),
        ("sensor.garden", "-3", {}, -3),
        ("sensor.garden", "unavailable", {}, None),
        ("sensor.garden", "unknown", {}, None),
        ("sensor.garden", "nan", {}, None),
        ("weather.somewhere", "sunny", {"temperature": 21}, 21),
        ("weather.somewhere", "unknown", {"temperature": 21}, 21),
        ("weather.somewhere", "sunny", {}, None),
        ("weather.somewhere", "unavailable", {}, None),
    ],
)
async def test_outside(hass, home, utc, entity_id, state, attributes, shown):
    hass.states.async_set(entity_id, state, attributes)
    await home.set_up(clock(temperature_entity=entity_id))
    assert home.page.temperature == shown


async def test_the_outside_is_followed(hass, home, utc):
    hass.states.async_set("sensor.garden", "12")
    await home.set_up(clock(temperature_entity="sensor.garden"))
    await home.state("sensor.garden", 13)
    assert home.page.temperature == 13


# Forms, renames and files


@pytest.mark.parametrize(
    ("country", "form"), [("US", "12"), ("NO", "24"), ("GB", "24"), (None, "24")]
)
async def test_clock_page_flow_and_change(hass, home, country, form):
    hass.config.country = country
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    assert "clock" in flow["menu_options"]
    flow = await step(hass, flow, {"next_step_id": "clock"})
    assert suggested(flow)["title"] == "Clock"
    data = {"title": " ", "when": {}}
    bad = await step(hass, flow, data)
    assert bad["errors"] == {"title": "title_needed"}
    result = await step(hass, flow, {"title": "Time", "when": {"dwell": 9}})
    assert result["title"] == "Time"
    assert result["data"] == {
        "kind": "clock",
        "time_format": form,
        "date_format": "weekday",
        "how_often": "minutes",
        "every_minutes": 5,
        "dwell": 9,
    }
    await hass.async_block_till_done()

    (key,) = home.entry.subentries
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    assert flow["step_id"] == "clock"
    assert suggested(flow)["time_format"] == form
    change = {
        "title": "Time",
        "time_format": "24",
        "date_format": "month_day",
        "temperature_entity": "sensor.garden",
        "when": {"how_often": "round"},
    }
    result = await step(hass, flow, change)
    assert result["reason"] == "reconfigure_successful"
    assert home.entry.subentries[key].data == {
        "kind": "clock",
        "time_format": "24",
        "date_format": "month_day",
        "temperature_entity": "sensor.garden",
        "how_often": "round",
    }
    await hass.async_block_till_done()


async def test_renamed_and_missing_thermometer(hass, home, utc):
    registry = er.async_get(hass)
    entity = registry.async_get_or_create(
        "sensor", "test", "1", suggested_object_id="garden"
    )
    hass.states.async_set(entity.entity_id, "4")
    await home.set_up(clock(temperature_entity=entity.entity_id))
    registry.async_update_entity(entity.entity_id, new_entity_id="sensor.yard")
    hass.states.async_set("sensor.yard", "5")
    await hass.async_block_till_done()
    (subentry,) = home.entry.subentries.values()
    assert subentry.data["temperature_entity"] == "sensor.yard"
    await home.wait(6)
    assert home.page.temperature == 5
    hass.states.async_remove("sensor.yard")
    await fire(hass, home, 130)
    issues = ir.async_get(hass).issues.values()
    (issue,) = [issue for issue in issues if issue.domain == DOMAIN]
    assert issue.translation_placeholders["entity_id"] == "sensor.yard"
    assert home.page.temperature is None


async def test_asked_for_and_described(hass, home, utc):
    hass.states.async_set("sensor.a", "1")
    hass.states.async_set("weather.example_town", "sunny", {"temperature": 3})
    await home.set_up(
        clock(temperature_entity="weather.example_town"), sensor("sensor.a")
    )
    await home.wait(9)
    await act(hass, "show_page", page="clock", duration=10)
    await home.wait(2)
    assert home.page.time == "9:00"
    result = json.dumps(await async_get_config_entry_diagnostics(hass, home.entry))
    assert '"ClockPage"' in result
    assert "example_town" not in result
