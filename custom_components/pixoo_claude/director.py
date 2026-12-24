"""Decides which pages are worth showing. Draws nothing and sends nothing."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import partial
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .clock import ClockSource
from .const import (
    CONF_ALERT_COOLDOWN,
    CONF_ALERT_PRIORITY,
    CONF_ALERT_SECONDS,
    CONF_BARS_PER_PAGE,
    CONF_CLAUDE_ENABLED,
    CONF_CLOUD_WHEN_IDLE,
    CONF_CODEX_ENABLED,
    CONF_COMBINE_USAGE,
    CONF_DANCE,
    CONF_DWELL,
    CONF_FLASH_THRESHOLD,
    CONF_HIGHLIGHTS,
    CONF_INVERT,
    CONF_KIND,
    CONF_LAYOUT,
    CONF_METERS,
    CONF_PAGE_DOTS,
    CONF_PAGE_SECONDS,
    CONF_PHOTOS_WHEN,
    CONF_SENSORS,
    CONF_SHOW_CLOCK,
    CONF_SHOW_ENTITY,
    CONF_SHOW_STATES,
    CONF_THEME,
    DEFAULT_OPTIONS,
    KIND_CLOCK,
    KIND_FLIGHTS,
    KIND_JOB,
    KIND_PHOTOS,
    KIND_RAIN,
    KIND_USAGE,
    KIND_WEATHER,
    MAX_PER_PAGE,
    PHOTOS_WHEN_IDLE,
    SUBENTRY_PAGE,
    SUBENTRY_SENSOR,
)
from .flights import FlightSource
from .history import HistoryCache
from .jobs import JobSource
from .models import PixooConfigEntry, Scene, Slot
from .outlook import OutlookSource
from .photos import PhotoSource
from .pixelkit.model import (
    ClockPage,
    JobPage,
    Layout,
    MessagePage,
    OverheadPage,
    Page,
    PhotoPage,
    RadarPage,
    RainPage,
    Reading,
    SensorPage,
    Severity,
    Style,
    UsagePage,
    WeatherPage,
)
from .rain import RainSource
from .sources import Memory, SensorConfig, SensorSource, usable
from .usage import (
    CLAUDE_DOMAIN,
    CODEX_DOMAIN,
    AccountConfig,
    UsageSource,
    account_from_config,
    combined,
    find_accounts,
    has_data,
)

_LOGGER = logging.getLogger(__name__)

SHORTEST_FRONT = 5.0
"""An alert that ends at once still stays this long, so pages do not flip."""
UNSEEN_LIMIT = 120.0
"""How long a message waits for a panel that is off or offline."""


@dataclass(slots=True)
class PageSource:
    """One page of the rotation: how to build it and when it counts."""

    key: str
    name: str
    dwell: float
    build: Callable[[float], Page | None]
    show_entity: str | None = None
    show_states: frozenset[str] = frozenset()
    sensors: tuple[SensorSource, ...] = ()
    alias: str = ""
    filler: bool = False
    """Only shown when no other page is worth it."""

    def is_called(self, name: str) -> bool:
        """Return True if this is a name for the page."""
        names = (self.name, self.key, self.alias)
        return name.strip().casefold() in [known.casefold() for known in names if known]


class Reason(StrEnum):
    """Why something is shown before the rotation."""

    HIGHLIGHT = "highlight"
    OVERHEAD = "overhead"
    REQUEST = "request"
    MESSAGE = "message"
    ALERT = "alert"


RANK = {Reason.HIGHLIGHT: 0, Reason.OVERHEAD: 1}
"""These never cover what somebody asked for or what is wrong. The rest is equal."""


@dataclass(slots=True)
class Front:
    """Something that is shown before the rotation, for a limited time."""

    reason: Reason
    key: str
    event: str
    seconds: float
    created: float
    build: Callable[[float], Page | None]
    sensors: tuple[SensorSource, ...] = ()
    """The critical sensors an alert is about."""
    until: float | None = None
    expires: float | None = None
    """When it is too late to show it, for what happens at one moment only."""
    shown: Callable[[float], None] | None = None
    """Called when it is on the panel, or was sent away before that."""

    def is_over(self, now: float) -> bool:
        """Return True when it had its time or is not needed any more."""
        critical = [sensor.is_critical(now) for sensor in self.sensors]
        if self.until is None:
            if self.sensors:
                return True not in critical
            if self.expires is not None:
                return now >= self.expires
            return now >= self.created + UNSEEN_LIMIT
        seen_enough = now >= self.until - self.seconds + SHORTEST_FRONT
        cleared = bool(critical) and all(state is False for state in critical)
        return now >= self.until or (seen_enough and cleared)


class Director:
    """Turns the configuration and the current states into scenes."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: PixooConfigEntry,
        memory: Memory,
        now: Callable[[], float],
        wake: Callable[[], None],
    ) -> None:
        """Read the configuration once. A change reloads the entry."""
        self._hass = hass
        self._entry = entry
        self._now = now
        self._wake = wake
        options: dict[str, Any] = {**DEFAULT_OPTIONS, **entry.options}
        self.options = options
        self._page_seconds = max(2.0, float(options[CONF_PAGE_SECONDS]))
        self._history = HistoryCache(hass, entry, wake)
        self._announced: set[str] = memory.keep("announced", None, set)
        self._quiet_until: dict[str, float] = memory.keep("quiet", None, dict)
        self._fronts: list[Front] = []
        self._events = 0
        self._broken: set[str] = set()

        self._sensors = {
            subentry.subentry_id: SensorSource(
                hass, SensorConfig.from_subentry(subentry), memory
            )
            for subentry in entry.subentries.values()
            if subentry.subentry_type == SUBENTRY_SENSOR
        }
        self.accounts: tuple[AccountConfig, ...] = automatic_accounts(hass, options)
        self._usage: dict[str, UsageSource] = {}
        self._jobs: dict[str, JobSource] = {}
        self._flights: dict[str, FlightSource] = {}
        self._rain: dict[str, RainSource] = {}
        self._clocks: dict[str, ClockSource] = {}
        self._outlooks: dict[str, OutlookSource] = {}
        self._photos: dict[str, PhotoSource] = {}
        self._photo_lock = asyncio.Lock()
        self._pages: list[PageSource] = []

        for account in self.accounts:
            self._add_usage_page(account, memory, self._page_seconds)
        placed: set[str] = set()
        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_PAGE:
                placed |= self._add_user_page(
                    subentry.subentry_id, subentry.title, subentry.data, memory
                )
        self._add_automatic_pages(
            [sensor for key, sensor in self._sensors.items() if key not in placed]
        )

        self.entity_ids: frozenset[str] = frozenset(
            {sensor.config.entity_id for sensor in self._sensors.values()}
            | {
                entity_id
                for usage in self._usage.values()
                for entity_id in usage.config.entity_ids()
            }
            | {
                entity_id
                for job in self._jobs.values()
                for entity_id in job.entity_ids()
            }
            | {
                source.entity_id
                for source in self._flights.values()
                if source.entity_id
            }
            | {rain.entity_id for rain in self._rain.values() if rain.entity_id}
            | {clock.entity_id for clock in self._clocks.values() if clock.entity_id}
            | {
                entity_id
                for outlook in self._outlooks.values()
                for entity_id in outlook.entity_ids()
            }
            | {page.show_entity for page in self._pages if page.show_entity}
        )

    # Building the list of pages

    def _add_usage_page(
        self, account: AccountConfig, memory: Memory, dwell: float
    ) -> PageSource:
        source = UsageSource(
            self._hass, account, memory, float(self.options[CONF_FLASH_THRESHOLD])
        )
        self._usage[account.key] = source

        def build(_now: float) -> Page | None:
            meters = source.meters()
            if not meters:
                return None
            title = account.heading or account.title
            return UsagePage(title=title, meters=meters, brand=account.brand)

        page = PageSource(account.key, account.title, dwell, build, alias=account.alias)
        self._pages.append(page)
        return page

    def _add_user_page(
        self, key: str, title: str, data: Mapping[str, Any], memory: Memory
    ) -> set[str]:
        """Add a page made by the user. Return the sensors it holds."""
        dwell = max(2.0, float(data.get(CONF_DWELL) or self._page_seconds))
        kind = data.get(CONF_KIND)
        sensors = tuple(
            self._sensors[sensor_id]
            for sensor_id in data.get(CONF_SENSORS) or ()
            if sensor_id in self._sensors
        )[:MAX_PER_PAGE]
        if kind == KIND_USAGE:
            page = self._add_usage_page(
                account_from_config(key, title, data.get(CONF_METERS) or ()),
                memory,
                dwell,
            )
        elif kind == KIND_JOB:
            job = JobSource(self._hass, key, title, data, memory)
            self._jobs[key] = job
            page = PageSource(
                key,
                title,
                dwell,
                lambda now: job.page(now, self._readings(sensors, now)),
                sensors=sensors,
            )
            self._pages.append(page)
        elif kind == KIND_FLIGHTS:
            source = FlightSource(self._hass, key, title, data, memory)
            self._flights[key] = source
            page = PageSource(key, title, dwell, source.radar)
            self._pages.append(page)
        elif kind == KIND_RAIN:
            rain = RainSource(
                self._hass, self._entry, key, title, data, memory, self._wake
            )
            self._rain[key] = rain
            page = PageSource(key, title, dwell, rain.page)
            self._pages.append(page)
        elif kind == KIND_CLOCK:
            clock = ClockSource(self._hass, title, data)
            self._clocks[key] = clock
            page = PageSource(key, title, dwell, clock.page)
            self._pages.append(page)
        elif kind == KIND_WEATHER:
            outlook = OutlookSource(
                self._hass, self._entry, key, title, data, memory, self._wake
            )
            self._outlooks[key] = outlook
            page = PageSource(key, title, dwell, outlook.page)
            self._pages.append(page)
        elif kind == KIND_PHOTOS:
            photos = PhotoSource(
                self._hass,
                self._entry,
                key,
                title,
                data,
                dwell,
                memory,
                self._now,
                self._wake,
                self._photo_lock,
            )
            self._photos[key] = photos
            page = PageSource(key, title, dwell, photos.page)
            page.filler = data.get(CONF_PHOTOS_WHEN) == PHOTOS_WHEN_IDLE
            self._pages.append(page)
        else:
            if not sensors:
                return set()
            try:
                layout = Layout(data.get(CONF_LAYOUT, Layout.AUTO))
            except ValueError:
                layout = Layout.AUTO
            page = self._add_sensor_page(key, title, dwell, sensors, layout)
        page.show_entity = data.get(CONF_SHOW_ENTITY) or None
        page.show_states = frozenset(
            str(state).casefold() for state in data.get(CONF_SHOW_STATES) or ()
        )
        return {sensor.config.key for sensor in page.sensors}

    def _add_sensor_page(
        self,
        key: str,
        title: str,
        dwell: float,
        sensors: tuple[SensorSource, ...],
        layout: Layout,
    ) -> PageSource:
        page = PageSource(
            key,
            title,
            dwell,
            lambda now: SensorPage(title, self._readings(sensors, now), layout),
            sensors=sensors,
        )
        self._pages.append(page)
        return page

    def _add_automatic_pages(self, sensors: list[SensorSource]) -> None:
        """Give every sensor without a page a place, as version 1 did."""
        size = max(1, min(MAX_PER_PAGE, int(self.options[CONF_BARS_PER_PAGE])))
        for number, start in enumerate(range(0, len(sensors), size), 1):
            page = self._add_sensor_page(
                f"auto:{number}",
                "",
                self._page_seconds,
                tuple(sensors[start : start + size]),
                Layout.AUTO,
            )
            page.name = f"Sensors {number}"

    def _readings(
        self, sensors: Iterable[SensorSource], now: float
    ) -> tuple[Reading, ...]:
        return tuple(
            self._safely(sensor.config.label, self._reading, sensor, now)
            or Reading(sensor.config.key, sensor.config.label, available=False)
            for sensor in sensors
        )

    def _reading(self, sensor: SensorSource, now: float) -> Reading:
        history: tuple[float | None, ...] = ()
        if sensor.wants_history:
            history = self._history.get(
                sensor.config.entity_id, sensor.config.history_hours, now
            )
        return sensor.reading(now, history)

    def _safely[**P, T](
        self, name: str, work: Callable[P, T], *args: P.args, **kwargs: P.kwargs
    ) -> T | None:
        """Do some work for one sensor or page. A fault there stays there.

        It is logged once, because the same work is done again every few seconds.
        """
        try:
            return work(*args, **kwargs)
        except Exception:
            if name not in self._broken:
                self._broken.add(name)
                _LOGGER.exception("%s cannot be shown and is skipped", name)
            return None

    # Following the states

    def observe(self) -> None:
        """Take note of all current states: alerts, milestones, finished jobs."""
        now = self._now()
        for sensor in self._sensors.values():
            self._safely(sensor.config.label, sensor.observe, now)
            if sensor.is_critical(now) is False:
                self._announced.discard(sensor.config.key)
        for job in self._jobs.values():
            self._safely(job.title, job.observe, now)
        for source in self._flights.values():
            self._safely(source.title, source.observe, now)
        for rain in self._rain.values():
            self._safely(rain.title, rain.observe, now)
        for outlook in self._outlooks.values():
            self._safely(outlook.title, outlook.observe, now)
        for key, usage in self._usage.items():
            if (
                self._safely(usage.config.title, usage.observe)
                and self.options[CONF_HIGHLIGHTS]
            ):
                self._highlight(key, now)

    def _wants_alert(self, sensor: SensorSource, now: float) -> bool:
        """Return True for a critical sensor that did not take over yet."""
        return (
            bool(self.options[CONF_ALERT_PRIORITY])
            and sensor.config.key not in self._announced
            and sensor.is_critical(now) is True
        )

    def _bring_alerts_forward(self, now: float) -> None:
        """Give every page with a new alert one turn before the others.

        This looks at the present only, and only when the panel can show it. What
        came and went while the screen was off or away leaves nothing behind.
        """
        for page in self._pages:
            due = [
                sensor
                for sensor in page.sensors
                if self._wants_alert(sensor, now)
                and now >= self._quiet_until.get(sensor.config.key, now)
            ]
            waiting = next(
                (
                    front
                    for front in self._fronts
                    if front.reason is Reason.ALERT and front.key == page.key
                ),
                None,
            )
            if waiting is not None:
                if waiting.until is None or not due:
                    continue
                self._fronts.remove(waiting)
                due += [item for item in waiting.sensors if item not in due]
            if due:
                self._add_front(
                    Reason.ALERT,
                    page.key,
                    float(self.options[CONF_ALERT_SECONDS]),
                    partial(self._alert_page, page, tuple(due)),
                    tuple(due),
                )

    def _bring_aircraft_forward(self, now: float) -> None:
        """Show an aircraft while it is overhead, if nothing better is in front.

        Like alerts, this looks at the present only and nothing waits its turn:
        an aircraft that passed unseen is gone.
        """
        for page in self._pages:
            source = self._flights.get(page.key)
            if source is None or not self._condition_met(page):
                continue
            front = self._current_front(now)
            if front is not None and front.reason is not Reason.HIGHLIGHT:
                return
            if (found := self._safely(source.title, source.overhead, now)) is None:
                continue
            aircraft, until, content = found
            self._add_front(
                Reason.OVERHEAD,
                # Not the page's own key: the rotation goes on where it was.
                f"overhead:{page.key}",
                until - now,
                partial(_overhead_page, source, aircraft, content),
                expires=until,
                shown=partial(source.was_shown, aircraft),
            )

    def _alert_page(
        self, page: PageSource, sensors: tuple[SensorSource, ...], now: float
    ) -> Page:
        shown = page.build(now)
        if isinstance(shown, SensorPage):
            return replace(shown, highlight=True)
        if isinstance(shown, JobPage) and shown.readings:
            return shown
        return SensorPage("", self._readings(sensors, now), highlight=True)

    def _was_seen(self, front: Front, now: float) -> None:
        """Do not repeat it, and leave a sensor that flaps some rest."""
        if front.shown is not None:
            front.shown(now)
        rest = 60 * float(self.options[CONF_ALERT_COOLDOWN])
        for sensor in front.sensors:
            self._announced.add(sensor.config.key)
            self._quiet_until[sensor.config.key] = now + rest

    def _highlight(self, key: str, now: float) -> None:
        page = next(page for page in self._pages if page.key == key)

        def build(now: float) -> Page | None:
            shown = page.build(now)
            return (
                replace(shown, highlight=True)
                if isinstance(shown, UsagePage)
                else shown
            )

        self._add_front(Reason.HIGHLIGHT, key, page.dwell, build)

    def _add_front(
        self,
        reason: Reason,
        key: str,
        seconds: float,
        build: Callable[[float], Page | None],
        sensors: tuple[SensorSource, ...] = (),
        *,
        expires: float | None = None,
        shown: Callable[[float], None] | None = None,
    ) -> None:
        self._events += 1
        self._fronts.append(
            Front(
                reason=reason,
                key=key,
                event=f"{reason}:{self._events}",
                seconds=seconds,
                created=self._now(),
                build=build,
                sensors=sensors,
                expires=expires,
                shown=shown,
            )
        )

    def unit_problems(self) -> dict[str, tuple[str, str]]:
        """Return the sensors whose levels are in a unit they no longer use."""
        found = {
            key: self._safely(sensor.config.label, sensor.unit_problem)
            for key, sensor in self._sensors.items()
        }
        return {key: units for key, units in found.items() if units is not None}

    def missing_albums(self) -> set[str]:
        """Return the photo pages whose album cannot be found."""
        return {key for key, source in self._photos.items() if source.missing}

    def on_missing_album(self, listener: Callable[[], None]) -> None:
        """Call the listener when an album goes missing or is back."""
        for source in self._photos.values():
            source.missing_changed = listener

    def describe_photos(self) -> list[dict[str, Any]]:
        """Return numbers about the photo pages for diagnostics."""
        return [source.describe() for source in self._photos.values()]

    def describe(self) -> list[dict[str, Any]]:
        """Return the pages for diagnostics."""
        now = self._now()
        result = []
        for page in self._pages:
            content = self._safely(page.name, page.build, now)
            result.append(
                {
                    "key": page.key,
                    "kind": type(content).__name__ if content else None,
                    "condition_met": self._condition_met(page),
                    "worth_showing": content is not None
                    and self._is_worth(page, content),
                    "severity": int(_worst(content)) if content else None,
                    "dwell": page.dwell,
                }
            )
        return result

    # Requests

    @property
    def page_names(self) -> list[str]:
        """Return the names `show_page` understands."""
        return [page.name for page in self._pages]

    def show_message(self, page: MessagePage, seconds: float) -> None:
        """Show a message. A newer message replaces an older one."""
        self._fronts = [f for f in self._fronts if f.reason is not Reason.MESSAGE]
        self._add_front(
            Reason.MESSAGE, f"message:{self._events + 1}", seconds, lambda _now: page
        )

    def show_page(self, name: str, seconds: float | None) -> bool:
        """Show a page now, also when it is hidden. False if it has no content."""
        page = next(page for page in self._pages if page.is_called(name))
        if self._safely(page.name, page.build, self._now()) is None:
            return False
        self._fronts = [f for f in self._fronts if f.reason is not Reason.REQUEST]
        self._add_front(Reason.REQUEST, page.key, seconds or page.dwell, page.build)
        return True

    def has_page(self, name: str) -> bool:
        """Return True if a page has this name."""
        return any(page.is_called(name) for page in self._pages)

    # Scene source for the controller

    def scene(self, now: float) -> Scene:
        """Return what is worth showing."""
        self.observe()
        self._bring_alerts_forward(now)
        self._bring_aircraft_forward(now)
        built = [
            (page, content)
            for page in self._pages
            if self._condition_met(page)
            and (content := self._safely(page.name, page.build, now)) is not None
        ]
        worth = [
            (page, content)
            for page, content in built
            if not page.filler and self._is_worth(page, content)
        ] or [(page, content) for page, content in built if page.filler]
        if not worth and not self.options[CONF_CLOUD_WHEN_IDLE]:
            worth = built
        slots = tuple(
            self._slot(page.key, content, page.dwell, index, len(worth))
            for index, (page, content) in enumerate(worth)
        )
        front = self._front_slot(now, slots)
        staying = front or (slots[0] if len(slots) == 1 else None)
        for key, source in self._photos.items():
            source.stays = staying is not None and staying.key == key
        return Scene(slots, front, self._next_change(now, bool(slots or front)))

    def page_shown(self, key: str, now: float) -> None:
        """Tell the photo pages which page is on the panel."""
        for own, source in self._photos.items():
            self._safely(source.title, source.page_shown, own == key, now)

    def front_shown(self, key: str, now: float) -> None:
        """Start the time of the front page."""
        front = self._current_front(now)
        if front is not None and front.key == key and front.until is None:
            front.until = now + front.seconds
            self._was_seen(front, now)

    def dismiss_front(self) -> None:
        """Drop the front page. With only photos to show, take the next one."""
        now = self._now()
        for source in self._photos.values():
            self._safely(source.title, source.hurry)
        front = self._current_front(now)
        if front is not None:
            self._fronts.remove(front)
            self._was_seen(front, now)

    def _current_front(self, now: float) -> Front | None:
        self._fronts = [front for front in self._fronts if not front.is_over(now)]
        # The newest goes first, and what it covered comes back if it has time
        # left. A highlight or an aircraft never covers what was asked for.
        return max(
            reversed(self._fronts),
            key=lambda front: RANK.get(front.reason, len(RANK)),
            default=None,
        )

    def _front_slot(self, now: float, slots: tuple[Slot, ...]) -> Slot | None:
        while (front := self._current_front(now)) is not None:
            content = self._safely(front.key, front.build, now)
            if content is None:
                self._fronts.remove(front)
                continue
            index = next(
                (index for index, slot in enumerate(slots) if slot.key == front.key), 0
            )
            return self._slot(
                front.key, content, front.seconds, index, len(slots), front.event
            )
        return None

    def _slot(
        self,
        key: str,
        content: Page,
        dwell: float,
        index: int,
        count: int,
        event: str = "",
    ) -> Slot:
        options = self.options
        clock = ""
        if options[CONF_SHOW_CLOCK]:
            local = dt_util.now()
            clock = f"{local.hour}:{local.minute:02d}"
        return Slot(
            key=key,
            page=content,
            style=Style(
                theme=str(options[CONF_THEME]),
                show_remaining=bool(options[CONF_INVERT]),
                clock=clock,
                animate=bool(event) or bool(options[CONF_DANCE]),
                page_index=index,
                page_count=max(1, count),
                show_dots=bool(options[CONF_PAGE_DOTS]),
            ),
            dwell=dwell,
            event=event,
            # Each minute is a rise, so the time changes at once.
            urgency=self._clocks[key].minutes
            if key in self._clocks
            else int(_worst(content)),
        )

    def _condition_met(self, page: PageSource) -> bool:
        if page.show_entity is None:
            return True
        state = usable(self._hass.states.get(page.show_entity))
        return state is not None and state.state.casefold() in page.show_states

    def _is_worth(self, page: PageSource, content: Page) -> bool:
        if isinstance(content, UsagePage):
            if self.options[CONF_CLOUD_WHEN_IDLE]:
                return self._usage[page.key].in_use()
            return has_data(content.meters)
        if isinstance(content, SensorPage):
            return any(reading.available for reading in content.readings)
        if isinstance(content, RadarPage):
            return bool(content.flights)
        if isinstance(content, RainPage):
            return content.kind is not None
        return True

    def _next_change(self, now: float, showing: bool) -> float | None:
        """Return when the scene changes without a new state."""
        times: list[float | None] = [
            sensor.judge.next_change(now) for sensor in self._sensors.values()
        ]
        times += [
            self._safely(job.title, job.next_change, now) for job in self._jobs.values()
        ]
        times += [
            self._safely(source.title, source.next_change, now)
            for source in self._flights.values()
        ]
        times += [
            self._safely(photos.title, photos.next_change, now)
            for photos in self._photos.values()
        ]
        times += [
            self._safely(rain.title, rain.next_change, now)
            for rain in self._rain.values()
        ]
        times += [
            self._safely(clock.title, clock.next_change, now)
            for clock in self._clocks.values()
        ]
        times += [
            self._safely(outlook.title, outlook.next_change, now)
            for outlook in self._outlooks.values()
        ]
        times += [
            quiet
            for key, quiet in self._quiet_until.items()
            if quiet > now
            and (sensor := self._sensors.get(key)) is not None
            and self._wants_alert(sensor, now)
        ]
        for front in self._fronts:
            times.append(front.until)
            if front.until is not None:
                # An alert that has cleared may leave from here on.
                soonest = front.until - front.seconds + SHORTEST_FRONT
                times.append(soonest if soonest > now else None)
        if showing:
            # Clocks and countdowns are drawn in whole minutes.
            wall = dt_util.utcnow()
            times.append(now + 60 - wall.second - wall.microsecond / 1e6 + 0.05)
        return min((time for time in times if time is not None), default=None)


def automatic_accounts(
    hass: HomeAssistant, options: Mapping[str, Any]
) -> tuple[AccountConfig, ...]:
    """Return the usage accounts to show without any setup."""
    accounts: tuple[AccountConfig, ...] = ()
    if options.get(CONF_CLAUDE_ENABLED, True):
        accounts += find_accounts(hass, CLAUDE_DOMAIN)
    if options.get(CONF_CODEX_ENABLED, True):
        accounts += find_accounts(hass, CODEX_DOMAIN)
    return combined(accounts) if options.get(CONF_COMBINE_USAGE) else accounts


def _worst(content: Page) -> Severity:
    if isinstance(content, UsagePage):
        return max((meter.severity for meter in content.meters), default=Severity.OK)
    if isinstance(content, SensorPage):
        return max((item.severity for item in content.readings), default=Severity.OK)
    if isinstance(content, JobPage):
        return max(
            (content.severity, *(item.severity for item in content.readings)),
            default=Severity.OK,
        )
    if isinstance(
        content,
        RadarPage | OverheadPage | RainPage | PhotoPage | ClockPage | WeatherPage,
    ):
        return Severity.OK
    return content.severity


def _overhead_page(
    source: FlightSource, aircraft: str, before: OverheadPage, _now: float
) -> OverheadPage:
    return source.overhead_page(aircraft, before)
