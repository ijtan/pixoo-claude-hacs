"""Types shared by the modules that decide what to show and the one that shows it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry

from .pixelkit.model import Page, Style

if TYPE_CHECKING:
    from .client import PixooClient
    from .controller import Controller
    from .director import Director


@dataclass(frozen=True, slots=True)
class Slot:
    """One page, ready to be drawn."""

    key: str
    page: Page
    style: Style
    event: str = ""
    """Which event brought it in front, or nothing when it is its turn."""
    urgency: int = 0
    """A rise is shown at once instead of waiting for the next value update."""
    name: str = ""
    """What people call the page."""
    reason: str = ""
    """Why it is shown."""


@dataclass(frozen=True, slots=True)
class Scene:
    """What should be on the panel at this moment."""

    slot: Slot | None = None
    next_change: float | None = None
    """Clock time at which this changes without any new state."""


@dataclass(slots=True)
class PixooData:
    """What a loaded config entry holds."""

    client: PixooClient
    controller: Controller
    director: Director


type PixooConfigEntry = ConfigEntry[PixooData]
