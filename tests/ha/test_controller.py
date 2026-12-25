"""The display worker, with hours of panel time in milliseconds."""

import asyncio
from dataclasses import dataclass, replace

import pytest

from custom_components.pixoo_claude import controller as c
from custom_components.pixoo_claude.models import Scene, Slot
from custom_components.pixoo_claude.pixelkit.model import MessagePage, Style
from custom_components.pixoo_claude.rotation import Rotation, Turn

from .fakes import FakeClock, FakePanel, Painter, PanelClient, flickers, settle


@dataclass(frozen=True, slots=True)
class Timed(Slot):
    """A page with its time, which only the rotation has to know."""

    dwell: float = 8.0


def slot(name, text="", *, event="", dwell=8.0, urgency=0):
    page, style = MessagePage(name, text), Style(animate=bool(event))
    return Timed(name, page, style, event, urgency, dwell=dwell)


class Script:
    """Pages that tests change by hand, in the real rotation."""

    def __init__(self, *slots):
        self.slots = list(slots)
        self.front = None
        self.next_change = None
        self.front_seen = []
        self.dark = []
        self.rotation = Rotation()
        self.places = {}

    def scene(self, now):
        if self.front is not None:
            return Scene(self.front, self.next_change)
        turns = [
            Turn(s.key, self.places.setdefault(s.key, len(self.places)), s.dwell)
            for s in self.slots
        ]
        turn = self.rotation.choose(turns, now)
        found = next((s for s in self.slots if turn and s.key == turn.key), None)
        times = [self.next_change, self.rotation.turn_ends(turns)]
        return Scene(found, min((t for t in times if t is not None), default=None))

    def shown(self, slot, now):
        if self.front is None:
            self.rotation.shown(now)
        else:
            self.rotation.covered(now)
            self.front_seen.append((slot.key, now))

    def went_dark(self, now):
        self.dark.append(now)
        self.rotation.covered(now)

    def next_page(self, now):
        if self.front is None:
            self.rotation.skip()
        self.front = None


class Rig:
    def __init__(self, *slots, burst=4, **kwargs):
        self.clock = FakeClock()
        self.panel = FakePanel(self.clock.now)
        self.painter = Painter(burst)
        self.script = Script(*slots)
        self.worker = c.Controller(
            PanelClient(self.panel),
            self.script,
            self.painter,
            clock=self.clock,
            **kwargs,
        )

    async def start(self):
        self.worker.start(asyncio.ensure_future)
        await self.clock.advance(0)

    def names(self):
        """Return the pages in the order they were seen."""
        result = []
        for upload in self.panel.uploads:
            name = self.painter.names[upload.frames[0]]
            if not result or result[-1] != name:
                result.append(name)
        return result

    def check(self):
        assert self.panel.violations == []
        seen = self.panel.seen(self.clock.now())
        assert flickers(seen, self.painter.names) == []

    @property
    def now_showing(self):
        return self.painter.names[self.panel.showing]


@pytest.fixture
async def rig():
    rigs = []

    async def make(*slots, **kwargs):
        rigs.append(Rig(*slots, **kwargs))
        await rigs[-1].start()
        return rigs[-1]

    yield make
    for item in rigs:
        await item.worker.async_stop()
        item.check()


async def test_pages_rotate_and_each_gets_its_time(rig):
    r = await rig(slot("a", dwell=5), slot("b", dwell=10), slot("c", dwell=5))
    await r.clock.advance(41)
    times = [round(u.at - r.panel.uploads[0].at) for u in r.panel.uploads]
    assert times == [0, 5, 15, 20, 25, 35, 40]
    assert r.names() == ["a", "b", "c", "a", "b", "c", "a"]


async def test_time_on_screen_starts_at_a_successful_push(rig):
    r = await rig()
    r.panel.latency = lambda: r.clock.sleep(1)
    r.script.slots = [slot("a", dwell=5), slot("b", dwell=5)]
    r.worker.wake()
    await r.clock.advance(60)
    gaps = [
        b.at - a.at for a, b in zip(r.panel.uploads, r.panel.uploads[1:], strict=False)
    ]
    assert min(gaps) >= 5


async def test_nothing_is_sent_while_nothing_changes(rig):
    r = await rig(slot("a"))
    await r.clock.advance(3600)
    assert len(r.panel.uploads) == 1
    assert r.painter.drawn == 1


async def test_same_pixels_are_not_sent_again(rig):
    same = MessagePage("same")
    r = await rig(
        Timed("a", same, Style(animate=False), dwell=5.0),
        Timed("b", same, Style(animate=False), dwell=5.0),
    )
    await r.clock.advance(100)
    assert len(r.panel.uploads) == 1


async def test_burst_plays_once_and_rests_on_the_still(rig):
    r = await rig(slot("a", event="1"))
    await r.clock.advance(60)
    assert len(r.panel.uploads) == 5
    assert r.panel.showing in r.painter.stills
    gaps = [
        round(b.at - a.at, 3)
        for a, b in zip(r.panel.uploads, r.panel.uploads[1:], strict=False)
    ]
    assert gaps == [0.5] * 4


async def test_burst_is_never_longer_than_six(rig):
    r = await rig(slot("a", event="1"), burst=20)
    await r.clock.advance(60)
    assert len(r.panel.uploads) == 6
    assert r.panel.showing in r.painter.stills


async def test_page_switch_cancels_a_running_burst(rig):
    """The reported fault: leaving an animated page showed old, new, old, new."""
    r = await rig(slot("a", event="1"), slot("b"))
    await r.clock.advance(0.7)
    assert len(r.panel.uploads) == 2
    r.worker.next_page()
    await r.clock.advance(3)
    assert r.names() == ["a", "b"]
    assert r.now_showing == "b"


async def test_animated_pages_rotating_never_flicker(rig):
    r = await rig(
        slot("a", event="1", dwell=2),
        slot("b", dwell=2),
        slot("c", event="2", dwell=2),
    )
    r.panel.latency = lambda: r.clock.sleep(0.3)
    await r.clock.advance(300)
    assert len(r.panel.uploads) <= 300 + c.PUSH_ALLOWANCE


async def test_newer_value_during_a_burst_ends_on_the_new_value(rig):
    r = await rig(slot("a", "1", event="x"))
    await r.clock.advance(0.7)
    r.script.slots = [slot("a", "2", event="x")]
    r.worker.wake()
    await r.clock.advance(3)
    assert r.painter.pages[r.panel.showing].text == "2"
    assert len(r.panel.uploads) == 5


async def test_many_changes_become_few_pushes(rig):
    """B16: 20 quick changes gave 18 pushes."""
    r = await rig(slot("a", "0"))
    await r.clock.advance(30)
    before = len(r.panel.uploads)
    for number in range(20):
        r.script.slots = [slot("a", str(number))]
        r.worker.wake()
        await r.clock.advance(0.1)
    await r.clock.advance(10)
    assert len(r.panel.uploads) - before <= 2
    assert r.painter.pages[r.panel.showing].text == "19"


async def test_change_during_a_push_is_not_lost(rig):
    """B4."""
    r = await rig(slot("a", "old"))
    await r.clock.advance(30)
    r.panel.latency = lambda: r.clock.sleep(3)
    r.script.slots = [slot("a", "mid")]
    r.worker.wake()
    await r.clock.advance(1)
    r.script.slots = [slot("a", "new")]
    r.worker.wake()
    await r.clock.advance(20)
    assert r.painter.pages[r.panel.showing].text == "new"


async def test_worse_severity_is_shown_at_once(rig):
    r = await rig(slot("a", "1"))
    await r.clock.advance(1)
    r.script.slots = [slot("a", "2", urgency=2)]
    r.worker.wake()
    await r.clock.advance(0.1)
    assert r.painter.pages[r.panel.showing].text == "2"


async def test_failed_push_does_not_skip_a_page(rig):
    """B30."""
    r = await rig(slot("a", dwell=5), slot("b", dwell=5), slot("c", dwell=5))
    await r.clock.advance(4)
    r.panel.offline = True
    await r.clock.advance(3)
    r.panel.offline = False
    await r.clock.advance(6)
    assert r.names()[:2] == ["a", "b"]


async def test_offline_panel_is_left_alone_and_logged_once(rig, caplog):
    """B5: 720 log lines an hour, two attempts every eight seconds."""
    r = await rig(slot("a", "old"), slot("b"))
    r.panel.offline = True
    start = len(r.panel.requests)
    await r.clock.advance(3600)
    assert len(r.panel.requests) - start < 160
    assert r.worker.online is False
    assert caplog.text.count("cannot be reached") == 1
    r.script.slots = [slot("a", "new")]
    r.panel.offline = False
    await r.clock.advance(c.RETRY_MAX + 1)
    assert r.worker.online is True
    assert r.painter.pages[r.panel.showing].text == "new"
    assert caplog.text.count("cannot be reached") == 1


async def test_back_soon_after_a_night_without_power(rig, caplog):
    r = await rig(slot("a"))
    r.panel.offline = True
    await r.clock.advance(10 * 3600)
    changes = []
    r.worker.add_listener(lambda: changes.append(r.worker.online))
    count = len(r.panel.uploads)
    r.panel.offline = False
    await r.clock.advance(30)
    assert len(r.panel.uploads) == count + 1
    assert True in changes
    assert False not in changes
    assert caplog.text.count("cannot be reached") == 1


async def test_panel_that_answers_but_takes_no_pictures_is_logged_once(rig, caplog):
    """A panel that starts up answers questions before it can draw."""
    r = await rig(slot("a"), slot("b"))
    changes = []
    r.worker.add_listener(lambda: changes.append(r.worker.online))
    r.panel.fail_commands = {"Draw/SendHttpGif"}
    await r.clock.advance(600)
    assert caplog.text.count("cannot be reached") == 1
    assert changes.count(False) == 1
    assert len(r.panel.commands("Draw/SendHttpGif")) < 30
    r.panel.fail_commands = set()
    await r.clock.advance(30)
    assert r.worker.online is True


async def test_one_lost_request_is_not_an_outage(rig, caplog):
    r = await rig(slot("a", dwell=5), slot("b", dwell=5))
    r.panel.offline = True
    await r.clock.advance(6)
    r.panel.offline = False
    await r.clock.advance(20)
    assert r.now_showing == "b" or len(r.panel.uploads) > 2
    assert r.worker.online is True
    assert "cannot be reached" not in caplog.text


async def test_new_session_after_a_failure(rig):
    """B21 and B22: ids were guessed after a failure and then ignored."""
    r = await rig(slot("a", dwell=3), slot("b", dwell=3))
    await r.clock.advance(20)
    resets = len(r.panel.commands("Draw/ResetHttpGifId"))
    r.panel.fail_commands = {"Draw/ResetHttpGifId", "Draw/SendHttpGif"}
    await r.clock.advance(20)
    uploads = len(r.panel.uploads)
    r.panel.fail_commands = {"Draw/ResetHttpGifId"}
    await r.clock.advance(300)
    assert len(r.panel.uploads) == uploads, "no picture without a good reset"
    r.panel.fail_commands = set()
    await r.clock.advance(400)
    assert len(r.panel.uploads) > uploads
    assert len(r.panel.commands("Draw/ResetHttpGifId")) > resets


async def test_long_display_never_freezes_the_panel(rig):
    r = await rig(slot("a", event="1", dwell=2), slot("b", dwell=2))
    await r.clock.advance(2000)
    assert len(r.panel.uploads) > 1000
    pushes = [moment for moment, p in r.panel.requests if "PicData" in p]
    assert len(pushes) <= 2000 + c.PUSH_ALLOWANCE


async def test_restarted_panel_gets_its_picture_back(rig):
    r = await rig(slot("a"))
    await r.clock.advance(100)
    r.panel.reboot()
    assert len(r.panel.uploads) == 1
    await r.clock.advance(c.POLL_INTERVAL + 1)
    assert len(r.panel.uploads) == 2


async def test_front_page_shows_and_the_rotation_goes_on(rig):
    r = await rig(slot("a", dwell=20), slot("b", dwell=20))
    await r.clock.advance(5)
    r.script.front = slot("b", "alarm", event="alert:1")
    r.worker.wake()
    await r.clock.advance(1)
    assert r.now_showing == "b"
    assert r.script.front_seen[0][0] == "b"
    await r.clock.advance(30)
    r.script.front = None
    r.worker.wake()
    await r.clock.advance(1)
    assert r.now_showing == "a", "b had its time, so the page after it is next"


async def test_message_returns_to_the_page_it_covered(rig):
    r = await rig(slot("a", dwell=20), slot("b", dwell=20))
    r.script.front = slot("message", event="message:1")
    r.worker.wake()
    await r.clock.advance(15)
    assert r.now_showing == "message"
    r.worker.next_page()
    await r.clock.advance(1)
    assert r.now_showing == "a"
    assert r.names() == ["a", "message", "a"]


async def test_next_page_with_one_page_does_nothing(rig):
    r = await rig(slot("a"))
    r.worker.next_page()
    await r.clock.advance(1)
    r.script.slots = [slot("a"), slot("b")]
    r.worker.wake()
    await r.clock.advance(1)
    assert r.names() == ["a"]


async def test_page_that_disappears_is_replaced_by_the_next(rig):
    r = await rig(slot("a"), slot("b"), slot("c"))
    await r.clock.advance(9)
    assert r.now_showing == "b"
    r.script.slots = [slot("a"), slot("c")]
    r.worker.wake()
    await r.clock.advance(1)
    assert r.now_showing == "c"


async def test_nothing_to_show_gives_the_screen_back_once(rig):
    """B28: the channel was sent again every two minutes."""
    r = await rig(slot("a"))
    r.script.slots = []
    r.worker.wake()
    await r.clock.advance(5)
    assert r.panel.commands("Channel/SetIndex") == []
    await r.clock.advance(3600)
    assert len(r.panel.commands("Channel/SetIndex")) == 1
    assert r.worker.picture is None
    r.script.slots = [slot("a")]
    r.worker.wake()
    await r.clock.advance(1)
    assert len(r.panel.uploads) == 2


async def test_panel_that_does_not_take_the_screen_back(rig, caplog):
    r = await rig()
    r.panel.fail_commands = {"Channel/SetIndex"}
    await r.clock.advance(600)
    assert len(r.panel.commands("Channel/SetIndex")) < 30
    assert caplog.text.count("cannot be reached") == 1
    assert r.worker.online is False
    r.panel.fail_commands = set()
    await r.clock.advance(30)
    assert r.worker.online is True


async def test_screen_off_stops_pushing(rig):
    r = await rig(slot("a", dwell=3), slot("b", dwell=3))
    await r.worker.async_set_screen(False)
    count = len(r.panel.uploads)
    await r.clock.advance(600)
    assert len(r.panel.uploads) == count
    await r.worker.async_set_screen(True)
    await r.clock.advance(1)
    assert len(r.panel.uploads) == count + 1


async def test_screen_switched_on_in_the_app(rig):
    r = await rig(slot("a"))
    await r.worker.async_set_screen(False)
    await r.clock.advance(100)
    r.panel.screen_on = True
    await r.clock.advance(100)
    assert r.worker.screen_on is True
    assert len(r.panel.uploads) == 2


async def test_screen_switched_off_in_the_app(rig):
    r = await rig(slot("a", dwell=3), slot("b", dwell=3))
    r.panel.screen_on = False
    await r.clock.advance(c.POLL_INTERVAL + 1)
    count = len(r.panel.uploads)
    await r.clock.advance(600)
    assert len(r.panel.uploads) == count
    r.panel.screen_on = True
    await r.clock.advance(c.POLL_INTERVAL + 1)
    assert len(r.panel.uploads) > count


async def test_nothing_is_sent_to_a_dark_panel_at_the_start():
    r = Rig(slot("a"))
    r.panel.screen_on = False
    await r.start()
    await r.clock.advance(600)
    assert r.panel.uploads == []
    assert r.worker.online is True
    await r.worker.async_stop()


async def test_screen_off_during_a_poll_is_not_undone(rig):
    r = await rig(slot("a", dwell=3), slot("b", dwell=3))
    r.panel.latency = lambda: r.clock.sleep(0.2)
    while not (
        r.panel.in_flight
        and r.panel.requests[-1][1]["Command"] == "Channel/GetAllConf"
        and len(r.panel.uploads) > 2
    ):
        await r.clock.advance(0.1)
    off = asyncio.ensure_future(r.worker.async_set_screen(False))
    await r.clock.advance(1)
    assert off.done()
    count = len(r.panel.uploads)
    await r.clock.advance(300)
    assert (r.worker.paused, r.worker.screen_on) == (True, False)
    assert len(r.panel.uploads) == count


async def test_brightness_set_during_a_poll_is_not_undone(rig):
    """The light showed the old brightness for a minute."""
    r = await rig(slot("a", dwell=3), slot("b", dwell=3))
    r.panel.latency = lambda: r.clock.sleep(0.2)
    while not (
        r.panel.in_flight
        and r.panel.requests[-1][1]["Command"] == "Channel/GetAllConf"
        and len(r.panel.uploads) > 2
    ):
        await r.clock.advance(0.1)
    dim = asyncio.ensure_future(r.worker.async_set_brightness(20))
    await r.clock.advance(2)
    assert dim.done()
    assert (r.worker.brightness, r.panel.brightness) == (20, 20)


@pytest.mark.parametrize("answers", [True, False])
async def test_screen_off_while_a_page_is_drawn(rig, answers):
    r = await rig(slot("a"))
    await r.clock.advance(20)
    drawn = asyncio.Event()
    good = r.painter

    async def draw(page, style):
        await drawn.wait()
        return await good(page, style)

    r.worker._draw = draw
    r.script.slots = [slot("b")]
    r.worker.wake()
    await settle()
    if answers:
        await r.worker.async_set_screen(False)
    else:
        r.panel.latency = lambda: r.clock.sleep(1)
        off = asyncio.ensure_future(r.worker.async_set_screen(False))
        await settle()
    count = len(r.panel.uploads)
    drawn.set()
    await r.clock.advance(20)
    assert len(r.panel.uploads) == count
    if not answers:
        await off


async def test_failed_screen_off_goes_on(rig):
    r = await rig(slot("a", dwell=3), slot("b", dwell=3))
    r.panel.fail_commands = {"Channel/OnOffScreen"}
    with pytest.raises(c.PixooError):
        await r.worker.async_set_screen(False)
    count = len(r.panel.uploads)
    await r.clock.advance(10)
    assert len(r.panel.uploads) > count


async def test_stop_waits_for_the_request_in_flight(rig):
    r = await rig(slot("a", event="1"))
    r.panel.latency = lambda: r.clock.sleep(1)
    await r.clock.advance(0.6)
    stopping = asyncio.ensure_future(r.worker.async_stop())
    await settle()
    assert not stopping.done()
    await r.clock.advance(5)
    await stopping
    count = len(r.panel.requests)
    await r.clock.advance(60)
    assert len(r.panel.requests) == count
    assert r.panel.last_id == len(r.panel.uploads)


async def test_stop_gives_up_on_a_hanging_request(rig, monkeypatch):
    monkeypatch.setattr(c, "STOP_GRACE", 0.01)
    r = await rig(slot("a"))
    r.panel.latency = asyncio.Event().wait
    r.script.slots = [slot("b")]
    r.worker.wake()
    await settle()
    await asyncio.wait_for(r.worker.async_stop(), 1)


async def test_page_that_cannot_be_drawn_is_skipped(rig, caplog):
    r = await rig(slot("a", dwell=5))
    good = r.painter

    async def draw(page, style):
        if page.title == "bad":
            raise ValueError("broken widget")
        return await good(page, style)

    r.worker._draw = draw
    r.script.slots = [slot("a", dwell=5), slot("bad", dwell=5), slot("b", dwell=5)]
    r.worker.wake()
    await r.clock.advance(60)
    assert set(r.names()) == {"a", "b"}
    assert caplog.text.count("could not draw") == 1


async def test_panel_without_settings_still_shows_pages():
    r = Rig(slot("a"))
    r.panel.fail_commands = {"Channel/GetAllConf"}
    await r.start()
    await r.clock.advance(5)
    assert len(r.panel.uploads) == 1
    await r.worker.async_stop()


async def test_style_change_redraws(rig):
    r = await rig(slot("a"))
    await r.clock.advance(10)
    r.script.slots = [replace(slot("a"), style=Style(animate=False, clock="9:01"))]
    r.worker.wake()
    await r.clock.advance(1)
    assert len(r.panel.uploads) == 2
