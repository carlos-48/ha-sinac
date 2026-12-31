"""Tests for the button."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.exceptions import HomeAssistantError
from sinac import SinacConnectionError

from .common import advance, entity_id, set_up, state_of
from .conftest import load_report

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

MINUTE = timedelta(minutes=1)


async def _press(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id(hass, entry, "refresh")}, blocking=True
    )


async def test_press_does_not_wait_for_sinac(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    checked = state_of(hass, entry, "last_check").state
    release = asyncio.Event()

    async def slow(*_: Any) -> Any:
        await release.wait()
        return load_report("carpesa")

    client.get_report.side_effect = slow
    frozen.tick(11 * MINUTE)  # less than the hour that other updates wait
    await _press(hass, entry)
    assert client.get_report.await_count == 2
    with pytest.raises(HomeAssistantError) as error:
        await _press(hass, entry)
    assert error.value.translation_key == "already_checking"

    release.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert client.get_report.await_count == 2
    assert float(state_of(hass, entry, "026").state) == 67
    assert state_of(hass, entry, "last_check").state > checked


async def test_press_again_too_soon(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    frozen.tick(3 * MINUTE)
    with pytest.raises(HomeAssistantError) as error:
        await _press(hass, entry)
    assert error.value.translation_key == "checked_recently"
    assert error.value.translation_placeholders == {"minutes": "7"}
    assert client.get_report.await_count == 1


async def test_failed_press_keeps_the_data_and_the_schedule(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    client.get_report.side_effect = SinacConnectionError("no answer")
    frozen.tick(11 * MINUTE)
    await _press(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert float(state_of(hass, entry, "045").state) == 0.8
    assert entry.runtime_data.data.failures == 1
    assert client.get_report.await_count == 2
    await advance(hass, frozen, 59 * MINUTE)
    assert client.get_report.await_count == 2
    await advance(hass, frozen, 2 * MINUTE)
    assert client.get_report.await_count == 3


async def test_press_before_the_first_check(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _press(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert float(state_of(hass, entry, "045").state) == 0.8
    # The automatic check that was waiting does not ask again.
    await advance(hass, frozen, MINUTE)
    assert client.get_report.await_count == 1
