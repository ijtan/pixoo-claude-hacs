"""The blueprints in the repository, with Home Assistant's own rules for them."""

from pathlib import Path
import re
from urllib.parse import parse_qs, urlparse

import pytest

from custom_components.pixoo_claude.pixelkit.model import MessagePage
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint import Blueprint
from homeassistant.setup import async_setup_component
from homeassistant.util import yaml as yaml_util

from .conftest import page, sensor

ROOT = Path(__file__).parents[2]
FILES = sorted((ROOT / "blueprints/automation/pixoo_claude").glob("*.yaml"))


@pytest.mark.parametrize("file", FILES, ids=lambda file: file.stem)
def test_blueprint_is_valid(file):
    blueprint = Blueprint(
        yaml_util.load_yaml_dict(file),
        expected_domain="automation",
        path=file.name,
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )
    assert blueprint.validate() is None
    assert blueprint.metadata["source_url"].endswith(str(file.relative_to(ROOT)))
    for name, item in blueprint.inputs.items():
        assert item["name"], name
        assert item["description"], name


def test_documentation_has_a_link_to_each():
    text = (ROOT / "docs/automations.md").read_text()
    links = re.findall(r"https://my\.home-assistant\.io/redirect/\S+?(?=\))", text)
    found = {
        parse_qs(urlparse(link).query)["blueprint_url"][0]
        for link in links
        if "/blueprint_import/" in link
    }
    assert found == {
        yaml_util.load_yaml_dict(f)["blueprint"]["source_url"] for f in FILES
    }


async def test_automations_from_the_blueprints(hass, home, tmp_path):
    folder = tmp_path / "blueprints/automation/pixoo_claude"
    folder.mkdir(parents=True)
    for file in FILES:
        (folder / file.name).write_text(file.read_text())
    hass.config.config_dir = str(tmp_path)
    for name in "ab":
        hass.states.async_set(f"sensor.{name}", "1")
    hass.states.async_set("binary_sensor.door", "off")
    await home.set_up(
        sensor("sensor.a", key="A"),
        sensor("sensor.b", key="B"),
        page("Door", "sensors", sensors=["A"], how_often="events"),
        page("Other", "sensors", sensors=["B"]),
    )
    bell = {"trigger": "state", "entity_id": "binary_sensor.door", "to": "on"}
    automations = [
        {
            "alias": stem,
            "use_blueprint": {
                "path": f"pixoo_claude/{stem}.yaml",
                "input": {"trigger": [bell], **given},
            },
        }
        for stem, given in (
            ("show_page", {"page": "door", "duration": 20}),
            ("show_message", {"title": "Bell {{ 1 + 1 }}", "duration": 10}),
        )
    ]
    assert await async_setup_component(hass, "automation", {"automation": automations})
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.door", "on")
    await hass.async_block_till_done()
    await home.wait(5)
    assert home.page == MessagePage("Bell 2")
    await home.wait(10)
    assert home.page.title == "Door"
    await home.wait(20)
    assert home.page.title == "Other"
