"""Actions for automations and scripts."""

from __future__ import annotations

import probatio as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .models import PixooConfigEntry, PixooData
from .pixelkit import ICON_NAMES
from .pixelkit.model import MessagePage, Severity

SERVICE_SHOW_MESSAGE = "show_message"
SERVICE_NEXT_PAGE = "next_page"
SERVICE_SHOW_PAGE = "show_page"

ATTR_PANEL = "config_entry_id"
ATTR_TITLE = "title"
ATTR_TEXT = "text"
ATTR_ICON = "icon"
ATTR_SEVERITY = "severity"
ATTR_DURATION = "duration"
ATTR_PAGE = "page"

SEVERITIES = {
    "info": Severity.OK,
    "warning": Severity.WARN,
    "critical": Severity.CRITICAL,
}

_PANEL = {vol.Optional(ATTR_PANEL): cv.string}
_DURATION = vol.All(vol.Coerce(float), vol.Range(min=2, max=3600))

MESSAGE_SCHEMA = vol.Schema(
    {
        **_PANEL,
        vol.Required(ATTR_TITLE): cv.string,
        vol.Optional(ATTR_TEXT, default=""): cv.string,
        vol.Optional(ATTR_ICON, default="none"): vol.In(("none", *ICON_NAMES)),
        vol.Optional(ATTR_SEVERITY, default="info"): vol.In(list(SEVERITIES)),
        vol.Optional(ATTR_DURATION, default=15): _DURATION,
    }
)
PAGE_SCHEMA = vol.Schema(
    {
        **_PANEL,
        vol.Required(ATTR_PAGE): cv.string,
        vol.Optional(ATTR_DURATION): _DURATION,
    }
)


def _panels(call: ServiceCall) -> list[PixooData]:
    """Return the panel that was asked for, or all of them."""
    entries: list[PixooConfigEntry] = call.hass.config_entries.async_entries(DOMAIN)
    if wanted := call.data.get(ATTR_PANEL):
        entries = [entry for entry in entries if entry.entry_id == wanted]
    loaded = [entry for entry in entries if entry.state is ConfigEntryState.LOADED]
    if not loaded:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_panel"
        )
    return [entry.runtime_data for entry in loaded]


async def _show_message(call: ServiceCall) -> None:
    page = MessagePage(
        title=call.data[ATTR_TITLE],
        text=call.data[ATTR_TEXT],
        icon=call.data[ATTR_ICON],
        severity=SEVERITIES[call.data[ATTR_SEVERITY]],
    )
    for panel in _panels(call):
        panel.director.show_message(page, call.data[ATTR_DURATION])
        panel.controller.wake()


async def _next_page(call: ServiceCall) -> None:
    for panel in _panels(call):
        panel.controller.next_page()


async def _show_page(call: ServiceCall) -> None:
    name = call.data[ATTR_PAGE]
    panels = _panels(call)
    having = [panel for panel in panels if panel.director.has_page(name)]
    if not having:
        names = dict.fromkeys(
            page for panel in panels for page in panel.director.page_names
        )
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_page",
            translation_placeholders={"page": name, "pages": ", ".join(names) or "-"},
        )
    shown = False
    for panel in having:
        if panel.director.show_page(name, call.data.get(ATTR_DURATION)):
            shown = True
            panel.controller.wake()
    if not shown:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="empty_page",
            translation_placeholders={"page": name},
        )


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(
        DOMAIN, SERVICE_SHOW_MESSAGE, _show_message, MESSAGE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_NEXT_PAGE, _next_page, vol.Schema(_PANEL)
    )
    hass.services.async_register(DOMAIN, SERVICE_SHOW_PAGE, _show_page, PAGE_SCHEMA)
