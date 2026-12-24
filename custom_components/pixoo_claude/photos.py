"""Photos from an album or folder that Home Assistant can browse.

Everything slow happens in one background task: the list of the album is read
now and then, and the next photos are made small before their turn. The display
only takes what is ready.

Photos are private. Their names, addresses and albums never go into the log,
diagnostics or a repair. That is also why the errors of other code are only
named by their type here: their text often holds a path or a link.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import logging
from pathlib import Path
import random
from typing import Any

from homeassistant.components.media_player import (
    BrowseMedia,
    MediaClass,
    async_process_play_media_url,
)
from homeassistant.components.media_source import (
    async_browse_media,
    async_get_media_image,
    async_resolve_media,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_ALBUM, CONF_ALBUM_PARENT
from .pixelkit.canvas import SIZE
from .pixelkit.model import PhotoPage
from .pixelkit.photo import PhotoError, shrink
from .sources import Memory

_LOGGER = logging.getLogger(__name__)

MEDIA_SOURCE = "media_source"
CONTENT_ID = "media_content_id"
IMAGE_ENTITIES = "media-source://image"
"""Holds the picture of this very panel, and no photos."""
NO_ALBUMS = frozenset({"ai_task", "camera", "image", "radio_browser", "tts"})
"""Sources that never have photos."""
READABLE = frozenset(
    f"image/{kind}"
    for kind in ("avif", "bmp", "gif", "jpeg", "jpg", "png", "tiff", "webp")
)

STOCK = 2
"""Photos that are made ready before their turn."""
KEPT = 12
"""Photos that are kept after their turn, for when the server is away. 12 kB each."""
MOST_PHOTOS = 5000
"""Of a larger album this many are drawn by lot, each time it is read. Those that had
their turn stay among them, so that all get one in the end."""
MOST_BYTES = 30_000_000
BROWSE_TIMEOUT = 60.0
PHOTO_TIMEOUT = 20.0

TRIAL_TIMEOUT = 20.0
TRIALS = 3
"""Photos that are tried when an album is chosen."""

LIST_AGE = 1800.0
"""Seconds until the album is read again, for photos that came or went."""
EMPTY_WAIT = 300.0
RETRY_FIRST = 30.0
RETRY_MAX = 900.0
TRIES = 10
"""Photos tried in a row before a pause. A folder may be full of odd files."""
GIVEN_UP = 86400.0
"""Seconds an album may be away before somebody should hear of it."""


class AwayError(Exception):
    """No answer from the source, or a wrong one. Another time it may work."""


@dataclass(frozen=True, slots=True)
class Item:
    """One photo of the album."""

    media_id: str
    thumbnail: str | None = None


@dataclass(frozen=True, slots=True)
class Look:
    """What was found in an album."""

    items: tuple[Item, ...] = ()
    gone: bool = False


@dataclass(frozen=True, slots=True)
class Photo:
    """A photo as the panel shows it."""

    media_id: str
    picture: bytes


@dataclass(slots=True)
class Stock:
    """What is kept of an album, also when an option changes."""

    seen: dict[str, None] = field(default_factory=dict)
    """What had its turn, oldest first."""
    ready: deque[Photo] = field(default_factory=deque)
    shown: deque[Photo] = field(default_factory=lambda: deque(maxlen=KEPT))
    """The last one is the photo of this moment."""

    def forget(self) -> None:
        """Let go of all photos."""
        self.seen.clear()
        self.ready.clear()
        self.shown.clear()

    def keep_only(self, wanted: set[str]) -> None:
        """Let go of photos that left the album."""
        self.seen = {key: None for key in self.seen if key in wanted}
        self.ready = deque(item for item in self.ready if item.media_id in wanted)
        self.shown = deque(
            (item for item in self.shown if item.media_id in wanted), maxlen=KEPT
        )


async def _async_browse(hass: HomeAssistant, media_id: str) -> list[BrowseMedia]:
    try:
        async with asyncio.timeout(BROWSE_TIMEOUT):
            found = await async_browse_media(hass, media_id)
    except Exception as err:
        # Any integration can be behind this.
        raise AwayError(type(err).__name__) from None
    return list(found.children or ())


def _as_item(child: BrowseMedia) -> Item | None:
    kind = child.media_content_type or ""
    if child.can_expand or not (
        child.media_class == MediaClass.IMAGE or kind.startswith("image/")
    ):
        return None
    if child.thumbnail:
        return Item(child.media_content_id, child.thumbnail)
    if kind.startswith("image/") and kind not in READABLE:
        return None  # such as HEIC, which Pillow cannot read
    return Item(child.media_content_id)


async def async_look(hass: HomeAssistant, album: str, parent: str | None) -> Look:
    """Return the photos of an album. Raise AwayError when that cannot be known.

    A source that cannot reach its server may say that the album does not exist, or
    that it is empty. The folder around it tells more: when that lists others but not
    this one, the album is gone, and when that is empty too, the source is away.
    """
    problem: AwayError | None = None
    items: list[Item] = []
    try:
        children = await _async_browse(hass, album)
    except AwayError as err:
        problem = err
    else:
        items = [item for child in children if (item := _as_item(child)) is not None]
        if children and not items:
            return Look()
    if items:
        return Look(tuple(items))
    if parent is not None:
        around = await _async_browse(hass, parent)
        if not around:
            raise problem or AwayError("nothing found")
        if all(child.media_content_id != album for child in around):
            return Look(gone=True)
    if problem is not None:
        raise problem
    return Look()


async def async_find_parent(
    hass: HomeAssistant, album: Mapping[str, Any]
) -> str | None:
    """Return the folder that lists this album, from the way it was chosen."""
    media_id = album[CONTENT_ID]
    way = (album.get("metadata") or {}).get("navigateIds") or ()
    ids = [step.get(CONTENT_ID) for step in way if isinstance(step, Mapping)]
    parent = next((step for step in reversed(ids) if step != media_id), None)
    if not parent:
        return None
    try:
        around = await _async_browse(hass, parent)
    except AwayError:
        return None
    # A folder that was found by searching is not in the one that was searched.
    known = any(child.media_content_id == media_id for child in around)
    return parent if known else None


async def async_has_albums(hass: HomeAssistant) -> bool:
    """Return True if some media source may have photos."""
    if MEDIA_SOURCE not in hass.config.components:
        return False
    try:
        sources = await _async_browse(hass, "media-source://")
        for source in sources:
            domain = source.media_content_id.removeprefix("media-source://")
            if domain in NO_ALBUMS:
                continue
            # The folder of Home Assistant itself is always there, often empty.
            if domain != MEDIA_SOURCE or await _async_browse(
                hass, source.media_content_id
            ):
                return True
    except AwayError:
        return True  # nobody knows, so let the user look
    return False


async def async_can_load(hass: HomeAssistant, look: Look) -> bool:
    """Return False if the photos of an album that opens do not arrive.

    Browsing goes on inside Home Assistant, but many photos are fetched through its
    own address, which may be missing or have a certificate that nobody trusts.
    """
    try:
        async with asyncio.timeout(TRIAL_TIMEOUT):
            for item in random.sample(look.items, min(TRIALS, len(look.items))):
                try:
                    await async_picture(hass, item)
                except AwayError:
                    continue  # one may have been deleted just now
                except PhotoError:
                    pass  # it did arrive
                return True
    except TimeoutError:
        pass
    return False


def _read(path: Path) -> bytes:
    try:
        with path.open("rb") as file:
            return _limited(file.read(MOST_BYTES + 1))
    except OSError as err:
        raise AwayError(type(err).__name__) from None


def _limited(data: bytes) -> bytes:
    if len(data) > MOST_BYTES:
        raise PhotoError("is too large")
    return data


async def _async_download(hass: HomeAssistant, url: str) -> bytes:
    try:
        url = async_process_play_media_url(hass, url)
        async with (
            asyncio.timeout(PHOTO_TIMEOUT),
            async_get_clientsession(hass).get(url) as response,
        ):
            if response.status != 200:
                raise AwayError(f"status {response.status}")
            data = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                data += chunk
                if len(data) > MOST_BYTES:
                    raise PhotoError("is too large")
            return bytes(data)
    except AwayError, PhotoError:
        raise
    except Exception as err:
        raise AwayError(type(err).__name__) from None


async def _async_full(hass: HomeAssistant, media_id: str) -> bytes:
    """Return the file of a photo, whatever way its source offers."""
    try:
        async with asyncio.timeout(PHOTO_TIMEOUT):
            if (image := await async_get_media_image(hass, media_id)) is not None:
                return _limited(image.content)
            media = await async_resolve_media(hass, media_id, None)
    except PhotoError:
        raise
    except Exception as err:
        raise AwayError(type(err).__name__) from None
    if not media.mime_type.startswith("image/"):
        raise PhotoError("is no picture")
    if media.path is not None:
        return await hass.async_add_executor_job(_read, media.path)
    return await _async_download(hass, media.url)


async def async_picture(hass: HomeAssistant, item: Item) -> bytes:
    """Return a photo as 64x64 RGB. The small version is enough, if there is one."""
    if item.thumbnail:
        try:
            data = await _async_download(hass, item.thumbnail)
            return await hass.async_add_executor_job(shrink, data, SIZE)
        except AwayError, PhotoError:
            pass  # no small version, or one that is too small
    data = await _async_full(hass, item.media_id)
    return await hass.async_add_executor_job(shrink, data)


class PhotoSource:
    """The photos of one page, a new one for each turn."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        key: str,
        title: str,
        data: Mapping[str, Any],
        dwell: float,
        memory: Memory,
        now: Callable[[], float],
        wake: Callable[[], None],
        lock: asyncio.Lock,
    ) -> None:
        """Start with what an earlier run left."""
        self._hass = hass
        self._entry = entry
        self.title = title
        self._album = str((data.get(CONF_ALBUM) or {}).get(CONTENT_ID, ""))
        self._parent: str | None = data.get(CONF_ALBUM_PARENT)
        self._dwell = dwell
        self._now = now
        self._wake = wake
        self._lock = lock
        """One photo is worked on at a time, for the memory of a small computer."""
        self._stock: Stock = memory.keep(f"photos:{key}", self._album, Stock)
        self._items: tuple[Item, ...] = ()
        self._refused: set[str] = set()
        self._list_due = float("-inf")
        self._task: asyncio.Task[None] | None = None
        self._retry_at = float("-inf")
        self._failures = 0
        self._empty = 0
        self._away_since: float | None = None
        self.missing = False
        """The album is gone, or was away for a day."""
        self.missing_changed: Callable[[], None] = lambda: None
        self._since: float | None = None
        """When the photo of this moment came on the panel, or None."""
        self.stays = False
        """No other page takes the next turn, so the photos follow each other."""

    # For the display

    def page(self, now: float) -> PhotoPage | None:
        """Return the photo of this moment."""
        if self.stays and self._since is not None and now >= self._since + self._dwell:
            self._turn()
            self._since = now
        self._fill(now)
        stock = self._stock
        if not stock.shown:
            if not stock.ready:
                return None
            self._turn()
        return PhotoPage(self.title, stock.shown[-1].picture)

    def page_shown(self, mine: bool, now: float) -> None:
        """Hear which page came on the panel. After a turn the next photo is up."""
        if mine:
            self._since = now
        elif self._since is not None:
            self._since = None
            self._turn()

    def hurry(self) -> None:
        """Do not wait any longer with the next photo."""
        if self._since is not None:
            self._since = float("-inf")

    def _turn(self) -> None:
        stock = self._stock
        if stock.ready:
            stock.shown.append(stock.ready.popleft())
        elif stock.shown:
            # None came in time: once more the one that was seen longest ago.
            stock.shown.rotate(-1)

    def next_change(self, now: float) -> float | None:
        """Return when to look at the photos again."""
        times = []
        if self.stays and self._since is not None:
            times.append(max(now, self._since + self._dwell))
        if not self.is_busy and self._retry_at > now:
            times.append(self._retry_at)
        return min(times, default=None)

    def describe(self) -> dict[str, Any]:
        """Return numbers for diagnostics. Nothing in it tells what the photos are."""
        return {
            "photos": len(self._items),
            "ready": len(self._stock.ready),
            "unreadable": len(self._refused),
            "failures_in_a_row": self._failures,
            "album_missing": self.missing,
        }

    # In the background

    @property
    def is_busy(self) -> bool:
        """Return True while photos are made ready."""
        return self._task is not None and not self._task.done()

    def _fill(self, now: float) -> None:
        if (
            not self.is_busy
            and now >= self._retry_at
            and len(self._stock.ready) < STOCK
        ):
            self._task = self._entry.async_create_background_task(
                self._hass, self._async_fill(), "pixoo_claude photos"
            )

    async def _async_fill(self) -> None:
        had_any = bool(self._stock.shown or self._stock.ready)
        try:
            await self._async_prepare()
        except AwayError as err:
            self._went_wrong(str(err))
        except Exception as err:
            self._went_wrong(type(err).__name__)
        # A page that appears or leaves, and the time of the next try, are news.
        # The next photo is not: it is taken when its turn comes.
        if self._retry_at > self._now() or not had_any:
            self._wake()

    def _went_wrong(self, reason: str) -> None:
        now = self._now()
        self._failures += 1
        self._retry_at = now + min(
            RETRY_MAX, RETRY_FIRST * 2 ** min(self._failures - 1, 10)
        )
        self._list_due = now  # it may have changed when the source is back
        if self._away_since is None:
            self._away_since = now
        elif now >= self._away_since + GIVEN_UP:
            self._set_missing(True)
        if self._failures == 2:
            _LOGGER.warning(
                "A photos page gets no new photos and will keep trying: %s", reason
            )

    def _came_through(self) -> None:
        if self._failures > 1:
            _LOGGER.info("A photos page gets photos again")
        self._failures = 0
        self._away_since = None
        self._set_missing(False)

    def _set_missing(self, missing: bool) -> None:
        if missing != self.missing:
            self.missing = missing
            self.missing_changed()

    async def _async_prepare(self) -> None:
        """Make photos ready until there are enough."""
        tried = 0
        reason: AwayError | None = None
        while len(self._stock.ready) < STOCK:
            if self._now() >= self._list_due and not await self._async_read_album():
                return
            if (item := self._pick()) is None:
                self._came_through()  # there are photos, but none can be read
                self._retry_at = self._list_due
                return
            if (tried := tried + 1) > TRIES:
                if reason is not None:
                    raise reason
                self._came_through()
                self._retry_at = self._now() + RETRY_FIRST
                return
            try:
                picture = self._known(item.media_id)
                if picture is None:
                    async with self._lock:
                        picture = await async_picture(self._hass, item)
            except PhotoError as err:
                _LOGGER.debug("A photo is left out, because it %s", err)
                self._refused.add(item.media_id)
            except AwayError as err:
                # One photo may be gone. Three in a row are a server that is away.
                reason = err
                if tried >= 3:
                    raise
            else:
                reason, tried = None, 0
                self._came_through()
                self._stock.ready.append(Photo(item.media_id, picture))
                if not self._stock.shown:
                    self._wake()

    async def _async_read_album(self) -> bool:
        """Read the list again. Return True if there is something in it."""
        look = await async_look(self._hass, self._album, self._parent)
        now = self._now()
        if look.items:
            # That the album opens does not mean that its photos arrive.
            self._empty = 0
            self._list_due = now + LIST_AGE
            self._stock.keep_only({item.media_id for item in look.items})
            self._items = self._drawn(look.items)
            return True
        self._items = ()
        self._away_since = None
        self._set_missing(look.gone)
        # Some sources call an album empty while their server is away. Only when it
        # is still so the next time, the photos go.
        self._empty += 1
        if look.gone or self._empty > 1:
            self._stock.forget()
        self._list_due = self._retry_at = now + EMPTY_WAIT
        return False

    def _drawn(self, items: tuple[Item, ...]) -> tuple[Item, ...]:
        """Return as many photos of a large album as are kept in mind."""
        if len(items) <= MOST_PHOTOS:
            return items
        seen = self._stock.seen
        known = [item for item in items if item.media_id in seen][-MOST_PHOTOS:]
        new = [item for item in items if item.media_id not in seen]
        room = min(len(new), MOST_PHOTOS - len(known))
        return (*known, *random.sample(new, room))

    def _pick(self) -> Item | None:
        """Draw a photo by lot. Each has a turn before one comes again."""
        usable = {
            item.media_id: item
            for item in self._items
            if item.media_id not in self._refused
        }
        if not usable:
            return None
        seen = self._stock.seen
        if usable.keys() <= seen.keys():
            # All had a turn. The half that was longest ago may come again.
            order = [media_id for media_id in seen if media_id in usable]
            for media_id in order[: (len(order) + 1) // 2]:
                del seen[media_id]
        choice = random.choice([key for key in usable if key not in seen])
        seen[choice] = None
        return usable[choice]

    def _known(self, media_id: str) -> bytes | None:
        """Return a photo that is still here. A small album is read only once."""
        for photo in (*self._stock.shown, *self._stock.ready):
            if photo.media_id == media_id:
                return photo.picture
        return None
