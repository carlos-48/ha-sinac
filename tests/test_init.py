"""Tests for the checks: startup, schedule, failures and Repairs."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CoreState
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from sinac import (
    SinacConnectionError,
    SinacNotFoundError,
    SinacResponseError,
    SinacUnavailableError,
)

from custom_components.sinac.const import DOMAIN

from .common import SOON, advance, entity_id, set_up, state_of
from .conftest import CARPESA, ENTRY_DATA, NETWORKS, NOW, load_report

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


def _issues(hass: HomeAssistant) -> set[str]:
    return {issue.translation_key or "" for issue in ir.async_get(hass).issues.values()}


async def test_startup_never_waits_for_sinac(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    release = asyncio.Event()

    async def slow(*_: Any) -> Any:
        await release.wait()
        return load_report("valencia")

    client.get_report.side_effect = slow
    hass.set_state(CoreState.starting)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    # Not even in the background until some minutes later.
    await advance(hass, frozen, timedelta(seconds=50))
    client.get_report.assert_not_called()
    hass.set_state(CoreState.running)
    frozen.tick(timedelta(minutes=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    client.get_report.assert_awaited_once()
    assert state_of(hass, entry, "045").state == "unknown"
    release.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert float(state_of(hass, entry, "045").state) == 0.8


async def test_restart_shows_the_stored_report_without_requests(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    before = state_of(hass, entry, "latest_analysis")
    client.reset_mock()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    after = state_of(hass, entry, "latest_analysis")
    assert (after.state, after.attributes) == (before.state, before.attributes)
    await advance(hass, frozen, 23 * HOUR)
    client.get_report.assert_not_called()
    await advance(hass, frozen, HOUR + SOON)
    client.get_report.assert_awaited_once()
    # The last analysis is the same: its detail is not requested again.
    client.get_bulletin.assert_not_called()


@pytest.mark.parametrize(("seconds", "days"), [(59, 1), (187, 3)])
async def test_slow_networks_are_checked_less(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    seconds: int,
    days: int,
) -> None:
    times = iter([0, seconds])
    monkeypatch.setattr("custom_components.sinac.coordinator.monotonic", lambda: next(times))
    await set_up(hass, entry, frozen)
    data = entry.runtime_data.data
    assert data.report_seconds == seconds
    assert data.next_check - data.checked_at == days * DAY


async def test_failure_keeps_the_last_report(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await set_up(hass, entry, frozen)
    checked = state_of(hass, entry, "last_check").state
    client.get_report.side_effect = SinacConnectionError("no answer")
    await advance(hass, frozen, DAY + SOON)
    # Retries after 1, 6, 12 and then every 24 hours.
    for hours in (1, 6, 12, 24, 24):
        calls = client.get_report.await_count
        await advance(hass, frozen, hours * HOUR - 2 * SOON)
        assert client.get_report.await_count == calls
        await advance(hass, frozen, 3 * SOON)
        assert client.get_report.await_count == calls + 1
    assert float(state_of(hass, entry, "045").state) == 0.8
    assert state_of(hass, entry, "last_check").state == checked
    assert caplog.text.count("no answer") == 1
    assert _issues(hass) == set()
    client.get_networks.assert_not_called()

    client.get_report.side_effect = None
    await advance(hass, frozen, DAY + SOON)
    assert state_of(hass, entry, "last_check").state > checked
    assert entry.runtime_data.data.failures == 0


async def test_outage_of_two_weeks(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    client.get_report.side_effect = SinacNotFoundError("empty")
    await set_up(hass, entry, frozen)
    for _ in range(14):
        assert _issues(hass) == set()
        await advance(hass, frozen, DAY + SOON)
    assert _issues(hass) == {"not_responding"}
    client.get_report.side_effect = None
    await advance(hass, frozen, DAY + SOON)
    assert _issues(hass) == set()


async def test_network_no_longer_exists(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    client.get_report.side_effect = SinacUnavailableError("technical problem")
    client.get_networks.return_value = NETWORKS[:1]
    await set_up(hass, entry, frozen)
    await advance(hass, frozen, HOUR + SOON)
    assert _issues(hass) == set()
    client.get_networks.assert_not_called()
    await advance(hass, frozen, 6 * HOUR + SOON)
    assert _issues(hass) == {"network_gone"}


@pytest.mark.parametrize("answer", [NETWORKS, (), SinacConnectionError("x")])
async def test_failure_of_sinac_is_not_a_missing_network(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    answer: Any,
) -> None:
    client.get_report.side_effect = SinacUnavailableError("technical problem")
    client.get_networks.side_effect = [answer]
    await set_up(hass, entry, frozen)
    await advance(hass, frozen, HOUR + SOON)
    await advance(hass, frozen, 6 * HOUR + SOON)
    client.get_networks.assert_awaited_once_with("46250")
    assert _issues(hass) == set()


async def test_website_changed(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    client.get_report.side_effect = SinacResponseError("new page")
    await advance(hass, frozen, DAY + SOON)
    await advance(hass, frozen, HOUR + SOON)
    assert _issues(hass) == set()  # one broken page is not a new website
    await advance(hass, frozen, 6 * HOUR + SOON)
    assert _issues(hass) == {"website_changed"}
    # The notice survives a restart and goes away with the entry.
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _issues(hass) == {"website_changed"}
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert _issues(hass) == set()


async def test_network_without_analyses(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    client.get_report.return_value = replace(load_report("valencia"), bulletins=(), supplies=())
    await set_up(hass, entry, frozen)
    assert _issues(hass) == {"no_analyses"}
    for key in ("latest_analysis", "latest_analysis_date", "localities"):
        assert state_of(hass, entry, key).state == "unknown"
    client.get_bulletin.assert_not_called()


async def test_detail_of_the_analysis_is_optional(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    detail = client.get_bulletin.side_effect
    client.get_bulletin.side_effect = SinacConnectionError("x")
    await set_up(hass, entry, frozen)
    state = state_of(hass, entry, "latest_analysis")
    assert (state.state, state.attributes["sampling_point"]) == ("fit", None)
    client.get_bulletin.side_effect = detail
    await advance(hass, frozen, DAY + SOON)
    state = state_of(hass, entry, "latest_analysis")
    assert state.attributes["sampling_point"] == "FUENTE DE LA PLAZA"


async def test_manual_updates_are_limited(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await async_setup_component(hass, "homeassistant", {})
    await set_up(hass, entry, frozen)

    async def update() -> None:
        await hass.services.async_call(
            "homeassistant",
            "update_entity",
            {"entity_id": entity_id(hass, entry, "045")},
            blocking=True,
        )
        await advance(hass, frozen, timedelta(minutes=1))

    for _ in range(3):
        await update()
    assert client.get_report.await_count == 1
    frozen.tick(HOUR)
    client.get_report.side_effect = SinacConnectionError("x")
    for _ in range(3):
        await update()
    assert client.get_report.await_count == 2
    assert entry.runtime_data.data.failures == 1


async def test_unexpected_error_is_not_repeated_at_once(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    client.get_report.side_effect = RuntimeError("bug")
    await set_up(hass, entry, frozen)
    for _ in range(12):
        await advance(hass, frozen, HOUR)
    assert client.get_report.await_count == 1


async def test_networks_take_turns(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    other = MockConfigEntry(
        domain=DOMAIN, unique_id=str(CARPESA), data={**ENTRY_DATA, "network": CARPESA}
    )
    other.add_to_hass(hass)
    running = most = 0

    async def report(_place: str, network: int) -> Any:
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        running -= 1
        return load_report("carpesa" if network == CARPESA else "valencia")

    client.get_report.side_effect = report
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert other.state is ConfigEntryState.LOADED
    await advance(hass, frozen, SOON)
    assert client.get_report.await_count == 2
    assert most == 1


async def test_unload_and_remove_during_a_request(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await set_up(hass, entry, frozen)
    key = f"{DOMAIN}.{entry.entry_id}"
    assert key in hass_storage
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def endless(*_: Any) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    client.get_report.side_effect = endless
    frozen.tick(DAY + SOON)
    async_fire_time_changed(hass)
    await started.wait()
    await hass.config_entries.async_remove(entry.entry_id)
    await cancelled.wait()
    await hass.async_block_till_done()
    assert key not in hass_storage


@pytest.mark.parametrize("state", [{}, {"report": 1}, None])
async def test_unreadable_storage_is_ignored(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    state: Any,
) -> None:
    hass_storage[f"{DOMAIN}.{entry.entry_id}"] = {
        "version": 1,
        "minor_version": 1,
        "key": f"{DOMAIN}.{entry.entry_id}",
        "data": {"network": "46250/187", "state": state},
    }
    await set_up(hass, entry, frozen)
    client.get_report.assert_awaited_once()
    assert float(state_of(hass, entry, "045").state) == 0.8


@pytest.mark.parametrize(
    ("seconds", "error", "expected"),
    [(5, None, 31), (187, None, 11), (5, SinacUnavailableError("x"), 34)],
)
async def test_requests_in_a_month(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    seconds: int,
    error: Exception | None,
    expected: int,
) -> None:
    clock = 0

    def monotonic() -> int:
        nonlocal clock
        clock += seconds
        return clock

    monkeypatch.setattr("custom_components.sinac.coordinator.monotonic", monotonic)
    client.get_report.side_effect = error
    await set_up(hass, entry, frozen)
    while frozen() - NOW.replace(tzinfo=None) < 30 * DAY:
        await advance(hass, frozen, HOUR + SOON)
    assert expected - 3 <= client.get_report.await_count <= expected
    assert client.get_bulletin.await_count <= 1
