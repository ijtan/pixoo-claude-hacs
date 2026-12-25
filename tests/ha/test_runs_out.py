"""The day on which a week will be used up: when it is said, and when it is not."""

from datetime import UTC, datetime, timedelta

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude.usage import CLAUDE_DOMAIN, WEEK, RunsOut
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .conftest import page

RESET = datetime(2026, 12, 7, 12, tzinfo=UTC)
"""A Monday."""
START = RESET - WEEK


async def look(hass, steps, zone="UTC"):
    """Follow a week. Each step is the hours that passed and the percent used."""
    await hass.config.async_set_time_zone(zone)
    runs_out, said = RunsOut(), []
    for hours, used in steps:
        runs_out.look(used, RESET, WEEK, START + timedelta(hours=hours))
        said.append(f"{runs_out.day:%a}" if runs_out.day else "")
    return said


@pytest.mark.parametrize(
    ("hours", "used", "said"),
    [
        (84, 50, ""),  # half of the week and half of the time
        (60, 50, "Sat"),  # 120 hours after Monday noon
        (72, 90, "Thu"),
        (84, 69, ""),  # full less than two days before the reset
        (84, 71, "Sat"),
        (20, 60, ""),  # the first day says little
        (30, 45, ""),  # not half used
        (72, 100, ""),  # it is full, which the page says already
        (72, 0, ""),
        (167, 99, ""),
        (169, 90, ""),  # the reset is late
        (-1, 90, ""),
    ],
)
async def test_when_it_is_said(hass, hours, used, said):
    assert await look(hass, [(hours, used)]) == [said]


async def test_it_is_taken_back_late(hass):
    """Nothing flips when the pace changes a little."""
    steps = [(60, 50), (70, 53), (80, 60), (90, 60), (100, 60), (110, 60)]
    assert await look(hass, steps) == ["Sat", "Sat", "Sat", "", "", ""]
    # Without the first ones the same numbers are not worth a word.
    assert await look(hass, steps[1:3]) == ["", ""]


async def test_the_day_does_not_go_back_and_forth(hass):
    """The estimate moves between 23:00 on Friday and 1:00 on Saturday."""
    steps = [(60, 60 / 107 * 100), (61, 61 / 109 * 100), (62, 62 / 107 * 100)]
    assert await look(hass, steps) == ["Fri", "Fri", "Fri"]
    assert await look(hass, [*steps, (66, 66 / 116 * 100)]) == ["Fri"] * 3 + ["Sat"]


async def test_a_day_that_is_over_is_not_named(hass):
    steps = [(60, 60 / 83 * 100), (84.5, 97)]
    assert await look(hass, steps) == ["Thu", "Fri"]


@pytest.mark.parametrize(
    ("zone", "said"),
    [
        ("Europe/London", "Fri"),
        ("America/New_York", "Fri"),
        ("America/Sao_Paulo", "Fri"),
        ("Asia/Tokyo", "Sat"),
        ("Australia/Sydney", "Sat"),
    ],
)
async def test_the_day_is_that_of_the_home(hass, zone, said):
    """Friday at 18:00 in London is Saturday in Tokyo."""
    assert await look(hass, [(51, 50)], zone) == [said]


def claude(hass, *, used, resets):
    """Add a Claude account with these numbers for its week."""
    entry = MockConfigEntry(domain=CLAUDE_DOMAIN, title="Claude Usage")
    entry.add_to_hass(hass)
    ids = {}
    for key in (
        "session_usage_percent", "session_reset_time",
        "week_usage_percent", "week_reset_time",
    ):  # fmt: skip
        entity = er.async_get(hass).async_get_or_create(
            "sensor", CLAUDE_DOMAIN, f"{entry.entry_id}_{key}", config_entry=entry
        )
        ids[key] = entity.entity_id
    hass.states.async_set(ids["session_usage_percent"], "80")
    hass.states.async_set(
        ids["session_reset_time"], (dt_util.utcnow() + timedelta(hours=4)).isoformat()
    )
    hass.states.async_set(ids["week_usage_percent"], str(used))
    hass.states.async_set(ids["week_reset_time"], resets.isoformat())
    return ids


async def test_on_the_page(hass, home):
    """Tuesday 9:00: four days are over, and three to go."""
    await hass.config.async_set_time_zone("UTC")
    ids = claude(hass, used=90, resets=dt_util.utcnow() + timedelta(days=3))
    await home.set_up()
    session, week = home.page.meters
    assert (session.runs_out, week.runs_out) == ("", "Tue")
    assert week.resets_in_s == 3 * 86400

    await home.state(ids["week_usage_percent"], "unavailable")
    assert home.page.meters[1].runs_out == "", "nobody knows"
    await home.state(ids["week_usage_percent"], 90)
    assert home.page.meters[1].runs_out == "Tue"
    await home.state(ids["week_usage_percent"], 100)
    assert home.page.meters[1].runs_out == ""
    await home.state(ids["week_usage_percent"], 0)
    assert home.page.meters[1].runs_out == ""


async def test_it_can_be_switched_off(hass, home):
    claude(hass, used=90, resets=dt_util.utcnow() + timedelta(days=3))
    await home.set_up(runs_out=False)
    assert home.page.meters[1].runs_out == ""


async def test_a_limit_of_your_own_has_no_known_length(hass, home):
    hass.states.async_set("sensor.data", "90")
    hass.states.async_set(
        "sensor.reset",
        (dt_util.utcnow() + timedelta(days=3)).isoformat(),
        {"device_class": "timestamp"},
    )
    meter = {
        "entity_id": "sensor.data", "label": "Data", "reset_entity": "sensor.reset",
    }  # fmt: skip
    await home.set_up(page("Data", "usage", meters=[meter]))
    (shown,) = home.page.meters
    assert shown.resets_in_s == 3 * 86400
    assert shown.runs_out == ""
