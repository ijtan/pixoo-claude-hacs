"""Entities, actions, repairs, diagnostics, history and the real renderer."""

from datetime import timedelta
import io
import json
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import pytest
from pytest_homeassistant.common import async_fire_time_changed
import yaml

from custom_components.pixoo_claude import drawing, pixelkit
from custom_components.pixoo_claude.const import DOMAIN
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.history import HistoryCache, _read_line, resample
from custom_components.pixoo_claude.line import Reason
from custom_components.pixoo_claude.pixelkit.model import MessagePage, Severity
from custom_components.pixoo_claude.rotation import Often
from homeassistant.components.image import async_get_image
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .conftest import HOST, page, sensor
from .fakes import settle
from .test_v1_bugs import usage_entity

ROOT = Path(__file__).parents[2] / "custom_components" / "pixoo_claude"


async def act(hass, name, **data):
    await hass.services.async_call(DOMAIN, name, data, blocking=True)


# Entities


async def test_light(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    light = {"entity_id": "light.panel_screen"}
    assert hass.states.get("light.panel_screen").attributes["brightness"] == 204
    await hass.services.async_call(
        "light", "turn_on", {**light, "brightness_pct": 40}, blocking=True
    )
    assert home.panel.brightness == 40
    await hass.services.async_call("light", "turn_off", light, blocking=True)
    assert home.panel.screen_on is False
    assert hass.states.get("light.panel_screen").state == "off"
    count = len(home.panel.uploads)
    hass.config_entries.async_update_entry(home.entry, options={"page_seconds": 9})
    await hass.async_block_till_done()
    await home.state("sensor.a", 2)
    assert len(home.panel.uploads) == count, "still off after a reload"
    await hass.services.async_call("light", "turn_on", light, blocking=True)
    await home.wait(1)
    assert home.page.readings[0].value == 2


async def test_light_says_when_the_panel_does_not_answer(hass, home):
    await home.set_up(sensor("sensor.a"))
    home.panel.offline = True
    with pytest.raises(HomeAssistantError, match="did not answer"):
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": "light.panel_screen"}, blocking=True
        )


async def test_new_entity_ids_are_taken_in_place(hass, home):
    """No entity is removed and added again, and each still follows the panel."""
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, home.entry.entry_id)
    assert len(entries) == 5
    with patch.object(Entity, "async_remove") as removed:
        for entity in entries:
            domain = entity.entity_id.split(".")[0]
            registry.async_update_entity(
                entity.entity_id, new_entity_id=f"{domain}.kitchen"
            )
        await hass.async_block_till_done()
    removed.assert_not_called()
    for entity in entries:
        assert hass.states.get(entity.entity_id) is None
    assert hass.states.get("light.kitchen").attributes["brightness"] == 204
    home.panel.offline = True
    await home.state("sensor.a", 2)
    await home.wait(60)
    assert hass.states.get("binary_sensor.kitchen").state == "off"
    for domain in ("light", "image", "button"):
        assert hass.states.get(f"{domain}.kitchen").state == "unavailable"
    home.panel.offline = False


async def test_brightness_set_in_the_app_is_noticed(hass, home):
    await home.set_up(sensor("sensor.a"))
    home.panel.brightness = 10
    await home.wait(61)
    assert hass.states.get("light.panel_screen").attributes["brightness"] == 26


async def test_button_turns_the_page(hass, home):
    for name in "ab":
        hass.states.async_set(f"sensor.{name}", "1")
    await home.set_up(sensor("sensor.a"), sensor("sensor.b"), bars_per_page=1)
    assert home.page.readings[0].label == "sensor.a"
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.panel_next_page"}, blocking=True
    )
    await home.wait(1)
    assert home.page.readings[0].label == "sensor.b"


async def test_picture_is_large_and_sharp(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    result = await async_get_image(hass, "image.panel_picture")
    image = Image.open(io.BytesIO(result.content))
    assert (result.content_type, image.size) == ("image/png", (512, 512))
    small = image.resize((64, 64), Image.Resampling.NEAREST)
    assert small.tobytes() == home.panel.showing


@pytest.mark.parametrize(("watched", "low", "high"), [(False, 0, 1), (True, 8, 11)])
async def test_picture_state_only_moves_for_somebody_who_looks(
    hass, home, watched, low, high
):
    """Every state is a row in the database. There were 11,000 a day."""
    for name in "ab":
        hass.states.async_set(f"sensor.{name}", "1")
    await home.set_up(
        sensor("sensor.a"), sensor("sensor.b"), bars_per_page=1, page_seconds=5
    )
    states = []

    @callback
    def changed(event):
        states.append(event.data["new_state"].state)

    async_track_state_change_event(hass, "image.panel_picture", changed)
    seen = None
    for _ in range(300):
        await fire(hass, home, 2)
        shown = hass.states.get("image.panel_picture").state
        if watched and shown != seen:
            # What a browser does with a picture card.
            seen = shown
            result = await async_get_image(hass, "image.panel_picture")
            image = Image.open(io.BytesIO(result.content))
            small = image.resize((64, 64), Image.Resampling.NEAREST)
            assert small.tobytes() == home.panel.showing
    # Home Assistant itself writes every image every five minutes, with a new token.
    assert low <= len(set(states)) <= high
    assert "unavailable" not in states


async def test_picture_goes_away_with_the_panel(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    home.panel.offline = True
    await home.wait(100)
    assert hass.states.get("image.panel_picture").state == "unavailable"
    home.panel.offline = False
    await home.wait(30)
    assert hass.states.get("image.panel_picture").state != "unavailable"


async def test_unique_ids_and_names(hass, home):
    await home.set_up()
    entities = er.async_entries_for_config_entry(
        er.async_get(hass), home.entry.entry_id
    )
    assert {e.entity_id for e in entities} == {
        "binary_sensor.panel_connection",
        "button.panel_next_page",
        "image.panel_picture",
        "light.panel_screen",
        "sensor.panel_page",
    }
    assert all(e.unique_id.startswith(home.entry.entry_id) for e in entities)
    assert all(e.config_subentry_id is None for e in entities)


# Actions


async def test_message_shows_and_leaves(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    await act(
        hass,
        "show_message",
        title="Washer",
        text="Done",
        icon="washer",
        severity="warning",
        duration=20,
    )
    await home.wait(4)
    assert home.page == MessagePage("Washer", "Done", "washer", Severity.WARN)
    await home.wait(15)
    assert home.page.title == "Washer"
    await home.wait(3)
    assert home.page.title == ""


async def test_messages_wait_for_each_other(hass, home):
    """The long one gives way after 30 seconds, and comes back for its rest."""
    await home.set_up()
    await act(hass, "show_message", title="one", duration=60)
    await home.wait(1)
    await act(hass, "show_message", title="two", duration=10)
    await home.wait(25)
    assert home.page.title == "one"
    await home.wait(10)
    assert home.page.title == "two"
    await home.wait(10)
    assert home.page.title == "one"
    await home.wait(16)
    assert home.page.title == "one", "the other half of its minute"
    assert home.panel.channel == 0
    await home.wait(20)
    assert home.panel.channel == 1


async def test_message_with_the_same_title_takes_its_place(hass, home):
    await home.set_up()
    await act(hass, "show_message", title="Oven", text="180", duration=60)
    await home.wait(1)
    await act(hass, "show_message", title="Bins", duration=10)
    await act(hass, "show_message", title="oven", text="200", duration=10)
    await home.wait(5)
    assert home.page.text == "200"
    await home.wait(8)
    assert home.page.title == "Bins"
    start = home.clock.now()
    await home.wait(60)
    assert home.seen_since(start) == []


async def test_message_waits_for_an_alert(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a", critical=50), alert_seconds=60)
    start = home.clock.now()
    await home.state("sensor.a", 60)
    await act(hass, "show_message", title="Doorbell", duration=5)
    await home.wait(50)
    assert home.page.highlight, "an alert has its full time"
    await home.wait(start + 62 - home.clock.now())
    assert home.page.title == "Doorbell"
    await home.wait(10)
    assert home.page.title == ""
    assert not home.page.highlight


async def test_old_message_is_not_shown_hours_later(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a"))
    home.panel.offline = True
    await act(hass, "show_message", title="late")
    await home.wait(1000)
    home.panel.offline = False
    await home.wait(400)
    assert "late" not in {p.title for p in home.painter.pages.values()} or all(
        p.title != "late" for p in home.seen_since(0)
    )


async def test_show_page_and_its_errors(hass, home):
    hass.states.async_set("sensor.a", "1")
    hass.states.async_set("sensor.b", "1")
    hass.states.async_set("sensor.job", "idle")
    await home.set_up(
        sensor("sensor.a", key="A"),
        sensor("sensor.b"),
        page(
            "Rack",
            "sensors",
            sensors=["A"],
            show_entity="sensor.job",
            show_states=["never"],
        ),
        page("Job", "job", state_entity="sensor.job", active_states=["run"]),
    )
    assert home.page.title == ""
    await act(hass, "show_page", page="rack", duration=30)
    await home.wait(25)
    assert home.page.title == "Rack", "hidden pages can be asked for"
    await home.wait(10)
    assert home.page.title == ""
    with pytest.raises(ServiceValidationError, match="Rack, Job, Sensors 1"):
        await act(hass, "show_page", page="nope")
    with pytest.raises(ServiceValidationError, match="nothing to show"):
        await act(hass, "show_page", page="Job")
    await act(hass, "next_page", config_entry_id=home.entry.entry_id)


async def test_actions_without_a_panel(hass, home):
    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError):
        await act(hass, "next_page")


# Entities that come, go and move


async def fire(hass, home, seconds):
    await home.wait(seconds)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def test_missing_entity_becomes_a_repair_and_heals(hass, home):
    """B26."""
    hass.states.async_set("sensor.here", "1")
    await home.set_up(
        sensor("sensor.gone", title="Attic"),
        sensor("sensor.here"),
        page("Net", "usage", meters=[{"entity_id": "sensor.net", "label": "x"}]),
    )
    issues = ir.async_get(hass).issues
    await fire(hass, home, 60)
    assert not issues, "entities may be late"
    await fire(hass, home, 70)
    assert {i.translation_placeholders["entity_id"] for i in issues.values()} == {
        "sensor.gone",
        "sensor.net",
    }
    hass.states.async_set("sensor.gone", "5")
    await hass.async_block_till_done()
    assert len(issues) == 1
    await hass.config_entries.async_remove(home.entry.entry_id)
    assert not issues


async def test_a_repair_belongs_to_its_sensor(hass, home):
    """Home Assistant hides and deletes it together with the sensor."""
    await home.set_up(sensor("sensor.gone", key="A"), sensor("sensor.lost", key="B"))
    registry = ir.async_get(hass)
    old = f"{home.entry.entry_id}_missing_X_sensor.old"
    ir.async_create_issue(
        hass, DOMAIN, old, is_fixable=False,
        severity=ir.IssueSeverity.WARNING, translation_key="missing_entity",
    )  # fmt: skip
    await fire(hass, home, 130)
    assert (DOMAIN, old) not in registry.issues, "left by an older version"
    assert {
        (i.config_entry_id, i.config_subentry_id) for i in registry.issues.values()
    } == {
        (home.entry.entry_id, "A"),
        (home.entry.entry_id, "B"),
    }
    (first, second) = (issue_id for _, issue_id in registry.issues)
    ir.async_ignore_issue(hass, DOMAIN, first, True)
    hass.config_entries.async_remove_subentry(
        home.entry, registry.issues[DOMAIN, second].config_subentry_id
    )
    assert (DOMAIN, second) not in registry.issues
    await hass.async_block_till_done()
    await fire(hass, home, 130)
    assert registry.issues[DOMAIN, first].dismissed_version, "still ignored"


async def test_levels_in_a_unit_that_is_gone_become_a_repair(hass, home):
    hass.states.async_set("sensor.a", "10", {"unit_of_measurement": "W"})
    await home.set_up(sensor("sensor.a", key="A", title="Oven", critical=3000))
    issues = ir.async_get(hass).issues
    await fire(hass, home, 130)
    assert not issues
    await home.state("sensor.a", 3.4, unit_of_measurement="kW")
    await fire(hass, home, 130)
    assert not issues, "this can be converted"
    await home.state("sensor.a", 40, unit_of_measurement="°C")
    await fire(hass, home, 130)
    (issue,) = issues.values()
    assert issue.translation_key == "unit_changed"
    assert issue.translation_placeholders == {
        "entity_id": "sensor.a",
        "title": "Oven",
        "old": "W",
        "new": "°C",
        "panel": "Panel",
    }
    await home.state("sensor.a", 4000, unit_of_measurement="°C")
    assert home.page.readings[0].severity is Severity.CRITICAL, "still compared"
    await home.state("sensor.a", 10, unit_of_measurement="W")
    assert not issues


async def test_renamed_entity_is_followed(hass, home):
    """B26."""
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "sensor", "demo", "1", suggested_object_id="old"
    ).entity_id
    await home.set_up(
        sensor(old),
        page("Net", "usage", meters=[{"entity_id": old, "label": "x"}]),
        page("Job", "job", state_entity=old, active_states=["on"]),
    )
    registry.async_update_entity(old, new_entity_id="sensor.new")
    await hass.async_block_till_done()
    first, second, third = home.entry.subentries.values()
    assert first.data["entity_id"] == "sensor.new"
    assert second.data["meters"][0]["entity_id"] == "sensor.new"
    assert third.data["state_entity"] == "sensor.new"


# Diagnostics


async def test_diagnostics_hide_the_address(hass, home):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a", title="My attic", label="My loft"))
    result = await async_get_config_entry_diagnostics(hass, home.entry)
    text = json.dumps(result)
    assert HOST not in text
    assert "My attic" not in text
    assert "My loft" not in text
    assert result["panel"]["online"] is True
    assert result["pages"][0]["worth_showing"] is True


# History


def test_resample_holds_values_and_keeps_gaps():
    samples = [(10, 1.0), (25, 2.0), (30, None), (60, 4.0)]
    line = resample(samples, 0, 80, 8)
    assert line == (1.0, 1.0, None, None, None, 4.0, 4.0, 4.0)
    assert resample([], 0, 10, 3) == (None, None, None)


async def test_trend_line_comes_from_the_recorder(recorder_mock, hass, home):
    from pytest_homeassistant.components.recorder.common import (
        async_wait_recording_done,
    )

    for value in (10, 20, 30):
        hass.states.async_set("sensor.a", str(value))
        await home.wait(1201)
    await async_wait_recording_done(hass)
    await home.set_up(sensor("sensor.a", widget="sparkline", history_hours=1))
    for _ in range(50):
        await home.wait(1)
        await async_wait_recording_done(hass)
        if home.page.readings[0].history:
            break
    history = home.page.readings[0].history
    assert len(history) == 60
    assert set(history) == {10.0, 20.0, 30.0}


async def test_energy_meter_has_a_trend_line(recorder_mock, hass, freezer):
    """A total has statistics without an average, which gave an empty line."""
    from pytest_homeassistant.components.recorder.common import (
        async_wait_recording_done,
        do_adhoc_statistics,
    )

    assert await async_setup_component(hass, "sensor", {})
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    attributes = {
        "unit_of_measurement": "kWh",
        "device_class": "energy",
        "state_class": "total_increasing",
    }
    for number in range(12):
        freezer.move_to(start + timedelta(minutes=5 * number, seconds=10))
        hass.states.async_set("sensor.energy", str(number), attributes)
        await async_wait_recording_done(hass)
        freezer.move_to(start + timedelta(minutes=5 * number + 5, seconds=5))
        do_adhoc_statistics(hass, start=start + timedelta(minutes=5 * number))
        await async_wait_recording_done(hass)
    end = dt_util.utcnow()
    with patch(
        "homeassistant.components.recorder.history.state_changes_during_period"
    ) as every_state:
        line = await recorder_mock.async_add_executor_job(
            _read_line, hass, "sensor.energy", end - timedelta(hours=1), end
        )
    assert len(line) == 60
    assert [value for value in line if value is not None][-1] == 11
    every_state.assert_not_called()


async def test_words_do_not_ask_for_history(hass, home):
    hass.states.async_set("binary_sensor.door", "on")
    hass.states.async_set("sensor.a", "1")
    asked = []
    with patch.object(
        HistoryCache, "get", lambda self, entity_id, *_: asked.append(entity_id) or ()
    ):
        await home.set_up(sensor("binary_sensor.door"), sensor("sensor.a"))
    assert set(asked) == {"sensor.a"}


async def test_no_recorder_no_trend_line(hass, home, caplog):
    hass.states.async_set("sensor.a", "1")
    await home.set_up(sensor("sensor.a", widget="sparkline"))
    assert home.page.readings[0].history == ()
    assert "history" not in caplog.text


# The real renderer, and the files around the code


async def test_every_kind_of_page_draws_with_the_real_renderer(hass, home):
    hass.states.async_set("sensor.a", "21.5", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.b", "日本 open")
    hass.states.async_set("sensor.job", "running")
    usage_entity(hass, "session_usage_percent", state="100")
    await home.set_up(
        sensor("sensor.a", key="A", critical=20, icon="thermometer", color="cyan"),
        sensor("sensor.b"),
        sensor("sensor.missing"),
        page("Job", "job", state_entity="sensor.job", active_states=["running"]),
        dance=True,
    )
    await act(hass, "show_message", title="Hi", text="there", severity="critical")
    await home.wait(120)
    assert len(home.painter.pages) > 8
    for shown in home.painter.pages.values():
        for theme in pixelkit.THEME_NAMES:
            frames = drawing.draw(
                shown, pixelkit.model.Style(theme=theme, clock="12:34")
            )
            assert len(frames.still) == 64 * 64 * 3
            assert len(frames.burst) < 6 + 1
            assert drawing.preview_png(frames.still).startswith(b"\x89PNG")


@pytest.mark.parametrize(
    ("code", "shown"),
    [("0300_400C", False), ("0500_400E", False), ("0300_8003", True), (None, True)],
)
async def test_failed_print_example_from_the_docs(hass, home, tmp_path, code, shown):
    text = (ROOT.parents[1] / "docs" / "automations.md").read_text()
    blocks = text.split("```yaml\n")[1:]
    examples = [yaml.safe_load(block.split("```")[0]) for block in blocks]
    (example,) = [
        example for example in examples if example.get("alias") == "Show a failed print"
    ]
    await home.set_up()
    hass.config.config_dir = str(tmp_path)  # automations put example files there
    hass.states.async_set("sensor.printer_print_status", "running")
    hass.states.async_set("sensor.printer_task_name", "Cable clip")
    assert await async_setup_component(hass, "automation", {"automation": example})
    hass.states.async_set("sensor.printer_print_status", "failed")
    await settle()
    if code:
        hass.states.async_set("binary_sensor.printer_print_error", "on", {"code": code})
        await settle()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done()
    await home.wait(4)
    messages = [p for p in home.painter.pages.values() if isinstance(p, MessagePage)]
    assert bool(messages) is shown
    if shown:
        assert (messages[0].title, messages[0].text) == ("Print failed", "Cable clip")


def test_forms_offer_what_the_renderer_has():
    english = json.loads((ROOT / "translations" / "en.json").read_text())["selector"]
    assert set(english["icon"]["options"]) == {"none", *pixelkit.ICON_NAMES}
    assert set(english["color"]["options"]) == set(pixelkit.ACCENT_NAMES)
    assert set(english["theme"]["options"]) == set(pixelkit.THEME_NAMES)
    assert set(english["widget"]["options"]) == {
        kind.value for kind in pixelkit.model.WidgetKind
    }
    assert set(english["layout"]["options"]) == {
        layout.value for layout in pixelkit.model.Layout
    }
    assert set(english["how_often"]["options"]) == {often.value for often in Often}
    entity = json.loads((ROOT / "translations" / "en.json").read_text())["entity"]
    reasons = entity["sensor"]["page"]["state_attributes"]["reason"]["state"]
    assert set(reasons) == {reason.value for reason in Reason}
    v1_icons = {"none", "bolt", "cal", "star", "dot", "square"}
    v1_colours = {"white", "orange", "green", "amber", "red", "blue", "cyan", "magenta"}
    assert v1_icons <= set(english["icon"]["options"])
    assert v1_colours <= set(english["color"]["options"])
    services = yaml.safe_load((ROOT / "services.yaml").read_text())
    icon = services["show_message"]["fields"]["icon"]["selector"]["select"]
    assert set(icon["options"]) == {"none", *pixelkit.ICON_NAMES}
