"""The rain map without the panel: places, the map, the radar and lightning.

The radar is not asked. Its answers are made here, in its own colours, for well-known
cities. All rain and all strikes are invented.
"""

from __future__ import annotations

import asyncio
import base64
from collections import deque
from datetime import timedelta
from io import BytesIO
import json
import logging
import math
from pathlib import Path
import re
import zlib

from PIL import Image
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude import rainradar, worldmap
from custom_components.pixoo_claude.flights import seen_from
from custom_components.pixoo_claude.mapview import TILE, Tile, View, place_at
from custom_components.pixoo_claude.pixelkit.canvas import SIZE
from custom_components.pixoo_claude.pixelkit.model import Echo, Ground
from custom_components.pixoo_claude.pixelkit.rainmap import BLANK, MIDDLE, ROWS
from custom_components.pixoo_claude.rainmap import RainMapSource
from custom_components.pixoo_claude.rainradar import (
    FAINT,
    INDEX,
    AwayError,
    read_coverage,
    read_index,
    read_tile,
    survey,
)
from custom_components.pixoo_claude.sources import Memory
from custom_components.pixoo_claude.strikes import find_lightning
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

CITIES = {
    "London": (51.51, -0.13),
    "New York": (40.71, -74.01),
    "Tokyo": (35.68, 139.69),
    "Sydney": (-33.87, 151.21),
    "Sao Paulo": (-23.55, -46.63),
    "Mumbai": (19.08, 72.88),
    "Cairo": (30.04, 31.24),
    "Singapore": (1.35, 103.82),
    "Berlin": (52.52, 13.40),
    "Madrid": (40.42, -3.70),
    "Mexico City": (19.43, -99.13),
    "Chicago": (41.88, -87.63),
    "Nairobi": (-1.29, 36.82),
    "Reykjavik": (64.15, -21.94),
    "Delhi": (28.61, 77.21),
    "Hamilton, Bermuda": (32.29, -64.78),
    "Taveuni, on the date line": (-16.85, -179.97),
    "Tromso": (69.65, 18.96),
    "Longyearbyen": (78.22, 15.65),
}
EVERYWHERE = pytest.mark.parametrize("home", CITIES.values(), ids=CITIES)

RAIN_20, RAIN_33, RAIN_45 = (0, 163, 224), (0, 74, 112), (255, 68, 0)
SNOW_20 = (127, 191, 255)
MIST = (130, 123, 105, 73)


# Places


@EVERYWHERE
def test_lamps_are_as_many_kilometres_everywhere(home):
    """Up is north, right is east, and the ring is as far as it says."""
    view = View(home, 30)
    for east, north in ((30, 0), (-30, 0), (0, 30), (0, -30), (20, -20)):
        x, y = view.lamp(place_at(home, east, north))
        assert x == pytest.approx(MIDDLE[0] + east / 2, abs=0.01)
        assert y == pytest.approx(MIDDLE[1] - north / 2, abs=0.01)
        found = seen_from(home, view.place(x, y))
        assert found == pytest.approx((east, north), abs=0.01)


@EVERYWHERE
@pytest.mark.parametrize("reach", [15, 30, 100])
def test_pixels_of_the_radar_are_finer_than_lamps(home, reach):
    """A pixel is smaller in the north, so the zoom depends on the latitude."""
    view = View(home, reach)
    around = 2 * math.pi * 6371 * math.cos(math.radians(home[0]))
    pixel_km = around / TILE / 2**view.zoom
    assert pixel_km < 1.25 * view.lamp_km
    assert view.zoom <= 7
    assert 1 <= len(view.tiles) <= 4
    for tile in view.tiles:
        assert 0 <= tile.x < 2**tile.zoom
        assert 0 <= tile.y < 2**tile.zoom


@EVERYWHERE
def test_a_pixel_and_its_place_agree(home):
    view = View(home, 30)
    x, y = view.pixel(home)
    assert math.hypot(*seen_from(home, view.pixel_place(x, y))) < view.lamp_km
    assert view.pixel(view.pixel_place(x, y)) == (x, y)


def test_a_known_tile():
    """The numbers in the tile of London are the same on every web map."""
    assert Tile(7, 63, 42) in View(CITIES["London"], 30).tiles


@pytest.mark.parametrize("lat", [90, 89.99, -90, 85.2])
def test_the_poles_do_no_harm(lat):
    """There is no radar, so all is empty."""
    view = View((lat, 10), 30)
    tiles = {tile: bytes([Echo.HEAVY]) * TILE**2 for tile in view.tiles}
    look = survey(view, tiles, 0)
    assert len(look.echoes) == SIZE * ROWS
    assert len(worldmap.read_ground(view)) == SIZE * ROWS


def test_at_the_date_line_east_goes_on():
    view = View(CITIES["Taveuni, on the date line"], 30)
    assert {tile.x for tile in view.tiles} == {0, 127}


# The map


def ground_at(ground, east, north):
    """Return what is so many kilometres from home, with a lamp of 2 km."""
    x, y = math.floor(MIDDLE[0] + east / 2), math.floor(MIDDLE[1] - north / 2)
    return ground[y * SIZE + x]


@pytest.mark.parametrize(
    ("city", "land", "water"),
    [
        ("New York", (-40, 30), (30, -40)),
        ("Tokyo", (-40, 20), (15, -20)),
        ("Sydney", (-40, 10), (40, 0)),
        ("Mumbai", (45, 20), (-40, 0)),
        ("Singapore", (0, 40), (0, -20)),
        ("Chicago", (-40, 0), (30, 10)),
        ("Reykjavik", (40, 0), (-20, 10)),
    ],
)
def test_coasts_are_where_they_are(city, land, water):
    """Also the shore of a large lake."""
    ground = worldmap.read_ground(View(CITIES[city], 30))
    assert ground_at(ground, *land) != Ground.WATER
    assert ground_at(ground, *water) == Ground.WATER


@pytest.mark.parametrize(
    "city", ["London", "Sao Paulo", "Cairo", "Berlin", "Madrid", "Mexico City", "Delhi"]
)
def test_inland_there_are_towns_and_rivers(city):
    """Without a coast there is still something to know the place by."""
    ground = worldmap.read_ground(View(CITIES[city], 30))
    assert ground.count(Ground.TOWN) > 200
    assert ground.count(Ground.RIVER) > 10
    assert ground.count(Ground.LAND) > 200


@pytest.mark.parametrize(
    "home",
    [
        (32.30, -64.78),  # Bermuda
        (-0.53, 166.93),  # Nauru
        (-29.03, 167.95),  # Norfolk Island
        (-27.12, -109.35),  # Easter Island
        (-37.11, -12.28),  # Tristan da Cunha
        (-15.96, -5.71),  # Saint Helena
        (-25.07, -130.10),  # Pitcairn
        (4.18, 73.51),  # Male
        (-19.05, -169.92),  # Niue
        (-8.52, 179.20),  # Funafuti
        (49.45, -2.58),  # Guernsey
        (36.40, 25.45),  # Santorini
        (24.55, -81.80),  # Key West
        (54.18, 7.89),  # Heligoland
    ],
)
@pytest.mark.parametrize("reach", [15, 30, 100])
def test_small_islands_are_on_the_map(home, reach):
    ground = worldmap.read_ground(View(home, reach))
    x, y = MIDDLE
    near = [
        ground[j * SIZE + i] for i in range(x - 6, x + 6) for j in range(y - 6, y + 6)
    ]
    assert any(near)


def test_the_cities_of_the_examples_are_up_to_date():
    """If this fails, run scripts/example_cities.py."""
    root = Path(__file__).resolve().parents[2]
    saved = json.loads((root / "examples" / "cities.json").read_text())
    places = {name.casefold(): home for name, home in CITIES.items()}
    for name, packed in saved.items():
        ground = zlib.decompress(base64.b64decode(packed))
        assert ground == worldmap.read_ground(View(places[name], 30)), name


def test_no_seams_between_cells():
    """Madrid lies above the 40th parallel, where two cells of the map meet."""
    ground = worldmap.read_ground(View(CITIES["Madrid"], 30))
    assert Ground.WATER not in ground
    ground = worldmap.read_ground(View((-30.0, -53.0), 30))
    assert ground.count(Ground.WATER) < 20


def test_a_damaged_map_is_noticed(tmp_path, monkeypatch):
    file = tmp_path / "world.map"
    file.write_bytes(b"something else")
    monkeypatch.setattr(worldmap, "FILE", file)
    with pytest.raises(ValueError, match="not a map"):
        worldmap.read_ground(View(CITIES["Berlin"], 30))


# The radar


def png(image):
    output = BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


def tile_png(view, tile, clouds):
    """Return a tile with clouds: how far east and north, how large, and a colour."""
    image = Image.new("RGBA", (TILE, TILE))
    world = TILE << tile.zoom
    for east, north, radius, colour in clouds:
        x, y = view.pixel(place_at(view.home, east, north))
        around = 2 * math.pi * 6371 * math.cos(math.radians(view.home[0]))
        box = math.ceil(1.2 * radius / (around / world)) + 1
        for i in range(x - box, x + box + 1):
            for j in range(y - box, y + box + 1):
                if (i % world // TILE, j // TILE) != (tile.x, tile.y):
                    continue
                at = seen_from(view.home, view.pixel_place(i % world, j))
                if math.dist(at, (east, north)) <= radius:
                    image.putpixel((i % TILE, j % TILE), (*colour, 255)[:4])
    return png(image)


def looked(home, *clouds, reach=30):
    view = View(home, reach)
    tiles = {tile: read_tile(tile_png(view, tile, clouds)) for tile in view.tiles}
    return survey(view, tiles, 1000.0)


@EVERYWHERE
@pytest.mark.parametrize("turn", [20, 200])
def test_rain_is_where_the_radar_saw_it(home, turn):
    """In every direction and at every latitude, the distance is right."""
    angle = math.radians(turn)
    look = looked(home, (24 * math.sin(angle), 24 * math.cos(angle), 6, RAIN_20))
    assert look.distance == pytest.approx(18, abs=1.6)
    lit = [divmod(at, SIZE) for at, echo in enumerate(look.echoes) if echo]
    x = sum(x + 0.5 for _, x in lit) / len(lit) - MIDDLE[0]
    y = MIDDLE[1] - sum(y + 0.5 for y, _ in lit) / len(lit)
    assert math.degrees(math.atan2(x, y)) % 360 == pytest.approx(turn, abs=4)
    assert math.hypot(x, y) * 2 == pytest.approx(24, abs=1)
    assert {look.echoes[y * SIZE + x] for y, x in lit} == {Echo.LIGHT}


def test_rain_here():
    assert looked(CITIES["Tokyo"], (0, 0, 8, RAIN_33)).distance == 0
    assert looked(CITIES["Tokyo"], (0, 9, 6, RAIN_33)).distance > 0


def test_strength_and_snow():
    home = CITIES["Berlin"]
    look = looked(home, (-20, 0, 8, RAIN_33), (20, 0, 8, RAIN_45), (0, 30, 3, SNOW_20))
    assert set(look.echoes) >= {Echo.RAIN, Echo.HEAVY}
    assert not look.snow
    assert looked(home, (10, 0, 8, SNOW_20)).snow


def test_rain_beyond_the_ring_is_drawn_and_not_near():
    look = looked(CITIES["Chicago"], (45, 0, 8, RAIN_33))
    assert look.distance is None
    assert any(look.echoes)


def test_noise_is_no_rain():
    """Single spots, as the radar in a large city sees them, and mist."""
    specks = [
        (6 * i - 25, 7 * j - 20, 1.3, RAIN_45) for i in range(8) for j in range(6)
    ]
    look = looked(CITIES["Mexico City"], *specks)
    assert look.distance is None
    assert not any(look.echoes)
    assert not any(looked(CITIES["Mexico City"], (0, 0, 20, MIST)).echoes)


def test_a_small_shower_with_mist_around_it_is_rain():
    look = looked(CITIES["Singapore"], (15, 0, 5, MIST), (15, 0, 2.5, RAIN_33))
    assert look.distance == pytest.approx(12.5, abs=1.6)


def test_colours_that_are_no_radar():
    """The service answers a wrong request with a picture of words."""
    notice = Image.new("RGBA", (TILE, TILE), (71, 112, 76, 0))
    notice.paste((0, 0, 0, 140), (40, 100, 216, 150))
    with pytest.raises(AwayError, match="unknown colours"):
        read_tile(png(notice))
    with pytest.raises(AwayError, match="unknown colours"):
        read_tile(png(Image.new("RGBA", (TILE, TILE), (200, 40, 200, 255))))
    with pytest.raises(AwayError, match="another size"):
        read_tile(png(Image.new("RGBA", (512, 512))))
    with pytest.raises(AwayError):
        read_tile(b"<html>")
    nearly = Image.new("RGBA", (TILE, TILE), (4, 160, 220, 255))
    assert set(read_tile(png(nearly))) == {Echo.LIGHT}
    assert set(read_tile(png(Image.new("RGBA", (TILE, TILE), MIST)))) == {FAINT}


def index(time, host="https://tilecache.rainviewer.com", path="/v2/radar/abc123"):
    past = [{"time": 400, "path": "/v2/radar/old"}, {"time": time, "path": path}]
    return {"version": "2.0", "host": host, "radar": {"past": past}}


@pytest.mark.parametrize(
    "answer",
    [
        None,
        {},
        {"host": "https://tilecache.rainviewer.com", "radar": {"past": []}},
        index(1000, host="http://tilecache.rainviewer.com"),
        index(1000, host="https://rainviewer.com.example.org"),
        index(1000, path="/v2/../secret?x=1"),
        index("soon"),
    ],
)
def test_an_index_that_is_not_understood(answer):
    with pytest.raises(AwayError):
        read_index(answer)


def test_index():
    frame = read_index(index(1000))
    assert frame.time == 1000
    assert frame.url == "https://tilecache.rainviewer.com/v2/radar/abc123"


def test_coverage():
    mask = Image.new("RGBA", (TILE, TILE), (0, 0, 0, 255))
    mask.paste((0, 0, 0, 0), (0, 0, TILE, 10))
    assert sum(read_coverage(png(mask))) == 10 * TILE


# All together, without a panel


class Service:
    """Answers like the radar service."""

    def __init__(self, hass, mocker, view):
        self.view = view
        self.mocker = mocker
        self.clouds = ()
        self.covered = True
        self.time = None
        self.lag = 300
        self.asked = []
        self.error = None
        self.no_list = False
        mocker.get(re.compile(r"https://[a-z]+\.rainviewer\.com/.*"), side_effect=self)

    async def __call__(self, method, url, data):
        from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse

        path = str(url)
        self.asked.append(path)
        now = dt_util.utcnow().timestamp()
        status, headers, body = 200, {}, b""
        if self.error is not None:
            status, headers = self.error
        elif self.no_list and "/coverage/" in path:
            status = 404
        elif path == INDEX:
            time = self.time or (now - self.lag) // 600 * 600
            body = json.dumps(index(time, path=f"/v2/radar/f{time:.0f}")).encode()
        else:
            tile = Tile(*map(int, re.search(r"/256/(\d+)/(\d+)/(\d+)/", path).groups()))
            if "/coverage/" in path:
                shade = 0 if self.covered else 255
                body = png(Image.new("RGBA", (TILE, TILE), (0, 0, 0, shade)))
            else:
                body = tile_png(self.view, tile, self.clouds)
        return AiohttpClientMockResponse(
            method, url, status=status, response=body, headers=headers
        )

    @property
    def tiles(self):
        return [url for url in self.asked if "/v2/radar/" in url]


class Bench:
    """One page and time."""

    def __init__(self, hass, freezer, service, **data):
        self.hass = hass
        self.freezer = freezer
        self.service = service
        self.now = 1000.0
        self.updates = 0
        self.entry = MockConfigEntry(domain="pixoo_claude")
        self.entry.add_to_hass(hass)
        self.memory = Memory()
        self.data = data
        self.load()

    def load(self):
        self.source = RainMapSource(
            self.hass,
            self.entry,
            "map",
            "Rain map",
            self.data,
            self.memory,
            lambda: self.now,
            self.update,
        )
        self.source.start()

    def update(self):
        self.updates += 1

    async def look(self):
        self.source.observe(self.now)
        await self.hass.async_block_till_done(wait_background_tasks=True)
        return self.source.page(self.now)

    async def wait(self, seconds, step=30):
        """Let time pass, as a panel does that looks now and then."""
        page = None
        while seconds > 0:
            self.now += min(step, seconds)
            self.freezer.tick(timedelta(seconds=min(step, seconds)))
            seconds -= step
            page = await self.look()
        return page


@pytest.fixture
async def service(hass, aioclient_mock, freezer, monkeypatch):
    freezer.move_to("2026-10-05T12:06:00+00:00")
    await hass.config.async_update(latitude=1.35, longitude=103.82)
    monkeypatch.setattr(rainradar.random, "uniform", lambda a, b: 0.0)
    return Service(hass, aioclient_mock, View((1.35, 103.82), 30))


NEAR = (20, 0, 6, RAIN_33)
FAR = (50, 0, 6, RAIN_33)


async def test_one_fetch_for_each_new_picture(hass, freezer, service):
    """In an hour there are 6 pictures. The place itself is never asked for."""
    service.clouds = (NEAR,)
    bench = Bench(hass, freezer, service)
    page = await bench.look()
    assert (page.distance, page.unit, page.reach) == (15, "km", 30)
    count = len(service.view.tiles)
    assert len(service.tiles) == count
    await bench.wait(3600)
    assert len(service.tiles) == 7 * count
    assert len(service.asked) <= 7 * (count + 1) + 1
    assert not [url for url in service.asked if "1.35" in url or "103.8" in url]
    page = bench.source.page(bench.now)
    assert len(page.before) == 5


async def test_pages_share_what_was_fetched(hass, freezer, service):
    bench = Bench(hass, freezer, service)
    await bench.look()
    asked = len(service.asked)
    second = Bench(hass, freezer, service)
    assert await second.look() is not None
    assert len(service.asked) == asked


async def test_near_and_news(hass, freezer, service):
    """In front once when rain comes, and not again for three hours."""
    service.clouds = (FAR,)
    bench = Bench(hass, freezer, service)
    page = await bench.look()
    assert page.distance is None
    assert not bench.source.is_news(bench.now)
    service.clouds = (NEAR,)
    page = await bench.wait(900)
    assert page.distance == 15
    assert bench.source.is_news(bench.now)
    assert not bench.source.is_news(bench.now)
    for clouds in ((FAR,), (NEAR,)):
        service.clouds = clouds
        await bench.wait(900)
        assert not bench.source.is_news(bench.now)
    service.clouds = (FAR,)
    await bench.wait(3 * 3600, step=300)
    assert not bench.source.is_news(bench.now)
    service.clouds = (NEAR,)
    await bench.wait(900)
    assert bench.source.is_news(bench.now)


async def test_rain_from_the_start_is_no_news(hass, freezer, service):
    service.clouds = (NEAR,)
    bench = Bench(hass, freezer, service)
    await bench.look()
    assert not bench.source.is_news(bench.now)


async def test_miles(hass, freezer, service):
    hass.config.units = US_CUSTOMARY_SYSTEM
    service.clouds = (NEAR,)
    bench = Bench(hass, freezer, service, near_km=32.19)
    page = await bench.look()
    assert (page.unit, page.reach) == ("mi", 20)
    assert page.distance in (9, 10)


async def test_service_away(hass, freezer, service, caplog):
    """The page hides after half an hour, asks less and less, and logs once."""
    service.clouds = (NEAR,)
    bench = Bench(hass, freezer, service)
    await bench.look()
    service.error = (500, {})
    assert await bench.wait(600) is not None
    assert await bench.wait(2400) is None
    asked = len(service.asked)
    await bench.wait(6 * 3600, step=60)
    assert len(service.asked) - asked <= 8
    said = [r for r in caplog.records if "rain radar" in r.getMessage()]
    assert len(said) == 1
    assert "status 500" in said[0].getMessage()
    assert "http" not in said[0].getMessage()
    assert not bench.source.reader.is_gone(bench.now)
    await bench.wait(20 * 3600, step=600)
    assert bench.source.reader.is_gone(bench.now)
    service.error = None
    caplog.set_level(logging.INFO)
    assert await bench.wait(3700, step=60) is not None
    assert not bench.source.reader.is_gone(bench.now)
    assert "the rain radar is back" in caplog.text


async def test_it_waits_as_long_as_the_service_wants(hass, freezer, service):
    service.error = (429, {"Retry-After": "7200"})
    bench = Bench(hass, freezer, service)
    await bench.look()
    await bench.wait(7100, step=100)
    assert len(service.asked) == 1
    await bench.wait(200, step=100)
    assert len(service.asked) == 2


async def test_a_service_that_stands_still(hass, freezer, service):
    """A picture of an hour ago does not show the weather."""
    service.clouds = (NEAR,)
    service.time = dt_util.utcnow().timestamp() - 3600
    bench = Bench(hass, freezer, service)
    assert await bench.look() is None


async def test_no_radar_here(hass, freezer, service):
    """Nobody knows, so there is no page that says it is dry."""
    service.covered = False
    bench = Bench(hass, freezer, service)
    assert await bench.look() is None
    assert not bench.source.reader.is_covered
    asked = len(service.asked)
    await bench.wait(6 * 3600, step=300)
    assert len(service.asked) - asked <= 6 * (len(service.view.tiles) + 1)
    service.clouds = (NEAR,)
    assert await bench.wait(3700, step=60) is not None
    assert bench.source.reader.is_covered


async def test_coverage_for_the_form(hass, service):
    home = (1.35, 103.82)
    assert await rainradar.async_is_covered(hass, home) is True
    assert await rainradar.async_is_covered(hass, (90, 0)) is False
    service.error = (500, {})
    assert await rainradar.async_is_covered(hass, CITIES["Berlin"]) is None


async def test_home_moves(hass, freezer, service):
    """Another home begins anew, with another map."""
    bench = Bench(hass, freezer, service)
    before = await bench.look()
    await hass.config.async_update(latitude=41.88, longitude=-87.63)
    service.view = View((41.88, -87.63), 30)
    after = await bench.look()
    assert before.ground != after.ground


async def test_a_broken_map_still_shows_rain(hass, freezer, service, monkeypatch):
    def fail(view):
        raise OSError

    monkeypatch.setattr("custom_components.pixoo_claude.rainmap.read_ground", fail)
    service.clouds = (NEAR,)
    page = await Bench(hass, freezer, service).look()
    assert page.ground == BLANK
    assert page.distance == 15


async def test_diagnostics_do_not_tell_the_place(hass, freezer, service):
    service.clouds = (NEAR,)
    bench = Bench(hass, freezer, service)
    await bench.look()
    assert set(bench.source.reader.describe()) == {
        "radar_age_s",
        "radar_covers_home",
        "failures_in_a_row",
    }


# Lightning


def add_sensors(hass, name="lightning", **more):
    registry = er.async_get(hass)
    for kind in ("azimuth", "counter", "distance"):
        registry.async_get_or_create(
            "sensor",
            "blitzortung",
            f"{name}-{kind}",
            suggested_object_id=f"{name}_{kind}",
            **more,
        )


def strike(hass, east, north, home=(1.35, 103.82), name="lightning", place=True):
    """Write a strike the way the integration does: azimuth first, then distance."""
    lat, lon = place_at(home, east, north)
    more = {"lat": round(lat, 5), "lon": round(lon, 5)} if place else {}
    turn = round(math.degrees(math.atan2(east, north))) % 360
    hass.states.async_set(f"sensor.{name}_azimuth", str(turn), more)
    far = round(math.hypot(east, north), 1)
    hass.states.async_set(
        f"sensor.{name}_distance", str(far), {"unit_of_measurement": "km", **more}
    )


async def lightning(hass, freezer, service, **data):
    add_sensors(hass)
    bench = Bench(hass, freezer, service, **{"lightning": True, **data})
    await bench.look()
    return bench


async def test_finds_the_sensors(hass):
    assert find_lightning(hass) == {}
    add_sensors(hass)
    add_sensors(hass, "off", disabled_by=er.RegistryEntryDisabler.USER)
    assert find_lightning(hass) == {
        "sensor.lightning_distance": "sensor.lightning_azimuth"
    }


@pytest.mark.parametrize("place", [True, False])
async def test_strikes_on_the_map(hass, freezer, service, place):
    """With their place, or as older versions tell them."""
    bench = await lightning(hass, freezer, service)
    strike(hass, 21, 0.2, place=place)
    strike(hass, -15, 15, place=place)  # both in the same moment
    strike(hass, 0, 90, place=place)
    await hass.async_block_till_done()
    page = bench.source.page(bench.now)
    assert {(dot.x, dot.y) for dot in page.strikes} == {(42, 25), (24, 18)}
    assert page.strike_distance == 21
    assert (page.star.x, page.star.y) == (42, 25)


async def test_strikes_get_old_and_go(hass, freezer, service):
    bench = await lightning(hass, freezer, service)
    strike(hass, 20, 0)
    await hass.async_block_till_done()
    ages = []
    for _ in range(4):
        page = bench.source.page(bench.now)
        ages.append([dot.age for dot in page.strikes])
        assert bench.source.next_change(bench.now) is not None
        await bench.wait(301)
    assert ages == [[0], [1], [2], []]


async def test_what_the_caption_is_about(hass, freezer, service):
    """Rain goes first, unless lightning is close."""
    service.clouds = (NEAR,)
    bench = await lightning(hass, freezer, service)
    strike(hass, 20, 0)
    await hass.async_block_till_done()
    page = bench.source.page(bench.now)
    assert (page.distance, page.strike_distance) == (15, None)
    strike(hass, 8, 0)
    await hass.async_block_till_done()
    assert bench.source.page(bench.now).strike_distance == 8


async def test_lightning_is_never_news(hass, freezer, service):
    """It may not be used as a warning."""
    bench = await lightning(hass, freezer, service)
    assert not bench.source.is_news(bench.now)
    strike(hass, 1, 0)
    await hass.async_block_till_done()
    assert bench.source.page(bench.now).strike_distance == 1
    assert not bench.source.is_news(bench.now)


async def test_a_lost_connection_is_no_strike(hass, freezer, service):
    """When it is back, the integration writes the last strike once more."""
    bench = await lightning(hass, freezer, service)
    strike(hass, 6, 0)
    await hass.async_block_till_done()
    await bench.wait(1000)
    hass.states.async_set("sensor.lightning_distance", "unavailable")
    strike(hass, 6, 0)
    await hass.async_block_till_done()
    assert bench.source.page(bench.now).strikes == ()
    strike(hass, 7, 0)
    await hass.async_block_till_done()
    assert len(bench.source.page(bench.now).strikes) == 1


async def test_a_new_unit_is_no_strike(hass, freezer, service):
    bench = await lightning(hass, freezer, service)
    strike(hass, 6, 0)
    await hass.async_block_till_done()
    updates = bench.updates
    state = hass.states.get("sensor.lightning_distance")
    hass.states.async_set(
        state.entity_id, "3.7", {**state.attributes, "unit_of_measurement": "mi"}
    )
    await hass.async_block_till_done()
    assert bench.updates == updates


async def test_lightning_can_be_switched_off(hass, freezer, service):
    bench = await lightning(hass, freezer, service, lightning=False)
    strike(hass, 6, 0)
    await hass.async_block_till_done()
    assert bench.source.page(bench.now).strikes == ()


async def test_strikes_without_a_radar(hass, freezer, service):
    """The map also works for lightning alone."""
    service.error = (500, {})
    bench = await lightning(hass, freezer, service)
    assert bench.source.page(bench.now) is None
    strike(hass, 12, 0)
    await hass.async_block_till_done()
    page = bench.source.page(bench.now)
    assert (page.echoes, page.strike_distance) == (b"", 12)


async def test_a_large_storm(hass, freezer, service):
    """A strike at each lamp at most, however many there are."""
    bench = await lightning(hass, freezer, service)
    for number in range(1000):
        strike(hass, 5 + number % 7, 5 + number / 1000)
    await hass.async_block_till_done()
    assert isinstance(bench.source._strikes._kept, deque)
    assert len(bench.source._strikes._kept) <= 300
    assert len(bench.source.page(bench.now).strikes) < 12


async def test_a_reload_keeps_rain_and_strikes(hass, freezer, service):
    service.clouds = (NEAR,)
    bench = await lightning(hass, freezer, service)
    strike(hass, 12, 0)
    await hass.async_block_till_done()
    before = bench.source.page(bench.now)
    bench.source.stop()
    service.error = (500, {})
    bench.load()
    after = await bench.look()
    assert after == before
    await asyncio.sleep(0)
