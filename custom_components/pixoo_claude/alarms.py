"""Which alarm is in front, and when it repeats. No Home Assistant, no clock.

A new alarm never waits. It repeats while the value stays red. A value that flaps
does not start again until it was red for a minute, and then it takes turns with the
rest of the panel.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .pixelkit.model import MessagePage

LASTED = 60.0
"""A value that was good since its takeover has to be red this long to return."""
FORGOTTEN = 600.0
"""After a value was good this long without a break, its next alarm is new."""
GIVES_WAY = 60.0
"""Seconds after which a critical message lets a new alarm go first."""
ONCE_MORE = 10.0
"""New text with less than this left is shown once more, for this long."""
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
    good_since: float | None = None
    closed: bool = False
    known: bool = False

    def observe(self, critical: bool | None, now: float) -> None:
        """Take note of the value. None means that nobody knows it now."""
        self.known = critical is not None
        if critical is False:
            self.red_since, self.closed = None, False
            if self.good_since is None:
                self.good_since = now
            return
        if self.good_since is not None and now - self.good_since >= FORGOTTEN:
            self.shown_at = None
        self.good_since = None
        if critical and self.red_since is None:
            self.red_since = now

    @property
    def is_red(self) -> bool:
        """Whether it is red and nobody closed it."""
        return self.red_since is not None and not self.closed

    def new_at(self) -> float | None:
        """Return from when on it is due as a new alarm."""
        return self.red_since if self._can_be_due and self.shown_at is None else None

    def again_at(self, repeat: float) -> float | None:
        """Return from when on it is due once more: as a return, or as a repeat."""
        if not self._can_be_due or self.red_since is None or self.shown_at is None:
            return None
        times = [self.shown_at + repeat] if repeat else []
        if self.red_since > self.shown_at:
            times.append(self.red_since + LASTED)
        return min(times, default=None)

    @property
    def _can_be_due(self) -> bool:
        return self.is_red and self.known


@dataclass(slots=True, eq=False)
class Message:
    """A critical message that waits or is in front."""

    title: str
    content: MessagePage
    seconds: float
    arrived: float
    repeat: bool
    most: float = float("inf")
    """It never takes longer than this."""
    had: float = 0.0
    """Seconds that it was on the panel before it gave way."""


@dataclass(slots=True, eq=False)
class Takeover:
    """An alarm in front: a page with its red values, or a message."""

    what: str | Message
    """The key of the page, or the message."""
    new: bool
    """It was never shown before, so it waits for nothing but others like it."""
    event: str = ""
    start: float | None = None
    """When it came on the panel."""
    end: float = 0.0
    values: dict[str, float] = field(default_factory=dict)
    """The values that will count as shown, and since when."""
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
        front, late = self.front, False
        if (
            front is not None
            and front.start is not None
            and isinstance(front.what, Message)
            and front.what.title == title
        ):
            is_news, front.what.content = front.what.content != content, content
            front.end = max(front.end, front.start + min(seconds, front.what.most))
            if not is_news or front.end - now >= ONCE_MORE:
                return
            late = True
        for item in self._waiting:
            if item.title == title:
                item.content = content
                left = max(item.seconds, seconds - item.had)
                item.seconds = min(item.most, left)
                return
        repeat = late or now < self._had.get(title, now)
        message = Message(title, content, seconds, now, repeat)
        if late:
            message.most = ONCE_MORE
            message.seconds = min(seconds, ONCE_MORE)
        self._waiting.append(message)
        del self._waiting[:-MOST_WAITING]

    # What is due

    def _new_values(self, page: str) -> list[str]:
        """Return the values of a page that are due as new alarms."""
        # What came in front a moment ago does not count yet, but is not due again.
        front = self.front.values if self.front and not self.front.counts else {}
        return [
            key
            for key in self._pages[page]
            if key not in front and self.values[key].new_at() is not None
        ]

    def _next_new(self) -> Takeover | None:
        """Return the alarm that was never shown and is due first."""
        found = [
            (self.values[key].red_since or 0.0, Takeover(page, True))
            for page in self._pages
            for key in self._new_values(page)
        ]
        found += [
            (m.arrived, Takeover(m, True))
            for m in self._waiting
            if not m.repeat and not m.had
        ]
        # Of equals the first one is returned: the pages in their order.
        return min(found, key=lambda one: one[0], default=(0.0, None))[1]

    def _next_old(self, now: float) -> Takeover | None:
        """Return what goes on, returns or repeats now."""
        if gave_way := next((m for m in self._waiting if m.had), None):
            return Takeover(gave_way, True, counts=True)
        if now < self._rest_until:
            return None
        found = [
            (at, Takeover(page, False))
            for page, keys in self._pages.items()
            for key in keys
            if (at := self.values[key].again_at(self._repeat)) is not None and at <= now
        ]
        found += [(m.arrived, Takeover(m, False)) for m in self._waiting if m.repeat]
        return min(found, key=lambda one: one[0], default=(0.0, None))[1]

    def first(self, now: float) -> Takeover | None:
        """Return the alarm that should be in front."""
        self._look_back(now)
        if self.front is not None and self.front.start is not None:
            self._go_on(now)
        new = self._next_new()
        if (front := self.front) is not None and front.start is not None:
            if new is None or not self._gives_way(front, now):
                return front
            if front.new:
                self._pause(now)
            else:
                self._end(now, counts=True)
        due, old = new or self._next_old(now), self.front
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
            self._end(now, counts=True)  # a message may be shorter
        elif isinstance(front.what, str) and (new := self._new_values(front.what)):
            front.values |= dict.fromkeys(new, now)
            front.new, front.end = True, now + self._seconds
            if front.counts:
                self._count(front)

    def _gives_way(self, front: Takeover, now: float) -> bool:
        """Return whether a new alarm goes before this one."""
        if not front.new:
            return True
        return (
            isinstance(front.what, Message)
            and front.what.had + front.spent(now) >= GIVES_WAY - 1e-6
            and front.end - now >= COUNTS  # or it is over in a moment
        )

    def _pause(self, now: float) -> None:
        """Let a message wait for the rest of its time."""
        front, self.front = self.front, None
        assert front is not None
        assert isinstance(front.what, Message)
        front.what.had += front.spent(now)
        front.what.seconds = front.end - now
        self._waiting.append(front.what)

    def _count(self, front: Takeover) -> None:
        """From now on it was shown, whatever happens."""
        front.counts = True
        for key, since in front.values.items():
            self.values[key].shown_at = since
        front.values = {}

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
                self._rest_until += front.what.had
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
            if not self.front.counts and self.front.spent(now) < COUNTS - 1e-6:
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
            if isinstance(front.what, Message):
                times.append(now + GIVES_WAY - front.what.had - front.spent(now))
        times += [value.again_at(self._repeat) for value in self.values.values()]
        return min((at for at in times if at is not None and at > now), default=None)
