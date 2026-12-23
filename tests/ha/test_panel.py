"""The fake panel must show the faults it is meant to catch."""

import base64

from custom_components.pixoo_claude.pixelkit.model import MessagePage, Style

from .fakes import FakePanel, Painter, flickers


class Time:
    now = 0.0


def _send(panel, picture, pic_id, number=1, offset=0, speed=500):
    return panel._answer(
        {
            "Command": "Draw/SendHttpGif",
            "PicNum": number,
            "PicWidth": 64,
            "PicOffset": offset,
            "PicID": pic_id,
            "PicSpeed": speed,
            "PicData": base64.b64encode(picture).decode(),
        }
    )


async def test_leaving_an_uploaded_animation_flickers():
    """This is what version 1 did, and what the user saw."""
    time = Time()
    panel = FakePanel(lambda: time.now, takes_animations=True)
    painter = Painter()
    old = await painter(MessagePage("old"), Style())
    new = await painter(MessagePage("new"), Style())
    _send(panel, old.still, 1, number=2, offset=0)
    _send(panel, old.burst[0], 1, number=2, offset=1)
    time.now = 8.0
    _send(panel, new.still, 2)
    assert not panel.violations
    assert len(flickers(panel.seen(20), painter.names)) >= 3


async def test_single_pictures_do_not_flicker():
    time = Time()
    panel = FakePanel(lambda: time.now)
    painter = Painter()
    for number, name in enumerate(("a", "b", "a", "b"), 1):
        time.now = number * 2.0
        _send(panel, (await painter(MessagePage(name), Style())).still, number)
    assert len(panel.seen(20)) == 4
    assert flickers(panel.seen(20), painter.names) == []


async def test_two_writers_flicker():
    time = Time()
    panel = FakePanel(lambda: time.now)
    painter = Painter()
    for number, name in enumerate(("old", "new", "old", "new"), 1):
        time.now = number * 0.5
        _send(panel, (await painter(MessagePage(name), Style())).still, number)
    assert flickers(panel.seen(20), painter.names)


async def test_rules_are_enforced():
    panel = FakePanel(lambda: 0.0)
    picture = bytes(64 * 64 * 3)
    assert _send(panel, picture, 5, number=2)["error_code"] == 1
    assert _send(panel, picture, 5)["error_code"] == 0
    assert _send(panel, picture, 5)["error_code"] == 0
    assert len(panel.uploads) == 1, "a low id is ignored without an error"
    for number in range(6, 400):
        _send(panel, picture, number)
    assert len(panel.uploads) == 300, "the panel freezes when it is never reset"
