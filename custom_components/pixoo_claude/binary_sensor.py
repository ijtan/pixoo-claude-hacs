"""Shows whether the panel answers."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import PixooEntity
from .models import PixooConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PixooConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the connectivity sensor."""
    async_add_entities([PixooConnectivity(entry, "connectivity")])


class PixooConnectivity(PixooEntity, BinarySensorEntity):
    """On while the panel answers."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        """Return True always: being away is what this sensor reports."""
        return True

    @property
    def is_on(self) -> bool | None:
        """Return whether the panel answers, or None before the first try."""
        return self._controller.online
