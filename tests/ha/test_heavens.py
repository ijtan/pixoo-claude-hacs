"""The sky against a JPL ephemeris.

The numbers were made with Skyfield 1.x and DE421, which are not needed to run this.
The cities are far apart on purpose: both sides of the equator, near it, and near the
poles.
"""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.pixoo_claude.heavens import (
    Body,
    Place,
    View,
    next_eclipse,
    next_rise,
)

CITIES = {
    "London": (51.507, -0.128),
    "New York": (40.713, -74.006),
    "Tokyo": (35.68, 139.69),
    "Sydney": (-33.87, 151.21),
    "Sao Paulo": (-23.55, -46.63),
    "Mumbai": (19.08, 72.88),
    "Cairo": (30.04, 31.24),
    "Algiers": (36.754, 3.059),
    "Singapore": (1.35, 103.82),
    "Nairobi": (-1.29, 36.82),
    "Cape Town": (-33.92, 18.42),
    "Reykjavik": (64.15, -21.94),
    "Ushuaia": (-54.8, -68.3),
    "Longyearbyen": (78.22, 15.65),
    "McMurdo": (-77.85, 166.67),
}

# City, UTC, altitude of the moon and of the sun, lit part, and where the light is.
VIEWS = [
    ("London", "2040-06-06T14:29", 19.72, 49.34, 0.097, 331.0),
    ("New York", "2043-11-09T19:42", 13.89, 18.49, 0.485, 71.4),
    ("Tokyo", "2040-11-08T05:11", 26.64, 24.49, 0.146, 81.2),
    ("Sydney", "2042-03-14T18:42", 73.97, -15.62, 0.519, 148.2),
    ("Sao Paulo", "2044-09-26T12:42", 7.32, 50.51, 0.266, 324.4),
    ("Mumbai", "2032-01-22T12:27", 47.59, 5.36, 0.791, 17.8),
    ("Cairo", "2031-11-22T10:46", 0.64, 37.45, 0.600, 51.5),
    ("Singapore", "2031-12-10T01:56", 72.65, 39.70, 0.222, 295.5),
    ("Nairobi", "2040-03-31T04:29", 17.20, 12.91, 0.926, 341.9),
    ("Cape Town", "2030-07-11T00:47", 10.86, -62.11, 0.774, 198.4),
    ("Reykjavik", "2040-06-13T18:32", 44.32, 26.90, 0.141, 95.8),
    ("Ushuaia", "2045-08-20T19:48", 42.16, 11.93, 0.638, 303.2),
    ("Longyearbyen", "2031-01-09T22:32", 25.63, -33.67, 0.985, 232.0),
    ("McMurdo", "2045-11-16T23:20", 4.44, 30.40, 0.536, 300.9),
    ("London", "2026-06-24T18:30", 17.25, 14.11, 0.773, 59.6),
    ("New York", "2028-01-06T22:11", 56.74, -5.46, 0.685, 65.3),
    ("Tokyo", "2027-11-25T19:41", 2.99, -21.26, 0.059, 209.6),
    ("Sydney", "2033-09-19T20:10", 27.01, 3.79, 0.123, 118.2),
    ("Sao Paulo", "2040-10-19T05:28", 34.57, -38.98, 0.987, 245.9),
    ("Mumbai", "2036-05-29T14:14", 40.35, -7.78, 0.186, 156.6),
    ("Cairo", "2040-01-20T13:25", 51.07, 20.65, 0.449, 64.2),
    ("Singapore", "2042-07-24T05:37", 19.56, 70.49, 0.416, 342.5),
    ("Nairobi", "2033-06-15T04:03", 19.91, 6.31, 0.946, 13.8),
    ("Cape Town", "2035-05-21T02:44", 21.84, -35.34, 0.986, 175.3),
    ("Reykjavik", "2041-12-10T18:42", 4.29, -16.49, 0.897, 248.3),
    ("Ushuaia", "2034-11-15T19:59", 52.57, 34.91, 0.195, 280.4),
    ("Longyearbyen", "2043-08-02T17:37", 19.21, 15.58, 0.075, 268.7),
    ("McMurdo", "2028-08-27T09:22", 33.92, -16.91, 0.534, 252.1),
]
# City, UTC, and when the moon rises next. None is more than a day away.
RISES = [
    ("London", "2037-04-16T06:57", "2037-04-17T06:16"),
    ("New York", "2030-01-19T15:02", "2030-01-19T22:19"),
    ("Tokyo", "2031-01-11T14:56", "2031-01-12T11:12"),
    ("Sydney", "2038-02-02T14:41", "2038-02-02T17:57"),
    ("Sao Paulo", "2029-08-30T21:37", "2029-08-31T02:41"),
    ("Mumbai", "2034-03-07T18:28", "2034-03-08T16:01"),
    ("Cairo", "2030-08-11T18:42", "2030-08-12T15:47"),
    ("Singapore", "2026-06-23T07:37", "2026-06-24T06:42"),
    ("Nairobi", "2027-02-14T01:57", "2027-02-14T09:29"),
    ("Cape Town", "2034-12-25T12:59", "2034-12-25T18:01"),
    ("Reykjavik", "2038-03-22T22:48", None),
    ("Ushuaia", "2027-09-21T17:16", "2027-09-22T06:22"),
    ("London", "2032-05-21T11:57", "2032-05-21T15:55"),
    ("New York", "2027-09-20T23:57", "2027-09-21T01:03"),
]
# City, what is covered, start, best moment and end in UTC, and how much is covered.
ECLIPSES = [
    ("London", "sun", "2026-08-12T17:20", "2026-08-12T18:13", "2026-08-12T19:04", 0.91),
    (
        "London",
        "moon",
        "2026-08-28T02:37",
        "2026-08-28T04:13",
        "2026-08-28T05:14",
        0.96,
    ),
    ("London", "sun", "2027-08-02T08:07", "2027-08-02T09:00", "2027-08-02T09:56", 0.42),
    (
        "London",
        "moon",
        "2028-01-12T03:55",
        "2028-01-12T04:13",
        "2028-01-12T04:31",
        0.02,
    ),
    ("London", "sun", "2028-01-26T15:40", "2028-01-26T16:36", "2028-01-26T16:36", 0.52),
    (
        "London",
        "moon",
        "2028-12-31T15:54",
        "2028-12-31T16:52",
        "2028-12-31T18:34",
        1.00,
    ),
    (
        "London",
        "moon",
        "2029-06-26T01:35",
        "2029-06-26T03:11",
        "2029-06-26T03:49",
        1.00,
    ),
    (
        "London",
        "moon",
        "2029-12-20T20:58",
        "2029-12-20T22:42",
        "2029-12-21T00:26",
        1.00,
    ),
    ("London", "sun", "2030-06-01T04:29", "2030-06-01T05:22", "2030-06-01T06:18", 0.48),
    (
        "New York",
        "moon",
        "2026-03-03T09:53",
        "2026-03-03T11:16",
        "2026-03-03T11:27",
        1.00,
    ),
    (
        "New York",
        "sun",
        "2026-08-12T17:14",
        "2026-08-12T17:54",
        "2026-08-12T18:33",
        0.09,
    ),
    (
        "New York",
        "moon",
        "2026-08-28T02:37",
        "2026-08-28T04:13",
        "2026-08-28T05:49",
        0.96,
    ),
    (
        "New York",
        "moon",
        "2028-01-12T03:55",
        "2028-01-12T04:13",
        "2028-01-12T04:31",
        0.02,
    ),
    (
        "New York",
        "sun",
        "2028-01-26T14:31",
        "2028-01-26T15:02",
        "2028-01-26T15:34",
        0.03,
    ),
    (
        "New York",
        "sun",
        "2029-01-14T16:31",
        "2029-01-14T17:51",
        "2029-01-14T19:06",
        0.41,
    ),
    (
        "New York",
        "moon",
        "2029-06-26T01:35",
        "2029-06-26T03:23",
        "2029-06-26T05:09",
        1.00,
    ),
    (
        "New York",
        "moon",
        "2029-12-20T21:28",
        "2029-12-20T22:42",
        "2029-12-21T00:26",
        1.00,
    ),
    ("Tokyo", "moon", "2026-03-03T09:53", "2026-03-03T11:34", "2026-03-03T13:14", 1.00),
    ("Tokyo", "moon", "2028-07-06T17:13", "2028-07-06T18:20", "2028-07-06T19:26", 0.33),
    ("Tokyo", "moon", "2028-12-31T15:11", "2028-12-31T16:52", "2028-12-31T18:34", 1.00),
    ("Tokyo", "moon", "2029-12-20T20:58", "2029-12-20T21:46", "2029-12-20T21:46", 0.70),
    ("Tokyo", "sun", "2030-06-01T06:58", "2030-06-01T08:08", "2030-06-01T09:10", 0.72),
    ("Tokyo", "moon", "2030-06-15T17:25", "2030-06-15T18:33", "2030-06-15T19:32", 0.46),
    (
        "Sydney",
        "moon",
        "2026-03-03T09:53",
        "2026-03-03T11:34",
        "2026-03-03T13:14",
        1.00,
    ),
    (
        "Sydney",
        "moon",
        "2028-07-06T17:13",
        "2028-07-06T18:20",
        "2028-07-06T19:26",
        0.33,
    ),
    ("Sydney", "sun", "2028-07-22T02:45", "2028-07-22T04:02", "2028-07-22T05:11", 1.00),
    (
        "Sydney",
        "moon",
        "2028-12-31T15:11",
        "2028-12-31T16:52",
        "2028-12-31T18:34",
        1.00,
    ),
    (
        "Sydney",
        "moon",
        "2030-06-15T17:25",
        "2030-06-15T18:33",
        "2030-06-15T19:42",
        0.46,
    ),
    ("Sydney", "sun", "2030-11-25T07:28", "2030-11-25T08:19", "2030-11-25T08:44", 0.79),
    (
        "Sao Paulo",
        "moon",
        "2026-08-28T02:37",
        "2026-08-28T04:13",
        "2026-08-28T05:49",
        0.96,
    ),
    (
        "Sao Paulo",
        "sun",
        "2027-02-06T14:37",
        "2027-02-06T16:22",
        "2027-02-06T17:55",
        0.78,
    ),
    (
        "Sao Paulo",
        "moon",
        "2028-01-12T03:55",
        "2028-01-12T04:13",
        "2028-01-12T04:31",
        0.02,
    ),
    (
        "Sao Paulo",
        "sun",
        "2028-01-26T13:25",
        "2028-01-26T14:32",
        "2028-01-26T15:40",
        0.14,
    ),
    (
        "Sao Paulo",
        "moon",
        "2029-06-26T01:35",
        "2029-06-26T03:23",
        "2029-06-26T05:09",
        1.00,
    ),
    (
        "Sao Paulo",
        "moon",
        "2029-12-20T21:48",
        "2029-12-20T22:42",
        "2029-12-21T00:26",
        1.00,
    ),
    ("Mumbai", "sun", "2027-08-02T10:21", "2027-08-02T11:12", "2027-08-02T11:58", 0.32),
    (
        "Mumbai",
        "moon",
        "2028-07-06T17:13",
        "2028-07-06T18:20",
        "2028-07-06T19:26",
        0.33,
    ),
    (
        "Mumbai",
        "moon",
        "2028-12-31T15:11",
        "2028-12-31T16:52",
        "2028-12-31T18:34",
        1.00,
    ),
    (
        "Mumbai",
        "moon",
        "2029-12-20T20:58",
        "2029-12-20T22:42",
        "2029-12-21T00:26",
        1.00,
    ),
    (
        "Mumbai",
        "moon",
        "2030-06-15T17:25",
        "2030-06-15T18:33",
        "2030-06-15T19:42",
        0.46,
    ),
    ("Cairo", "moon", "2026-08-28T02:37", "2026-08-28T03:30", "2026-08-28T03:30", 0.71),
    ("Cairo", "sun", "2027-08-02T08:37", "2027-08-02T09:56", "2027-08-02T11:13", 0.95),
    ("Cairo", "moon", "2028-01-12T03:55", "2028-01-12T04:13", "2028-01-12T04:31", 0.02),
    ("Cairo", "moon", "2028-07-06T17:13", "2028-07-06T18:20", "2028-07-06T19:26", 0.33),
    ("Cairo", "moon", "2028-12-31T15:11", "2028-12-31T16:52", "2028-12-31T18:34", 1.00),
    ("Cairo", "moon", "2029-06-26T01:35", "2029-06-26T02:44", "2029-06-26T02:56", 1.00),
    ("Cairo", "moon", "2029-12-20T20:58", "2029-12-20T22:42", "2029-12-21T00:26", 1.00),
    ("Cairo", "sun", "2030-06-01T03:44", "2030-06-01T04:47", "2030-06-01T05:59", 0.63),
    ("Cairo", "moon", "2030-06-15T17:25", "2030-06-15T18:33", "2030-06-15T19:42", 0.46),
]


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def place(city):
    return Place(*CITIES[city])


@pytest.mark.parametrize(("city", "when", "moon", "sun", "lit", "side"), VIEWS)
def test_the_sky(city, when, moon, sun, lit, side):
    view = View(utc(when), place(city))
    assert view.moon.altitude == pytest.approx(moon, abs=0.03)
    assert view.sun.altitude == pytest.approx(sun, abs=0.03)
    assert view.lit == pytest.approx(lit, abs=0.002)
    assert abs((view.sunward - side + 180) % 360 - 180) < 0.3


@pytest.mark.parametrize(("city", "when", "rises"), RISES)
def test_the_moon_rises(city, when, rises):
    found = next_rise(utc(when), place(city))
    if rises is None:
        assert found is None or found - utc(when) > timedelta(days=1)
    else:
        assert timedelta(0) <= found - utc(rises) < timedelta(minutes=2)


@pytest.mark.parametrize(
    ("city", "body", "begins", "peak", "ends", "most"),
    ECLIPSES,
    ids=[f"{row[0]} {row[3][:10]}" for row in ECLIPSES],
)
def test_an_eclipse(city, body, begins, peak, ends, most):
    found = next_eclipse(utc(begins) - timedelta(days=1), place(city), timedelta(2))
    assert found.body == body
    assert found.most == pytest.approx(most, abs=0.01)
    for mine, true in ((found.begins, begins), (found.peak, peak), (found.ends, ends)):
        assert abs(mine - utc(true)) <= timedelta(minutes=2)


@pytest.mark.parametrize("city", ["London", "New York", "Tokyo", "Sydney"])
def test_no_eclipse_is_missed_or_invented(city):
    now, until, found = utc("2026-01-01T00:00"), utc("2030-12-31T00:00"), []
    while (eclipse := next_eclipse(now, place(city), until - now)) is not None:
        found.append((city, eclipse.body, eclipse.peak.date()))
        now = eclipse.ends + timedelta(minutes=1)
    assert found == [
        (row[0], Body(row[1]), utc(row[3]).date()) for row in ECLIPSES if row[0] == city
    ]


@pytest.mark.parametrize(
    ("city", "above"),
    [("London", 0), ("Tokyo", 0), ("Sydney", 180), ("Cape Town", 180)],
)
def test_the_moon_is_upside_down_in_the_south(city, above):
    """At its highest, its north is above in the north, and below in the south."""
    looked = 0
    for minutes in range(0, 28 * 24 * 60, 30):
        view = View(utc("2027-03-01T00:00") + timedelta(minutes=minutes), place(city))
        if view.moon.altitude > 5 and abs(view.moon.towards[0]) < 0.05:
            looked += 1
            assert abs((view.north - above + 180) % 360 - 180) < 35
    assert looked > 10


@pytest.mark.parametrize("latitude", [90, -90, 0])
def test_odd_places(latitude):
    here = Place(latitude, 0)
    for day in range(40):
        view = View(utc("2027-01-01T00:00") + timedelta(days=day), here)
        assert 0 <= view.lit <= 1
        view.bite()
    next_rise(utc("2027-01-01T00:00"), here)
