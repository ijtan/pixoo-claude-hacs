"""The moon page: how the moon stands tonight, and when that is worth a look."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ECLIPSES,
    CONF_EVENINGS,
    CONF_TIME_FORMAT,
    EVENINGS_EVERY,
    TIME_12,
)
from .heavens import Body, Eclipse, Place, View, moon_is_up, next_eclipse, next_rise
from .pixelkit.model import MoonPage, Shade
from .sources import Memory, whole_minute

EVENING_FROM = 18
"""Before this hour nobody is told, however early it gets dark in winter."""
DARK = -4.0
"""Altitude of the sun. Dark enough for the moon to stand out."""
WELL_UP = 3.0
"""Altitude of the moon. Lower it is behind the houses."""
AROUND_FULL = 20.0
"""Degrees from full, which the moon needs a day and a half for."""
TURN_STEP = 5
"""Degrees. The moon turns all night, and not each lamp is worth a new picture."""
PEAK_SOON = timedelta(minutes=10)
"""An eclipse that is nearly at its best is only shown then."""
LOOK_AHEAD = timedelta(days=2)
LOOK_AGAIN = timedelta(hours=6)
KEEP_SEEN = 8


@dataclass(slots=True)
class Seen:
    """What was already in front, so that it does not come twice."""

    what: list[str] = field(default_factory=list)


class MoonSource:
    """Follows the moon for one page."""

    def __init__(
        self,
        hass: HomeAssistant,
        key: str,
        title: str,
        data: Mapping[str, Any],
        memory: Memory,
        saved: Callable[[], object],
    ) -> None:
        """Pick up where a previous load, or a previous start, left off."""
        self._hass = hass
        self.title = title
        self._every = data.get(CONF_EVENINGS) == EVENINGS_EVERY
        self._eclipses = bool(data.get(CONF_ECLIPSES, True))
        self._twelve = data.get(CONF_TIME_FORMAT) == TIME_12

        def restored() -> Seen:
            before = saved()
            return Seen(
                [str(what) for what in before] if isinstance(before, list) else []
            )

        self.seen: Seen = memory.keep(f"moon:{key}", None, restored)
        self._view: tuple[object, View] | None = None
        self._rise: tuple[object, datetime | None, datetime] | None = None
        self._eclipse: tuple[object, Eclipse | None, datetime] | None = None

    # Working it out, but only now and then

    def _place(self) -> Place:
        config = self._hass.config
        return Place(config.latitude, config.longitude, config.elevation)

    def _look(self, moment: datetime) -> View:
        known = (moment, self._place())
        if self._view is None or self._view[0] != known:
            self._view = known, View(*known)
        return self._view[1]

    def _next_rise(self, moment: datetime) -> datetime | None:
        place = self._place()
        if (
            self._rise is None
            or self._rise[0] != place
            or not self._rise[2] - LOOK_AGAIN <= moment < self._rise[2]
        ):
            rise = next_rise(moment, place)
            again = moment + LOOK_AGAIN
            self._rise = place, rise, min(again, rise) if rise else again
        return self._rise[1]

    def _next_eclipse(self, moment: datetime) -> Eclipse | None:
        """Return an eclipse of these days that is not over."""
        if not self._eclipses:
            return None
        place = self._place()
        if (
            self._eclipse is None
            or self._eclipse[0] != place
            or not self._eclipse[2] - LOOK_AGAIN <= moment < self._eclipse[2]
        ):
            found = next_eclipse(moment, place, LOOK_AHEAD)
            again = moment + LOOK_AGAIN
            self._eclipse = place, found, min(again, found.ends) if found else again
        return self._eclipse[1]

    def eclipse_now(self) -> Eclipse | None:
        """Return the eclipse that can be seen at this moment."""
        moment = whole_minute(dt_util.utcnow())
        eclipse = self._next_eclipse(moment)
        if eclipse is None or not eclipse.begins <= moment <= eclipse.ends:
            return None
        return eclipse

    # When it comes in front

    def _is_evening(self, moment: datetime) -> bool:
        """Return True while it is dark, the moon is up and people are too."""
        if dt_util.as_local(moment).hour < EVENING_FROM:
            return False
        view = self._look(moment)
        return (
            view.sun.altitude <= DARK
            and view.moon.altitude >= WELL_UP
            and (self._every or view.from_full <= AROUND_FULL)
        )

    def worth_a_look(self) -> str | None:
        """Return a name for what there is to see now, or None.

        It is the same name for as long as it is the same thing.
        """
        moment = whole_minute(dt_util.utcnow())
        if (eclipse := self.eclipse_now()) is not None:
            day = f"{eclipse.peak:%Y-%m-%d}"
            if moment >= eclipse.peak:
                return f"{day} peak"
            if eclipse.peak - moment > PEAK_SOON:
                return f"{day} start"
            return None
        if self._is_evening(moment):
            return f"{dt_util.as_local(moment):%Y-%m-%d} evening"
        return None

    def news(self) -> str | None:
        """Return what there is to see now, if it was not in front yet."""
        what = self.worth_a_look()
        return None if what is None or what in self.seen.what else what

    def was_shown(self, what: str) -> None:
        """Hear that it was in front."""
        seen, local = [what], dt_util.now()
        eclipse = self.eclipse_now()
        if (
            eclipse is not None
            and eclipse.body is Body.MOON
            and local.hour >= EVENING_FROM
        ):
            # The moon has been seen, so it does not come again after the eclipse.
            seen.append(f"{local:%Y-%m-%d} evening")
        self.seen.what = [*self.seen.what, *seen][-KEEP_SEEN:]

    def describe(self) -> dict[str, Any]:
        """Return what helps to find a fault. Times would tell where the home is."""
        what = self.worth_a_look()
        return {
            "to_see": what.split()[-1] if what else None,
            "was_in_front": what in self.seen.what if what else None,
        }

    # The page

    def page(self, _now: float) -> MoonPage:
        """Return the page as it is this minute."""
        moment = whole_minute(dt_util.utcnow())
        view = self._look(moment)
        shade, rises = None, ""
        if self.eclipse_now() is not None and (bite := view.bite()) is not None:
            shade = Shade(
                right=round(bite.right, 2),
                up=round(bite.up, 2),
                size=round(bite.size, 2),
                # All of it is only said when it is all: that is when people look up.
                covered=1.0 if bite.covered >= 1 else min(0.99, round(bite.covered, 2)),
                sun=bite.body is Body.SUN,
            )
        elif not moon_is_up(view) and (rise := self._next_rise(moment)) is not None:
            rises = self._clock_time(rise)
        return MoonPage(
            self.title,
            lit=round(view.lit, 2),
            sunward=_in_steps(view.sunward),
            north=_in_steps(view.north),
            rises=rises,
            shade=shade,
        )

    def _clock_time(self, moment: datetime) -> str:
        local = dt_util.as_local(moment + timedelta(seconds=30))
        if not self._twelve:
            return f"{local.hour}:{local.minute:02d}"
        half = "AM" if local.hour < 12 else "PM"
        return f"{local.hour % 12 or 12}:{local.minute:02d} {half}"


def _in_steps(angle: float) -> float:
    return round(angle / TURN_STEP) * TURN_STEP % 360
