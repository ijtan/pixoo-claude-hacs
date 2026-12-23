"""The picture on the panel, large enough for a dashboard."""

from __future__ import annotations

from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .drawing import preview_png
from .entity import PixooEntity
from .models import PixooConfigEntry

PARALLEL_UPDATES = 0
UPDATE_GAP = 5.0
"""Seconds between state changes, so the database stays small."""


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PixooConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the image."""
    async_add_entities([PixooPicture(hass, entry, "picture")])


class PixooPicture(PixooEntity, ImageEntity):
    """The current page."""

    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, entry: PixooConfigEntry, key: str) -> None:
        """Start without a picture."""
        PixooEntity.__init__(self, entry, key)
        ImageEntity.__init__(self, hass)
        self._shown: bytes | None = None
        self._png: tuple[bytes, bytes] | None = None
        self._timer: Any = None

    @property
    def available(self) -> bool:
        """Return True while a page of ours is on the panel."""
        return super().available and self._controller.picture is not None

    async def async_added_to_hass(self) -> None:
        """Follow the controller."""
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel)
        self._take_picture()

    def _cancel(self) -> None:
        if self._timer is not None:
            self._timer()
            self._timer = None

    def _take_picture(self) -> None:
        if self._controller.picture != self._shown:
            self._shown = self._controller.picture
            self._attr_image_last_updated = dt_util.utcnow()

    def _updated(self) -> None:
        if self._timer is None:
            self._take_picture()
            self.async_write_ha_state()
            self._timer = async_call_later(self.hass, UPDATE_GAP, self._catch_up)

    @callback
    def _catch_up(self, _now: Any) -> None:
        self._timer = None
        if self._controller.picture != self._shown:
            self._updated()
        else:
            self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Return the picture as PNG."""
        picture = self._controller.picture
        if picture is None:
            return None
        if self._png is None or self._png[0] != picture:
            png = await self.hass.async_add_executor_job(preview_png, picture)
            self._png = (picture, png)
        return self._png[1]
