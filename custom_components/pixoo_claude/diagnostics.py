"""Diagnostics download."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.components.weather.const import DOMAIN as WEATHER_DOMAIN
from homeassistant.core import HomeAssistant

from .conditions import without_towns
from .const import (
    CONF_ALBUM,
    CONF_ALBUM_PARENT,
    CONF_IP_ADDRESS,
    CONF_LABEL,
    CONF_NAME,
    CONF_ONLY_IF,
)
from .models import PixooConfigEntry

TO_REDACT = {
    CONF_ALBUM,
    CONF_ALBUM_PARENT,
    CONF_IP_ADDRESS,
    CONF_LABEL,
    CONF_NAME,
    "title",
    "unique_id",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PixooConfigEntry
) -> dict[str, Any]:
    """Return what helps to find a fault, without addresses and names."""
    data = entry.runtime_data
    stored = async_redact_data(entry.as_dict(), TO_REDACT)
    for subentry in stored["subentries"]:
        # Weather entities are often called after the town.
        towns = {
            key
            for key, value in subentry["data"].items()
            if isinstance(value, str) and value.startswith(f"{WEATHER_DOMAIN}.")
        }
        subentry["data"] = async_redact_data(subentry["data"], towns)
        if CONF_ONLY_IF in subentry["data"]:
            subentry["data"] = {
                **subentry["data"],
                CONF_ONLY_IF: without_towns(subentry["data"][CONF_ONLY_IF]),
            }
    return {
        "entry": stored,
        "panel": data.controller.describe(),
        "pages": data.director.describe(),
        "rain_maps": data.director.describe_radars(),
        "photos": data.director.describe_photos(),
        "moons": data.director.describe_moons(),
    }
