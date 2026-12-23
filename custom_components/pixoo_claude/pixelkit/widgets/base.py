"""What a widget is, and the table of widgets.

A widget is one file with one function::

    @widget(WidgetKind.BAR, Slot.HERO, Slot.ROW, Slot.TILE)
    def bar(cell: Cell) -> None: ...

It draws one reading inside ``cell.box`` and nothing outside it. For slots it
does not list, its ``fallback`` is used, and the number widget fits everywhere.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from ..model import Severity, WidgetKind
from ..numbers import age, finite, number
from ..text import clean
from ..theme import ACCENTS

if TYPE_CHECKING:
    from ..canvas import Box, Canvas
    from ..model import Reading
    from ..numbers import Ways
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
        precision = self.reading.precision
        small = self.box.h < SMALL_SLOT or self.box.w < WIDE
        if precision is None and small and abs(self.value or 0) >= 10:
            precision = 0
        return number(self.value, self.reading.unit, precision)

    @property
    def calm(self) -> Colour:
        """The colour of this reading while nothing is wrong."""
        return ACCENTS.get(self.reading.accent, self.theme.ok)

    @property
    def fill(self) -> Colour:
        """Colour for bars and graphs."""
        if self.stale:
            return self.theme.faded
        colour = self.theme.status(self.reading.severity, self.calm)
        return colour if self.lit else self.theme.track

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
        return ACCENTS.get(self.reading.accent, self.theme.accent)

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
