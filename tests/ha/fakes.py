"""A clock that only moves when told, and a panel that behaves like a real one."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
from typing import Any

from custom_components.pixoo_claude.client import (
    PICTURE_BYTES,
    PixooClient,
    PixooConnectionError,
)
from custom_components.pixoo_claude.controller import Clock, Frames
from custom_components.pixoo_claude.pixelkit.model import Page, Style

GHOST_S = 5.0
"""How long an old animation keeps showing through."""
FREEZE_AFTER = 300
"""Pictures without a reset after which the panel stops drawing."""


async def settle(rounds: int = 30) -> None:
    """Let every task run until it waits for time or I/O."""
    for _ in range(rounds):
        await asyncio.sleep(0)


class FakeClock(Clock):
    """Time that stands still until `advance` is called."""

    def __init__(self, freezer: Any = None) -> None:
        self.time = 1000.0
        self._freezer = freezer
        self._waiting: list[tuple[float, asyncio.Future[None]]] = []

    def now(self) -> float:
        return self.time

    async def wait(self, event: asyncio.Event, until: float | None) -> None:
        if event.is_set() or (until is not None and until <= self.time):
            await asyncio.sleep(0)
            return
        alarm = asyncio.get_running_loop().create_future()
        entry = (float("inf") if until is None else until, alarm)
        self._waiting.append(entry)
        waiter = asyncio.ensure_future(event.wait())
        try:
            await asyncio.wait({alarm, waiter}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            waiter.cancel()
            if entry in self._waiting:
                self._waiting.remove(entry)

    async def sleep(self, seconds: float) -> None:
        if seconds > 0:
            await self.wait(asyncio.Event(), self.time + seconds)

    def _move_to(self, moment: float) -> None:
        if self._freezer is not None and moment > self.time:
            self._freezer.tick(timedelta(seconds=moment - self.time))
        self.time = max(self.time, moment)

    async def advance(self, seconds: float) -> None:
        """Move on, stopping at every moment somebody waits for."""
        target = self.time + seconds
        await settle()
        while self._waiting:
            entry = min(self._waiting, key=lambda item: item[0])
            if entry[0] > target:
                break
            self._waiting.remove(entry)
            self._move_to(entry[0])
            if not entry[1].done():
                entry[1].set_result(None)
            await settle()
        self._move_to(target)
        await settle()


@dataclass(frozen=True, slots=True)
class Upload:
    """One picture or animation the panel accepted."""

    at: float
    frames: tuple[bytes, ...]
    speed_s: float


class FakePanel:
    """The panel's rules as reported by people who filmed it.

    * It refuses animations, unless told to take them. Then it loops them, and
      after the next picture the old loop shows through for five seconds.
    * It answers "ok" to a picture id that does not rise, and ignores it.
    * It stops drawing after 300 pictures without a reset.
    """

    def __init__(
        self, now: Callable[[], float], *, takes_animations: bool = False
    ) -> None:
        self._now = now
        self._takes_animations = takes_animations
        self.offline = False
        self.latency: Callable[[], Any] | None = None
        self.fail_commands: set[str] = set()
        self.requests: list[tuple[float, dict[str, Any]]] = []
        self.hosts: list[str] = []
        self.violations: list[str] = []
        self.uploads: list[Upload] = []
        self.channel = 0
        self.brightness = 80
        self.screen_on = True
        self.last_id = 0
        self.since_reset = 0
        self._part: list[bytes] = []
        self.in_flight = 0

    # Requests

    async def handle(self, payload: dict[str, Any], host: str = "") -> dict[str, Any]:
        """Answer one request."""
        self.requests.append((self._now(), payload))
        self.hosts.append(host)
        self.in_flight += 1
        if self.in_flight > 1:
            self.violations.append(f"two requests at once: {payload['Command']}")
        try:
            if self.latency is not None:
                await self.latency()
            if self.offline:
                raise PixooConnectionError("fake panel is offline")
            return self._answer(payload)
        finally:
            self.in_flight -= 1

    def _answer(self, payload: dict[str, Any]) -> dict[str, Any]:
        command = payload["Command"]
        if command in self.fail_commands:
            return {"error_code": 1}
        match command:
            case "Draw/ResetHttpGifId":
                self.last_id = 0
                self.since_reset = 0
            case "Draw/GetHttpGifId":
                return {
                    "error_code": 0,
                    "PicId": self.last_id + 1 if self.last_id else 0,
                }
            case "Draw/SendHttpGif":
                return self._picture(payload)
            case "Channel/SetIndex":
                self.channel = payload["SelectIndex"]
            case "Channel/GetIndex":
                return {"error_code": 0, "SelectIndex": self.channel}
            case "Channel/SetBrightness":
                self.brightness = payload["Brightness"]
            case "Channel/OnOffScreen":
                self.screen_on = payload["OnOff"] == 1
            case "Channel/GetAllConf":
                return {
                    "error_code": 0,
                    "Brightness": self.brightness,
                    "LightSwitch": int(self.screen_on),
                }
            case "Device/GetDeviceTime":
                pass
            case _:
                self.violations.append(f"unknown command {command}")
        return {"error_code": 0}

    def _picture(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = base64.b64decode(payload["PicData"], validate=True)
        if len(data) != PICTURE_BYTES or payload["PicWidth"] != 64:
            self.violations.append("wrong picture size")
            return {"error_code": 1}
        number = payload["PicNum"]
        if number > 1 and not self._takes_animations:
            self.violations.append(f"animation with {number} frames")
            return {"error_code": 1}
        if payload["PicOffset"] == 0:
            if payload["PicID"] <= self.last_id:
                self.violations.append(
                    f"id {payload['PicID']} does not rise above {self.last_id}"
                )
                return {"error_code": 0}
            self._part = []
        self.last_id = payload["PicID"]
        self._part.append(data)
        self.since_reset += 1
        if self.since_reset > FREEZE_AFTER:
            self.violations.append("frozen: too many pictures without a reset")
            return {"error_code": 0}
        if len(self._part) == number:
            self.uploads.append(
                Upload(self._now(), tuple(self._part), payload["PicSpeed"] / 1000)
            )
        return {"error_code": 0}

    def reboot(self) -> None:
        """Forget the picture and the ids."""
        self.last_id = 0
        self.since_reset = 0

    # What a person in front of the panel sees

    @property
    def showing(self) -> bytes:
        """Return the picture that was sent last."""
        return self.uploads[-1].frames[-1]

    def seen(self, until: float) -> list[tuple[float, bytes]]:
        """Return every picture that was visible, with the time it appeared."""
        result: list[tuple[float, bytes]] = []
        for index, upload in enumerate(self.uploads):
            end = until
            if index + 1 < len(self.uploads):
                end = self.uploads[index + 1].at
            old = self.uploads[index - 1] if index else None
            moment, step = upload.at, 0
            while moment < end:
                ghost = (
                    old is not None
                    and len(old.frames) > 1
                    and moment < upload.at + GHOST_S
                    and step % 2 == 1
                )
                if ghost and old is not None:
                    result.append((moment, old.frames[-1]))
                    moment += old.speed_s
                elif old is not None and len(old.frames) > 1:
                    result.append((moment, upload.frames[0]))
                    moment += old.speed_s
                    if moment >= upload.at + GHOST_S:
                        break
                elif len(upload.frames) > 1:
                    result.append((moment, upload.frames[step % len(upload.frames)]))
                    moment += upload.speed_s
                else:
                    result.append((moment, upload.frames[0]))
                    break
                step += 1
        return result

    def commands(self, name: str) -> list[dict[str, Any]]:
        """Return the requests with this command."""
        return [payload for _, payload in self.requests if payload["Command"] == name]


class PanelClient(PixooClient):
    """The real client, talking to a fake panel without a network."""

    def __init__(self, panel: FakePanel) -> None:
        super().__init__(None, "192.0.2.1")  # type: ignore[arg-type]
        self._panel = panel

    async def _post(
        self, payload: dict[str, Any], request_timeout: float
    ) -> dict[str, Any]:
        return await self._panel.handle(payload)


class Painter:
    """Draws every page as a unique picture and remembers which is which."""

    def __init__(self, burst: int = 4) -> None:
        self.burst = burst
        self.names: dict[bytes, str] = {}
        self.pages: dict[bytes, Page] = {}
        self.stills: set[bytes] = set()
        self.drawn = 0

    async def __call__(self, page: Page, style: Style) -> Frames:
        self.drawn += 1
        still = self._picture(page, style, "still")
        self.stills.add(still)
        return Frames(
            still,
            tuple(
                self._picture(page, style, f"burst {number}")
                for number in range(self.burst if style.animate else 0)
            ),
        )

    def _picture(self, page: Page, style: Style, phase: str) -> bytes:
        seed = hashlib.sha256(repr((page, style, phase)).encode()).digest()
        picture = seed * (PICTURE_BYTES // len(seed))
        self.names[picture] = page.title
        self.pages[picture] = page
        return picture


def flickers(
    seen: list[tuple[float, bytes]], names: dict[bytes, str], shortest: float = 1.5
) -> list[float]:
    """Return when a page came back after another one was visible only briefly."""
    changes: list[tuple[float, str]] = []
    for moment, picture in seen:
        name = names[picture]
        if not changes or changes[-1][1] != name:
            changes.append((moment, name))
    return [
        changes[index][0]
        for index in range(2, len(changes))
        if changes[index][1] == changes[index - 2][1]
        and changes[index][0] - changes[index - 1][0] < shortest
    ]


def at(hour: int, minute: int = 0) -> datetime:
    """Return a fixed day in UTC at this time."""
    return datetime.fromisoformat(f"2026-12-01T{hour:02d}:{minute:02d}:00+00:00")
