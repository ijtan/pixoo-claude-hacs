"""Home Assistant with one panel that is not there."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable, Coroutine
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.pixoo_claude.client import PixooClient
from custom_components.pixoo_claude.const import DOMAIN
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant

from .fakes import FakeClock, FakePanel, Painter, at, settle

HOST = "192.0.2.1"


@pytest.fixture
def clock(freezer: Any) -> FakeClock:
    """Return a clock that also moves Home Assistant's time."""
    freezer.move_to(at(9))
    return FakeClock(freezer)


@pytest.fixture
def panel(clock: FakeClock) -> FakePanel:
    return FakePanel(clock.now)


@pytest.fixture
def painter() -> Painter:
    return Painter()


class Home:
    """Home Assistant, the panel and time together."""

    def __init__(
        self, hass: HomeAssistant, clock: FakeClock, panel: FakePanel, painter: Painter
    ) -> None:
        self.hass = hass
        self.clock = clock
        self.panel = panel
        self.painter = painter
        self.entry: MockConfigEntry

    async def set_up(self, *subentries: ConfigSubentryData, **options: Any) -> None:
        """Load the integration with these sensors, pages and options."""
        self.entry = MockConfigEntry(
            domain=DOMAIN,
            title="Panel",
            data={"name": "Panel", "ip_address": HOST},
            options=options,
            subentries_data=subentries,
            version=1,
            minor_version=2,
        )
        self.entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()
        await self.wait(1)

    async def state(self, entity_id: str, state: Any, **attributes: Any) -> None:
        """Change a state and let the panel react."""
        self.hass.states.async_set(entity_id, str(state), attributes)
        await self.wait(6)

    async def wait(self, seconds: float) -> None:
        """Let time pass."""
        await settle()
        await self.clock.advance(seconds)

    @property
    def page(self) -> Any:
        """Return the page on the panel."""
        return self.painter.pages[self.panel.showing]

    def seen_since(self, moment: float) -> list[Any]:
        """Return the resting pages shown since a moment."""
        return [
            self.painter.pages[upload.frames[0]]
            for upload in self.panel.uploads
            if upload.at >= moment and upload.frames[0] in self.painter.stills
        ]


@pytest.fixture
async def home(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    enable_custom_integrations: None,
    clock: FakeClock,
    panel: FakePanel,
    painter: Painter,
) -> AsyncGenerator[Home]:
    """Return a home whose panel is driven without network and real time."""

    async def post(
        client: PixooClient, payload: dict[str, Any], request_timeout: float
    ) -> dict[str, Any]:
        return await panel.handle(payload, client._url.host or "")

    def drawer(_hass: HomeAssistant) -> Callable[..., Coroutine[Any, Any, Any]]:
        return painter

    with (
        patch.object(PixooClient, "_post", post),
        patch("custom_components.pixoo_claude.Clock", return_value=clock),
        patch("custom_components.pixoo_claude.page_drawer", drawer),
    ):
        yield Home(hass, clock, panel, painter)
        panel.latency = None
        await hass.async_block_till_done()
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            unloading = asyncio.ensure_future(
                hass.config_entries.async_unload(entry.entry_id)
            )
            while not unloading.done():
                await clock.advance(1)
    assert panel.violations == []


def sensor(
    entity_id: str, *, key: str | None = None, title: str | None = None, **data: Any
) -> ConfigSubentryData:
    """Return a sensor subentry as version 2 stores it."""
    result = ConfigSubentryData(
        data={"entity_id": entity_id, "label": "", "value_type": "raw", **data},
        subentry_type="monitored_sensor",
        title=title or entity_id,
        unique_id=None,
    )
    if key is not None:
        result["subentry_id"] = key  # type: ignore[typeddict-unknown-key]
    return result


def page(title: str, kind: str, **data: Any) -> ConfigSubentryData:
    """Return a page subentry."""
    return ConfigSubentryData(
        data={"kind": kind, **data}, subentry_type="page", title=title, unique_id=None
    )
