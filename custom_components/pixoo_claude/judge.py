"""Decides how bad a value is. No Home Assistant, no clock of its own."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from .pixelkit.model import Severity


@dataclass(frozen=True, slots=True)
class Limits:
    """When a value is bad, in the unit of the sensor."""

    warn: float | None = None
    critical: float | None = None
    low_is_bad: bool = False
    margin: float = 0.0
    """How far the value must come back before the alert ends."""
    hold_s: float = 0.0
    """How long the value must stay bad before the alert starts."""
    alert_states: frozenset[str] = frozenset()
    """Words that are an alert by themselves, such as "on" for a leak sensor."""


def safe_margin(
    limits: Collection[float],
    *,
    wanted: float | None,
    low_is_bad: bool,
    minimum: float | None,
    maximum: float | None,
) -> float:
    """Pick a margin after which every alert can still end.

    Without a wish it is 5 % of the range, or of the level when there is no
    range. It never reaches more than half way to the good end of the range or
    to the next level, because an alert that needs an impossible value to end
    would stay for ever.
    """
    if not limits:
        return 0.0
    span = maximum - minimum if minimum is not None and maximum is not None else None
    if wanted is not None:
        margin = max(0.0, wanted)
    elif span is not None and span > 0:
        margin = span * 0.05
    else:
        margin = max(abs(level) for level in limits) * 0.05 or 0.5
    good_end = maximum if low_is_bad else minimum
    if good_end is not None:
        for level in limits:
            room = good_end - level if low_is_bad else level - good_end
            margin = min(margin, max(0.0, room) / 2)
    levels = sorted(limits)
    if len(levels) == 2 and levels[0] != levels[1]:
        margin = min(margin, (levels[1] - levels[0]) / 2)
    return margin


GAP_S = 60.0
"""How long a source may be away without a running hold starting over."""


class Judge:
    """Remembers where a value came from, so alerts do not flap."""

    def __init__(self, limits: Limits) -> None:
        """Start in the good state."""
        self.limits = limits
        self._bad_since: dict[Severity, float] = {}
        self._lost_at: float | None = None

    def observe(self, value: float | None, state: str, now: float) -> Severity:
        """Take a new value and return how bad things are."""
        limits = self.limits
        if self._lost_at is not None:
            if now - self._lost_at > GAP_S:
                self._forget_holds(self._lost_at)
            self._lost_at = None
        for severity, level in (
            (Severity.WARN, limits.warn),
            (Severity.CRITICAL, limits.critical),
        ):
            is_bad = value is not None and self._beyond(value, level, severity)
            if severity is Severity.CRITICAL:
                is_bad = is_bad or state.casefold() in limits.alert_states
            if is_bad:
                self._bad_since.setdefault(severity, now)
            else:
                self._bad_since.pop(severity, None)
        return self.severity(now)

    def lost(self, now: float) -> None:
        """Take note that the source went away."""
        if self._lost_at is None:
            self._lost_at = now

    def _forget_holds(self, now: float) -> None:
        """Forget what had not been bad for long enough at this moment."""
        for severity, since in list(self._bad_since.items()):
            if now - since < self.limits.hold_s:
                del self._bad_since[severity]

    def severity(self, now: float) -> Severity:
        """Return the worst level that has held long enough."""
        return max(
            (
                severity
                for severity, since in self._bad_since.items()
                if now - since >= self.limits.hold_s
            ),
            default=Severity.OK,
        )

    def next_change(self, now: float) -> float | None:
        """Return when a running hold ends."""
        ends = [since + self.limits.hold_s for since in self._bad_since.values()]
        return min((end for end in ends if end > now), default=None)

    def _beyond(self, value: float, level: float | None, severity: Severity) -> bool:
        if level is None:
            return False
        margin = self.limits.margin if severity in self._bad_since else 0.0
        if self.limits.low_is_bad:
            return value <= level + margin
        return value >= level - margin
