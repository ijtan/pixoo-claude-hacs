"""Whose turn it is. No Home Assistant, and no clock of its own."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .const import (
    CONF_EVERY_MINUTES,
    CONF_HOW_OFTEN,
    CONF_PHOTOS_WHEN,
    DEFAULT_EVERY_MINUTES,
    KIND_CLOCK,
    KIND_FLIGHTS,
    KIND_JOB,
    KIND_MOON,
    KIND_PHOTOS,
    KIND_RAIN,
    KIND_RAIN_MAP,
    KIND_SENSORS,
    KIND_USAGE,
    KIND_WEATHER,
    PHOTOS_WHEN_IDLE,
)

SHORTEST_PIECE = 3.0
"""Seconds. A page that was cut off with less than this left does not come back."""


class Often(StrEnum):
    """How often a page takes its turn. The user chooses one for each page."""

    MAIN = "main"
    """Every other turn."""
    ROUND = "round"
    MINUTES = "minutes"
    EVENTS = "events"
    """Never by itself. It only comes in front when something happens."""
    IDLE = "idle"
    """Only when no other page has something to show."""


_WITH_EVENTS = (Often.MAIN, Often.ROUND, Often.MINUTES, Often.EVENTS)
_CHOICES: dict[str, tuple[Often, ...]] = {
    KIND_SENSORS: _WITH_EVENTS,
    KIND_USAGE: _WITH_EVENTS,
    KIND_JOB: _WITH_EVENTS,
    KIND_FLIGHTS: _WITH_EVENTS[1:],
    KIND_RAIN: _WITH_EVENTS[1:],
    KIND_RAIN_MAP: _WITH_EVENTS[1:],
    KIND_MOON: _WITH_EVENTS[1:],
    KIND_PHOTOS: (Often.MAIN, Often.ROUND, Often.MINUTES, Often.IDLE),
}
_DEFAULTS = {
    KIND_FLIGHTS: Often.EVENTS,
    KIND_MOON: Often.EVENTS,
    KIND_CLOCK: Often.MINUTES,
    KIND_WEATHER: Often.MINUTES,
}
_MINUTES = {KIND_CLOCK: 5.0, KIND_WEATHER: 60.0}


def choices(kind: str) -> tuple[Often, ...]:
    """Return what makes sense for a kind of page. On most, nothing happens."""
    return _CHOICES.get(kind, (Often.MAIN, Often.ROUND, Often.MINUTES))


def default_choice(kind: str) -> Often:
    """Return the choice for a new page."""
    return _DEFAULTS.get(kind, Often.ROUND)


def default_minutes(kind: str) -> float:
    """Return the minutes to suggest for a new page."""
    return _MINUTES.get(kind, DEFAULT_EVERY_MINUTES)


def stored_choice(data: Mapping[str, Any]) -> Often:
    """Return the choice of a stored page. Before 2.3.0 only photos had one."""
    try:
        return Often(data[CONF_HOW_OFTEN])
    except KeyError, ValueError:
        idle = data.get(CONF_PHOTOS_WHEN) == PHOTOS_WHEN_IDLE
        return Often.IDLE if idle else Often.ROUND


def stored_minutes(data: Mapping[str, Any]) -> float:
    """Return the minutes of a stored page."""
    try:
        return max(1.0, float(data[CONF_EVERY_MINUTES]))
    except KeyError, TypeError, ValueError:
        return DEFAULT_EVERY_MINUTES


@dataclass(frozen=True, slots=True)
class Turn:
    """A page that has something to show, and what the user chose for it."""

    key: str
    place: int
    """Where it stands in the list of all pages. This order never changes."""
    seconds: float
    often: Often = Often.ROUND
    minutes: float = DEFAULT_EVERY_MINUTES


def taking_part(turns: Iterable[Turn]) -> list[Turn]:
    """Return the pages that get turns now."""
    turns = [turn for turn in turns if turn.often is not Often.EVENTS]
    if any(turn.often in (Often.MAIN, Often.ROUND) for turn in turns):
        return [turn for turn in turns if turn.often is not Often.IDLE]
    return turns


class Rotation:
    """Remembers where the rotation is.

    ``choose`` may be asked at any time and changes nothing. Time only counts
    between ``shown`` and ``covered``, so a page has its full time on the panel.
    """

    def __init__(self) -> None:
        """Start before the first page."""
        self._key: str | None = None
        self._used = 0.0
        self._since: float | None = None
        self._skip = False
        self._next: Turn | None = None
        self._was_main = False
        self._places: dict[Often, int] = {}
        self._last: dict[str, float] = {}
        self._guests: set[str] = set()
        """Pages with minutes since the last page of the round. Each comes once, so
        that many of them cannot keep the others away."""

    def choose(self, turns: Iterable[Turn], now: float) -> Turn | None:
        """Return the page that should be on the panel."""
        turns = taking_part(turns)
        self._next = None
        current = next((turn for turn in turns if turn.key == self._key), None)
        if current is not None and not self._skip and self._has_time(current, now):
            return current
        found = self._following(turns, now)
        if found is None:
            self._skip = False
        elif found.key == self._key and self._since is not None:
            self._begin(found, now)  # it stays, and its time starts again
        else:
            self._next = found
        return found

    def _has_time(self, turn: Turn, now: float) -> bool:
        if self._since is None:
            return turn.seconds - self._used >= min(SHORTEST_PIECE, turn.seconds)
        return turn.seconds - self._spent(now) > 1e-6

    def _spent(self, now: float) -> float:
        return self._used + (0.0 if self._since is None else now - self._since)

    def _following(self, turns: Sequence[Turn], now: float) -> Turn | None:
        """Return the page that comes after this one."""
        by = {often: [turn for turn in turns if turn.often is often] for often in Often}
        main, others = by[Often.MAIN], by[Often.ROUND] or by[Often.IDLE]
        timed = by[Often.MINUTES]
        if main and not self._was_main:
            return self._in_order(main)
        if not main and not others:
            return self._in_order(timed)
        due = [
            turn
            for turn in timed
            if self._overdue(turn, now) >= 0
            and not (others and turn.key in self._guests)
        ]
        if due:
            return max(due, key=lambda turn: (self._overdue(turn, now), -turn.place))
        return self._in_order(others) or self._in_order(main)

    def _overdue(self, turn: Turn, now: float) -> float:
        if turn.key not in self._last:
            return float("inf")
        return now - self._last[turn.key] - 60 * turn.minutes + 1e-6

    def _in_order(self, turns: Sequence[Turn]) -> Turn | None:
        """Return the page after the last one of its kind."""
        if not turns:
            return None
        last = self._places.get(turns[0].often, -1)
        return min(turns, key=lambda turn: (turn.place <= last, turn.place))

    def _begin(self, turn: Turn, now: float) -> None:
        self._key, self._used, self._since = turn.key, 0.0, now
        self._skip, self._next = False, None
        self._was_main = turn.often is Often.MAIN
        self._places[turn.often] = turn.place
        self._last[turn.key] = now
        if turn.often is Often.MINUTES:
            self._guests.add(turn.key)
        elif turn.often is not Often.MAIN:
            self._guests.clear()

    def shown(self, now: float) -> None:
        """Hear that the chosen page is on the panel."""
        if self._next is not None:
            self._begin(self._next, now)
        elif self._since is None:
            self._since = now

    def covered(self, now: float) -> None:
        """Hear that the page is not on the panel any more. It keeps its time."""
        self._used, self._since = self._spent(now), None

    def seen(self, key: str, now: float) -> None:
        """Hear that a page was shown in front, so it is not due for a while."""
        self._last[key] = now

    def skip(self) -> None:
        """Let the next page come now."""
        self._skip = True

    def turn_ends(self, turns: Iterable[Turn]) -> float | None:
        """Return when the page on the panel had its time. None when it is alone."""
        turns = taking_part(turns)
        current = next((turn for turn in turns if turn.key == self._key), None)
        if current is None or self._since is None or len(turns) < 2:
            return None
        return self._since + current.seconds - self._used

    def stays(self, turns: Iterable[Turn], now: float) -> str | None:
        """Return the page on the panel if it is also the one that follows it."""
        turns = taking_part(turns)
        if self._since is None:
            return None
        following = self._following(turns, max(now, self.turn_ends(turns) or now))
        if following is None or following.key != self._key:
            return None
        return self._key
