"""Tests for the previous analyses."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.const import CONF_UNIT_OF_MEASUREMENT
from homeassistant.core import CoreState
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import async_wait_recording_done
from sinac import Measurement, SinacConnectionError

from custom_components.sinac.const import DOMAIN

from .common import SOON, advance, entity_id, set_up
from .conftest import detail, load_report

if TYPE_CHECKING:
    from collections.abc import Generator
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry
    from sinac import BulletinDetail

DAY = timedelta(days=1)
STORE = f"{DOMAIN}.{{}}.history"


@pytest.fixture
async def mock_recorder_before_hass(async_test_recorder: Any) -> None:
    """Prepare the database before Home Assistant, as its plugin requires."""


@pytest.fixture(autouse=True)
def no_pause() -> Generator[None]:
    """Do not wait between requests."""
    with patch("custom_components.sinac.history.HISTORY_PAUSE_SECONDS", 0):
        yield


@pytest.fixture(autouse=True)
def bulletins(recorder_mock: Any, client: MagicMock) -> dict[int, BulletinDetail]:
    """Return the detail of every analysis of the report, with some results."""
    details = {}
    for item in load_report("valencia").bulletins:
        details[item.id] = replace(
            detail(item.id),
            sampled_on=item.sampled_on,
            measurements=(
                Measurement(name="Sulfato", value=float(item.id % 100), unit="mg/L"),
                Measurement(name="Conductividad", value=1000.0, unit="µS/cm a 20ºC"),
                Measurement(name="I: Dureza (º franceses)", value=42.0, unit="ºf"),
                Measurement(name="Cloroformo CAS 67-66-3", value=3.0, unit="µg/L"),
            ),
        )
    client.get_bulletin.side_effect = lambda _place, _network, bulletin: details[bulletin]
    return details


async def _rows(hass: HomeAssistant, statistic_id: str) -> dict[date, Any]:
    await async_wait_recording_done(hass)
    found = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.utc_from_timestamp(0),
        None,
        {statistic_id},
        "hour",
        None,
        {"mean", "min", "max"},
    )
    rows = {}
    for row in found.get(statistic_id, []):
        start = dt_util.as_local(dt_util.utc_from_timestamp(row["start"]))
        assert start.hour == 12
        rows[start.date()] = (row["mean"], row["min"], row["max"])
    return rows


def _enable(hass: HomeAssistant, entry: MockConfigEntry, *keys: str) -> None:
    registry = er.async_get(hass)
    for key in keys:
        registry.async_update_entity(entity_id(hass, entry, key), disabled_by=None)


async def test_first_start_fills_the_statistics(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    bulletins: dict[int, BulletinDetail],
) -> None:
    await set_up(hass, entry, frozen)
    await advance(hass, frozen, SOON)
    # The last analysis is also requested with the report, for its sampling point.
    assert client.get_bulletin.await_count == len(bulletins) + 1
    days = {item.sampled_on for item in bulletins.values()}

    conductivity = await _rows(hass, entity_id(hass, entry, "047"))
    assert conductivity == dict.fromkeys(days, (1000, 1000, 1000))
    # The report has a value of another day that is not in the list of analyses.
    hardness = await _rows(hass, entity_id(hass, entry, "065"))
    assert hardness == dict.fromkeys(days | {date(2026, 6, 16)}, (420, 420, 420))

    # The sensors that are enabled later get the same values, without new requests.
    _enable(hass, entry, "053", "hardness_french")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, frozen, SOON)
    assert client.get_bulletin.await_count == len(bulletins) + 1
    french = await _rows(hass, entity_id(hass, entry, "hardness_french"))
    assert french[date(2026, 12, 14)] == pytest.approx((42, 42, 42))
    values = [
        item.measurements[0].value or 0
        for item in bulletins.values()
        if item.sampled_on == date(2026, 12, 14)
    ]
    assert len(values) == 5
    sulfate = await _rows(hass, entity_id(hass, entry, "053"))
    expected = (sum(values) / len(values), min(values), max(values))
    assert sulfate[date(2026, 12, 14)] == pytest.approx(expected)

    # New analyses are not downloaded, and a restart does not repeat anything.
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, frozen, 2 * DAY)
    assert client.get_bulletin.await_count == len(bulletins) + 1


async def test_download_continues_after_a_failure(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    bulletins: dict[int, BulletinDetail],
) -> None:
    broken = min(bulletins, key=lambda item: (bulletins[item].sampled_on, item))
    failing = True

    async def answer(_place: str, _network: int, bulletin: int) -> BulletinDetail:
        if failing and bulletin == broken:
            raise SinacConnectionError("no answer")
        return bulletins[bulletin]

    client.get_bulletin.side_effect = answer
    await set_up(hass, entry, frozen)
    await advance(hass, frozen, SOON)
    history = entry.runtime_data.history
    assert broken in history.data.pending
    assert history.data.failures == 1
    # What has arrived is already in the charts.
    assert len(await _rows(hass, entity_id(hass, entry, "047"))) > 1

    # Without a report from SINAC it does not insist.
    client.get_report.side_effect = SinacConnectionError("no answer")
    await advance(hass, frozen, DAY + SOON)
    await advance(hass, frozen, SOON)
    assert history.data.failures == 1

    client.get_report.side_effect = None
    for failures in (2, 0):
        await advance(hass, frozen, DAY + SOON)
        await advance(hass, frozen, SOON)
        assert history.data.failures == failures
    # The analysis that always fails is left out.
    assert broken not in history.data.pending
    await advance(hass, frozen, DAY + SOON)
    await advance(hass, frozen, SOON)
    assert history.data.pending == []


async def test_restart_continues_after_home_assistant_starts(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    bulletins: dict[int, BulletinDetail],
) -> None:
    await set_up(hass, entry, frozen)
    # Reloaded before the download starts, as when enabling the sensors.
    await hass.config_entries.async_unload(entry.entry_id)
    await advance(hass, frozen, SOON)
    assert client.get_bulletin.await_count == 1

    hass.set_state(CoreState.starting)
    await hass.config_entries.async_setup(entry.entry_id)
    await advance(hass, frozen, SOON)
    hass.set_state(CoreState.running)
    hass.bus.async_fire("homeassistant_started")
    await hass.async_block_till_done()
    await advance(hass, frozen, SOON)
    assert client.get_bulletin.await_count == 1
    await advance(hass, frozen, timedelta(seconds=600))
    assert client.get_bulletin.await_count == len(bulletins) + 1


@pytest.mark.parametrize(("unit", "value"), [("mS/cm", 1), ("\u03bcS/cm", 1000)])
async def test_unit_chosen_by_the_user(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    unit: str,
    value: float,
) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    conductivity = entity_id(hass, entry, "047")
    er.async_get(hass).async_update_entity_options(
        conductivity, "sensor", {CONF_UNIT_OF_MEASUREMENT: unit}
    )
    await advance(hass, frozen, SOON)
    await advance(hass, frozen, SOON)
    rows = await _rows(hass, conductivity)
    assert rows[date(2026, 12, 14)] == pytest.approx((value, value, value))


async def test_another_network_starts_again(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
) -> None:
    await set_up(hass, entry, frozen)
    await advance(hass, frozen, SOON)
    conductivity = entity_id(hass, entry, "047")
    assert date(2026, 5, 4) in await _rows(hass, conductivity)

    other = load_report("carpesa")
    client.get_report.return_value = other
    dates = {item.id: item.sampled_on for item in other.bulletins}
    result = Measurement(name="Conductividad", value=700.0, unit="µS/cm a 20ºC")
    client.get_bulletin.side_effect = lambda _place, _network, bulletin: replace(
        detail(bulletin), sampled_on=dates[bulletin], measurements=(result,)
    )
    hass.config_entries.async_update_entry(entry, data=dict(entry.data) | {"network": 9492})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, frozen, SOON)
    await advance(hass, frozen, SOON)
    rows = await _rows(hass, conductivity)
    assert date(2026, 5, 4) not in rows
    assert rows == dict.fromkeys(set(dates.values()), (700, 700, 700))


async def test_network_without_analyses_and_removal(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    client.get_report.return_value = replace(load_report("valencia"), bulletins=(), parameters={})
    await set_up(hass, entry, frozen)
    await advance(hass, frozen, SOON)
    history = entry.runtime_data.history.data
    assert history.to_dict()["pending"] is None
    client.get_bulletin.assert_not_called()

    client.get_report.return_value = load_report("valencia")
    await advance(hass, frozen, DAY + SOON)
    await advance(hass, frozen, SOON)
    assert history.to_dict()["pending"] == []
    assert STORE.format(entry.entry_id) in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert STORE.format(entry.entry_id) not in hass_storage
