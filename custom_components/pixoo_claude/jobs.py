"""Jobs with an end: a print, a wash, a dishwasher run."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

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


@dataclass(slots=True)
class JobProgress:
    """Where the job is, as far as anyone has seen."""

    running: bool = False
    ended_at: float | None = None
    outcome: str = ""
    lost_at: float | None = None
    progress: float | None = None
    """The last progress while it ran."""


class JobSource:
    """Follows one job page."""

    def __init__(
        self,
        hass: HomeAssistant,
        key: str,
        title: str,
        data: Mapping[str, Any],
        memory: Memory,
    ) -> None:
        """Pick up where a previous load left off."""
        self._hass = hass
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
        self._job = memory.keep(
            f"job:{key}", (self._state_entity, self._active), JobProgress
        )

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
        if job.ended_at is not None and now < job.ended_at + self._done_s:
            return job.ended_at + self._done_s
        return None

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
        if (
            job.ended_at is None
            or now >= job.ended_at + self._done_s
            or job.outcome in STOPPED
        ):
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
