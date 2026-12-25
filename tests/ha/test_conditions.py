"""Only show if: the editor, what is stored, and what happens with it."""

from copy import deepcopy
import json

import pytest

from custom_components.pixoo_claude.conditions import (
    from_old_settings,
    named_entities,
    renamed,
)
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.core import State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.json import json_bytes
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
        ({"condition": "trigger", "id": "x"}, "Triggered by"),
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
