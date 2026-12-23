"""Runs the renderer outside the event loop."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from io import BytesIO

from PIL import Image

from homeassistant.core import HomeAssistant

from . import pixelkit
from .controller import Frames
from .pixelkit.model import Page, Style

PANEL_SIZE = (64, 64)
PREVIEW_SCALE = 8


def draw(page: Page, style: Style) -> Frames:
    """Draw a page and return raw RGB."""
    rendered = pixelkit.render(page, style)
    return Frames(
        still=_rgb(rendered.still), burst=tuple(_rgb(image) for image in rendered.burst)
    )


def _rgb(image: Image.Image) -> bytes:
    if image.size != PANEL_SIZE:
        raise ValueError(f"The panel needs 64x64 pixels, got {image.size}")
    return image.convert("RGB").tobytes()


def page_drawer(hass: HomeAssistant) -> Callable[[Page, Style], Awaitable[Frames]]:
    """Return a drawing function for the controller."""

    async def async_draw(page: Page, style: Style) -> Frames:
        return await hass.async_add_executor_job(draw, page, style)

    return async_draw


def preview_png(picture: bytes) -> bytes:
    """Return a picture large enough to look at, with hard pixel edges."""
    image = Image.frombytes("RGB", PANEL_SIZE, picture)
    size = (PANEL_SIZE[0] * PREVIEW_SCALE, PANEL_SIZE[1] * PREVIEW_SCALE)
    output = BytesIO()
    image.resize(size, Image.Resampling.NEAREST).save(output, "PNG")
    return output.getvalue()
