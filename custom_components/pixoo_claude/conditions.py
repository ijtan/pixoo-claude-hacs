"""The condition of a page: Home Assistant's own, as in an automation."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from contextvars import Context
from copy import deepcopy
from datetime import datetime, timedelta
import re
from typing import Any

from jinja2 import Environment, TemplateError, meta

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.condition import (
    async_extract_entities,
    async_from_config,
    async_validate_conditions_config,
)
from homeassistant.helpers.condition.models import ConditionChecker
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.selector import ConditionSelector
from homeassistant.helpers.template import is_template_string
from homeassistant.helpers.trace import suppress_template_error_logging_cv

from .const import CONF_SHOW_ENTITY, CONF_SHOW_STATES

LOOK_EVERY = timedelta(seconds=1)
"""Only for conditions that change without a new state, such as a time."""

DELETED = "It uses a device or an entity that was deleted"
_TEMPLATES = Environment(
    extensions=["jinja2.ext.loopcontrols", "jinja2.ext.do"], autoescape=True
)
"""Only to read templates. Home Assistant renders them."""
_REGISTRY_ID = re.compile(r"\b[0-9a-f]{32}\b")
"""How the editor names the entity of a device. Of no use to people."""
_ENTITY_ID = re.compile(r"(?<![\w.])[a-z0-9_]+\.[a-z0-9_]+(?![\w.])")


class TriggerConditionError(HomeAssistantError):
    """The condition needs a trigger, and a page has none."""


class RawConditionSelector(ConditionSelector):
    """Checks conditions, and returns them as they were written.

    The original returns templates and durations as objects, which cannot be
    stored in a config entry.
    """

    def __call__(self, data: Any) -> Any:
        """Validate the conditions."""
        super().__call__(deepcopy(data))
        return data


def _strings(data: Any) -> Iterable[str]:
    if isinstance(data, str):
        yield data
    elif isinstance(data, Mapping):
        for value in data.values():
            yield from _strings(value)
    elif isinstance(data, list | tuple):
        for value in data:
            yield from _strings(value)


def _needs_trigger(data: Any) -> bool:
    """Return True for "Triggered by", and templates with what only automations have."""
    if isinstance(data, Mapping):
        return data.get("condition") == "trigger" or any(
            map(_needs_trigger, data.values())
        )
    if isinstance(data, list | tuple):
        return any(map(_needs_trigger, data))
    if not isinstance(data, str) or not is_template_string(data):
        return False
    try:
        unknown = meta.find_undeclared_variables(_TEMPLATES.parse(data))
    except TemplateError:
        return False  # Home Assistant says better what is wrong with it
    return not unknown.isdisjoint(("this", "trigger"))


def named_entities(conditions: Any) -> set[str]:
    """Return everything that looks like an entity id, also inside templates."""
    return {
        found for text in _strings(conditions) for found in _ENTITY_ID.findall(text)
    }


def _with_entities(conditions: Any, change: Callable[[str], str]) -> Any:
    """Return the conditions with each entity id changed, also inside templates."""
    if isinstance(conditions, str):
        return _ENTITY_ID.sub(lambda found: change(found[0]), conditions)
    if isinstance(conditions, Mapping):
        return {key: _with_entities(it, change) for key, it in conditions.items()}
    if isinstance(conditions, list | tuple):
        return [_with_entities(it, change) for it in conditions]
    return conditions


def renamed(conditions: Any, old: str, new: str) -> Any:
    """Return the conditions with one entity id replaced."""
    return _with_entities(conditions, lambda known: new if known == old else known)


def without_towns(conditions: Any) -> Any:
    """Return the conditions for diagnostics. Weather is often named after a town."""
    return _with_entities(
        conditions,
        lambda known: "weather.**" if known.startswith("weather.") else known,
    )


def from_old_settings(
    data: Mapping[str, Any], state: State | None
) -> list[dict[str, Any]]:
    """Return the condition of a page from before 2.3.0 for the editor.

    It did not look at capitals, and Home Assistant does. So every spelling that
    the entity may use is in it.
    """
    entity_id = data.get(CONF_SHOW_ENTITY)
    states = [str(word) for word in data.get(CONF_SHOW_STATES) or ()]
    if not entity_id or not states:
        return []
    known = [state.state, *state.attributes.get("options", ())] if state else []
    words = {word.casefold() for word in states}
    spellings = dict.fromkeys(
        [
            *(spelling for word in states for spelling in (word, word.lower())),
            *(str(word) for word in known if str(word).casefold() in words),
        ]
    )
    return [
        {"condition": "state", "entity_id": entity_id, "state": [*spellings]},
    ]


async def async_validate(hass: HomeAssistant, conditions: Any) -> list[Any]:
    """Return conditions that can be used. Raises when they cannot."""
    if _needs_trigger(conditions):
        raise TriggerConditionError("It uses a trigger, and a page has none")
    checked = ConditionSelector()(deepcopy(conditions))
    return await async_validate_conditions_config(hass, checked)


def problem_text(error: Exception) -> str:
    """Return what is wrong in one line. The last one is the most exact."""
    lines = str(error).strip().splitlines()
    if not lines:
        return type(error).__name__
    text = lines[-1].strip()
    if _REGISTRY_ID.search(text):
        return DELETED
    return text


def _in_use(conditions: Iterable[Any]) -> Iterable[Any]:
    """Return the conditions that are not switched off, without their groups."""
    for item in conditions:
        if not isinstance(item, Mapping) or item.get("enabled") is False:
            continue  # a template, or nothing to look at
        if isinstance(group := item.get("conditions"), list):
            yield from _in_use(group)
        else:
            yield item


class PageCondition:
    """Follows the conditions of one page. Until it knows better, they are not met."""

    def __init__(
        self, hass: HomeAssistant, conditions: Any, changed: Callable[[], None]
    ) -> None:
        """Take the conditions as they were stored."""
        self._hass = hass
        self._stored = conditions
        self._changed = changed
        self._checkers: list[ConditionChecker] = []
        self._stop: list[CALLBACK_TYPE] = []
        self._ready = False
        self._looked = False
        self._named: frozenset[str] = frozenset()
        """Entity ids, and registry ids from the conditions of a device."""
        self.met = False
        self.problem = "Not looked at yet"
        """Why nobody can tell whether it is met, or nothing."""

    async def async_start(self) -> None:
        """Begin to follow them. After a fault this can be tried again."""
        if self._ready:
            return
        try:
            valid = await async_validate(self._hass, self._stored)
            self._named = frozenset(
                name for item in _in_use(valid) for name in async_extract_entities(item)
            )
            for item in valid:
                checker = await async_from_config(self._hass, item)
                self._checkers.append(checker)
                self._stop.append(await checker.async_track_changes(self._look_again))
        except Exception as err:
            # Whatever it is, the other pages go on.
            self.stop()
            self.problem = problem_text(err)
            return
        self._ready = True
        if any(checker.needs_polling for checker in self._checkers):
            self._stop.append(
                async_track_time_interval(
                    self._hass, self._look_again, LOOK_EVERY, cancel_on_shutdown=True
                )
            )
        self.look()

    @callback
    def stop(self) -> None:
        """Let go of everything."""
        self._ready = False
        self.met = False
        for stop in self._stop:
            stop()
        for checker in self._checkers:
            checker.async_unload()
        self._stop, self._checkers = [], []

    @property
    def entity_ids(self) -> frozenset[str]:
        """Return the entities it looks at, by the ids they have now."""
        registry = er.async_get(self._hass)
        found = (er.async_resolve_entity_id(registry, name) for name in self._named)
        return frozenset(entity_id for entity_id in found if entity_id)

    @property
    def _was_deleted(self) -> bool:
        registry = er.async_get(self._hass)
        return any(
            er.async_resolve_entity_id(registry, name) is None for name in self._named
        )

    @property
    def missing(self) -> list[str]:
        """Return the entities that do not exist."""
        return sorted(
            entity_id
            for entity_id in self.entity_ids
            if self._hass.states.get(entity_id) is None
        )

    @callback
    def _look_again(self, _now: datetime | None = None) -> None:
        before = self.met, self.problem
        self.look()
        if (self.met, self.problem) != before:
            self._changed()

    @callback
    def look(self) -> None:
        """Find out whether they are met now.

        Each check writes a step into the trace of whoever is running: the automation
        that changed a state, or the display worker, which would keep them all. So it
        runs where there is no trace, and what it writes is gone after it.
        """
        if self._ready:
            Context().run(self._look)
            self._looked = True

    def _look(self) -> None:
        if self._was_deleted:
            self.met, self.problem = False, DELETED
            return
        if missing := self.missing:
            # Some conditions would call this "not met", and "not" the opposite.
            self.met, self.problem = False, f"{missing[0]} does not exist"
            return
        met, problem = True, ""
        for checker in self._checkers:
            try:
                # Home Assistant logs a name that it does not know, each time.
                suppress_template_error_logging_cv.set(self._looked)
                if checker.async_check() is False:
                    met, problem = False, ""
                    break
            except Exception as err:
                met, problem = False, problem_text(err)
        self.met, self.problem = met, problem
