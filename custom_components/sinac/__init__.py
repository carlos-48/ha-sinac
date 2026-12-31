"""Official analyses of tap water in Spain (SINAC)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import aiohttp
from homeassistant.const import Platform
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from sinac import SinacClient

from .coordinator import SinacConfigEntry, SinacCoordinator
from .store import SinacStore

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SinacConfigEntry) -> None:
    """Show the last report, without asking SINAC: it can take minutes to answer."""
    store = SinacStore(hass, entry)
    client = SinacClient(async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar()))
    entry.runtime_data = SinacCoordinator(hass, entry, client, store, await store.async_load())
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: SinacConfigEntry) -> bool:
    """Unload a network."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: SinacConfigEntry) -> None:
    """Forget the stored report."""
    await SinacStore(hass, entry).async_remove()
