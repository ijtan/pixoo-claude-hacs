"""The rain map on the panel: when it is there, the form, repairs and privacy.

The radar service is invented, and so is all rain. Home is Singapore.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

import pytest

from custom_components.pixoo_claude import drawing, rainradar
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.mapview import View
from custom_components.pixoo_claude.pixelkit.model import (
    RainMapPage,
    RainPage,
    SensorPage,
    Style,
)
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from .conftest import page, sensor
from .test_entities import act, fire
from .test_flows import add, step
from .test_rain import Weather, day, put, rain, suggested
from .test_rainmap import FAR, NEAR, Service, add_sensors, strike

HOME = (1.35, 103.82)


@pytest.fixture
async def radar(hass, clock, aioclient_mock, monkeypatch):
    """Return the service, for a home that a radar sees."""
    await hass.config.async_update(latitude=HOME[0], longitude=HOME[1], time_zone="UTC")
    monkeypatch.setattr(rainradar.random, "uniform", lambda a, b: 0.0)
    hass.states.async_set("sensor.a", "1")
    return Service(hass, aioclient_mock, View(HOME, 30))


def rain_map(**data):
    return page("Rain map", "rain_map", **{"near_km": 30.0, "lightning": False, **data})


def is_busy(home):
    return any(
        source.reader._reading or (source._ground_asked and source._ground is None)
        for source in home.entry.runtime_data.director._rain_maps.values()
    )


def issues(hass):
    """Return the repairs of this integration."""
    found = ir.async_get(hass).issues.values()
    return [issue for issue in found if issue.domain == "pixoo_claude"]


async def rest(home):
    """Let the work in the background finish. It takes real time."""
    for _ in range(2000):
        if not is_busy(home):
            return
        await asyncio.to_thread(time.sleep, 0.002)
    raise AssertionError("the radar is never read")


async def watch(home, seconds, every=4):
    """Let time pass. Return the reasons for which the rain map was shown."""
    end = home.clock.now() + seconds
    reasons = []
    await rest(home)
    while (left := end - home.clock.now()) > 0:
        await home.clock.advance(min(every, left))
        await rest(home)
        slot = home.entry.runtime_data.controller.shown
        reason = slot.reason if slot and isinstance(slot.page, RainMapPage) else ""
        if not reasons or reasons[-1] != reason:
            reasons.append(reason)
    return [reason for reason in reasons if reason]


async def test_hidden_while_dry_and_in_front_once(home, radar):
    """Then it has its turns for as long as rain is near."""
    radar.clouds = (FAR,)
    await home.set_up(rain_map(dwell=20), sensor("sensor.a"))
    assert await watch(home, 600) == []
    radar.clouds = (NEAR,)
    reasons = await watch(home, 900)
    assert reasons[0] == "rain_near"
    assert len(reasons) > 5
    assert set(reasons[1:]) == {"turn"}
    radar.clouds = (FAR,)
    await watch(home, 700)
    assert await watch(home, 600) == []


async def test_an_old_picture_goes_without_a_storm_of_looks(home, radar):
    """The moment when it gets too old is looked at once, not again and again."""
    radar.clouds = (NEAR,)
    await home.set_up(rain_map(), sensor("sensor.a"))
    await watch(home, 60)
    radar.error = (500, {})
    director = home.entry.runtime_data.director
    looks = []
    scene = director.scene
    director.scene = lambda now: looks.append(now) or scene(now)
    await watch(home, 2400, every=30)
    assert isinstance(home.page, SensorPage)
    assert len(looks) < 1500


async def test_only_when_something_happens(home, radar):
    radar.clouds = (FAR,)
    await home.set_up(rain_map(how_often="events"), sensor("sensor.a"))
    await watch(home, 60)
    radar.clouds = (NEAR,)
    assert await watch(home, 1800) == ["rain_near"]


async def test_rain_from_the_start_waits_for_its_turn(home, radar):
    radar.clouds = (NEAR,)
    await home.set_up(rain_map(), sensor("sensor.a"))
    assert set(await watch(home, 120)) == {"turn"}


async def test_an_alert_goes_first(hass, home, radar):
    radar.clouds = (FAR,)
    await home.set_up(rain_map(how_often="events"), sensor("sensor.a", critical=50))
    await watch(home, 290)
    hass.states.async_set("sensor.a", "80")
    radar.clouds = (NEAR,)
    start = home.clock.now()
    assert await watch(home, 420) == ["rain_near"]
    first = home.seen_since(start)[0]
    assert isinstance(first, SensorPage)


# The same rain on two pages


async def shown_in_front(home, seconds):
    """Return the pages that came in front for rain, by their reason."""
    found = []
    end = home.clock.now() + seconds
    while home.clock.now() < end:
        await home.clock.advance(6)
        await rest(home)
        slot = home.entry.runtime_data.controller.shown
        if slot and slot.event and (not found or found[-1] != slot.reason):
            found.append(slot.reason)
    return found


async def test_the_forecast_told_of_it_already(hass, home, radar):
    """The rain page came in front, so the map only has its turns."""
    weather = Weather()
    weather.hours = day(9, [0, 0, 2, 2, 2, 0, 0, 0])
    await put(hass, weather)
    radar.clouds = (FAR,)
    await home.set_up(rain(ahead_hours=3), rain_map(), sensor("sensor.a"))
    found = await shown_in_front(home, 1.4 * 3600)
    assert found == ["rain"]
    radar.clouds = (NEAR,)
    start = home.clock.now()
    assert await shown_in_front(home, 1800) == []
    kinds = {type(item) for item in home.seen_since(start)}
    assert kinds == {RainPage, RainMapPage, SensorPage}, "both have their turns"


async def test_the_radar_saw_it_first(hass, home, radar):
    """A shower that no forecast knew: the map comes, and the rain page does not."""
    weather = Weather()
    weather.hours = day(9, [0] * 12)
    await put(hass, weather)
    radar.clouds = (FAR,)
    await home.set_up(rain(ahead_hours=3), rain_map(), sensor("sensor.a"))
    await shown_in_front(home, 60)
    radar.clouds = (NEAR,)
    assert await shown_in_front(home, 1200) == ["rain_near"]
    weather.hours = day(9, [0, 2, 2, 0, 0, 0, 0, 0])
    assert await shown_in_front(home, 1200) == []


# Lightning


async def test_lightning_has_turns_and_is_never_in_front(hass, home, radar):
    add_sensors(hass)
    await home.set_up(rain_map(lightning=True), sensor("sensor.a"))
    assert await watch(home, 60) == []
    for east in (20, 9, 1):
        strike(hass, east, 0)
        assert set(await watch(home, 60)) == {"turn"}
    shown = [p for p in home.seen_since(0) if isinstance(p, RainMapPage)][-1]
    assert (shown.distance, shown.strike_distance) == (None, 1)
    await watch(home, 900)
    assert await watch(home, 120) == [], "a quarter of an hour later it is over"


async def test_far_strikes_do_not_wake_the_panel(hass, home, radar):
    add_sensors(hass)
    await home.set_up(rain_map(lightning=True), sensor("sensor.a"))
    await watch(home, 60)
    count = len(home.panel.uploads)
    for east in range(200, 260):
        strike(hass, east, 0)
        await home.wait(1)
    assert len(home.panel.uploads) - count <= 1
    assert "sensor.lightning_distance" not in (
        home.entry.runtime_data.director.entity_ids
    )


async def test_sensors_that_come_later(hass, home, radar):
    await home.set_up(rain_map(lightning=True), sensor("sensor.a"))
    await watch(home, 30)
    add_sensors(hass)
    await watch(home, 610, every=10)
    strike(hass, 12, 0)
    assert await watch(home, 60)


# Asked for, conditions, reload


async def test_show_page_while_it_is_dry(hass, home, radar):
    await home.set_up(rain_map(), sensor("sensor.a"))
    await watch(home, 30)
    await act(hass, "show_page", page="rain map", duration=10)
    await watch(home, 4)
    assert isinstance(home.page, RainMapPage)
    assert home.page.distance is None


async def test_a_condition_hides_it(hass, home, radar):
    hass.states.async_set("input_boolean.map", "off")
    condition = {
        "condition": "state",
        "entity_id": "input_boolean.map",
        "state": "on",
    }
    radar.clouds = (FAR,)
    await home.set_up(rain_map(only_if=[condition]), sensor("sensor.a"))
    await watch(home, 60)
    radar.clouds = (NEAR,)
    assert await watch(home, 900) == []
    hass.states.async_set("input_boolean.map", "on")
    assert set(await watch(home, 60)) == {"turn"}


async def test_nobody_is_asked_while_the_panel_is_off(hass, home, radar):
    """Also not when a state changes. Soon after it is on, the map is up to date."""
    radar.clouds = (FAR,)
    await home.set_up(rain_map(), sensor("sensor.a"))
    await watch(home, 60)
    light = {"entity_id": "light.panel_screen"}
    await hass.services.async_call("light", "turn_off", light, blocking=True)
    await watch(home, 10)
    asked = len(radar.asked)
    for number in range(20):
        hass.states.async_set("sensor.a", str(number))
        await watch(home, 120, every=60)
    assert len(radar.asked) == asked
    radar.clouds = (NEAR,)
    await hass.services.async_call("light", "turn_on", light, blocking=True)
    assert await watch(home, 120)


async def test_a_reload_asks_for_nothing_new(hass, home, radar):
    radar.clouds = (NEAR,)
    await home.set_up(rain_map(), sensor("sensor.a"))
    await watch(home, 60)
    asked = len(radar.asked)
    assert await hass.config_entries.async_reload(home.entry.entry_id)
    assert set(await watch(home, 60)) == {"turn"}
    assert len(radar.asked) - asked <= 1


async def test_the_real_renderer_takes_it(hass, home, radar):
    radar.clouds = (NEAR,)
    await home.set_up(rain_map(), sensor("sensor.a"))
    await watch(home, 30)
    shown = next(p for p in home.seen_since(0) if isinstance(p, RainMapPage))
    frames = await drawing.page_drawer(hass)(shown, Style())
    assert len(frames.still) == 64 * 64 * 3


# When something is wrong


async def test_a_radar_that_is_gone_becomes_a_repair_and_heals(hass, home, radar):
    """All other pages go on."""
    radar.error = (404, {})
    await home.set_up(rain_map(), sensor("sensor.a"))
    await watch(home, 80000, every=900)
    await fire(hass, home, 130)
    assert not issues(hass)
    await watch(home, 10000, every=900)
    await fire(hass, home, 130)
    (issue,) = issues(hass)
    assert issue.translation_key == "radar_away"
    assert issue.translation_placeholders == {"title": "Rain map", "panel": "Panel"}
    assert isinstance(home.page, SensorPage)
    radar.error = None
    await watch(home, 3700, every=60)
    assert not issues(hass)


async def test_nothing_tells_where_home_is(hass, home, radar, caplog):
    caplog.set_level(logging.DEBUG, logger="custom_components.pixoo_claude")
    add_sensors(hass)
    radar.clouds = (NEAR,)
    await home.set_up(rain_map(lightning=True), sensor("sensor.a"))
    strike(hass, 12, 0)
    await watch(home, 60)
    radar.error = (500, {})
    await watch(home, 3600, every=30)
    result = await async_get_config_entry_diagnostics(hass, home.entry)
    assert [set(item) for item in result["rain_maps"]] == [
        {"radar_age_s", "radar_covers_home", "failures_in_a_row"}
    ]
    said = json.dumps(result) + "".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.pixoo_claude")
    )
    secrets = ("1.35", "103.8", "/7/", "/100/", "ground", "echoes")
    assert [secret for secret in secrets if secret in said] == []


# The form


async def open_form(hass, home):
    flow = await add(hass, home.entry, "page")
    assert "rain_map" in flow["menu_options"]
    return await step(hass, flow, {"next_step_id": "rain_map"})


def defaults(flow):
    return {
        str(key): key.default()
        for key in flow["data_schema"].schema
        if callable(getattr(key, "default", None))
    }


async def test_flow_and_change(hass, home, radar):
    await home.set_up()
    flow = await open_form(hass, home)
    assert flow["description_placeholders"]["rainviewer"].startswith("https://")
    assert defaults(flow)["near_distance"] == 30
    assert defaults(flow)["lightning"] is False, "there is no Blitzortung"
    data = {"title": " ", "near_distance": 30, "lightning": False, "when": {}}
    bad = await step(hass, flow, data)
    assert bad["errors"] == {"title": "title_needed"}
    data["title"] = "Umbrella"
    bad = await step(hass, flow, data | {"lightning": True})
    assert bad["errors"] == {"lightning": "no_lightning"}
    result = await step(hass, flow, data)
    assert result["data"] == {
        "kind": "rain_map",
        "near_km": 30.0,
        "lightning": False,
        "how_often": "round",
    }
    await hass.async_block_till_done()

    add_sensors(hass)
    (key,) = home.entry.subentries
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    assert flow["step_id"] == "rain_map"
    assert suggested(flow)["near_distance"] == 30
    assert suggested(flow)["lightning"] is False, "a choice stays"
    change = {"near_distance": 50, "lightning": True, "when": {"dwell": 12}}
    result = await step(hass, flow, data | change)
    assert result["reason"] == "reconfigure_successful"
    assert home.entry.subentries[key].data == {
        "kind": "rain_map",
        "near_km": 50.0,
        "lightning": True,
        "how_often": "round",
        "dwell": 12,
    }
    await hass.async_block_till_done()


async def test_flow_with_lightning(hass, home, radar):
    add_sensors(hass)
    await home.set_up()
    assert defaults(await open_form(hass, home))["lightning"] is True


async def test_flow_in_miles(hass, home, radar):
    hass.config.units = US_CUSTOMARY_SYSTEM
    await home.set_up()
    flow = await open_form(hass, home)
    assert defaults(flow)["near_distance"] == 20
    data = {"title": "Rain map", "near_distance": 20, "lightning": False, "when": {}}
    result = await step(hass, flow, data)
    assert result["data"]["near_km"] == 32.187
    await hass.async_block_till_done()
    (key,) = home.entry.subentries
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    assert suggested(flow)["near_distance"] == 20


async def test_flow_where_no_radar_is_listed(hass, home, radar):
    """One word of warning, and the page can be added all the same."""
    radar.covered = False
    await home.set_up()
    flow = await open_form(hass, home)
    data = {"title": "Rain map", "near_distance": 30, "lightning": False, "when": {}}
    warned = await step(hass, flow, data)
    assert warned["errors"] == {"base": "no_radar"}
    result = await step(hass, flow, data)
    assert result["data"]["kind"] == "rain_map"


async def test_flow_while_the_service_is_away(hass, home, radar):
    """Nobody knows, so nothing false is said."""
    radar.error = (500, {})
    await home.set_up()
    flow = await open_form(hass, home)
    data = {"title": "Rain map", "near_distance": 30, "lightning": False, "when": {}}
    result = await step(hass, flow, data)
    assert result["data"]["kind"] == "rain_map"


# The clock, the list of what radars see, and a panel that was off


async def test_a_clock_that_was_behind(home, radar):
    """A Raspberry Pi without internet starts with an old time."""
    radar.clouds = (NEAR,)
    radar.time = (dt_util.utcnow().timestamp() + 8 * 3600) // 600 * 600
    await home.set_up(rain_map(), sensor("sensor.a"))
    assert await watch(home, 120) == []
    radar.time = None
    assert await watch(home, 900)


async def test_without_the_list_of_what_radars_see(home, radar):
    """It is only a hint, so rain is shown all the same."""
    radar.clouds = (NEAR,)
    radar.no_list = True
    await home.set_up(rain_map(), sensor("sensor.a"))
    assert await watch(home, 300)


async def test_rain_that_left_while_it_waited_is_no_news(hass, home, radar):
    """A critical message covered all of it."""
    radar.clouds = (FAR,)
    await home.set_up(rain_map(how_often="events"), sensor("sensor.a"))
    await watch(home, 700)
    await act(
        hass,
        "show_message",
        title="Leak",
        text="Now",
        severity="critical",
        duration=1500,
    )
    radar.clouds = (NEAR,)
    assert await watch(home, 650) == []
    radar.clouds = (FAR,)
    assert await watch(home, 1800) == []


async def test_a_night_with_the_panel_off_is_no_day_without_answer(hass, home, radar):
    """Nobody asked, so nobody failed to answer."""
    radar.error = (500, {})
    await home.set_up(rain_map(), sensor("sensor.a"))
    await watch(home, 300)
    reader = next(iter(home.entry.runtime_data.director._rain_maps.values())).reader
    light = {"entity_id": "light.panel_screen"}
    await hass.services.async_call("light", "turn_off", light, blocking=True)
    await watch(home, 90000, every=900)
    await hass.services.async_call("light", "turn_on", light, blocking=True)
    await watch(home, 120)
    assert reader._failures > 2
    assert not reader.is_gone(home.clock.now())
