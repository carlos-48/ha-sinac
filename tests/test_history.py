"""Tests for the previous analyses."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    async_list_statistic_ids,
    statistics_during_period,
)
from homeassistant.const import CONF_UNIT_OF_MEASUREMENT
from homeassistant.core import CoreState
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import async_wait_recording_done
from sinac import Measurement, SinacConnectionError

from custom_components.sinac.const import DOMAIN

from .common import SOON, advance, entity_id, set_up, state_of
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
    assert history.to_dict()["pending"] == []
    client.get_bulletin.assert_not_called()

    client.get_report.return_value = load_report("valencia")
    await advance(hass, frozen, DAY + SOON)
    await advance(hass, frozen, SOON)
    assert history.to_dict()["pending"] == []
    assert STORE.format(entry.entry_id) in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert STORE.format(entry.entry_id) not in hass_storage


async def _all_rows(hass: HomeAssistant, statistic_id: str) -> dict[datetime, Any]:
    """Return the mean of every hour in the statistics."""
    await async_wait_recording_done(hass)
    found = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.utc_from_timestamp(0),
        None,
        {statistic_id},
        "hour",
        None,
        {"mean"},
    )
    return {
        dt_util.as_local(dt_util.utc_from_timestamp(row["start"])): row["mean"]
        for row in found.get(statistic_id, [])
    }


async def _record(
    hass: HomeAssistant, statistic_id: str, start: datetime, hours: int, value: float
) -> None:
    """Write some hours as the recorder does."""
    (known,) = await async_list_statistic_ids(hass, {statistic_id})
    async_import_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.ARITHMETIC,
            has_sum=False,
            name=None,
            source="recorder",
            statistic_id=statistic_id,
            unit_class=known["unit_class"],
            unit_of_measurement=known["statistics_unit_of_measurement"],
        ),
        [
            StatisticData(start=start + timedelta(hours=hour), mean=value, min=value, max=value)
            for hour in range(hours)
        ],
    )
    await async_wait_recording_done(hass)


def _publish(
    client: MagicMock,
    bulletins: dict[int, BulletinDetail],
    samples: dict[int, tuple[date, float]],
    last: tuple[date, float],
) -> None:
    """Add analyses to the report of the network."""
    report = client.get_report.return_value
    template = report.bulletins[0]
    for number, (day, value) in samples.items():
        result = Measurement(name="Conductividad", value=value, unit="µS/cm a 20ºC")
        bulletins[number] = replace(detail(number), sampled_on=day, measurements=(result,))
    new = tuple(
        replace(template, id=number, sampled_on=day) for number, (day, _) in samples.items()
    )
    parameters = dict(report.parameters)
    parameters["047"] = replace(parameters["047"], sampled_on=last[0], value=last[1])
    client.get_report.return_value = replace(
        report, bulletins=new + report.bulletins, parameters=parameters
    )


async def test_new_analysis_goes_to_the_day_of_its_sample(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    bulletins: dict[int, BulletinDetail],
) -> None:
    await set_up(hass, entry, frozen)
    await advance(hass, frozen, SOON)
    conductivity = entity_id(hass, entry, "047")
    await advance(hass, frozen, timedelta(hours=2))
    before = client.get_bulletin.await_count
    today = dt_util.start_of_local_day()

    # The recorder writes the old value for ten days.
    await _record(hass, conductivity, today, 240, 1000)
    frozen.move_to(today + timedelta(days=10, minutes=30))
    third, fifth = (today.date() + timedelta(days=days) for days in (3, 5))
    _publish(client, bulletins, {91: (third, 700.0), 92: (third, 900.0)}, (third, 900.0))
    await advance(hass, frozen, SOON)
    await advance(hass, frozen, SOON)
    # Each new analysis once, and the last one also with the report.
    assert client.get_bulletin.await_count == before + 3

    rows = await _all_rows(hass, conductivity)
    for start, mean in rows.items():
        if start >= today:
            day = start.date()
            assert mean == (1000 if day < third else 800 if day == third else 900), start
    noon = await _rows_at_noon(hass, conductivity, third)
    assert noon == pytest.approx((800, 700, 900))

    # The hour of the change is written later with a mixture, and is corrected.
    change = today + timedelta(days=10)
    await _record(hass, conductivity, change, 1, 950)
    await advance(hass, frozen, timedelta(hours=1))
    assert (await _all_rows(hass, conductivity))[change] == 900

    # An older sample that is published later only changes the days until the next one.
    await _record(hass, conductivity, change + timedelta(hours=1), 47, 900)
    frozen.move_to(today + timedelta(days=12, minutes=30))
    second = today.date() + timedelta(days=2)
    _publish(client, bulletins, {93: (second, 0.0)}, (third, 900.0))
    await advance(hass, frozen, SOON)
    await advance(hass, frozen, SOON)
    rows = await _all_rows(hass, conductivity)
    for start, mean in rows.items():
        if start >= today:
            day = start.date()
            expected = (
                1000 if day < second else 0 if day == second else 800 if day == third else 900
            )
            assert mean == expected, start
    assert fifth in {start.date() for start in rows}

    # Once corrected, it does not write again.
    await advance(hass, frozen, timedelta(hours=2))
    with patch("custom_components.sinac.history.async_import_statistics") as write:
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        await advance(hass, frozen, SOON)
        write.assert_not_called()


async def _rows_at_noon(
    hass: HomeAssistant, statistic_id: str, day: date
) -> tuple[float, float, float]:
    found = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.start_of_local_day(day) + timedelta(hours=12),
        dt_util.start_of_local_day(day) + timedelta(hours=13),
        {statistic_id},
        "hour",
        None,
        {"mean", "min", "max"},
    )
    (row,) = found[statistic_id]
    return row["mean"] or 0, row["min"] or 0, row["max"] or 0


async def test_update_from_the_first_version_with_history(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    bulletins: dict[int, BulletinDetail],
    hass_storage: dict[str, Any],
) -> None:
    await set_up(hass, entry, frozen)
    await advance(hass, frozen, SOON)
    await advance(hass, frozen, timedelta(hours=2))
    before = client.get_bulletin.await_count
    await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORE.format(entry.entry_id)]["data"]["data"]
    values = stored["values"]
    del stored["known"], stored["written"], stored["changed_at"]
    stored["imported"] = ["047"]

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, frozen, SOON)
    # Nothing is downloaded or counted twice.
    assert client.get_bulletin.await_count == before
    history = entry.runtime_data.history.data
    assert set(history.known) == set(bulletins)
    assert history.values == values
    await advance(hass, frozen, timedelta(hours=2))
    assert "047" in history.written


async def test_sensor_uses_a_newer_analysis_than_the_report(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    bulletins: dict[int, BulletinDetail],
    hass_storage: dict[str, Any],
) -> None:
    # The report has 420 mg/L of June, and the analyses of December are newer.
    french = Measurement(name="I: Dureza (º franceses)", value=43.5, unit="ºf")
    for number, item in bulletins.items():
        bulletins[number] = replace(item, measurements=(french,))
    await set_up(hass, entry, frozen)
    assert state_of(hass, entry, "065").state == "420"
    await advance(hass, frozen, SOON)
    state = state_of(hass, entry, "065")
    assert state.state == "435"
    assert state.attributes["sampled_on"] == date(2026, 12, 14)
    assert state.attributes["laboratory"] is None

    # Version 2026.12.4 left hours with the value of the report after correcting others.
    await advance(hass, frozen, timedelta(hours=2))
    hardness = entity_id(hass, entry, "065")
    await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORE.format(entry.entry_id)]["data"]["data"]
    assert stored["written"]
    del stored["changed_at"]
    today = dt_util.start_of_local_day()
    await _record(hass, hardness, today, 3, 420)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert state_of(hass, entry, "065").state == "435"
    await advance(hass, frozen, SOON)
    rows = await _all_rows(hass, hardness)
    assert {rows[today + timedelta(hours=hour)] for hour in range(3)} == {435}
    assert not entry.runtime_data.history.data.written
    await advance(hass, frozen, timedelta(hours=2))
    assert "065" in entry.runtime_data.history.data.written
