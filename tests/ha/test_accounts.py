"""More than one account of the same service."""

from custom_components.pixoo_claude.usage import CLAUDE_DOMAIN, combined, find_accounts

from .test_v1_bugs import usage_entity


async def test_two_claude_accounts_get_a_page_each(hass):
    """Every account is found, with its own title and its own meters."""
    for account in ("one", "two"):
        for key in ("session_usage_percent", "week_usage_percent"):
            usage_entity(hass, key, account=account, state="10")

    accounts = find_accounts(hass, CLAUDE_DOMAIN)

    assert [account.title for account in accounts] == ["Claude", "Claude 2"]
    assert all(len(account.meters) == 2 for account in accounts)
    assert not accounts[0].entity_ids() & accounts[1].entity_ids()
    assert len(combined(accounts)) == 1
