"""Aircraft: the radar, the one overhead, and that nothing tells where home is.

Home is an invented point in the ocean, and so is every flight.
"""

from dataclasses import dataclass, field
from itertools import pairwise
import json
import logging
import math

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude import drawing
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.flights import read_area, seen_from
from custom_components.pixoo_claude.pixelkit.model import (
    MessagePage,
    OverheadPage,
    RadarPage,
    SensorPage,
    Style,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from .conftest import page, sensor
from .test_entities import act, fire
from .test_flows import add, step

HOME = (31.2345, -41.8765)
R = 6371.0
KNOT = 1.852 / 3600


def place(home, east, north):
    """Return the coordinates of a point some kilometres from another."""
    far, turn = math.hypot(east, north) / R, math.atan2(east, north)
    lat, lon = map(math.radians, home)
    new = math.asin(
        math.sin(lat) * math.cos(far) + math.cos(lat) * math.sin(far) * math.cos(turn)
    )
    lon += math.atan2(
        math.sin(turn) * math.sin(far) * math.cos(lat),
        math.cos(far) - math.sin(lat) * math.sin(new),
    )
    return math.degrees(new), math.degrees(lon)


def bounds_of(home, radius_km):
    """Write an area as FlightRadarAPI does: north, south, west, east."""
    south, west = place(home, -radius_km, -radius_km)
    north, east = place(home, radius_km, radius_km)
    return f"{north},{south},{west},{east}"


@dataclass
class Plane:
    """One aircraft that flies straight on."""

    name: str
    east: float
    north: float
    heading: float
    knots: float = 250
    extra: dict = field(default_factory=dict)

    def at(self, seconds):
        far = self.knots * KNOT * seconds
        turn = math.radians(self.heading)
        return self.east + math.sin(turn) * far, self.north + math.cos(turn) * far

    def facts(self, seconds):
        lat, lon = place(HOME, *self.at(seconds))
        return {
            "id": self.name,
            "flight_number": self.name,
            "callsign": f"C{self.name}",
            "airline_short": "Example Air",
            "airline_iata": "ZZ",
            "aircraft_code": "A20N",
            "airport_origin_code_iata": "LHR",
            "airport_origin_city": "London",
            "airport_destination_code_iata": "HND",
            "airport_destination_city": "Tokyo",
            "latitude": round(lat, 4),
            "longitude": round(lon, 4),
            "altitude": 3000,
            "vertical_speed": -700,
            "heading": self.heading,
            "ground_speed": self.knots,
            "on_ground": 0,
            "distance": 123456,  # in a unit nobody told us
            "coordinates": [[lat, lon]],
            **self.extra,
        }


class Sky:
    """The Flightradar24 integration, with an update every 20 seconds."""

    def __init__(self, hass, home, radius_km=50.0, name="wide"):
        self.hass, self.home = hass, home
        self.radius_km = radius_km
        entry = MockConfigEntry(domain="flightradar24", entry_id=name)
        entry.add_to_hass(hass)
        self.entity_id = (
            er.async_get(hass)
            .async_get_or_create(
                "sensor",
                "flightradar24",
                f"{name}_flightradar24_in_area",
                suggested_object_id="flightradar24_current_in_area",
                config_entry=entry,
            )
            .entity_id
        )
        self.planes = []
        self.start = home.clock.now()
        self.update()

    @property
    def now(self):
        return self.home.clock.now() - self.start

    def update(self):
        """Write what the feed says now. Like the original, only changes count."""
        flights = [
            facts
            for plane in self.planes
            if max(map(abs, plane.at(self.now))) <= self.radius_km
            for facts in [plane.facts(self.now)]
        ]
        self.hass.states.async_set(
            self.entity_id,
            str(len(flights)),
            {"flights": flights, "bounds": bounds_of(HOME, self.radius_km)},
        )

    async def fly(self, seconds, every=20):
        """Let time pass, with updates."""
        end = self.home.clock.now() + seconds
        while (left := end - self.home.clock.now()) > 0.001:
            self.update()
            await self.home.wait(min(every, left))

    def overhead_since(self, moment):
        """Return (time, flight number) of each takeover."""
        found = []
        for upload in self.home.panel.uploads:
            shown = self.home.painter.pages[upload.frames[0]]
            if upload.at < moment or not isinstance(shown, OverheadPage):
                continue
            if (
                not found
                or found[-1][1] != shown.flight.number
                or (upload.at - found[-1][0] > 100)
            ):
                found.append((upload.at, shown.flight.number))
        return found


def flights(sky, **data):
    return page("Sky", "flights", entity_id=sky.entity_id, **data)


@pytest.fixture
async def sky(hass, home):
    hass.states.async_set("sensor.a", "1")
    return Sky(hass, home)


# The map


@pytest.mark.parametrize("radius_km", [1, 50, 200])
@pytest.mark.parametrize("latitude", [-52.0, 0.0, 31.2, 64.5])
@pytest.mark.parametrize("longitude", [-41.0, 179.9])
def test_middle_and_reach_of_an_area(latitude, longitude, radius_km):
    """The mean of the degrees is 4 km off for a large area far north."""
    home = (latitude, longitude)
    north, south, west, east = map(float, bounds_of(home, radius_km).split(","))
    east = (east + 180) % 360 - 180
    middle, reach = read_area(f"{north},{south},{west},{east}")
    assert math.hypot(*seen_from(home, middle)) < 0.01
    assert reach == pytest.approx(radius_km, rel=0.001)


@pytest.mark.parametrize(
    "bounds", [None, "", "1,2,3", "a,b,c,d", "1,2,3,4", "nan,1,2,3", 5, "95,1,2,3"]
)
def test_area_that_is_none(bounds):
    assert read_area(bounds) is None


@pytest.mark.parametrize(
    ("east", "north"), [(3, 0), (0, 3), (-20, 7), (150, -150), (0, 0)]
)
def test_seen_from_home(east, north):
    assert seen_from(HOME, place(HOME, east, north)) == pytest.approx(
        (east, north), abs=0.001
    )


# The radar


async def test_radar_is_shown_while_something_flies(hass, home, sky):
    await home.set_up(flights(sky), sensor("sensor.a"))
    start = home.clock.now()
    await sky.fly(60)
    assert {type(p) for p in home.seen_since(start)} <= {SensorPage}
    sky.planes = [Plane("ZZ1", -20, 30, 90, knots=0)]
    start = home.clock.now()
    await sky.fly(40)
    shown = home.seen_since(start)
    assert {type(p) for p in shown} == {SensorPage, RadarPage}
    radar = next(p for p in shown if isinstance(p, RadarPage))
    assert (radar.reach, radar.unit) == (50, "km")
    (flight,) = radar.flights
    assert flight.distance == pytest.approx(36, abs=1.5)
    assert flight.bearing == pytest.approx(326, abs=3)
    assert flight.origin.city == "London"
    sky.planes = []
    await sky.fly(20)
    start = home.clock.now()
    await sky.fly(60)
    assert {type(p) for p in home.seen_since(start)} <= {SensorPage}


@pytest.mark.parametrize(
    "change",
    [
        {"on_ground": 1},
        {"on_ground": True},
        {"on_ground": "1"},
        {"on_ground": None, "altitude": 0},
        {"latitude": None},
        {"longitude": "N/A"},
        {"latitude": 1234},
    ],
)
async def test_what_does_not_fly_is_left_out(hass, home, sky, change):
    sky.planes = [Plane("ZZ1", -20, 30, 90, extra=change)]
    await home.set_up(flights(sky), sensor("sensor.a"))
    await sky.fly(60)
    assert all(isinstance(p, SensorPage) for p in home.seen_since(0))


async def test_corners_of_the_area_are_out_of_range(hass, home, sky):
    sky.planes = [Plane("ZZ1", 45, 45, 0, knots=0)]
    await home.set_up(flights(sky), sensor("sensor.a"))
    await sky.fly(40)
    assert all(isinstance(p, SensorPage) for p in home.seen_since(0))


async def test_aircraft_move_between_updates_and_are_given_up(hass, home, sky):
    plane = Plane("ZZ1", -30, 20, 90, knots=480)
    sky.planes = [plane]
    await home.set_up(flights(sky, overhead_km=0))
    start = home.clock.now()
    seen = home.clock.now() - sky.start
    sky.update()
    await home.wait(80)  # no update comes
    assert home.page.flights[0].distance == pytest.approx(
        math.hypot(*plane.at(seen + 76)), abs=2
    )
    assert len(home.seen_since(start)) >= 6
    assert home.panel.channel == 0
    await home.wait(30)
    assert home.panel.channel == 1, "nobody knows where it is by now"


async def test_a_repeated_position_gets_old(hass, home, sky):
    """The feed goes on with the last position of an aircraft it lost."""
    lost, other = Plane("ZZ1", -30, 20, 90), Plane("ZZ2", 30, 20, 0, knots=100)
    lat, lon = place(HOME, -30, 20)
    lost.extra = {"latitude": lat, "longitude": lon}
    sky.planes = [lost, other]
    await home.set_up(flights(sky, overhead_km=0))
    await sky.fly(60)
    assert len(home.page.flights) == 2
    await sky.fly(60)
    assert [f.number for f in home.page.flights] == ["ZZ2"]


async def test_a_helicopter_may_stand_still(hass, home, sky):
    still, other = Plane("ZZ1", -30, 20, 90, knots=0), Plane("ZZ2", 30, 9, 0, knots=99)
    sky.planes = [still, other]
    await home.set_up(flights(sky, overhead_km=0))
    await sky.fly(200)
    assert len(home.page.flights) == 2


async def test_radar_keeps_the_limit_on_pushes(hass, home, sky):
    sky.planes = [Plane(f"ZZ{n}", n * 4 - 30, -40, n * 5, knots=450) for n in range(15)]
    await home.set_up(flights(sky, overhead_km=0))
    await sky.fly(300)
    times = [upload.at for upload in home.panel.uploads]
    assert min(b - a for a, b in pairwise(times)) >= 5
    assert len(times) <= 61


async def test_range_can_be_chosen_and_follows_the_unit(hass, home, sky):
    hass.config.units = US_CUSTOMARY_SYSTEM
    sky.planes = [Plane("ZZ1", 0, 30, 90, knots=0), Plane("ZZ2", 0, 10, 90, knots=0)]
    await home.set_up(flights(sky, radar_km=20))
    await sky.fly(20)
    assert (home.page.reach, home.page.unit) == (12.4, "mi")
    assert [(f.number, f.distance) for f in home.page.flights] == [("ZZ2", 6.2)]


async def test_sensor_that_is_away(hass, home, sky):
    sky.planes = [Plane("ZZ1", -20, 30, 90)]
    await home.set_up(flights(sky), sensor("sensor.a"))
    await sky.fly(20)
    hass.states.async_set(sky.entity_id, "unavailable")
    await home.wait(20)
    start = home.clock.now()
    await home.wait(60)
    assert not any(isinstance(p, RadarPage) for p in home.seen_since(start))
    with pytest.raises(ServiceValidationError, match="nothing to show"):
        await act(hass, "show_page", page="Sky")
    sky.update()
    start = home.clock.now()
    await home.wait(20)
    assert any(isinstance(p, RadarPage) for p in home.seen_since(start))


async def test_radar_can_be_asked_for_with_a_clear_sky(hass, home, sky):
    await home.set_up(flights(sky), sensor("sensor.a"))
    await act(hass, "show_page", page="sky", duration=10)
    await home.wait(4)
    assert home.page == RadarPage("Sky", (), 50, "km")


async def test_without_bounds_home_assistant_knows_home(hass, home, sky):
    hass.config.latitude, hass.config.longitude = HOME
    lat, lon = place(HOME, 3, 4)
    flight = {"id": "x", "latitude": lat, "longitude": lon}
    hass.states.async_set(sky.entity_id, "1", {"flights": [flight, None, 7]})
    await home.set_up(flights(sky, overhead_km=0))
    assert home.page.reach == 50
    assert [f.distance for f in home.page.flights] == [5.0]


# The closer radar


def radars_since(home, moment):
    """Return the radars that were shown, without the frames of the beam."""
    return [p for p in home.seen_since(moment) if isinstance(p, RadarPage)]


@pytest.mark.parametrize("knots", [130, 250, 470])
@pytest.mark.parametrize("others", [0, 1])
async def test_the_one_that_comes_is_seen_flying_in(hass, home, sky, knots, others):
    """On a radar of 50 km it would be in the middle from the start."""
    sky.planes = [Plane("ZZ1", -12, 0.3, 90, knots=knots)]
    sky.planes += [Plane("ZZ2", 0.5, 1.5, 0, knots=0)] * others
    await home.set_up(flights(sky, how_often="events"), sensor("sensor.a"))
    await sky.fly(12 / (knots * KNOT))
    shown = radars_since(home, 0)
    assert len({page.reach for page in shown}) == 1, "the scale may not jump"
    (reach,) = {page.reach for page in shown}
    away = [f.distance / reach for page in shown for f in page.flights if f.coming]
    assert len(away) == len(shown)
    assert 0.6 <= away[0] <= 1
    assert away == sorted(away, reverse=True)
    assert away[0] - away[-1] >= 0.3
    assert len(set(away)) >= 4


async def test_zoom_is_a_choice(hass, home, sky):
    sky.planes = [Plane("ZZ1", -10, 0, 90)]
    await home.set_up(
        flights(sky, how_often="events", zoom_in=False), sensor("sensor.a")
    )
    await sky.fly(90)
    assert {page.reach for page in radars_since(home, 0)} == {50}


async def test_radar_of_its_own_turn_keeps_its_range(hass, home, sky):
    sky.planes = [Plane("ZZ1", -20, 30, 90, knots=0)]
    await home.set_up(flights(sky))
    await sky.fly(60)
    assert {page.reach for page in radars_since(home, 0) if page.flights} == {50}


@pytest.mark.parametrize("zoom_in", [True, False])
async def test_small_range_never_hides_the_one_that_comes(hass, home, sky, zoom_in):
    sky.planes = [Plane("ZZ1", -10, 0, 90)]
    await home.set_up(
        flights(sky, how_often="events", radar_km=2, zoom_in=zoom_in),
        sensor("sensor.a"),
    )
    await sky.fly(90)
    shown = radars_since(home, 0)
    assert shown
    assert all(any(f.coming for f in page.flights) for page in shown)


async def test_closer_radar_in_miles(hass, home, sky):
    hass.config.units = US_CUSTOMARY_SYSTEM
    sky.planes = [Plane("ZZ1", -10, 0, 90)]
    await home.set_up(flights(sky, how_often="events"), sensor("sensor.a"))
    await sky.fly(90)
    assert {(p.reach, p.unit) for p in radars_since(home, 0)} == {(4, "mi")}


# Overhead


@pytest.mark.parametrize("knots", [130, 250, 470])
@pytest.mark.parametrize("phase", [0, 5, 10, 15])
async def test_overhead_comes_on_time_once(hass, home, sky, knots, phase):
    """Updates come every 20 s, in which it flies up to 5 km."""
    plane = Plane("ZZ1", -25, 0.5, 90, knots=knots)
    crossing = 25 / (knots * KNOT)
    await home.set_up(flights(sky), sensor("sensor.a"), page_seconds=8)
    await home.wait(phase)
    plane.east -= knots * KNOT * sky.now
    sky.planes = [plane]
    start = home.clock.now()
    await sky.fly(2 * crossing)
    ((shown, number),) = sky.overhead_since(start)
    assert number == "ZZ1"
    assert -16 <= shown - start - crossing <= 1
    visit = [
        upload.at
        for upload in home.panel.uploads
        if upload.at > shown
        and not isinstance(home.painter.pages[upload.frames[0]], OverheadPage)
    ]
    assert 10 <= visit[0] - shown <= 32
    # The burst is single frames that end on the still.
    burst = [u for u in home.panel.uploads if shown <= u.at < visit[0]]
    assert len(burst) <= 6 + 1  # and one update of its facts at most
    assert burst[-1].frames[0] in home.painter.stills


async def test_overhead_goes_back_to_the_page_it_covered(hass, home, sky):
    hass.states.async_set("sensor.b", "2")
    sky.planes = [Plane("ZZ1", -6, 0, 90)]
    await home.set_up(
        sensor("sensor.a"),
        flights(sky, dwell=300),
        sensor("sensor.b"),
        bars_per_page=1,
        page_seconds=300,
    )
    await sky.fly(120)
    order = [type(p).__name__ for p in home.seen_since(0)]
    # The radar shows it coming, so it is in front of the page before.
    assert order[0] == "SensorPage"
    turn = order.index("OverheadPage")
    assert set(order[:turn]) == {"SensorPage", "RadarPage"}
    after = [name for name in order[turn:] if name != "OverheadPage"]
    assert set(after) == {"SensorPage"}
    assert {
        p.readings[0].label for p in home.seen_since(0)[turn:] if hasattr(p, "readings")
    } == {"sensor.a"}


@pytest.mark.parametrize("miss", [1.4, 10])
async def test_passing_by_is_not_overhead(hass, home, sky, miss):
    sky.planes = [Plane("ZZ1", -20, miss, 90)]
    await home.set_up(flights(sky))
    await sky.fly(400)
    assert sky.overhead_since(0) == []


async def test_turning_away_in_time_is_noticed(hass, home, sky):
    plane = Plane("ZZ1", -10, 0, 90)
    sky.planes = [plane]
    await home.set_up(flights(sky))
    await sky.fly(20)
    plane.east, plane.north = plane.at(sky.now)
    plane.heading = 0
    plane.north -= plane.knots * KNOT * sky.now
    await sky.fly(200)
    assert sky.overhead_since(0) == []


@pytest.mark.parametrize("settings", [{"overhead_km": 0}, {"overhead_km": 0.2}])
async def test_overhead_distance_is_a_choice(hass, home, sky, settings):
    sky.planes = [Plane("ZZ1", -10, 0.5, 90)]
    await home.set_up(flights(sky, **settings))
    await sky.fly(300)
    assert sky.overhead_since(0) == []


async def test_condition_of_the_page_counts_for_both(hass, home, sky):
    hass.states.async_set("input_boolean.film", "on")
    sky.planes = [Plane("ZZ1", -10, 0, 90)]
    await home.set_up(
        flights(sky, show_entity="input_boolean.film", show_states=["off"]),
        sensor("sensor.a"),
    )
    await sky.fly(200)
    assert all(isinstance(p, SensorPage) for p in home.seen_since(0))


async def test_circling_counts_again_after_a_while(hass, home, sky):
    plane = Plane("ZZ1", 0, 0, 90)
    await home.set_up(flights(sky))
    sky.planes = [plane]

    async def cross():
        plane.east = -5 - plane.knots * KNOT * sky.now
        start = home.clock.now()
        await sky.fly(90)
        return len(sky.overhead_since(start))

    assert await cross() == 1
    plane_away = [*sky.planes]
    for wait, count in ((200, 0), (200, 0), (700, 1)):
        sky.planes = []
        await sky.fly(wait)
        sky.planes = plane_away
        assert await cross() == count, wait


async def test_two_at_once_shows_the_nearer_one(hass, home, sky):
    sky.planes = [Plane("ZZ1", -8, 0.8, 90), Plane("ZZ2", 0.3, -8, 0)]
    await home.set_up(flights(sky))
    await sky.fly(200)
    assert [number for _, number in sky.overhead_since(0)] == ["ZZ2"]


async def test_busy_airport_leaves_room_for_the_pages(hass, home, sky):
    """One every 60 seconds, all day."""
    await home.set_up(flights(sky, dwell=20), sensor("sensor.a"), page_seconds=20)
    step_km = 250 * KNOT * 60
    sky.planes = [Plane(f"ZZ{n}", -5 - n * step_km, 0, 90) for n in range(62)]
    start = home.clock.now()
    await sky.fly(3600)
    taken, since = 0.0, None
    for upload in home.panel.uploads:
        over = isinstance(home.painter.pages[upload.frames[0]], OverheadPage)
        if over and since is None:
            since = upload.at
        elif not over and since is not None:
            taken += upload.at - since
            since = None
    turns = sky.overhead_since(start)
    assert 20 <= len(turns) <= 30
    assert len({number for _, number in turns}) == len(turns)
    assert all(b[0] - a[0] >= 120 for a, b in pairwise(turns))
    assert taken <= 3600 * 0.3
    assert {type(p) for p in home.seen_since(start)} == {
        SensorPage,
        RadarPage,
        OverheadPage,
    }


async def test_alert_and_message_go_before_an_aircraft(hass, home, sky):
    sky.planes = [Plane("ZZ1", -9, 0, 90)]  # overhead after 70 s
    await home.set_up(
        flights(sky), sensor("sensor.a", critical=50), alert_seconds=30, page_seconds=8
    )
    await sky.fly(40)
    await act(hass, "show_message", title="Dinner", duration=70)
    start = home.clock.now()
    await sky.fly(60)
    assert {type(p) for p in home.seen_since(start)} == {MessagePage}
    await sky.fly(60)
    assert sky.overhead_since(0) == [], "it is gone, so it is not shown later"


@pytest.mark.parametrize("what", ["alert", "message"])
async def test_alert_or_message_covers_an_aircraft(hass, home, sky, what):
    sky.planes = [Plane("ZZ1", -5, 0, 90)]
    await home.set_up(flights(sky), sensor("sensor.a", critical=50), alert_seconds=40)
    while not isinstance(home.page, OverheadPage):
        await sky.fly(1, every=1)
        assert home.clock.now() < 1100
    if what == "alert":
        hass.states.async_set("sensor.a", "60")
    else:
        await act(hass, "show_message", title="Dinner", duration=40)
    await home.wait(4)
    assert isinstance(home.page, SensorPage if what == "alert" else MessagePage)
    start = home.clock.now()
    await sky.fly(100)
    assert not any(isinstance(p, OverheadPage) for p in home.seen_since(start))


async def test_a_usage_level_covers_an_aircraft(hass, home, sky):
    from .test_v1_bugs import usage_entity

    usage = usage_entity(hass, "session_usage_percent", state="40")
    sky.planes = [Plane("ZZ1", -5, 0, 90)]
    await home.set_up(flights(sky))
    while not isinstance(home.page, OverheadPage):
        await sky.fly(1, every=1)
        assert home.clock.now() < 1100
    hass.states.async_set(usage, "80")
    await home.wait(5)
    assert home.page.highlight


async def test_nothing_while_the_screen_is_off_nor_later(hass, home, sky):
    sky.planes = [Plane("ZZ1", -8, 0, 90)]
    await home.set_up(flights(sky), sensor("sensor.a"))
    light = {"entity_id": "light.panel_screen"}
    await hass.services.async_call("light", "turn_off", light, blocking=True)
    count = len(home.panel.uploads)
    await sky.fly(150)
    assert len(home.panel.uploads) == count
    await hass.services.async_call("light", "turn_on", light, blocking=True)
    await sky.fly(60)
    assert sky.overhead_since(0) == []


async def test_panel_that_was_away_gets_no_old_aircraft(hass, home, sky):
    await home.set_up(flights(sky), sensor("sensor.a"))
    home.panel.offline = True
    plane = Plane("ZZ1", -8, 0, 90)
    plane.east -= plane.knots * KNOT * sky.now
    sky.planes = [plane]
    await sky.fly(150)
    home.panel.offline = False
    await sky.fly(60)
    assert sky.overhead_since(0) == []


async def test_reload_does_not_repeat_an_aircraft(hass, home, sky):
    sky.planes = [Plane("ZZ1", -5, 0, 90, knots=100)]
    sky.update()
    await home.set_up(flights(sky))
    while not isinstance(home.page, OverheadPage):
        await sky.fly(1, every=1)
        assert home.clock.now() < 1200
    await home.wait(4)  # the end of the burst
    start = home.clock.now()
    hass.config_entries.async_update_entry(home.entry, options={"page_seconds": 9})
    await hass.async_block_till_done()
    await sky.fly(120)
    assert sky.overhead_since(start) == []


NOTHING = (
    "flight_number",
    "callsign",
    "airline",
    "airline_short",
    "airline_iata",
    "aircraft_code",
    "aircraft_model",
    "airport_origin_code_iata",
    "airport_origin_city",
    "airport_destination_code_iata",
    "airport_destination_city",
    "altitude",
    "vertical_speed",
)


@pytest.mark.parametrize("value", ["N/A", None, "", "missing"])
async def test_facts_that_are_missing(hass, home, sky, value, caplog):
    plane = Plane("ZZ1", -4, 0, 90, extra=dict.fromkeys(NOTHING, value))
    blind = Plane("ZZ2", 10, 10, 90)
    blind.extra = {"heading": value, "ground_speed": value, "on_ground": value}
    sky.planes = [plane, blind]
    sky.update()
    if value == "missing":
        facts = plane.facts(0)
        lean = {key: facts[key] for key in facts if key not in NOTHING}
        far = {key: blind.facts(0)[key] for key in ("id", "latitude", "longitude")}
        hass.states.async_set(
            sky.entity_id,
            "2",
            {"flights": [lean, far], "bounds": bounds_of(HOME, 50)},
        )
    await home.set_up(flights(sky))
    await home.wait(40)
    shown = list(home.painter.pages.values())
    kinds = {type(p) for p in shown}
    assert kinds == {RadarPage, OverheadPage}
    assert max(len(p.flights) for p in shown if isinstance(p, RadarPage)) == 2
    for content in shown:
        drawing.draw(content, Style(clock="12:34"))
    flight = next(p.flight for p in shown if isinstance(p, OverheadPage))
    assert (flight.number, flight.origin.code, flight.altitude_ft) == ("", "", None)
    assert "cannot be shown" not in caplog.text


@pytest.mark.parametrize(
    ("miles", "settings", "unit"),
    [
        (False, {}, "m"),  # as stored by 2.1.0
        (True, {}, "ft"),
        (False, {"altitude_unit": "auto"}, "m"),
        (True, {"altitude_unit": "auto"}, "ft"),
        (False, {"altitude_unit": "ft"}, "ft"),
        (True, {"altitude_unit": "m"}, "m"),
        (False, {"altitude_unit": "furlong"}, "m"),
    ],
)
async def test_altitude_follows_home_assistant_or_the_choice(
    hass, home, sky, miles, settings, unit
):
    if miles:
        hass.config.units = US_CUSTOMARY_SYSTEM
    sky.planes = [Plane("ZZ1", -3, 0, 90)]
    await home.set_up(flights(sky, **settings))
    await sky.fly(20)
    over = [p for p in home.painter.pages.values() if isinstance(p, OverheadPage)]
    assert {p.altitude_unit for p in over} == {unit}
    assert {p.flight.altitude_ft for p in over} == {3000}, "the feed has feet"


async def test_a_new_unit_system_counts_at_once(hass, home, sky):
    """Home Assistant does not reload anything when it changes."""
    sky.planes = [Plane("ZZ1", -20, 30, 90, knots=0)]
    await home.set_up(flights(sky))
    await sky.fly(20)
    assert (home.page.reach, home.page.unit) == (50, "km")
    hass.config.units = US_CUSTOMARY_SYSTEM
    await sky.fly(20)
    assert (home.page.reach, home.page.unit) == (31.1, "mi")
    sky.planes = [Plane("ZZ2", -1 - 0.129 * sky.now, 0, 90)]
    await sky.fly(10)
    over = [p for p in home.painter.pages.values() if isinstance(p, OverheadPage)]
    assert {p.altitude_unit for p in over} == {"ft"}


async def test_aircraft_without_a_heading_is_overhead_where_it_is(hass, home, sky):
    sky.planes = [Plane("ZZ1", 0.5, 0.5, 90, knots=0, extra={"heading": None})]
    await home.set_up(flights(sky))
    await sky.fly(400)
    assert len(sky.overhead_since(0)) == 1, "it hovers, which is one pass"


async def test_the_local_airport_is_found(hass, home, sky):
    lat, lon = place(HOME, 9, 9)
    here = {
        "airport_destination_latitude": lat,
        "airport_destination_longitude": lon,
        "airport_origin_latitude": 51.5,
        "airport_origin_longitude": -0.5,
    }
    sky.planes = [Plane("ZZ1", -3, 0, 90, extra=here)]
    await home.set_up(flights(sky))
    await sky.fly(20)
    over = [p for p in home.painter.pages.values() if isinstance(p, OverheadPage)]
    assert {p.home for p in over} == {"HND"}


# The files around it


async def test_flights_page_flow_and_change(hass, home, sky):
    small = Sky(hass, home, radius_km=1, name="small")
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    assert "flights" in flow["menu_options"]
    flow = await step(hass, flow, {"next_step_id": "flights"})
    given = {
        str(key): (key.description or {}).get("suggested_value")
        for key in flow["data_schema"].schema
    }
    assert given["title"] == "Flights"
    assert given["entity_id"] == sky.entity_id, "the widest area"
    options = flow["data_schema"].schema["entity_id"].config["options"]
    assert [option["value"] for option in options] == [sky.entity_id, small.entity_id]
    assert "50 km" in options[0]["label"]
    assert "1 km" in options[1]["label"]
    bad = await step(hass, flow, {"title": " ", "entity_id": sky.entity_id, "when": {}})
    assert bad["errors"] == {"title": "title_needed"}
    result = await step(
        hass, flow, {"title": "Sky", "entity_id": sky.entity_id, "when": {}}
    )
    assert result["title"] == "Sky"
    assert result["data"] == {
        "kind": "flights",
        "entity_id": sky.entity_id,
        "zoom_in": True,
        "overhead_km": 1.0,
        "altitude_unit": "auto",
        "how_often": "events",
    }
    await hass.async_block_till_done()

    (key,) = home.entry.subentries
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    assert flow["step_id"] == "flights"
    result = await step(
        hass,
        flow,
        {
            "title": "Sky",
            "entity_id": small.entity_id,
            "radar_range": 30,
            "zoom_in": False,
            "overhead_distance": 0,
            "altitude_unit": "ft",
            "when": {"dwell": 12, "how_often": "minutes", "every_minutes": 5},
        },
    )
    assert result["reason"] == "reconfigure_successful"
    assert home.entry.subentries[key].data == {
        "kind": "flights",
        "entity_id": small.entity_id,
        "radar_km": 30.0,
        "zoom_in": False,
        "overhead_km": 0.0,
        "altitude_unit": "ft",
        "how_often": "minutes",
        "every_minutes": 5,
        "dwell": 12,
    }
    await hass.async_block_till_done()


async def test_flights_page_in_miles_keeps_its_numbers(hass, home, sky):
    hass.config.units = US_CUSTOMARY_SYSTEM
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    flow = await step(hass, flow, {"next_step_id": "flights"})
    await step(
        hass,
        flow,
        {
            "title": "Sky",
            "entity_id": sky.entity_id,
            "radar_range": 30,
            "overhead_distance": 1.2,
            "when": {},
        },
    )
    await hass.async_block_till_done()
    (key,) = home.entry.subentries
    assert home.entry.subentries[key].data["radar_km"] == pytest.approx(48.28, abs=0.01)
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    given = {
        str(key): (key.description or {}).get("suggested_value")
        for key in flow["data_schema"].schema
    }
    assert (given["radar_range"], given["overhead_distance"]) == (30, 1.2)


async def test_flights_page_needs_the_other_integration(hass, home):
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    result = await step(hass, flow, {"next_step_id": "flights"})
    assert result["reason"] == "no_flight_sensors"


async def test_renamed_and_missing_flight_sensor(hass, home, sky):
    sky.planes = [Plane("ZZ1", -20, 30, 90)]
    await home.set_up(flights(sky))
    hass.states.async_remove(sky.entity_id)
    er.async_get(hass).async_update_entity(sky.entity_id, new_entity_id="sensor.sky")
    await hass.async_block_till_done()
    (subentry,) = home.entry.subentries.values()
    assert subentry.data["entity_id"] == "sensor.sky"
    await fire(hass, home, 130)
    (issue,) = ir.async_get(hass).issues.values()
    assert issue.translation_placeholders["entity_id"] == "sensor.sky"
    sky.entity_id = "sensor.sky"
    sky.planes[0].east -= 250 * KNOT * sky.now
    await sky.fly(20)
    assert isinstance(home.page, RadarPage)
    assert not ir.async_get(hass).issues


async def test_page_dots_count_the_radar(hass, home, sky):
    styles = []
    painter = type(home.painter).__call__

    async def draw(self, shown, style):
        styles.append((type(shown), style.page_index, style.page_count))
        return await painter(self, shown, style)

    type(home.painter).__call__ = draw
    try:
        sky.planes = [Plane("ZZ1", -20, 30, 90)]
        await home.set_up(flights(sky), sensor("sensor.a"), page_dots=True)
        await sky.fly(40)
    finally:
        type(home.painter).__call__ = painter
    assert {(RadarPage, 0, 2), (SensorPage, 1, 2)} <= set(styles)


async def test_nothing_tells_where_home_is(hass, home, sky, caplog, monkeypatch):
    """Not in the diagnostics, nor in the log when something goes wrong."""
    caplog.set_level(logging.DEBUG, logger="custom_components.pixoo_claude")
    sky.planes = [Plane("ZZ1", -4, 0, 90), Plane("ZZ2", 7, 7, 90)]
    await home.set_up(flights(sky, radar_km=33))
    await sky.fly(60)

    def broken(*_args):
        raise ValueError("something")

    monkeypatch.setattr("custom_components.pixoo_claude.flights.predict", broken)
    await sky.fly(40)
    assert "cannot be shown" in caplog.text
    result = json.dumps(await async_get_config_entry_diagnostics(hass, home.entry))
    assert '"RadarPage"' in result
    log = "\n".join(
        record.getMessage() + (record.exc_text or "")
        for record in caplog.records
        if record.name.startswith("custom_components.pixoo_claude")
    )
    for text in (result, log):
        assert "bounds" not in text
        assert "latitude" not in text
        assert "ZZ1" not in text
        for number in ("31.2", "41.8", "31.6", "41.3"):
            assert number not in text
