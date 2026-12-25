"""The rule for alarms, against a second and very plain version of it.

`Plain` looks at everything again in each second and reads like the rule. A red value
that nobody closed is due when

1. it had no takeover yet (new), or
2. it was good since its last one and is red for 60 s without a break (it returns), or
3. its last one began 10 minutes ago (it repeats).

Good for 10 minutes without a break, it is as if it never had a takeover.

What is new comes at once. The rest waits until all else had as much time as the last
alarm took.
"""

from itertools import product
import random

import pytest

from custom_components.pixoo_claude.alarms import Alarms
from custom_components.pixoo_claude.pixelkit.model import MessagePage, Severity

PAGES = {"P": ["a", "b"], "Q": ["c"]}
SECONDS, REPEAT = 60, 600
SAYS = {
    "x": ("x", "1", 20),
    "x2": ("x", "2", 20),
    "y": ("y", "1", 150),
    "y2": ("y", "2", 150),
    "z": ("z", "1", 2),
}
"""Messages: title, text and seconds."""


class Plain:
    """Every second, from what is written down."""

    def __init__(self, repeat=REPEAT):
        self.repeat = repeat
        self.red = dict.fromkeys("abc", False)
        self.since = dict.fromkeys("abc")
        self.good = dict.fromkeys("abc", -1)
        """The last second in which it was good."""
        self.good_from = dict.fromkeys("abc", 0)
        """When it became good. None while it is red, or while nobody knows it."""
        self.known = dict.fromkeys("abc", True)
        self.closed = dict.fromkeys("abc", False)
        self.shown = dict.fromkeys("abc")
        self.front = None
        """What is in front: a page with its values, or a message."""
        self.last = None
        """When the last alarm ended, and how long it took."""
        self.dark = None
        self.line = []
        """Messages that wait."""
        self.said = {}
        """When each title was over."""

    def set(self, value, red, now):
        self.forget(now)
        self.known[value] = True
        if red:
            self.good_from[value] = None
        elif self.good_from[value] is None:
            self.good_from[value] = now
        if red and not self.red[value]:
            self.since[value] = now
        if not red:
            self.good[value] = now - 0.5  # before anything comes on the panel
            self.closed[value] = False
        self.red[value] = red

    def lose(self, value, now):
        """Nobody knows the value now. That is not good, and not red."""
        self.forget(now)
        self.known[value] = False
        self.good_from[value] = None

    def forget(self, now):
        for value, at in self.good_from.items():
            if at is not None and now - at >= 600:
                self.shown[value] = None

    def say(self, title, text, seconds, now):
        """Add a message."""
        front = self.front
        late = False
        if front and front["message"] and front["message"]["title"] == title:
            message = front["message"]
            news = message["text"] != text
            message["text"] = text
            most = 10 if message["late"] else seconds
            front["end"] = max(front["end"], front["start"] + min(most, seconds))
            if not news or front["end"] - now >= 10:
                return
            late = True
        for message in self.line:
            if message["title"] == title:
                message["text"] = text
                rest = max(message["rest"], seconds - message["had"])
                message["rest"] = min(rest, 10) if message["late"] else rest
                return
        again = title in self.said and now < self.said[title] + 600
        self.line.append({"title": title, "text": text, "at": now, "had": 0,
                          "rest": min(seconds, 10) if late else seconds,
                          "late": late, "again": late or again})  # fmt: skip

    def is_open(self, value):
        return self.red[value] and not self.closed[value]

    def counts(self):
        """It was on the panel for 5 seconds, now or before it gave way."""
        return self.front["on"] >= 5 or self.front["before"] > 0

    def in_front(self, value):
        """It is in front, but does not count yet."""
        return self.front and value in self.front["values"] and not self.counts()

    def is_new(self, value):
        return (
            self.is_open(value)
            and self.known[value]
            and self.shown[value] is None
            and not self.in_front(value)
        )

    def due_again(self, value, now):
        """Return since when a value is due that was shown before."""
        if not self.is_open(value) or not self.known[value]:
            return None
        if self.shown[value] is None:
            return None
        times = []
        if self.good[value] > self.shown[value]:
            times.append(self.since[value] + 60)
        if self.repeat:
            times.append(self.shown[value] + self.repeat)
        return min((at for at in times if at <= now), default=None)

    def count(self):
        for value, at in self.front["values"].items():
            self.shown[value] = at
        self.front["values"] = {}

    def over(self, now, *, count=False):
        """The alarm in front is over. If it did not count, a message waits again."""
        front, message = self.front, self.front["message"]
        if count or self.counts():
            self.count()
            end = min(now, front["end"])
            self.last = end, end - front["start"] + front["before"]
            if message:
                self.said[message["title"]] = end
        elif message:
            self.line.insert(0, message)
        self.front = None

    def new_ones(self):
        """Return (since when, page, message) of all that was never shown."""
        found = []
        for page, values in PAGES.items():
            found += [(self.since[v], page, None) for v in values if self.is_new(v)]
        new = [m for m in self.line if not m["again"] and not m["had"]]
        return found + [(m["at"], None, m) for m in new]

    def old_ones(self, now):
        """Return what waits for its turn and was shown before."""
        if gave_way := [m for m in self.line if m["had"]]:
            return [(0, None, gave_way[0])]
        if self.last and now < self.last[0] + self.last[1]:
            return []
        found = []
        for page, values in PAGES.items():
            times = [self.due_again(value, now) for value in values]
            found += [(at, page, None) for at in times if at is not None]
        return found + [(m["at"], None, m) for m in self.line if m["again"]]

    def begin(self, page, message, new, now):
        self.front = {"page": page, "message": message, "start": now, "on": 0,
                      "new": new, "values": {}, "before": 0}  # fmt: skip
        if page:
            self.front["end"] = now + SECONDS
            self.front["values"] = {v: now for v in PAGES[page] if self.is_open(v)}
        else:
            self.line.remove(message)
            self.front["end"] = now + message["rest"]
            self.front["before"] = message["had"]

    def look(self, now):
        """Return what is in front in this second."""
        if self.dark is not None:
            if now - self.dark >= 120:
                self.front, self.shown = None, dict.fromkeys("abc")
                self.line = [m for m in self.line if now - m["at"] < 120]
            self.dark = None
        front = self.front
        if front and self.counts():
            self.count()
        self.forget(now)
        if front:
            values = PAGES.get(front["page"], [])
            good = values and not any(map(self.is_open, values)) and self.counts()
            if now >= front["end"] or good:
                self.over(now, count=True)  # also one of 2 seconds
            elif turned := [value for value in values if self.is_new(value)]:
                front["values"].update(dict.fromkeys(turned, now))
                front["end"], front["new"] = now + SECONDS, True
        new = self.new_ones()
        if (front := self.front) and new:
            message, had = front["message"], front["before"] + front["on"]
            if not front["new"]:
                self.over(now, count=True)
            elif message and had >= 60 and front["end"] - now >= 5:
                message["had"], message["rest"] = had, front["end"] - now
                self.line.append(message)
                self.front = None
        if self.front is None and (due := new or self.old_ones(now)):
            _, page, message = min(due, key=lambda one: one[0])
            self.begin(
                page, message, bool(new) or (not page and message["had"] > 0), now
            )
        if self.front is None:
            return None
        message = self.front["message"]
        return message["title"] + message["text"] if message else self.front["page"]

    def second(self):
        if self.front and self.dark is None:
            self.front["on"] += 1

    def leave(self, now):
        """The panel goes, or the entry is loaded again."""
        self.dark = now if self.dark is None else self.dark
        if self.front and not self.counts():
            self.over(now)

    def press(self, now):
        if self.front and self.front["on"] >= 5:
            for value in PAGES.get(self.front["page"], []):
                self.closed[value] = self.red[value]
            self.over(now)


class Real:
    """The real one, asked only when it says so, as the display does."""

    def __init__(self, repeat=REPEAT):
        self.alarms = Alarms()
        self.alarms.configure(PAGES, SECONDS, repeat)
        self.red = dict.fromkeys("abc", False)
        self.due = 0.0
        self.found = None
        self.observe(0)

    def observe(self, now):
        for value, red in self.red.items():
            self.alarms.values[value].observe(red, now)

    def look(self, now, *, asked):
        if asked or (self.due is not None and now >= self.due):
            self.observe(now)
            self.found = self.alarms.first(now)
            self.alarms.shown(self.found.event if self.found else "", now)
            self.due = self.alarms.next_change(now)
        if self.found is None or isinstance(self.found.what, str):
            return self.found and self.found.what
        return self.found.what.content.title + self.found.what.content.text


def run(events, repeat=REPEAT, tail=700):
    """Do the events on both, compare every second, and return what was in front."""
    plain, real, now, seen = Plain(repeat), Real(repeat), 0, []

    def go(seconds, asked):
        nonlocal now
        for _ in range(seconds):
            left, right = plain.look(now), real.look(now, asked=asked)
            assert left == right, f"at {now} s of {events}: {left}, but got {right}"
            seen.append(left)
            asked = False
            plain.second()
            now += 1

    for event in (*events, tail):
        if isinstance(event, int):
            go(event, asked=True)
            continue
        kind, value = event[0], event[1:]
        if kind in "+-?":
            if kind == "?":
                plain.lose(value, now)
            else:
                plain.set(value, kind == "+", now)
            real.red[value] = {"+": True, "-": False, "?": None}[kind]
            real.observe(now)
            go(1, asked=True)
        elif event in SAYS:
            title, text, seconds = SAYS[event]
            plain.look(now)
            real.look(now, asked=True)
            plain.say(title, text, seconds, now)
            real.alarms.message(MessagePage(title, text), seconds, now)
            go(1, asked=True)
        elif event == "next":
            plain.look(now)
            real.look(now, asked=True)
            plain.press(now)
            real.alarms.close(now)
            go(1, asked=True)
        else:  # a gap of some seconds
            plain.leave(now)
            real.alarms.hidden(now)
            now += int(value)
    return seen


EVENTS = [
    "+a",
    "-a",
    "+b",
    "-b",
    "+c",
    "-c",
    "?a",
    3,
    59,
    61,
    600,
    "~1",
    "~30",
    "~180",
    "next",
]
"""A gap of one second is what loading the entry again looks like."""


@pytest.mark.parametrize("first", EVENTS)
def test_every_short_sequence(first):
    for events in product(EVENTS, repeat=3):
        run((first, *events), tail=130)


WITH_MESSAGES = ["+a", "-a", "+c", *SAYS, 3, 13, 61, "~30", "next"]


@pytest.mark.parametrize("first", WITH_MESSAGES)
def test_every_short_sequence_with_messages(first):
    for events in product(WITH_MESSAGES, repeat=3):
        run((first, *events), tail=130)


@pytest.mark.parametrize("repeat", [0, 60, 600])
@pytest.mark.parametrize("seed", range(6))
def test_long_sequences(seed, repeat):
    chance, events = random.Random(seed), [*EVENTS, 1, 5, 6, 20, 100, "?b", "?c"]
    if seed % 2:
        events += SAYS
    for _ in range(60):
        run([chance.choice(events) for _ in range(40)], repeat)


# What follows from the rule


@pytest.mark.parametrize("values", ["a", "ab", "abc"])
@pytest.mark.parametrize("seed", range(5))
def test_values_that_flap_do_not_own_the_panel(values, seed):
    """However they do it, as long as no red period lasts a minute."""
    chance, events, red = random.Random(seed), [], set()
    since = dict.fromkeys(values, 0)
    for now in range(7200):
        for value in values:
            if value in red and (now - since[value] >= 55 or chance.random() < 0.05):
                events.append((now, f"-{value}"))
                red.discard(value)
            elif value not in red and chance.random() < 0.2:
                events.append((now, f"+{value}"))
                red.add(value)
                since[value] = now
    real, seen = Real(), []
    for now in range(7200):
        while events and events[0][0] == now:
            _, change = events.pop(0)
            real.red[change[1]] = change[0] == "+"
        seen.append(real.look(now, asked=True))
    taken = sum(page is not None for page in seen)
    assert taken <= len(values) * SECONDS * (7200 / REPEAT + 1)


@pytest.mark.parametrize("repeat", [0, 60, 600])
@pytest.mark.parametrize("values", ["a", "ab", "ac", "abc"])
@pytest.mark.parametrize(
    ("on", "off"), [(61, 1), (62, 7), (70, 3), (200, 2), (90, 30), (9000, 1)]
)
def test_others_get_half_of_the_time(values, on, off, repeat):
    """Whatever the values do, once each had its first takeover."""
    real, seen = Real(repeat), []
    for now in range(2 * 3600):
        for number, value in enumerate(values):
            real.red[value] = (now + 17 * number) % (on + off) < on
        seen.append(real.look(now, asked=True))
    for start in range(200, 3600, 100):
        taken = sum(page is not None for page in seen[start : start + 3600])
        assert taken <= 1800 + SECONDS, start


@pytest.mark.parametrize("seed", range(20))
def test_gaps_change_no_alarm(seed):
    """Values that stay red, on a panel with bad Wi-Fi."""
    chance, real, gone_at, back_at = random.Random(seed), Real(), 60, 0
    real.red.update(a=True, c=True)
    for now in range(7200):
        if now == gone_at:
            real.alarms.hidden(now)
            back_at = now + chance.randint(5, 110)
            gone_at = back_at + chance.randint(20, 300)
        if now >= back_at:
            real.look(now, asked=True)
    # Two values, every ten minutes for two hours. In its first 5 seconds a gap makes
    # one start again.
    assert 2 * 12 - 4 <= real.alarms._events <= 2 * 12 + 4


@pytest.mark.parametrize("repeat", [0, 60, 600])
@pytest.mark.parametrize("seed", range(10))
def test_good_for_ten_minutes_is_as_if_it_was_never_red(seed, repeat):
    """It waits for one other page and one message at most."""
    chance, real, waits = random.Random(seed), Real(repeat), []
    good_from, change = dict.fromkeys("ac", 0), dict.fromkeys("ac", 0)
    waiting = {}
    for now in range(12 * 3600):
        for value in "ac":
            if now != change[value]:
                continue
            red = real.red[value] = not real.red[value]
            if red and now - good_from[value] >= 600:
                waiting[value] = now
            elif not red:
                good_from[value] = now
                waiting.pop(value, None)
            change[value] = now + chance.choice([5, 40, 90, 300, 599, 601, 1500])
        if chance.random() < 0.001:
            say(real.alarms, "Leak", now, 600)
        page = {"P": "a", "Q": "c"}.get(real.look(now, asked=True))
        if page in waiting:
            waits.append(now - waiting.pop(page))
        assert all(now - since <= 120 for since in waiting.values()), now
    assert len(waits) > 20
    assert waits.count(0) > len(waits) / 2


# The rule in single examples


def starts(seen):
    """Return (second, page) of each change."""
    return [(n, page) for n, page in enumerate(seen) if n == 0 or seen[n - 1] != page]


def test_a_steady_value():
    seen = run(["+a", 1500])
    assert starts(seen)[:5] == [
        (0, "P"), (60, None), (600, "P"), (660, None), (1200, "P"),
    ]  # fmt: skip


def test_a_flapping_value_beside_a_steady_one():
    seen = run(["+a", *["+b", 20, "-b", 10] * 120])
    assert seen[:3600].count("P") <= 2 * 6 * 60, "a takeover for each every 10 minutes"


@pytest.mark.parametrize("repeat", [0, 3600])
@pytest.mark.parametrize(
    ("good", "waits"),
    [((599,), 60), ((601,), 0), ((400, "?a", 400), 60), ((601, "?a", 5), 0)],
)
def test_good_for_ten_minutes(good, waits, repeat):
    """Each event takes a second, and so does `-a`."""
    good = (good[0] - 1, *good[1:])
    before = ["+a", 100, "-a", *good]
    seen = run([*before, "+a", 200], repeat)
    start = 102 + sum(one if isinstance(one, int) else 1 for one in good)
    assert seen[start - 1] is None
    assert seen[start:].index("P") == waits


def test_a_short_gap_changes_nothing():
    seen = run(["+a", *[50, "~10"] * 60])
    assert len([page for _, page in starts(seen) if page]) == pytest.approx(7, abs=1)


def test_loading_again_in_the_first_seconds():
    assert starts(run(["+a", 2, "~1", 700]))[:3] == [(0, "P"), (63, None), (603, "P")]


def test_a_new_alarm_covers_a_repeat_which_is_over():
    seen = run(["+a", 610, "+c", 600])
    assert starts(seen)[2:7] == [
        (600, "P"), (611, "Q"), (671, None), (1200, "P"), (1260, None),
    ]  # fmt: skip


# Messages


def say(alarms, title, now, seconds=60, text=""):
    alarms.message(MessagePage(title, text, severity=Severity.CRITICAL), seconds, now)


def watch(alarms, until, now=0, step=1):
    """Return what was in front in each second."""
    seen = []
    while now < until:
        found = alarms.first(now)
        alarms.shown(found.event if found else "", now)
        what = found.what if found else None
        seen.append(what if what is None or isinstance(what, str) else what.content)
        now += step
    return [(None if one is None else one if isinstance(one, str) else one.title)
            for one in seen]  # fmt: skip


@pytest.fixture
def alarms():
    result = Alarms()
    result.configure(PAGES, SECONDS, REPEAT)
    return result


def test_messages_and_values_in_order_of_arrival(alarms):
    say(alarms, "Leak", 0, 20)
    watch(alarms, 5)
    alarms.values["a"].observe(True, 5)
    say(alarms, "Smoke", 6, 20)
    assert starts(watch(alarms, 300, 6)) == [
        (0, "Leak"), (14, "P"), (74, "Smoke"), (94, None),
    ]  # fmt: skip


def test_a_message_with_the_same_title(alarms):
    say(alarms, "Leak", 0, 60, "one")
    watch(alarms, 30)
    say(alarms, "leak ", 30, 60, "two")
    assert alarms.first(30).what.content.text == "two"
    assert starts(watch(alarms, 100, 30)) == [(0, "leak "), (30, None)]
    say(alarms, "Leak", 100, 60)  # a repeat, which waits as long as the last one took
    assert starts(watch(alarms, 200, 100)) == [(0, None), (20, "Leak"), (80, None)]
    say(alarms, "Leak", 1000, 60)
    assert starts(watch(alarms, 1100, 1000))[0] == (0, "Leak")


@pytest.mark.parametrize("every", [1, 10, 50])
def test_a_message_sent_again_and_again_gets_half_of_the_time(alarms, every):
    taken = 0
    for now in range(0, 7200, every):
        say(alarms, "Leak", now, 30)
        taken += watch(alarms, now + every, now).count("Leak")
    assert taken <= 3600 + 30


def test_a_message_after_a_gap(alarms):
    say(alarms, "Leak", 0)
    watch(alarms, 3)
    alarms.hidden(3)
    assert starts(watch(alarms, 100, 10)) == [(0, "Leak"), (60, None)], "from the start"
    say(alarms, "Smoke", 200)
    watch(alarms, 220, 200)
    alarms.hidden(220)
    assert starts(watch(alarms, 300, 240)) == [(0, "Smoke"), (20, None)]
    say(alarms, "Old", 400)
    alarms.hidden(400)
    assert set(watch(alarms, 700, 600)) == {None}


def test_a_long_message_gives_way_to_a_new_alarm(alarms):
    say(alarms, "Print failed", 0, 600)
    watch(alarms, 10)
    alarms.values["a"].observe(True, 10)
    assert starts(watch(alarms, 800, 10)) == [
        (0, "Print failed"), (50, "P"), (110, "Print failed"), (650, None),
    ]  # fmt: skip


def test_new_text_in_the_last_seconds_is_shown_once_more(alarms):
    say(alarms, "Door", 0, 20, "open")
    watch(alarms, 18)
    say(alarms, "Door", 18, 20, "closed")
    assert starts(watch(alarms, 100, 18)) == [
        (0, "Door"), (2, None), (22, "Door"), (32, None),
    ]  # fmt: skip


def test_only_some_messages_wait(alarms):
    for number in range(1000):
        say(alarms, str(number), number, 3600)
    assert len(alarms._waiting) <= 20


def test_new_settings(alarms):
    alarms.values["a"].observe(True, 0)
    watch(alarms, 10)
    alarms.hidden(10)
    alarms.configure({"Q": ["c"]}, SECONDS, REPEAT)
    assert set(alarms.values) == {"c"}
    assert alarms.first(11) is None
