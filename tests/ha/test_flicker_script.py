"""The script for a real panel, tried on the fake one."""

import asyncio
import importlib.util
from itertools import pairwise
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

from .fakes import FakePanel, flickers

SCRIPT = Path(__file__).parents[2] / "scripts" / "flicker_test.py"
spec = importlib.util.spec_from_file_location("flicker_test", SCRIPT)
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


class Bench:
    def __init__(self):
        self.time = 100.0
        self.fake = FakePanel(lambda: self.time, takes_animations=True)
        self.fake.channel = 3
        self.questions = []
        self.panel = script.Panel(self.send, lambda: self.time, self.sleep)

    def send(self, payload):
        self.fake.requests.append((self.time, payload))
        return self.fake._answer(payload)

    def sleep(self, seconds):
        self.time += seconds

    def ask(self, question):
        self.questions.append(question)
        return "yes"

    def flickers(self):
        """Return the moments at which a colour came back."""
        names = {
            frame: str(tuple(frame[:3])) + str(hash(frame))
            for upload in self.fake.uploads
            for frame in upload.frames
        }
        return flickers(self.fake.seen(self.time), names, shortest=0.6)


@pytest.fixture
def bench():
    result = Bench()
    yield result
    assert result.fake.violations == []
    pushes = [moment for moment, p in result.fake.requests if "PicData" in p]
    gaps = [b - a for a, b in pairwise(pushes)]
    assert all(gap >= script.PART_GAP - 1e-6 for gap in gaps)
    if pushes:
        assert len(pushes) / (result.time - pushes[0]) <= 1, "one a second on average"


def test_old_behaviour_flickers(bench):
    script.old_behaviour(bench.panel, 3)
    after_blue = [
        moment
        for moment, frame in bench.fake.seen(bench.time)
        if frame[:3] == bytes(script.GREEN)
        and any(0 < moment - u.at < 5 for u in bench.fake.uploads if len(u.frames) == 1)
    ]
    assert len(after_blue) >= 3
    assert bench.flickers()


def test_new_behaviour_and_rotation_do_not(bench):
    script.new_behaviour(bench.panel, 3)
    blue = [u for u in bench.fake.uploads if u.frames[0][:3] == bytes(script.BLUE)]
    assert len(blue) == 3
    assert all(len(upload.frames) == 1 for upload in bench.fake.uploads)
    seen = [frame[:3] for _, frame in bench.fake.seen(bench.time)]
    colours = [bytes(script.RED), bytes(script.GREEN), bytes(script.RED)]
    assert seen == [*colours, bytes(script.BLUE)] * 3
    count = len(bench.fake.uploads)
    script.rotation(bench.panel, 4)
    pages = [upload.frames[0] for upload in bench.fake.uploads[count:]]
    assert len(set(pages)) == 10
    assert pages == pages[:10] * 4


def test_all_parts_with_the_channel_put_back(bench, capsys):
    assert script.run(bench.panel, 1, bench.ask)
    assert len(bench.questions) == 4
    assert bench.fake.requests[-1][1] == {
        "Command": "Channel/SetIndex",
        "SelectIndex": 3,
    }
    text = capsys.readouterr().out
    for title, _, watch_for in script.ARMS:
        assert title in text
        assert watch_for in text


def test_nothing_is_drawn_without_a_yes(bench):
    assert not script.run(bench.panel, 1, lambda question: "")
    assert [p["Command"] for _, p in bench.fake.requests] == ["Channel/GetIndex"]


def test_channel_comes_back_after_a_stop(bench):
    def stop(question):
        if len(bench.fake.uploads) > 1:
            raise KeyboardInterrupt
        return "yes"

    with pytest.raises(KeyboardInterrupt):
        script.run(bench.panel, 1, stop)
    assert bench.fake.requests[-1][1]["Command"] == "Channel/SetIndex"


async def test_command_line_over_http(socket_enabled, monkeypatch, capsys):
    fake = FakePanel(lambda: 0.0, takes_animations=True)

    async def post(request):
        return web.json_response(await fake.handle(await request.json()))

    app = web.Application()
    app.router.add_post("/post", post)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    monkeypatch.setattr("builtins.input", lambda question: "yes")
    monkeypatch.setattr(
        script.Panel.__init__, "__defaults__", (lambda: 0.0, lambda s: 0)
    )
    host = f"127.0.0.1:{server.port}"
    result = await asyncio.to_thread(
        script.main, [host, "--only", "2", "--repeats", "1"]
    )
    assert result == 0, capsys.readouterr().out
    assert len(fake.uploads) == 4
    assert fake.violations == []
    await server.close()
    assert await asyncio.to_thread(script.main, [host]) == 1
    assert "did not do what was asked" in capsys.readouterr().out
