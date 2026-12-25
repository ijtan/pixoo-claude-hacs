"""What comes in front of the rotation, and in which order. No Home Assistant."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from .pixelkit.model import Page
from .rotation import SHORTEST_PIECE

FAIR_SHARE = 30.0
"""Seconds after which a long event lets the others go first."""
SHORTEST_ALERT = 5.0
"""What ended at once still stays this long, so pages do not flip. Nobody closes a
critical alert before that by accident either."""
LONGEST_WAIT = 600.0
"""Seconds after which an event that could not be shown is old news."""
UNSEEN_LIMIT = 120.0
"""How long something waits for a panel that is off or away."""


class Level(IntEnum):
    """What goes first. A lower level never covers a higher one."""

    ASKED = 0
    """The page of a Show page action, in the place of the rotation."""
    AIRCRAFT = 1
    EVENT = 2
    CRITICAL = 3


class Reason(StrEnum):
    """Why something is on the panel."""

    TURN = "turn"
    MAIN = "main"
    MINUTES = "minutes"
    IDLE = "idle"
    SHOW_PAGE = "show_page"
    RADAR = "radar"
    OVERHEAD = "overhead"
    MESSAGE = "message"
    AMBER = "amber"
    USAGE = "usage"
    FINISHED = "finished"
    RAIN = "rain"
    CRITICAL = "critical"


def _always(_now: float) -> bool:
    return True


@dataclass(slots=True, eq=False)
class Item:
    """One thing that comes in front of the rotation."""

    level: Level
    reason: Reason
    source: str
    """There is only one of each source. A newer one takes the place of the older."""
    key: str
    """The page it shows, or nothing for a message."""
    seconds: float
    build: Callable[[float], Page | None]
    created: float
    event: str = ""
    allowed: Callable[[float], bool] = _always
    """It leaves at once when this is no longer so."""
    is_true: Callable[[float], bool | None] = _always
    """Whether it is still so. None when nobody knows."""
    on_shown: Callable[[float], None] | None = None
    """Called when it is on the panel for the first time."""
    waits: bool = False
    """It is not old news after some minutes."""
    until: float | None = None
    """When it is over, for what happens at one moment only."""
    aircraft: str = ""
    """Which one, for a radar or an overhead page."""
    seen: bool = False
    _used: float = field(default=0.0, init=False)
    _since: float | None = field(default=None, init=False)
    _share_from: float = field(default=0.0, init=False)

    @property
    def is_on(self) -> bool:
        """Whether it is on the panel now."""
        return self._since is not None

    def spent(self, now: float) -> float:
        """Return the seconds it was on the panel."""
        return self._used + (0.0 if self._since is None else now - self._since)

    def left(self, now: float) -> float:
        """Return the seconds it still has."""
        return self.seconds - self.spent(now)

    def show(self, now: float) -> None:
        """Start its time."""
        if self._since is None:
            self._since = now

    def cover(self, now: float) -> None:
        """Stop its time."""
        self._used, self._since = self.spent(now), None

    def share_left(self, now: float) -> float:
        """Return after how many seconds it lets others go first.

        Not in the first moments after it came back, or it would only flash up.
        """
        rest = FAIR_SHARE - (self.spent(now) - self._share_from)
        if self._since is not None:
            rest = max(rest, SHORTEST_PIECE - (now - self._since))
        return rest

    def start_share(self, now: float) -> None:
        """Begin a new share."""
        self._share_from = self.spent(now)

    def is_over(self, now: float) -> bool:
        """Return True when it had its time, or is not needed any more."""
        if not self.allowed(now) or (self.until is not None and now >= self.until):
            return True
        if not self.seen:
            late = not self.waits and now >= self.created + LONGEST_WAIT
            return late or self.is_true(now) is not True
        left = self.left(now)
        if left <= 1e-6 or (not self.is_on and left < SHORTEST_PIECE):
            return True
        return self.spent(now) >= SHORTEST_ALERT and self.is_true(now) is False

    def next_change(self, now: float) -> float | None:
        """Return when it may be over."""
        times = [] if self.until is None else [self.until]
        if self._since is not None:
            times.append(now + self.left(now))
            if (rest := SHORTEST_ALERT - self.spent(now)) > 0:
                times.append(now + rest)
        elif not self.seen and not self.waits:
            times.append(self.created + LONGEST_WAIT)
        return min((time for time in times if time > now), default=None)


class Line:
    """Everything that waits or is in front, in order of arrival."""

    def __init__(self) -> None:
        """Start empty."""
        self._items: list[Item] = []
        self._events = 0

    def add(self, item: Item) -> None:
        """Let something come in front when it is its turn."""
        self._events += 1
        item.event = f"{item.reason}:{self._events}"
        place = len(self._items)
        for old in [known for known in self._items if known.source == item.source]:
            if old.level is item.level:
                place = self._items.index(old)
            self._items.remove(old)
        self._items.insert(place, item)

    def remove(self, item: Item) -> None:
        """Drop something."""
        if item in self._items:
            self._items.remove(item)

    def of(self, level: Level) -> list[Item]:
        """Return what is there of one level."""
        return [item for item in self._items if item.level is level]

    def tidy(self, now: float, dark_since: float | None = None) -> None:
        """Drop what is over, and what the panel was off or away for too long for."""
        self._items = [
            item
            for item in self._items
            if not item.is_over(now)
            and (
                dark_since is None
                or now - max(dark_since, item.created) <= UNSEEN_LIMIT
            )
        ]

    def first(self, now: float) -> Item | None:
        """Return what should be in front now."""
        self.tidy(now)
        events = self.of(Level.EVENT)
        if (
            len(events) > 1
            and events[0].share_left(now) <= 1e-6
            and events[0].left(now) >= SHORTEST_PIECE
        ):
            events[0].start_share(now)
            self._items.remove(events[0])
            self._items.append(events[0])
        # Of equals the first one is returned, and that is the oldest.
        return max(self._items, key=lambda item: item.level, default=None)

    def shown(self, event: str, now: float) -> Item | None:
        """Hear what is on the panel. Return it when that is the first time."""
        found = None
        for item in self._items:
            if item.event != event:
                item.cover(now)
                continue
            item.show(now)
            if not item.seen:
                item.seen = True
                found = item
        return found

    @property
    def on_panel(self) -> Item | None:
        """Return what is in front on the panel."""
        return next((item for item in self._items if item.is_on), None)

    def next_change(self, now: float) -> float | None:
        """Return when something is over, or another one goes first."""
        times = [item.next_change(now) for item in self._items]
        events = self.of(Level.EVENT)
        if len(events) > 1 and events[0].is_on:
            rest = events[0].share_left(now)
            times.append(now + rest if rest > 0 else None)
        return min((time for time in times if time is not None), default=None)
