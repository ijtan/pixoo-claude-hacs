"""One test for each fault found in version 1. The names follow the audit."""

import asyncio

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude.pixelkit.model import SensorPage, Severity
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.helpers import entity_registry as er

from .conftest import HOST, sensor
from .fakes import settle


def usage_entity(hass, key, *, account="acc", disabled=None, state=None):
    entry = hass.config_entries.async_get_entry(account)
    if entry is None:
        entry = MockConfigEntry(domain="hass_claude_usage", entry_id=account)
        entry.add_to_hass(hass)
    entity_id = (
        er.async_get(hass)
        .async_get_or_create(
            "sensor",
            "hass_claude_usage",
            f"{account}_{key}",
            config_entry=entry,
            disabled_by=disabled,
        )
        .entity_id
    )
    if state is not None:
        hass.states.async_set(entity_id, state)
    return entity_id


async def test_b1_new_address_is_used_at_once(hass, home):
    await home.set_up(sensor("sensor.a"))
    await home.state("sensor.a", 1)
    flow = await home.entry.start_reconfigure_flow(hass)
    await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"ip_address": "192.0.2.99"}
    )
    await hass.async_block_till_done()
    count = len(home.panel.hosts)
    await home.state("sensor.a", 2)
    assert set(home.panel.hosts[:2]) == {HOST}
    assert set(home.panel.hosts[count:]) == {"192.0.2.99"}


async def test_b2_reload_during_a_push_never_gives_two_writers(hass, home):
    await home.set_up(sensor("sensor.a"))
    home.panel.latency = asyncio.Event().wait
    hass.states.async_set("sensor.a", "1")
    await home.wait(6)
    assert home.panel.in_flight == 1
    reload = asyncio.ensure_future(
        hass.config_entries.async_reload(home.entry.entry_id)
    )
    home.panel.latency = None  # only the request that already hangs keeps hanging
    await home.wait(4)
    assert await reload
    await home.wait(10)
    # The fake panel records a violation when two requests overlap.
    assert home.panel.violations == []
    assert home.page.readings[0].value == 1


async def test_b2_nothing_is_sent_after_unload(hass, home):
    await home.set_up(sensor("sensor.a", critical=50.0))
    await home.state("sensor.a", 99)
    await hass.config_entries.async_unload(home.entry.entry_id)
    count = len(home.panel.requests)
    hass.states.async_set("sensor.a", "10")
    await home.wait(300)
    assert len(home.panel.requests) == count


async def test_b3_nan_does_not_blank_the_other_sensors(hass, home, caplog):
    hass.states.async_set("sensor.good", "10")
    for number, bad in enumerate(("nan", "inf", "-inf")):
        hass.states.async_set(f"sensor.bad{number}", bad, {"unit_of_measurement": "W"})
    await home.set_up(
        sensor("sensor.good"),
        *(sensor(f"sensor.bad{number}") for number in range(3)),
        bars_per_page=4,
    )
    good, *bad = home.page.readings
    assert good.value == 10
    assert all(not reading.available for reading in bad)
    assert "Traceback" not in caplog.text


async def test_b4_change_during_a_push_is_shown(hass, home):
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a"))
    home.panel.latency = lambda: home.clock.sleep(4)
    hass.states.async_set("sensor.a", "20")
    await home.wait(1)
    hass.states.async_set("sensor.a", "55")
    await home.wait(15)
    assert home.page.readings[0].value == 55


async def test_b5_offline_panel_shows_in_home_assistant(hass, home, caplog):
    home.panel.offline = True
    await home.set_up(sensor("sensor.a"))
    await home.state("sensor.a", 1)
    await home.wait(600)
    assert hass.states.get("binary_sensor.panel_connection").state == "off"
    assert hass.states.get("light.panel_screen").state == "unavailable"
    assert caplog.text.count("cannot be reached") == 1
    home.panel.offline = False
    await home.wait(301)
    assert hass.states.get("binary_sensor.panel_connection").state == "on"
    assert home.page.readings[0].value == 1


async def test_b6_unavailable_sensor_does_not_keep_its_number(hass, home):
    hass.states.async_set("sensor.a", "10")
    hass.states.async_set("sensor.b", "1")
    await home.set_up(sensor("sensor.a"), sensor("sensor.b"))
    await home.state("sensor.a", "unavailable")
    reading = home.page.readings[0]
    assert (reading.available, reading.value, reading.stale_s) == (False, 10, 0)
    await home.wait(180)
    assert home.page.readings[0].stale_s == 180


@pytest.mark.parametrize("option", [True, False])
async def test_b6_unavailable_sensor_gives_the_screen_back(hass, home, option):
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a"), cloud_when_idle=option)
    await home.state("sensor.a", "unavailable")
    await home.wait(30)
    assert home.panel.channel == 1


async def test_b7_low_limit_can_clear(hass, home):
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a", critical=5.0, min_value=0.0, max_value=100.0))
    assert home.page.readings[0].severity is Severity.CRITICAL
    await home.state("sensor.a", 0)
    assert home.page.readings[0].severity is Severity.OK


async def test_b8_limit_is_not_squeezed_into_the_bar(hass, home):
    await home.set_up(
        sensor("sensor.a", critical=500.0, min_value=0.0, max_value=100.0),
        sensor("sensor.cold", critical=0.0, direction="low"),
    )
    await home.state("sensor.a", 100)
    await home.state("sensor.cold", 1)
    assert [r.severity for r in home.page.readings] == [Severity.OK] * 2
    await home.state("sensor.a", 500)
    await home.state("sensor.cold", 0)
    assert [r.severity for r in home.page.readings] == [Severity.CRITICAL] * 2


async def test_b9_value_keeps_its_unit_and_range(hass, home):
    hass.states.async_set("sensor.a", "21", {"unit_of_measurement": "°C"})
    await home.set_up(sensor("sensor.a", min_value=10.0, max_value=40.0))
    reading = home.page.readings[0]
    assert (reading.value, reading.unit) == (21, "°C")
    assert (reading.minimum, reading.maximum) == (10, 40)


async def test_b10_precision_is_only_what_the_user_chose(hass, home):
    registry = er.async_get(hass)
    for name, options in (
        ("a", {"display_precision": 1, "suggested_display_precision": 3}),
        ("b", {"suggested_display_precision": 1}),
    ):
        entry = registry.async_get_or_create(
            "sensor", "demo", name, suggested_object_id=name
        )
        registry.async_update_entity_options(entry.entity_id, "sensor", options)
    hass.states.async_set("sensor.a", "12345678.25")
    hass.states.async_set("sensor.b", "0.9215800000000487")
    await home.set_up(sensor("sensor.a"), sensor("sensor.b"))
    a, b = home.page.readings
    assert (a.value, a.precision) == (12345678.25, 1)
    assert b.precision is None, "the widget picks what fits"


async def test_b12_low_can_be_bad(hass, home):
    hass.states.async_set("sensor.battery", "50", {"unit_of_measurement": "%"})
    await home.set_up(sensor("sensor.battery", warn=30, critical=10, direction="low"))
    for value, expected in ((100, 0), (30, 1), (10, 2), (11, 2), (12, 1), (60, 0)):
        await home.state("sensor.battery", value, unit_of_measurement="%")
        assert home.page.readings[0].severity == expected, value


async def test_b13_unknown_session_is_not_zero(hass, home):
    usage_entity(hass, "session_usage_percent", state="unavailable")
    usage_entity(hass, "week_usage_percent", state="40")
    await home.set_up()
    session, week = home.page.meters
    assert session.used is None
    assert week.used == 40


async def test_b14_both_full_limits_are_shown(hass, home):
    usage_entity(hass, "session_usage_percent", state="100")
    usage_entity(hass, "week_usage_percent", state="100")
    usage_entity(hass, "session_reset_time", state="2026-12-01T10:00:00+00:00")
    usage_entity(hass, "week_reset_time", state="2026-12-03T09:00:00+00:00")
    await home.set_up()
    assert [m.severity for m in home.page.meters] == [Severity.CRITICAL] * 2
    assert [m.resets_in_s for m in home.page.meters] == [3600, 2 * 86400]


async def test_b15_removing_the_last_sensor_during_a_push(hass, home):
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a"))
    home.panel.latency = lambda: home.clock.sleep(1)
    hass.states.async_set("sensor.a", "20")
    await home.wait(0.5)
    hass.config_entries.async_remove_subentry(
        home.entry, next(iter(home.entry.subentries))
    )
    await home.wait(60)
    assert home.panel.channel == 1
    commands = [p["Command"] for _, p in home.panel.requests]
    last_picture = max(i for i, c in enumerate(commands) if c == "Draw/SendHttpGif")
    assert commands.index("Channel/SetIndex") > last_picture


async def test_b16_many_state_changes_become_few_pushes(hass, home):
    hass.states.async_set("sensor.a", "10")
    await home.set_up(sensor("sensor.a"))
    await home.wait(20)
    count = len(home.panel.uploads)
    for number in range(20):
        hass.states.async_set("sensor.a", str(number))
        await home.wait(0.1)
    await home.wait(6)
    assert len(home.panel.uploads) - count <= 3
    assert home.page.readings[0].value == 19


async def test_b17_options_work_while_the_panel_is_off(hass, home):
    home.panel.offline = True
    await home.set_up(sensor("sensor.a"))
    flow = await hass.config_entries.options.async_init(home.entry.entry_id)
    data = {
        "claude_enabled": True,
        "codex_enabled": True,
        "combine_usage": False,
        "invert": True,
        "runs_out": False,
        "page_seconds": 12,
        "bars_per_page": 3,
        "cloud_when_idle": False,
        "alerts": {
            "alert_priority": True,
            "alert_seconds": 30,
            "alert_cooldown": 5,
            "highlights": True,
            "flash_threshold": 90,
        },
        "look": {
            "theme": "dark",
            "show_clock": False,
            "page_dots": True,
            "dance": False,
        },
    }
    result = await hass.config_entries.options.async_configure(flow["flow_id"], data)
    assert result["type"] == "create_entry"
    assert home.entry.options["invert"] is True
    assert home.entry.options["alert_seconds"] == 30


async def test_b18_one_save_reloads_once(hass, home, monkeypatch):
    await home.set_up(sensor("sensor.a"))
    reloads = []
    original = hass.config_entries.async_reload

    async def reload(entry_id):
        reloads.append(entry_id)
        return await original(entry_id)

    monkeypatch.setattr(hass.config_entries, "async_reload", reload)
    hass.config_entries.async_update_entry(home.entry, options={"page_seconds": 20})
    await hass.async_block_till_done()
    assert len(reloads) == 1


async def test_b25_disabled_second_account_does_not_win(hass, home):
    usage_entity(hass, "session_usage_percent", account="one", state="30")
    usage_entity(
        hass,
        "session_usage_percent",
        account="two",
        state="80",
        disabled=er.RegistryEntryDisabler.USER,
    )
    await home.set_up()
    await home.wait(30)
    assert {page.meters[0].used for page in home.seen_since(0)} == {30}


async def test_b27_two_widgets_on_one_entity_judge_separately(hass, home):
    hass.states.async_set("sensor.a", "60")
    await home.set_up(
        sensor("sensor.a", title="strict", critical=50.0),
        sensor("sensor.a", title="relaxed", critical=90.0),
    )
    assert [r.severity for r in home.page.readings] == [2, 0]


async def test_b27_changed_limit_forgets_the_old_alert(hass, home):
    hass.states.async_set("sensor.a", "49")
    await home.set_up(sensor("sensor.a", critical=50.0, margin=5))
    await home.state("sensor.a", 51)
    await home.state("sensor.a", 49)
    assert home.page.readings[0].severity is Severity.CRITICAL
    subentry = next(iter(home.entry.subentries.values()))
    hass.config_entries.async_update_subentry(
        home.entry, subentry, data={**subentry.data, "critical": 52.0}
    )
    await hass.async_block_till_done()
    await home.wait(10)
    assert home.page.readings[0].severity is Severity.OK


async def test_b31_removing_the_entry_gives_the_screen_back(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    await hass.config_entries.async_remove(home.entry.entry_id)
    assert home.panel.channel == 1


async def test_empty_configuration_loads(hass, home):
    await home.set_up()
    await home.wait(60)
    assert home.panel.uploads == []
    assert home.panel.channel == 1


async def test_alert_during_rotation_never_flickers(hass, home):
    """The reported fault, end to end, with alerts and pages on a slow panel."""
    from .fakes import flickers

    for name in "abcd":
        hass.states.async_set(f"sensor.{name}", "10")
    await home.set_up(
        *(sensor(f"sensor.{name}", critical=90.0) for name in "abcd"),
        bars_per_page=1,
        page_seconds=2,
        dance=True,
        alert_seconds=5,
    )
    home.panel.latency = lambda: home.clock.sleep(0.4)
    for number in range(40):
        hass.states.async_set(f"sensor.{'abcd'[number % 4]}", str(80 + number % 20))
        await home.wait(1.7)
    names = {
        picture: f"{shown.readings[0].key} {shown.highlight}"
        for picture, shown in home.painter.pages.items()
        if isinstance(shown, SensorPage)
    }
    assert flickers(home.panel.seen(home.clock.now()), names) == []
    await settle()


def test_subentry_helper_matches_home_assistant():
    assert set(ConfigSubentryData.__annotations__) >= {"data", "subentry_type", "title"}
