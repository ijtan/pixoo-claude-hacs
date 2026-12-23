"""The picture on the panel, large enough for a dashboard."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.image import ImageEntity
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .drawing import preview_png
from .entity import PixooEntity
from .models import PixooConfigEntry

PARALLEL_UPDATES = 0
UPDATE_GAP = 60.0
"""Shortest time between two states. Each one is a row in the database."""


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PixooConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the image."""
    async_add_entities([PixooPicture(hass, entry, "picture")])


class PixooPicture(PixooEntity, ImageEntity):
    """The current page.

    The state of an image is the time it changed, and a browser loads the picture
    again when that time changes. The panel changes every few seconds, day and
    night, so the time only moves for somebody who looked since the last time.
    Whoever opens a dashboard gets the current picture either way.
    """

    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, entry: PixooConfigEntry, key: str) -> None:
        """Start without a picture."""
        PixooEntity.__init__(self, entry, key)
        ImageEntity.__init__(self, hass)
        self._looked_at: bytes | None = None
        self._png: tuple[bytes, bytes] | None = None
        self._timer: CALLBACK_TYPE | None = None
        self._attr_image_last_updated = dt_util.utcnow()

    @property
    def available(self) -> bool:
        """Return True while a page of ours is on the panel."""
        return super().available and self._controller.picture is not None

    async def async_added_to_hass(self) -> None:
        """Follow the controller."""
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel)

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Take a new entity id too. A class that adds listeners has to say so."""
        super().async_entity_id_changed(old_entity_id)

    def _cancel(self) -> None:
        if self._timer is not None:
            self._timer()
            self._timer = None

    def _updated(self) -> None:
        if (
            self._timer is None
            and self._looked_at is not None
            and self._controller.picture not in (None, self._looked_at)
        ):
            self._looked_at = None
            self._attr_image_last_updated = dt_util.utcnow()
            self._timer = async_call_later(self.hass, UPDATE_GAP, self._rested)
        # Without a new time this changes nothing, unless the panel came or went.
        self.async_write_ha_state()

    @callback
    def _rested(self, _now: datetime) -> None:
        self._timer = None
        self._updated()

    async def async_image(self) -> bytes | None:
        """Return the picture as PNG."""
        picture = self._controller.picture
        if picture is None:
            return None
        self._looked_at = picture
        if self._png is None or self._png[0] != picture:
            png = await self.hass.async_add_executor_job(preview_png, picture)
            self._png = (picture, png)
        return self._png[1]
