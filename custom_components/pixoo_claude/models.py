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
    """One page, ready to be drawn, and how long it stays."""

    key: str
    page: Page
    style: Style
    dwell: float
    event: str = ""
    """Changes when something happened that deserves the attention burst."""
    urgency: int = 0
    """A rise is shown at once instead of waiting for the next value update."""


@dataclass(frozen=True, slots=True)
class Scene:
    """Everything worth showing at this moment."""

    slots: tuple[Slot, ...] = ()
    front: Slot | None = None
    """Shown before anything else: an alert, a message or a requested page."""
    next_change: float | None = None
    """Clock time at which the scene changes without any new state."""


@dataclass(slots=True)
class PixooData:
    """What a loaded config entry holds."""

    client: PixooClient
    controller: Controller
    director: Director


type PixooConfigEntry = ConfigEntry[PixooData]
