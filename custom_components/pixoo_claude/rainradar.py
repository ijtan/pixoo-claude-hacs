"""The weather radar of RainViewer: what it saw last, and how near that rain is.

It is a free online service without a key, for personal use, see
https://www.rainviewer.com/api.html. So it is asked as little as possible: once for
each new picture, which is every 10 minutes, and less while it does not answer. All
pages of all panels share what was fetched.

Only whole tiles are fetched, never a place. A tile is some hundred kilometres wide.
Still, that and the distance to rain tell where somebody lives, so neither is logged.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from io import BytesIO
import logging
import math
import random
import re
import sys
from typing import Any
from urllib.parse import urlsplit

from PIL import Image

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.json import json_loads

from .mapview import SPOTS, TILE, Tile, View
from .pixelkit.canvas import SIZE
from .pixelkit.model import Echo
from .pixelkit.rainmap import MIDDLE, ROWS
from .sources import to_number

_LOGGER = logging.getLogger(__name__)

WEBSITE = "https://www.rainviewer.com/"
"""For the credit that its terms ask for."""
INDEX = "https://api.rainviewer.com/public/weather-maps.json"
OWNER = "rainviewer.com"
"""Tiles come from a host of this domain, whatever the index says."""
SCHEME = "2/0_1"
"""Universal Blue, the only colours there are, not smoothed, and snow apart."""
MOST_BYTES = 1_000_000
TIMEOUT = 20.0
FORM_WAITS = 10.0
"""Seconds that somebody who adds a page waits for an answer."""

STEP = 600.0
"""Seconds from one picture of the radar to the next."""
LATE = 330.0
"""Seconds after its time that a picture can be fetched. 5 minutes were measured."""
SPREAD = 60.0
"""So that not all homes of the world ask in the same second."""
AGAIN = 120.0
"""Seconds to the next look, when a picture is not there yet."""
NOT_COVERED = 3600.0
"""Seconds to the next look, when no radar seems to see the home."""
INDEX_AGE = 60.0
"""How long the pages share an answer."""
TOO_OLD = 1800.0
"""Seconds after which a picture does not show the weather of now."""
RETRY_FIRST, RETRY_MAX = 60.0, 3600.0
GIVEN_UP = 86400.0
PAUSED = 3600.0
"""Seconds after which a look that is late means that the panel was off. That time
does not count as time without an answer."""
"""Seconds the service may be away before somebody should hear of it."""
KEPT = 6
"""Pictures that are kept: the last one and the way that led to it."""

LEAST_DBZ = 15
"""From here on it is about 0.3 mm in an hour. Below it is mist, dust and insects."""
MORE_DBZ, HEAVY_DBZ = 30, 37
"""About 2.5 and 7.6 mm in an hour, the same steps as on the rain page."""
LEAST_KM2, LEAST_SOFT_KM2, LEAST_WET_KM2 = 32.0, 16.0, 6.0
"""How large a cloud must be, and how much of it rain. A smaller one is taken for noise:
a wind farm, a ship, birds, or a radar in a large city. Noise has hard edges, while a
small shower mostly has mist around it, and may then be half as large."""
SOFT = 0.25
"""Part of a cloud that must be mist to call it soft."""
FAINT = max(Echo) + 1
"""An echo that is no rain."""

FIRST_DBZ = -10
RAIN_COLOURS = """
63615914 66635a19 69665c1e 6c685d24 6f6b5f29 726e612e 75706234 78736439 7c75653e
7f786744 827b6949 857d6a4e 88806c54 8b826d59 8e856f5e 92887164 9e93756e aa9e7978
b6a97e82 c2b4828c cec08796 d2c48ba0 d6c88faa dacc93b4 ded097be 88ddeeff 6cd1ebff
51c5e8ff 36bae5ff 1baee2ff 00a3e0ff 009ad5ff 0091caff 0088bfff 007fb4ff 0077aaff
0070a3ff 00699cff 006295ff 005b8eff 005588ff 005180ff 004e78ff 004a70ff 004768ff
ffee00ff ffe000ff ffd200ff ffc500ff ffb700ff ffaa00ff ff9f00ff ff9500ff ff8b00ff
ff8100ff ff4400ff f23600ff e62800ff d91b00ff cd0d00ff c10000ff a80000ff 8f0000ff
760000ff 5d0000ff ffaaffff ff9fffff ff95ffff ff8bffff ff81ffff ff77ffff ff6cffff
ff62ffff ff58ffff ff4effff
"""
SNOW_COLOURS = """
cfffff00 ceffff0c cdffff19 ccffff26 cbffff33 cbffff3f caffff4c c9ffff59 c8ffff66
c7ffff72 c7ffff7f c6ffff8c c5ffff99 c4ffffa5 c3ffffb2 c3ffffbf c2ffffcc c1ffffd8
c0ffffe5 bffffff2 bfffffff b8f8ffff b2f2ffff abebffff a5e5ffff 9fdfffff 98d8ffff
92d2ffff 8bcbffff 85c5ffff 7fbfffff 78b8ffff 72b2ffff 6babffff 65a5ffff 5f9fffff
5b9bffff 5898ffff 5595ffff 5292ffff 4f8fffff 4b8bffff 4888ffff 4585ffff 4282ffff
3f7fffff 3b7bffff 3878ffff 3575ffff 3272ffff 2f6fffff 2b6bffff 2868ffff 2565ffff
2262ffff 1f5fffff 1b5bffff 1858ffff 1555ffff 1252ffff 0f4fffff 0c4bffff 0948ffff
0645ffff 0242ffff 003fffff 003bffff 0038ffff 0035ffff 0032ffff 002fffff 002bffff
0028ffff 0025ffff 0022ffff
"""
"""Red, green, blue and alpha for each dBZ from ``FIRST_DBZ`` to 64, from
https://www.rainviewer.com/api/color-schemes.html. More than that is hardly weather."""
LIKE = 40
"""How far a colour may be from one of these and still mean it."""
MOST_STRANGE = 0.02
"""If more of a picture has other colours, it is a notice and no radar."""


class AwayError(Exception):
    """No answer, or not the one that was expected. Another time it may work."""

    def __init__(self, reason: str, wait: float = 0.0) -> None:
        """Say what is wrong, and for how long the service wants to be left alone."""
        super().__init__(reason)
        self.wait = wait


# Reading a tile


@cache
def _meanings() -> dict[tuple[int, ...], int]:
    """Return what each colour means: an ``Echo``, or ``FAINT``."""
    result: dict[tuple[int, ...], int] = {}
    for text, steps in (
        (RAIN_COLOURS, ((HEAVY_DBZ, Echo.HEAVY), (MORE_DBZ, Echo.RAIN))),
        (SNOW_COLOURS, ((MORE_DBZ, Echo.HEAVY_SNOW),)),
    ):
        least = Echo.LIGHT if text is RAIN_COLOURS else Echo.SNOW
        for dbz, colour in enumerate(text.split(), FIRST_DBZ):
            echo: int = FAINT
            if dbz >= LEAST_DBZ:
                echo = next((echo for at, echo in steps if dbz >= at), least)
            result[tuple(bytes.fromhex(colour))] = echo
    return result


def _meaning(colour: tuple[int, ...]) -> int | None:
    """Return the echo of a colour, or None when it is none of the scheme."""
    known = _meanings()
    if colour[3] == 0:
        return Echo.NONE
    if (echo := known.get(colour)) is not None:
        return echo
    nearest = min(known, key=lambda other: math.dist(other, colour))
    return known[nearest] if math.dist(nearest, colour) <= LIKE else None


def _open(data: bytes) -> Image.Image:
    try:
        with Image.open(BytesIO(data), formats=("PNG",)) as image:
            if image.size != (TILE, TILE):
                raise AwayError("another size of tile")
            return image.convert("RGBA")
    except AwayError:
        raise
    except Exception as err:
        raise AwayError(type(err).__name__) from None


def read_tile(data: bytes) -> bytes:
    """Return an ``Echo`` or ``FAINT`` for each pixel of a tile."""
    image = _open(data)
    codes: dict[int, int] = {}
    strange = 0
    for count, colour in image.getcolors(TILE * TILE) or ():
        assert isinstance(colour, tuple)
        echo = _meaning(colour)
        strange += count if echo is None else 0
        codes[int.from_bytes(bytes(colour), sys.byteorder)] = echo or Echo.NONE
    if strange > MOST_STRANGE * TILE * TILE:
        raise AwayError("unknown colours")
    return bytes(map(codes.__getitem__, memoryview(image.tobytes()).cast("I")))


def read_coverage(data: bytes) -> bytes:
    """Return 1 for each pixel that a radar can see. The others are black."""
    return bytes(alpha < 128 for alpha in _open(data).getchannel("A").tobytes())


# Looking at the rain


@dataclass(frozen=True, slots=True)
class Look:
    """What the radar saw around a home at some time."""

    time: float
    """In seconds since 1970."""
    echoes: bytes
    """An ``Echo`` for each lamp of the map. Noise is left out."""
    distance: float | None = None
    """Kilometres to the nearest rain, if it is inside the ring. 0 is here."""
    snow: bool = False


def _lamp(found: Sequence[int]) -> int:
    """Return the echo of a lamp from the spots in it."""
    wet = sorted(echo for echo in found if echo not in (Echo.NONE, FAINT))
    if len(wet) * 2 < len(found):
        return FAINT if any(found) else Echo.NONE
    snow = [echo for echo in wet if echo >= Echo.SNOW]
    kind = snow if len(snow) * 2 > len(wet) else wet[: len(wet) - len(snow)]
    return kind[len(kind) // 2]


def _without_noise(echoes: bytearray, spots: Sequence[int], lamp_km2: float) -> None:
    """Take out faint echoes, and what is too small for rain.

    What touches the edge of the map may be the end of something large. ``spots`` are
    all that the radar saw in the lamps, for a better measure than whole lamps.
    """
    many = len(SPOTS)
    share = lamp_km2 / many
    left = {at for at, echo in enumerate(echoes) if echo}
    while left:
        cloud = [left.pop()]
        at_edge = False
        for at in cloud:  # grows while it is read
            y, x = divmod(at, SIZE)
            at_edge |= x in (0, SIZE - 1) or y in (0, ROWS - 1)
            for i, j in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                near = j * SIZE + i
                if 0 <= i < SIZE and near in left:
                    left.discard(near)
                    cloud.append(near)
        inside = [
            echo for at in cloud for echo in spots[at * many : (at + 1) * many] if echo
        ]
        wet = sum(echo != FAINT for echo in inside)
        soft = 1 - wet / len(inside) >= SOFT
        least = LEAST_SOFT_KM2 if soft else LEAST_KM2
        is_rain = at_edge or (
            len(inside) * share >= least and wet * share >= LEAST_WET_KM2
        )
        for at in cloud:
            if echoes[at] == FAINT or not is_rain:
                echoes[at] = Echo.NONE


def survey(view: View, tiles: Mapping[Tile, bytes], time: float) -> Look:
    """Return the rain on the map of a home, and how near it is."""
    # The last one is for places without a tile, whose number is -1.
    world = b"".join(tiles[tile] for tile in view.tiles) + bytes([Echo.NONE])
    spots = bytes(map(world.__getitem__, view.spots))
    many = len(SPOTS)
    echoes = bytearray(
        _lamp(spots[at : at + many]) for at in range(0, len(spots), many)
    )
    _without_noise(echoes, spots, view.lamp_km**2)

    column, row = MIDDLE
    home = [(row - j) * SIZE + column - i for i in (0, 1) for j in (0, 1)]
    nearest = math.inf
    snow = rain = 0
    for at, echo in enumerate(echoes):
        if not echo:
            continue
        y, x = divmod(at, SIZE)
        far = min(
            math.hypot(x + dx - column, y + dy - row)
            for number, (dx, dy) in enumerate(SPOTS)
            if spots[at * many + number] not in (Echo.NONE, FAINT)
        )
        if (far := far * view.lamp_km) <= view.reach:
            nearest = min(nearest, far)
            snow += echo >= Echo.SNOW
            rain += echo < Echo.SNOW
    if any(echoes[at] for at in home):
        nearest = 0.0
    return Look(
        time,
        bytes(echoes),
        None if math.isinf(nearest) else nearest,
        snow > rain,
    )


# Fetching


@dataclass(frozen=True, slots=True)
class Frame:
    """One picture of the radar, for the whole world."""

    time: float
    url: str


def read_index(answer: object) -> Frame:
    """Return the newest picture in the list of the service."""
    try:
        host = str(answer["host"])  # type: ignore[index]
        past = answer["radar"]["past"]  # type: ignore[index]
        time, path = max((float(item["time"]), str(item["path"])) for item in past)
    except KeyError, TypeError, ValueError:
        raise AwayError("another kind of list") from None
    parts = urlsplit(host)
    name = parts.hostname or ""
    if (
        parts.scheme != "https"
        or not (name == OWNER or name.endswith(f".{OWNER}"))
        or not re.fullmatch(r"(/[\w-]+)+", path)
    ):
        raise AwayError("another address")
    return Frame(time, f"https://{name}{path}")


class RadarFeed:
    """Fetches what the pages need. There is one for all panels."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start with nothing."""
        self._hass = hass
        self._lock = asyncio.Lock()
        self._frame: Frame | None = None
        self._asked_at = -math.inf
        self._tiles: dict[Tile, bytes] = {}
        self._masks: dict[Tile, bytes] = {}

    async def _async_get(self, url: str) -> bytes:
        try:
            async with (
                asyncio.timeout(TIMEOUT),
                async_get_clientsession(self._hass).get(
                    url, allow_redirects=False
                ) as response,
            ):
                if response.status != 200:
                    wait = to_number(response.headers.get("Retry-After")) or 0.0
                    raise AwayError(f"status {response.status}", wait)
                data = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data += chunk
                    if len(data) > MOST_BYTES:
                        raise AwayError("too much")
                return bytes(data)
        except AwayError:
            raise
        except Exception as err:
            # Its text may hold the address of a tile.
            raise AwayError(type(err).__name__) from None

    async def async_newest(self) -> Frame:
        """Return the newest picture there is."""
        async with self._lock:
            now = dt_util.utcnow().timestamp()
            if self._frame is None or not 0 <= now - self._asked_at < INDEX_AGE:
                data = await self._async_get(INDEX)
                try:
                    answer = json_loads(data)
                except ValueError:
                    raise AwayError("no list") from None
                frame = read_index(answer)
                if frame != self._frame:
                    self._tiles.clear()
                self._frame, self._asked_at = frame, now
            return self._frame

    async def async_tiles(self, frame: Frame, view: View) -> dict[Tile, bytes]:
        """Return the tiles of a view."""
        result = {}
        async with self._lock:
            for tile in view.tiles:
                known = self._tiles.get(tile) if frame == self._frame else None
                if known is None:
                    data = await self._async_get(
                        f"{frame.url}/{TILE}/{tile.zoom}/{tile.x}/{tile.y}/{SCHEME}.png"
                    )
                    known = await self._hass.async_add_executor_job(read_tile, data)
                    if frame == self._frame:
                        self._tiles[tile] = known
                result[tile] = known
        return result

    async def async_covers(self, frame: Frame, view: View) -> bool:
        """Return whether a radar can see the home."""
        if (pixel := view.pixel(view.home)) is None:
            return False
        tile = Tile(view.zoom, pixel[0] // TILE, pixel[1] // TILE)
        async with self._lock:
            if (mask := self._masks.get(tile)) is None:
                host = f"https://{urlsplit(frame.url).hostname}"
                data = await self._async_get(
                    f"{host}/v2/coverage/0/{TILE}/{tile.zoom}/{tile.x}/{tile.y}/0/0_0.png"
                )
                mask = await self._hass.async_add_executor_job(read_coverage, data)
                self._masks[tile] = mask
        return bool(mask[pixel[1] % TILE * TILE + pixel[0] % TILE])


FEED: HassKey[RadarFeed] = HassKey("pixoo_claude_radar")


def radar_feed(hass: HomeAssistant) -> RadarFeed:
    """Return the feed that all panels share."""
    return hass.data.setdefault(FEED, RadarFeed(hass))


async def async_is_covered(
    hass: HomeAssistant, home: tuple[float, float]
) -> bool | None:
    """Return False if no radar is listed for a home, and None when nobody knows."""
    feed = radar_feed(hass)
    try:
        async with asyncio.timeout(FORM_WAITS):
            return await feed.async_covers(await feed.async_newest(), View(home, 30.0))
    except AwayError, TimeoutError:
        return None


@dataclass(slots=True)
class Looks:
    """What a page keeps, also when an option changes."""

    seen: list[Look] = field(default_factory=list)
    """Oldest first."""
    covered: bool | None = None


class RadarReader:
    """Follows the radar around one home."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        title: str,
        view: View,
        looks: Looks,
        now: Callable[[], float],
        on_update: Callable[[], None],
    ) -> None:
        """Go on with what a previous load left in ``looks``."""
        self._hass = hass
        self._entry = entry
        self._title = title
        self._view = view
        self._looks = looks
        self._now = now
        self._on_update = on_update
        self._due = -math.inf
        self._reading = False
        self._failures = 0
        self._away_since: float | None = None
        self._spread = random.uniform(0, SPREAD)

    def observe(self, now: float) -> None:
        """Look at the radar in the background when there is something new."""
        if self._reading or now < self._due:
            return
        self._reading = True
        self._entry.async_create_background_task(
            self._hass, self._async_read(), "pixoo_claude radar"
        )

    async def _async_read(self) -> None:
        try:
            wait = await self._async_look()
        except Exception as err:
            reason = str(err) if isinstance(err, AwayError) else type(err).__name__
            wait = self._went_wrong(reason, getattr(err, "wait", 0.0))
        else:
            if self._failures > 1:
                _LOGGER.info("%s: the rain radar is back", self._title)
            self._failures = 0
            self._away_since = None
        finally:
            self._reading = False
        self._due = self._now() + wait
        self._on_update()

    async def _async_look(self) -> float:
        """Take the newest picture. Return the seconds until the next one."""
        feed, looks = radar_feed(self._hass), self._looks
        await self._hass.async_add_executor_job(getattr, self._view, "tiles")
        frame = await feed.async_newest()
        if frame.time - dt_util.utcnow().timestamp() > STEP:
            # The clock here is behind, or the time is in another unit. Without this
            # the next look would be as many hours away.
            raise AwayError("a picture of the future")
        if not looks.seen or frame.time > looks.seen[-1].time:
            if looks.covered is None:
                try:
                    looks.covered = await feed.async_covers(frame, self._view)
                except AwayError:
                    # Only a hint. The rain itself matters more.
                    _LOGGER.debug("%s: no list of what radars see", self._title)
                if looks.covered is False:
                    _LOGGER.warning(
                        "%s: RainViewer lists no radar for your home, so this page "
                        "may stay hidden",
                        self._title,
                    )
            tiles = await feed.async_tiles(frame, self._view)
            look = await self._hass.async_add_executor_job(
                survey, self._view, tiles, frame.time
            )
            looks.seen = [*looks.seen, look][-KEPT:]
            # The list of what radars cover is not exact. Rain is proof.
            looks.covered = looks.covered or any(look.echoes)
        age = dt_util.utcnow().timestamp() - frame.time
        if age > TOO_OLD:
            raise AwayError("no new picture")
        wait = max(AGAIN, STEP + LATE + self._spread - age)
        return max(wait, NOT_COVERED) if looks.covered is False else wait

    def _went_wrong(self, reason: str, wait: float) -> float:
        """Take note of a failure. Return the seconds to wait."""
        self._failures += 1
        if self._away_since is None or self._now() - self._due > PAUSED:
            self._away_since = self._now()
        if self._failures == 2:
            _LOGGER.warning(
                "%s: the rain radar cannot be read, will keep trying: %s",
                self._title,
                reason,
            )
        pause: float = min(RETRY_MAX, RETRY_FIRST * 2 ** min(self._failures - 1, 10))
        return max(pause, min(wait, 6 * RETRY_MAX))

    # What it knows

    @property
    def is_covered(self) -> bool:
        """Return False when it is known that no radar sees this home."""
        return self._looks.covered is not False

    def is_gone(self, now: float) -> bool:
        """Return True when the service did not answer for a day."""
        return self._away_since is not None and now - self._away_since >= GIVEN_UP

    def looks(self) -> tuple[Look, ...]:
        """Return the last picture and those that led to it, oldest first.

        Nothing when the last one is too old, or when no radar sees the home: then
        nobody knows whether it rains.
        """
        moment = dt_util.utcnow().timestamp()
        seen = self._looks.seen
        if not self.is_covered or not seen or moment - seen[-1].time > TOO_OLD:
            return ()
        first = len(seen) - 1
        while first and seen[first].time - seen[first - 1].time < 2.5 * STEP:
            first -= 1
        return tuple(seen[first:])

    def next_change(self, now: float) -> float | None:
        """Return when to look again, or when the last picture is too old."""
        times = [] if self._reading else [self._due]
        if seen := self._looks.seen:
            left = seen[-1].time + TOO_OLD - dt_util.utcnow().timestamp()
            if left > 0:
                times.append(now + left + 0.05)
        return min((time for time in times if time > now), default=None)

    def describe(self) -> dict[str, Any]:
        """Return numbers for diagnostics. Nothing in it tells where the home is."""
        seen = self._looks.seen
        age = dt_util.utcnow().timestamp() - seen[-1].time if seen else None
        return {
            "radar_age_s": None if age is None else round(age),
            "radar_covers_home": self._looks.covered,
            "failures_in_a_row": self._failures,
        }
