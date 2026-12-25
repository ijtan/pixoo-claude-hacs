"""When a critical value takes over the panel. No clock of its own."""

from __future__ import annotations

from dataclasses import dataclass, field

LASTED = 60.0
"""A value that was good and is critical again takes over after this many seconds,
also in the pause. So a short blip cannot hide a real alarm, and a value that flaps
does not own the panel."""


@dataclass(slots=True)
class Share:
    """Leaves the other pages and messages at least as much time as the alerts.

    Each page may take over once. Then all wait until the others had as much time as
    the alerts together. This holds for any number of pages and any settings.
    """

    _owed: float = 0.0
    """Seconds that the others still get."""
    _at: float = 0.0
    _alert: bool = False
    _lit: bool = False
    _had: set[str] = field(default_factory=set)
    """Pages that took over since the others last had their time."""

    def update(self, alert: str | None, now: float, *, lit: bool = True) -> None:
        """Hear which page has its alert on the panel from now on, if any."""
        self._settle(now)
        self._alert, self._lit = alert is not None, lit
        if alert is not None:
            self._had.add(alert)

    def free_at(self, page: str, now: float) -> float:
        """Return from when on a page may take over."""
        self._settle(now)
        return now + self._owed if page in self._had else now

    def _settle(self, now: float) -> None:
        passed, self._at = now - self._at, now
        if self._alert:
            self._owed += passed
        elif self._lit:
            self._owed = max(0.0, self._owed - passed)
        if not self._alert and self._owed <= 1e-6:
            self._owed = 0.0
            self._had.clear()


@dataclass(slots=True)
class Alarm:
    """What is known about one sensor that can be critical."""

    since: float | None = None
    """When it became critical."""
    told: bool = False
    """It took over since then."""
    closed: bool = False
    """The user closed it. It is quiet until the value was good."""
    rest_until: float = float("-inf")

    def observe(self, critical: bool | None, now: float) -> None:
        """Take note of the value. None means that nobody knows it now."""
        if critical is False:
            self.since, self.told, self.closed = None, False, False
        elif critical and self.since is None:
            self.since = now

    def due(self, repeat: float) -> float | None:
        """Return from when on it takes over, or None. Without repeat it does so once."""
        if self.since is None or self.closed:
            return None
        if self.told:
            return self.rest_until if repeat else None
        if not repeat:
            return self.since
        return max(self.since, min(self.rest_until, self.since + LASTED))

    def tell(self, now: float, rest: float) -> None:
        """Take note that everybody can see it."""
        self.told = True
        self.rest_until = now + rest
