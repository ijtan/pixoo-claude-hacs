"""The rule for alarms, against a second and very plain version of it.

`Plain` looks at everything again in each second and reads like the rule:

A red value that is not closed is due when
1. it had no takeover yet, or
2. it was good since its last one and is red for 60 s without a break, or
3. (a repeat) its last one began 10 minutes ago.
"""

from itertools import product
import random

import pytest

from custom_components.pixoo_claude.alarms import Alarms
from custom_components.pixoo_claude.pixelkit.model import MessagePage, Severity

PAGES = {"P": ["a", "b"], "Q": ["c"]}
SECONDS, REPEAT = 60, 600


class Plain:
    """Every second, from what is written down."""

    def __init__(self, repeat=REPEAT):
        self.repeat = repeat
        self.red = dict.fromkeys("abc", False)
        self.since = dict.fromkeys("abc")
        self.good = dict.fromkeys("abc", -1)
        """The last second in which it was good."""
        self.closed = dict.fromkeys("abc", False)
        self.shown = dict.fromkeys("abc")
        self.front = None
        self.last = None
        """When the last alarm ended, and how long it took."""
        self.dark = None

    def set(self, value, red, now):
        if red and not self.red[value]:
            self.since[value] = now
        if not red:
            self.good[value] = now
            self.closed[value] = False
        self.red[value] = red

    def is_open(self, value):
        return self.red[value] and not self.closed[value]

    def in_front(self, value):
        """It is in front, for less than the 5 seconds after which that counts."""
        return self.front and value in self.front["values"] and self.front["on"] < 5

    def new(self, value, now):
        if not self.is_open(value) or self.in_front(value):
            return None
        if self.shown[value] is None:
            return self.since[value]
        if self.good[value] >= self.shown[value] and now - self.since[value] >= 60:
            return self.since[value] + 60
        return None

    def again(self, value, now):
        if not self.is_open(value) or self.shown[value] is None or not self.repeat:
            return None
        at = self.shown[value] + self.repeat
        return at if now >= at else None

    def pages(self, rule, now):
        found = []
        for page, values in PAGES.items():
            times = [at for v in values if (at := rule(v, now)) is not None]
            if times:
                found.append((min(times), page))
        return found

    def count(self):
        for value, at in self.front["values"].items():
            self.shown[value] = at

    def over(self, now, *, count=False):
        if count or self.front["on"] >= 5:
            self.count()
            end = min(now, self.front["end"])
            self.last = end, end - self.front["start"]
        self.front = None

    def look(self, now):
        """Return the page in front in this second."""
        if self.dark is not None:
            if now - self.dark >= 120:
                self.front, self.shown = None, dict.fromkeys("abc")
            self.dark = None
        front = self.front
        if front and front["on"] >= 5:
            self.count()
        if front:
            values = PAGES[front["page"]]
            good = not any(map(self.is_open, values)) and front["on"] >= 5
            if now >= front["end"] or good:
                self.over(now)
            elif turned := [v for v in values if self.new(v, now) is not None]:
                front["values"].update(dict.fromkeys(turned, now))
                front["end"], front["new"] = now + SECONDS, True
        new = self.pages(self.new, now)
        if self.front and not self.front["new"] and new:
            self.over(now, count=True)
        if self.front is None:
            rested = self.last is None or now >= self.last[0] + self.last[1]
            due = new or (self.pages(self.again, now) if rested else [])
            if due:
                page = min(due, key=lambda one: one[0])[1]
                values = {v: now for v in PAGES[page] if self.is_open(v)}
                self.front = {"page": page, "start": now, "end": now + SECONDS,
                              "values": values, "new": bool(new), "on": 0}  # fmt: skip
        return self.front["page"] if self.front else None

    def second(self):
        if self.front and self.dark is None:
            self.front["on"] += 1

    def leave(self, now):
        """The panel goes, or the entry is loaded again."""
        self.dark = now if self.dark is None else self.dark
        if self.front and self.front["on"] < 5:
            self.front = None

    def press(self, now):
        if self.front and self.front["on"] >= 5:
            for value in PAGES[self.front["page"]]:
                self.closed[value] = self.red[value]
            self.over(now)


class Real:
    """The real one, asked only when it says so, as the display does."""

    def __init__(self, repeat=REPEAT):
        self.alarms = Alarms()
        self.alarms.configure(PAGES, SECONDS, repeat)
        self.red = dict.fromkeys("abc", False)
        self.due = 0.0
        self.page = None
        self.observe(0)

    def observe(self, now):
        for value, red in self.red.items():
            self.alarms.values[value].observe(red, now)

    def look(self, now, *, asked):
        if not asked and (self.due is None or now < self.due):
            return self.page
        self.observe(now)
        found = self.alarms.first(now)
        if found is not None and found.start is None:
            self.alarms.shown(found.event, now)
        self.alarms.shown(found.event if found else "", now)
        self.due = self.alarms.next_change(now)
        self.page = found.what if found else None
        return self.page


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
        if kind in "+-":
            plain.set(value, kind == "+", now)
            real.red[value] = kind == "+"
            real.observe(now)
            go(1, asked=True)
        elif event == "next":
            plain.look(now)
            real.look(now, asked=True)
            plain.press(now)
            real.alarms.close(now)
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


@pytest.mark.parametrize("repeat", [0, 60, 600])
@pytest.mark.parametrize("seed", range(4))
def test_long_sequences(seed, repeat):
    chance = random.Random(seed)
    for _ in range(60):
        run([chance.choice([*EVENTS, 1, 5, 6, 20]) for _ in range(40)], repeat)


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
