"""Only show if: the editor, what is stored, and what happens with it."""

import asyncio
from contextvars import Context, copy_context
from copy import deepcopy
from functools import partial
import gc
import json
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude.conditions import (
    from_old_settings,
    named_entities,
    renamed,
)
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.components.device_automation import (
    DeviceAutomationType,
    async_get_device_automations,
)
from homeassistant.components.trace.util import async_get_trace, async_list_traces
from homeassistant.core import State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ConditionError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
    label_registry as lr,
)
from homeassistant.helpers.condition import (
    async_from_config,
    async_validate_conditions_config,
)
from homeassistant.helpers.condition.models import ConditionChecker
from homeassistant.helpers.json import json_bytes
from homeassistant.helpers.selector import ConditionSelector
from homeassistant.helpers.trace import TraceElement, trace_cv
from homeassistant.setup import async_setup_component

from .conftest import page, sensor
from .test_entities import act, fire
from .test_flows import add, step

DOOR = {"condition": "state", "entity_id": "binary_sensor.door", "state": "on"}
WARM = {"condition": "numeric_state", "entity_id": "sensor.t", "above": 20}
LIGHT = {
    "condition": "light.is_on",
    "target": {"entity_id": ["light.a"]},
    "options": {"behavior": "any"},
}
LATE = {"condition": "time", "after": "10:00:00"}
TEMPLATE = {
    "condition": "template",
    "value_template": "{{ is_state('binary_sensor.door', 'on') }}",
}
SOME_TIME = {**DOOR, "for": {"seconds": 20}}


def pages(*only_if, **data):
    """Return a page with a condition, and one that is always there."""
    return (
        sensor("sensor.a", key="A"),
        sensor("sensor.b", key="B"),
        page("Mine", "sensors", sensors=["A"], only_if=list(only_if), **data),
        page("Other", "sensors", sensors=["B"]),
    )


@pytest.fixture
async def house(hass, home):
    await hass.config.async_set_time_zone("UTC")
    assert await async_setup_component(hass, "homeassistant", {})
    for entity_id, state in (
        ("sensor.a", "1"),
        ("sensor.b", "2"),
        ("sensor.t", "10"),
        ("binary_sensor.door", "off"),
        ("light.a", "off"),
    ):
        hass.states.async_set(entity_id, state)
    return home


async def titles(hass, home, seconds=20):
    """Return the pages of the next seconds, with Home Assistant's clock running."""
    await fire(hass, home, 1.1)
    start, first = home.clock.now(), home.page.title
    for _ in range(seconds):
        await fire(hass, home, 1)
    return {first} | {shown.title for shown in home.seen_since(start)}


# What it does


@pytest.mark.parametrize(
    ("condition", "entity_id", "state"),
    [
        (DOOR, "binary_sensor.door", "on"),
        (WARM, "sensor.t", "25"),
        (LIGHT, "light.a", "on"),
        (TEMPLATE, "binary_sensor.door", "on"),
        ({"condition": "or", "conditions": [DOOR, WARM]}, "sensor.t", "21"),
        ({"or": [DOOR, WARM]}, "sensor.t", "21"),
        ("{{ is_state('light.a', 'on') }}", "light.a", "on"),
    ],
)
async def test_a_page_follows_its_condition(hass, house, condition, entity_id, state):
    before = hass.states.get(entity_id).state
    await house.set_up(*pages(condition))
    assert await titles(hass, house) == {"Other"}
    hass.states.async_set(entity_id, state)
    assert "Mine" in await titles(hass, house)
    while house.page.title != "Mine":
        await house.wait(1)
    hass.states.async_set(entity_id, before)
    await fire(hass, house, 1.1)
    assert house.page.title == "Other", "it leaves at once"


async def test_all_conditions_have_to_be_met(hass, house):
    await house.set_up(*pages(DOOR, WARM))
    hass.states.async_set("binary_sensor.door", "on")
    assert await titles(hass, house) == {"Other"}
    hass.states.async_set("sensor.t", "30")
    assert "Mine" in await titles(hass, house)


async def test_a_condition_that_only_time_changes(hass, house):
    """It is 9:00. Nothing else tells that it is 10:00."""
    await house.set_up(*pages(LATE))
    house.clock._move_to(house.clock.now() + 3580)
    assert await titles(hass, house, 10) == {"Other"}
    await titles(hass, house, 12)
    assert "Mine" in await titles(hass, house)


async def test_a_state_for_some_time(hass, house):
    await house.set_up(*pages(SOME_TIME))
    hass.states.async_set("binary_sensor.door", "on")
    assert await titles(hass, house, 15) == {"Other"}
    await titles(hass, house, 10)
    assert "Mine" in await titles(hass, house)


async def test_only_what_needs_it_is_asked_every_second(hass, house):
    from custom_components.pixoo_claude.conditions import PageCondition

    await house.set_up(
        *pages(DOOR), page("Late", "sensors", sensors=["B"], only_if=[LATE])
    )
    followed = {
        item.name: item.condition
        for item in house.entry.runtime_data.director._pages
        if item.condition
    }
    assert all(isinstance(found, PageCondition) for found in followed.values())
    assert [len(followed[name]._stop) for name in ("Mine", "Late")] == [1, 2]


async def test_an_unavailable_entity_hides_the_page_without_a_repair(hass, house):
    await house.set_up(*pages(DOOR))
    hass.states.async_set("binary_sensor.door", "unavailable")
    assert await titles(hass, house) == {"Other"}
    await fire(hass, house, 130)
    assert not ir.async_get(hass).issues


async def test_show_page_shows_it_anyway(hass, house):
    await house.set_up(*pages(DOOR))
    await act(hass, "show_page", page="Mine", duration=30)
    await house.wait(4)
    assert house.page.title == "Mine"


async def test_nothing_is_left_after_unloading(hass, house):
    await house.set_up(*pages(DOOR, LATE, LIGHT))
    condition = next(
        item.condition
        for item in house.entry.runtime_data.director._pages
        if item.condition
    )
    unloading = hass.async_create_task(
        hass.config_entries.async_unload(house.entry.entry_id)
    )
    while not unloading.done():
        await house.clock.advance(1)
    assert (condition._stop, condition._checkers) == ([], [])


# What can be wrong


@pytest.mark.parametrize(
    "condition",
    [
        {**DOOR, "entity_id": "binary_sensor.gone"},
        {**WARM, "entity_id": "binary_sensor.gone"},
        {**LIGHT, "target": {"entity_id": ["binary_sensor.gone"]}},
        {
            "condition": "not",
            "conditions": [
                {**LIGHT, "target": {"entity_id": ["binary_sensor.gone"]}},
            ],
        },
        {"or": [{**DOOR, "entity_id": "binary_sensor.gone"}, WARM]},
    ],
)
async def test_an_entity_that_does_not_exist(hass, house, condition):
    hass.states.async_set("sensor.t", "30")
    await house.set_up(*pages(condition))
    assert await titles(hass, house) == {"Other"}
    issues = ir.async_get(hass).issues
    assert not issues, "it may be late"
    await fire(hass, house, 130)
    (issue,) = issues.values()
    assert issue.translation_key == "condition_entity"
    assert issue.translation_placeholders["entity_id"] == "binary_sensor.gone"
    assert issue.translation_placeholders["title"] == "Mine"
    hass.states.async_set("binary_sensor.gone", "off")
    await house.wait(1)
    assert not issues


@pytest.mark.parametrize(
    ("condition", "problem"),
    [
        ({"condition": "nowhere.is_on"}, "nowhere.is_on"),
        (
            {
                "condition": "device",
                "device_id": "x",
                "domain": "light",
                "type": "is_on",
            },
            "x",
        ),
        (
            {"condition": "template", "value_template": "{{ no_such_thing() }}"},
            "no_such",
        ),
        ({"condition": "trigger", "id": "x"}, "uses a trigger"),
        ("not a condition at all {{", ""),
        (7, ""),
    ],
)
async def test_a_condition_with_a_fault_hides_only_its_page(
    hass, house, condition, problem
):
    """It was fine when it was saved, or somebody edited the file."""
    await house.set_up(*pages(condition))
    assert await titles(hass, house) == {"Other"}
    await fire(hass, house, 130)
    (issue,) = ir.async_get(hass).issues.values()
    assert issue.translation_key == "condition_fault"
    assert problem in issue.translation_placeholders["problem"]


async def test_a_name_that_nobody_knows_is_logged_once(hass, house, caplog):
    """It was logged each second."""
    await house.set_up(*pages("{{ something ~ '' == '' }}"))
    for _ in range(60):
        await fire(hass, house, 1)
    assert caplog.text.count("'something' is undefined") == 1
    assert rows(house)["Mine"].met


@pytest.mark.parametrize(
    "template",
    [
        "{% set this = 1 %}{{ this == 1 }}",
        "{{ 'this trigger' | length == 12 }}",
        "{{ states.sensor.this is none }}",
        "{% for trigger in [1] %}{{ trigger == 1 }}{% endfor %}",
    ],
)
async def test_words_that_only_look_like_a_trigger(hass, house, template):
    await house.set_up(*pages(template))
    assert rows(house)["Mine"].met


async def test_a_stored_template_with_a_trigger_is_never_asked(hass, house, caplog):
    await house.set_up(*pages("{{ trigger.id == 'x' }}"))
    await fire(hass, house, 130)
    assert "is undefined" not in caplog.text
    (issue,) = ir.async_get(hass).issues.values()
    assert "trigger" in issue.translation_placeholders["problem"]


# Names


def test_which_entities_are_named():
    found = named_entities(
        [
            DOOR,
            LIGHT,
            {"or": [TEMPLATE, {"condition": "time", "after": "input_datetime.x"}]},
        ]
    )
    assert {"binary_sensor.door", "light.a", "input_datetime.x"} <= found
    assert named_entities(None) == set()


def test_a_new_name_is_followed_everywhere():
    before = [
        DOOR,
        {"or": [TEMPLATE, LIGHT]},
        {**DOOR, "alias": "binary_sensor.doorbell"},
    ]
    after = renamed(deepcopy(before), "binary_sensor.door", "binary_sensor.gate")
    text = json.dumps(after)
    assert "binary_sensor.door'" not in text
    assert text.count("binary_sensor.gate") == 3
    assert "binary_sensor.doorbell" in text, "another entity"
    assert renamed(before, "sensor.other", "sensor.x") == before


async def test_diagnostics_have_the_condition_without_the_town(hass, house):
    town = {**DOOR, "entity_id": "weather.example_town", "state": "sunny"}
    template = "{{ is_state('weather.example_town', 'sunny') }}"
    await house.set_up(*pages(DOOR, town, template))
    result = json.dumps(await async_get_config_entry_diagnostics(hass, house.entry))
    assert "binary_sensor.door" in result
    assert "example_town" not in result


async def test_a_renamed_entity(hass, house):
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "binary_sensor", "demo", "1", suggested_object_id="door_2"
    ).entity_id
    hass.states.async_set(old, "on")
    template = f"{{{{ is_state('{old}', 'on') }}}}"
    await house.set_up(
        *pages(
            {"or": [{**DOOR, "entity_id": [old]}]},
            {"condition": "template", "value_template": template},
        )
    )
    hass.states.async_remove(old)
    registry.async_update_entity(old, new_entity_id="binary_sensor.gate")
    hass.states.async_set("binary_sensor.gate", "on")
    await hass.async_block_till_done()
    stored = next(s for s in house.entry.subentries.values() if s.title == "Mine")
    assert old not in json.dumps(stored.data["only_if"])
    assert "Mine" in await titles(hass, house)


# The form


async def open_page(hass, home):
    flow = await add(hass, home.entry, "page")
    return await step(hass, flow, {"next_step_id": "sensors"})


def filled(*conditions):
    return {"title": "New", "sensors": ["A"], "when": {"only_if": list(conditions)}}


@pytest.mark.parametrize(
    "condition",
    [DOOR, WARM, LIGHT, LATE, TEMPLATE, SOME_TIME, {"or": [DOOR, SOME_TIME]}],
)
async def test_what_is_stored_is_what_was_entered(hass, house, condition):
    await house.set_up(sensor("sensor.a", key="A"))
    flow = await open_page(hass, house)
    given = deepcopy(condition)
    result = await step(hass, flow, filled(given))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["only_if"] == [condition]
    json_bytes(dict(result["data"]))  # or it could not be saved
    await hass.async_block_till_done()


async def test_the_form_over_the_network(hass, house, hass_client):
    """As the browser gets it, and sends it back."""
    assert await async_setup_component(hass, "config", {})
    await house.set_up(sensor("sensor.a", key="A"))
    http = await hass_client()
    url = "/api/config/config_entries/subentries/flow"
    handler = {"handler": [house.entry.entry_id, "page"]}
    menu = await (await http.post(url, json=handler)).json()
    url = f"{url}/{menu['flow_id']}"
    form = await (await http.post(url, json={"next_step_id": "sensors"})).json()
    (when,) = [field for field in form["data_schema"] if field["name"] == "when"]
    fields = {field["name"]: field for field in when["schema"]}
    assert list(fields) == ["how_often", "every_minutes", "dwell", "only_if"]
    assert fields["only_if"]["selector"] == {"condition": {}}
    assert fields["every_minutes"]["visible"] == {
        "field": "how_often",
        "value": "minutes",
    }
    result = await (await http.post(url, json=filled(SOME_TIME, TEMPLATE))).json()
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    stored = next(s for s in house.entry.subentries.values() if s.title == "New")
    assert list(stored.data["only_if"]) == [SOME_TIME, TEMPLATE]


@pytest.mark.parametrize(
    ("condition", "error", "problem"),
    [
        ({"condition": "nowhere.is_on"}, "condition_fault", "nowhere.is_on"),
        ({"condition": "light.is_purple"}, "condition_fault", "light.is_purple"),
        ({"condition": "trigger", "id": "x"}, "condition_trigger", ""),
        ({"not": [{"condition": "trigger", "id": "x"}]}, "condition_trigger", ""),
        ("{{ trigger.id == 'x' }}", "condition_trigger", ""),
        ({"or": ["{{ is_state(this.entity_id, 'on') }}"]}, "condition_trigger", ""),
        ({**WARM, "value_template": "{{ this.state }}"}, "condition_trigger", ""),
    ],
)
async def test_a_condition_that_cannot_be_used(hass, house, condition, error, problem):
    await house.set_up(sensor("sensor.a", key="A"))
    flow = await open_page(hass, house)
    flow = await step(hass, flow, filled(condition))
    assert flow["errors"] == {"base": error}
    assert problem in flow["description_placeholders"]["problem"]
    when = flow["data_schema"].schema["when"].schema.schema
    (marker,) = [key for key in when if key == "only_if"]
    assert marker.description == {"suggested_value": [condition]}, "nothing is lost"
    result = await step(hass, flow, filled())
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "only_if" not in result["data"]
    await hass.async_block_till_done()


# Pages from before 2.3.0


OLD = {"show_entity": "sensor.mode", "show_states": ["Film", "off"]}


async def test_an_old_condition_still_counts(hass, house):
    """Also with other capitals, and without any change to what is stored."""
    hass.states.async_set("sensor.mode", "FILM")
    subentries = [
        sensor("sensor.a", key="A"),
        sensor("sensor.b", key="B"),
        page("Mine", "sensors", sensors=["A"], **OLD),
        page("Other", "sensors", sensors=["B"]),
    ]
    await house.set_up(*subentries)
    assert "Mine" in await titles(hass, house)
    hass.states.async_set("sensor.mode", "unavailable")
    assert await titles(hass, house) == {"Other"}
    stored = next(s for s in house.entry.subentries.values() if s.title == "Mine")
    assert stored.data.items() >= OLD.items()
    assert house.entry.minor_version == 2


async def test_an_old_condition_in_the_editor(hass, house):
    hass.states.async_set("sensor.mode", "FILM")
    await house.set_up(
        sensor("sensor.a", key="A"), page("Mine", "sensors", sensors=["A"], **OLD)
    )
    stored = next(s for s in house.entry.subentries.values() if s.title == "Mine")
    flow = await house.entry.start_subentry_reconfigure_flow(hass, stored.subentry_id)
    when = {
        str(key): (key.description or {}).get("suggested_value")
        for key in flow["data_schema"].schema["when"].schema.schema
    }
    states = ["Film", "film", "off", "FILM"]
    condition = {"condition": "state", "entity_id": "sensor.mode", "state": states}
    assert when["only_if"] == [condition]
    assert when["how_often"] == "round"
    await step(
        hass,
        flow,
        {"title": "Mine", "sensors": ["A"], "when": {"only_if": when["only_if"]}},
    )
    changed = house.entry.subentries[stored.subentry_id].data
    assert changed["only_if"] == [condition]
    assert not OLD.keys() & changed.keys()
    await hass.async_block_till_done()
    assert "Mine" in await titles(hass, house)
    hass.states.async_set("sensor.mode", "idle")
    await fire(hass, house, 11)
    assert house.panel.channel == 1


def test_old_settings_that_say_nothing():
    assert from_old_settings({"show_entity": "sensor.x"}, None) == []
    assert from_old_settings({"show_states": ["on"]}, None) == []
    found = from_old_settings(
        {"show_entity": "sensor.x", "show_states": ["on"]}, State("sensor.x", "off")
    )
    assert found[0]["state"] == ["on"]


# What Home Assistant itself says


async def reference(hass, condition):
    """Return what an automation would do. An error counts as not met."""

    async def ask():
        config = ConditionSelector()(deepcopy([condition]))
        checked = await async_validate_conditions_config(hass, config)
        checkers = [await async_from_config(hass, item) for item in checked]
        try:
            return all(checker.async_check() is not False for checker in checkers)
        except ConditionError:
            return False
        finally:
            for checker in checkers:
                checker.async_unload()

    return await Context().run(asyncio.ensure_future, ask())


def rows(home):
    return {
        item.name: item.condition
        for item in home.entry.runtime_data.director._pages
        if item.condition
    }


async def compare(hass, home, conditions, steps):
    """Load a page for each condition and look at all of them after each step."""
    conditions = json.loads(json.dumps(conditions))  # as the browser sends them
    await home.set_up(
        sensor("sensor.a", key="A"),
        *(
            page(name, "sensors", sensors=["A"], only_if=[condition])
            for name, condition in conditions.items()
        ),
    )
    seen = {name: set() for name in conditions}
    for change in [lambda: None, *steps]:
        change()
        await hass.async_block_till_done()
        await fire(hass, home, 1.1)
        for name, condition in rows(home).items():
            expected = await reference(hass, conditions[name])
            assert condition.met is expected, (name, condition.problem)
            assert condition.problem == "", name
            seen[name].add(expected)
    return seen


@pytest.fixture
async def furnished(hass, house):
    """A home with devices, areas and labels, and entities of many kinds."""
    for name in ("light", "switch", "cover", "lock", "binary_sensor", "sensor",
                 "fan", "climate", "vacuum", "media_player", "person", "zone", "sun",
                 "device_automation", "input_datetime"):  # fmt: skip
        assert await async_setup_component(hass, name, {})
    config = MockConfigEntry(domain="test")
    config.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=config.entry_id, identifiers={("test", "1")}
    )
    registry = er.async_get(hass)
    area = ar.async_get(hass).async_create("Kitchen")
    label = lr.async_get(hass).async_create("Evening")
    dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    for entity_id, device_class in (
        ("light.lamp", None), ("switch.plug", None), ("cover.blind", None),
        ("lock.gate", None), ("fan.ceiling", None), ("vacuum.robot", None),
        ("binary_sensor.window", "window"), ("binary_sensor.leak", "moisture"),
        ("sensor.warmth", "temperature"), ("sensor.cell", "battery"),
        ("climate.hall", None), ("media_player.radio", None),
    ):  # fmt: skip
        domain, name = entity_id.split(".")
        entry = registry.async_get_or_create(
            domain, "test", name, device_id=device.id, suggested_object_id=name,
            original_device_class=device_class, config_entry=config,
            supported_features=255, unit_of_measurement="°C"
            if name == "warmth" else "%" if name == "cell" else None,
        )  # fmt: skip
        registry.async_update_entity(entry.entity_id, labels={label.label_id})
        assert entry.entity_id == entity_id
    house.device, house.area, house.label = device, area, label
    furnish(hass, "off")
    return house


OFF = {
    "light.lamp": "off", "switch.plug": "off", "cover.blind": "closed",
    "lock.gate": "locked", "fan.ceiling": "off", "vacuum.robot": "docked",
    "binary_sensor.window": "off", "binary_sensor.leak": "off",
    "sensor.warmth": "15", "sensor.cell": "15", "climate.hall": "off",
    "media_player.radio": "idle",
}  # fmt: skip
ON = {
    "light.lamp": "on", "switch.plug": "on", "cover.blind": "open",
    "lock.gate": "unlocked", "fan.ceiling": "on", "vacuum.robot": "cleaning",
    "binary_sensor.window": "on", "binary_sensor.leak": "on",
    "sensor.warmth": "25", "sensor.cell": "25", "climate.hall": "heat",
    "media_player.radio": "playing",
}  # fmt: skip


def furnish(hass, which):
    classes = {"window": "window", "leak": "moisture", "warmth": "temperature",
               "cell": "battery"}  # fmt: skip
    states = {"off": OFF, "on": ON}.get(which)
    for entity_id in OFF:
        attributes = {"preset_mode": "none", "current_position": 50}
        if kind := classes.get(entity_id.split(".")[1]):
            attributes["device_class"] = kind
        if entity_id.startswith("sensor."):
            attributes["unit_of_measurement"] = "°C" if "warmth" in entity_id else "%"
        hass.states.async_set(
            entity_id, states[entity_id] if states else which, attributes
        )


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_every_condition_of_a_device(hass, furnished):
    """Exactly as the editor gets them. They name the entity by its registry id."""
    found = await async_get_device_automations(
        hass, DeviceAutomationType.CONDITION, [furnished.device.id]
    )
    conditions = {}
    for item in found[furnished.device.id]:
        if item["domain"] == "sensor":
            item["above"] = 20
        if item["type"] in ("is_hvac_mode", "is_position", "is_tilt_position"):
            item.update(
                {"hvac_mode": "heat"} if "hvac" in item["type"] else {"above": 20}
            )
        if item["type"] == "is_preset_mode":
            item["preset_mode"] = "none"
        conditions[f"{item['domain']} {item['type']} {item.get('entity_id')}"] = item
    assert len(conditions) > 20
    assert all(len(item["entity_id"]) == 32 for item in conditions.values())
    seen = await compare(
        hass, furnished, conditions,
        [partial(furnish, hass, which) for which in ("on", "off", "unavailable", "on")],
    )  # fmt: skip
    both = [name for name, results in seen.items() if results == {True, False}]
    assert len(both) > 0.6 * len(seen), "the test says something"
    await fire(hass, furnished, 130)
    assert not ir.async_get(hass).issues


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_the_other_kinds_of_conditions(hass, furnished):
    area, label = furnished.area.id, furnished.label.label_id
    lamp = er.async_get(hass).async_get("light.lamp").id
    hass.states.async_set("person.anna", "not_home", {"latitude": 1, "longitude": 1})
    hass.states.async_set("input_datetime.late", "10:00:00",
                          {"has_time": True, "hour": 10, "minute": 0, "second": 0})  # fmt: skip
    hass.states.async_set("sensor.limit", "20")
    zone = {"condition": "zone", "entity_id": "person.anna", "zone": "zone.home"}
    window = {
        "condition": "state",
        "entity_id": ["binary_sensor.window"],
        "state": ["on"],
    }
    warm = {"condition": "numeric_state", "entity_id": ["sensor.warmth"], "above": 20}
    lit = {"condition": "light.is_on", "options": {"behavior": "any"}}
    conditions = {
        "state": window,
        "one of two states": {**window, "state": ["on", "opening"]},
        "registry id": {**window, "entity_id": lamp},
        "attribute": {**window, "entity_id": ["cover.blind"],
                      "attribute": "current_position", "state": [50]},
        "any": {**window, "match": "any", "entity_id": ["light.lamp", "switch.plug"]},
        "for": {**window, "for": {"hours": 0, "minutes": 0, "seconds": 1}},
        "numeric": warm,
        "numeric attribute": {**warm, "entity_id": ["cover.blind"],
                              "attribute": "current_position"},
        "numeric, by entity": {**warm, "above": "sensor.limit"},
        "numeric, template": {**warm, "value_template": "{{ state.state | int(0) * 2 }}"},
        "time": {"condition": "time", "after": "09:00:05", "before": "23:00:00",
                 "weekday": ["tue", "wed"]},
        "time, by entity": {"condition": "time", "before": "input_datetime.late"},
        "template": {"condition": "template",
                     "value_template": "{{ is_state('light.lamp', 'on') }}"},
        "zone": zone,
        "sun": {"condition": "sun", "after": "sunrise", "after_offset": "-01:00:00"},
        "sun is up": {"condition": "sun.is_up", "options": {}},
        "entity": {**lit, "target": {"entity_id": ["light.lamp"]}},
        "area": {**lit, "target": {"area_id": [area]}},
        "label": {**lit, "target": {"label_id": label}},
        "device": {**lit, "target": {"device_id": [furnished.device.id]}},
        "area that is gone": {**lit, "target": {"area_id": ["nowhere"]}},
        "and": {"condition": "and", "conditions": [window, warm]},
        "or": {"condition": "or", "conditions": [window, zone]},
        "not": {"condition": "not", "conditions": [window]},
        "groups in groups": {"condition": "not", "conditions": [
            {"condition": "or", "conditions": [{"and": [window, warm]}, zone]}]},
        "shorthand": "{{ is_state('switch.plug', 'on') }}",
        "switched off": {**window, "enabled": False},
        "switched off, and gone": {**window, "enabled": False, "entity_id": ["light.x"]},
        "a group with one that is off": {"condition": "and", "conditions": [
            window, {**window, "enabled": False, "entity_id": ["light.x"]}]},
        "with a name": {**window, "alias": "The window is open"},
    }  # fmt: skip
    home = {"latitude": hass.config.latitude, "longitude": hass.config.longitude}
    seen = await compare(
        hass, furnished, conditions,
        [
            partial(furnish, hass, "on"),
            partial(hass.states.async_set, "person.anna", "home",
                    {**home, "in_zones": ["zone.home"]}),
            partial(furnish, hass, "off"),
            partial(furnish, hass, "unavailable"),
            partial(hass.states.async_set, "sensor.limit", "30"),
            partial(furnish, hass, "on"),
        ],
    )  # fmt: skip
    same = {name for name, results in seen.items() if len(results) == 1}
    assert same <= {
        "time, by entity", "sun", "sun is up", "area that is gone", "attribute",
        "numeric attribute", "switched off", "switched off, and gone",
    }  # fmt: skip


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_the_entity_of_a_device_gets_a_new_name_or_goes(hass, furnished):
    registry = er.async_get(hass)
    condition = {
        "condition": "device", "domain": "light", "type": "is_on",
        "device_id": furnished.device.id,
        "entity_id": registry.async_get("light.lamp").id,
    }  # fmt: skip
    furnish(hass, "on")
    await furnished.set_up(*pages(condition))
    assert rows(furnished)["Mine"].met
    hass.states.async_remove("light.lamp")
    registry.async_update_entity("light.lamp", new_entity_id="light.new")
    hass.states.async_set("light.new", "on")
    for _ in range(5):
        await fire(hass, furnished, 1)
    assert rows(furnished)["Mine"].met
    hass.states.async_set("light.new", "off")
    await fire(hass, furnished, 1.1)
    assert not rows(furnished)["Mine"].met
    hass.states.async_remove("light.new")
    registry.async_remove("light.new")
    await fire(hass, furnished, 130)
    (issue,) = ir.async_get(hass).issues.values()
    assert issue.translation_key == "condition_fault"
    assert "was deleted" in issue.translation_placeholders["problem"]


# Traces


def steps_kept(context):
    """Return the steps of traces that a task holds on to."""
    trace = context.get(trace_cv)
    return sum(map(len, trace.values())) if trace else 0


@pytest.mark.parametrize("condition", [DOOR, LATE, TEMPLATE, SOME_TIME])
async def test_checks_leave_nothing_in_memory(hass, house, condition):
    """Each check added a step to the trace of the worker, for ever."""
    hass.states.async_set("binary_sensor.door", "on")
    await house.set_up(*pages(condition, {"or": [DOOR, WARM]}))
    worker = house.entry.runtime_data.controller._task.get_context()
    checks = []
    original = ConditionChecker.async_check

    def check(self, **more):
        checks.append(1)
        return original(self, **more)

    def count():
        gc.collect()
        return sum(type(found) is TraceElement for found in gc.get_objects())

    with patch.object(ConditionChecker, "async_check", check):
        before = count()
        for number in range(300):
            # As an integration does it, outside of any automation.
            Context().run(hass.states.async_set, "sensor.b", str(number))
            await fire(hass, house, 2)
    assert len(checks) > 600
    assert steps_kept(worker) == steps_kept(copy_context()) == 0
    assert count() - before <= 5


async def test_the_trace_of_an_automation_stays_clean(hass, house):
    """It opens the door, on which the condition of a page depends."""
    assert await async_setup_component(hass, "trace", {})

    async def open_door(_call):
        hass.states.async_set("binary_sensor.door", "on")

    hass.services.async_register("test", "open", open_door)
    automation = {
        "id": "x",
        "alias": "x",
        "triggers": [{"trigger": "event", "event_type": "go"}],
        "conditions": [{"condition": "template", "value_template": "{{ true }}"}],
        "actions": [
            {"action": "test.open"},
            {"action": "pixoo_claude.show_page", "data": {"page": "Mine"}},
        ],
    }
    await house.set_up(*pages(DOOR, WARM, TEMPLATE))
    assert await async_setup_component(hass, "automation", {"automation": automation})
    hass.bus.async_fire("go")
    await hass.async_block_till_done()
    (run,) = await async_list_traces(hass, "automation", "automation.x")
    trace = (await async_get_trace(hass, "automation.x", run["run_id"]))["trace"]
    assert set(trace) == {"trigger/0", "condition/0", "action/0", "action/1"}
    assert all(len(steps) == 1 for steps in trace.values())


async def test_loading_by_an_automation_leaves_its_trace_alone(hass, house):
    trace = {}

    async def load():
        trace_cv.set(trace)
        await house.set_up(*pages(DOOR))

    await hass.async_create_task(load())
    worker = house.entry.runtime_data.controller._task.get_context()
    assert worker.get(trace_cv) is None
    hass.states.async_set("binary_sensor.door", "on")
    for _ in range(20):
        await fire(hass, house, 1)
    assert trace == {}
