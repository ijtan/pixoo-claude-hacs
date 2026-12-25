"""Pixoo Claude: usage limits and sensors on a Divoom Pixoo 64."""

from __future__ import annotations

from contextvars import Context
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.hass_dict import HassKey

from .client import PixooClient, PixooError
from .const import CHANNEL_CLOUD, CONF_IP_ADDRESS, DOMAIN
from .controller import Clock, Controller
from .director import Director
from .drawing import page_drawer
from .jobs import JobBook
from .migration import migrate_1_1
from .models import PixooConfigEntry, PixooData
from .services import async_setup_services
from .sources import Memory
from .watch import async_watch

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.LIGHT,
    Platform.SENSOR,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_LOGGER = logging.getLogger(__name__)
_MEMORIES: HassKey[dict[str, Memory]] = HassKey(f"{DOMAIN}_memory")


def _job_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the file with the jobs of a panel. It is written when one ends."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}.jobs")


async def _async_remember(hass: HomeAssistant, entry_id: str) -> Memory:
    """Return what an earlier load left, or what is known from before the start."""
    memories = hass.data[_MEMORIES]
    if (memory := memories.get(entry_id)) is not None:
        return memory
    memory = memories[entry_id] = Memory()
    store = _job_store(hass, entry_id)
    book: JobBook = memory.keep("jobs", None, JobBook)
    try:
        book.saved = dict(await store.async_load() or {})
    except Exception:
        _LOGGER.exception("The jobs from before the start cannot be read")

    def write(jobs: dict[str, Any]) -> None:
        hass.async_create_task(store.async_save(jobs), f"{DOMAIN} jobs")

    book.write = write
    return memory


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    hass.data[_MEMORIES] = {}
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PixooConfigEntry) -> bool:
    """Start driving a panel.

    The panel may be off or away. The worker keeps trying, so setup does not
    wait for it.
    """
    memory = await _async_remember(hass, entry.entry_id)
    clock = Clock()
    client = PixooClient(async_get_clientsession(hass), entry.data[CONF_IP_ADDRESS])

    def wake() -> None:
        controller.wake()

    director = Director(hass, entry, memory, clock.now, wake)
    controller = Controller(
        client,
        director,
        page_drawer(hass),
        name=entry.title,
        clock=clock,
        paused=memory.paused,
    )
    entry.runtime_data = PixooData(client, controller, director)
    entry.async_on_unload(director.stop)
    await director.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async_watch(hass, entry, director, controller)
    entry.async_on_unload(entry.add_update_listener(_async_updated))
    # The worker outlives whoever loads the entry. If that is an automation, its
    # trace must not come along.
    Context().run(
        controller.start,
        lambda work: entry.async_create_background_task(
            hass, work, f"{DOMAIN} display {entry.title}"
        ),
    )
    return True


async def _async_updated(hass: HomeAssistant, entry: PixooConfigEntry) -> None:
    """Start over with the new configuration."""
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PixooConfigEntry) -> bool:
    """Stop driving a panel."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    controller = entry.runtime_data.controller
    await controller.async_stop()
    hass.data[_MEMORIES][entry.entry_id].paused = controller.paused
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Give the screen back when the integration is removed."""
    hass.data.get(_MEMORIES, {}).pop(entry.entry_id, None)
    await _job_store(hass, entry.entry_id).async_remove()
    try:
        client = PixooClient(
            async_get_clientsession(hass),
            entry.data[CONF_IP_ADDRESS],
            request_timeout=5,
        )
        await client.async_set_channel(CHANNEL_CLOUD)
    except PixooError, ValueError:
        # The panel is gone, so there is nothing to give back.
        return


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Bring an entry to the current version."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        migrate_1_1(hass, entry)
    return True
