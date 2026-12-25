"""When a critical value takes over the panel. No clock of its own."""

from __future__ import annotations

from dataclasses import dataclass

PAUSE = 600.0
LASTED = 60.0
"""In the pause after a takeover, a value that was good and is critical again has to
last this long. So a short blip cannot hide a real alarm, and a value that flaps does
not own the panel."""


@dataclass(slots=True)
class Alarm:
    """What is known about one sensor that can be critical."""

    since: float | None = None
    """When it became critical."""
    told: bool = False
    """It took over since then, so the next time is a repeat."""
    closed: bool = False
    """The user closed it. It is quiet until the value was good."""
    told_at: float = float("-inf")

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
            return self.told_at + repeat if repeat else None
        return max(self.since, min(self.told_at + PAUSE, self.since + LASTED))

    def tell(self, now: float) -> None:
        """Take note that everybody can see it."""
        self.told, self.told_at = True, now

    def forget(self) -> None:
        """Take note that the panel was dark, so it is news again."""
        self.told, self.told_at = False, float("-inf")
