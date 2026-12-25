"""The forms, and moving a version 1 entry."""

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude.config_flow import _when_section
from custom_components.pixoo_claude.const import DOMAIN
from custom_components.pixoo_claude.pixelkit.model import Severity
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import entity_registry as er

from .conftest import HOST, page, sensor

ALERTS = {"direction": "high", "hold_minutes": 0}
LOOK = {
    "icon": "none",
    "color": "auto",
    "history_hours": 24,
    "zero_is_off": False,
}


# The panel


async def test_add_a_panel(hass, home):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Desk", "ip_address": f" {HOST} "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"name": "Desk", "ip_address": HOST}
    assert result["result"].unique_id is None
    assert (result["result"].version, result["result"].minor_version) == (1, 2)
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("host", "offline", "error"),
    [
        (HOST, True, "cannot_connect"),
        ("http://192.0.2.1/", False, "invalid_host"),
    ],
)
async def test_add_a_panel_errors_can_be_corrected(hass, home, host, offline, error):
    home.panel.offline = offline
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Desk", "ip_address": host}
    )
    assert result["errors"] == {"base": error}
    home.panel.offline = False
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Desk", "ip_address": HOST}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_same_panel_twice(hass, home):
    """B19."""
    await home.set_up()
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Again", "ip_address": HOST}
    )
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("known", "again"), [(HOST, f"{HOST}:80"), ("Pixoo.lan:80", "pixoo.LAN")]
)
async def test_same_panel_written_another_way(hass, home, known, again):
    entry = MockConfigEntry(
        domain=DOMAIN, data={"name": "x", "ip_address": known}, minor_version=2
    )
    entry.add_to_hass(hass)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Again", "ip_address": again}
    )
    assert result["reason"] == "already_configured"


async def test_change_the_address(hass, home):
    await home.set_up()
    flow = await home.entry.start_reconfigure_flow(hass)
    home.panel.offline = True
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"ip_address": "192.0.2.7"}
    )
    assert result["errors"] == {"base": "cannot_connect"}
    home.panel.offline = False
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"ip_address": "192.0.2.7"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert home.entry.data == {"name": "Panel", "ip_address": "192.0.2.7"}
    await hass.async_block_till_done()


async def test_options_keep_keys_they_do_not_show(hass, home):
    await home.set_up(brightness=70)
    flow = await hass.config_entries.options.async_init(home.entry.entry_id)
    schema = flow["data_schema"]
    data = {}
    for key, field in schema.schema.items():
        inner = getattr(field, "schema", None)
        if inner is not None and hasattr(field, "options"):
            data[str(key)] = {
                str(k): k.description["suggested_value"] for k in inner.schema
            }
        else:
            data[str(key)] = key.description["suggested_value"]
    result = await hass.config_entries.options.async_configure(flow["flow_id"], data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    options = home.entry.options
    assert options["brightness"] == 70
    assert options["page_seconds"] == 8
    assert isinstance(options["page_seconds"], int)
    assert "alerts" not in options
    await hass.async_block_till_done()


# Sensors


async def add(hass, entry, kind):
    return await hass.config_entries.subentries.async_init(
        (entry.entry_id, kind), context={"source": "user"}
    )


async def step(hass, flow, data):
    return await hass.config_entries.subentries.async_configure(flow["flow_id"], data)


async def test_adding_a_sensor_needs_only_the_entity(hass, home):
    hass.states.async_set("sensor.a", "5", {"friendly_name": "Attic"})
    await home.set_up()
    flow = await add(hass, home.entry, "monitored_sensor")
    flow = await step(hass, flow, {"entity_id": "sensor.a"})
    assert flow["step_id"] == "details"
    result = await step(hass, flow, {"alerts": {}, "look": {}})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Attic"
    await hass.async_block_till_done()
    await home.wait(10)
    reading = home.page.readings[0]
    assert (reading.label, reading.value) == ("Attic", 5)


async def test_change_and_clear_sensor_settings(hass, home):
    hass.states.async_set("sensor.a", "5")
    await home.set_up(
        sensor("sensor.a", title="Old", label="Old", warn=1.0, critical=2.0, unit="W")
    )
    subentry_id = next(iter(home.entry.subentries))
    flow = await home.entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert flow["step_id"] == "reconfigure"
    flow = await step(hass, flow, {"entity_id": "sensor.a", "label": "New"})
    result = await step(
        hass, flow, {"widget": "bar", "alerts": {**ALERTS, "critical": 9}, "look": LOOK}
    )
    assert result["reason"] == "reconfigure_successful"
    changed = home.entry.subentries[subentry_id]
    assert changed.title == "New"
    assert "warn" not in changed.data
    assert "unit" not in changed.data
    assert changed.data["threshold"] == 9, "version 1 can still read it"
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("alerts", "look", "error"),
    [
        ({"warn": 5, "critical": 3}, {}, "levels_swapped"),
        ({"warn": 3, "critical": 5, "direction": "low"}, {}, "levels_swapped"),
        ({}, {"min_value": 5, "max_value": 5}, "invalid_range"),
    ],
)
async def test_sensor_errors(hass, home, alerts, look, error):
    hass.states.async_set("sensor.a", "5")
    await home.set_up()
    flow = await add(hass, home.entry, "monitored_sensor")
    flow = await step(hass, flow, {"entity_id": "sensor.a"})
    result = await step(hass, flow, {"alerts": alerts, "look": look})
    assert result["errors"] == {"base": error}
    result = await step(hass, flow, {"alerts": {}, "look": {}})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_words_get_states_instead_of_levels(hass, home):
    hass.states.async_set("binary_sensor.door", "off")
    await home.set_up()
    flow = await add(hass, home.entry, "monitored_sensor")
    flow = await step(hass, flow, {"entity_id": "binary_sensor.door"})
    with pytest.raises(InvalidData):
        await step(hass, flow, {"alerts": {"critical": 3}, "look": {}})
    result = await step(hass, flow, {"alerts": {"alert_states": ["on"]}, "look": {}})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


def fields(form, name):
    """Return the names of the fields in one section."""
    return {str(key) for key in form["data_schema"].schema[name].schema.schema}


async def test_changing_a_sensor_that_is_away_keeps_its_alert(hass, home):
    """The form for numbers was shown, and saving it dropped the alert states."""
    leak = {"device_class": "moisture"}
    hass.states.async_set("binary_sensor.leak", "unavailable", leak)
    await home.set_up(sensor("binary_sensor.leak", key="L", alert_states=["on"]))
    flow = await home.entry.start_subentry_reconfigure_flow(hass, "L")
    flow = await step(hass, flow, {"entity_id": "binary_sensor.leak", "label": "Leak"})
    assert fields(flow, "alerts") == {"alert_states", "hold_minutes"}
    alerts = flow["data_schema"].schema["alerts"].schema.schema
    suggested = {str(key): key.description for key in alerts}
    assert suggested["alert_states"] == {"suggested_value": ["on"]}
    await step(hass, flow, {"alerts": {"alert_states": ["on"]}, "look": {}})
    assert home.entry.subentries["L"].data["alert_states"] == ["on"]
    await hass.async_block_till_done()


async def test_settings_without_a_field_are_kept(hass, home):
    hass.states.async_set("sensor.a", "washing")
    await home.set_up(sensor("sensor.a", key="A", critical=7, warn=5, unit="W"))
    flow = await home.entry.start_subentry_reconfigure_flow(hass, "A")
    flow = await step(hass, flow, {"entity_id": "sensor.a"})
    assert "critical" not in fields(flow, "alerts")
    await step(hass, flow, {"alerts": {}, "look": {}})
    data = home.entry.subentries["A"].data
    assert (data["warn"], data["critical"], data["unit"]) == (5, 7, "W")
    await hass.async_block_till_done()

    flow = await home.entry.start_subentry_reconfigure_flow(hass, "A")
    flow = await step(hass, flow, {"entity_id": "sensor.b"})
    await step(hass, flow, {"alerts": {}, "look": {}})
    assert "critical" not in home.entry.subentries["A"].data, "another entity"
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("entity_id", "state", "attributes", "words"),
    [
        ("binary_sensor.leak", "unavailable", {}, True),
        ("lock.door", None, {}, True),
        ("sensor.washer", "unknown", {"options": ["idle", "run"]}, True),
        ("sensor.power", "unavailable", {}, False),
        ("sensor.power", "unavailable", {"unit_of_measurement": "W"}, False),
        ("number.level", None, {}, False),
        ("sensor.washer", "idle", {}, True),
        ("sensor.count", "3", {}, False),
    ],
)
async def test_form_fits_an_entity_that_is_away(
    hass, home, entity_id, state, attributes, words
):
    if state:
        hass.states.async_set(entity_id, state, attributes)
    await home.set_up()
    flow = await add(hass, home.entry, "monitored_sensor")
    flow = await step(hass, flow, {"entity_id": entity_id})
    assert ("alert_states" in fields(flow, "alerts")) is words


@pytest.mark.parametrize("unit", ["W", "Watt"])
async def test_levels_follow_the_unit_into_the_form(hass, home, unit):
    hass.states.async_set("sensor.a", "3.4", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.t", "70", {"unit_of_measurement": "°F"})
    await home.set_up(
        sensor(
            "sensor.a",
            key="A",
            level_unit="W",
            unit=unit,
            critical=3000,
            max_value=5000,
        ),
        sensor("sensor.t", key="T", level_unit="°C", warn=20, critical=25, margin=5),
    )
    expected = {
        "A": ("sensor.a", {"critical": 3.0}),
        "T": ("sensor.t", {"warn": 68.0, "critical": 77.0, "margin": 9.0}),
    }
    for key, (entity_id, levels) in expected.items():
        flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
        flow = await step(hass, flow, {"entity_id": entity_id})
        shown = {
            str(field): field.description["suggested_value"]
            for name in ("alerts", "look")
            for field in flow["data_schema"].schema[name].schema.schema
            if "suggested_value" in (field.description or {})
        }
        assert shown.items() >= levels.items()
        assert "unit" not in shown
        await step(hass, flow, {"alerts": levels, "look": {}})
        data = home.entry.subentries[key].data
        assert data["level_unit"] == ("kW" if key == "A" else "°F")
        await hass.async_block_till_done()


# Pages


async def test_sensor_page_flow(hass, home):
    await home.set_up(sensor("sensor.a", key="A"), sensor("sensor.b", key="B"))
    flow = await add(hass, home.entry, "page")
    assert flow["type"] is FlowResultType.MENU
    flow = await step(hass, flow, {"next_step_id": "sensors"})
    result = await step(
        hass, flow, {"title": "Rack", "sensors": ["B", "A"], "when": {"dwell": 20}}
    )
    assert result["title"] == "Rack"
    assert result["data"] == {
        "kind": "sensors",
        "sensors": ["B", "A"],
        "layout": "auto",
        "how_often": "round",
        "dwell": 20,
    }
    await hass.async_block_till_done()


async def test_minutes_are_asked_only_when_they_count(hass, home):
    await home.set_up(sensor("sensor.a", key="A"))
    form = {"title": "Rack", "sensors": ["A"]}
    flow = await add(hass, home.entry, "page")
    flow = await step(hass, flow, {"next_step_id": "sensors"})
    (minutes,) = [
        key
        for key in flow["data_schema"].schema["when"].schema.schema
        if key == "every_minutes"
    ]
    assert minutes.visible == {"field": "how_often", "value": "minutes"}
    when = {"how_often": "main", "every_minutes": 5}
    result = await step(hass, flow, {**form, "when": when})
    assert result["data"]["how_often"] == "main"
    assert "every_minutes" not in result["data"]
    await hass.async_block_till_done()
    flow = await add(hass, home.entry, "page")
    flow = await step(hass, flow, {"next_step_id": "sensors"})
    when = {"how_often": "minutes", "every_minutes": 5}
    result = await step(hass, flow, {**form, "when": when})
    assert result["data"]["every_minutes"] == 5
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("kind", "offered", "chosen"),
    [
        ("sensors", ["main", "round", "minutes", "events"], "round"),
        ("job", ["main", "round", "minutes", "events"], "round"),
        ("usage", ["main", "round", "minutes", "events"], "round"),
        ("flights", ["round", "minutes", "events"], "events"),
        ("rain", ["round", "minutes", "events"], "round"),
        ("rain_map", ["round", "minutes", "events"], "round"),
        ("photos", ["main", "round", "minutes", "idle"], "round"),
        ("clock", ["main", "round", "minutes"], "minutes"),
        ("moon", ["round", "minutes", "events"], "events"),
        ("weather", ["main", "round", "minutes"], "minutes"),
        ("a new kind", ["main", "round", "minutes"], "round"),
    ],
)
def test_each_kind_offers_what_makes_sense(kind, offered, chosen):
    fields = _when_section(kind).schema.schema
    (marker,) = [key for key in fields if key == "how_often"]
    assert fields[marker].config["options"] == offered
    assert marker.default() == chosen
    (minutes,) = [key for key in fields if key == "every_minutes"]
    assert minutes.default() == {"clock": 5, "weather": 60}.get(kind, 10)


async def test_sensor_page_errors(hass, home):
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    result = await step(hass, flow, {"next_step_id": "sensors"})
    assert result["reason"] == "no_sensors"


async def test_sensor_page_holds_one_to_four(hass, home):
    await home.set_up(*(sensor(f"sensor.{n}", key=f"K{n}") for n in range(5)))
    flow = await add(hass, home.entry, "page")
    flow = await step(hass, flow, {"next_step_id": "sensors"})
    for chosen, error in (
        ([], "pick_sensor"),
        ([f"K{n}" for n in range(5)], "too_many_sensors"),
    ):
        result = await step(hass, flow, {"title": "T", "sensors": chosen, "when": {}})
        assert result["errors"] == {"sensors": error}


@pytest.mark.parametrize("title", ["", "   "])
@pytest.mark.parametrize(
    ("kind", "data"),
    [
        ("sensors", {"sensors": ["A"]}),
        (
            "usage",
            {
                "meter_1": {"entity_id": "sensor.a", "label": "Data"},
                **{f"meter_{n}": {} for n in range(2, 5)},
            },
        ),
        ("job", {"progress_entity": "sensor.a", "extra": {}}),
    ],
)
async def test_page_needs_a_title(hass, home, kind, data, title):
    await home.set_up(sensor("sensor.a", key="A"))
    flow = await add(hass, home.entry, "page")
    flow = await step(hass, flow, {"next_step_id": kind})
    data = {**data, "when": {}}
    flow = await step(hass, flow, {**data, "title": title})
    assert flow["errors"] == {"title": "title_needed"}
    if kind == "usage":
        meter = flow["data_schema"].schema["meter_1"].schema.schema
        suggested = {str(key): key.description for key in meter}
        assert suggested["label"] == {"suggested_value": "Data"}
    result = await step(hass, flow, {**data, "title": "Page"})
    assert (result["type"], result["title"]) == (FlowResultType.CREATE_ENTRY, "Page")
    await hass.async_block_till_done()


async def test_usage_page_flow_and_change(hass, home):
    hass.states.async_set("sensor.data", "5", {"friendly_name": "Data plan"})
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    flow = await step(hass, flow, {"next_step_id": "usage"})
    empty = {f"meter_{n}": {} for n in range(2, 5)}
    result = await step(
        hass,
        flow,
        {"title": "Net", "meter_1": {"entity_id": "sensor.data"}, **empty, "when": {}},
    )
    assert result["data"]["meters"] == [
        {"label": "Data plan", "entity_id": "sensor.data", "counts_left": False}
    ]
    await hass.async_block_till_done()
    subentry_id = next(iter(home.entry.subentries))
    flow = await home.entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert flow["step_id"] == "usage"
    result = await step(
        hass,
        flow,
        {
            "title": "Net",
            "meter_1": {"entity_id": "sensor.data", "label": "Data"},
            **empty,
            "meter_3": {"entity_id": "sensor.more", "counts_left": True},
            "when": {},
        },
    )
    assert result["reason"] == "reconfigure_successful"
    meters = home.entry.subentries[subentry_id].data["meters"]
    assert [meter["label"] for meter in meters] == ["Data", "sensor.more"]
    await hass.async_block_till_done()


async def test_job_page_flow_and_change(hass, home):
    hass.states.async_set("sensor.printer", "idle")
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    flow = await step(hass, flow, {"next_step_id": "job"})
    result = await step(hass, flow, {"title": "Printer", "extra": {}, "when": {}})
    assert result["errors"] == {"base": "job_needs_entity"}
    form = {
        "title": "Printer",
        "state_entity": "sensor.printer",
        "extra": {"icon": "printer", "done_minutes": 5},
        "when": {},
    }
    flow = await step(hass, flow, form)
    result = await step(hass, flow, {"active_states": ["running", "pause"]})
    assert result["data"]["active_states"] == ["running", "pause"]
    assert result["data"]["icon"] == "printer"
    await hass.async_block_till_done()

    subentry_id = next(iter(home.entry.subentries))
    flow = await home.entry.start_subentry_reconfigure_flow(hass, subentry_id)
    flow = await step(hass, flow, {**form, "title": "Print"})
    suggested = {str(k): k.description for k in flow["data_schema"].schema}
    assert suggested["active_states"] == {"suggested_value": ["running", "pause"]}
    result = await step(hass, flow, {"active_states": ["running"]})
    assert result["reason"] == "reconfigure_successful"
    assert home.entry.subentries[subentry_id].title == "Print"
    await hass.async_block_till_done()


async def test_deleted_sensor_leaves_the_page_editable(hass, home):
    await home.set_up(
        sensor("sensor.a", key="A"), page("P", "sensors", sensors=["gone", "A"])
    )
    page_id = next(
        s.subentry_id
        for s in home.entry.subentries.values()
        if s.subentry_type == "page"
    )
    flow = await home.entry.start_subentry_reconfigure_flow(hass, page_id)
    suggested = {str(k): k.description for k in flow["data_schema"].schema}
    assert suggested["sensors"] == {"suggested_value": ["A"]}


# Version 1


V1_OPTIONS = {
    "claude_enabled": True,
    "cloud_when_idle": True,
    "invert": True,
    "flash_threshold": 95,
    "dance": False,
    "page_seconds": 8,
    "alert_priority": True,
    "bars_per_page": 4,
    "show_clock": True,
    "brightness": 80,
}


def v1_sensor(entity_id, **data):
    return ConfigSubentryData(
        data={
            "entity_id": entity_id,
            "label": "",
            "min_value": 0.0,
            "max_value": 100.0,
            "value_type": "percentage",
            "unit": "",
            "threshold": 0.0,
            "icon": "none",
            "color": "white",
            **data,
        },
        subentry_type="monitored_sensor",
        title=entity_id.split(".")[1].title(),
        unique_id=None,
    )


async def test_version_1_entry_moves_without_loss(hass, home):
    old = [
        v1_sensor("sensor.cpu", threshold=80.0, min_value=10.0, max_value=40.0),
        v1_sensor(
            "sensor.power",
            value_type="raw",
            max_value=3000.0,
            unit="W",
            threshold=2000.0,
            icon="bolt",
            color="amber",
            label="House",
        ),
        v1_sensor("sensor.plain"),
    ]
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Pixoo Claude",
        data={"name": "Pixoo Claude", "ip_address": HOST},
        unique_id=HOST,
        options=V1_OPTIONS,
        subentries_data=old,
        version=1,
        minor_version=1,
    )
    entry.add_to_hass(hass)
    home.entry = entry
    ids = list(entry.subentries)
    er.async_get(hass).async_get_or_create(
        "sensor",
        "demo",
        "power",
        suggested_object_id="power",
        unit_of_measurement="W",
    )
    hass.states.async_set("sensor.cpu", "85", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.plain", "21")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await home.state("sensor.power", 1500, unit_of_measurement="W")

    assert (entry.version, entry.minor_version) == (1, 2)
    assert entry.unique_id is None
    assert entry.options == V1_OPTIONS
    assert entry.data == {"name": "Pixoo Claude", "ip_address": HOST}
    assert list(entry.subentries) == ids
    for before, after in zip(old, entry.subentries.values(), strict=True):
        assert before["data"].items() <= after.data.items(), "keys are only added"
        assert after.title == before["title"]
        assert after.subentry_type == "monitored_sensor"

    units = [subentry.data.get("level_unit") for subentry in entry.subentries.values()]
    assert units == ["%", "W", ""], "from the state, or from the registry"
    cpu, power, plain = home.page.readings
    assert (cpu.minimum, cpu.maximum) == (0, 100), "percentage mode ignored the range"
    assert (cpu.critical, cpu.severity) == (80, Severity.CRITICAL)
    assert (power.label, power.unit, power.icon) == ("House", "W", "bolt")
    assert (power.maximum, power.critical, power.accent) == (3000, 2000, "amber")
    assert (plain.critical, plain.unit, plain.widget) == (None, "%", "bar")


async def test_version_1_entry_that_never_saved_options(hass, home):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"name": "Pixoo Claude", "ip_address": HOST},
        unique_id=HOST,
        version=1,
        minor_version=1,
    )
    entry.add_to_hass(hass)
    home.entry = entry
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.minor_version == 2


async def test_entry_of_a_later_major_version_is_left_alone(hass, home):
    entry = MockConfigEntry(
        domain=DOMAIN, data={"name": "x", "ip_address": HOST}, version=2
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
