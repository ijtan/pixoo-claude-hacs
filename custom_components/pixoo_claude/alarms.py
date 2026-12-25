"""Which alarm is in front, and when it repeats. No Home Assistant, no clock.

A new alarm never waits. It repeats while the value stays red. A value that flaps
does not start again until it was red for a minute.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .pixelkit.model import MessagePage

LASTED = 60.0
"""A value that was good since its takeover has to be red this long to be new."""
COUNTS = 5.0
"""Seconds on the panel after which something counts as shown. It also stays that
long when all is good again, and Next page does nothing before."""
SAME_AGAIN = 600.0
"""Seconds after which a message with the same title is new again."""
GONE = 120.0
"""Seconds without a panel after which all that is red is new."""
MOST_WAITING = 20


@dataclass(slots=True)
class Value:
    """What is known about one sensor that can be critical."""

    red_since: float | None = None
    shown_at: float | None = None
    """Start of its last takeover that counts."""
    closed: bool = False
    known: bool = False

    def observe(self, critical: bool | None, now: float) -> None:
        """Take note of the value. None means that nobody knows it now."""
        self.known = critical is not None
        if critical is False:
            self.red_since, self.closed = None, False
        elif critical and self.red_since is None:
            self.red_since = now

    @property
    def is_red(self) -> bool:
        """Whether it is red and nobody closed it."""
        return self.red_since is not None and not self.closed

    def new_at(self) -> float | None:
        """Return from when on it is due as a new alarm."""
        if self.red_since is None or self.closed or not self.known:
            return None
        if self.shown_at is None:
            return self.red_since
        return self.red_since + LASTED if self.red_since > self.shown_at else None

    def repeat_at(self, repeat: float) -> float | None:
        """Return from when on it is due once more."""
        if not self.is_red or not self.known or self.shown_at is None or not repeat:
            return None
        return self.shown_at + repeat


@dataclass(slots=True, eq=False)
class Message:
    """A critical message that waits or is in front."""

    title: str
    content: MessagePage
    seconds: float
    arrived: float
    repeat: bool


@dataclass(slots=True, eq=False)
class Takeover:
    """An alarm in front: a page with its red values, or a message."""

    what: str | Message
    """The key of the page, or the message."""
    new: bool
    event: str = ""
    start: float | None = None
    """When it came on the panel."""
    end: float = 0.0
    values: dict[str, float] = field(default_factory=dict)
    """The values it is about, and since when."""
    counts: bool = False
    _used: float = 0.0
    _since: float | None = None

    def spent(self, now: float) -> float:
        """Return the seconds it was really on the panel."""
        return self._used + (0.0 if self._since is None else now - self._since)

    def turn_on(self, now: float) -> None:
        """Hear that it is on the panel."""
        if self._since is None:
            self._since = now

    def turn_off(self, now: float) -> None:
        """Hear that nobody sees it."""
        self._used, self._since = self.spent(now), None


class Alarms:
    """All alarms of a panel. They live on when the entry is loaded again."""

    def __init__(self) -> None:
        """Start with nothing wrong."""
        self.values: dict[str, Value] = {}
        self.front: Takeover | None = None
        self._pages: Mapping[str, Sequence[str]] = {}
        self._seconds = 60.0
        self._repeat = 600.0
        self._waiting: list[Message] = []
        self._had: dict[str, float] = {}
        """Titles that were shown, and until when they count as repeats."""
        self._rest_until = float("-inf")
        """When the others had as much time as the last alarm."""
        self._hidden_since: float | None = None
        self._events = 0

    def configure(
        self, pages: Mapping[str, Sequence[str]], seconds: float, repeat: float
    ) -> None:
        """Take the settings: the values of each page, in the order of the pages."""
        self._pages, self._seconds, self._repeat = pages, seconds, repeat
        keys = {key for page in pages.values() for key in page}
        self.values = {key: self.values.get(key, Value()) for key in keys}
        if self.front is not None and isinstance(what := self.front.what, str):
            if what not in pages:
                self.front = None
            else:
                self.front.values = {
                    key: since
                    for key, since in self.front.values.items()
                    if key in keys
                }

    def message(self, content: MessagePage, seconds: float, now: float) -> None:
        """Add a critical message. The same title is the same message."""
        title = content.title.strip().casefold()
        front = self.front
        known = [front.what] if front is not None and front.start is not None else []
        for item in [*known, *self._waiting]:
            if isinstance(item, Message) and item.title == title:
                item.content = content
                item.seconds = max(item.seconds, seconds)
                if front is not None and front.what is item and front.start is not None:
                    front.end = max(front.end, front.start + seconds)
                return
        repeat = now < self._had.get(title, now)
        self._waiting.append(Message(title, content, seconds, now, repeat))
        del self._waiting[:-MOST_WAITING]

    # What is due

    def _new_values(self, page: str, now: float) -> dict[str, float]:
        """Return the values of a page that are due as new alarms, and since when."""
        # What came in front a moment ago does not count yet, but is not due again.
        front = self.front.values if self.front and not self.front.counts else {}
        times = {
            key: self.values[key].new_at()
            for key in self._pages.get(page, ())
            if key not in front
        }
        return {key: at for key, at in times.items() if at is not None and at <= now}

    def _due(self, now: float) -> Takeover | None:
        """Return what should start now: the new alarm due first, or else a repeat."""
        found: list[tuple[float, Takeover]] = [
            (min(values.values()), Takeover(page, True))
            for page in self._pages
            if (values := self._new_values(page, now))
        ]
        found += [(m.arrived, Takeover(m, True)) for m in self._waiting if not m.repeat]
        if not found and now >= self._rest_until:
            for page, keys in self._pages.items():
                times = [self.values[key].repeat_at(self._repeat) for key in keys]
                found += [
                    (at, Takeover(page, False))
                    for at in times
                    if at is not None and at <= now
                ]
            found += [
                (m.arrived, Takeover(m, False)) for m in self._waiting if m.repeat
            ]
        # Of equals the first one is returned: the pages in their order.
        return min(found, key=lambda one: one[0], default=(now, None))[1]

    def first(self, now: float) -> Takeover | None:
        """Return the alarm that should be in front."""
        self._look_back(now)
        if self.front is not None and self.front.start is not None:
            self._go_on(now)
            if (front := self.front) is not None:
                due = None if front.new else self._due(now)
                if due is None or not due.new:
                    return front
                self._end(now, counts=True)  # a new alarm covers a repeat
        due, old = self._due(now), self.front
        if due and old and (due.what, due.new) == (old.what, old.new):
            return old  # it waits to be drawn
        self.front = due
        if due is not None:
            self._events += 1
            due.event = f"alarm:{self._events}"
        return due

    # What is in front

    def _go_on(self, now: float) -> None:
        """Let what is in front count, end, or get longer."""
        front = self.front
        assert front is not None
        if not front.counts and front.spent(now) >= COUNTS - 1e-6:
            self._count(front)
        is_good = isinstance(front.what, str) and not any(
            self.values[key].is_red for key in self._pages[front.what]
        )
        if now >= front.end - 1e-6 or (is_good and front.counts):
            self._end(now)
        elif isinstance(front.what, str) and (new := self._new_values(front.what, now)):
            front.values |= dict.fromkeys(new, now)
            front.new, front.end = True, now + self._seconds
            if front.counts:
                self._count(front)

    def _count(self, front: Takeover) -> None:
        """From now on it was shown, whatever happens."""
        front.counts = True
        for key, since in front.values.items():
            self.values[key].shown_at = since

    def _end(self, now: float, *, counts: bool = False) -> None:
        """Take it from the panel. If it does not count, it starts again."""
        front, self.front = self.front, None
        assert front is not None
        assert front.start is not None
        if counts and not front.counts:
            self._count(front)
        if front.counts:
            end = min(now, front.end)
            self._rest_until = end + (end - front.start)
            if isinstance(front.what, Message):
                self._had[front.what.title] = end + SAME_AGAIN
        elif isinstance(front.what, Message):
            self._waiting.insert(0, front.what)

    def close(self, now: float) -> bool:
        """Close the alarm in front, if there is one. Not in its first moments."""
        front = self.front
        if front is None or front.start is None:
            return False
        if front.spent(now) >= COUNTS - 1e-6:
            if isinstance(front.what, str):
                for key in self._pages[front.what]:
                    value = self.values[key]
                    value.closed = value.red_since is not None
            self._end(now, counts=True)
        return True

    # What the panel does

    def shown(self, event: str, now: float) -> None:
        """Hear what is on the panel."""
        self._hidden_since = None
        front = self.front
        if front is None or front.event != event:
            return
        front.turn_on(now)
        if front.start is not None:
            return
        front.start = now
        if isinstance(front.what, Message):
            front.end = now + front.what.seconds
            self._waiting.remove(front.what)
        else:
            front.end = now + self._seconds
            keys = self._pages[front.what]
            front.values = {key: now for key in keys if self.values[key].is_red}

    def hidden(self, now: float) -> None:
        """Hear that nobody sees the panel. A short gap changes nothing."""
        if self._hidden_since is None:
            self._hidden_since = now
        if self.front is not None and self.front.start is not None:
            self.front.turn_off(now)
            if self.front.spent(now) < COUNTS - 1e-6:
                self._end(now)

    def _look_back(self, now: float) -> None:
        """After a long time without a panel, all that is red is new."""
        self._had = {title: end for title, end in self._had.items() if end > now}
        if self._hidden_since is None or now - self._hidden_since < GONE:
            return
        self.front = None
        self._waiting = [m for m in self._waiting if now - m.arrived < GONE]
        for value in self.values.values():
            value.shown_at = None

    def next_change(self, now: float) -> float | None:
        """Return when to ask again."""
        times: list[float | None] = [self._rest_until]
        if (front := self.front) is not None and front.start is not None:
            times += [front.end, now + COUNTS - front.spent(now)]
        for value in self.values.values():
            times += [value.new_at(), value.repeat_at(self._repeat)]
        return min((at for at in times if at is not None and at > now), default=None)
