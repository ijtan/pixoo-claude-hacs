"""Photos: a new one each turn, whatever the album or its server does.

The photos are plain colours and the server is a small class in here.
"""

import asyncio
from collections import Counter
import colorsys
from io import BytesIO
from itertools import pairwise
import json
import logging
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image
import pytest
from pytest_homeassistant.common import MockModule, mock_integration, mock_platform

from custom_components.pixoo_claude import photos as module
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.pixelkit.model import (
    MessagePage,
    PhotoPage,
    SensorPage,
)
from custom_components.pixoo_claude.pixelkit.photo import shrink
from homeassistant.components.media_player import BrowseError
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaImage,
    MediaSource,
    PlayMedia,
    Unresolvable,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from .conftest import page, sensor
from .test_entities import act, fire
from .test_flows import add, step

SECRET = "Birthday-of-Aunt-Zoe"
"""Stands in every name, title and address. It may not turn up anywhere else."""
ROOT = "media-source://fake_album"
ALBUMS = f"{ROOT}/albums"
ALBUM = f"{ROOT}/albums|one"


def file(number, size=(100, 80), kind="PNG"):
    """Return a picture in a colour of its own."""
    hue = colorsys.hsv_to_rgb(number * 0.381966 % 1, 0.9, 0.9)
    output = BytesIO()
    colour = tuple(round(255 * level) for level in hue)
    Image.new("RGB", size, colour).save(output, kind)
    return output.getvalue()


class Gallery(MediaSource):
    """An album server and its integration, much like Immich."""

    name = "Fake album"

    def __init__(self, hass):
        super().__init__("fake_album")
        self.hass = hass
        self.files = {}
        self.albums = {"one": [], "two": []}
        self.titles = {"one": f"{SECRET} one", "two": "Two"}
        self.kinds = {}
        self.thumbnails = True
        self.away = None
        """How it fails: "raises", or "empty" as Immich does for most errors."""
        self.gate = asyncio.Event()
        self.gate.set()
        self.requests = []
        self.browsed = Counter()
        self.images = {}

    def add(self, *numbers, album="one"):
        for number in numbers:
            self.files[f"{SECRET}-{number}"] = file(number)
            self.albums[album].append(f"{SECRET}-{number}")

    def number_of(self, picture):
        """Return which photo this is on the panel."""
        for name, data in self.files.items():
            try:
                if shrink(data) == picture:
                    return int(name.rsplit("-", 1)[1])
            except module.PhotoError:
                continue
        raise AssertionError("this is no photo of the album")

    def folder(self, identifier, title, children=None):
        return BrowseMediaSource(
            domain="fake_album",
            identifier=identifier,
            media_class="directory",
            media_content_type="image",
            title=title,
            can_play=False,
            can_expand=True,
            children=children,
        )

    async def async_browse_media(self, item):
        self.browsed[item.identifier] += 1
        await self.gate.wait()
        if self.away == "raises":
            raise BrowseError(f"no connection to {SECRET}")
        if not item.identifier:
            return self.folder("", "Fake", [self.folder("albums", "albums")])
        if item.identifier == "albums":
            children = [
                self.folder(f"albums|{key}", self.titles[key]) for key in self.albums
            ]
            return self.folder("albums", "albums", [] if self.away else children)
        names = self.albums.get(item.identifier.partition("|")[2], [])
        children = [
            BrowseMediaSource(
                domain="fake_album",
                identifier=f"{item.identifier}|{name}",
                media_class=self.kinds.get(name, "image/png").partition("/")[0],
                media_content_type=self.kinds.get(name, "image/png"),
                title=f"{name}.png",
                can_play=False,
                can_expand=False,
                thumbnail=f"/fake/{name}/thumbnail" if self.thumbnails else None,
            )
            for name in names
        ]
        return self.folder(item.identifier, SECRET, [] if self.away else children)

    async def async_resolve_media(self, item):
        name = item.identifier.split("|")[-1]
        if name not in self.files:
            raise Unresolvable(f"{SECRET} is unknown")
        return PlayMedia(
            f"http://photos.example/{name}/full", self.kinds.get(name, "image/png")
        )

    async def async_get_media_image(self, item):
        return self.images.get(item.identifier.split("|")[-1])

    # The web server

    def get(self, url):
        return Answer(self, url)


class Answer:
    """One request, as aiohttp has it."""

    def __init__(self, gallery, url):
        self.gallery, self.url = gallery, url
        self.status = 200
        self.content = self

    async def __aenter__(self):
        gallery = self.gallery
        gallery.requests.append(self.url)
        await gallery.gate.wait()
        if gallery.away:
            raise ConnectionError(f"cannot connect to {self.url}")
        name, size = self.url.partition("?")[0].split("/")[-2:]
        self.data = gallery.files.get(f"{name}/{size}", gallery.files.get(name))
        if self.data is None:
            self.status = 404
        return self

    async def __aexit__(self, *_):
        return None

    async def iter_chunked(self, size):
        for start in range(0, len(self.data), size):
            yield self.data[start : start + size]


@pytest.fixture
async def gallery(hass, home):
    """Return an album server with a pretend network."""
    result = Gallery(hass)
    hass.config.internal_url = "http://ha.example:8123"
    hass.states.async_set("sensor.a", "1")
    mock_integration(hass, MockModule("fake_album"))
    mock_platform(
        hass,
        "fake_album.media_source",
        SimpleNamespace(async_get_media_source=AsyncMock(return_value=result)),
    )
    assert await async_setup_component(hass, "media_source", {})
    assert await async_setup_component(hass, "fake_album", {})
    with patch.object(module, "async_get_clientsession", return_value=result):
        yield result
        result.gate.set()


STILL = {"show_clock": False}
"""The test panel counts a page with another minute on it as another picture."""


def album(media_id=ALBUM, parent=ALBUMS, **data):
    return page(
        "Photos",
        "photos",
        album={"media_content_id": media_id, "media_content_type": "image"},
        album_parent=parent,
        **data,
    )


def sources(home):
    return home.entry.runtime_data.director._photos.values()


async def rest(home):
    """Let the work in the background finish. It takes real time."""
    for _ in range(1000):
        if not any(source.is_busy for source in sources(home)):
            return
        await asyncio.to_thread(time.sleep, 0.002)  # the clock of the loop stands still
    raise AssertionError("the photos are never ready")


async def watch(home, seconds, every=2):
    """Let time pass, with a computer that keeps up."""
    end = home.clock.now() + seconds
    await rest(home)
    while (left := end - home.clock.now()) > 0:
        await home.clock.advance(min(every, left))
        await rest(home)


def shown(home, gallery, since=0):
    """Return the photos that were on the panel, in order."""
    return [
        gallery.number_of(item.picture)
        for item in home.seen_since(since)
        if isinstance(item, PhotoPage)
    ]


# Turns


async def test_a_new_photo_each_turn(hass, home, gallery):
    gallery.add(*range(7))
    await home.set_up(album(), sensor("sensor.a"), page_seconds=8, **STILL)
    await rest(home)
    start = home.clock.now()
    await watch(home, 14 * 16)
    kinds = [type(item) for item in home.seen_since(start)]
    assert all(a is not b for a, b in pairwise(kinds)), "one picture for each visit"
    found = shown(home, gallery)
    assert len(found) >= 13
    assert sorted(found[:7]) == list(range(7)), "each has a turn before one repeats"
    assert all(len(set(found[n : n + 4])) == 4 for n in range(len(found) - 3))


async def test_photos_alone_follow_each_other(hass, home, gallery):
    gallery.add(*range(4))
    await home.set_up(album(dwell=20), **STILL)
    await watch(home, 100)
    assert len(set(shown(home, gallery))) == 4
    times = [upload.at for upload in home.panel.uploads]
    assert [round(b - a) for a, b in pairwise(times)] == [20] * (len(times) - 1)


async def test_photos_keep_the_limit_on_pushes(hass, home, gallery):
    gallery.add(*range(9))
    await home.set_up(album(dwell=2))
    await watch(home, 60)
    times = [upload.at for upload in home.panel.uploads]
    assert min(b - a for a, b in pairwise(times)) >= 5


async def test_one_photo_is_sent_and_fetched_once(hass, home, gallery):
    gallery.add(3)
    await home.set_up(album(), **STILL)
    await watch(home, 60)
    assert len(home.panel.uploads) == 1
    assert len(gallery.requests) == 1


async def test_two_photos_take_turns(hass, home, gallery):
    gallery.add(1, 2)
    await home.set_up(album(), page_seconds=10)
    await watch(home, 60)
    assert all(a != b for a, b in pairwise(shown(home, gallery)))


async def test_only_when_no_other_page_has_something(hass, home, gallery):
    hass.states.async_set("sensor.job", "idle")
    gallery.add(*range(5))
    await home.set_up(
        album(photos_when="when_idle"),
        page("Job", "job", state_entity="sensor.job", active_states=["run"]),
        page_seconds=10,
    )
    await watch(home, 30)
    assert isinstance(home.page, PhotoPage)
    start = home.clock.now()
    await home.state("sensor.job", "run")
    await watch(home, 60)
    assert home.page.title == "Job"
    assert not shown(home, gallery, start)
    await home.state("sensor.job", "idle")
    await watch(home, 700)
    assert isinstance(home.page, PhotoPage)


async def test_photos_take_the_place_of_the_divoom_channel(hass, home, gallery):
    gallery.add(1, 2)
    await home.set_up(album(photos_when="when_idle"), cloud_when_idle=True)
    await watch(home, 60)
    assert isinstance(home.page, PhotoPage)
    assert not home.panel.commands("Channel/SetIndex")


async def test_photos_can_be_asked_for_as_a_show(hass, home, gallery):
    gallery.add(*range(5))
    await home.set_up(album(photos_when="when_idle"), sensor("sensor.a"))
    await rest(home)
    assert isinstance(home.page, SensorPage)
    await act(hass, "show_page", page="photos", duration=60)
    await watch(home, 58)
    assert len(set(shown(home, gallery))) == 5
    await watch(home, 10)
    assert isinstance(home.page, SensorPage)


async def test_next_page_is_the_next_photo(hass, home, gallery):
    gallery.add(*range(5))
    await home.set_up(album(dwell=600))
    await watch(home, 10)
    before = home.page
    await act(hass, "next_page")
    await watch(home, 6)
    assert isinstance(home.page, PhotoPage)
    assert home.page != before


async def test_a_message_covers_photos(hass, home, gallery):
    gallery.add(*range(5))
    await home.set_up(album(dwell=600))
    await rest(home)
    await act(hass, "show_message", title="Hello", duration=10)
    await watch(home, 5)
    assert isinstance(home.page, MessagePage)
    await watch(home, 10)
    assert isinstance(home.page, PhotoPage)


# Trouble


async def test_a_slow_server_delays_nothing(hass, home, gallery):
    gallery.add(*range(5))
    gallery.gate.clear()
    hass.states.async_set("sensor.b", "2")
    await home.set_up(album(), sensor("sensor.a"), sensor("sensor.b"), bars_per_page=1)
    start = home.clock.now()
    await home.wait(80)
    seen = home.seen_since(start)
    assert len(seen) >= 9
    assert {type(item) for item in seen} == {SensorPage}
    gallery.gate.set()
    await watch(home, 60)
    assert shown(home, gallery, start)
    # Slow again: the photos that were ready, and then the ones from before.
    gallery.gate.clear()
    start = home.clock.now()
    await home.wait(150)
    assert len(shown(home, gallery, start)) >= 5
    gallery.gate.set()


@pytest.mark.parametrize("way", ["raises", "empty"])
async def test_a_server_that_is_away(hass, home, gallery, caplog, way):
    gallery.add(*range(5))
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 60)
    gallery.away = way
    start = home.clock.now()
    await watch(home, 4000, every=20)
    recent = home.clock.now() - 60
    assert shown(home, gallery, recent), "the photos from before go round"
    assert len(gallery.browsed) == 2
    assert gallery.browsed.total() < 40
    said = [r for r in caplog.records if r.name.startswith("custom_components")]
    assert [r.levelno for r in said].count(logging.WARNING) == 1
    assert not ir.async_get(hass).issues
    gallery.away = None
    gallery.add(5)
    await watch(home, 1200, every=20)
    assert 5 in shown(home, gallery, start)
    assert "gets photos again" in caplog.text


async def test_a_server_that_starts_later(hass, home, gallery):
    """Immich may load after this integration."""
    gallery.add(1, 2)
    gallery.away = "raises"
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 40)
    assert isinstance(home.page, SensorPage)
    gallery.away = None
    await watch(home, 90)
    assert shown(home, gallery)


async def test_odd_files_are_left_out(hass, home, gallery):
    gallery.add(1, 2, *range(10, 16))
    name = f"{SECRET}-{{}}".format
    gallery.files[name(10)] = b"no picture"
    gallery.files[name(11)] = b""
    gallery.kinds[name(12)] = "video/mp4"
    gallery.kinds[name(13)] = "audio/mpeg"
    del gallery.files[name(14)]
    gallery.files[name(15)] = gallery.files[name(15)][:60]
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 200)
    assert set(shown(home, gallery)) == {1, 2}
    assert not any(name(12) in url or name(13) in url for url in gallery.requests)
    tries = Counter(url.partition("?")[0] for url in gallery.requests)
    assert tries[f"http://ha.example:8123/fake/{name(10)}/thumbnail"] == 1


async def test_a_folder_of_odd_files_only(hass, home, gallery):
    for number in range(40):
        gallery.add(number)
        gallery.files[f"{SECRET}-{number}"] = b"no picture"
    await home.set_up(album(), sensor("sensor.a"))
    await rest(home)
    assert len(gallery.requests) <= 2 * module.TRIES, "with a pause in between"
    await watch(home, 600, every=20)
    assert isinstance(home.page, SensorPage)
    assert len(gallery.requests) == 80
    with pytest.raises(ServiceValidationError, match="nothing to show"):
        await act(hass, "show_page", page="Photos")


async def test_a_file_that_is_too_large(hass, home, gallery):
    gallery.add(1, 2)
    gallery.files[f"{SECRET}-1"] = file(1) + bytes(3000)
    with patch.object(module, "MOST_BYTES", 2000):
        await home.set_up(album())
        await watch(home, 60)
    assert set(shown(home, gallery)) == {2}


async def test_a_request_that_never_ends(hass, home, gallery):
    gallery.add(1)
    gallery.gate.clear()
    await home.set_up(sensor("sensor.a"))
    item = module.Item(f"{ALBUM}|{SECRET}-1", "http://photos.example/x/thumbnail")
    work = asyncio.ensure_future(module.async_picture(hass, item))
    await home.wait(module.PHOTO_TIMEOUT + 1)
    await home.wait(module.PHOTO_TIMEOUT + 1)
    with pytest.raises(module.AwayError, match="TimeoutError"):
        await work


async def test_the_photo_itself_when_there_is_no_good_thumbnail(hass, home, gallery):
    gallery.add(1, 2, 3)
    gallery.files[f"{SECRET}-1/thumbnail"] = file(1, (40, 30))
    gallery.files[f"{SECRET}-2/thumbnail"] = b"broken"
    await home.set_up(album())
    await watch(home, 60)
    assert set(shown(home, gallery)) == {1, 2, 3}
    full = {url for url in gallery.requests if url.endswith("/full")}
    assert full == {f"http://photos.example/{SECRET}-{n}/full" for n in (1, 2)}


async def test_a_source_that_hands_out_the_picture(hass, home, gallery):
    gallery.add(1)
    gallery.thumbnails = False
    gallery.images[f"{SECRET}-1"] = MediaImage(file(1), "image/png")
    await home.set_up(album())
    await watch(home, 10)
    assert shown(home, gallery) == [1]
    assert gallery.requests == []


# The album changes


async def test_photos_come_and_go(hass, home, gallery):
    gallery.add(1, 2, 3)
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 60)
    gallery.albums["one"].remove(f"{SECRET}-2")
    gallery.add(4)
    await watch(home, module.LIST_AGE + 40, every=20)
    start = home.clock.now()
    await watch(home, 200)
    assert set(shown(home, gallery, start)) == {1, 3, 4}


async def test_a_large_folder_is_read_again(hass, home, gallery):
    """The lot is drawn again, but what had its turn or is ready stays."""
    gallery.add(*range(30))
    with patch.object(module, "MOST_PHOTOS", 10):
        await home.set_up(album(dwell=100), **STILL)
        await watch(home, 600, every=10)
        (source,) = sources(home)
        found = shown(home, gallery)
        assert len(source._items) == 10
        stock = source._stock
        ready, seen = [p.media_id for p in stock.ready], list(stock.seen)
        assert ready
        source._list_due = 0
        assert await source._async_read_album()
        assert [p.media_id for p in stock.ready] == ready
        assert list(stock.seen) == seen
        assert len(source._items) == 10
        await watch(home, 8 * module.LIST_AGE, every=50)
        found = shown(home, gallery)
    assert len(set(found[:9])) == 9
    assert len(set(found)) > 15, "the others get a turn too"


async def test_an_empty_album_waits_for_photos(hass, home, gallery):
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 60)
    assert isinstance(home.page, SensorPage)
    gallery.add(1)
    await watch(home, module.EMPTY_WAIT + 20, every=2)
    assert shown(home, gallery) == [1] * len(shown(home, gallery)) != []
    assert not ir.async_get(hass).issues


async def test_an_album_that_was_emptied_shows_nothing_soon(hass, home, gallery):
    gallery.add(1, 2, 3)
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 60)
    gallery.albums["one"].clear()
    await watch(home, module.LIST_AGE + 2 * module.EMPTY_WAIT, every=20)
    start = home.clock.now()
    await watch(home, 60)
    assert not shown(home, gallery, start)


async def test_an_album_with_another_name_is_the_same(hass, home, gallery):
    gallery.add(1, 2)
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 30)
    gallery.titles["one"] = "Other"
    await watch(home, 2 * module.LIST_AGE, every=20)
    assert shown(home, gallery, home.clock.now() - 60)


async def test_an_album_that_is_gone_becomes_a_repair_and_heals(hass, home, gallery):
    gallery.add(1, 2)
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 30)
    lost = gallery.albums.pop("one")
    await watch(home, module.LIST_AGE, every=20)
    await fire(hass, home, 130)
    (issue,) = ir.async_get(hass).issues.values()
    assert issue.translation_key == "album_missing"
    assert issue.translation_placeholders == {"title": "Photos", "panel": "Panel"}
    (subentry,) = [s for s in home.entry.subentries.values() if s.title == "Photos"]
    assert issue.config_subentry_id == subentry.subentry_id
    start = home.clock.now()
    await watch(home, 60)
    assert not shown(home, gallery, start)
    gallery.albums["one"] = lost
    await watch(home, module.EMPTY_WAIT + 30, every=20)
    assert not ir.async_get(hass).issues
    assert shown(home, gallery, start)


async def test_a_source_that_is_away_for_a_day(hass, home, gallery):
    gallery.add(1, 2)
    gallery.away = "raises"
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 80000, every=900)
    await fire(hass, home, 130)
    assert not ir.async_get(hass).issues
    await watch(home, 10000, every=900)
    await fire(hass, home, 130)
    (issue,) = ir.async_get(hass).issues.values()
    assert issue.translation_key == "album_missing"


async def test_photos_that_never_arrive_become_a_repair(hass, home, gallery):
    """The album opens, but the address of Home Assistant does not work."""
    gallery.add(*range(20))
    files, gallery.files = gallery.files, {}
    await home.set_up(album(), sensor("sensor.a"))
    await watch(home, 80000, every=900)
    await fire(hass, home, 130)
    assert not ir.async_get(hass).issues
    await watch(home, 10000, every=900)
    await fire(hass, home, 130)
    (issue,) = ir.async_get(hass).issues.values()
    assert issue.translation_key == "album_missing"
    gallery.files = files
    await watch(home, 1000, every=20)
    assert shown(home, gallery)
    assert not ir.async_get(hass).issues


# Reload, entities and privacy


async def test_a_reload_goes_on_where_it_was(hass, home, gallery):
    gallery.add(*range(8))
    await home.set_up(album(), sensor("sensor.a"), **STILL)
    await watch(home, 40)
    asked = len(gallery.requests)
    assert asked < 8
    hass.config_entries.async_update_entry(
        home.entry, options={**STILL, "page_seconds": 9}
    )
    await hass.async_block_till_done()
    await watch(home, 120)
    found = shown(home, gallery)
    # Only the photo of that moment may be seen twice.
    assert len(set(found[:9])) == 8
    assert len(gallery.requests) == 8


async def test_a_reload_in_the_middle_of_a_request(hass, home, gallery):
    gallery.add(1, 2)
    gallery.gate.clear()
    await home.set_up(album(), sensor("sensor.a"))
    await home.wait(10)
    assert await hass.config_entries.async_reload(home.entry.entry_id)
    gallery.gate.set()
    await watch(home, 40)
    assert shown(home, gallery)


async def test_nothing_tells_what_the_photos_are(hass, home, gallery, caplog):
    caplog.set_level(logging.DEBUG, logger="custom_components.pixoo_claude")
    gallery.add(*range(6))
    gallery.files[f"{SECRET}-1"] = b"no picture"
    del gallery.files[f"{SECRET}-2"]
    chosen = {
        "media_content_id": f"{ALBUM}",
        "media_content_type": "image",
        "metadata": {"title": SECRET, "thumbnail": f"/{SECRET}"},
    }
    await home.set_up(
        page("Photos", "photos", album=chosen, album_parent=f"{ROOT}/{SECRET}"),
        sensor("sensor.a"),
    )
    await watch(home, 60)
    gallery.away = "raises"
    await watch(home, 3600, every=20)
    result = await async_get_config_entry_diagnostics(hass, home.entry)
    text = json.dumps(result)
    assert SECRET not in text
    assert "fake_album" not in text
    assert result["photos"][0]["photos"] == 6
    ours = [r for r in caplog.records if r.name.startswith("custom_components")]
    assert ours
    for record in ours:
        assert SECRET not in caplog.handler.format(record)
        assert "fake" not in caplog.handler.format(record)


async def test_picture_entity_shows_the_photo(hass, home, gallery):
    gallery.add(1)
    await home.set_up(album())
    await watch(home, 5)
    assert hass.states.get("image.panel_picture").state != "unavailable"


# Real parts of Home Assistant


async def test_a_folder_of_home_assistant(hass, home, gallery, tmp_path):
    """The local media source hands out paths, so nothing is downloaded."""
    folder = tmp_path / SECRET
    (folder / "more").mkdir(parents=True)
    for number in (1, 2):
        gallery.add(number)
        (folder / f"{number} ü.png").write_bytes(file(number))
    (folder / "more" / "3.png").write_bytes(file(3))
    (folder / "4.heic").write_bytes(b"\0\0\0\x18ftypheic")
    (folder / "5.svg").write_text("<svg/>")
    (folder / "6.mp4").write_bytes(b"")
    (folder / "7.jpg").mkdir()
    hass.config.media_dirs = {"local": str(tmp_path)}
    hass.data["media_source_local_source"].media_dirs = hass.config.media_dirs
    root = "media-source://media_source"
    await home.set_up(
        album(f"{root}/local/{SECRET}", f"{root}/local/."), sensor("sensor.a")
    )
    await watch(home, 60)
    assert set(shown(home, gallery)) == {1, 2}
    assert gallery.requests == []


async def test_a_signed_request_to_home_assistant_itself(
    hass, home, gallery, hass_client_no_auth
):
    """Immich hands out its photos through Home Assistant, which wants to know who."""
    from homeassistant.components.http import HomeAssistantView
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    class View(HomeAssistantView):
        url = "/fake/{name}/thumbnail"
        name = "fake"

        async def get(self, request, name):
            from aiohttp.web import Response

            return Response(body=gallery.files[name], content_type="image/png")

    assert await async_setup_component(hass, "http", {})
    hass.http.register_view(View())
    client = await hass_client_no_auth()
    assert (await client.get(f"/fake/{SECRET}-1/thumbnail")).status == 401
    hass.config.internal_url = str(client.make_url("")).rstrip("/")
    gallery.add(1)
    with patch.object(module, "async_get_clientsession", async_get_clientsession):
        item = module.Item("unused", f"/fake/{SECRET}-1/thumbnail")
        assert await module.async_picture(hass, item) == shrink(file(1))


# The form


def choice(media_id=ALBUM, *way):
    """Return what the media selector hands in."""
    steps = [{}, *({"media_content_id": item} for item in (*way, media_id))]
    return {
        "media_content_id": media_id,
        "media_content_type": "image",
        "metadata": {
            "title": SECRET,
            "media_class": "directory",
            "navigateIds": steps,
        },
    }


async def open_form(hass, home):
    flow = await add(hass, home.entry, "page")
    assert "photos" in flow["menu_options"]
    return await step(hass, flow, {"next_step_id": "photos"})


async def test_adding_a_page(hass, home, gallery):
    gallery.add(1, 2)
    await home.set_up()
    flow = await open_form(hass, home)
    assert flow["step_id"] == "photos"
    fields = flow["data_schema"].schema
    assert fields["album"].config["accept"] == ["directory"]
    result = await step(
        hass,
        flow,
        {
            "title": " Album ",
            "album": choice(ALBUM, ROOT, ALBUMS),
            "photos_when": "when_idle",
            "when": {"dwell": 30},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Album"
    assert result["data"] == {
        "kind": "photos",
        "album": choice(ALBUM, ROOT, ALBUMS),
        "album_parent": ALBUMS,
        "photos_when": "when_idle",
        "dwell": 30,
    }
    await hass.async_block_till_done()
    await watch(home, 10)
    assert isinstance(home.page, PhotoPage)


@pytest.mark.parametrize(
    ("media_id", "away", "error"),
    [
        (ALBUMS, None, "no_pictures"),
        (f"{ROOT}/albums|two", None, "no_pictures"),
        ("media-source://image", None, "no_pictures"),
        (ALBUM, "raises", "album_away"),
        ("media-source://nobody/x", None, "album_away"),
        ("https://photos.example", None, "album_away"),
    ],
)
async def test_errors_can_be_corrected(hass, home, gallery, media_id, away, error):
    gallery.add(1)
    await home.set_up()
    flow = await open_form(hass, home)
    gallery.away = away
    filled = {
        "title": "Photos",
        "album": choice(media_id),
        "photos_when": "in_turn",
        "when": {},
    }
    flow = await step(hass, flow, filled)
    assert flow["errors"] == {"album": error}
    gallery.away = None
    flow = await step(hass, flow, {**filled, "title": " ", "album": choice()})
    assert flow["errors"] == {"title": "title_needed"}
    result = await step(hass, flow, {**filled, "album": choice()})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


@pytest.mark.parametrize("trouble", ["no address", "no answer", "too slow", "gone"])
async def test_an_album_whose_photos_do_not_arrive(hass, home, gallery, trouble):
    """It opens all the same, so only a try can tell."""
    gallery.add(*range(5))
    await home.set_up()
    flow = await open_form(hass, home)
    filled = {
        "title": "Photos",
        "album": choice(),
        "photos_when": "in_turn",
        "when": {},
    }
    real, files = gallery.get, gallery.files

    class Broken(Answer):
        async def __aenter__(self):
            if trouble == "too slow":
                await asyncio.sleep(3600)
            raise ConnectionError(f"bad certificate of {self.url}")

    if trouble == "no address":
        # Immich hands out both sizes through Home Assistant.
        media = PlayMedia("/fake/any/full", "image/png")
        gallery.async_resolve_media = AsyncMock(return_value=media)
        hass.config.internal_url = None
        hass.config.api = None
    elif trouble == "gone":
        gallery.files = {}
    else:
        gallery.get = lambda url: Broken(gallery, url)
    asking = asyncio.ensure_future(step(hass, flow, filled))
    if trouble == "too slow":
        await home.wait(module.TRIAL_TIMEOUT + 1)
    flow = await asking
    assert flow["errors"] == {"album": "photos_away"}
    gallery.get, gallery.files = real, files
    hass.config.internal_url = "http://ha.example:8123"
    result = await step(hass, flow, filled)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_one_photo_that_is_gone_does_not_matter(hass, home, gallery):
    gallery.add(1, 2, 3)
    del gallery.files[f"{SECRET}-1"], gallery.files[f"{SECRET}-2"]
    look = await module.async_look(hass, ALBUM, None)
    assert await module.async_can_load(hass, look)
    gallery.files[f"{SECRET}-3"] = b"no picture"
    assert await module.async_can_load(hass, look), "it did arrive"


async def test_an_album_found_by_searching_has_no_known_folder(hass, home, gallery):
    """Else it would count as gone when it is only empty."""
    gallery.add(1)
    assert await module.async_find_parent(hass, choice(ALBUM, ROOT)) is None
    assert await module.async_find_parent(hass, choice(ALBUM, ROOT, ALBUMS)) == ALBUMS
    assert await module.async_find_parent(hass, {"media_content_id": ALBUM}) is None


async def test_changing_a_page_while_the_server_is_away(hass, home, gallery):
    gallery.add(1)
    await home.set_up(album(), sensor("sensor.a"))
    await rest(home)
    gallery.away = "raises"
    (subentry,) = [s for s in home.entry.subentries.values() if s.title == "Photos"]
    flow = await home.entry.start_subentry_reconfigure_flow(hass, subentry.subentry_id)
    assert flow["step_id"] == "photos"
    result = await step(
        hass,
        flow,
        {
            "title": "Photos",
            "album": dict(subentry.data["album"]),
            "photos_when": "in_turn",
            "when": {"dwell": 60},
        },
    )
    assert result["type"] is FlowResultType.ABORT
    changed = home.entry.subentries[subentry.subentry_id].data
    assert (changed["dwell"], changed["album_parent"]) == (60, ALBUMS)
    await hass.async_block_till_done()


async def test_no_photos_in_home_assistant(hass, home, tmp_path):
    await home.set_up()
    flow = await open_form(hass, home)
    assert (flow["type"], flow["reason"]) == (FlowResultType.ABORT, "no_photos")
    hass.config.media_dirs = {"local": str(tmp_path)}
    assert await async_setup_component(hass, "media_source", {})
    flow = await open_form(hass, home)
    assert flow["reason"] == "no_photos", "there is only an empty folder"
    (tmp_path / "a").mkdir()
    flow = await open_form(hass, home)
    assert flow["type"] is FlowResultType.FORM
