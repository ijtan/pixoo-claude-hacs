"""A button that turns the page."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    """Add the button."""
    async_add_entities([PixooNextPage(entry, "next_page")])


class PixooNextPage(PixooEntity, ButtonEntity):
    """Shows the next page."""

    async def async_press(self) -> None:
        """Turn the page."""
        self._controller.next_page()
