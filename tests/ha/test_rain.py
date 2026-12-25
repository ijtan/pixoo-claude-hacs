"""Rain: when the page appears, what it says, and odd forecasts.

The forecast comes from a real weather entity through the real action. Every
place and every number is invented.
"""

import asyncio
from datetime import datetime, timedelta
from itertools import pairwise
import json
import logging
import random

import pytest

from custom_components.pixoo_claude import drawing
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.forecast import Forecast, read_forecast
from custom_components.pixoo_claude.pixelkit.model import (
    Falling,
    RainPage,
    SensorPage,
    Style,
)
from custom_components.pixoo_claude.rain import RainSource
from custom_components.pixoo_claude.sources import Memory
from homeassistant.components.weather import WeatherEntity, WeatherEntityFeature
from homeassistant.components.weather.const import DATA_COMPONENT
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from .conftest import page, sensor
from .fakes import at
from .test_entities import act, fire
from .test_flows import add, step

HOUR = timedelta(hours=1)
HOURLY = WeatherEntityFeature.FORECAST_HOURLY
DAILY = WeatherEntityFeature.FORECAST_DAILY
TWICE = WeatherEntityFeature.FORECAST_TWICE_DAILY


class Weather(WeatherEntity):
    """A weather entity whose forecast the test writes."""

    _attr_name = "Example town"
    _attr_unique_id = "example"
    _attr_native_precipitation_unit = "mm"
    _attr_native_temperature_unit = "°C"
    _attr_condition = "cloudy"
    _attr_should_poll = False

    def __init__(self, features=HOURLY):
        self._attr_supported_features = features
        self.hours = []
        self.days = []
        self.halves = []
        self.asked = []
        self.error = None
        self.gate = None

    async def _answer(self, kind, items):
        self.asked.append(kind)
        if self.gate is not None:
            await self.gate.wait()
        if self.error is not None:
            raise self.error
        # The base class changes the items it is given.
        return None if items is None else [dict(item) for item in items]

    async def async_forecast_hourly(self):
        return await self._answer("hourly", self.hours)

    async def async_forecast_daily(self):
        return await self._answer("daily", self.days)

    async def async_forecast_twice_daily(self):
        return await self._answer("twice_daily", self.halves)


def hour(number, amount=None, chance=None, condition=None, minute=0):
    """Return one item. Hours above 23 are on the next days."""
    start = at(0, minute) + number * HOUR
    item = {"datetime": start.isoformat()}
    if amount is not None:
        item["native_precipitation"] = amount
    if chance is not None:
        item["precipitation_probability"] = chance
    if condition is not None:
        item["condition"] = condition
    return item


def day(start, amounts, condition="rainy"):
    """Return hourly items with these amounts, from an hour on."""
    return [
        hour(start + index, amount, condition=condition if amount else "cloudy")
        for index, amount in enumerate(amounts)
    ]


async def put(hass, *entities):
    """Add weather entities to Home Assistant."""
    assert await async_setup_component(hass, "weather", {})
    await hass.data[DATA_COMPONENT].async_add_entities(entities)
    await hass.async_block_till_done()


def rain(**data):
    """Return a rain page as 2.2.0 stored it, with half a day to look ahead."""
    stored = {"entity_id": "weather.example_town", "ahead_hours": 12, **data}
    return page("Rain", "rain", **stored)


@pytest.fixture
async def utc(hass):
    """Home is in a zone without surprises. The clock starts at 9:00."""
    await hass.config.async_set_time_zone("UTC")


@pytest.fixture
async def weather(hass, home, utc):
    hass.states.async_set("sensor.a", "1")
    entity = Weather()
    await put(hass, entity)
    return entity


async def shown(home, *subentries, seconds=30, **options):
    """Load, let the panel run, and return the rain page if there was one."""
    await home.set_up(*subentries, sensor("sensor.a"), **options)
    return await seen(home, seconds)


async def seen(home, seconds=30):
    start = home.clock.now()
    await home.wait(seconds)
    found = [p for p in home.seen_since(start) if isinstance(p, RainPage)]
    return found[-1] if found else None


async def later(home, seconds):
    """Let much time pass at once, without every page in between."""
    home.clock._move_to(home.clock.now() + seconds)
    await home.wait(0)


# When it is shown, and what it says


async def test_dry_is_hidden(home, weather):
    weather.hours = day(9, [0] * 40)
    assert await shown(home, rain()) is None


async def test_rain_later_today(home, weather):
    weather.hours = day(9, [0, 0, 0, 0, 0, 0, 0, 0.5, 1.5, 0.4] + [0] * 30)
    found = await shown(home, rain())
    assert (found.kind, found.now, found.time, found.day) == (
        Falling.RAIN,
        False,
        "16:00",
        "",
    )
    assert (found.amount, found.unit, found.heavy) == (2.4, "mm", False)
    assert [h.hour for h in found.hours] == list(range(9, 21))
    assert [h.hour for h in found.hours if h.counts] == [16, 17, 18]


async def test_it_appears_and_goes_as_time_passes(home, weather):
    """Rain from 16:00 to 18:00, seen from 9:00 with 3 hours to look ahead."""
    weather.hours = day(9, [0] * 7 + [2, 2] + [0] * 30)
    assert await shown(home, rain(ahead_hours=3)) is None
    await later(home, 3.9 * 3600)
    assert await seen(home) is None
    await later(home, 0.1 * 3600)
    found = await seen(home)
    assert (found.now, found.time, found.hours[0].hour) == (False, "16:00", 13)
    await later(home, 3 * 3600)
    found = await seen(home)
    assert (found.now, found.time, found.hours[0].hour) == (True, "18:00", 16)
    assert found.amount == 4
    await later(home, 3600)
    assert (await seen(home)).amount == 2, "what is still to come"
    await later(home, 3600)
    assert await seen(home) is None


@pytest.mark.parametrize(
    ("start", "ahead", "word"),
    [
        (23, 14, ""),
        (24, 24, "tonight"),
        (28, 24, "tonight"),
        (29, 24, "tomorrow"),
        (40, 48, "tomorrow"),
        (50, 48, "Thursday"),
    ],
)
async def test_another_day_is_named(home, weather, start, ahead, word):
    weather.hours = day(9, [0] * (start - 9) + [2] + [0] * 5)
    found = await shown(home, rain(ahead_hours=ahead))
    assert (found.time, found.day) == (f"{start % 24}:00", word)


def understood(word, clock, now):
    """Return the moment a person has in mind who reads this at that time."""
    hour, minute = map(int, clock.split(":"))
    if word == "":
        days = 0
    elif word == "tomorrow":
        days = 1
    elif word == "tonight":
        assert now.hour >= 5, "it is night already, so which one?"
        days = 1 if hour < 5 else 0
    else:
        days = next(n for n in range(2, 7) if f"{now + timedelta(n):%A}" == word)
    day = now.date() + timedelta(days)
    return day, hour, minute


@pytest.mark.parametrize(
    "zone",
    ["UTC", "Europe/Oslo", "America/New_York", "Asia/Kolkata", "Pacific/Apia"],
)
async def test_every_word_for_a_day_means_the_right_one(hass, utc, freezer, zone):
    """Any start or end, seen at any time of the day."""
    await hass.config.async_set_time_zone(zone)
    hass.states.async_set("weather.example_town", "cloudy", {"supported_features": 2})
    dice = random.Random(zone)
    words = set()
    for _ in range(1500):
        now = at(0) + timedelta(minutes=dice.randrange(60 * 24 * 400))
        freezer.move_to(now)
        first = now.replace(minute=0)
        turn, raining = dice.randint(1, 100), dice.random() < 0.5
        items = [
            {
                "datetime": (first + n * HOUR).isoformat(),
                "precipitation": 2 if (n < turn) is raining else 0,
            }
            for n in range(102)
        ]
        source = RainSource(
            hass,
            None,
            "k",
            "Rain",
            {"entity_id": "weather.example_town", "ahead_hours": 48},
            Memory(),
            lambda: None,
        )
        pieces = read_forecast(items, "hourly", "mm")
        source.reader.known["last"] = Forecast("hourly", pieces, "mm", 0.0)
        found = source.page(0.0)
        if found.kind is None:
            assert first + turn * HOUR > now + 48 * HOUR
            continue
        assert found.now is raining
        change = dt_util.as_local(first + turn * HOUR)
        meant = understood(found.day, found.time, dt_util.as_local(now))
        assert meant == (change.date(), change.hour, change.minute), (now, change)
        words.add(found.day)
    assert {"", "tonight", "tomorrow"} < words


async def test_rain_for_days_has_no_end(home, weather):
    """After a week a weekday could be this one or the next."""
    weather.hours = day(9, [1] * 24 * 7 + [0] * 5)
    found = await shown(home, rain())
    assert (found.now, found.time, found.day) == (True, "", "")


@pytest.mark.parametrize(
    ("start", "moment", "word"),
    [
        (18, 9, "tonight"),
        (18, 20, "tonight"),
        (18, 26, "tonight"),
        (24, 20, "tonight"),
        (42, 9, None),
        (42, 25, ""),
        (42, 30.9, "tonight"),
    ],
)
async def test_which_night_is_tonight(hass, utc, freezer, start, moment, word):
    freezer.move_to(at(0) + moment * HOUR)
    hass.states.async_set("weather.example_town", "cloudy", {"supported_features": 4})
    data = {"entity_id": "weather.example_town", "ahead_hours": 18}
    source = RainSource(hass, None, "k", "Rain", data, Memory(), lambda: None)
    items = [
        hour(start - 12, chance=0) | {"is_daytime": True},
        hour(start, chance=90) | {"is_daytime": False},
        hour(start + 12, chance=0) | {"is_daytime": True},
    ]
    pieces = read_forecast(items, "twice_daily", "mm")
    source.reader.known["last"] = Forecast("twice_daily", pieces, "mm", 0.0)
    found = source.page(0.0)
    assert (found.day if found.kind else None) == word


@pytest.mark.parametrize(
    ("zone", "stamp"),
    [
        ("America/New_York", "2026-12-02T00:00:00+00:00"),
        ("America/Los_Angeles", "2026-12-02T00:00:00Z"),
        ("Pacific/Honolulu", "2026-12-02T00:00:00+00:00"),
        ("America/New_York", "2026-12-02T05:00:00+00:00"),
        ("America/New_York", "2026-12-02T12:00:00-05:00"),
        ("America/New_York", "2026-12-02"),
        ("Europe/Oslo", "2026-12-02T00:00:00+00:00"),
        ("Europe/Oslo", "2026-12-01T23:00:00+00:00"),
        ("Pacific/Auckland", "2026-12-02T00:00:00+00:00"),
        ("Pacific/Auckland", "2026-12-01T11:00:00+00:00"),
        ("UTC", "2026-12-02T00:00:00+00:00"),
    ],
)
async def test_whole_days_are_days_at_home(hass, zone, stamp):
    """Midnight in UTC is the evening before in America. The date is what counts."""
    await hass.config.async_set_time_zone(zone)
    (piece,) = read_forecast([{"datetime": stamp}], "daily", "mm")
    begin, end = dt_util.as_local(piece.start), dt_util.as_local(piece.end)
    assert f"{begin:%F %H:%M}" == "2026-12-02 00:00"
    assert f"{end:%F %H:%M}" == "2026-12-03 00:00"


async def test_rain_that_ends_tomorrow_or_never(home, weather):
    weather.hours = day(9, [1] * 22 + [0] * 3)
    found = await shown(home, rain())
    assert (found.now, found.time, found.day) == (True, "7:00", "tomorrow")
    weather.hours = day(9, [1] * 48)
    await home.wait(600)
    found = await seen(home)
    assert (found.now, found.time, found.day) == (True, "", "")


@pytest.mark.parametrize(
    ("condition", "kind"),
    [
        ("rainy", Falling.RAIN),
        ("pouring", Falling.RAIN),
        ("snowy", Falling.SNOW),
        ("snowy-rainy", Falling.SLEET),
        ("hail", Falling.HAIL),
        ("lightning-rainy", Falling.THUNDER),
        ("lightning", Falling.THUNDER),
        ("cloudy", Falling.RAIN),
        ("no such weather", Falling.RAIN),
        (None, Falling.RAIN),
    ],
)
async def test_what_falls(home, weather, condition, kind):
    weather.hours = [hour(9, 0), hour(10, 3, condition=condition), hour(11, 0)]
    found = await shown(home, rain())
    assert found.kind is kind
    assert found.thunder is (kind is Falling.THUNDER)


@pytest.mark.parametrize(
    ("amounts", "condition", "heavy"),
    [
        ([0.5, 1], "rainy", False),
        ([0.5, 3], "rainy", None),
        ([0.5, 9], "rainy", True),
        ([0.5, 0.5], "snowy", False),
        ([1.5, 1.5], "snowy", None),
        ([3, 1], "snowy", True),
    ],
)
async def test_how_heavy(home, weather, amounts, condition, heavy):
    weather.hours = [hour(9, 0), *day(10, amounts, condition), hour(12, 0)]
    found = await shown(home, rain())
    assert found.heavy is heavy


async def test_thunder_in_the_middle_of_rain_is_told(home, weather):
    weather.hours = [
        hour(9, 0),
        hour(10, 1, condition="rainy"),
        hour(11, 1, condition="lightning-rainy"),
        hour(12, 0),
    ]
    found = await shown(home, rain())
    assert (found.kind, found.thunder) == (Falling.RAIN, True)


# What counts


@pytest.mark.parametrize(
    ("item", "wet"),
    [
        ({"amount": 0.1, "condition": "rainy"}, False),
        ({"amount": 0.3}, True),
        ({"amount": 2, "chance": 80}, True),
        ({"amount": 2, "chance": 10}, False),
        ({"amount": 0, "chance": 90, "condition": "rainy"}, False),
        ({"chance": 50}, True),
        ({"chance": 40, "condition": "rainy"}, False),
        ({"condition": "pouring"}, True),
        ({"condition": "snowy"}, True),
        ({"condition": "lightning"}, False),
        ({"condition": "cloudy"}, False),
        ({}, False),
        ({"amount": "nan"}, False),
        ({"amount": "?", "chance": "?", "condition": "rainy"}, True),
        ({"amount": -5, "chance": 900}, False),
        ({"chance": 900}, True),
    ],
)
async def test_what_counts_as_rain(home, weather, item, wet):
    weather.hours = [hour(9, 0), hour(10, **item), hour(11, 0)]
    found = await shown(home, rain())
    assert (found is not None) is wet
    if found:
        drawing.draw(found, Style(clock="12:34"))


async def test_the_least_amount_is_a_choice(home, weather):
    weather.hours = day(9, [0, 1, 0])
    assert await shown(home, rain(least_mm=2)) is None


async def test_steps_of_six_hours_are_counted_per_hour(home, weather):
    """1.2 mm in 6 hours is 0.2 mm in an hour, which is drizzle."""
    weather.hours = [hour(9, 0), hour(12, 1.2), hour(18, 12), hour(24, 0)]
    found = await shown(home, rain())
    assert (found.time, found.amount) == ("18:00", 12)
    assert [h.hour for h in found.hours if h.counts] == [18, 19, 20]


async def test_only_a_chance(home, weather):
    weather.hours = [hour(9 + n, chance=c) for n, c in enumerate([5, 60, 80, 20])]
    found = await shown(home, rain())
    assert (found.amount, found.chance, found.time) == (None, 80, "10:00")
    assert [h.level for h in found.hours] == [0.05, 0.6, 0.8, 0.2]


async def test_inches(hass, home, utc):
    hass.config.units = US_CUSTOMARY_SYSTEM
    hass.states.async_set("sensor.a", "1")
    entity = Weather()
    entity.hours = day(9, [0, 0.2, 5.08, 0])
    await put(hass, entity)
    found = await shown(home, rain())
    assert (found.amount, found.unit, found.time) == (0.2, "in", "11:00")


# Time


async def test_met_no_leaves_out_the_current_hour(home, weather):
    """Then the hour is known from the time it was still to come."""
    weather.hours = day(9, [0, 2, 2, 0, 0])
    await shown(home, rain())
    await later(home, 3600)
    weather.hours = day(11, [2, 0, 0])
    await home.wait(1200)
    found = await seen(home)
    assert (found.now, found.time, found.amount) == (True, "12:00", 4)


@pytest.mark.parametrize(
    ("condition", "now"), [("rainy", True), ("cloudy", False), (None, False)]
)
async def test_the_current_weather_fills_the_first_hour(home, weather, condition, now):
    weather._attr_condition = condition
    weather.async_write_ha_state()
    weather.hours = day(10, [2, 0, 0])
    found = await shown(home, rain())
    assert (found.now, found.time) == (now, "11:00" if now else "10:00")


async def test_past_hours_are_dropped(home, weather):
    weather.hours = day(0, [5] * 9 + [0] * 20)
    assert await shown(home, rain()) is None


@pytest.mark.parametrize(
    ("zone", "moment", "hours", "start"),
    [
        # The hour from 2:00 to 3:00 comes twice, or not at all.
        ("Europe/Oslo", "2026-10-24T22:30+00:00", [0, 1, 2, 2, 3, 4], "4:00"),
        ("Europe/Oslo", "2026-03-28T23:30+00:00", [0, 1, 3, 4, 5, 6], "6:00"),
        ("Asia/Kolkata", "2026-12-01T09:10+00:00", [14, 15, 16, 17, 18, 19], "19:30"),
    ],
)
async def test_local_time(hass, home, weather, freezer, zone, moment, hours, start):
    await hass.config.async_set_time_zone(zone)
    moment = datetime.fromisoformat(moment)
    freezer.move_to(moment)
    first = moment.replace(minute=0)
    weather.hours = [
        {
            "datetime": (first + n * HOUR).isoformat(),
            "native_precipitation": 2 if n == 5 else 0,
        }
        for n in range(8)
    ]
    found = await shown(home, rain(ahead_hours=6))
    assert [h.hour for h in found.hours] == hours
    assert found.time == start
    assert found.day == ""


# Forecasts without hours


async def test_a_daily_forecast_tells_the_day(home, weather):
    weather._attr_supported_features = DAILY
    weather.async_write_ha_state()
    weather.days = [hour(12, 0), hour(36, 25, 70, "rainy"), hour(60, 3)]
    assert await shown(home, rain()) is None, "tomorrow is 15 hours away"
    await later(home, 4 * 3600)
    found = await seen(home)
    assert (found.day, found.time, found.hours) == ("tomorrow", "", ())
    assert (found.amount, found.chance, found.heavy) == (25, 70, True)
    await later(home, 12 * 3600)
    assert (await seen(home)).day == ""


async def test_a_day_with_drizzle_is_dry(home, weather):
    weather._attr_supported_features = DAILY
    weather.async_write_ha_state()
    weather.days = [hour(12, 0.8)]
    assert await shown(home, rain()) is None


async def test_days_and_nights(home, weather):
    weather._attr_supported_features = TWICE | DAILY
    weather.async_write_ha_state()
    weather.halves = [
        hour(6, chance=10) | {"is_daytime": True},
        hour(18, chance=70, condition="lightning-rainy") | {"is_daytime": False},
        hour(30, chance=10) | {"is_daytime": True},
    ]
    found = await shown(home, rain())
    assert (found.day, found.chance, found.kind) == ("tonight", 70, Falling.THUNDER)
    assert set(weather.asked) == {"twice_daily"}


async def test_hours_go_before_days(home, weather):
    weather._attr_supported_features = HOURLY | DAILY
    weather.async_write_ha_state()
    weather.days = [hour(12, 9)]
    weather.hours = []
    assert (await shown(home, rain())).amount == 9, "better than nothing"
    weather.hours = day(9, [0, 2, 0])
    await home.wait(600)
    assert (await seen(home)).time == "10:00"
    weather.hours = None
    await home.wait(600)
    assert (await seen(home)).time == "10:00", "days do not replace known hours"


# Odd forecasts and entities that are away


@pytest.mark.parametrize(
    "hours",
    [
        None,
        [],
        [{"datetime": "soon", "native_precipitation": 5}],
        [{"datetime": None}, {"datetime": 5}],
        day(0, [5, 5]),
    ],
)
async def test_nothing_usable(hass, home, weather, hours, caplog):
    weather.hours = hours
    assert await shown(home, rain()) is None
    with pytest.raises(ServiceValidationError, match="nothing to show"):
        await act(hass, "show_page", page="Rain")
    assert "cannot be shown" not in caplog.text


async def test_odd_items_do_not_hide_the_good_ones(home, weather):
    weather.hours = [
        hour(11, 0),
        {"datetime": "nonsense"},
        hour(10, 2),
        hour(10, 2),
        hour(9, 0),
        {"datetime": "2026-12-01T12:00:00", "native_precipitation": 0},
    ]
    found = await shown(home, rain())
    assert (found.time, found.amount) == ("10:00", 2)


async def test_an_entity_that_comes_late(hass, home, utc):
    hass.states.async_set("sensor.a", "1")
    assert await shown(home, rain(), seconds=300) is None
    entity = Weather()
    entity.hours = day(9, [0, 2, 0])
    await put(hass, entity)
    assert (await seen(home)).time == "10:00"


async def test_a_short_outage_does_not_hide_the_rain(home, weather):
    weather.hours = day(9, [0] * 9 + [2] * 5 + [0] * 30)
    await shown(home, rain())
    weather._attr_available = False
    weather.async_write_ha_state()
    asked = len(weather.asked)
    await later(home, 5 * 3600)
    assert (await seen(home)).time == "18:00"
    await later(home, 3600)
    assert await seen(home) is None, "after 6 hours nobody knows"
    assert len(weather.asked) == asked
    weather._attr_available = True
    weather.async_write_ha_state()
    assert (await seen(home)).time == "18:00", "at once when it is back"


async def test_a_state_that_is_unknown_may_have_a_forecast(home, weather):
    weather._attr_condition = None
    weather.async_write_ha_state()
    weather.hours = day(9, [0, 2, 0])
    assert (await shown(home, rain())).time == "10:00"


async def test_errors_are_logged_once_and_tried_again(home, weather, caplog):
    weather.error = HomeAssistantError("no answer")
    assert await shown(home, rain(), seconds=600) is None
    assert 9 <= len(weather.asked) <= 12
    assert caplog.text.count("could not read the forecast") == 1
    assert "no answer" not in caplog.text, "it could name the town"
    weather.error = None
    weather.hours = day(9, [0, 2, 0])
    assert (await seen(home, 90)).time == "10:00"


async def test_a_slow_forecast_holds_nothing_up(home, weather):
    """It is given up after a minute, and asked again."""
    assert await shown(home, rain()) is None
    weather.gate = asyncio.Event()
    weather.hours = day(9, [0, 2, 0])
    asked, start = len(weather.asked), home.clock.now()
    found = await seen(home, 1200)
    weather.gate.set()
    assert found is None
    assert any(isinstance(p, SensorPage) for p in home.seen_since(start))
    assert len(weather.asked) - asked <= 11
    assert (await seen(home, 90)).time == "10:00"


async def test_it_asks_and_draws_only_now_and_then(home, weather):
    weather.hours = day(9, [0, 0, 0, 2, 2] + [0] * 30)
    await home.set_up(rain(), show_clock=False)
    start, asked = home.clock.now(), len(weather.asked)
    await home.wait(4 * 3600)
    assert 22 <= len(weather.asked) - asked <= 25
    times = [
        upload.at
        for upload in home.panel.uploads
        if upload.at > start and upload.frames[0] in home.painter.stills
    ]
    assert len(times) <= 5 + 1, "once an hour, and when rain is about to start"
    assert all(b - a >= 5 for a, b in pairwise(times))


async def test_a_reload_keeps_the_forecast(hass, home, weather):
    weather.hours = day(9, [0, 2, 0])
    await shown(home, rain())
    weather.error = HomeAssistantError("no answer")
    hass.config_entries.async_update_entry(home.entry, options={"page_seconds": 9})
    await hass.async_block_till_done()
    assert (await seen(home)).time == "10:00"


# Asked for, conditions, forms and files


async def test_show_page_when_dry(hass, home, weather):
    weather.hours = day(9, [0, 0.1] + [0] * 30)
    assert await shown(home, rain()) is None
    await act(hass, "show_page", page="rain", duration=10)
    await home.wait(4)
    assert (home.page.kind, home.page.dry_hours) == (None, 12)
    assert not any(h.counts for h in home.page.hours)


async def test_dry_only_as_far_as_the_forecast_goes(hass, home, weather):
    weather.hours = day(9, [0] * 5)
    await shown(home, rain())
    await act(hass, "show_page", page="rain", duration=10)
    await home.wait(4)
    assert (home.page.dry_hours, len(home.page.hours)) == (5, 5)


async def test_condition_of_the_page(hass, home, weather):
    hass.states.async_set("input_boolean.film", "on")
    weather.hours = day(9, [0, 2, 0])
    settings = {"show_entity": "input_boolean.film", "show_states": ["off"]}
    assert await shown(home, rain(**settings)) is None


def suggested(flow):
    return {
        str(key): (key.description or {}).get("suggested_value")
        for key in flow["data_schema"].schema
    }


async def test_rain_page_flow_and_change(hass, home, utc):
    lean = Weather(DAILY)
    lean._attr_name, lean._attr_unique_id = "A daily one", "daily"
    bare = Weather(WeatherEntityFeature(0))
    bare._attr_name, bare._attr_unique_id = "A bare one", "bare"
    await put(hass, bare, lean, Weather())
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    assert "rain" in flow["menu_options"]
    flow = await step(hass, flow, {"next_step_id": "rain"})
    given = suggested(flow)
    assert given["title"] == "Rain"
    assert given["entity_id"] == "weather.example_town", "it knows the hours"
    data = {"title": " ", "entity_id": "weather.example_town", "when": {}}
    bad = await step(hass, flow, data)
    assert bad["errors"] == {"title": "title_needed"}
    data |= {"title": "Umbrella"}
    bad = await step(hass, flow, data | {"entity_id": "weather.a_bare_one"})
    assert bad["errors"] == {"entity_id": "no_forecast"}
    result = await step(hass, flow, data)
    assert result["title"] == "Umbrella"
    assert result["data"] == {
        "kind": "rain",
        "entity_id": "weather.example_town",
        "how_often": "round",
        "ahead_hours": 3,
        "least_mm": 0.3,
    }
    await hass.async_block_till_done()

    (key,) = home.entry.subentries
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    assert flow["step_id"] == "rain"
    assert suggested(flow)["least_rain"] == 0.3
    change = {"ahead_hours": 24, "least_rain": 1, "when": {"dwell": 12}}
    result = await step(hass, flow, data | change)
    assert result["reason"] == "reconfigure_successful"
    assert home.entry.subentries[key].data == {
        "kind": "rain",
        "entity_id": "weather.example_town",
        "ahead_hours": 24,
        "least_mm": 1.0,
        "how_often": "round",
        "dwell": 12,
    }
    await hass.async_block_till_done()


async def test_rain_page_in_inches_keeps_its_numbers(hass, home, weather):
    hass.config.units = US_CUSTOMARY_SYSTEM
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    flow = await step(hass, flow, {"next_step_id": "rain"})
    data = {"title": "Rain", "entity_id": "weather.example_town", "when": {}}
    result = await step(hass, flow, data)
    assert result["data"]["least_mm"] == 0.254
    await hass.async_block_till_done()
    (key,) = home.entry.subentries
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    assert suggested(flow)["least_rain"] == 0.01


async def test_rain_page_needs_a_weather_entity(hass, home):
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    result = await step(hass, flow, {"next_step_id": "rain"})
    assert result["reason"] == "no_weather"


async def test_renamed_and_missing_weather_entity(hass, home, weather):
    weather.hours = day(9, [0, 2, 0])
    await shown(home, rain())
    er.async_get(hass).async_update_entity(
        "weather.example_town", new_entity_id="weather.elsewhere"
    )
    await hass.async_block_till_done()
    subentry = next(s for s in home.entry.subentries.values() if s.title == "Rain")
    assert subentry.data["entity_id"] == "weather.elsewhere"
    assert (await seen(home)).time == "10:00"
    await weather.async_remove()
    hass.states.async_remove("weather.elsewhere")
    await fire(hass, home, 130)
    (issue,) = ir.async_get(hass).issues.values()
    assert issue.translation_placeholders["entity_id"] == "weather.elsewhere"


async def test_nothing_tells_the_town(hass, home, weather, caplog):
    caplog.set_level(logging.DEBUG, logger="custom_components.pixoo_claude")
    weather.hours = day(9, [0, 2, 0])
    await shown(home, rain())
    result = json.dumps(await async_get_config_entry_diagnostics(hass, home.entry))
    assert '"RainPage"' in result
    assert "example_town" not in result
    assert "sensor.a" in result, "other entities are of use"
