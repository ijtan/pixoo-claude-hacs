"""Pages that come and go by themselves, all on one panel."""

from itertools import pairwise
import json

import pytest

from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.pixelkit.model import (
    ClockPage,
    OverheadPage,
    PhotoPage,
    RadarPage,
    RainPage,
    SensorPage,
    WeatherPage,
)

from .conftest import page, sensor
from .test_entities import act
from .test_flights import Plane, Sky, flights
from .test_photos import (
    SECRET,
    STILL,
    album,
    gallery,  # noqa: F401 - a fixture
    rest,
    shown,
    watch,
)
from .test_rain import Weather, day, later, put, rain

# ruff: noqa: F811


@pytest.fixture
async def weather(hass, gallery):
    """Return a weather entity next to the photos. It is 9:00."""
    await hass.config.async_set_time_zone("UTC")
    entity = Weather()
    entity.hours = day(9, [0] * 48)
    await put(hass, entity)
    return entity


def shown_times(home, kind):
    """Return when each turn of a kind of page began."""
    found, before = [], None
    for upload in home.panel.uploads:
        now = type(home.painter.pages[upload.frames[0]])
        if now is kind and before is not kind:
            found.append(upload.at)
        before = now
    return found


def kinds(home, since):
    return {type(page) for page in home.seen_since(since)}


async def test_photos_make_room_for_rain(home, gallery, weather):
    """Rain from 11:00 to 12:00, one hour ahead, and photos for when it is dry."""
    gallery.add(*range(6))
    weather.hours = day(9, [0, 0, 2] + [0] * 40)
    await home.set_up(rain(ahead_hours=1), album(photos_when="when_idle"), **STILL)
    await watch(home, 60)
    start = home.clock.now()
    await watch(home, 60)
    assert kinds(home, start) == {PhotoPage}, "a dry page is no reason to stop"
    before = shown(home, gallery)[-1]

    for hours, now in ((1, False), (1, True)):
        await later(home, hours * 3600)
        await watch(home, 10)
        start = home.clock.now()
        await watch(home, 60)
        assert isinstance(home.page, RainPage)
        assert home.page.now is now
        assert kinds(home, start) <= {RainPage}

    await later(home, 3600)
    await watch(home, 10)
    start = home.clock.now()
    await watch(home, 60)
    assert kinds(home, start) == {PhotoPage}
    assert shown(home, gallery, start)[0] != before


@pytest.mark.parametrize("often", ["minutes", "round"])
async def test_photos_fill_the_time_between_two_clocks(home, gallery, weather, often):
    """A clock always has something to show, but does not count while it waits."""
    gallery.add(*range(6))
    clock = page("Clock", "clock", how_often=often, every_minutes=5)
    outlook = page(
        "Weather",
        "weather",
        entity_id="weather.example_town",
        how_often="minutes",
        every_minutes=60,
    )
    await home.set_up(clock, outlook, album(how_often="idle"), page_seconds=10, **STILL)
    await watch(home, 1000)
    if often == "round":
        assert kinds(home, 0) == {ClockPage, WeatherPage}, "the clock is always there"
        return
    times = shown_times(home, ClockPage)
    assert len(times) == 4
    assert all(300 <= b - a <= 311 for a, b in pairwise(times))
    assert len(set(shown(home, gallery))) == 6
    assert kinds(home, 0) == {ClockPage, WeatherPage, PhotoPage}


async def test_a_hidden_clock_wakes_nobody(hass, home):
    hass.states.async_set("input_boolean.night", "on")
    hidden = {"condition": "state", "entity_id": "input_boolean.night", "state": "off"}
    clock = page("Clock", "clock", how_often="minutes", only_if=[hidden])
    hass.states.async_set("sensor.a", "1")
    await home.set_up(clock, sensor("sensor.a"), **STILL)
    await home.wait(90)
    director, count = home.entry.runtime_data.director, 0
    original = director.scene

    def scene(now):
        nonlocal count
        count += 1
        return original(now)

    director.scene = scene
    await home.wait(600)
    assert count < 40


async def test_dry_does_not_stand_in_for_photos(home, gallery, weather):
    gallery.add(1, 2)
    gallery.away = "raises"
    await home.set_up(rain(), album(photos_when="when_idle"), **STILL)
    await watch(home, 20)
    assert home.panel.channel == 1, "there is nothing to show"
    gallery.away = None
    await watch(home, 60)
    assert isinstance(home.page, PhotoPage)


@pytest.mark.parametrize("when", ["when_idle", "in_turn"])
async def test_an_aircraft_covers_a_photo(hass, home, gallery, when):
    gallery.add(*range(6))
    sky = Sky(hass, home)
    await home.set_up(flights(sky), album(photos_when=when, dwell=600), **STILL)
    await watch(home, 10)
    assert isinstance(home.page, PhotoPage)
    before = shown(home, gallery)[-1]
    sky.planes = [Plane("ZZ1", -3 - 0.129 * sky.now, 0, 90)]
    # It is overhead before the radar gets a turn.
    for _ in range(40):
        await sky.fly(1, every=1)
        await rest(home)
        if isinstance(home.page, OverheadPage):
            break
    assert isinstance(home.page, OverheadPage)
    sky.planes = []
    await sky.fly(20)
    await watch(home, 30)
    assert isinstance(home.page, PhotoPage)
    assert shown(home, gallery)[-1] != before


async def test_radar_goes_before_photos_that_wait(hass, home, gallery):
    gallery.add(*range(6))
    sky = Sky(hass, home)
    await home.set_up(flights(sky), album(photos_when="when_idle"), **STILL)
    await watch(home, 10)
    assert isinstance(home.page, PhotoPage)
    sky.planes = [Plane("ZZ1", -20, 30, 90, knots=0)]
    await sky.fly(20)
    start = home.clock.now()
    await sky.fly(40)
    assert kinds(home, start) <= {RadarPage}
    assert isinstance(home.page, RadarPage)


async def test_an_alert_covers_a_photo_and_goes(hass, home, gallery, weather):
    gallery.add(*range(6))
    await home.set_up(
        rain(),
        album(dwell=300),
        sensor("sensor.a", critical=50),
        alert_seconds=20,
        page_seconds=5,
        **STILL,
    )
    await watch(home, 10)
    while not isinstance(home.page, PhotoPage):
        await watch(home, 2)
    await home.state("sensor.a", 60)
    assert isinstance(home.page, SensorPage)
    assert home.page.highlight
    await watch(home, 25)
    assert isinstance(home.page, PhotoPage), "the turn it interrupted"
    assert not any(isinstance(page, RainPage) for page in home.seen_since(0))


async def test_dots_count_what_is_in_the_rotation(home, gallery, weather):
    """Photos have no dots, but the others must leave a place for them."""
    styles = {}
    painter = type(home.painter).__call__

    async def draw(self, page, style):
        styles.setdefault(type(page), set()).add((style.page_index, style.page_count))
        return await painter(self, page, style)

    type(home.painter).__call__ = draw
    try:
        gallery.add(*range(6))
        weather.hours = day(9, [0, 2, 0])
        await home.set_up(
            rain(), album(), sensor("sensor.a"), page_dots=True, page_seconds=8, **STILL
        )
        await watch(home, 60)
        styles.clear()
        await watch(home, 60)
        assert styles == {RainPage: {(0, 3)}, PhotoPage: {(1, 3)}, SensorPage: {(2, 3)}}
        weather.hours = day(9, [0] * 5)
        await watch(home, 620)
        styles.clear()
        await watch(home, 60)
        assert styles == {PhotoPage: {(0, 2)}, SensorPage: {(1, 2)}}
    finally:
        type(home.painter).__call__ = painter


@pytest.mark.parametrize("fault", ["page_shown", "next_change", "hurry"])
async def test_a_fault_with_photos_stops_no_other_page(
    hass, home, gallery, monkeypatch, fault
):
    def broken(*_args):
        raise ValueError("something")

    monkeypatch.setattr(
        f"custom_components.pixoo_claude.photos.PhotoSource.{fault}", broken
    )
    gallery.add(*range(6))
    hass.states.async_set("sensor.b", "2")
    await home.set_up(
        album(), sensor("sensor.a"), sensor("sensor.b"), bars_per_page=1, page_seconds=8
    )
    await watch(home, 60)
    await act(hass, "next_page")
    start = home.clock.now()
    await watch(home, 60)
    assert len({p for p in home.seen_since(start) if isinstance(p, SensorPage)}) == 2


async def test_each_can_be_asked_for(hass, home, gallery, weather):
    gallery.add(*range(6))
    await home.set_up(rain(), album(photos_when="when_idle"), sensor("sensor.a"))
    await rest(home)
    for name, kind in (("rain", RainPage), ("photos", PhotoPage)):
        await act(hass, "show_page", page=name, duration=10)
        await watch(home, 6)
        assert isinstance(home.page, kind)


async def test_diagnostics_hide_the_town_and_the_album(hass, home, gallery, weather):
    gallery.add(*range(3))
    await home.set_up(rain(), album(), sensor("sensor.a"))
    await watch(home, 20)
    result = json.dumps(await async_get_config_entry_diagnostics(hass, home.entry))
    assert {'"RainPage"', '"PhotoPage"'} <= {
        json.dumps(page["kind"]) for page in json.loads(result)["pages"]
    }
    for private in (SECRET, "fake_album", "example_town"):
        assert private not in result
    assert "sensor.a" in result
