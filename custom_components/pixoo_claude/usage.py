"""Usage limits: Claude and Codex found by themselves, others by choice."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import (
    CONF_COUNTS_LEFT,
    CONF_ENTITY_ID,
    CONF_LABEL,
    CONF_RESET_ENTITY,
    MAX_PER_PAGE,
    MILESTONES,
    USAGE_WARN,
    WEEK_WORTH_SHOWING,
)
from .pixelkit.model import Meter, Severity
from .pixelkit.pages.chrome import name_titles
from .sources import LastValue, Memory, end_time, number_of, seconds_until, usable

CLAUDE_DOMAIN = "hass_claude_usage"
CODEX_DOMAIN = "codex_usage"

MILESTONE_REARM = 10
"""Points a meter must fall before the same milestone counts again."""

WEEK = timedelta(days=7)
FIRST_DAY = timedelta(days=1)
"""So early in a week nobody can say how it goes on."""
SAY_BEFORE = timedelta(days=2)
"""A week that runs out this long before its reset is worth a word."""
TAKE_BACK = timedelta(days=1)
"""With less than this it is no longer said."""
SAME_DAY = timedelta(hours=6)
"""So far past midnight the estimate may go before another day is named."""


@dataclass(frozen=True, slots=True)
class MeterConfig:
    """Where one meter gets its numbers."""

    label: str
    entity_id: str
    reset_entity: str | None = None
    pace_entity: str | None = None
    counts_left: bool = False
    brand: str = ""
    short: bool = True
    """A window of hours. Any use of it means someone is working right now."""
    window: timedelta | None = None
    """How long it lasts from reset to reset, when that is known."""


@dataclass(frozen=True, slots=True)
class ExtraConfig:
    """Paid extra usage, shown only while a limit is full."""

    enabled_entity: str
    percent_entity: str | None
    credits_entity: str | None
    limit_entity: str | None


@dataclass(frozen=True, slots=True)
class AccountConfig:
    """The meters of one account."""

    key: str
    title: str
    """What the page is called, for example in the show_page action."""
    brand: str
    meters: tuple[MeterConfig, ...]
    extra: ExtraConfig | None = None
    heading: str = ""
    """What the page says at the top, if that is not its title."""
    alias: str = ""
    """A second name for the page, which stays when the user renames the account."""
    owners: tuple[str, ...] = ()
    """Whose each meter is, when that is not clear by itself."""

    def entity_ids(self) -> set[str]:
        """Return every entity this account reads."""
        found: set[str | None] = set()
        for meter in self.meters:
            found |= {meter.entity_id, meter.reset_entity, meter.pace_entity}
        if self.extra:
            found |= {
                self.extra.enabled_entity,
                self.extra.percent_entity,
                self.extra.credits_entity,
                self.extra.limit_entity,
            }
        return {entity_id for entity_id in found if entity_id}


# (label, usage key, reset key, pace key)
_METERS: dict[str, tuple[tuple[str, str, str, str], ...]] = {
    CLAUDE_DOMAIN: (
        ("Session", "session_usage_percent", "session_reset_time", ""),
        ("Week", "week_usage_percent", "week_reset_time", "week_usage_pace"),
    ),
    CODEX_DOMAIN: (
        ("5 hours", "five_hour_usage", "five_hour_reset", ""),
        ("Week", "weekly_usage", "weekly_reset", "weekly_pace"),
    ),
}
_BRANDS = {CLAUDE_DOMAIN: ("claude", "Claude"), CODEX_DOMAIN: ("codex", "Codex")}


_BETWEEN = r"[\s:|/\u2013\u2014-]"
"""What people put between the name of a service and their own."""


def _own_name(title: str, service: str) -> tuple[str, str]:
    """Return what the title of a config entry says about the account, and its plan.

    "Claude Usage (Alex - Max)" gives Alex and Max. Of an e-mail address only the
    part before the @ is kept.
    """
    text = re.sub(r"([^\s@()]+)@[^\s@()]+", r"\1", title).strip()
    words = rf"{service}(?:\s+usage)?"
    rest = re.sub(rf"^{words}(?={_BETWEEN}|\(|$)", "", text, flags=re.IGNORECASE)
    if rest == text:
        rest = re.sub(rf"\s+{words}$", "", text, flags=re.IGNORECASE)
    rest = re.sub(rf"^{_BETWEEN}+|{_BETWEEN}+$", "", rest)
    if rest.startswith("(") and rest.endswith(")"):
        rest = rest[1:-1].strip()
    if found := re.fullmatch(r"(.+?) - (Max|Pro)", rest):
        return found[1], found[2]
    return rest, ""


def _with_names(
    accounts: list[AccountConfig], titles: list[str], service: str
) -> tuple[AccountConfig, ...]:
    """Tell several accounts of one service apart by the user's own names."""
    if len(accounts) < 2:
        return tuple(accounts)
    found = [_own_name(title, service) for title in titles]
    alike = Counter(name.casefold() for name, _ in found)
    names: list[str] = []
    for number, (name, plan) in enumerate(found, 1):
        with_plan = plan and alike[name.casefold()] > 1
        own = f"{name} {plan}" if with_plan else name or str(number)
        names.append(_unused(own, names))
    headings = name_titles(names)
    result = []
    for number, account in enumerate(accounts):
        own, name = found[number][0], names[number]
        numbered = f"{service} {number + 1}" if number else service
        title = f"{service} {name}" if own or number else service
        result.append(
            replace(
                account,
                title=title,
                heading=headings[number] if own else title,
                alias=numbered,
                owners=(name,) * len(account.meters),
            )
        )
    return tuple(result)


def _unused(name: str, used: Iterable[str]) -> str:
    """Return the name, with a number behind it if it is taken."""
    taken = {other.casefold() for other in used}
    result, number = name, 1
    while result.casefold() in taken:
        number += 1
        result = f"{name} {number}"
    return result


def find_accounts(hass: HomeAssistant, domain: str) -> tuple[AccountConfig, ...]:
    """Find the accounts of a usage integration through the entity registry.

    Entities are recognised by unique id, so renaming them changes nothing.
    Disabled entities are left out.
    """
    registry = er.async_get(hass)
    brand, name = _BRANDS[domain]
    accounts: list[AccountConfig] = []
    titles: list[str] = []
    for entry in hass.config_entries.async_entries(domain):
        found: dict[str, str] = {}
        prefixes = [f"{part}_" for part in (entry.entry_id, entry.unique_id) if part]
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if entity.disabled_by is not None or entity.platform != domain:
                continue
            key = next(
                (
                    entity.unique_id.removeprefix(prefix)
                    for prefix in prefixes
                    if entity.unique_id.startswith(prefix)
                ),
                entity.translation_key,
            )
            if key:
                found[key] = entity.entity_id
        meters = tuple(
            MeterConfig(
                label,
                found[usage],
                found.get(reset),
                found.get(pace),
                brand=brand,
                short=index == 0,
                window=WEEK if index else None,
            )
            for index, (label, usage, reset, pace) in enumerate(_METERS[domain])
            if usage in found
        )
        if not meters:
            continue
        extra = None
        if "extra_usage_enabled" in found:
            extra = ExtraConfig(
                found["extra_usage_enabled"],
                found.get("extra_usage_percent"),
                found.get("extra_usage_credits"),
                found.get("extra_usage_limit"),
            )
        titles.append(entry.title)
        accounts.append(
            AccountConfig(
                key=f"{brand}:{entry.entry_id}",
                title=name,
                brand=brand,
                meters=meters,
                extra=extra,
            )
        )
    return _with_names(accounts, titles, name)


def combined(accounts: tuple[AccountConfig, ...]) -> tuple[AccountConfig, ...]:
    """Put the meters of two accounts on one page, if they fit.

    With more, there is no room to say whose each meter is.
    """
    meters = tuple(meter for account in accounts for meter in account.meters)
    if len(accounts) != 2 or len(meters) > MAX_PER_PAGE:
        return accounts
    owners = tuple(
        owner
        for account in accounts
        for owner in account.owners or (account.title,) * len(account.meters)
    )
    return (AccountConfig("usage", "Usage", accounts[0].brand, meters, owners=owners),)


def account_from_config(
    key: str, title: str, meters: Iterable[Mapping[str, Any]]
) -> AccountConfig:
    """Return the meters of a usage page made by the user."""
    return AccountConfig(
        key=key,
        title=title,
        brand="",
        meters=tuple(
            MeterConfig(
                label=str(meter.get(CONF_LABEL) or ""),
                entity_id=str(meter[CONF_ENTITY_ID]),
                reset_entity=meter.get(CONF_RESET_ENTITY) or None,
                counts_left=bool(meter.get(CONF_COUNTS_LEFT, False)),
            )
            for meter in meters
            if meter.get(CONF_ENTITY_ID)
        ),
    )


@dataclass(slots=True)
class Milestones:
    """Which levels a meter has already passed."""

    reached: float | None = None

    def crossed(self, used: float) -> bool:
        """Return True when the meter passes a milestone for the first time."""
        level = max((step for step in MILESTONES if used >= step), default=0)
        before, self.reached = self.reached, float(level)
        if before is None:
            return False
        if level > before:
            return True
        if used > before - MILESTONE_REARM:
            self.reached = before
        return False


@dataclass(slots=True)
class RunsOut:
    """The day on which a meter will be used up, if that is long before its reset.

    It is a straight line from the last reset through what is used now. Only half
    a window and more counts, or a busy first day would sound the alarm.
    """

    day: date | None = None

    def look(
        self, used: float, resets: datetime, window: timedelta, now: datetime
    ) -> None:
        """Take note of the current number."""
        start = resets - window
        passed = now - start
        if not FIRST_DAY <= passed < window or not WEEK_WORTH_SHOWING <= used < 100:
            self.day = None
            return
        empty = start + passed * (100 / used)
        if resets - empty < (SAY_BEFORE if self.day is None else TAKE_BACK):
            self.day = None
            return
        today = dt_util.as_local(now).date()
        near = {
            dt_util.as_local(empty + shift).date()
            for shift in (-SAME_DAY, timedelta(0), SAME_DAY)
        }
        if self.day not in near or self.day < today:
            self.day = dt_util.as_local(empty).date()


class UsageSource:
    """Follows the meters of one account."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: AccountConfig,
        memory: Memory,
        full_at: float,
        *,
        tells_end: bool = True,
    ) -> None:
        """Pick up where a previous load left off."""
        self._hass = hass
        self.config = config
        self._full_at = full_at
        self._last = [
            memory.keep(f"last:{config.key}:{index}", meter, LastValue)
            for index, meter in enumerate(config.meters)
        ]
        self._milestones = [
            memory.keep(f"milestone:{config.key}:{index}", meter, Milestones)
            for index, meter in enumerate(config.meters)
        ]
        self._runs_out = [
            memory.keep(f"runs out:{config.key}:{index}", meter, RunsOut)
            for index, meter in enumerate(config.meters)
        ]
        self._tells_end = tells_end

    def _used(self, meter: MeterConfig) -> float | None:
        value = number_of(self._hass, meter.entity_id)
        if value is None:
            return None
        if meter.counts_left:
            value = 100 - value
        return max(0.0, min(100.0, value))

    def observe(self) -> bool:
        """Take note of the current numbers. Return True at a new milestone."""
        crossed = False
        for index, meter in enumerate(self.config.meters):
            used = self._used(meter)
            self._look_ahead(index, used)
            if used is None:
                continue
            last = self._last[index]
            last.value = used
            state = self._hass.states.get(meter.entity_id)
            last.at = state.last_reported if state else None
            crossed |= self._milestones[index].crossed(used)
        return crossed

    def _look_ahead(self, index: int, used: float | None) -> None:
        """Work out whether this window will be used up long before it ends."""
        if used is None:
            return
        meter, runs_out = self.config.meters[index], self._runs_out[index]
        resets = self._resets(meter)
        if resets is None or meter.window is None:
            runs_out.day = None
        else:
            runs_out.look(used, resets, meter.window, dt_util.utcnow())

    def _resets(self, meter: MeterConfig) -> datetime | None:
        if meter.reset_entity is None:
            return None
        return end_time(self._hass.states.get(meter.reset_entity))

    def meters(self) -> tuple[Meter, ...]:
        """Return what to draw."""
        meters = [self._meter(index) for index in range(len(self.config.meters))]
        if (extra := self._extra(meters)) is not None:
            meters.append(extra)
        return tuple(meters)

    def _meter(self, index: int) -> Meter:
        config = self.config.meters[index]
        used = self._used(config)
        stale = None
        if used is None:
            used, stale = self._last[index].value, self._last[index].age()
        resets = None
        if used:
            # At zero the window has not started, and some sources keep moving
            # its end forward.
            target = self._resets(config)
            resets = None if target is None else seconds_until(target)
        day = self._runs_out[index].day if self._tells_end else None
        return Meter(
            label=config.label,
            used=used,
            resets_in_s=resets,
            pace=number_of(self._hass, config.pace_entity),
            severity=self._severity(used if stale is None else None),
            stale_s=stale,
            brand=config.brand,
            owner=self.config.owners[index] if self.config.owners else "",
            runs_out=f"{day:%a}" if day is not None and stale is None else "",
        )

    def in_use(self) -> bool:
        """Return True when the numbers matter right now.

        A long window counts once it is half used, so an unused session does
        not hide a week that is nearly full.
        """
        return any(
            (last.value or 0) > 0
            if meter.short
            else (last.value or 0) >= WEEK_WORTH_SHOWING
            for meter, last in zip(self.config.meters, self._last, strict=True)
        )

    def _severity(self, used: float | None) -> Severity:
        if used is None:
            return Severity.OK
        if used >= min(100.0, self._full_at):
            return Severity.CRITICAL
        return Severity.WARN if used >= USAGE_WARN else Severity.OK

    def _extra(self, meters: list[Meter]) -> Meter | None:
        """Return the paid extra usage while a limit is full."""
        extra = self.config.extra
        if extra is None or not any((meter.used or 0) >= 100 for meter in meters):
            return None
        enabled = usable(self._hass.states.get(extra.enabled_entity))
        if enabled is None or enabled.state.casefold() not in ("true", "on", "1"):
            return None
        used = number_of(self._hass, extra.percent_entity)
        if used is None:
            spent = number_of(self._hass, extra.credits_entity)
            limit = number_of(self._hass, extra.limit_entity)
            if spent is None or not limit:
                return None
            used = spent / limit * 100
        if used <= 0:
            return None
        used = min(100.0, used)
        return Meter(
            label="Extra",
            used=used,
            severity=self._severity(used),
            brand=self.config.brand,
            owner=self.config.owners[0] if self.config.owners else "",
        )


def has_data(meters: Iterable[Meter]) -> bool:
    """Return True when at least one meter has a number."""
    return any(meter.used is not None for meter in meters)
