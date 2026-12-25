"""Keeps the display in step with entities that change, move or disappear."""

from __future__ import annotations

import logging
import re
from typing import Any

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigSubentry,
)
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_call_later,
    async_track_entity_registry_updated_event,
    async_track_state_change_event,
)
from homeassistant.helpers.start import async_at_started

from . import conditions
from .const import CONF_ENTITY_ID, CONF_METERS, CONF_ONLY_IF, DOMAIN
from .controller import Controller
from .director import Director, automatic_accounts
from .models import PixooConfigEntry
from .usage import CLAUDE_DOMAIN, CODEX_DOMAIN

_LOGGER = logging.getLogger(__name__)

MISSING_AFTER = 120
"""Seconds an entity may be absent before it is reported."""


def configured_entities(subentry: ConfigSubentry) -> set[str]:
    """Return the entities a subentry refers to, without those in its condition."""
    data = subentry.data
    found = {
        value
        for key, value in data.items()
        if key == CONF_ENTITY_ID or key.endswith("_entity")
    }
    for meter in data.get(CONF_METERS) or ():
        found |= {
            value
            for key, value in meter.items()
            if key == CONF_ENTITY_ID or key.endswith("_entity")
        }
    return {value for value in found if isinstance(value, str) and value}


def named_entities(subentry: ConfigSubentry) -> set[str]:
    """Return all entities whose new name has to be followed."""
    return configured_entities(subentry) | conditions.named_entities(
        subentry.data.get(CONF_ONLY_IF)
    )


def renamed(data: Any, old: str, new: str) -> Any:
    """Return subentry data with one entity id replaced."""
    if isinstance(data, dict):
        return {
            key: conditions.renamed(value, old, new)
            if key == CONF_ONLY_IF
            else new
            if value == old and (key == CONF_ENTITY_ID or key.endswith("_entity"))
            else renamed(value, old, new)
            for key, value in data.items()
        }
    if isinstance(data, list | tuple):
        return [renamed(item, old, new) for item in data]
    return data


@callback
def async_watch(
    hass: HomeAssistant,
    entry: PixooConfigEntry,
    director: Director,
    controller: Controller,
) -> None:
    """Follow every entity the entry uses until it is unloaded."""
    checker = _Repairs(hass, entry, director)

    @callback
    def state_changed(event: Event[EventStateChangedData]) -> None:
        director.observe()
        controller.wake()
        old, new = event.data["old_state"], event.data["new_state"]
        if (
            old is None
            or new is None
            or old.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
            != new.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        ):
            checker.async_check_soon()

    @callback
    def home_changed(_event: Event[Any]) -> None:
        # Another time zone or unit system changes what is on the panel.
        controller.wake()

    entry.async_on_unload(hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, home_changed))
    director.on_problem(checker.async_check_soon)
    if director.entity_ids:
        entry.async_on_unload(
            async_track_state_change_event(hass, director.entity_ids, state_changed)
        )

    @callback
    def entity_renamed(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        data = event.data
        if data["action"] != "update" or "entity_id" not in data["changes"]:
            return
        old, new = data["changes"]["entity_id"], data["entity_id"]
        for subentry in list(entry.subentries.values()):
            if old in named_entities(subentry):
                hass.config_entries.async_update_subentry(
                    entry, subentry, data=renamed(dict(subentry.data), old, new)
                )

    if configured := {
        entity_id
        for subentry in entry.subentries.values()
        for entity_id in named_entities(subentry)
    }:
        entry.async_on_unload(
            async_track_entity_registry_updated_event(hass, configured, entity_renamed)
        )

    async def accounts_changed() -> None:
        if automatic_accounts(hass, director.options) != director.accounts:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    debouncer = Debouncer(
        hass, _LOGGER, cooldown=5, immediate=False, function=accounts_changed
    )
    entry.async_on_unload(debouncer.async_shutdown)

    @callback
    def registry_updated(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        data = event.data
        if (
            data["action"] == "update"
            and "entity_id" in data["changes"]
            and data["entity_id"] in director.condition_entities
        ):
            # The condition of a device follows its entity, but only from a start on.
            hass.config_entries.async_schedule_reload(entry.entry_id)
        entity = er.async_get(hass).async_get(event.data["entity_id"])
        if (entity is None and event.data["entity_id"] in director.entity_ids) or (
            entity is not None and entity.platform in (CLAUDE_DOMAIN, CODEX_DOMAIN)
        ):
            debouncer.async_schedule_call()

    entry.async_on_unload(
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, registry_updated)
    )

    @callback
    def account_changed(_change: ConfigEntryChange, account: ConfigEntry) -> None:
        # Pages are named after the accounts, and those can be renamed.
        if account.domain in (CLAUDE_DOMAIN, CODEX_DOMAIN):
            debouncer.async_schedule_call()

    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, account_changed)
    )
    entry.async_on_unload(async_at_started(hass, checker.async_started))


class _Repairs:
    """Reports what the user has to look at, such as an entity that does not exist."""

    def __init__(
        self, hass: HomeAssistant, entry: PixooConfigEntry, director: Director
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._director = director
        self._timer: Any = None
        self._started = False
        entry.async_on_unload(self._async_cancel)

    @callback
    def _async_cancel(self) -> None:
        if self._timer is not None:
            self._timer()
            self._timer = None

    @callback
    def async_started(self, _hass: HomeAssistant) -> None:
        """Home Assistant runs, so late entities may be expected from now on."""
        self._started = True
        self._async_clear_solved()
        self.async_check_soon()
        # A condition may need an integration that starts after this one.
        self._entry.async_create_task(
            self._hass, self._director.async_start(), "pixoo_claude conditions"
        )

    @callback
    def async_check_soon(self) -> None:
        """Clear what is solved now, and look for problems later."""
        if not self._started:
            return
        self._async_clear_solved()
        if self._timer is None:
            self._timer = async_call_later(self._hass, MISSING_AFTER, self._async_check)

    def _problems(self) -> dict[str, tuple[str, str, dict[str, str]]]:
        """Return issue id -> (subentry id, translation key, placeholders)."""
        found: dict[str, tuple[str, str, dict[str, str]]] = {}
        start = self._entry.entry_id
        for subentry in self._entry.subentries.values():
            for entity_id in configured_entities(subentry):
                if self._hass.states.get(entity_id) is None:
                    found[f"{start}_missing_{subentry.subentry_id}_{entity_id}"] = (
                        subentry.subentry_id,
                        "missing_entity",
                        {"entity_id": entity_id, "title": subentry.title},
                    )
        for subentry_id, (old, new) in self._director.unit_problems().items():
            if (stored := self._entry.subentries.get(subentry_id)) is not None:
                found[f"{start}_unit_{subentry_id}"] = (
                    subentry_id,
                    "unit_changed",
                    {
                        "entity_id": stored.data[CONF_ENTITY_ID],
                        "title": stored.title,
                        "old": old or "-",
                        "new": new or "-",
                    },
                )
        broken = self._director.condition_problems()
        for subentry_id, (missing, problem) in broken.items():
            if (stored := self._entry.subentries.get(subentry_id)) is None:
                continue
            for entity_id in missing:
                found[f"{start}_missing_{subentry_id}_{entity_id}"] = (
                    subentry_id,
                    "condition_entity",
                    {"entity_id": entity_id, "title": stored.title},
                )
            if not missing:
                found[f"{start}_condition_{subentry_id}"] = (
                    subentry_id,
                    "condition_fault",
                    {"title": stored.title, "problem": problem},
                )
        for subentry_id in self._director.missing_albums():
            if (stored := self._entry.subentries.get(subentry_id)) is not None:
                found[f"{start}_album_{subentry_id}"] = (
                    subentry_id,
                    "album_missing",
                    {"title": stored.title},
                )
        for subentry_id in self._director.radars_away():
            if (stored := self._entry.subentries.get(subentry_id)) is not None:
                found[f"{start}_radar_{subentry_id}"] = (
                    subentry_id,
                    "radar_away",
                    {"title": stored.title},
                )
        return found

    def _refresh(self) -> ir.IssuesRefresh:
        """Begin a check. Issues that it does not touch are deleted at its end.

        They are found by name, because older versions did not link them.
        """
        start = re.escape(f"{self._entry.entry_id}_")
        return ir.async_refresh_issues(self._hass, DOMAIN, issue_id_pattern=start)

    @callback
    def _async_clear_solved(self) -> None:
        with self._refresh() as refresh:
            refresh.async_keep(self._problems())

    @callback
    def _async_check(self, _now: Any) -> None:
        self._timer = None
        with self._refresh():
            for issue_id, (subentry_id, key, placeholders) in self._problems().items():
                ir.async_create_issue(
                    self._hass,
                    DOMAIN,
                    issue_id,
                    config_entry_id=self._entry.entry_id,
                    config_subentry_id=subentry_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=key,
                    translation_placeholders={
                        **placeholders,
                        "panel": self._entry.title,
                    },
                )
