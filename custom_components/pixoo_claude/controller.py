"""The one worker that drives a panel.

Nothing else sends pictures. Everybody else only calls :meth:`Controller.wake`;
the worker then asks for the newest scene and decides what to send. Waiting is
done through a clock object, so tests can run hours of display time at once.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
import logging
import time
from typing import Any, Protocol

from .client import PanelInfo, PixooClient, PixooError, PixooResponseError
from .const import CHANNEL_CLOUD
from .models import Scene, Slot
from .pixelkit.model import Page, Style

_LOGGER = logging.getLogger(__name__)

FRAME_GAP = 0.5
"""Shortest time between the starts of two pushes."""
UPDATE_GAP = 5.0
"""Shortest time between two pushes that only change a value on the same page."""
MAX_BURST = 6
"""Pictures in one animation, the resting picture included."""
PUSH_ALLOWANCE = 8.0
"""Pushes that may be saved up. They come back at one per second."""
IDLE_GRACE = 10.0
"""How long there must be nothing to show before the panel is handed back."""
POLL_INTERVAL = 60.0
RETRY_FIRST = 5.0
RETRY_MAX = 25.0
"""A panel that gets its power back shows a page again within half a minute."""
STOP_GRACE = 3.0


class Clock:
    """Real time."""

    def now(self) -> float:
        """Return a time in seconds that never goes back."""
        return time.monotonic()

    async def wait(self, event: asyncio.Event, until: float | None) -> None:
        """Wait for the event, but not longer than the given time."""
        try:
            async with asyncio.timeout(
                None if until is None else max(0.0, until - self.now())
            ):
                await event.wait()
        except TimeoutError:
            pass


class SceneSource(Protocol):
    """Where the worker gets its pages."""

    def scene(self, now: float) -> Scene:
        """Return what is worth showing."""

    def page_shown(self, key: str, now: float) -> None:
        """Hear that another page, or the front page, is now on the panel."""

    def front_shown(self, key: str, now: float) -> None:
        """Hear that the front page is on the panel."""

    def dismiss_front(self) -> None:
        """Drop the front page."""


@dataclass(frozen=True, slots=True)
class Frames:
    """A drawn page as raw RGB."""

    still: bytes
    burst: tuple[bytes, ...] = ()


type DrawPage = Callable[[Page, Style], Awaitable[Frames]]


class Controller:
    """Shows scenes on one panel."""

    def __init__(
        self,
        client: PixooClient,
        source: SceneSource,
        draw: DrawPage,
        *,
        name: str = "Pixoo",
        clock: Clock | None = None,
        paused: bool = False,
    ) -> None:
        """Prepare the worker without starting it."""
        self._client = client
        self._source = source
        self._draw = draw
        self._name = name
        self._clock = clock or Clock()

        self._wake = asyncio.Event()
        self._stopping = False
        self._task: asyncio.Task[None] | None = None
        self._listeners: list[Callable[[], None]] = []

        # Panel state
        self.online: bool | None = None
        self.brightness: int | None = None
        self.screen_on: bool | None = None
        self.paused = paused
        self._screen_commands = 0
        self._failures = 0
        self._retry_at = 0.0
        self._poll_at = 0.0

        # Push budget
        self._last_push = float("-inf")
        self._tokens = PUSH_ALLOWANCE
        self._tokens_at = self._clock.now()

        # What is on the panel
        self.picture: bytes | None = None
        self.page_key: str | None = None
        self._on_panel: bytes | None = None
        self._playing: deque[bytes] = deque()
        self._only_values = False
        self._shown: Slot | None = None
        self._shown_at = 0.0
        self._handed_over = False
        self._idle_since: float | None = None

        # Rotation
        self._turn_key: str | None = None
        self._turn_index = 0
        self._skip = False

        self._drawn: tuple[Page, Style, Frames] | None = None
        self._broken: set[str] = set()

    # Life cycle

    def start(
        self, create_task: Callable[[Coroutine[Any, Any, None]], asyncio.Task[None]]
    ) -> None:
        """Start the worker."""
        self._task = create_task(self.async_run())

    async def async_stop(self) -> None:
        """Stop the worker. When this returns, nothing is being sent."""
        self._stopping = True
        self._wake.set()
        if self._task is None or self._task.done():
            return
        # Let the request in flight finish, so the panel gets no half picture.
        _, pending = await asyncio.wait({self._task}, timeout=STOP_GRACE)
        if pending:
            self._task.cancel()
            await asyncio.wait({self._task})

    def wake(self) -> None:
        """Look at the scene again."""
        self._wake.set()

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call the listener when the picture or the panel state changes."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    def describe(self) -> dict[str, Any]:
        """Return the state of the worker for diagnostics."""
        return {
            "online": self.online,
            "paused": self.paused,
            "failures_in_a_row": self._failures,
            "brightness": self.brightness,
            "screen_on": self.screen_on,
            "page": self.page_key,
            "handed_over": self._handed_over,
        }

    # Commands

    def next_page(self) -> None:
        """Go to the next page now."""
        shown = self._shown
        self._source.dismiss_front()
        # A message was on top of the rotation, so the page under it is next.
        self._skip = shown is None or shown.key == self._turn_key
        self.wake()

    async def async_set_brightness(self, percent: int) -> None:
        """Set the brightness."""
        await self._client.async_set_brightness(percent)
        self.brightness = percent
        self._notify()

    async def async_set_screen(self, on: bool) -> None:
        """Turn the screen on or off. While it is off, nothing is pushed."""
        before = self.paused
        # Before the command goes out, so that no picture can follow it.
        self.paused = before or not on
        self._screen_commands += 1
        try:
            await self._client.async_set_screen(on)
        except PixooError:
            self.paused = before
            raise
        self.screen_on = on
        self.paused = not on
        self._on_panel = None
        self._notify()
        self.wake()

    # The worker

    async def async_run(self) -> None:
        """Run until stopped."""
        while not self._stopping:
            self._wake.clear()
            try:
                until = await self._step()
            except PixooError as err:
                until = self._went_wrong(err)
            except Exception:
                _LOGGER.exception("%s: the display worker hit an error", self._name)
                until = self._clock.now() + RETRY_FIRST
            if not self._stopping:
                await self._clock.wait(self._wake, until)

    async def _step(self) -> float:
        """Do at most one thing with the panel. Return when to look again."""
        now = self._clock.now()
        if now < self._retry_at:
            return self._retry_at

        if not self._playing and now >= self._poll_at:
            await self._poll()
            now = self._clock.now()
        if self.paused or self._stopping:
            self._came_through()
            return self._poll_at

        scene = self._source.scene(now)
        slot = self._choose(scene, now)
        if slot is None:
            return min(
                await self._show_nothing(now), scene.next_change or self._poll_at
            )
        self._idle_since = None

        frames = await self._frames(slot)
        if self._stopping or self.paused:
            return now
        if frames is None:
            # Drawing failed. Give the page its time so the others still come.
            self._came_through()
            self._playing.clear()
            if self._is_new(slot):
                self._remember(slot, scene, now)
                return now
        else:
            self._plan(slot, frames, scene, now)
            if self._playing:
                due = self._push_due(slot, now)
                if due <= now:
                    await self._push(slot, frames, scene)
                    return self._clock.now()
                return due

        deadlines = [self._poll_at]
        if scene.next_change is not None:
            deadlines.append(scene.next_change)
        if len(scene.slots) > 1 and scene.front is None:
            deadlines.append(self._shown_at + slot.dwell)
        return max(min(deadlines), now + 0.05)

    def _choose(self, scene: Scene, now: float) -> Slot | None:
        """Pick the page for this moment."""
        if scene.front is not None:
            return scene.front
        slots = scene.slots
        if not slots:
            return None
        if len(slots) == 1:
            self._skip = False
        keys = [slot.key for slot in slots]
        if self._turn_key not in keys:
            # The page went away. Its place now holds the one that followed it.
            self._skip = False
            return slots[self._turn_index % len(slots)]
        index = keys.index(self._turn_key)
        time_is_up = (
            self._shown is not None
            and self._shown.key == self._turn_key
            and now - self._shown_at >= slots[index].dwell
        )
        if self._skip or time_is_up:
            index = (index + 1) % len(slots)
        return slots[index]

    def _is_new(self, slot: Slot) -> bool:
        """Return True when showing this slot starts a new visit."""
        shown = self._shown
        return (
            shown is None
            or shown.key != slot.key
            or slot.event not in ("", shown.event)
        )

    def _plan(self, slot: Slot, frames: Frames, scene: Scene, now: float) -> None:
        """Decide which pictures still have to go out."""
        if self._is_new(slot):
            burst = frames.burst[: MAX_BURST - 1]
            if self._allowance(now) < len(burst) + 1:
                burst = ()
            self._playing = deque((*burst, frames.still))
            self._only_values = False
            if not burst and frames.still == self._on_panel:
                self._playing.clear()
                self._remember(slot, scene, now)
        elif self._playing and not self._only_values:
            # Same page, newer values: finish the burst on the newest picture.
            self._playing[-1] = frames.still
        elif frames.still == self._on_panel:
            self._playing.clear()
        else:
            self._playing = deque((frames.still,))
            self._only_values = True

    def _push_due(self, slot: Slot, now: float) -> float:
        """Return the earliest time for the next push."""
        due = self._last_push + FRAME_GAP
        if (
            self._only_values
            and self._on_panel is not None
            and self._shown is not None
            and slot.urgency <= self._shown.urgency
        ):
            due = self._last_push + UPDATE_GAP
        tokens = self._allowance(now)
        if tokens < 1:
            due = max(due, now + 1 - tokens)
        return due

    async def _push(self, slot: Slot, frames: Frames, scene: Scene) -> None:
        """Send the next picture and take note of what is now on the panel."""
        started = self._clock.now()
        self._tokens = self._allowance(started) - 1
        self._last_push = started
        picture = self._playing[0]
        await self._client.async_push(picture)
        self._came_through()
        self._playing.popleft()
        self._on_panel = picture
        self._handed_over = False
        if self._is_new(slot):
            self._remember(slot, scene, self._clock.now())
        else:
            self._shown = slot
        if self.picture != frames.still or self.page_key != slot.key:
            self.picture = frames.still
            self.page_key = slot.key
            self._notify()

    def _remember(self, slot: Slot, scene: Scene, now: float) -> None:
        """Start the time of a page that is now on the panel, and move the rotation."""
        self._shown = slot
        self._shown_at = now
        self._source.page_shown(slot.key, now)
        if scene.front is not None:
            self._source.front_shown(slot.key, now)
        for index, other in enumerate(scene.slots):
            if other.key == slot.key:
                self._turn_key = slot.key
                self._turn_index = index
                self._skip = False
                break

    async def _show_nothing(self, now: float) -> float:
        """Give the screen back to the panel, once."""
        if self._idle_since is None:
            self._idle_since = now
        due = self._idle_since + IDLE_GRACE
        if self._handed_over or now < due:
            self._came_through()
            return self._poll_at if self._handed_over else due
        await self._client.async_set_channel(CHANNEL_CLOUD)
        self._came_through()
        self._handed_over = True
        self._playing.clear()
        self._on_panel = None
        self._shown = None
        self.picture = None
        self.page_key = None
        self._notify()
        return self._poll_at

    async def _frames(self, slot: Slot) -> Frames | None:
        """Draw a page, or reuse the drawing when nothing changed."""
        if self._drawn is not None and self._drawn[:2] == (slot.page, slot.style):
            return self._drawn[2]
        try:
            frames = await self._draw(slot.page, slot.style)
        except Exception:
            if slot.key not in self._broken:
                self._broken.add(slot.key)
                _LOGGER.exception("%s: could not draw a page", self._name)
            return None
        self._drawn = (slot.page, slot.style, frames)
        return frames

    def _allowance(self, now: float) -> float:
        """Return how many pushes may go out now."""
        self._tokens = min(
            PUSH_ALLOWANCE, self._tokens + max(0.0, now - self._tokens_at)
        )
        self._tokens_at = now
        return self._tokens

    # Panel health

    async def _poll(self) -> None:
        """Read the panel's settings and notice a restart.

        This does not end an outage by itself: a panel that is starting up may
        answer this and still refuse pictures.
        """
        commands = self._screen_commands
        known = self.brightness
        try:
            info = await self._client.async_get_info()
        except PixooResponseError:
            info = PanelInfo()
        if self._on_panel is not None and await self._client.async_picture_lost():
            self._on_panel = None
        self._poll_at = self._clock.now() + POLL_INTERVAL
        brightness = self.brightness
        if info.brightness is not None and brightness == known:
            brightness = info.brightness  # unless we set another one meanwhile
        screen_on = self.screen_on
        if info.screen_on is not None and commands == self._screen_commands:
            # It may have been switched in the Divoom app. An answer from before
            # a command of ours is out of date.
            screen_on = info.screen_on
            if self.paused is screen_on:
                self.paused = not screen_on
                self._playing.clear()
                self._on_panel = None
        if (brightness, screen_on) != (self.brightness, self.screen_on):
            self.brightness = brightness
            self.screen_on = screen_on
            self._notify()

    def _came_through(self) -> None:
        self._failures = 0
        self._retry_at = 0.0
        if self.online is not True:
            if self.online is False:
                _LOGGER.info("%s: the panel is back", self._name)
            self.online = True
            self._notify()

    def _went_wrong(self, err: PixooError) -> float:
        """Back off, and start over with the newest page when it is over."""
        self._client.end_session()
        self._playing.clear()
        self._on_panel = None
        self._retry_at = self._clock.now() + min(
            RETRY_MAX, RETRY_FIRST * 2 ** min(self._failures, 10)
        )
        self._failures += 1
        self._poll_at = 0.0
        if self.online is not False and self._failures > 1:
            # One lost request on a weak network is not worth a word.
            _LOGGER.warning(
                "%s: the panel cannot be reached, will keep trying: %s", self._name, err
            )
            self.online = False
            self._notify()
        return self._retry_at
