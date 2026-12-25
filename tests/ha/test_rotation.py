"""Whose turn it is and what goes first, without Home Assistant and a panel."""

from itertools import pairwise
import random

import pytest

from custom_components.pixoo_claude.alarms import LASTED, PAUSE, Alarm
from custom_components.pixoo_claude.line import (
    FAIR_SHARE,
    SHORTEST_ALERT,
    UNSEEN_LIMIT,
    Item,
    Level,
    Line,
    Reason,
)
from custom_components.pixoo_claude.rotation import (
    SHORTEST_PIECE,
    Often,
    Rotation,
    Turn,
    stored_choice,
    stored_minutes,
)

MAIN, ROUND, IDLE = Often.MAIN, Often.ROUND, Often.IDLE
EVENTS, MINUTES = Often.EVENTS, Often.MINUTES


def turns(**pages):
    """Return pages from name=(how often, seconds, minutes)."""
    return [
        Turn(name, place, seconds, often, *minutes)
        for place, (name, (often, seconds, *minutes)) in enumerate(pages.items())
    ]


def play(rotation, pages, seconds, now=0.0, step=1.0):
    """Let time pass and return (time, page) for each new turn."""
    seen, until = [], now + seconds
    before = None
    while now < until:
        turn = rotation.choose(pages, now)
        name = turn.key if turn else None
        if name != before:
            if turn is None:
                rotation.covered(now)
            else:
                rotation.shown(now)
            seen.append((now, name))
            before = name
        now += step
    return seen


def names(seen):
    return "".join(name[0] if name else "-" for _, name in seen)


# Whose turn


def test_every_round_in_the_order_of_the_list():
    seen = play(Rotation(), turns(a=(ROUND, 5), b=(ROUND, 10), c=(ROUND, 5)), 41)
    assert [at for at, _ in seen] == [0, 5, 15, 20, 25, 35, 40]
    assert names(seen) == "abcabca"


def test_the_main_page_gets_every_other_turn():
    pages = turns(a=(ROUND, 8), m=(MAIN, 30), b=(ROUND, 8), c=(ROUND, 8))
    assert names(play(Rotation(), pages, 200)) == "mambmcmambm"


def test_two_main_pages_take_turns_at_it():
    pages = turns(m=(MAIN, 8), a=(ROUND, 8), n=(MAIN, 8), b=(ROUND, 8))
    assert names(play(Rotation(), pages, 80)) == "manbmanbma"


def test_the_main_page_takes_part_only_while_it_has_something():
    rotation, others = Rotation(), turns(a=(ROUND, 8), b=(ROUND, 8))
    main = Turn("m", 9, 8, MAIN)
    assert names(play(rotation, others, 24)) == "aba"
    assert names(play(rotation, [*others, main], 32, now=24)) == "mbma"
    assert names(play(rotation, others, 16, now=56)) == "ba"


def test_a_main_page_alone_stays():
    pages = turns(m=(MAIN, 8), e=(EVENTS, 8), i=(IDLE, 8))
    assert names(play(Rotation(), pages, 100)) == "m"


def test_a_page_with_minutes_gets_the_next_free_turn():
    pages = turns(a=(ROUND, 8), b=(ROUND, 8), c=(MINUTES, 8, 5))
    seen = play(Rotation(), pages, 1200)
    clock = [at for at, name in seen if name == "c"]
    assert all(300 <= later - at < 300 + 8 for at, later in pairwise(clock))
    order = [name for _, name in seen if name != "c"]
    assert all(x != y for x, y in pairwise(order)), "the round goes on where it was"


def test_several_that_are_due_come_one_after_another_the_longest_first():
    pages = turns(a=(ROUND, 100), b=(ROUND, 100), x=(MINUTES, 8, 3), y=(MINUTES, 8, 2))
    assert names(play(Rotation(), pages, 100)) == "xya", "both were never shown"
    rotation = Rotation()
    rotation.seen("x", 0)
    rotation.seen("y", 0)
    assert names(play(rotation, pages, 220)) == "abyxa"


def test_due_pages_do_not_take_the_turns_of_the_main_page():
    pages = turns(m=(MAIN, 30), a=(ROUND, 8), x=(MINUTES, 8, 5), y=(MINUTES, 8, 60))
    assert names(play(Rotation(), pages, 200)) == "mxmymamamam"


def test_pages_that_are_always_due_leave_turns_for_the_others():
    pages = turns(a=(ROUND, 8), b=(ROUND, 8), x=(MINUTES, 60, 1), y=(MINUTES, 60, 1))
    assert names(play(Rotation(), pages, 600))[:9] == "xyaxybxya"


def test_only_pages_with_minutes_take_turns():
    pages = turns(x=(MINUTES, 60, 1), y=(MINUTES, 8, 60), e=(EVENTS, 8))
    assert names(play(Rotation(), pages, 200)) == "xyxyxy"


def test_idle_pages_fill_the_time_between_pages_with_minutes():
    pages = turns(x=(MINUTES, 8, 5), i=(IDLE, 8), j=(IDLE, 8))
    seen = play(Rotation(), pages, 330)
    assert names(seen)[:4] == "xiji"
    assert [at for at, name in seen if name == "x"] == [0, 304]


def test_an_idle_page_leaves_at_once():
    rotation, idle = Rotation(), Turn("i", 0, 60, IDLE)
    play(rotation, [idle], 10)
    assert rotation.choose([idle, Turn("a", 1, 8)], 10).key == "a"


def test_none_left():
    assert Rotation().choose(turns(e=(EVENTS, 8)), 0) is None
    assert Rotation().choose([], 0) is None


def test_a_page_that_was_cut_off_gets_the_rest_of_its_time():
    rotation, pages = Rotation(), turns(a=(ROUND, 20), b=(ROUND, 20))
    play(rotation, pages, 6)
    rotation.covered(5)
    assert rotation.choose(pages, 100).key == "a"
    rotation.shown(100)
    assert rotation.turn_ends(pages) == 115
    rotation.covered(112.5)
    assert rotation.choose(pages, 200).key == "b", "2.5 seconds are not worth it"


def test_the_order_goes_on_after_a_page_that_went_away():
    rotation = Rotation()
    pages = turns(a=(ROUND, 8), b=(ROUND, 8), c=(ROUND, 8))
    play(rotation, pages, 10)
    assert rotation.choose([pages[0], pages[2]], 10).key == "c"


def test_skip():
    rotation, pages = Rotation(), turns(a=(ROUND, 8), b=(ROUND, 8))
    play(rotation, pages, 2)
    rotation.skip()
    assert rotation.choose(pages, 2).key == "b"
    rotation.shown(2)
    assert rotation.choose(pages, 3).key == "b"
    alone = Rotation()
    play(alone, pages[:1], 2)
    alone.skip()
    assert alone.choose(pages[:1], 2).key == "a"
    assert alone.choose(pages, 3).key == "a", "there was nowhere to go"


@pytest.mark.parametrize(
    ("data", "often"),
    [
        ({}, ROUND),
        ({"photos_when": "in_turn"}, ROUND),
        ({"photos_when": "when_idle"}, IDLE),
        ({"photos_when": "when_idle", "how_often": "main"}, MAIN),
        ({"how_often": "sometimes"}, ROUND),
    ],
)
def test_choice_of_a_stored_page(data, often):
    assert stored_choice(data) is often


def test_minutes_of_a_stored_page():
    assert [
        stored_minutes(data)
        for data in (
            {},
            {"every_minutes": 5},
            {"every_minutes": 0},
            {"every_minutes": "x"},
        )
    ] == [10, 5, 1, 10]


# What goes first


def item(level, name="", seconds=10.0, now=0.0, **more):
    return Item(
        level,
        Reason.MESSAGE,
        name or level.name,
        name,
        seconds,
        lambda _: None,
        now,
        **more,
    )


class Desk:
    """A line and a panel that shows what is first."""

    def __init__(self):
        self.line, self.now, self.seen = Line(), 0.0, []

    def add(self, *args, **more):
        self.line.add(item(*args, now=self.now, **more))

    def go(self, seconds, step=0.5):
        for _ in range(round(seconds / step)):
            first = self.line.first(self.now)
            name = first.key if first else "-"
            self.line.shown(first.event if first else "", self.now)
            if not self.seen or self.seen[-1][1] != name:
                self.seen.append((self.now, name))
            self.now += step

    @property
    def order(self):
        return "".join(name for _, name in self.seen)


def test_events_come_in_order_of_arrival_and_once():
    desk = Desk()
    for name in "abc":
        desk.add(Level.EVENT, name, 10)
    desk.go(60)
    assert desk.seen == [(0, "a"), (10, "b"), (20, "c"), (30, "-")]


def test_a_long_event_gives_way_only_when_others_wait():
    desk = Desk()
    desk.add(Level.EVENT, "a", 100)
    desk.go(50)
    desk.add(Level.EVENT, "b", 10)
    desk.go(100)
    assert desk.seen == [(0, "a"), (50, "b"), (60, "a"), (110, "-")]


def test_a_long_event_that_came_back_does_not_only_flash_up():
    desk = Desk()
    desk.add(Level.EVENT, "a", 60)
    desk.add(Level.EVENT, "b", 10)
    desk.go(FAIR_SHARE - 1)
    desk.add(Level.CRITICAL, "x", 10)
    desk.go(100)
    assert desk.order == "axaba-"
    assert desk.seen[3][0] - desk.seen[2][0] == SHORTEST_PIECE


def test_a_long_event_that_is_nearly_done_ends_first():
    desk = Desk()
    desk.add(Level.EVENT, "a", FAIR_SHARE + SHORTEST_PIECE - 1)
    desk.add(Level.EVENT, "b", 10)
    desk.go(60)
    assert desk.order == "ab-"


def test_critical_goes_first_each_for_its_full_time():
    desk = Desk()
    desk.add(Level.EVENT, "e", 20)
    desk.go(5)
    desk.add(Level.CRITICAL, "x", 60)
    desk.go(5)
    desk.add(Level.CRITICAL, "y", 60)
    desk.go(200)
    assert desk.seen == [(0, "e"), (5, "x"), (65, "y"), (125, "e"), (140, "-")]


def test_the_page_somebody_asked_for_is_under_everything():
    desk = Desk()
    desk.add(Level.ASKED, "p", 60)
    desk.go(10)
    desk.add(Level.AIRCRAFT, "o", 20)
    desk.go(5)
    desk.add(Level.EVENT, "e", 10)
    desk.go(100)
    assert desk.order == "poeop-"
    total = sum(b - a for (a, name), (b, _) in pairwise(desk.seen) if name == "p")
    assert total == 60


def test_a_newer_one_of_the_same_source_takes_the_place():
    desk = Desk()
    for name, seconds in (("a", 10), ("b", 10), ("c", 10), ("b", 20)):
        desk.add(Level.EVENT, name, seconds)
    desk.go(60)
    assert desk.seen == [(0, "a"), (10, "b"), (30, "c"), (40, "-")]


@pytest.mark.parametrize("level", [Level.EVENT, Level.CRITICAL])
@pytest.mark.parametrize("sources", ["a", "abc"])
@pytest.mark.parametrize("every", [1, 4, 10, 25])
@pytest.mark.parametrize("seconds", [15, 60])
def test_all_repeats_together_get_half_of_the_time(level, sources, every, seconds):
    desk = Desk()
    for _ in range(7200 // every):
        for name in sources:
            desk.add(level, name, seconds)
        desk.go(every)
    took = sum(b - a for (a, name), (b, _) in pairwise(desk.seen) if name in sources)
    first = seconds * len(sources)
    assert 0.25 * desk.now <= took <= 0.5 * desk.now + first + seconds


def test_a_repeat_waits_for_nothing_after_a_quiet_time():
    """Somebody rings again."""
    desk = Desk()
    desk.add(Level.EVENT, "a", 15)
    desk.go(20)
    desk.add(Level.EVENT, "a", 15)
    desk.go(20)
    assert desk.seen == [(0, "a"), (15, "-"), (20, "a"), (35, "-")]


@pytest.mark.parametrize("shown", [3, 60, 600])
def test_what_gets_worse_is_new(shown):
    desk = Desk()
    for _ in range(3):  # until it has to wait
        desk.add(Level.EVENT, "a", shown)
        desk.go(shown + 1)
    desk.add(Level.CRITICAL, "a", 10, severity=2)
    start = desk.now
    desk.go(1)
    assert desk.line.on_panel.level is Level.CRITICAL
    assert desk.line.on_panel.created == start
    desk.go(20)
    for severity in (0, 2):  # it goes up and down
        desk.add(
            Level.CRITICAL if severity else Level.EVENT, "a", 10, severity=severity
        )
    assert all(item.repeat for item in desk.line._items)


def test_a_new_alarm_waits_for_no_repeat():
    desk = Desk()
    for _ in range(2):
        desk.add(Level.CRITICAL, "a", 60)
        desk.go(61)
    desk.go(60)
    desk.add(Level.CRITICAL, "a", 60)
    desk.go(10)
    desk.add(Level.CRITICAL, "n", 60)
    desk.go(200)
    assert desk.order.endswith("ana-")
    assert desk.seen[-3][0] == desk.seen[-4][0] + 10


def test_a_repeated_message_lets_the_others_through():
    desk = Desk()
    for second in range(200):
        desk.add(Level.EVENT, "a", 60)
        if second == 5:
            desk.add(Level.EVENT, "b", 10)
        desk.go(1)
    assert next(at for at, name in desk.seen if name == "b") == FAIR_SHARE


def test_a_repeat_interrupts_nothing_of_its_level():
    desk = Desk()
    for _ in range(2):
        desk.add(Level.EVENT, "x", 20)
        desk.go(21)
    desk.add(Level.EVENT, "x", 20)  # has to wait until 61
    desk.go(10)
    desk.add(Level.EVENT, "y", 20)
    desk.go(60)
    assert desk.seen[-3:] == [(52, "y"), (72, "x"), (92, "-")]


def test_news_too_late_to_read_waits_for_its_own_turn():
    desk = Desk()
    desk.add(Level.EVENT, "a", 15)
    desk.go(12)
    desk.add(Level.EVENT, "b", 10)
    desk.add(Level.EVENT, "a", 15)
    desk.go(60)
    assert desk.seen == [(0, "a"), (15, "b"), (25, "a"), (40, "-")]


def test_old_news_is_dropped():
    desk = Desk()
    for number in range(25):
        desk.add(Level.EVENT, chr(97 + number), 30, waits=number == 24)
    desk.go(900)
    assert desk.order == "abcdefghijklmnopqrsty-", "ten minutes, and what may wait"


def test_what_waits_for_something_critical_is_not_late():
    desk = Desk()
    desk.add(Level.CRITICAL, "x", 3000)
    desk.add(Level.EVENT, "a", 10)
    desk.go(3100)
    assert desk.order == "xa-"


@pytest.mark.parametrize(("away", "left"), [(60, "ab"), (UNSEEN_LIMIT + 1, "b")])
def test_what_waits_for_a_panel_that_is_away(away, left):
    line = Line()
    line.add(item(Level.EVENT, "a", now=0))
    line.add(item(Level.EVENT, "b", now=away - 5))
    line.tidy(away, dark_since=0)
    assert "".join(waiting.key for waiting in line.of(Level.EVENT)) == left


def test_what_is_no_longer_true_leaves_after_a_moment():
    good = {"now": False}
    desk = Desk()
    desk.add(Level.CRITICAL, "x", 60, is_true=lambda _: not good["now"])
    desk.go(1)
    good["now"] = True
    desk.go(10)
    assert desk.seen == [(0, "x"), (SHORTEST_ALERT, "-")]
    desk.add(Level.CRITICAL, "y", 60, is_true=lambda _: False)
    desk.go(1)
    assert desk.order == "x-", "it never came"


# When a critical value takes over


def test_an_alarm_repeats_and_can_be_closed():
    alarm = Alarm()
    alarm.observe(True, 100)
    assert alarm.due(300) == 100
    alarm.tell(100)
    assert alarm.due(300) == 400
    assert alarm.due(0) is None, "only once"
    alarm.observe(None, 200)
    assert alarm.due(300) == 400, "nobody knows, so nothing changes"
    alarm.closed = True
    assert alarm.due(300) is None


@pytest.mark.parametrize("repeat", [0, 60, 600])
def test_a_value_that_was_good_is_new(repeat):
    alarm = Alarm()
    alarm.observe(True, 100)
    alarm.tell(100)
    alarm.closed = True
    alarm.observe(False, 300)
    alarm.observe(True, 310)
    assert alarm.due(repeat) == 310 + LASTED, "it lasts, so it is no blip"
    alarm.observe(False, 660)
    alarm.observe(True, 670)
    assert alarm.due(repeat) == 100 + PAUSE
    alarm.observe(False, 5000)
    alarm.observe(True, 5010)
    assert alarm.due(repeat) == 5010
    alarm.tell(5010)
    alarm.forget()
    assert alarm.due(repeat) == 5010, "after the dark it is news"


# Anything at any time


@pytest.mark.parametrize("seed", range(40))
def test_no_page_starves_and_the_order_never_changes(seed):
    chance = random.Random(seed)
    pages = [
        Turn(
            chr(97 + place),
            place,
            chance.choice([2, 5, 8, 12, 30]),
            chance.choice([MAIN, ROUND, ROUND, ROUND, MINUTES, EVENTS, IDLE]),
            chance.choice([1, 5, 10]),
        )
        for place in range(chance.randint(1, 9))
    ]
    seen = play(Rotation(), pages, 7200)
    shown = {name for _, name in seen}
    kinds = {often: [p for p in pages if p.often is often] for often in Often}
    busy = kinds[MAIN] + kinds[ROUND]
    if busy + kinds[MINUTES]:
        expected = busy + kinds[MINUTES] + ([] if busy else kinds[IDLE])
        assert shown == {page.key for page in expected}
    for often in (MAIN, ROUND):
        order = [p.key for p in kinds[often]]
        visits = [name for _, name in seen if name in order]
        for a, b in pairwise(visits):
            assert b == order[(order.index(a) + 1) % len(order)] or len(order) == 1
    if kinds[MAIN] and len(shown) > len(kinds[MAIN]):
        mains = {p.key for p in kinds[MAIN]}
        assert all((a in mains) != (b in mains) for (_, a), (_, b) in pairwise(seen))
