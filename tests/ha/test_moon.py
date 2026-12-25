"""The moon page: once an evening, and eclipses, in cities around the world."""

from datetime import UTC, datetime, timedelta
import json
from zoneinfo import ZoneInfo

import pytest

from custom_components.pixoo_claude import drawing
from custom_components.pixoo_claude.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.pixoo_claude.moon import MoonSource
from custom_components.pixoo_claude.pixelkit.model import MoonPage, Style
from custom_components.pixoo_claude.sources import Memory
from homeassistant.util import dt as dt_util

from .conftest import page, sensor
from .test_entities import act
from .test_flows import add, step
from .test_heavens import CITIES
from .test_rain import suggested

ZONES = {
    "London": "Europe/London",
    "New York": "America/New_York",
    "Tokyo": "Asia/Tokyo",
    "Sydney": "Australia/Sydney",
    "Sao Paulo": "America/Sao_Paulo",
    "Mumbai": "Asia/Kolkata",
    "Cairo": "Africa/Cairo",
    "Algiers": "Africa/Algiers",
    "Cape Town": "Africa/Johannesburg",
    "Longyearbyen": "Arctic/Longyearbyen",
}
FULL = "2026-12-24"
"""The moon is full in the first hours of this day, in UTC."""


def moon(**data):
    return page("Moon", "moon", **{"how_often": "events", "dwell": 30, **data})


class Sky:
    """A home in some city, and what people there see of the moon page."""

    def __init__(self, hass, home, freezer):
        self.hass, self.home, self.freezer = hass, home, freezer

    async def go(self, city, when, *pages, **options):
        """Move to a city at a time on its clocks, and start there."""
        zone = ZONES[city]
        latitude, longitude = CITIES[city]
        await self.hass.config.async_update(
            time_zone=zone, latitude=latitude, longitude=longitude, elevation=0
        )
        self.freezer.move_to(
            datetime.fromisoformat(when).replace(tzinfo=ZoneInfo(zone))
        )
        self.hass.states.async_set("sensor.a", "1")
        pages = pages or (moon(),)
        await self.home.set_up(*pages, sensor("sensor.a", critical=50), **options)

    async def until(self, when):
        """Let time pass until a time on the clocks there."""
        zone = dt_util.get_default_time_zone()
        there = datetime.fromisoformat(when).replace(tzinfo=zone)
        await self.home.wait((there - dt_util.now()).total_seconds())

    def visits(self):
        """Return each time the moon came on the panel: when, how long, and what."""
        found, before, now = [], None, self.home.clock.now()
        uploads = self.home.panel.uploads
        ends = [upload.at for upload in uploads[1:]] + [now]
        for upload, end in zip(uploads, ends, strict=True):
            shown = self.home.painter.pages[upload.frames[0]]
            if isinstance(shown, MoonPage):
                if not isinstance(before, MoonPage):
                    local = dt_util.now() - timedelta(seconds=now - upload.at)
                    found.append([f"{local:%m-%d %H:%M}", 0.0, shown])
                found[-1][1] += end - upload.at
                found[-1][2] = shown
            before = shown
        return found


@pytest.fixture
def sky(hass, home, freezer):
    return Sky(hass, home, freezer)


# Once in the evening


@pytest.mark.parametrize(
    ("city", "comes"),
    [
        ("London", "18:00"),  # dark long before, but nobody is home yet
        ("New York", "18:00"),
        ("Tokyo", "18:00"),
        ("Sydney", "21:01"),  # summer
        ("Sao Paulo", "20:12"),
        ("Mumbai", "18:50"),
        ("Cairo", "18:00"),
        ("Cape Town", "21:13"),
    ],
)
async def test_once_in_the_evening(sky, city, comes):
    """The times are from Skyfield too."""
    await sky.go(city, f"{FULL}T17:00")
    await sky.until("2026-12-25T01:00")
    ((when, seconds, shown),) = sky.visits()
    assert when.startswith("12-24")
    expected = datetime.fromisoformat(f"2026-{when[:5]}T{comes}")
    assert abs(datetime.fromisoformat(f"2026-{when[:5]}T{when[6:]}") - expected) <= (
        timedelta(minutes=2)
    )
    assert 29 <= seconds <= 32
    assert shown.lit >= 0.98
    assert (shown.rises, shown.shade) == ("", None), "it is up"


def follow(hass, freezer, start, days, **data):
    """Ask the source alone every five minutes. Return when it had something."""
    zone = dt_util.get_default_time_zone()
    source = MoonSource(hass, "k", "Moon", data, Memory(), lambda: None)
    moment, found = datetime.fromisoformat(start).replace(tzinfo=zone), []
    for _ in range(days * 288):
        freezer.move_to(moment.astimezone(UTC))
        if (what := source.news()) is not None:
            source.was_shown(what)
            local = dt_util.now()
            assert what == f"{local:%Y-%m-%d} evening"
            found.append(f"{local:%m-%d %H:%M}")
        moment = (moment.astimezone(UTC) + timedelta(minutes=5)).astimezone(zone)
    return found


async def live_in(hass, city):
    latitude, longitude = CITIES[city]
    await hass.config.async_update(
        time_zone=ZONES[city], latitude=latitude, longitude=longitude, elevation=0
    )


async def test_some_evenings_in_a_row_and_then_none(hass, freezer):
    await live_in(hass, "Cairo")
    found = follow(hass, freezer, "2026-12-15T12:00", 28)
    assert [when[:5] for when in found] == ["12-22", "12-23", "12-24"]


@pytest.mark.parametrize("city", ["New York", "Tokyo", "Sydney", "Mumbai"])
async def test_every_evening(hass, freezer, city):
    """After full moon it rises later each day, and in the end after midnight."""
    await live_in(hass, city)
    found = follow(hass, freezer, "2026-12-14T12:00", 28, evenings="every")
    days = [when[:5] for when in found]
    assert len(days) == len(set(days)), "never twice an evening"
    assert {f"12-{day}" for day in range(14, 29)} <= set(days)
    assert not {"01-01", "01-02", "01-03", "01-04", "01-05"} & set(days)
    assert "01-10" in days, "a new moon has begun"
    assert all("18:00" <= when[6:] <= "23:59" for when in found)
    late = [when[6:] for when in found if "12-24" <= when[:5] <= "12-31"]
    assert late == sorted(late)


@pytest.mark.parametrize(
    ("city", "comes"),
    [("London", "22:23"), ("New York", "21:15"), ("Cairo", "20:19")],
)
async def test_it_waits_for_the_dark_in_summer(hass, freezer, city, comes):
    await live_in(hass, city)
    (found,) = follow(hass, freezer, "2026-06-29T12:02", 1)
    assert comes <= found[6:] <= f"{comes[:3]}{int(comes[3:]) + 5:02d}"


async def test_the_far_north_has_no_dark_evening_in_summer(hass, freezer):
    await live_in(hass, "Longyearbyen")
    assert follow(hass, freezer, "2026-06-01T12:00", 45, evenings="every") == []


async def test_something_else_in_front_goes_first(hass, home, sky):
    await sky.go("Tokyo", f"{FULL}T17:59")
    await home.wait(30)
    await act(hass, "show_message", title="Dinner", duration=120)
    await home.wait(300)
    ((when, seconds, _),) = sky.visits()
    assert when[6:] >= "18:00"
    assert seconds >= 29, "all of its time, after or between the message"


async def test_an_alert_does_not_lose_it(hass, home, sky):
    await sky.go("Tokyo", f"{FULL}T17:59", alert_seconds=1800)
    await home.state("sensor.a", 80)
    await home.wait(1200)
    assert sky.visits() == []
    await home.state("sensor.a", 1)
    await home.wait(120)
    ((_, seconds, _),) = sky.visits()
    assert 29 <= seconds <= 32


async def test_a_panel_that_is_switched_on_later(hass, home, sky):
    await sky.go("London", f"{FULL}T17:50")
    light = {"entity_id": "light.panel_screen"}
    await hass.services.async_call("light", "turn_off", light, blocking=True)
    await sky.until(f"{FULL}T21:30")
    assert sky.visits() == []
    await hass.services.async_call("light", "turn_on", light, blocking=True)
    await sky.until("2026-12-25T01:00")
    ((when, _, _),) = sky.visits()
    assert when == "12-24 21:30"


async def test_a_panel_that_is_off_all_evening(home, sky):
    await sky.go("London", f"{FULL}T17:50")
    home.panel.offline = True
    await sky.until("2026-12-25T00:10")
    home.panel.offline = False
    await sky.until("2026-12-25T03:00")
    assert sky.visits() == [], "yesterday's moon is no news"


@pytest.mark.parametrize(("stops", "comes"), [("17:30", 1), ("18:30", 0)])
async def test_a_restart_of_home_assistant(hass, home, sky, stops, comes):
    """It is not shown twice, and also not lost."""
    from custom_components.pixoo_claude import _MEMORIES

    await sky.go("Cairo", f"{FULL}T17:20")
    await sky.until(f"{FULL}T{stops}")
    before = len(sky.visits())
    assert before == 1 - comes
    await hass.config_entries.async_unload(home.entry.entry_id)
    hass.data[_MEMORIES].clear()
    # Dark by now, so it is due from the first moment on.
    await sky.until(f"{FULL}T19:00")
    assert await hass.config_entries.async_setup(home.entry.entry_id)
    await hass.async_block_till_done()
    await home.wait(3 * 3600)
    assert len(sky.visits()) == before + comes


async def test_a_change_of_options_does_not_repeat_it(hass, home, sky):
    await sky.go("Mumbai", f"{FULL}T18:00")
    await home.wait(3600)
    hass.config_entries.async_update_entry(home.entry, options={"show_clock": False})
    await hass.async_block_till_done()
    await home.wait(3600)
    assert len(sky.visits()) == 1


async def test_it_comes_when_there_is_nothing_else_to_show(home, sky):
    """The panel shows its own channel before and after it."""
    await sky.go("Tokyo", f"{FULL}T17:40")
    await home.state("sensor.a", "unavailable")
    await sky.until(f"{FULL}T17:58")
    assert home.panel.channel == 1
    uploads = len(home.panel.uploads)
    await sky.until(f"{FULL}T18:10")
    assert len(home.panel.uploads) > uploads
    assert len(sky.visits()) == 1
    commands = [payload["Command"] for _, payload in home.panel.requests]
    drawn = max(i for i, name in enumerate(commands) if name == "Draw/SendHttpGif")
    assert "Channel/SetIndex" in commands[drawn:], "given back"


async def test_a_condition_hides_it(hass, home, sky):
    condition = {
        "condition": "state", "entity_id": "input_boolean.guests", "state": "on",
    }  # fmt: skip
    hass.states.async_set("input_boolean.guests", "off")
    await sky.go("Tokyo", f"{FULL}T17:50", moon(only_if=[condition]))
    await sky.until(f"{FULL}T18:40")
    assert sky.visits() == []
    hass.states.async_set("input_boolean.guests", "on")
    await home.wait(60)
    assert len(sky.visits()) == 1


async def test_with_turns_it_comes_in_front_too(home, sky):
    await sky.go("London", f"{FULL}T12:00", moon(how_often="round", dwell=8))
    await home.wait(120)
    assert len(sky.visits()) > 4
    assert sky.visits()[-1][2].rises == "16:08"
    await sky.until(f"{FULL}T16:20")
    assert sky.visits()[-1][2].rises == ""


# Eclipses


async def test_an_eclipse_of_the_sun(home, sky):
    """In front at the start and at its best, with normal turns in between."""
    await sky.go("Cairo", "2027-08-02T11:00")
    await sky.until("2027-08-02T11:30")
    assert sky.visits() == []
    await sky.until("2027-08-02T11:39")
    when, seconds, shown = sky.visits()[0]
    assert when in ("08-02 11:36", "08-02 11:37", "08-02 11:38")
    assert seconds >= 29
    assert shown.shade.sun
    assert shown.shade.covered <= 0.03
    await sky.until("2027-08-02T12:58")
    assert max(shown.shade.covered for _, _, shown in sky.visits()) >= 0.94
    await sky.until("2027-08-02T14:16")
    count = len(sky.visits())
    assert count > 50, "it had normal turns"
    await sky.until("2027-08-02T17:00")
    assert len(sky.visits()) == count, "and not after it"


async def test_an_eclipse_comes_in_front_twice(hass, home, sky):
    """Seen while the panel shows something else on purpose."""
    await sky.go("Sydney", "2028-07-22T12:30", page_seconds=600)
    entity = "sensor.panel_page"
    reasons = []
    for _ in range(170):
        await home.wait(60)
        slot = home.entry.runtime_data.controller.shown
        if slot and slot.reason == "eclipse" and slot.event not in reasons:
            reasons.append(slot.event)
    assert len(reasons) == 2, entity


async def test_eclipses_can_be_switched_off(sky):
    await sky.go("Cairo", "2027-08-02T11:00", moon(eclipses=False))
    await sky.until("2027-08-02T14:30")
    assert sky.visits() == []


async def test_an_eclipse_elsewhere_is_no_news(sky):
    await sky.go("Tokyo", "2027-08-02T17:00")
    await sky.until("2027-08-02T22:00")
    assert sky.visits() == []


async def test_a_red_moon_in_the_evening(sky):
    """The eclipse is the moon of that evening. It does not come again after it."""
    await sky.go("Tokyo", "2026-03-03T17:30")
    await sky.until("2026-03-04T00:30")
    visits = sky.visits()
    first = next(visit for visit in visits if visit[2].shade is not None)
    assert first[0] in ("03-03 18:53", "03-03 18:54", "03-03 18:55")
    assert max(v[2].shade.covered for v in visits if v[2].shade) == 1
    last = visits[-1]
    assert last[0] <= "03-03 22:15"
    assert len([visit for visit in visits if visit[2].shade is None]) <= 1


async def test_an_eclipse_in_the_morning_leaves_the_evening(hass, freezer):
    """New York, 26 June 2029: total at night. The next evening the moon comes too."""
    await live_in(hass, "New York")
    zone = dt_util.get_default_time_zone()
    source = MoonSource(hass, "k", "Moon", {}, Memory(), lambda: None)
    found = []
    for minutes in range(0, 26 * 60, 2):
        moment = datetime(2029, 6, 25, 21, tzinfo=zone) + timedelta(minutes=minutes)
        freezer.move_to(moment.astimezone(UTC))
        if (what := source.news()) is not None:
            source.was_shown(what)
            found.append((f"{moment:%d %H}", what))
    assert found == [
        ("25 21", "2029-06-25 evening"),
        ("25 21", "2029-06-26 start"),
        ("25 23", "2029-06-26 peak"),
        ("26 21", "2029-06-26 evening"),
    ]


async def test_a_sun_that_sets_in_eclipse(sky):
    """London, 26 January 2028: the sun sets in the middle of its eclipse."""
    await sky.go("London", "2028-01-26T15:00")
    await sky.until("2028-01-26T19:00")
    visits = sky.visits()
    assert "01-26 15:39" <= visits[0][0] <= "01-26 15:42"
    assert visits[-1][0] <= "01-26 16:38"


# The page


@pytest.mark.parametrize(
    ("form", "wanted"), [("24", "16:08"), ("12", "4:08 PM"), (None, "16:08")]
)
async def test_when_it_rises(hass, home, sky, form, wanted):
    data = {"time_format": form} if form else {}
    await sky.go("London", f"{FULL}T12:00", moon(**data))
    await act(hass, "show_page", page="Moon", duration=10)
    await home.wait(2)
    assert home.page.rises == wanted


@pytest.mark.parametrize("city", ["London", "New York", "Sydney", "Cape Town"])
async def test_it_is_seen_as_from_home(home, sky, city):
    await sky.go(city, f"{FULL}T23:30", moon(how_often="round"))
    await home.wait(60)
    shown = sky.visits()[0][2]
    south = 90 < shown.north < 270
    assert south == (CITIES[city][0] < 0)


async def test_the_picture_does_not_change_all_the_time(home, sky):
    await sky.go("Mumbai", f"{FULL}T20:00", moon(how_often="round"), sensor("sensor.b"))
    start = home.clock.now()
    await home.wait(3600)
    pages = {found for found in home.seen_since(start) if isinstance(found, MoonPage)}
    assert 1 <= len(pages) <= 12


async def test_the_real_renderer_takes_it(hass, home, sky):
    await sky.go("Sydney", f"{FULL}T23:00", moon(how_often="round"))
    await home.wait(60)
    frames = await drawing.page_drawer(hass)(sky.visits()[0][2], Style())
    assert len(frames.still) == 64 * 64 * 3


async def test_the_diagnostics_do_not_tell_where_it_is(hass, home, sky):
    await sky.go("Sao Paulo", f"{FULL}T12:00")
    result = json.dumps(await async_get_config_entry_diagnostics(hass, home.entry))
    assert '"MoonPage"' in result
    assert '"moons": [{"to_see": null, "was_in_front": null}]' in result
    for private in ("-23.5", "-46.6", "Sao_Paulo", "rises"):
        assert private not in result


@pytest.mark.parametrize(
    ("country", "form"), [("US", "12"), ("GB", "24"), ("BR", "24")]
)
async def test_moon_page_flow_and_change(hass, home, country, form):
    hass.config.country = country
    await home.set_up()
    flow = await add(hass, home.entry, "page")
    assert "moon" in flow["menu_options"]
    flow = await step(hass, flow, {"next_step_id": "moon"})
    assert suggested(flow)["title"] == "Moon"
    (when,) = [
        field for key, field in flow["data_schema"].schema.items() if key == "when"
    ]
    (dwell,) = [key for key in when.schema.schema if key == "dwell"]
    assert dwell.description == {"suggested_value": 30}
    bad = await step(hass, flow, {"title": " ", "when": {}})
    assert bad["errors"] == {"title": "title_needed"}
    result = await step(hass, flow, {"title": "Moon", "when": {"dwell": 30}})
    assert result["data"] == {
        "kind": "moon",
        "evenings": "full",
        "eclipses": True,
        "time_format": form,
        "how_often": "events",
        "dwell": 30,
    }
    await hass.async_block_till_done()
    (key,) = home.entry.subentries
    flow = await home.entry.start_subentry_reconfigure_flow(hass, key)
    assert flow["step_id"] == "moon"
    change = {
        "title": "Moon", "evenings": "every", "eclipses": False, "when": {},
    }  # fmt: skip
    result = await step(hass, flow, change)
    assert result["reason"] == "reconfigure_successful"
    data = home.entry.subentries[key].data
    assert (data["evenings"], data["eclipses"]) == ("every", False)
    assert "dwell" not in data
    await hass.async_block_till_done()


async def test_nearly_all_of_the_sun_is_not_all(sky):
    """99.8 % covered in Algiers. It must not look like the total eclipse nearby."""
    await sky.go("Algiers", "2027-08-02T09:30")
    await sky.until("2027-08-02T10:30")
    assert max(v[2].shade.covered for v in sky.visits() if v[2].shade) == 0.99
