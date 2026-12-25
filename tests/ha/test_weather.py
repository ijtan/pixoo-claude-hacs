"""The weather page: now, what comes next, and entities that know little.

Forecasts come from a real weather entity through the real action. Every place
and every number is invented.
"""

from datetime import datetime, timedelta
from itertools import pairwise
import json
import logging

import pytest

from custom_components.pixoo_claude import drawing
from custom_components.pixoo_claude.const import DOMAIN
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.outlook import coming
from custom_components.pixoo_claude.pixelkit.model import Sky, Style, WeatherPage
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from .conftest import page, sensor
from .fakes import at
from .test_entities import act, fire
from .test_flows import add, step
from .test_rain import DAILY, HOUR, HOURLY, TWICE, Weather, later, put, suggested

NOTHING = HOURLY & DAILY
"""An entity without any forecast."""


def item(number, high=None, condition=None, low=None, **more):
    """Return one item. Hours above 23 are on the next days."""
    result = {"datetime": (at(0) + number * HOUR).isoformat(), **more}
    if high is not None:
        result["native_temperature"] = high
    if low is not None:
        result["native_templow"] = low
    if condition is not None:
        result["condition"] = condition
    return result


def hours(start, count, high=lambda hour: 10, condition=lambda hour: "cloudy"):
    """Return hours from one on, by the hour they have on the clock."""
    return [
        item(number, high(number), condition(number))
        for number in range(start, start + count)
    ]


def warm_at_three(number):
    """Return 12 at 15:00 and less the further it is from there."""
    return 12 - abs(number % 24 - 15)


def weather(**data):
    return page("Weather", "weather", **{"entity_id": "weather.example_town", **data})


@pytest.fixture
async def utc(hass):
    """Home is on a made-up spot where noon is at 12:00. It is 9:00 on a Tuesday."""
    await hass.config.async_update(time_zone="UTC", latitude=50, longitude=0)


@pytest.fixture
async def town(hass, home, utc):
    hass.states.async_set("sensor.a", "1")
    entity = Weather(HOURLY | DAILY)
    entity._attr_native_temperature = 7
    await put(hass, entity)
    return entity


async def shown(home, *subentries, seconds=30, **options):
    """Load, let the panel run, and return the weather page if there was one."""
    await home.set_up(*subentries, sensor("sensor.a"), **options)
    return await seen(home, seconds)


async def seen(home, seconds=30):
    start = home.clock.now()
    await home.wait(seconds)
    found = [p for p in home.seen_since(start) if isinstance(p, WeatherPage)]
    if found:
        drawing.draw(found[-1], Style())
    return found[-1] if found else None


def told(found):
    """Return what each column says."""
    return [(p.label, p.sky and p.sky.value, p.high, p.low) for p in found.ahead]


# What comes next


async def test_hours_and_days(home, town):
    town.hours = hours(9, 48, warm_at_three)
    town.days = [
        item(0, 13, "sunny", 2),
        item(24, 9, "rainy", 1),
        item(48, 8, "fog", 0),
    ]
    found = await shown(home, weather())
    assert (found.sky, found.night, found.temperature) == (Sky.CLOUDY, False, 7)
    assert told(found) == [
        ("today", "cloudy", 13, None),
        ("night", "cloudy", None, -3),
        ("Wed", "rainy", 9, None),
    ]
    assert [part.night for part in found.ahead] == [False, True, False]


async def test_the_evening_leaves_today_behind(home, town):
    town.hours = hours(9, 72, warm_at_three)
    town.days = [item(24 * n, 13 - n, "sunny", 2) for n in range(5)]
    await shown(home, weather())
    await later(home, 8.9 * 3600)
    assert [part[0] for part in told(await seen(home))] == ["today", "night", "Wed"]
    await later(home, 0.1 * 3600)
    assert told(await seen(home)) == [
        ("night", "cloudy", None, -3),
        ("Wed", "sunny", 12, None),
        ("Thu", "sunny", 11, None),
    ]
    await later(home, 8 * 3600)  # after 2:00, and no forecast older than 6 hours
    assert told(await seen(home)) == [
        ("night", "cloudy", None, -1),
        ("today", "sunny", 12, None),
        ("Thu", "sunny", 11, None),
    ]
    await later(home, 3 * 3600)
    assert [part[0] for part in told(await seen(home))] == ["today", "night", "Thu"]


@pytest.mark.parametrize(
    ("features", "expected"),
    [
        (HOURLY, [("today", 12, None), ("night", None, -3), ("Wed", 12, None)]),
        (DAILY, [("today", 13, 2), ("Wed", 9, 1), ("Thu", 8, None)]),
        (TWICE, [("today", 13, None), ("night", None, -4), ("Wed", 9, None)]),
        (TWICE | DAILY, [("today", 13, None), ("night", None, -4), ("Wed", 9, None)]),
        (NOTHING, []),
    ],
)
async def test_each_kind_of_forecast(home, town, features, expected):
    town._attr_supported_features = features
    town.async_write_ha_state()
    town.hours = hours(9, 40, warm_at_three)
    town.days = [item(0, 13, "sunny", 2), item(24, 9, "rainy", 1), item(48, 8, "fog")]
    town.halves = [
        item(6, 13, "sunny", is_daytime=True),
        item(18, -4, "snowy", is_daytime=False),
        item(30, 9, "rainy", is_daytime=True),
    ]
    found = await shown(home, weather())
    assert [(label, high, low) for label, _, high, low in told(found)] == expected
    assert found.temperature == 7
    if not features:
        assert town.asked == []


async def test_a_short_forecast_ends_early(home, town):
    """Four hours of tomorrow do not tell how warm it gets."""
    town.hours = hours(9, 25, warm_at_three)
    town.days = []
    found = await shown(home, weather())
    assert [part[0] for part in told(found)] == ["today", "night"]


async def test_steps_of_six_hours(home, town):
    town.hours = [item(n, warm_at_three(n), "fog") for n in range(6, 60, 6)]
    town.days = []
    found = await shown(home, weather())
    assert told(found)[0] == ("today", "fog", 9, None)
    assert told(found)[1] == ("night", "fog", None, -3)


@pytest.mark.parametrize(
    ("wet", "sky"), [(0, "sunny"), (2, "sunny"), (3, "rainy"), (9, "rainy")]
)
async def test_rain_for_a_part_of_the_day_counts(home, town, wet, sky):
    town.hours = hours(9, 9, condition=lambda n: "rainy" if n < 9 + wet else "sunny")
    town.days = [item(0, 13, "fog")]
    assert told(await shown(home, weather()))[0][1] == sky


async def test_today_is_never_colder_than_now(home, town):
    """The forecast said 6 and it is 7 already."""
    town.hours = hours(9, 48, lambda n: 6)
    town.days = []
    assert told(await shown(home, weather())) == [
        ("today", "cloudy", 7, None),
        ("night", "cloudy", None, 6),
        ("Wed", "cloudy", 6, None),
    ]


@pytest.mark.parametrize("zone", ["Europe/Oslo", "America/New_York", "Asia/Kolkata"])
async def test_days_and_nights_follow_each_other(hass, zone):
    """At any time, also when clocks change: in order, and no name twice."""
    await hass.config.async_update(time_zone=zone)
    moment = datetime.fromisoformat("2026-10-20T00:00+00:00")
    for step_ in range(24 * 20):
        now = moment + step_ * HOUR
        spans = list(coming(now))
        assert spans[0].start - 2 * HOUR <= now < spans[0].end + timedelta(minutes=1)
        assert all(a.end <= b.start for a, b in pairwise(spans))
        names = [span.label for span in spans]
        assert len(set(names)) == len(names)
        for span in spans:
            begin, end = dt_util.as_local(span.start), dt_util.as_local(span.end)
            assert (begin.hour, end.hour) == ((18, 6) if span.night else (6, 18))


# Now


@pytest.mark.parametrize("condition", [sky.value for sky in Sky])
async def test_every_condition(home, town, condition):
    town._attr_condition = condition
    town.async_write_ha_state()
    town._attr_supported_features = NOTHING
    found = await shown(home, weather())
    assert found.sky == condition
    assert found.night is (condition == "clear-night")


async def test_the_moon_comes_out(home, town):
    """Some integrations call a clear night sunny."""
    town._attr_condition = "sunny"
    town.async_write_ha_state()
    assert (await shown(home, weather())).night is False
    await later(home, 10 * 3600)
    assert (await seen(home)).night is True


@pytest.mark.parametrize(
    ("state", "attributes", "now"),
    [
        ("5.26", {"unit_of_measurement": "°C"}, 5.3),
        ("50", {"unit_of_measurement": "°F"}, 10),
        ("5", {}, 5),
        ("unavailable", {}, 7),
        ("unknown", {}, 7),
        (None, {}, 7),
    ],
)
async def test_an_own_thermometer(hass, home, town, state, attributes, now):
    if state is not None:
        hass.states.async_set("sensor.garden", state, attributes)
    found = await shown(home, weather(temperature_entity="sensor.garden"))
    assert found.temperature == now


async def test_fahrenheit(hass, home, utc):
    hass.config.units = US_CUSTOMARY_SYSTEM
    hass.states.async_set("sensor.a", "1")
    hass.states.async_set("sensor.garden", "40", {"unit_of_measurement": "°C"})
    entity = Weather(DAILY)
    entity._attr_native_temperature = 38
    entity.days = [item(0, 42, "sunny", 27)]
    await put(hass, entity)
    found = await shown(home, weather(temperature_entity="sensor.garden"))
    assert found.temperature == 104
    assert told(found) == [("today", "sunny", 108, 81)]


async def test_another_unit_changes_all_numbers(hass, home, town):
    """The forecast that was read in the old unit follows at once."""
    town.hours, town.days = [], [item(0, 10, "sunny", 0)]
    await shown(home, weather())
    hass.config.units = US_CUSTOMARY_SYSTEM
    town.async_write_ha_state()
    found = await seen(home)
    assert (found.temperature, told(found)[0][2:]) == (45, (50, 32))


@pytest.mark.parametrize(
    ("condition", "degrees", "sky", "temperature"),
    [
        (None, 7, None, 7),
        ("sunny", None, Sky.SUNNY, None),
        ("raining frogs", 7, None, 7),
    ],
)
async def test_missing_parts(home, town, condition, degrees, sky, temperature):
    town._attr_supported_features = NOTHING
    town._attr_condition = condition
    town._attr_native_temperature = degrees
    town.async_write_ha_state()
    found = await shown(home, weather())
    assert (found.sky, found.temperature) == (sky, temperature)


@pytest.mark.parametrize(
    "items",
    [None, [], [{"datetime": "soon"}], [item(9)], [item(9, "?", "?", "?")]],
)
async def test_odd_forecasts(home, town, items):
    town.hours = town.days = items
    found = await shown(home, weather())
    assert (found.temperature, found.ahead) == (7, ())


# An entity that is away


async def test_it_hides_when_nobody_knows(hass, home, utc):
    hass.states.async_set("sensor.a", "1")
    hass.states.async_set("sensor.garden", "5")
    own = weather(temperature_entity="sensor.garden")
    assert await shown(home, own) is None, "a thermometer is no weather"
    with pytest.raises(ServiceValidationError, match="nothing to show"):
        await act(hass, "show_page", page="Weather")
    entity = Weather(NOTHING)
    await put(hass, entity)
    assert (await seen(home)).sky is Sky.CLOUDY


async def test_a_short_outage_is_bridged_by_the_forecast(home, town):
    town.hours = hours(9, 48, warm_at_three, lambda n: "fog")
    town.days = [item(0, 13, "sunny", 2)]
    await shown(home, weather())
    town._attr_available = False
    town.async_write_ha_state()
    await later(home, 2 * 3600)
    found = await seen(home)
    assert (found.sky, found.temperature) == (Sky.FOG, 8), "from the hour it is"
    await later(home, 4.5 * 3600)
    assert await seen(home) is None, "after 6 hours nobody knows"
    town._attr_available = True
    town.async_write_ha_state()
    assert (await seen(home)).sky is Sky.CLOUDY


async def test_it_asks_and_draws_only_now_and_then(home, town):
    town.hours = hours(9, 48, warm_at_three)
    town.days = [item(0, 13, "sunny", 2)]
    await home.set_up(weather(), show_clock=False)
    start, asked = home.clock.now(), len(town.asked)
    await home.wait(4 * 3600)
    assert 44 <= len(town.asked) - asked <= 50, "two forecasts every 10 minutes"
    assert len([u for u in home.panel.uploads if u.at > start]) <= 4


# Forms, renames and files


async def test_weather_page_flow_and_change(hass, home, utc):
    bare = Weather(NOTHING)
    bare._attr_name, bare._attr_unique_id = "A bare one", "bare"
    await put(hass, bare, Weather())
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    assert "weather" in flow["menu_options"]
    flow = await step(hass, flow, {"next_step_id": "weather"})
    given = suggested(flow)
    assert given["title"] == "Weather", "not the name of the town"
    assert given["entity_id"] == "weather.example_town", "it knows what comes"
    data = {"title": " ", "entity_id": "weather.a_bare_one", "when": {}}
    bad = await step(hass, flow, data)
    assert bad["errors"] == {"title": "title_needed"}
    result = await step(hass, flow, data | {"title": "Outside"})
    assert result["title"] == "Outside"
    assert result["data"] == {
        "kind": "weather",
        "entity_id": "weather.a_bare_one",
        "how_often": "minutes",
        "every_minutes": 60,
    }
    await hass.async_block_till_done()

    (key,) = home.entry.subentries
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    assert flow["step_id"] == "weather"
    change = {
        "title": "Outside",
        "entity_id": "weather.example_town",
        "temperature_entity": "sensor.garden",
        "when": {"dwell": 10, "how_often": "round"},
    }
    result = await step(hass, flow, change)
    assert result["reason"] == "reconfigure_successful"
    assert home.entry.subentries[key].data == {
        "kind": "weather",
        "entity_id": "weather.example_town",
        "temperature_entity": "sensor.garden",
        "how_often": "round",
        "dwell": 10,
    }
    await hass.async_block_till_done()


async def test_weather_page_needs_a_weather_entity(hass, home):
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    result = await step(hass, flow, {"next_step_id": "weather"})
    assert result["reason"] == "no_weather"


async def test_renamed_and_missing_weather_entity(hass, home, town):
    town.days = [item(0, 13, "sunny", 2)]
    await shown(home, weather())
    er.async_get(hass).async_update_entity(
        "weather.example_town", new_entity_id="weather.elsewhere"
    )
    await hass.async_block_till_done()
    subentry = next(s for s in home.entry.subentries.values() if s.title == "Weather")
    assert subentry.data["entity_id"] == "weather.elsewhere"
    assert told(await seen(home))[0][2] == 13
    await town.async_remove()
    hass.states.async_remove("weather.elsewhere")
    await fire(hass, home, 130)
    issues = ir.async_get(hass).issues.values()
    (issue,) = [issue for issue in issues if issue.domain == DOMAIN]
    assert issue.translation_placeholders["entity_id"] == "weather.elsewhere"


async def test_nothing_tells_the_town(hass, home, town, caplog):
    caplog.set_level(logging.DEBUG, logger="custom_components.pixoo_claude")
    town.error = HomeAssistantError("nothing for weather.example_town")
    found = await shown(home, weather(show_entity="weather.example_town"), seconds=300)
    assert found is None, "the condition is not met"
    result = json.dumps(await async_get_config_entry_diagnostics(hass, home.entry))
    assert '"WeatherPage"' in result
    assert "example_town" not in result
    ours = [r.getMessage() for r in caplog.records if "pixoo_claude" in r.name]
    assert any("could not read the forecast" in text for text in ours)
    assert not any("example_town" in text for text in ours)
