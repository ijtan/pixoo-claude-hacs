"""Decides which pages are worth showing. Draws nothing and sends nothing."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .alarms import Alarms, Message, Takeover
from .clock import ClockSource
from .conditions import PageCondition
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
    CONF_ONLY_IF,
    CONF_PAGE_DOTS,
    CONF_PAGE_SECONDS,
    CONF_SENSORS,
    CONF_SHOW_CLOCK,
    CONF_SHOW_ENTITY,
    CONF_SHOW_STATES,
    CONF_THEME,
    DEFAULT_OPTIONS,
    KIND_CLOCK,
    KIND_FLIGHTS,
    KIND_JOB,
    KIND_MOON,
    KIND_PHOTOS,
    KIND_RAIN,
    KIND_RAIN_MAP,
    KIND_USAGE,
    KIND_WEATHER,
    MAX_PER_PAGE,
    SUBENTRY_PAGE,
    SUBENTRY_SENSOR,
)
from .flights import FlightSource
from .history import HistoryCache
from .jobs import JobBook, JobSource, LitTime
from .line import Item, Level, Line, Reason
from .models import PixooConfigEntry, Scene, Slot
from .moon import MoonSource
from .outlook import OutlookSource
from .photos import PhotoSource
from .pixelkit.model import (
    ClockPage,
    JobPage,
    Layout,
    MessagePage,
    MoonPage,
    OverheadPage,
    Page,
    PhotoPage,
    RadarPage,
    RainMapPage,
    RainPage,
    Reading,
    SensorPage,
    Severity,
    Style,
    UsagePage,
    WeatherPage,
)
from .rain import QUIET_AFTER_NEWS, RainSource
from .rainmap import RainMapSource
from .rotation import (
    Often,
    Rotation,
    Turn,
    stored_choice,
    stored_minutes,
    taking_part,
)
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

AMBER_REST = 600.0
"""Seconds until a page may come in front again because a value turned amber."""


@dataclass(slots=True)
class PageSource:
    """One page: how to build it and when it is shown."""

    key: str
    name: str
    dwell: float
    build: Callable[[float], Page | None]
    often: Often = Often.ROUND
    minutes: float = 0.0
    condition: PageCondition | None = None
    show_entity: str | None = None
    """This and the next are the condition of a page saved before 2.3.0."""
    show_states: frozenset[str] = frozenset()
    sensors: tuple[SensorSource, ...] = ()
    alias: str = ""

    def is_called(self, name: str) -> bool:
        """Return True if this is a name for the page."""
        names = (self.name, self.key, self.alias)
        return name.strip().casefold() in [known.casefold() for known in names if known]


@dataclass(slots=True)
class SensorNews:
    """What was told about the sensors of a panel."""

    severity: dict[str, Severity] = field(default_factory=dict)
    amber_rest_until: dict[str, float] = field(default_factory=dict)
    """For each page."""


@dataclass(slots=True)
class RainTold:
    """When each kind of page last came in front for rain.

    The rain page and the rain map see the same rain, one in the forecast and one on
    the radar. Only the first of them comes in front.
    """

    by: dict[Reason, float] = field(default_factory=dict)

    def is_new(self, reason: Reason, now: float) -> bool:
        """Return False when the other kind of page told of this rain already."""
        return not any(
            other is not reason and now - at < QUIET_AFTER_NEWS
            for other, at in self.by.items()
        )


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
        self._news: SensorNews = memory.keep("sensor news", None, SensorNews)
        self._rotation: Rotation = memory.keep("rotation", None, Rotation)
        self._rotation.covered(now())
        self._line = Line()
        self._alarms: Alarms = memory.keep("alarms", None, Alarms)
        self._messages = 0
        self._lit: LitTime = memory.keep("lit", None, LitTime)
        self._dark_since: float | None = None
        self._book: JobBook = memory.keep("jobs", None, JobBook)
        self._book.jobs.clear()
        self._book.moons.clear()
        self._problem_changed: Callable[[], None] = lambda: None
        self._broken: set[str] = set()
        self._on_panel: Slot | None = None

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
        self._rain_maps: dict[str, RainMapSource] = {}
        self._rain_told: RainTold = memory.keep("rain told", None, RainTold)
        self._radars_away: frozenset[str] = frozenset()
        self._clocks: dict[str, ClockSource] = {}
        self._outlooks: dict[str, OutlookSource] = {}
        self._moons: dict[str, MoonSource] = {}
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

        alerts = bool(options[CONF_ALERT_PRIORITY])
        self._alarms.configure(
            {
                page.key: [sensor.config.key for sensor in page.sensors]
                for page in self._pages
                if page.sensors and alerts
            },
            float(options[CONF_ALERT_SECONDS]),
            60 * float(options[CONF_ALERT_COOLDOWN]),
        )
        # A page that was deleted while Home Assistant was off does not come back.
        self._book.saved.clear()

    @property
    def entity_ids(self) -> frozenset[str]:
        """Return every entity that is read. Conditions also follow their own."""
        found: set[str | None] = {
            sensor.config.entity_id for sensor in self._sensors.values()
        }
        for usage in self._usage.values():
            found |= usage.config.entity_ids()
        for job in self._jobs.values():
            found |= job.entity_ids()
        found |= {source.entity_id for source in self._flights.values()}
        found |= {rain.entity_id for rain in self._rain.values()}
        found |= {clock.entity_id for clock in self._clocks.values()}
        for outlook in self._outlooks.values():
            found |= outlook.entity_ids()
        for page in self._pages:
            found.add(page.show_entity)
            if page.condition is not None:
                found |= page.condition.entity_ids
        return frozenset(entity_id for entity_id in found if entity_id)

    @property
    def condition_entities(self) -> frozenset[str]:
        """Return what the conditions of all pages look at."""
        return frozenset(
            entity_id
            for page in self._pages
            if page.condition is not None
            for entity_id in page.condition.entity_ids
        )

    async def async_start(self) -> None:
        """Begin to follow the conditions of the pages, and lightning."""
        for source in self._rain_maps.values():
            source.start()
        for page in self._pages:
            if page.condition is not None:
                await page.condition.async_start()
        self._wake()

    def stop(self) -> None:
        """Let go of the conditions, and stop the time of finished jobs."""
        now = self._now()
        self._lit.stop(now)
        self._alarms.hidden(now)
        for source in self._rain_maps.values():
            source.stop()
        for page in self._pages:
            if page.condition is not None:
                page.condition.stop()

    def _condition_changed(self) -> None:
        self._problem_changed()
        self._wake()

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
            job = JobSource(
                self._hass,
                key,
                title,
                data,
                memory,
                self._now(),
                self._lit,
                self._book,
            )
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
        elif kind == KIND_RAIN_MAP:
            rain_map = RainMapSource(
                self._hass, self._entry, key, title, data, memory, self._now, self._wake
            )
            self._rain_maps[key] = rain_map
            page = PageSource(key, title, dwell, rain_map.page)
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
        elif kind == KIND_MOON:
            moon = MoonSource(
                self._hass,
                key,
                title,
                data,
                memory,
                lambda: self._book.saved.pop(key, None),
            )
            self._moons[key] = moon
            self._book.moons[key] = moon.seen.what
            page = PageSource(key, title, dwell, moon.page)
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
            self._pages.append(page)
        else:
            if not sensors:
                return set()
            try:
                layout = Layout(data.get(CONF_LAYOUT, Layout.AUTO))
            except ValueError:
                layout = Layout.AUTO
            page = self._add_sensor_page(key, title, dwell, sensors, layout)
        page.often = stored_choice(data)
        page.minutes = stored_minutes(data)
        if conditions := data.get(CONF_ONLY_IF):
            page.condition = PageCondition(
                self._hass, conditions, self._condition_changed
            )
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
        """Take note of all current states, and of what happened."""
        now = self._now()
        for page in self._pages:
            if page.condition is not None:
                page.condition.look()
        for sensor in self._sensors.values():
            self._safely(sensor.config.label, sensor.observe, now)
        self._follow_sensors(now)
        for job in self._jobs.values():
            self._safely(job.title, job.observe, now)
        for source in self._flights.values():
            self._safely(source.title, source.observe, now)
        for outlook in self._outlooks.values():
            self._safely(outlook.title, outlook.observe, now)
        for page in self._pages:
            if (rain := self._rain.get(page.key)) is not None:
                self._safely(rain.title, rain.observe, now)
                if self._safely(rain.title, rain.is_news, now):
                    self._bring_rain_forward(page, Reason.RAIN, now)
            if (rain_map := self._rain_maps.get(page.key)) is not None:
                if self._dark_since is None:
                    # Nobody is asked on the internet for a panel that is off.
                    self._safely(rain_map.title, rain_map.observe, now)
                if self._safely(rain_map.title, rain_map.is_news, now):
                    self._bring_rain_forward(
                        page, Reason.RAIN_NEAR, now, rain_map.is_near
                    )
            if (
                (usage := self._usage.get(page.key)) is not None
                and self._safely(usage.config.title, usage.observe)
                and self.options[CONF_HIGHLIGHTS]
            ):
                self._bring_forward(
                    page, Reason.USAGE, partial(self._lit_up, page), now
                )

        away = frozenset(self.radars_away())
        if away != self._radars_away:
            self._radars_away = away
            self._problem_changed()

    def _follow_sensors(self, now: float) -> None:
        """Take note of values that turned amber or red, or are good again."""
        news = self._news
        turned = {
            key
            for key, sensor in self._sensors.items()
            if self._safely(sensor.config.label, self._turned_amber, sensor, now)
        }
        if not turned or not self.options[CONF_ALERT_PRIORITY]:
            return
        for page in self._pages:
            mine = [item for item in page.sensors if item.config.key in turned]
            if mine and now >= news.amber_rest_until.get(page.key, now):
                news.amber_rest_until[page.key] = now + AMBER_REST
                self._bring_forward(
                    page,
                    Reason.AMBER,
                    partial(self._lit_up, page),
                    now,
                    is_true=partial(_is_amber, mine),
                )

    def _turned_amber(self, sensor: SensorSource, now: float) -> bool:
        """Follow one sensor. Return True when it was good and is amber now."""
        key, critical = sensor.config.key, sensor.is_critical(now)
        if (value := self._alarms.values.get(key)) is not None:
            value.observe(critical, now)
        if critical is None:
            return False
        before = self._news.severity.get(key)
        severity = self._news.severity[key] = sensor.judge.severity(now)
        return before is Severity.OK and severity is Severity.WARN

    def _bring_forward(
        self,
        page: PageSource,
        reason: Reason,
        build: Callable[[float], Page | None],
        now: float,
        **more: Any,
    ) -> None:
        """Let a page come in front once, because something happened on it."""
        self._line.add(
            Item(
                Level.EVENT,
                reason,
                f"{reason}:{page.key}",
                page.key,
                page.dwell,
                build,
                now,
                allowed=lambda _now: self._is_open(page),
                **more,
            )
        )

    def _bring_rain_forward(
        self,
        page: PageSource,
        reason: Reason,
        now: float,
        is_near: Callable[[float], bool | None] | None = None,
    ) -> None:
        """Tell of rain, unless the other kind of page did or it went away."""

        def is_true(now: float) -> bool | None:
            if not self._rain_told.is_new(reason, now):
                return False
            return is_near(now) if is_near else True

        def shown(now: float) -> None:
            self._rain_told.by[reason] = now

        self._bring_forward(
            page,
            reason,
            page.build,
            now,
            is_true=is_true,
            on_shown=shown,
        )

    def _is_red(self, page: PageSource) -> bool:
        """Return whether the page has a critical value that nobody closed."""
        values = self._alarms.values
        return any(
            (value := values.get(sensor.config.key)) is not None
            and value.is_red
            and value.known
            for sensor in page.sensors
        )

    def _is_critical(self, sensor: SensorSource, now: float) -> bool:
        return self._safely(sensor.config.label, sensor.is_critical, now) is True

    def _bring_jobs_forward(self, now: float) -> None:
        """Show once how a job ended. This waits for a panel that is off."""
        there = {item.source for item in self._line.of(Level.EVENT)}
        for page in self._pages:
            job = self._jobs.get(page.key)
            if (
                job is not None
                and f"{Reason.FINISHED}:{page.key}" not in there
                and self._is_open(page)
                and job.is_news(now)
            ):
                self._bring_forward(
                    page,
                    Reason.FINISHED,
                    page.build,
                    now,
                    is_true=job.has_ended,
                    on_shown=job.end_shown,
                    waits=True,
                )

    def _bring_moons_forward(self, now: float) -> None:
        """Show the moon once an evening, and an eclipse when it starts and peaks."""
        there = {item.source for item in self._line.of(Level.EVENT)}
        for page in self._pages:
            moon = self._moons.get(page.key)
            if moon is None or not self._is_open(page):
                continue
            if (what := self._safely(moon.title, moon.news)) is None:
                continue
            reason = Reason.MOON if what.endswith("evening") else Reason.ECLIPSE
            if f"{reason}:{page.key}" not in there:
                self._bring_forward(
                    page,
                    reason,
                    page.build,
                    now,
                    is_true=partial(_is_still, moon, what),
                    on_shown=partial(self._moon_shown, page.key, what),
                    waits=True,
                )

    def _moon_shown(self, key: str, what: str, now: float) -> None:
        """Remember it, also over a restart of Home Assistant."""
        self._moons[key].was_shown(what)
        self._book.moons[key] = self._moons[key].seen.what
        self._book.keep(now, self._lit.at(now))

    def _bring_aircraft_forward(self, now: float) -> None:
        """Show an aircraft that comes, and while it is overhead.

        Only if nothing else is in front. An aircraft that was covered comes back if
        it is still overhead then. The radar does not: it is only an announcement.
        """
        flying = next(iter(self._line.of(Level.AIRCRAFT)), None)
        if self._alarms.front is not None or self._line.is_busy(now):
            if flying is not None and flying.reason is Reason.RADAR:
                self._line.remove(flying, now)
            return
        if flying is not None and flying.reason is Reason.OVERHEAD:
            return
        for page in self._pages:
            source = self._flights.get(page.key)
            if source is None or not self._is_open(page):
                continue
            if found := self._safely(source.title, source.overhead, now):
                self._show_overhead(page, source, *found, now)
                return
            if flying is None and (
                coming := self._safely(source.title, source.coming, now)
            ):
                self._show_coming(page, source, coming, now)
                return

    def _show_overhead(
        self,
        page: PageSource,
        source: FlightSource,
        aircraft: str,
        until: float,
        content: OverheadPage,
        now: float,
    ) -> None:
        """Show the aircraft overhead. It takes the place of the radar."""
        self._line.add(
            Item(
                Level.AIRCRAFT,
                Reason.OVERHEAD,
                Level.AIRCRAFT.name,
                page.key,
                until - now,
                partial(_overhead_page, source, aircraft, content),
                now,
                allowed=lambda _now: self._is_open(page),
                on_shown=partial(source.was_shown, aircraft),
                until=until,
                aircraft=aircraft,
            )
        )

    def _show_coming(
        self, page: PageSource, source: FlightSource, aircraft: str, now: float
    ) -> None:
        """Show the radar until the aircraft is overhead, or turns away."""

        def still_comes(now: float) -> bool:
            return self._is_open(page) and bool(
                self._safely(source.title, source.still_comes, aircraft, now)
            )

        self._line.add(
            Item(
                Level.AIRCRAFT,
                Reason.RADAR,
                Level.AIRCRAFT.name,
                page.key,
                float("inf"),
                partial(
                    source.radar, aircraft=aircraft, zoom=source.zoom(aircraft, now)
                ),
                now,
                allowed=still_comes,
                on_shown=source.radar_shown,
                aircraft=aircraft,
            )
        )

    def _alert_page(self, page: PageSource, now: float) -> Page:
        """Return the whole page, or the critical values if there is none."""
        shown = self._safely(page.name, page.build, now)
        if isinstance(shown, SensorPage):
            return replace(shown, highlight=True)
        if isinstance(shown, JobPage) and shown.readings:
            return shown
        red = [sensor for sensor in page.sensors if self._is_critical(sensor, now)]
        return SensorPage("", self._readings(red or page.sensors, now), highlight=True)

    def _lit_up(self, page: PageSource, now: float) -> Page | None:
        """Return a page with the look of something that just happened."""
        shown = page.build(now)
        if isinstance(shown, UsagePage | SensorPage):
            return replace(shown, highlight=True)
        return shown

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

    def radars_away(self) -> set[str]:
        """Return the rain maps whose radar did not answer for a day."""
        now = self._now()
        return {
            key for key, source in self._rain_maps.items() if source.reader.is_gone(now)
        }

    def condition_problems(self) -> dict[str, tuple[list[str], str]]:
        """Return the pages whose condition cannot be used.

        With the entities that do not exist, or else with what is wrong.
        """
        return {
            page.key: (page.condition.missing, page.condition.problem)
            for page in self._pages
            if page.condition is not None and page.condition.problem
        }

    def on_problem(self, listener: Callable[[], None]) -> None:
        """Call the listener when an album or a condition breaks, or works again."""
        self._problem_changed = listener
        for source in self._photos.values():
            source.missing_changed = listener

    def describe_photos(self) -> list[dict[str, Any]]:
        """Return numbers about the photo pages for diagnostics."""
        return [source.describe() for source in self._photos.values()]

    def describe_radars(self) -> list[dict[str, Any]]:
        """Return how the radars of the rain maps do, for diagnostics."""
        return [source.reader.describe() for source in self._rain_maps.values()]

    def describe_moons(self) -> list[dict[str, Any] | None]:
        """Return what there is to see on the moon pages for diagnostics."""
        return [
            self._safely(source.title, source.describe)
            for source in self._moons.values()
        ]

    def describe(self) -> list[dict[str, Any]]:
        """Return the pages for diagnostics, and why each is shown or not."""
        now = self._now()
        result = []
        for page in self._pages:
            content = self._safely(page.name, page.build, now)
            result.append(
                {
                    "key": page.key,
                    "kind": type(content).__name__ if content else None,
                    "why": self._why(page, content),
                    "how_often": str(page.often),
                    "minutes": page.minutes if page.often is Often.MINUTES else None,
                    "condition_met": self._is_open(page),
                    "worth_showing": content is not None
                    and self._is_worth(page, content),
                    "severity": int(_worst(content)) if content else None,
                    "dwell": page.dwell,
                }
            )
        return result

    def _why(self, page: PageSource, content: Page | None) -> str:
        """Return in words why a page is shown or not."""
        now = self._now()
        if self._on_panel is not None and self._on_panel.key == page.key:
            return f"shown: {self._on_panel.reason}"
        if content is None and page.name in self._broken:
            return "hidden: a fault, see the log"
        if not self._is_open(page) and not self._is_red(page):
            broken = page.condition is not None and page.condition.problem
            return f"hidden: the condition {'has a fault' if broken else 'is not met'}"
        if content is None or not self._is_worth(page, content):
            return "hidden: nothing to show"
        if (often := self._often(page, now)) is Often.EVENTS:
            return "waits: only shown when something happens"
        if often is Often.IDLE:
            return "waits: only shown when no other page has something to show"
        if often is Often.MINUTES:
            return "waits: shown every some minutes"
        return "waits: has its turns"

    # Requests

    @property
    def page_names(self) -> list[str]:
        """Return the names `show_page` understands."""
        return [page.name for page in self._pages]

    def show_message(self, page: MessagePage, seconds: float) -> None:
        """Show a message once. One with the same title takes the older one's place."""
        now = self._now()
        self._line.tidy(now)
        source = f"{Reason.MESSAGE}:{page.title.strip().casefold()}"
        if page.severity is Severity.CRITICAL:
            self._line.drop(source, now)
            self._alarms.message(page, seconds, now)
            return
        self._messages += 1
        self._line.add(
            Item(
                Level.EVENT,
                Reason.MESSAGE,
                source,
                f"{Reason.MESSAGE}:{self._messages}",
                seconds,
                lambda _now: page,
                now,
            )
        )

    def show_page(self, name: str, seconds: float | None) -> bool:
        """Show a page instead of the rotation, also when it is hidden.

        False if it has no content.
        """
        page = next(page for page in self._pages if page.is_called(name))
        now = self._now()
        if self._safely(page.name, page.build, now) is None:
            return False
        self._line.add(
            Item(
                Level.ASKED,
                Reason.SHOW_PAGE,
                Reason.SHOW_PAGE,
                page.key,
                seconds or page.dwell,
                page.build,
                now,
            )
        )
        return True

    def has_page(self, name: str) -> bool:
        """Return True if a page has this name."""
        return any(page.is_called(name) for page in self._pages)

    # What the controller asks and tells

    def scene(self, now: float) -> Scene:
        """Return what should be on the panel."""
        self.observe()
        self._line.tidy(now, self._dark_since)
        alarm = self._alarms.first(now)
        self._bring_jobs_forward(now)
        self._bring_moons_forward(now)
        self._bring_aircraft_forward(now)
        contents = {
            page.key: content
            for page in self._pages
            if (self._is_open(page) or self._is_red(page))
            and (content := self._safely(page.name, page.build, now)) is not None
            and self._is_worth(page, content)
        }
        turns = [
            Turn(page.key, place, page.dwell, self._often(page, now), page.minutes)
            for place, page in enumerate(self._pages)
            if page.key in contents
        ]
        order = [turn.key for turn in taking_part(turns)]
        slot = (
            self._front_slot(now, order)
            if alarm is None
            else self._alarm_slot(alarm, order, now)
        )
        stays = slot.key if slot is not None else self._rotation.stays(turns, now)
        for key, source in self._photos.items():
            source.stays = stays == key
        ends = None
        if slot is None and (turn := self._rotation.choose(turns, now)) is not None:
            page = next(page for page in self._pages if page.key == turn.key)
            slot = self._slot(
                page.key, page.name, contents[page.key], order, _REASONS[turn.often]
            )
            ends = self._rotation.turn_ends(turns)
        if slot is None:
            # The panel is there, also when there is nothing to draw.
            self._on_panel = self._dark_since = None
            self._lit.start(now)
            self._alarms.shown("", now)
        return Scene(slot, self._next_change(now, ends, slot))

    def _often(self, page: PageSource, now: float) -> Often:
        """Return how often a page takes its turn.

        A job that just ended has normal turns, and so has an eclipse.
        """
        job, moon = self._jobs.get(page.key), self._moons.get(page.key)
        if (job is not None and job.has_ended(now)) or (
            moon is not None and self._safely(moon.title, moon.eclipse_now) is not None
        ):
            return Often.ROUND
        return page.often

    def shown(self, slot: Slot, now: float) -> None:
        """Take note of what is on the panel, and start its time."""
        self._on_panel = slot
        self._dark_since = None
        self._lit.start(now)
        self._alarms.shown(slot.event, now)
        alarm = (
            self._alarms.front is not None and self._alarms.front.event == slot.event
        )
        item = self._line.shown(slot.event, now, alarm=alarm)
        if slot.event:
            self._rotation.covered(now)
            if any(page.key == slot.key for page in self._pages):
                self._rotation.seen(slot.key, now)
        else:
            self._rotation.shown(now)
        if item is not None and item.on_shown is not None:
            item.on_shown(now)
        for own, source in self._photos.items():
            self._safely(source.title, source.page_shown, own == slot.key, now)

    def went_dark(self, now: float) -> None:
        """Stop all times, because nobody sees the panel."""
        self._on_panel = None
        self._lit.stop(now)
        self._rotation.covered(now)
        self._line.shown("", now)
        self._alarms.hidden(now)
        if self._dark_since is None:
            self._dark_since = now

    def next_page(self, now: float) -> None:
        """Close what is in front. With nothing there, go to the next page."""
        if self._alarms.close(now):
            return
        item = self._line.on_panel
        if item is None:
            for source in self._photos.values():
                self._safely(source.title, source.hurry)
            self._rotation.skip()
            return
        self._line.remove(item, now)
        if item.level is Level.AIRCRAFT:
            self._flights[item.key].gave_way(item.aircraft, now)

    def _alarm_slot(self, alarm: Takeover, order: Sequence[str], now: float) -> Slot:
        if isinstance(alarm.what, Message):
            key, name, reason = alarm.event, "Message", Reason.MESSAGE
            content: Page = alarm.what.content
        else:
            page = next(page for page in self._pages if page.key == alarm.what)
            key, name, reason = page.key, page.name, Reason.CRITICAL
            content = self._alert_page(page, now)
        return self._slot(key, name, content, order, reason, event=alarm.event)

    def _front_slot(self, now: float, order: Sequence[str]) -> Slot | None:
        while (item := self._line.first(now)) is not None:
            page = next((page for page in self._pages if page.key == item.key), None)
            name = page.name if page else "Message"
            content = self._safely(name, item.build, now)
            if content is None:
                self._line.remove(item, now)
                continue
            return self._slot(
                item.key, name, content, order, item.reason, event=item.event
            )
        return None

    def _slot(
        self,
        key: str,
        name: str,
        content: Page,
        order: Sequence[str],
        reason: Reason,
        *,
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
                page_index=order.index(key) if key in order else 0,
                page_count=max(1, len(order)),
                show_dots=bool(options[CONF_PAGE_DOTS]),
            ),
            event=event,
            # Each minute is a rise, so the time changes at once.
            urgency=self._clocks[key].minutes
            if key in self._clocks
            else int(_worst(content)),
            name=name,
            reason=str(reason),
        )

    def _is_open(self, page: PageSource) -> bool:
        """Return whether the condition of the page is met."""
        if page.condition is not None:
            return page.condition.met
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
        if isinstance(content, RainMapPage):
            return content.distance is not None or bool(content.strikes)
        return True

    def _next_change(
        self, now: float, turn_ends: float | None, slot: Slot | None
    ) -> float | None:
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
            self._safely(source.title, source.next_change, now)
            for source in self._rain_maps.values()
        ]
        times += [
            self._safely(outlook.title, outlook.next_change, now)
            for outlook in self._outlooks.values()
        ]
        times += [turn_ends, self._line.next_change(now), self._alarms.next_change(now)]
        if slot is not None and (clock := self._clocks.get(slot.key)) is not None:
            # The minute may have ended while the page was made.
            ends = self._safely(clock.title, clock.next_change, now)
            times.append(None if ends is None else max(ends, now + 0.05))
        if slot is not None:
            # Countdowns are drawn in whole minutes.
            wall = dt_util.utcnow()
            times.append(now + 60 - wall.second - wall.microsecond / 1e6 + 0.05)
        return min(
            (time for time in times if time is not None and time > now), default=None
        )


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
        RadarPage
        | OverheadPage
        | RainPage
        | RainMapPage
        | PhotoPage
        | ClockPage
        | WeatherPage
        | MoonPage,
    ):
        return Severity.OK
    return content.severity


_REASONS = {
    Often.MAIN: Reason.MAIN,
    Often.ROUND: Reason.TURN,
    Often.MINUTES: Reason.MINUTES,
    Often.IDLE: Reason.IDLE,
}


def _is_amber(sensors: Iterable[SensorSource], now: float) -> bool:
    return any(sensor.judge.severity(now) >= Severity.WARN for sensor in sensors)


def _is_still(moon: MoonSource, what: str, _now: float) -> bool:
    return moon.worth_a_look() == what


def _overhead_page(
    source: FlightSource, aircraft: str, before: OverheadPage, _now: float
) -> OverheadPage:
    return source.overhead_page(aircraft, before)
