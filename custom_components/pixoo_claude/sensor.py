"""Says which page is on the panel, and why."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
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
    """Add the sensor."""
    async_add_entities([PixooPage(entry, "page")])


class PixooPage(PixooEntity, SensorEntity):
    """The name of the page on the panel.

    It changes every few seconds, and each change is a row in the database. So it
    is off until somebody wants to know, and says no more than the name.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _unrecorded_attributes = frozenset({"reason"})
    _said: tuple[str | None, str | None, bool] | None = None

    @property
    def native_value(self) -> str | None:
        """Return the name, or None for the Divoom channel and a dark screen."""
        shown = self._controller.shown
        return None if shown is None else shown.name[:255]

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """Return why it is shown."""
        shown = self._controller.shown
        return {"reason": None if shown is None else shown.reason}

    def _updated(self) -> None:
        shown = self._controller.shown
        now = (
            shown.name if shown else None,
            shown.reason if shown else None,
            self.available,
        )
        if now != self._said:
            self._said = now
            self.async_write_ha_state()
