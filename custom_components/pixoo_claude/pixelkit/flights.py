"""Names and colours of flights, for the pages that show aircraft."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .fonts import SMALL
from .text import fit, label_text

if TYPE_CHECKING:
    from .fonts import Font, Glyph
    from .model import Airport, Flight
    from .theme import Colour

_NOTHING = {"", "N/A", "NA", "NONE", "NULL", "UNKNOWN", "UNAVAILABLE", "-", "--"}


def known(text: object) -> str:
    """Return drawable capitals, or nothing for the many ways to say unknown."""
    shown = label_text(text)
    return "" if shown in _NOTHING else shown


_TYPES = {
    "A19N": "A319NEO", "A20N": "A320NEO", "A21N": "A321NEO", "A332": "A330-200",
    "A333": "A330-300", "A339": "A330NEO", "A359": "A350-900", "A35K": "A350",
    "A388": "A380", "AT72": "ATR 72", "AT75": "ATR 72", "AT76": "ATR 72",
    "B37M": "737 MAX", "B38M": "737 MAX", "B39M": "737 MAX", "B736": "737-600",
    "B737": "737-700", "B738": "737-800", "B739": "737-900", "B744": "747-400",
    "B748": "747-8", "B752": "757-200", "B763": "767-300", "B772": "777-200",
    "B77W": "777-300", "B788": "787-8", "B789": "787-9", "B78X": "787-10",
    "BCS1": "A220", "BCS3": "A220", "DH8D": "DASH 8", "E290": "E190-E2",
    "E295": "E195-E2",
}  # fmt: skip


def type_name(flight: Flight) -> str:
    """Return the name people use for a type of aircraft."""
    if code := known(flight.aircraft_code):
        return _TYPES.get(code, code)
    name = known(flight.aircraft)
    for maker in ("AIRBUS ", "BOEING ", "EMBRAER ", "BOMBARDIER "):
        name = name.removeprefix(maker)
    return name


_WHITE: Colour = (225, 225, 220)
_GREY: tuple[Colour, Colour] = ((164, 172, 196), (110, 116, 140))
_LIVERIES: dict[str, tuple[Colour, Colour]] = {
    "A3": ((40, 110, 230), _WHITE),
    "AF": ((40, 80, 220), (235, 40, 50)),
    "AL": ((40, 90, 230), (255, 200, 0)),
    "AZ": ((40, 110, 230), _WHITE),
    "BA": ((40, 80, 200), (235, 40, 50)),
    "EK": ((225, 30, 40), (20, 170, 90)),
    "FR": ((40, 90, 230), (255, 200, 0)),
    "KL": ((0, 160, 225), _WHITE),
    "KM": ((235, 40, 50), _WHITE),
    "LH": ((30, 70, 190), (255, 180, 0)),
    "LS": ((235, 40, 50), _WHITE),
    "LX": ((225, 30, 40), _WHITE),
    "OS": ((225, 30, 40), _WHITE),
    "QR": ((170, 30, 80), _WHITE),
    "SK": ((40, 80, 220), _WHITE),
    "TK": ((225, 30, 40), _WHITE),
    "U2": ((255, 110, 0), _WHITE),
    "VY": ((255, 200, 0), (150, 150, 150)),
    "W6": ((220, 30, 150), (120, 70, 230)),
}
"""Two colours for a tail. A stripe of colour, never a logo."""


def livery(code: str) -> tuple[Colour, Colour]:
    """Return the colours of an airline, grey when it is not known."""
    return _LIVERIES.get(known(code), _GREY)


TAIL: Glyph = (
    ".....###",
    "....####",
    "...#####",
    "..oooooo",
    "..oooooo",
    ".#######",
    "########",
    "########",
)
"""A tail fin in the two colours of an airline."""


def flight_name(flight: Flight) -> str:
    """Return the flight number, or the callsign."""
    return known(flight.number) or known(flight.callsign)


_SMALL_WORDS = {"DE", "DI", "DEL", "DELLA", "AM", "AN", "OF", "THE", "LA", "EL", "SUR"}


def city_name(airport: Airport, width: int, font: Font = SMALL) -> str:
    """Return a city that fits a width. It loses whole words first, then letters."""
    city = known(known(airport.city).split("/")[0].split("(")[0].strip())
    words = city.split(" ")
    while len(words) > 1 and font.width(" ".join(words)) > width:
        words.pop()
        while len(words) > 1 and words[-1] in _SMALL_WORDS:
            words.pop()
    return fit(" ".join(words), (font,), width)[0]
