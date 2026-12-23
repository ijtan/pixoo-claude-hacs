"""More than one account of the same service."""

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude.usage import (
    CLAUDE_DOMAIN,
    CODEX_DOMAIN,
    combined,
    find_accounts,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

SERVICES = {
    CLAUDE_DOMAIN: ("session_usage_percent", "week_usage_percent"),
    CODEX_DOMAIN: ("five_hour_usage", "weekly_usage"),
}


def account(hass, title, *, domain=CLAUDE_DOMAIN, used=10, meters=2):
    """Add an account with this name for its config entry."""
    entry = MockConfigEntry(domain=domain, title=title)
    entry.add_to_hass(hass)
    for key in SERVICES[domain][-meters:]:
        entity = er.async_get(hass).async_get_or_create(
            "sensor", domain, f"{entry.entry_id}_{key}", config_entry=entry
        )
        hass.states.async_set(entity.entity_id, str(used))
    return entry


def titles(hass, domain=CLAUDE_DOMAIN):
    return [found.title for found in find_accounts(hass, domain)]


async def test_two_claude_accounts_get_a_page_each(hass):
    """Every account is found, with its own title and its own meters."""
    account(hass, "Claude Usage")
    account(hass, "Claude Usage")

    accounts = find_accounts(hass, CLAUDE_DOMAIN)

    assert [found.title for found in accounts] == ["Claude", "Claude 2"]
    assert all(len(found.meters) == 2 for found in accounts)
    assert not accounts[0].entity_ids() & accounts[1].entity_ids()
    assert len(combined(accounts)) == 1


async def test_one_account_keeps_the_plain_title(hass):
    """A name is only worth its room when there is something to tell apart."""
    account(hass, "Claude Usage (Alex - Max)")
    account(hass, "Example Team", domain=CODEX_DOMAIN)
    for domain, title in ((CLAUDE_DOMAIN, "Claude"), (CODEX_DOMAIN, "Codex")):
        (found,) = find_accounts(hass, domain)
        assert (found.title, found.heading, found.owners) == (title, "", ())


@pytest.mark.parametrize(
    ("entries", "expected", "headings"),
    [
        (
            ["Claude Usage (Alex)", "Claude Usage (Sam)"],
            ["Claude Alex", "Claude Sam"],
            ["ALEX", "SAM"],
        ),
        (
            ["Claude Usage (Alex - Max)", "Claude Usage (Sam - Pro)"],
            ["Claude Alex", "Claude Sam"],
            ["ALEX", "SAM"],
        ),
        # The same person twice: the plan tells them apart.
        (
            ["Claude Usage (Alex - Max)", "Claude Usage (Alex - Pro)"],
            ["Claude Alex Max", "Claude Alex Pro"],
            ["ALEX MAX", "ALEX PRO"],
        ),
        (
            ["Claude Usage (Alex)", "Claude Usage (alex)", "Claude Usage"],
            ["Claude Alex", "Claude alex 2", "Claude 3"],
            ["ALEX", "ALEX 2", "Claude 3"],
        ),
        # Names the user gave.
        (
            ["Work", "Home Claude", "claude: Club", "Claudette", "Claude-Lab"],
            [f"Claude {n}" for n in ("Work", "Home", "Club", "Claudette", "Lab")],
            ["WORK", "HOME", "CLUB", "CLAUDETTE", "LAB"],
        ),
        # Never a whole e-mail address.
        (
            ["Claude Usage (alex@example.com - Max)", "sam@example.org"],
            ["Claude alex", "Claude sam"],
            ["ALEX", "SAM"],
        ),
        (
            ["Claude Usage (info@a.example)", "Claude Usage (info@b.example)"],
            ["Claude info", "Claude info 2"],
            ["INFO", "INFO 2"],
        ),
        # Too long for the panel, and different only at the end.
        (
            ["Example Company Marketing", "Example Company Sales"],
            ["Claude Example Company Marketing", "Claude Example Company Sales"],
            ["MARKETING", "SALES"],
        ),
        (["", "  "], ["Claude", "Claude 2"], ["Claude", "Claude 2"]),
        (["Claude Usage", "Claude 2"], ["Claude", "Claude 2"], ["Claude", "2"]),
    ],
)
async def test_accounts_are_told_apart_by_name(hass, entries, expected, headings):
    """Titles come from the names of the config entries and are all different."""
    for title in entries:
        account(hass, title)
    accounts = find_accounts(hass, CLAUDE_DOMAIN)
    assert [found.title for found in accounts] == expected
    assert [found.heading for found in accounts] == headings
    assert len({title.casefold() for title in expected}) == len(expected)


async def test_codex_accounts_are_called_after_their_workspace(hass):
    """The other integration uses the name of the workspace as the title."""
    account(hass, "Codex Usage", domain=CODEX_DOMAIN)
    account(hass, "Example Team", domain=CODEX_DOMAIN)
    assert titles(hass, CODEX_DOMAIN) == ["Codex", "Codex Example Team"]


async def test_pages_carry_the_names(hass, home):
    """The page, the action and the meters all say whose it is."""
    account(hass, "Claude Usage (Alex)", used=30)
    account(hass, "Claude Usage (Sam)", used=60)
    await home.set_up()
    await home.wait(20)
    pages = {page.title: page for page in home.seen_since(0)}
    assert [meter.used for meter in pages["ALEX"].meters] == [30, 30]
    assert [meter.used for meter in pages["SAM"].meters] == [60, 60]
    assert {meter.owner for meter in pages["SAM"].meters} == {"Sam"}


async def test_two_accounts_on_one_page_say_whose_each_meter_is(hass, home):
    """Also when both are of the same service."""
    account(hass, "Claude Usage (Alex)", used=30)
    account(hass, "Claude Usage (Sam)", used=60)
    await home.set_up(combine_usage=True)
    assert [(meter.owner, meter.used) for meter in home.page.meters] == [
        ("Alex", 30), ("Alex", 30), ("Sam", 60), ("Sam", 60),
    ]  # fmt: skip


async def test_three_accounts_keep_a_page_each(hass):
    """Also when their meters would fit: there is no room for three names."""
    for title in ("Alex", "Sam", "Kim"):
        account(hass, title, meters=1)
    accounts = find_accounts(hass, CLAUDE_DOMAIN)
    assert combined(accounts) == accounts


async def test_renamed_account_renames_its_page(hass, home):
    """The new name shows at once. What automations use goes on working."""
    account(hass, "Claude Usage (Alex)", used=30)
    second = account(hass, "Claude Usage (Sam)", used=60)
    await home.set_up()

    async def show(name):
        await hass.services.async_call(
            "pixoo_claude", "show_page", {"page": name}, blocking=True
        )
        await home.wait(1)
        return home.page.title

    assert await show("Claude Sam") == "SAM"
    hass.config_entries.async_update_entry(second, title="Work")
    await home.wait(10)
    await hass.async_block_till_done()
    await home.wait(1)
    assert await show("Claude Work") == "WORK"
    assert await show("Claude") == "ALEX"
    assert await show("Claude 2") == "WORK", "the numbers stay"
    assert await show(f"claude:{second.entry_id}") == "WORK"
    with pytest.raises(ServiceValidationError):
        await show("Claude Sam")


async def test_other_changes_of_an_account_do_not_start_over(hass, home):
    """These integrations store a new token every few hours."""
    first = account(hass, "Claude Usage (Alex)")
    account(hass, "Claude Usage (Sam)")
    await home.set_up()
    director = home.entry.runtime_data.director
    hass.config_entries.async_update_entry(first, data={"token": "made-up"})
    await home.wait(10)
    await hass.async_block_till_done()
    assert home.entry.runtime_data.director is director
