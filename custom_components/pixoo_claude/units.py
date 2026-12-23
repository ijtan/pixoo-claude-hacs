"""Changes levels along when a sensor starts to report in another unit."""

from __future__ import annotations

from collections.abc import Callable

from homeassistant.components.sensor.const import UNIT_CONVERTERS
from homeassistant.util.unit_conversion import TemperatureDeltaConverter

type Convert = Callable[[float | None], float | None]


def converter(old: str, new: str, device_class: str | None) -> Convert | None:
    """Return how to go from one unit to another, or None when nobody can say."""
    if old == new:
        return lambda value: value
    known = UNIT_CONVERTERS.get(device_class)
    if known is None and not (old and new):
        return None
    # Without a class the units must leave no doubt. Gases share theirs, and a
    # level is a temperature and not a difference between two.
    fitting = [
        candidate
        for candidate in ({known} if known else set(UNIT_CONVERTERS.values()))
        if {old or None, new or None} <= candidate.VALID_UNITS
        and (known or candidate is not TemperatureDeltaConverter)
    ]
    if len(fitting) != 1:
        return None
    change = fitting[0].converter_factory(old or None, new or None)

    def convert(value: float | None) -> float | None:
        try:
            return None if value is None else change(value)
        except ZeroDivisionError:
            # Some pairs are each other's inverse, such as kWh/100km and km/kWh.
            return None

    return convert
