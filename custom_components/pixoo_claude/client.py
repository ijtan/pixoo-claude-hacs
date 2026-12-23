"""Async client for the Divoom Pixoo 64 local HTTP API.

The panel rules this client keeps, so that nobody else has to:

* One request at a time.
* Only single pictures (``PicNum`` 1). An uploaded animation loops for ever and
  shows through the next picture for a few seconds, which looks like flicker.
* ``PicID`` always rises. The panel answers "ok" to a low id and ignores it.
* The id is reset at the start of a session and every 32 pictures. Without a
  reset the panel stops drawing after about 300.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import re
from typing import Any

import aiohttp
from yarl import URL

PUSHES_PER_SESSION = 32
PICTURE_BYTES = 64 * 64 * 3
REQUEST_TIMEOUT = 15.0
PROBE_TIMEOUT = 8.0

_HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?(:\d{1,5})?")


class PixooError(Exception):
    """The panel did not do what was asked."""


class PixooConnectionError(PixooError):
    """The panel did not answer."""


class PixooResponseError(PixooError):
    """The panel answered with an error or with something unreadable."""


@dataclass(frozen=True, slots=True)
class PanelInfo:
    """Settings the panel reports about itself. None when it does not say."""

    brightness: int | None = None
    screen_on: bool | None = None


def panel_url(host: str) -> URL:
    """Return the command address of a panel, or raise ValueError."""
    host = host.strip()
    if not _HOST.fullmatch(host):
        raise ValueError(f"Not a host name or IP address: {host!r}")
    return URL(f"http://{host}/post")


class PixooClient:
    """Talks to one panel."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        *,
        request_timeout: float = REQUEST_TIMEOUT,
    ) -> None:
        """Prepare a client. Nothing is sent yet."""
        self._http = session
        self._url = panel_url(host)
        self._timeout = request_timeout
        self._lock = asyncio.Lock()
        self._last_id: int | None = None
        self._pushes = 0

    def end_session(self) -> None:
        """Forget the picture id. The next push starts a new session."""
        self._last_id = None

    async def async_probe(self) -> None:
        """Check that a panel answers."""
        async with self._lock:
            await self._command("Device/GetDeviceTime", request_timeout=PROBE_TIMEOUT)

    async def async_push(self, picture: bytes) -> None:
        """Show one 64x64 RGB picture."""
        if len(picture) != PICTURE_BYTES:
            raise ValueError(f"Expected {PICTURE_BYTES} bytes, got {len(picture)}")
        data = base64.b64encode(picture).decode("ascii")
        async with self._lock:
            if self._last_id is None or self._pushes >= PUSHES_PER_SESSION:
                await self._start_session()
            assert self._last_id is not None
            next_id = self._last_id + 1
            try:
                await self._command(
                    "Draw/SendHttpGif",
                    PicNum=1,
                    PicWidth=64,
                    PicOffset=0,
                    PicID=next_id,
                    PicSpeed=1000,
                    PicData=data,
                )
            except BaseException:
                # The panel may or may not have taken the id, so start over.
                self._last_id = None
                raise
            self._last_id = next_id
            self._pushes += 1

    async def async_picture_lost(self) -> bool:
        """Return True when the panel restarted or was reset by someone else."""
        async with self._lock:
            if self._last_id is None:
                return True
            # The panel reports the next id. A higher one is from another sender,
            # and ours would be ignored until they caught up.
            panel_id = await self._read_id()
            if not self._last_id <= panel_id <= self._last_id + 1:
                self._last_id = None
                return True
            return False

    async def async_get_info(self) -> PanelInfo:
        """Read brightness and whether the screen is on."""
        async with self._lock:
            reply = await self._command("Channel/GetAllConf")
        brightness = reply.get("Brightness")
        switch = reply.get("LightSwitch")
        return PanelInfo(
            brightness=(
                max(0, min(100, brightness)) if isinstance(brightness, int) else None
            ),
            screen_on=switch == 1 if isinstance(switch, int) else None,
        )

    async def async_set_brightness(self, percent: int) -> None:
        """Set the brightness, 0 to 100."""
        async with self._lock:
            await self._command(
                "Channel/SetBrightness", Brightness=max(0, min(100, percent))
            )

    async def async_set_screen(self, on: bool) -> None:
        """Turn the screen on or off."""
        async with self._lock:
            await self._command("Channel/OnOffScreen", OnOff=1 if on else 0)

    async def async_set_channel(self, index: int) -> None:
        """Give the screen to one of the panel's own channels."""
        async with self._lock:
            await self._command("Channel/SetIndex", SelectIndex=index)

    async def _start_session(self) -> None:
        """Reset the picture id and read it back. Both must succeed."""
        self._last_id = None
        await self._command("Draw/ResetHttpGifId")
        # The panel reports the id it expects next, or 0 straight after a reset.
        self._last_id = max(1, await self._read_id()) - 1
        self._pushes = 0

    async def _read_id(self) -> int:
        reply = await self._command("Draw/GetHttpGifId")
        try:
            return int(reply["PicId"])
        except (KeyError, TypeError, ValueError) as err:
            raise PixooResponseError("The panel sent no picture id") from err

    async def _command(
        self, command: str, *, request_timeout: float | None = None, **fields: Any
    ) -> dict[str, Any]:
        """Send one command and return the checked reply. Needs the lock."""
        reply = await self._post(
            {"Command": command, **fields}, request_timeout or self._timeout
        )
        code = reply.get("error_code", 0)
        if code != 0:
            raise PixooResponseError(f"{command} failed with error_code {code}")
        return reply

    async def _post(
        self, payload: dict[str, Any], request_timeout: float
    ) -> dict[str, Any]:
        """Do the HTTP request."""
        command = payload["Command"]
        try:
            async with self._http.post(
                self._url,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=request_timeout),
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise PixooResponseError(f"{command}: HTTP {response.status}")
                reply = await response.json(content_type=None)
        except TimeoutError as err:
            raise PixooConnectionError(f"{command}: no answer in time") from err
        except aiohttp.ClientError as err:
            raise PixooConnectionError(f"{command}: {err}") from err
        except ValueError as err:
            raise PixooResponseError(f"{command}: the reply is not JSON") from err
        if not isinstance(reply, dict):
            raise PixooResponseError(f"{command}: unexpected reply")
        return reply
