"""Helpers for the SINAC tests."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.sinac.const import DOMAIN

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant, State
    from pytest_homeassistant.common import MockConfigEntry

SOON = timedelta(seconds=10)


async def advance(hass: HomeAssistant, frozen: FrozenDateTimeFactory, delta: timedelta) -> None:
    """Move the clock and wait for the check it may start."""
    frozen.tick(delta)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def set_up(
    hass: HomeAssistant, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    """Set up the entry and do the first check."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, frozen, SOON)


def entity_id(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> str:
    """Return the entity ID of a sensor."""
    platform = {"recommendation": "binary_sensor", "refresh": "button"}.get(key, "sensor")
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}")
    assert found is not None, key
    return found


def state_of(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> State:
    """Return the state of a sensor."""
    state = hass.states.get(entity_id(hass, entry, key))
    assert state is not None, key
    return state
