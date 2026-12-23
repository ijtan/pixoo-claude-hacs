"""Base for the entities of a panel."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .models import PixooConfigEntry


class PixooEntity(Entity):
    """An entity on the panel's device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: PixooConfigEntry, key: str) -> None:
        """Tie the entity to a config entry."""
        self._controller = entry.runtime_data.controller
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Divoom",
            model="Pixoo 64",
        )

    @property
    def available(self) -> bool:
        """Return True while the panel answers."""
        return self._controller.online is True

    async def async_added_to_hass(self) -> None:
        """Follow the controller."""
        self.async_on_remove(self._controller.add_listener(self._updated))

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Take a new entity id without a reload. Nothing here depends on it."""
        super().async_entity_id_changed(old_entity_id)

    def _updated(self) -> None:
        self.async_write_ha_state()
