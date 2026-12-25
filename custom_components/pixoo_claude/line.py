"""What comes in front of the rotation, but for alarms. No Home Assistant."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from .pixelkit.model import Page
from .rotation import SHORTEST_PIECE

FAIR_SHARE = 30.0
"""Seconds after which a long event lets the others go first."""
SHORTEST_EVENT = 5.0
"""What ended at once still stays this long, so pages do not flip."""
LONGEST_WAIT = 600.0
"""Seconds after which an event that could not be shown is old news."""
UNSEEN_LIMIT = 120.0
"""How long something waits for a panel that is off or away."""


class Level(IntEnum):
    """What goes first. A lower level never covers a higher one. Alarms cover all."""

    ASKED = 0
    """The page of a Show page action, in the place of the rotation."""
    AIRCRAFT = 1
    EVENT = 2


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
    RAIN_NEAR = "rain_near"
    MOON = "moon"
    ECLIPSE = "eclipse"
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
    repeat: bool = False
    """It was shown before. All repeats together get at most half of the time."""
    seen: bool = False
    behind: float = 0.0
    """How long alarms had been in front when it arrived."""
    _used: float = field(default=0.0, init=False)
    _since: float | None = field(default=None, init=False)
    _share_from: float = field(default=0.0, init=False)

    def go_on_from(self, old: Item) -> None:
        """Take the place of an older one, with the time that it had already."""
        self.key, self.event, self.seen = old.key, old.event, old.seen
        self._used, self._since = old._used, old._since
        self._share_from = old._share_from
        self.repeat = old.repeat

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
        if not self.allowed(now):
            return True
        if self.until is not None:
            # It may come back, but not for a moment only.
            back = SHORTEST_PIECE if self.seen and not self.is_on else 0.0
            return now >= self.until - back
        if not self.seen:
            return self.is_true(now) is not True
        left = self.left(now)
        if left <= 1e-6 or (not self.is_on and left < SHORTEST_PIECE):
            return True
        return self.spent(now) >= SHORTEST_EVENT and self.is_true(now) is False

    def next_change(self, now: float) -> float | None:
        """Return when it may be over."""
        times = [] if self.until is None else [self.until]
        if self._since is not None:
            times.append(now + self.left(now))
            if (rest := SHORTEST_EVENT - self.spent(now)) > 0:
                times.append(now + rest)
        return min((time for time in times if time > now), default=None)


class Line:
    """Everything that waits or is in front, in order of arrival."""

    def __init__(self) -> None:
        """Start empty."""
        self._items: list[Item] = []
        self._events = 0
        self._had: dict[str, float] = {}
        """Sources that had their time, and until when that counts."""
        self._repeats_from = float("-inf")
        """Repeats wait until the others had as much time as the last one."""
        self._alarms = 0.0
        self._alarm_since: float | None = None
        """How long alarms were in front."""

    def add(self, item: Item) -> None:
        """Let something come in front when it is its turn.

        A newer event of the same source is news about the same thing: it takes the
        place of the older one, with the time that is left. When nobody could read
        it in that time, or the older one had its time, it is a repeat.
        """
        now = item.created
        self._events += 1
        item.event = f"{item.reason}:{self._events}"
        item.behind = self._alarm_time(now)
        old = next(
            (it for it in reversed(self._items) if it.source == item.source), None
        )
        if old is not None and item.level < Level.EVENT:
            self._items.remove(old)
        elif old is not None:
            if not old.seen or item.seconds - old.spent(now) >= SHORTEST_EVENT:
                item.go_on_from(old)
                self._items[self._items.index(old)] = item
                return
            item.repeat = True
        item.repeat |= now < self._had.get(item.source, now)
        self._items.append(item)

    def remove(self, item: Item, now: float) -> None:
        """Drop something."""
        self._items.remove(item)
        if item.seen and item.level is Level.EVENT:
            spent = item.spent(now)
            self._had[item.source] = now + max(LONGEST_WAIT, spent)
            if item.repeat:
                self._repeats_from = now + spent

    def drop(self, source: str, now: float) -> None:
        """Drop a source, because there is something worse about the same thing."""
        for item in [item for item in self._items if item.source == source]:
            self.remove(item, now)

    def of(self, level: Level) -> list[Item]:
        """Return what is there of one level."""
        return [item for item in self._items if item.level is level]

    def tidy(self, now: float, dark_since: float | None = None) -> None:
        """Drop what is over, and what the panel was off or away for too long for."""
        for item in list(self._items):
            if (
                item.is_over(now)
                or now >= self._late_at(item, now)
                or (
                    dark_since is not None
                    and now - max(dark_since, item.created) > UNSEEN_LIMIT
                )
            ):
                self.remove(item, now)
        self._had = {
            source: until for source, until in self._had.items() if until > now
        }
        # A repeat arrives when it may come, so it interrupts nothing of its level.
        ready = self._ready(now)
        self._items = [*ready, *(item for item in self._items if item not in ready)]

    def _alarm_time(self, now: float) -> float:
        since = self._alarm_since
        return self._alarms + (0.0 if since is None else now - since)

    def _late_at(self, item: Item, now: float) -> float:
        """Return when it is old news. The time that alarms took does not count."""
        if item.seen or item.waits:
            return float("inf")
        return item.created + LONGEST_WAIT + self._alarm_time(now) - item.behind

    def _ready(self, now: float) -> list[Item]:
        """Return what may be in front now: all but repeats that have to wait."""
        begun = [item for item in self._items if item.seen]
        busy = now < self._repeats_from or any(item.repeat for item in begun)
        sources = {item.source for item in begun}
        return [
            item
            for item in self._items
            if item.seen or not (item.source in sources or (item.repeat and busy))
        ]

    def first(self, now: float) -> Item | None:
        """Return what should be in front now."""
        self.tidy(now)
        ready = self._ready(now)
        events = [item for item in ready if item.level is Level.EVENT]
        if (
            len(events) > 1
            and events[0].share_left(now) <= 1e-6
            and events[0].left(now) >= SHORTEST_PIECE
        ):
            events[0].start_share(now)
            for items in (self._items, ready):
                items.remove(events[0])
                items.append(events[0])
        # Of equals the first one is returned, and that is the oldest.
        return max(ready, key=lambda item: item.level, default=None)

    def is_busy(self, now: float) -> bool:
        """Return whether something goes before an aircraft."""
        return any(item.level is Level.EVENT for item in self._ready(now))

    def shown(self, event: str, now: float, *, alarm: bool = False) -> Item | None:
        """Hear what is on the panel. Return it when that is the first time."""
        found = None
        self._alarms, self._alarm_since = self._alarm_time(now), now if alarm else None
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
        times += [self._late_at(item, now) for item in self._items]
        times.append(self._repeats_from)
        events = [item for item in self._ready(now) if item.level is Level.EVENT]
        if len(events) > 1 and events[0].is_on:
            times.append(now + events[0].share_left(now))
        return min(
            (time for time in times if time is not None and time > now), default=None
        )
