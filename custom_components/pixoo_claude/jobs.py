"""Jobs with an end: a print, a wash, a dishwasher run."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Self

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ACTIVE_STATES,
    CONF_DETAIL_ENTITY,
    CONF_DONE_MINUTES,
    CONF_FINISH_ENTITY,
    CONF_ICON,
    CONF_PROGRESS_ENTITY,
    CONF_REMAINING_ENTITY,
    CONF_STATE_ENTITY,
    DEFAULT_DONE_MINUTES,
)
from .pixelkit.model import JobPage, Reading, Severity
from .sources import (
    Memory,
    duration,
    end_time,
    number_of,
    seconds_until,
    state_text,
    to_number,
    usable,
)

FAILED = frozenset({"failed", "failure", "error", "fault"})
STOPPED = frozenset({"cancelled", "canceled", "aborted", "stopped", "offline"})
IDLE = frozenset({"ready", "idle", "standby", "off", "inactive"})
"""What a machine says when it has nothing to do, which is no news about the job."""
PAUSED = frozenset({"pause", "paused"})
NEARLY_DONE = 95.0
"""Progress from which a job without a state counts as finished when it ends."""
LOST_S = 600.0
"""How long a running job is kept while its state is not known."""
LONGEST_DONE = 12 * 3600.0
"""How long a finished job waits for somebody to switch the panel on."""


@dataclass(slots=True)
class LitTime:
    """Counts the seconds in which people can see the panel."""

    total: float = 0.0
    since: float | None = None

    def at(self, now: float) -> float:
        """Return the seconds until now."""
        return self.total + (0.0 if self.since is None else now - self.since)

    def start(self, now: float) -> None:
        """Hear that a page is on the panel."""
        if self.since is None:
            self.since = now

    def stop(self, now: float) -> None:
        """Hear that the panel is off or away."""
        self.total, self.since = self.at(now), None


@dataclass(slots=True)
class JobProgress:
    """Where the job is, as far as anyone has seen."""

    running: bool = False
    ended_at: float | None = None
    ended_lit: float = 0.0
    """The same moment, counted in the time the panel is on."""
    was_shown: bool = False
    """The end was in front."""
    outcome: str = ""
    lost_at: float | None = None
    progress: float | None = None
    """The last progress while it ran."""

    def as_dict(self, now: float, lit: float) -> dict[str, Any]:
        """Return what is worth keeping over a restart of Home Assistant."""
        ended = None
        if self.ended_at is not None:
            ended = (
                dt_util.utcnow() - timedelta(seconds=now - self.ended_at)
            ).isoformat()
        return {
            "running": self.running,
            "ended": ended,
            "seconds_shown": round(lit - self.ended_lit) if ended else 0,
            "was_shown": self.was_shown,
            "outcome": self.outcome,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], now: float, lit: float) -> Self:
        """Return the job as it was before the restart."""
        job = cls(running=bool(data.get("running")))
        ended = dt_util.parse_datetime(str(data.get("ended")))
        if ended is not None:
            ago = (dt_util.utcnow() - dt_util.as_utc(ended)).total_seconds()
            job.ended_at = now - max(0.0, ago)
            job.ended_lit = lit - (to_number(data.get("seconds_shown")) or 0.0)
        job.was_shown = bool(data.get("was_shown"))
        job.outcome = str(data.get("outcome") or "")
        return job


@dataclass(slots=True)
class JobBook:
    """The jobs of a panel, in a file that survives a restart."""

    saved: dict[str, Any] = field(default_factory=dict)
    """What was in the file at the start, until a page takes it."""
    write: Callable[[dict[str, Any]], None] | None = None
    jobs: dict[str, JobProgress] = field(default_factory=dict)
    moons: dict[str, list[str]] = field(default_factory=dict)
    """What was in front of each moon page. It is in the same file."""

    def keep(self, now: float, lit: float) -> None:
        """Write down where all jobs are."""
        if self.write is not None:
            jobs = {key: job.as_dict(now, lit) for key, job in self.jobs.items()}
            self.write({**jobs, **self.moons})


class JobSource:
    """Follows one job page."""

    def __init__(
        self,
        hass: HomeAssistant,
        key: str,
        title: str,
        data: Mapping[str, Any],
        memory: Memory,
        now: float,
        lit: LitTime,
        book: JobBook,
    ) -> None:
        """Pick up where a previous load, or a previous start, left off."""
        self._hass = hass
        self._lit = lit
        self._book = book
        self.title = title
        self._icon = str(data.get(CONF_ICON) or "none")
        self._state_entity: str | None = data.get(CONF_STATE_ENTITY) or None
        self._active = frozenset(
            str(state).casefold() for state in data.get(CONF_ACTIVE_STATES) or ()
        )
        self._progress_entity: str | None = data.get(CONF_PROGRESS_ENTITY) or None
        self._remaining_entity: str | None = data.get(CONF_REMAINING_ENTITY) or None
        self._finish_entity: str | None = data.get(CONF_FINISH_ENTITY) or None
        self._detail_entity: str | None = data.get(CONF_DETAIL_ENTITY) or None
        done = to_number(data.get(CONF_DONE_MINUTES))
        self._done_s = 60 * (DEFAULT_DONE_MINUTES if done is None else max(0.0, done))

        def restored() -> JobProgress:
            saved = book.saved.pop(key, None)
            if not isinstance(saved, Mapping) or (
                saved.get("running") and not self._state_entity
            ):
                # Without a state nobody can tell how it ended meanwhile.
                return JobProgress()
            try:
                return JobProgress.from_dict(saved, now, lit.at(now))
            except ValueError, OverflowError:
                return JobProgress()  # somebody changed the file

        self._job = memory.keep(
            f"job:{key}", (self._state_entity, self._active), restored
        )
        book.jobs[key] = self._job

    def entity_ids(self) -> set[str]:
        """Return every entity this job reads."""
        return {
            entity_id
            for entity_id in (
                self._state_entity,
                self._progress_entity,
                self._remaining_entity,
                self._finish_entity,
                self._detail_entity,
            )
            if entity_id
        }

    def _is_running(self) -> bool | None:
        """Return whether the job runs now, or None when nobody knows."""
        if self._state_entity:
            state = usable(self._hass.states.get(self._state_entity))
            if state is None:
                return None
            if self._active:
                word = state.state.casefold()
                # A job that waits has not ended, also when nobody chose the word.
                return word in self._active or (self._job.running and word in PAUSED)
            return state.state.casefold() == "on"
        progress = number_of(self._hass, self._progress_entity)
        if progress is not None:
            return 0 < progress < 100
        target = self._target()
        if target is not None:
            return target > dt_util.utcnow()
        return None

    def observe(self, now: float) -> None:
        """Take note of the current state."""
        before = self._job.running
        self._observe(now)
        if self._job.running is not before:
            self._book.keep(now, self._lit.at(now))

    def _observe(self, now: float) -> None:
        job = self._job
        running = self._is_running()
        if running is None:
            if job.running:
                if job.lost_at is None:
                    job.lost_at = now
                elif now - job.lost_at >= LOST_S:
                    job.running = False
                    job.lost_at = None
            return
        job.lost_at = None
        if running:
            job.running = True
            job.ended_at = None
            job.progress = self._progress() or job.progress
        elif job.running:
            job.running = False
            job.ended_at = now
            job.ended_lit = self._lit.at(now)
            job.was_shown = False
            state = (
                usable(self._hass.states.get(self._state_entity))
                if self._state_entity
                else None
            )
            job.outcome = state.state.casefold() if state else self._guess_outcome()
            job.progress = None

    def _guess_outcome(self) -> str:
        """Tell finished from cancelled by the progress alone."""
        last, now = self._job.progress, self._progress()
        if last is None or now is None or max(last, now) >= NEARLY_DONE:
            return ""
        return "cancelled"

    def next_change(self, now: float) -> float | None:
        """Return when the page changes or goes away by itself."""
        job = self._job
        if job.running and job.lost_at is not None:
            return max(now, job.lost_at + LOST_S)
        if job.running and not self._state_entity and (target := self._target()):
            left = (target - dt_util.utcnow()).total_seconds()
            return now + left + 0.05 if left > 0 else None
        if job.ended_at is None or not self._is_recent(now):
            return None
        times = [job.ended_at + LONGEST_DONE]
        if self._lit.since is not None:
            times.append(now + self._done_s - (self._lit.at(now) - job.ended_lit))
        return min(times)

    def _is_recent(self, now: float) -> bool:
        """Return whether the end of the job is still worth showing."""
        job = self._job
        return (
            job.ended_at is not None
            and self._lit.at(now) - job.ended_lit < self._done_s - 1e-6
            and now < job.ended_at + LONGEST_DONE
        )

    def has_ended(self, now: float) -> bool:
        """Return True while the page shows how the job ended."""
        job = self._job
        return not job.running and self._is_recent(now) and job.outcome not in STOPPED

    def is_news(self, now: float) -> bool:
        """Return True until the end of the job was in front."""
        return self.has_ended(now) and not self._job.was_shown

    def end_shown(self, now: float) -> None:
        """Take note that the end was in front."""
        self._job.was_shown = True
        self._book.keep(now, self._lit.at(now))

    def page(self, now: float, readings: tuple[Reading, ...]) -> JobPage | None:
        """Return the page while the job runs and shortly after, else None."""
        job = self._job
        if job.running:
            target = self._target()
            remaining = None if target is None else seconds_until(target)
            if (left := self._paused_with()) is not None:
                # The end moves away while it waits. Some sources stay silent then.
                target, remaining = None, max(0.0, left // 60 * 60)
            return JobPage(
                title=self.title,
                state=self._state_text(),
                progress=self._progress(),
                remaining_s=remaining,
                finish_at=_clock_time(target),
                detail=self._detail(),
                icon=self._icon,
                readings=readings,
            )
        if not self.has_ended(now):
            return None
        failed = job.outcome in FAILED
        return JobPage(
            title=self.title,
            state=self._state_text() if failed else self._done_text(),
            progress=self._progress() if failed else 100.0,
            detail=self._detail(),
            icon=self._icon,
            severity=Severity.CRITICAL if failed else Severity.OK,
            done=not failed,
        )

    def _done_text(self) -> str:
        """Return the word for a finished job, or nothing for the page's own."""
        state = (
            self._hass.states.get(self._state_entity) if self._state_entity else None
        )
        if state is None or state.state.casefold() in IDLE:
            return ""
        return self._state_text()

    def _state_text(self) -> str:
        state = (
            usable(self._hass.states.get(self._state_entity))
            if self._state_entity
            else None
        )
        return state_text(self._hass, state) if state else ""

    def _progress(self) -> float | None:
        value = number_of(self._hass, self._progress_entity)
        return None if value is None else max(0.0, min(100.0, value))

    def _target(self) -> datetime | None:
        """Return when the job ends.

        The finish time goes first, unless it is a leftover of the last job.
        """
        targets = [
            target
            for entity_id in (self._finish_entity, self._remaining_entity)
            if entity_id and (target := end_time(self._hass.states.get(entity_id)))
        ]
        now = dt_util.utcnow()
        return next(
            (target for target in targets if target > now),
            targets[0] if targets else None,
        )

    def _paused_with(self) -> float | None:
        """Return the seconds left of a job that is paused, or None."""
        if not self._state_entity or not self._remaining_entity:
            return None
        state = usable(self._hass.states.get(self._state_entity))
        if state is None or state.state.casefold() not in PAUSED:
            return None
        return duration(self._hass.states.get(self._remaining_entity))

    def _detail(self) -> str:
        state = (
            usable(self._hass.states.get(self._detail_entity))
            if self._detail_entity
            else None
        )
        return state_text(self._hass, state) if state else ""


def _clock_time(target: datetime | None) -> str:
    """Return a finish time as the wall clock will show it."""
    if target is None or target <= dt_util.utcnow():
        return ""
    local = dt_util.as_local(target + timedelta(seconds=30))
    return f"{local.hour}:{local.minute:02d}"
