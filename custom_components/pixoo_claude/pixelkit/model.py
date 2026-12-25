"""Pure data passed from the integration to the renderer. No Home Assistant here."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image


class Severity(IntEnum):
    """How bad a reading is. Decided by the integration, never by a widget."""

    OK = 0
    WARN = 1
    CRITICAL = 2


class WidgetKind(StrEnum):
    """How a reading is drawn. AUTO picks from the data and the slot."""

    AUTO = "auto"
    BAR = "bar"
    NUMBER = "number"
    SPARKLINE = "sparkline"
    GAUGE = "gauge"
    STATUS = "status"
    COUNTDOWN = "countdown"


class Layout(StrEnum):
    """How a sensor page is divided. AUTO picks from the number of readings."""

    AUTO = "auto"
    HERO = "hero"
    ROWS = "rows"
    GRID = "grid"


@dataclass(frozen=True, slots=True)
class Reading:
    """One value to show, already converted and judged."""

    key: str
    label: str
    value: float | None = None
    text: str | None = None
    """Word for a non-numeric state, such as "open". Used when value is None."""
    unit: str = ""
    precision: int | None = None
    """Decimals wanted. None lets the widget choose what fits."""
    minimum: float | None = None
    maximum: float | None = None
    warn: float | None = None
    critical: float | None = None
    """Levels in the reading's unit, only for drawing marks."""
    severity: Severity = Severity.OK
    available: bool = True
    stale_s: float | None = None
    """Age of the last known value when the source is unavailable."""
    remaining_s: float | None = None
    """Seconds until it ends, for countdowns."""
    history: tuple[float | None, ...] = ()
    """Evenly spaced, oldest first. None marks a gap."""
    icon: str = "none"
    accent: str = "auto"
    widget: WidgetKind = WidgetKind.AUTO


@dataclass(frozen=True, slots=True)
class Meter:
    """A quota. `used` is always percent used; Style decides what is shown."""

    label: str
    used: float | None
    resets_in_s: float | None = None
    pace: float | None = None
    """Percentage points ahead (+) or behind (-) an even burn."""
    severity: Severity = Severity.OK
    stale_s: float | None = None
    brand: str = "claude"
    owner: str = ""
    """Name of the account, when there is more than one of the same brand."""
    runs_out: str = ""
    """Day on which it will be used up, such as "Thu", when that is before the reset."""


@dataclass(frozen=True, slots=True)
class UsagePage:
    """One to four meters."""

    title: str
    meters: tuple[Meter, ...]
    brand: str = "claude"
    highlight: bool = False
    """Play the attention burst once, for a milestone."""


@dataclass(frozen=True, slots=True)
class SensorPage:
    """One to four readings."""

    title: str
    readings: tuple[Reading, ...]
    layout: Layout = Layout.AUTO
    highlight: bool = False


@dataclass(frozen=True, slots=True)
class JobPage:
    """Something with an end."""

    title: str
    state: str
    progress: float | None = None
    remaining_s: float | None = None
    finish_at: str = ""
    """Clock time already formatted, such as "17:40"."""
    detail: str = ""
    icon: str = "none"
    severity: Severity = Severity.OK
    done: bool = False
    readings: tuple[Reading, ...] = ()


@dataclass(frozen=True, slots=True)
class MessagePage:
    """An alert or a message sent by an automation."""

    title: str
    text: str = ""
    icon: str = "none"
    severity: Severity = Severity.OK


@dataclass(frozen=True, slots=True)
class Airport:
    """One end of a flight."""

    code: str = ""
    city: str = ""


@dataclass(frozen=True, slots=True)
class Flight:
    """One aircraft in the air. Where it is, is only told as seen from home."""

    number: str = ""
    callsign: str = ""
    airline: str = ""
    """Short name, such as "Ryanair"."""
    airline_code: str = ""
    """IATA code. Only chooses the two colours of the tail."""
    aircraft_code: str = ""
    """ICAO type, such as "A20N"."""
    aircraft: str = ""
    """Full name of the type, used when the code is missing."""
    origin: Airport = Airport()
    destination: Airport = Airport()
    altitude_ft: float | None = None
    climb_fpm: float | None = None
    heading: float | None = None
    distance: float | None = None
    """From home, in the unit of the page."""
    bearing: float | None = None
    """Direction from home to the aircraft, in degrees."""


@dataclass(frozen=True, slots=True)
class RadarPage:
    """Every aircraft within a range of home."""

    title: str
    """Not drawn. The round scope needs the room."""
    flights: tuple[Flight, ...]
    reach: float = 50
    """Distance from home to the outer ring."""
    unit: str = "km"


@dataclass(frozen=True, slots=True)
class OverheadPage:
    """The one aircraft above the house."""

    title: str
    """Not drawn. The airline stands there."""
    flight: Flight
    home: str = ""
    """Code of the local airport. Its end of the route is drawn quieter."""
    altitude_unit: str = "ft"
    """What the altitude is written in: "ft" or "m"."""


class Falling(StrEnum):
    """What comes down."""

    RAIN = "rain"
    SLEET = "sleet"
    SNOW = "snow"
    HAIL = "hail"
    THUNDER = "thunder"


@dataclass(frozen=True, slots=True)
class RainHour:
    """One hour of the forecast."""

    hour: int
    """On the clock at home, 0 to 23. A lower one than before is the next day."""
    level: float | None = 0
    """Height of its bar, 0 to 1. None when the forecast does not say."""
    counts: bool = False
    """Whether it is enough to be called rain."""
    kind: Falling = Falling.RAIN
    heavy: bool = False


@dataclass(frozen=True, slots=True)
class RainPage:
    """When it starts to rain, or when it stops."""

    title: str
    """Not drawn. What falls stands there."""
    kind: Falling | None = None
    """None while it stays dry."""
    now: bool = False
    """It rains already, so `time` is when it stops."""
    time: str = ""
    """Clock time already formatted. Empty when only the day is known, or no end."""
    day: str = ""
    """Word for the day of `time`, such as "tomorrow". Empty for today."""
    amount: float | None = None
    """Everything that falls from the start to the end."""
    unit: str = "mm"
    chance: float | None = None
    """Percent. Shown when there is no amount."""
    heavy: bool | None = None
    """None for ordinary rain, False for light rain."""
    thunder: bool = False
    """Whether thunder comes with it, now or later."""
    hours: tuple[RainHour, ...] = ()
    """From the current hour on, without holes."""
    dry_hours: int = 0
    """How long it surely stays dry."""


class Ground(IntEnum):
    """What is below a lamp of the map."""

    WATER = 0
    LAND = 1
    TOWN = 2
    RIVER = 3


class Echo(IntEnum):
    """What the radar sees above a lamp of the map."""

    NONE = 0
    LIGHT = 1
    RAIN = 2
    HEAVY = 3
    SNOW = 4
    HEAVY_SNOW = 5


@dataclass(frozen=True, slots=True)
class Strike:
    """Lightning at one lamp of the map."""

    x: int
    y: int
    age: int = 0
    """0 in the first minutes, then 1, and 2 before it goes."""


@dataclass(frozen=True, slots=True)
class RainMapPage:
    """Rain around home, as the radar sees it."""

    title: str
    """Not drawn. The map needs the room."""
    ground: bytes
    """A ``Ground`` for each lamp, row by row from the north-west."""
    echoes: bytes = b""
    """An ``Echo`` for each lamp. Empty when nobody knows."""
    before: tuple[bytes, ...] = ()
    """The same some time ago, oldest first. They are played before the still."""
    distance: float | None = None
    """To the nearest rain. 0 when it rains here, and None when none is near."""
    snow: bool = False
    """Whether that is snow."""
    strikes: tuple[Strike, ...] = ()
    strike_distance: float | None = None
    """To the nearest strike, when that is what the caption should say."""
    star: Strike | None = None
    """The strike that the caption is about, or the newest one."""
    reach: float = 30
    """Distance from home to the ring."""
    unit: str = "km"


@dataclass(frozen=True, slots=True)
class ClockPage:
    """The time, large."""

    title: str
    """Not drawn. The time needs the room."""
    time: str
    """Already formatted, such as "16:42"."""
    date: str = ""
    """Weekday or month and the day, such as "Wed 24". Up to 6 letters."""
    half: str = ""
    """"AM" or "PM" on a 12-hour clock."""
    passed: float | None = None
    """How much of the day is over, 0 to 1. None draws no line of the day."""
    light: tuple[tuple[float, float], ...] = ()
    """When the sun is up, as parts of the day."""
    temperature: float | None = None


class Sky(StrEnum):
    """Weather, by the names Home Assistant has for it."""

    CLEAR_NIGHT = "clear-night"
    CLOUDY = "cloudy"
    EXCEPTIONAL = "exceptional"
    FOG = "fog"
    HAIL = "hail"
    LIGHTNING = "lightning"
    LIGHTNING_RAINY = "lightning-rainy"
    PARTLY_CLOUDY = "partlycloudy"
    POURING = "pouring"
    RAINY = "rainy"
    SNOWY = "snowy"
    SNOWY_RAINY = "snowy-rainy"
    SUNNY = "sunny"
    WINDY = "windy"
    WINDY_VARIANT = "windy-variant"


@dataclass(frozen=True, slots=True)
class Ahead:
    """The weather of a day or a night to come."""

    label: str
    """Such as "today", "night" or "Thu"."""
    sky: Sky | None = None
    night: bool = False
    high: float | None = None
    low: float | None = None


@dataclass(frozen=True, slots=True)
class WeatherPage:
    """The weather now and what comes next."""

    title: str
    """Not drawn. The picture says what it is about."""
    sky: Sky | None = None
    night: bool = False
    """Shows the moon instead of the sun."""
    temperature: float | None = None
    """All temperatures are in one unit, the one of the home."""
    ahead: tuple[Ahead, ...] = ()
    """Up to three. Without any, the weather is written out."""


@dataclass(frozen=True, slots=True)
class PhotoPage:
    """One photo, from edge to edge."""

    title: str
    """Not drawn. Words would hide too much of so few pixels."""
    picture: bytes
    """64x64 pixels as RGB, from ``photo.shrink``."""


@dataclass(frozen=True, slots=True)
class Shade:
    """What covers a part of the sun or the moon. Lengths are in the radius of that."""

    right: float
    up: float
    """Where the middle of what covers it is."""
    size: float
    covered: float
    """How much of the disc is covered, 0 to 1."""
    sun: bool = False
    """The moon is before the sun, not the shadow of the earth on the moon."""


@dataclass(frozen=True, slots=True)
class MoonPage:
    """The moon as it stands in the sky at home, or an eclipse."""

    title: str
    """Not drawn. The picture says what it is about."""
    lit: float = 1.0
    """How much of the disc is lit, 0 to 1."""
    sunward: float = 270
    """Where the lit side is, in degrees clockwise from the top."""
    north: float = 0
    """Where the north of the moon is. South of the equator that is below."""
    rises: str = ""
    """Clock time already formatted, while the moon is down."""
    shade: Shade | None = None


type Page = (
    UsagePage
    | SensorPage
    | JobPage
    | MessagePage
    | RadarPage
    | OverheadPage
    | RainPage
    | RainMapPage
    | ClockPage
    | WeatherPage
    | PhotoPage
    | MoonPage
)


@dataclass(frozen=True, slots=True)
class Style:
    """User choices that apply to every page."""

    theme: str = "dark"
    show_remaining: bool = False
    clock: str = ""
    """Clock text already formatted, or empty for none."""
    animate: bool = True
    page_index: int = 0
    page_count: int = 1
    show_dots: bool = False
    """Show which page this is along the bottom edge."""


@dataclass(frozen=True, slots=True)
class Rendered:
    """What the panel should show: play `burst` once, then rest on `still`."""

    still: Image.Image
    burst: tuple[Image.Image, ...] = field(default=())
