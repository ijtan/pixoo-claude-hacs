"""Every colour used on the panel.

What the panel does to colour, and the rules that follow:

* Levels 0-4 stay dark and mid levels look darker than on a monitor. Dark greys
  vanish, so nothing meant to be seen is darker than ``track``.
* Blue mixed into orange reads as red or pink. Oranges here carry little blue.
* Bright areas bloom into thin strokes. The background is always black (LEDs
  off), and white is used for text only, never for fills.
* OK, warning and critical stay apart for colour-blind eyes too. Check a new
  theme with any CVD tool. The value also turns from ink to colour.
* There are three text levels at most: ink, muted, and a status colour.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .model import Severity

if TYPE_CHECKING:
    from collections.abc import Mapping

type Colour = tuple[int, int, int]

BLACK: Colour = (0, 0, 0)

CRITTER: Colour = (217, 119, 87)
"""The critter's own colour. Part of its pixel art, so the same in every theme."""


@dataclass(frozen=True, slots=True)
class Theme:
    """A named set of colours."""

    ink: Colour
    """Numbers and anything that must be read first."""
    muted: Colour
    """Labels, clock, units."""
    track: Colour
    """Empty part of a bar, separators."""
    ok: Colour
    warn: Colour
    critical: Colour
    accent: Colour
    """Neutral highlight: graphs, progress, icons without their own colour."""
    title: Colour
    """Page titles. Quieter than ink: the clock next to them is of more use."""
    cool: Colour = (110, 160, 255)
    warm: Colour = (240, 140, 80)
    """The lowest and highest temperature of a graph."""
    sun: Colour = (255, 196, 40)
    moon: Colour = (226, 216, 170)
    """In pictures of the weather, and the sun on the clock page."""
    brands: Mapping[str, Colour] = field(default_factory=dict)
    tints: Mapping[str, Colour] = field(default_factory=dict)
    """This theme's own version of a colour in ``ACCENTS``."""

    @property
    def faded(self) -> Colour:
        """Colour for the bar or graph of an old value."""
        return dim(self.muted, 0.55)

    def status(self, severity: Severity, calm: Colour | None = None) -> Colour:
        """Colour for a severity. ``calm`` replaces the OK colour."""
        if severity >= Severity.CRITICAL:
            return self.critical
        if severity == Severity.WARN:
            return self.warn
        return calm or self.ok

    def value(self, severity: Severity) -> Colour:
        """Colour for a number: ink while calm, the status colour otherwise."""
        return self.status(severity, self.ink)

    @staticmethod
    def off(colour: Colour) -> Colour:
        """Colour of a bar in the dark half of a blink: low, not gone."""
        return dim(colour, 0.3)

    def tint(self, name: str) -> Colour | None:
        """Colour the user gave a reading, or None for "auto"."""
        return self.tints.get(name, ACCENTS.get(name))

    def brand(self, name: str) -> Colour:
        """Colour that stands for a brand."""
        return self.brands.get(name.lower(), self.accent)


def dim(colour: Colour, factor: float) -> Colour:
    """Darken a colour, keeping its hue."""
    r, g, b = colour
    return (round(r * factor), round(g * factor), round(b * factor))


THEMES: dict[str, Theme] = {
    "dark": Theme(
        ink=(240, 240, 235),
        muted=(164, 172, 196),
        track=(46, 48, 62),
        ok=(20, 210, 140),
        warn=(255, 176, 0),
        critical=(255, 48, 40),
        accent=(40, 170, 255),
        title=(164, 172, 196),
        brands={"claude": (232, 126, 50), "codex": (110, 150, 255)},
    ),
    "cyberpunk": Theme(
        ink=(235, 245, 255),
        muted=(176, 110, 255),
        track=(58, 24, 86),
        ok=(0, 235, 190),
        warn=(255, 220, 0),
        critical=(255, 20, 90),
        accent=(110, 130, 255),
        title=(255, 60, 210),
        brands={"claude": (255, 126, 40), "codex": (0, 230, 220)},
        cool=(90, 170, 255),
    ),
    "monokai": Theme(
        ink=(248, 248, 236),
        muted=(168, 160, 128),
        track=(58, 56, 44),
        ok=(160, 230, 50),
        warn=(255, 196, 40),
        critical=(249, 30, 100),
        accent=(80, 214, 240),
        title=(190, 182, 120),
        brands={"claude": (238, 108, 48), "codex": (160, 120, 255)},
        cool=(80, 190, 240),
        warm=(238, 120, 80),
    ),
    "ember": Theme(
        ink=(255, 214, 160),
        muted=(196, 120, 60),
        track=(66, 34, 16),
        ok=(170, 140, 60),
        warn=(255, 150, 0),
        critical=(255, 10, 40),
        accent=(212, 166, 132),
        title=(196, 120, 60),
        brands={"claude": (214, 112, 40), "codex": (190, 146, 116)},
        cool=(176, 156, 136),
        warm=(222, 104, 60),
        tints={
            "white": (255, 214, 160),
            "orange": (214, 112, 40),
            "green": (170, 140, 60),
            "blue": (160, 126, 108),
            "cyan": (180, 154, 110),
            "magenta": (200, 96, 84),
            "purple": (166, 108, 104),
        },
    ),
    "ice": Theme(
        ink=(226, 242, 255),
        muted=(110, 160, 200),
        track=(26, 48, 72),
        ok=(60, 200, 255),
        warn=(255, 196, 60),
        critical=(255, 60, 70),
        accent=(130, 150, 255),
        title=(130, 180, 220),
        brands={"claude": (240, 134, 60), "codex": (130, 150, 255)},
    ),
}

DEFAULT_THEME = "dark"

ACCENTS: dict[str, Colour] = {
    "white": (240, 240, 235),
    "orange": (232, 126, 50),
    "green": (20, 210, 140),
    "amber": (255, 176, 0),
    "red": (255, 48, 40),
    "blue": (60, 130, 255),
    "cyan": (0, 210, 220),
    "magenta": (235, 70, 210),
    "purple": (160, 100, 255),
}
"""Colours a user can give a reading. "auto" follows the theme."""


def get_theme(name: str) -> Theme:
    """Return a theme by name, or the default for an unknown name."""
    return THEMES.get(name, THEMES[DEFAULT_THEME])
