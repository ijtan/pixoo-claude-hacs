"""What a widget is, and the table of widgets.

A widget is one file with one function::

    @widget(WidgetKind.BAR, Slot.HERO, Slot.ROW, Slot.TILE)
    def bar(cell: Cell) -> None: ...

It draws one reading inside ``cell.box`` and nothing outside it. For slots it
does not list, its ``fallback`` is used, and the number widget fits everywhere.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from ..model import Severity, WidgetKind
from ..numbers import Ways, age, finite, number, smaller_unit
from ..text import clean

if TYPE_CHECKING:
    from ..canvas import Box, Canvas
    from ..model import Reading
    from ..theme import Colour, Theme


WIDE = 44
"""Boxes at least this wide are rows or heroes, narrower ones tiles or chips."""
SMALL_SLOT = 20
"""Rows below this height are short: they hold one line of digits."""


class Slot(StrEnum):
    """The kinds of space a page gives to a widget, by shape."""

    HERO = "hero"
    """The whole panel, or all of it below a header."""
    ROW = "row"
    """Full width, 12 to 41 rows high."""
    TILE = "tile"
    """About a quarter of the panel."""
    CHIP = "chip"
    """A small box at the foot of a page."""

    @classmethod
    def of(cls, box: Box) -> Slot:
        """Tell the slot from the size of the box."""
        if box.w >= WIDE:
            return cls.HERO if box.h >= 45 else cls.ROW
        return cls.TILE if box.h >= SMALL_SLOT else cls.CHIP


_LEAST = {"hPa": 4.0, "mbar": 4.0, "°C": 1.0, "°F": 2.0, "%": 2.0}
"""Smallest change that fills a graph from bottom to top, by unit."""
_ALARM_COLOURS = ("amber", "red", "orange")
"""Fine for a picture. As a bar they would claim that something is wrong."""


@dataclass(slots=True)
class Agreed:
    """Sizes that cells of one kind share, so that a page looks planned.

    A page first draws its cells unseen. Each lowers these limits to what fits
    it, and the second drawing uses the smallest for all.
    """

    digits: int = 99
    word: int = 99
    label: int = 99
    """Tallest font for numbers, for words and for labels."""
    icons: bool = True
    """Whether every tall row has a picture and room for it."""
    foot: bool = False
    """Whether any tile has something below its value."""
    stacked: bool = False
    """Whether a page of words puts them under their labels to keep them big."""
    numbers: bool = False
    """Whether any of them shows a number, not a word."""

    def settle(self) -> None:
        """Forget the sizes, but keep what is known about pictures and feet."""
        self.digits = self.word = self.label = 99


@dataclass(frozen=True, slots=True)
class Cell:
    """Everything a widget needs to draw."""

    canvas: Canvas
    box: Box
    reading: Reading
    theme: Theme
    lit: bool = True
    """False on the dark half of an alert blink."""
    icons: bool = False
    """Some short row on this page has an icon, so leave room for one."""
    titled: bool = False
    """The page header already shows the label."""
    bare: bool = False
    """One of three small boxes: only the degree sign has room."""
    agreed: Agreed = field(default_factory=Agreed)

    @property
    def stale(self) -> bool:
        """Whether the value is old or missing at the source."""
        return not self.reading.available or self.reading.stale_s is not None

    @property
    def value(self) -> float | None:
        """The number, if there is a sane one."""
        return finite(self.reading.value)

    @property
    def word(self) -> str:
        """The word to show in place of a number, or empty."""
        if self.value is not None:
            return ""
        return clean(self.reading.text)

    @property
    def missing(self) -> bool:
        """Whether there is nothing to show at all."""
        timed = finite(self.reading.remaining_s) is not None
        return self.value is None and not self.word and not timed

    @property
    def ways(self) -> Ways:
        """Ways to write the value.

        In small slots a number of two digits needs no decimals, unless the
        user asked for them. Then values line up and bars are equally long.
        """
        value, unit = self.value, self.reading.unit
        precision = self.reading.precision
        small = self.box.h < SMALL_SLOT or self.box.w < WIDE
        size = abs(value or 0) * smaller_unit(value, unit)[0]
        if precision is None and small and size >= 10:
            precision = 0
        if self.bare and value is not None and not unit.strip().startswith("°"):
            if unit.strip() == "kW" and abs(value) < 10:
                # Next to boxes in watts a bare 1.2 would mislead.
                value, precision, unit = value * 1000, 0, ""
            elif unit.strip() != "kW":
                unit = ""
        compact = Slot.of(self.box) is not Slot.HERO
        return number(value, unit, precision, compact=compact)

    @property
    def calm(self) -> Colour:
        """The colour of this reading while nothing is wrong."""
        if self.reading.accent in _ALARM_COLOURS:
            return self.theme.ok
        return self.theme.tint(self.reading.accent) or self.theme.ok

    @property
    def fill(self) -> Colour:
        """Colour for bars and graphs."""
        if self.stale:
            return self.theme.faded
        colour = self.theme.status(self.reading.severity, self.calm)
        return colour if self.lit else self.theme.off(colour)

    @property
    def ink(self) -> Colour:
        """Colour for the value."""
        if self.stale or self.missing:
            return self.theme.muted
        return self.theme.value(self.reading.severity)

    @property
    def quiet(self) -> Colour:
        """Colour for units: near the value, but behind it."""
        if self.stale or self.reading.severity > Severity.OK:
            return self.ink
        return self.theme.muted

    @property
    def symbol(self) -> Colour:
        """Colour for the icon."""
        if self.stale:
            return self.theme.muted
        if self.reading.severity > Severity.OK:
            return self.theme.status(self.reading.severity)
        return self.theme.tint(self.reading.accent) or self.theme.accent

    @property
    def share(self) -> float | None:
        """Position between the minimum and the maximum, 0 to 1."""
        span = self.range
        if span is None or self.value is None:
            return None
        low, high = span
        return min(1.0, max(0.0, (self.value - low) / (high - low)))

    @property
    def range(self) -> tuple[float, float] | None:
        """Lowest and highest value, if known."""
        low, high = finite(self.reading.minimum), finite(self.reading.maximum)
        if self.reading.unit.strip() == "%":
            low = 0.0 if low is None else low
            high = 100.0 if high is None else high
        if high is None:
            return None
        low = min(0.0, high) if low is None else low
        return (low, high) if high > low and finite(high - low) else None

    @property
    def levels(self) -> list[tuple[float, Colour]]:
        """The warning and critical levels, in the reading's unit."""
        pairs = (
            (finite(self.reading.warn), self.theme.warn),
            (finite(self.reading.critical), self.theme.critical),
        )
        return [(level, colour) for level, colour in pairs if level is not None]

    @property
    def ticks(self) -> list[tuple[float, Colour]]:
        """The same levels as a share of the range."""
        if self.range is None:
            return []
        low, high = self.range
        return [((at - low) / (high - low), colour) for at, colour in self.levels]

    @property
    def next_tick(self) -> list[tuple[float, Colour]]:
        """Only the level that comes next, for the small bars.

        Four calm rows with two ticks each would show eight alarm colours.
        """
        severity = self.reading.severity
        if self.stale or severity >= Severity.CRITICAL:
            return []
        warm = severity == Severity.WARN
        level = finite(self.reading.critical if warm else self.reading.warn)
        if self.range is None or level is None:
            return []
        low, high = self.range
        colour = self.theme.critical if warm else self.theme.muted
        return [((level - low) / (high - low), colour)]

    @property
    def least(self) -> float | None:
        """Smallest change worth the full height of a graph."""
        return _LEAST.get(self.reading.unit.strip())

    @property
    def note(self) -> str:
        """Small print for an old value, such as "3h ago"."""
        old = finite(self.reading.stale_s)
        return "" if old is None else age(old)


type Draw = Callable[[Cell], None]


@dataclass(frozen=True, slots=True)
class Widget:
    """An entry in the table."""

    draw: Draw
    slots: frozenset[Slot]
    fallback: WidgetKind


REGISTRY: dict[WidgetKind, Widget] = {}


def widget(
    kind: WidgetKind, *slots: Slot, fallback: WidgetKind = WidgetKind.NUMBER
) -> Callable[[Draw], Draw]:
    """Add a widget to the table."""

    def register(draw: Draw) -> Draw:
        REGISTRY[kind] = Widget(draw, frozenset(slots), fallback)
        return draw

    return register
