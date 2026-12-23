"""Trend lines from the recorder. Works without the recorder too."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import HISTORY_POINTS
from .sources import to_number

if TYPE_CHECKING:
    from homeassistant.components.recorder.statistics import StatisticsRow

_LOGGER = logging.getLogger(__name__)

RECORDER = "recorder"
MIN_REFRESH_S = 300.0


def resample(
    samples: Iterable[tuple[float, float | None]], start: float, end: float, points: int
) -> tuple[float | None, ...]:
    """Return the value held at the end of each of `points` equal steps.

    Samples are (time, value) in rising order; a value of None starts a gap.
    """
    step = (end - start) / points
    ordered = list(samples)
    result: list[float | None] = []
    held: float | None = None
    index = 0
    for point in range(1, points + 1):
        until = start + point * step
        while index < len(ordered) and ordered[index][0] <= until:
            held = ordered[index][1]
            index += 1
        result.append(held)
    return tuple(result)


class HistoryCache:
    """Reads trend lines in the background and keeps them for a while."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        on_update: Callable[[], None],
    ) -> None:
        """Start empty."""
        self._hass = hass
        self._entry = entry
        self._on_update = on_update
        self._lines: dict[tuple[str, float], tuple[float | None, ...]] = {}
        self._due: dict[tuple[str, float], float] = {}
        self._failed = False

    def get(self, entity_id: str, hours: float, now: float) -> tuple[float | None, ...]:
        """Return the known line, and refresh it when it is old."""
        key = (entity_id, hours)
        if now >= self._due.get(key, float("-inf")):
            if RECORDER not in self._hass.config.components:
                return ()
            self._due[key] = now + max(MIN_REFRESH_S, hours * 3600 / HISTORY_POINTS / 2)
            self._entry.async_create_background_task(
                self._hass,
                self._async_refresh(entity_id, hours),
                f"pixoo_claude history {entity_id}",
            )
        return self._lines.get(key, ())

    async def _async_refresh(self, entity_id: str, hours: float) -> None:
        # The recorder may not be installed, so it is only imported when it runs.
        from homeassistant.components.recorder import get_instance  # noqa: PLC0415

        end = dt_util.utcnow()
        start = end - timedelta(hours=hours)
        try:
            line = await get_instance(self._hass).async_add_executor_job(
                _read_line, self._hass, entity_id, start, end
            )
        except Exception:
            # A trend line is a nice extra; the page works without it.
            if not self._failed:
                self._failed = True
                _LOGGER.warning(
                    "Could not read history for the trend lines", exc_info=True
                )
            return
        key = (entity_id, hours)
        if line != self._lines.get(key, ()):
            self._lines[key] = line
            self._on_update()


def _read_line(
    hass: HomeAssistant, entity_id: str, start: datetime, end: datetime
) -> tuple[float | None, ...]:
    """Read one line. Runs in the recorder's own thread."""
    from homeassistant.components.recorder import history, statistics  # noqa: PLC0415

    first, last = start.timestamp(), end.timestamp()
    # Five-minute averages are far cheaper to read than every state change. A
    # total, such as an energy meter, has no average but has its reading.
    rows: list[StatisticsRow] = statistics.statistics_during_period(
        hass, start, end, {entity_id}, "5minute", None, {"mean", "state"}
    ).get(entity_id, [])
    samples: list[tuple[float, float | None]] = []
    previous_end: float | None = None
    for row in rows:
        if previous_end is not None and row["start"] - previous_end > 1:
            samples.append((previous_end, None))
        mean = row.get("mean")
        samples.append((row["start"], row.get("state") if mean is None else mean))
        previous_end = row["end"]
    if all(value is None for _, value in samples):
        states = history.state_changes_during_period(
            hass, start, end, entity_id, no_attributes=True
        ).get(entity_id, [])
        samples = [
            (max(first, state.last_changed.timestamp()), to_number(state.state))
            for state in states
        ]
    line = resample(samples, first, last, HISTORY_POINTS)
    return line if any(value is not None for value in line) else ()
