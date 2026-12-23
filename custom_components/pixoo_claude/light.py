"""The screen as a light: brightness, on and off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity, LightServiceArgument
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.color import brightness_to_value, value_to_brightness

from .client import PixooError
from .const import DOMAIN
from .entity import PixooEntity
from .models import PixooConfigEntry

PARALLEL_UPDATES = 0
SCALE = (1, 100)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PixooConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the light."""
    async_add_entities([PixooScreen(entry, "screen")])


class PixooScreen(PixooEntity, LightEntity):
    """The screen of the panel."""

    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}  # noqa: RUF012

    @property
    def is_on(self) -> bool | None:
        """Return whether the screen is on."""
        return self._controller.screen_on

    @property
    def brightness(self) -> int | None:
        """Return the brightness, 1 to 255."""
        percent = self._controller.brightness
        if percent is None:
            return None
        return value_to_brightness(SCALE, max(1, percent))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set the brightness and switch the screen on."""
        try:
            if (brightness := kwargs.get(LightServiceArgument.BRIGHTNESS)) is not None:
                await self._controller.async_set_brightness(
                    round(brightness_to_value(SCALE, brightness))
                )
            if not self.is_on:
                await self._controller.async_set_screen(True)
        except PixooError as err:
            raise _unreachable(err) from err

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the screen off."""
        try:
            await self._controller.async_set_screen(False)
        except PixooError as err:
            raise _unreachable(err) from err


def _unreachable(err: PixooError) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="panel_unreachable",
        translation_placeholders={"error": str(err)},
    )
