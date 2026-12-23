"""The client against a real HTTP server that keeps the panel's rules."""

import asyncio

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
import pytest

from custom_components.pixoo_claude.client import (
    PICTURE_BYTES,
    PixooClient,
    PixooConnectionError,
    PixooResponseError,
    panel_url,
)

from .fakes import FakePanel

PICTURE = bytes(PICTURE_BYTES)


@pytest.fixture
async def served(socket_enabled):
    """Return a fake panel behind HTTP, and a client for it."""
    panel = FakePanel(lambda: 0.0)
    panel.raw = None

    async def post(request: web.Request) -> web.Response:
        if panel.raw is not None:
            return panel.raw()
        return web.json_response(
            await panel.handle(await request.json()), content_type="text/html"
        )

    app = web.Application()
    app.router.add_post("/post", post)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    async with ClientSession() as session:
        yield panel, PixooClient(session, f"127.0.0.1:{server.port}")
    await server.close()


async def test_pictures_get_rising_ids_and_regular_resets(served):
    panel, client = served
    for _ in range(100):
        await client.async_push(PICTURE)
    assert panel.violations == []
    assert len(panel.uploads) == 100
    assert len(panel.commands("Draw/ResetHttpGifId")) == 4
    assert all(p["PicNum"] == 1 for p in panel.commands("Draw/SendHttpGif"))


async def test_requests_wait_for_each_other(served):
    """B32: brightness could land between two frames."""
    panel, client = served
    panel.latency = lambda: asyncio.sleep(0.005)
    await asyncio.gather(
        client.async_push(PICTURE),
        client.async_set_brightness(40),
        client.async_push(PICTURE),
        client.async_set_screen(True),
        client.async_get_info(),
    )
    assert panel.violations == []
    assert len(panel.uploads) == 2


async def test_failed_reset_sends_no_picture(served):
    """B21."""
    panel, client = served
    panel.fail_commands = {"Draw/ResetHttpGifId"}
    with pytest.raises(PixooResponseError):
        await client.async_push(PICTURE)
    assert panel.commands("Draw/SendHttpGif") == []
    panel.fail_commands = set()
    await client.async_push(PICTURE)
    assert panel.violations == []


async def test_session_starts_over_after_a_failed_picture(served):
    panel, client = served
    await client.async_push(PICTURE)
    panel.fail_commands = {"Draw/SendHttpGif"}
    with pytest.raises(PixooResponseError):
        await client.async_push(PICTURE)
    panel.fail_commands = set()
    await client.async_push(PICTURE)
    assert len(panel.commands("Draw/ResetHttpGifId")) == 2
    assert panel.violations == []


async def test_lost_picture_is_noticed(served):
    panel, client = served
    for _ in range(3):
        await client.async_push(PICTURE)
    assert await client.async_picture_lost() is False
    panel.reboot()
    assert await client.async_picture_lost() is True
    await client.async_push(PICTURE)
    assert panel.violations == []


async def test_another_sender_is_noticed(served):
    """Its high id made the panel ignore the next 32 pictures."""
    panel, client = served
    await client.async_push(PICTURE)
    panel.last_id = 50
    assert await client.async_picture_lost() is True
    await client.async_push(PICTURE)
    assert panel.violations == []
    assert len(panel.uploads) == 2


async def test_settings(served):
    panel, client = served
    await client.async_set_brightness(140)
    await client.async_set_screen(False)
    info = await client.async_get_info()
    assert (info.brightness, info.screen_on) == (100, False)
    await client.async_set_channel(1)
    assert panel.channel == 1
    await client.async_probe()


@pytest.mark.parametrize(
    "answer",
    [
        lambda: web.Response(text="<html>not json"),
        lambda: web.Response(text="[]", content_type="application/json"),
        lambda: web.Response(status=500),
        lambda: web.Response(status=302, headers={"Location": "http://192.0.2.9/"}),
        lambda: web.Response(body=b"\xff\xfe\x00"),
    ],
)
async def test_strange_answers_are_typed_errors(served, answer):
    """B20: a reply that is not JSON raised ValueError."""
    panel, client = served
    panel.raw = answer
    with pytest.raises(PixooResponseError):
        await client.async_probe()


async def test_silence_and_refusal_are_connection_errors(served):
    panel, client = served
    panel.latency = lambda: asyncio.sleep(1)
    client._timeout = 0.05
    with pytest.raises(PixooConnectionError):
        await client.async_set_brightness(1)
    async with ClientSession() as session:
        with pytest.raises(PixooConnectionError):
            await PixooClient(session, "127.0.0.1:9").async_probe()


async def test_wrong_picture_size(served):
    _, client = served
    with pytest.raises(ValueError, match="bytes"):
        await client.async_push(b"123")


@pytest.mark.parametrize("host", ["192.0.2.1", "pixoo.local", "Pixoo-64.lan:8080"])
def test_good_hosts(host):
    assert panel_url(f" {host} ").path == "/post"


@pytest.mark.parametrize(
    "host", ["", "http://192.0.2.1", "192.0.2.1/x", "a b", "a@b", "host:port", "-"]
)
def test_bad_hosts(host):
    with pytest.raises(ValueError, match="Not a host"):
        panel_url(host)
