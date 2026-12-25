"""Where the sun and the moon are, as seen from one place. No Home Assistant.

After Jean Meeus, Astronomical Algorithms: the moon from chapter 47 and the sun from
the largest terms of VSOP87. Good to a few hundredths of the moon's width until 2050,
which tests/ha/test_heavens.py checks against a JPL ephemeris.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from math import (
    acos,
    asin,
    atan2,
    cos,
    degrees,
    hypot,
    pi,
    radians,
    sin,
    sqrt,
)

EARTH_KM = 6378.137
FLATTENING = 1 / 298.257
MOON_KM = 1738.1
SUN_KM = 696000.0
AU_KM = 149597870.7
CLOCK_AHEAD = timedelta(seconds=70)
"""How far the time of the planets is ahead of UTC, for some decades around 2030."""
LIFT = 34 / 60
"""How many degrees the air lifts what is on the horizon."""

DAY = timedelta(days=1)
MINUTE = timedelta(minutes=1)
_EPOCH = datetime(2000, 1, 1, 12, tzinfo=UTC)

type Vector = tuple[float, float, float]

# Multiples of the moon's elongation, the sun's and the moon's anomaly and the moon's
# distance from its node. Then longitude in millionths of a degree and distance in m.
_LONGITUDE = (
    (0, 0, 1, 0, 6288774, -20905355), (2, 0, -1, 0, 1274027, -3699111),
    (2, 0, 0, 0, 658314, -2955968), (0, 0, 2, 0, 213618, -569925),
    (0, 1, 0, 0, -185116, 48888), (0, 0, 0, 2, -114332, -3149),
    (2, 0, -2, 0, 58793, 246158), (2, -1, -1, 0, 57066, -152138),
    (2, 0, 1, 0, 53322, -170733), (2, -1, 0, 0, 45758, -204586),
    (0, 1, -1, 0, -40923, -129620), (1, 0, 0, 0, -34720, 108743),
    (0, 1, 1, 0, -30383, 104755), (2, 0, 0, -2, 15327, 10321),
    (0, 0, 1, 2, -12528, 0), (0, 0, 1, -2, 10980, 79661),
    (4, 0, -1, 0, 10675, -34782), (0, 0, 3, 0, 10034, -23210),
    (4, 0, -2, 0, 8548, -21636), (2, 1, -1, 0, -7888, 24208),
    (2, 1, 0, 0, -6766, 30824), (1, 0, -1, 0, -5163, -8379),
    (1, 1, 0, 0, 4987, -16675), (2, -1, 1, 0, 4036, -12831),
    (2, 0, 2, 0, 3994, -10445), (4, 0, 0, 0, 3861, -11650),
    (2, 0, -3, 0, 3665, 14403), (0, 1, -2, 0, -2689, -7003),
    (2, 0, -1, 2, -2602, 0), (2, -1, -2, 0, 2390, 10056),
    (1, 0, 1, 0, -2348, 6322), (2, -2, 0, 0, 2236, -9884),
    (0, 1, 2, 0, -2120, 5751), (0, 2, 0, 0, -2069, 0),
    (2, -2, -1, 0, 2048, -4950), (2, 0, 1, -2, -1773, 4130),
    (2, 0, 0, 2, -1595, 0), (4, -1, -1, 0, 1215, -3958),
    (0, 0, 2, 2, -1110, 0), (3, 0, -1, 0, -892, 3258),
    (2, 1, 1, 0, -810, 2616), (4, -1, -2, 0, 759, -1897),
    (0, 2, -1, 0, -713, -2117), (2, 2, -1, 0, -700, 2354),
    (2, 1, -2, 0, 691, 0), (2, -1, 0, -2, 596, 0),
    (4, 0, 1, 0, 549, -1423), (0, 0, 4, 0, 537, -1117),
    (4, -1, 0, 0, 520, -1571), (1, 0, -2, 0, -487, -1739),
    (0, 0, 2, -2, -381, -4421), (2, 0, -1, -2, 0, 8752),
)  # fmt: skip
_LATITUDE = (
    (0, 0, 0, 1, 5128122), (0, 0, 1, 1, 280602), (0, 0, 1, -1, 277693),
    (2, 0, 0, -1, 173237), (2, 0, -1, 1, 55413), (2, 0, -1, -1, 46271),
    (2, 0, 0, 1, 32573), (0, 0, 2, 1, 17198), (2, 0, 1, -1, 9266),
    (0, 0, 2, -1, 8822), (2, -1, 0, -1, 8216), (2, 0, -2, -1, 4324),
    (2, 0, 1, 1, 4200), (2, 1, 0, -1, -3359), (2, -1, -1, 1, 2463),
    (2, -1, 0, 1, 2211), (2, -1, -1, -1, 2065), (0, 1, -1, -1, -1870),
    (4, 0, -1, -1, 1828), (0, 1, 0, 1, -1794), (0, 0, 0, 3, -1749),
    (0, 1, -1, 1, -1565), (1, 0, 0, 1, -1491), (0, 1, 1, 1, -1475),
    (0, 1, 1, -1, -1410), (0, 1, 0, -1, -1344), (1, 0, 0, -1, -1335),
    (0, 0, 3, 1, 1107), (4, 0, 0, -1, 1021), (4, 0, -1, 1, 833),
    (0, 0, 1, -3, 777), (4, 0, -2, 1, 671), (2, 0, 0, -3, 607),
    (2, 0, 2, -1, 596), (2, -1, 1, -1, 491), (2, 0, -2, 1, -451),
    (0, 0, 3, -1, 439), (2, 0, 2, 1, 422), (2, 0, -3, -1, 421),
)  # fmt: skip
# Of the earth around the sun: hundred millionths, phase, and speed per 1000 years.
_EARTH = (
    (3341656, 4.6692568, 6283.0758500), (34894, 4.62610, 12566.1517),
    (3497, 2.7441, 5753.3849), (3418, 2.8289, 3.5231), (3136, 3.6277, 77713.7715),
    (2676, 4.4181, 7860.4194), (2343, 6.1352, 3930.2097), (1324, 0.7425, 11506.7698),
    (1273, 2.0371, 529.6910), (1199, 1.1096, 1577.3435), (990, 5.233, 5884.927),
    (902, 2.045, 26.298), (857, 3.508, 398.149), (780, 1.179, 5223.694),
    (753, 2.533, 5507.553), (505, 4.583, 18849.228), (492, 4.205, 775.523),
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Place:
    """A place on earth, in degrees and metres."""

    latitude: float
    longitude: float
    elevation: float = 0.0


@dataclass(frozen=True, slots=True)
class Direction:
    """Something in the sky: a unit vector with east, north and up, and how far."""

    towards: Vector
    km: float

    @property
    def altitude(self) -> float:
        """Return the degrees above the horizon, without the air."""
        return degrees(asin(max(-1.0, min(1.0, self.towards[2]))))


class Body(StrEnum):
    """What an eclipse covers."""

    SUN = "sun"
    MOON = "moon"


@dataclass(frozen=True, slots=True)
class Bite:
    """What covers a part of the sun or the moon now. Sizes are in its own radius."""

    body: Body
    right: float
    up: float
    size: float
    covered: float
    """How much of the disc is covered, 0 to 1."""


@dataclass(frozen=True, slots=True)
class Eclipse:
    """An eclipse as far as it can be seen from one place."""

    body: Body
    begins: datetime
    peak: datetime
    ends: datetime
    most: float


# Where things are


def _centuries(moment: datetime) -> float:
    return (moment + CLOCK_AHEAD - _EPOCH) / DAY / 36525


def _sun(time: float) -> tuple[float, float]:
    """Return the longitude of the sun in degrees and its distance in kilometres."""
    t = time / 10
    turn = 1.75347046 + 6283.31966747 * t + 0.00052919 * t * t
    turn += sum(a * cos(b + c * t) for a, b, c in _EARTH) / 1e8
    turn += 0.00206059 * t * cos(2.678235 + 6283.07585 * t)
    far = 1.00013989 + 0.01670700 * cos(3.0984635 + 6283.07585 * t)
    far += 0.00013956 * cos(3.05525 + 12566.1517 * t)
    far += 0.00103019 * t * cos(1.10749 + 6283.07585 * t)
    # Light needs 8 minutes, in which the earth moves on.
    return (degrees(turn) + 180 - 20.49 / 3600 / far) % 360, far * AU_KM


def _moon(time: float) -> tuple[float, float, float]:
    """Return longitude and latitude of the moon in degrees, and kilometres."""
    t = time
    mean = radians(218.3164477 + 481267.88123421 * t - 0.0015786 * t * t)
    apart = radians(297.8501921 + 445267.1114034 * t - 0.0018819 * t * t)
    sun = radians(357.5291092 + 35999.0502909 * t - 0.0001536 * t * t)
    own = radians(134.9633964 + 477198.8675055 * t + 0.0087414 * t * t)
    node = radians(93.2720950 + 483202.0175233 * t - 0.0036539 * t * t)
    shrinks = 1 - 0.002516 * t - 0.0000074 * t * t
    longitude = distance = latitude = 0.0
    for d, m, n, f, far, near in _LONGITUDE:
        angle = d * apart + m * sun + n * own + f * node
        weight = shrinks ** abs(m)
        longitude += far * weight * sin(angle)
        distance += near * weight * cos(angle)
    for d, m, n, f, high in _LATITUDE:
        angle = d * apart + m * sun + n * own + f * node
        latitude += high * shrinks ** abs(m) * sin(angle)
    venus, jupiter = radians(119.75 + 131.849 * t), radians(53.09 + 479264.290 * t)
    longitude += 3958 * sin(venus) + 1962 * sin(mean - node) + 318 * sin(jupiter)
    latitude += (
        -2235 * sin(mean)
        + 382 * sin(radians(313.45 + 481266.484 * t))
        + 175 * (sin(venus - node) + sin(venus + node))
        + 127 * sin(mean - own)
        - 115 * sin(mean + own)
    )
    return (
        (degrees(mean) + longitude / 1e6) % 360,
        latitude / 1e6,
        385000.56 + distance / 1000,
    )


class View:
    """The sky above one place at one moment."""

    def __init__(self, moment: datetime, place: Place) -> None:
        """Work out where the sun and the moon stand."""
        time = _centuries(moment)
        self._tilt = radians(23.4392911 - 0.0130042 * time)
        days = (moment - _EPOCH) / DAY
        self._star_time = radians(
            (280.46061837 + 360.98564736629 * days + place.longitude) % 360
        )
        self._latitude = radians(place.latitude)
        height = place.elevation / 1000
        flat = 1 - FLATTENING
        inner = atan2(flat * sin(self._latitude), cos(self._latitude))
        out = EARTH_KM * cos(inner) + height * cos(self._latitude)
        self._home: Vector = (
            out * cos(self._star_time),
            out * sin(self._star_time),
            EARTH_KM * flat * sin(inner) + height * sin(self._latitude),
        )
        self.sun_longitude, sun_km = _sun(time)
        self.moon_longitude, self.moon_latitude, moon_km = _moon(time)
        sun = self._equator(self.sun_longitude, 0, sun_km)
        moon = self._equator(self.moon_longitude, self.moon_latitude, moon_km)
        self.sun = self._from_home(sun)
        self.moon = self._from_home(moon)
        # The middle of the earth's shadow, where the moon is.
        self._shadow = self._from_home(
            tuple(-part * moon_km / sun_km for part in sun)  # type: ignore[arg-type]
        )
        self._shadow_km = moon_km * (
            1.01 * asin(EARTH_KM / moon_km)
            + asin(EARTH_KM / sun_km)
            - asin(SUN_KM / sun_km)
        )

    def _equator(self, longitude: float, latitude: float, km: float) -> Vector:
        along, high = radians(longitude), radians(latitude)
        x, y, z = cos(high) * cos(along), cos(high) * sin(along), sin(high)
        c, s = cos(self._tilt), sin(self._tilt)
        return km * x, km * (y * c - z * s), km * (y * s + z * c)

    def _turned(self, x: float, y: float, z: float) -> Vector:
        """Return a vector along the equator as east, north and up at home."""
        c, s = cos(self._star_time), sin(self._star_time)
        south, east = x * c + y * s, -x * s + y * c
        c, s = cos(self._latitude), sin(self._latitude)
        return east, z * c - south * s, z * s + south * c

    def _from_home(self, vector: Vector) -> Direction:
        x, y, z = (there - here for there, here in zip(vector, self._home, strict=True))
        far = hypot(x, y, z)
        return Direction(self._turned(x / far, y / far, z / far), far)

    @staticmethod
    def _beside(middle: Vector, other: Vector) -> tuple[float, float]:
        """Return where something is when one looks at the middle: right and up.

        The length is the angle between the two, in radians.
        """
        east, north, up = middle
        flat = hypot(east, north) or 1e-9
        right = (other[0] * north - other[1] * east) / flat
        above = other[2] * flat - up * (other[0] * east + other[1] * north) / flat
        size = hypot(right, above)
        if not size:
            return 0.0, 0.0
        along = sum(a * b for a, b in zip(middle, other, strict=True))
        angle = atan2(size, along)
        return right / size * angle, above / size * angle

    # What people want to know

    @property
    def lit(self) -> float:
        """Return how much of the moon is lit, 0 to 1."""
        apart = hypot(*self._beside(self.moon.towards, self.sun.towards))
        phase = atan2(self.sun.km * sin(apart), self.moon.km - self.sun.km * cos(apart))
        return (1 + cos(phase)) / 2

    @property
    def from_full(self) -> float:
        """Return how many degrees the moon is before or after full, 0 to 180."""
        return abs((self.moon_longitude - self.sun_longitude) % 360 - 180)

    @property
    def sunward(self) -> float:
        """Return the side of the moon that is lit: degrees clockwise from its top."""
        right, up = self._beside(self.moon.towards, self.sun.towards)
        return degrees(atan2(right, up)) % 360

    @property
    def north(self) -> float:
        """Return where the north of the moon is: degrees clockwise from its top.

        Its axis stands within 2 degrees of upright on the path of the earth.
        """
        pole = self._turned(0, -sin(self._tilt), cos(self._tilt))
        right, up = self._beside(self.moon.towards, pole)
        return degrees(atan2(right, up)) % 360

    def bite(self) -> Bite | None:
        """Return the eclipse as it is now, if the sun or the moon is covered."""
        if self.from_full < 90:
            body, seen = Body.MOON, self.moon
            radius = asin(MOON_KM / seen.km)
            cover, wide = self._shadow, self._shadow_km / self._shadow.km
        else:
            body, seen = Body.SUN, self.sun
            radius = asin(SUN_KM / seen.km)
            cover, wide = self.moon, asin(MOON_KM / self.moon.km)
        right, up = (
            part / radius for part in self._beside(seen.towards, cover.towards)
        )
        size = wide / radius
        covered = _overlap(hypot(right, up), size)
        return Bite(body, right, up, size, covered) if covered > 0 else None


def _overlap(apart: float, size: float) -> float:
    """Return how much of a disc with radius 1 another one covers."""
    if apart >= 1 + size:
        return 0.0
    if apart <= abs(size - 1):
        return min(1.0, size * size)
    one = acos((apart * apart + 1 - size * size) / (2 * apart))
    two = acos((apart * apart + size * size - 1) / (2 * apart * size))
    kite = (1 + size + apart) * (1 + size - apart) * (apart + 1 - size)
    kite *= apart + size - 1
    return (one + size * size * two - sqrt(max(0.0, kite)) / 2) / pi


# When things happen


def moon_is_up(view: View) -> bool:
    """Return whether the upper edge of the moon is above the horizon."""
    return view.moon.altitude > -LIFT - degrees(MOON_KM / view.moon.km)


def next_rise(start: datetime, place: Place) -> datetime | None:
    """Return when the moon rises next, or None if not within a day or so."""
    step = timedelta(minutes=20)
    before = moon_is_up(View(start, place))
    for number in range(1, 26 * 3):
        moment = start + number * step
        up = moon_is_up(View(moment, place))
        if up and not before:
            low, high = moment - step, moment
            while high - low > timedelta(seconds=10):
                middle = low + (high - low) / 2
                if moon_is_up(View(middle, place)):
                    high = middle
                else:
                    low = middle
            return high
        before = up
    return None


LONGEST_HALF = timedelta(hours=3, minutes=30)
"""No eclipse begins earlier before new or full moon, or ends later after it."""
FARTHEST = 1.7
"""Degrees from the path of the sun. With more there is no eclipse anywhere."""
LEAST_COVERED = 0.01
MOON_LEAD = 360 / 29.530589
"""Degrees that the moon gains on the sun in a day."""


def next_eclipse(start: datetime, place: Place, within: timedelta) -> Eclipse | None:
    """Return the next eclipse that is not over yet and can be seen from a place."""
    moment = start - LONGEST_HALF
    while True:
        view = View(moment, place)
        ahead = (view.sun_longitude - view.moon_longitude) % 180
        meet = moment + ahead / MOON_LEAD * DAY
        for _ in range(4):
            view = View(meet, place)
            miss = (view.sun_longitude - view.moon_longitude + 90) % 180 - 90
            meet += miss / MOON_LEAD * DAY
        if meet - LONGEST_HALF > start + within:
            return None
        if abs(view.moon_latitude) < FARTHEST:
            found = _seen_eclipse(meet, place)
            if found is not None and found.ends > start:
                return found
        moment = max(moment, meet) + timedelta(days=10)


def _seen_eclipse(meet: datetime, place: Place) -> Eclipse | None:
    """Follow one new or full moon, and return what a place sees of it."""
    first = (meet - LONGEST_HALF).replace(second=0, microsecond=0)

    def covered(minute: int) -> tuple[float, Body | None]:
        view = View(first + minute * MINUTE, place)
        bite = view.bite()
        if bite is None or bite.covered < LEAST_COVERED:
            return 0.0, None
        seen = view.sun if bite.body is Body.SUN else view.moon
        return (bite.covered, bite.body) if seen.altitude > -LIFT else (0.0, None)

    last = 2 * LONGEST_HALF // MINUTE
    coarse = 6
    some = [minute for minute in range(0, last + 1, coarse) if covered(minute)[1]]
    if not some:
        return None
    fine = {
        minute: covered(minute)
        for minute in range(some[0] - coarse, some[-1] + coarse + 1)
    }
    seen = [minute for minute, (_, body) in fine.items() if body is not None]
    most = max(fine[minute][0] for minute in seen)
    # A total one stays so for a while: the middle of that is the best moment.
    best = [minute for minute in seen if fine[minute][0] >= most - 1e-6]
    body = fine[seen[0]][1]
    assert body is not None
    return Eclipse(
        body,
        first + seen[0] * MINUTE,
        first + best[len(best) // 2] * MINUTE,
        first + seen[-1] * MINUTE,
        most,
    )
