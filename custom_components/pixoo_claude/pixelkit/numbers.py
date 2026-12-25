"""Write numbers, units and times in as little room as possible."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
import math

from .text import unit_text

HOUR = 3600
DAY = 24 * HOUR

_NOT_A_NUMBER = (TypeError, ValueError, OverflowError)

type Part = tuple[str, str]
"""A number and the small letters after it, such as ("4", "h")."""

type Parts = tuple[Part, ...]

NO_VALUE: Parts = (("--", ""),)


@dataclass(frozen=True, slots=True)
class Ways:
    """Ways to write one value, best first."""

    good: tuple[Parts, ...]
    """Say all that matters. Use the biggest size that fits one of these."""
    short: tuple[Parts, ...] = ()
    """Say less. Only for when none of the good ones fits in any size."""


MISSING = Ways((NO_VALUE,))

_SCALES = ((1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "k"))
_SCALED_UNITS = ("W", "Wh", "VA", "B", "B/s", "bit/s", "Hz", "g", "m", "Pa", "")
"""Units that take a k or M in front. Others keep the plain number."""
_OBVIOUS = ("°", "%", "ppm", "PPM", "ppb", "PPB", "lx", "hPa", "HPA", "RPM", "dB")
"""Units that may go when the number needs the room: the label says enough."""
_LONG = 3
"""Units with more letters than this would be bigger than their number."""
_KILO = {"kW": "W", "kWh": "Wh", "kVA": "VA", "kvar": "var", "MW": "kW", "MWh": "kWh"}
"""Units that people read a thousand times smaller once they drop below one."""
_CURRENCY = ("$", "€", "£")


def finite(value: float | None) -> float | None:
    """Return the value, or None when it is missing, nan or infinite."""
    if value is None:
        return None
    try:
        number = float(value)
    except _NOT_A_NUMBER:
        return None
    return number if math.isfinite(number) else None


def _plain(value: float, decimals: int) -> str:
    # Halves go away from zero, as people do it: 18.5 is 19 and -18.5 is -19.
    step = Decimal(1).scaleb(-decimals)
    text = f"{Decimal(repr(value)).quantize(step, ROUND_HALF_UP):f}"
    return text[1:] if text.startswith("-") and not text.strip("-0.") else text


def _auto_decimals(value: float) -> int:
    size = abs(value)
    if value == round(value) or size >= 100:
        return 0
    if size >= 10:
        return 0 if abs(value - round(value)) < 0.05 else 1
    return 1 if abs(value * 10 - round(value * 10)) < 0.05 else 2


def smaller_unit(value: float | None, unit: str) -> tuple[float, str, bool]:
    """Pick the scale for a value: (factor, unit, whether it changed).

    Below 1 kW the answer is watts. The rule looks at the watts as they will be
    written, so 999.6 W is "1.0 kW" and never "1000 W". It has no memory: the
    same value always looks the same.
    """
    number = finite(value)
    below = _KILO.get(unit.strip())
    if number is None or below is None or abs(number) >= 1:
        return 1.0, unit, False
    if _plain(abs(number) * 1000, 0) == "1000":
        return 1.0, unit, False
    return 1000.0, below, True


def number(
    value: float | None,
    unit: str = "",
    precision: int | None = None,
    *,
    compact: bool = False,
) -> Ways:
    """Ways to write a value.

    Without a wanted precision, decimals may go as long as two digits remain,
    because a bigger number says more from a distance than a third digit.
    ``compact`` leaves out units that are longer than a small slot can carry.
    """
    value = finite(value)
    if value is None:
        return MISSING
    if abs(value) < 10_000:
        factor, unit, changed = smaller_unit(value, unit)
        if changed:
            value, precision = value * factor, 0
    unit = _brief(unit_text(unit))
    if compact and len(unit) > _LONG:
        unit = ""
    decimals = _auto_decimals(value) if precision is None else max(0, min(3, precision))
    scalable = unit in _SCALED_UNITS
    good: list[Parts] = []
    short: list[Parts] = []

    def add(to: list[Parts], digits: str, letters: str) -> None:
        way: Parts = ((digits, letters),)
        if unit in _CURRENCY:
            # Money has its sign in front, and any k or M behind.
            sign = "-" if digits.startswith("-") else ""
            tail = letters.removesuffix(unit)
            way = ((sign, unit), (digits.lstrip("-"), tail))
        if way not in good and way not in short:
            to.append(way)

    if abs(value) < 10_000:
        # A decimal goes before the unit does: 67 % says more than 67.4.
        for letters in (unit, ""):
            if letters != unit and unit not in _OBVIOUS and len(unit) <= 4:
                continue
            for places in range(decimals, -1, -1):
                digits = _plain(value, places)
                enough = sum(c.isdigit() for c in digits.lstrip("-0.")) >= 2
                keep = places == decimals or (precision is None and enough)
                add(good if keep else short, digits, letters)
    for size, prefix in _SCALES:
        if round(abs(value)) >= size:
            letters = prefix + unit if scalable else prefix
            scaled = value / size
            if abs(scaled) >= 1000:
                add(short, "-999" if value < 0 else "999", "T")
                break
            for places in (1, 0) if abs(scaled) < 100 else (0,):
                to = good if scalable and places else short
                add(to, _plain(scaled, places), letters)
            break
    if abs(value) < 1000:
        add(short, _plain(value, 0), "")
    return Ways(tuple(good) or tuple(short), tuple(short))


def _brief(unit: str) -> str:
    """Drop the scale's letter: a home uses one, so it says nothing new."""
    return "°" if unit in ("°C", "°F") else unit


def percent(value: float) -> int:
    """Whole percent. 0 and 100 are only shown when they are exact."""
    if value <= 0:
        return 0
    if value >= 100:
        return 100
    return min(99, max(1, int(_plain(value, 0))))


def degrees(value: float) -> str:
    """Write a temperature in whole degrees, such as "-12°"."""
    return f"{_plain(min(999.0, max(-999.0, value)), 0)}°"


def duration(seconds: float | None) -> Ways:
    """Ways to write a time left."""
    seconds = finite(seconds)
    if seconds is None:
        return MISSING
    if seconds < 60:
        return Ways(((("<1" if seconds > 0 else "0", "m"),),))
    hours, minute = divmod(int(seconds // 60), 60)
    days, hour = divmod(hours, 24)
    if days > 99:
        return Ways((((">99", "d"),),))
    if days:
        only: Parts = ((str(days), "d"),)
        return Ways((((str(days), "d"), (str(hour), "h")),), (only,))
    if hours:
        only = ((str(hours), "h"),)
        return Ways((((str(hours), "h"), (f"{minute:02}", "m")),), (only,))
    return Ways((((str(minute), "m"),),))


def joined(parts: Parts) -> str:
    """Write it as plain text, such as "4h39m"."""
    return "".join(digits + letters for digits, letters in parts)


def in_front(parts: Parts) -> bool:
    """Whether the first part is a sign that belongs before the number."""
    return parts[0][1] in _CURRENCY and not parts[0][0].strip("-")


def coarse(seconds: float | None) -> str:
    """Only the largest unit, such as "4h"."""
    ways = duration(seconds)
    return joined((ways.short or ways.good)[-1])


def age(seconds: float) -> str:
    """How old something is, such as "3h ago"."""
    old = finite(seconds) or 0
    return "just now" if old < 60 else f"{coarse(old)} ago"
