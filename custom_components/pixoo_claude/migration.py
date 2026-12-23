"""Changes to stored config entries."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import (
    CONF_COLOR,
    CONF_CRITICAL,
    CONF_DIRECTION,
    CONF_ENTITY_ID,
    CONF_HOLD_MINUTES,
    CONF_LEVEL_UNIT,
    CONF_THRESHOLD,
    CONF_WIDGET,
    HIGH_IS_BAD,
    SUBENTRY_SENSOR,
)
from .pixelkit.model import WidgetKind
from .sources import current_unit, to_number


@callback
def migrate_1_1(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Go from 1.1 to 1.2 by adding keys only, so 1.0.16 can still load it.

    The IP address was the unique id. It says nothing about which panel it is
    and changes with the network, so it goes.
    """
    for subentry in list(entry.subentries.values()):
        if subentry.subentry_type != SUBENTRY_SENSOR:
            continue
        added: dict[str, object] = {
            CONF_WIDGET: WidgetKind.BAR.value,
            CONF_DIRECTION: HIGH_IS_BAD,
            CONF_HOLD_MINUTES: 0,
        }
        threshold = to_number(subentry.data.get(CONF_THRESHOLD)) or 0.0
        if threshold > 0:
            added[CONF_CRITICAL] = threshold
        unit = current_unit(hass, str(subentry.data.get(CONF_ENTITY_ID)))
        if unit is not None:
            added[CONF_LEVEL_UNIT] = unit
        if CONF_COLOR not in subentry.data:
            added[CONF_COLOR] = "white"
        hass.config_entries.async_update_subentry(
            entry, subentry, data={**added, **subentry.data}
        )
    hass.config_entries.async_update_entry(entry, unique_id=None, minor_version=2)
