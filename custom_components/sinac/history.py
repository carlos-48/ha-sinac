"""Analyses of a network, in the statistics of the day of their sample."""

from __future__ import annotations

import asyncio
import logging
import random
from bisect import bisect_right
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, time, timedelta
from math import isclose
from statistics import fmean
from typing import TYPE_CHECKING, Any

from homeassistant.components.recorder import DOMAIN as RECORDER_DOMAIN
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    UNIT_CLASS_TO_UNIT_CONVERTER,
    async_import_statistics,
    async_list_statistic_ids,
    statistics_during_period,
)
from homeassistant.core import CoreState, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from sinac import SinacError

from .const import (
    CONF_MUNICIPALITY,
    CONF_NETWORK,
    DOMAIN,
    HISTORY_ATTEMPTS,
    HISTORY_BUSY_SECONDS,
    HISTORY_PAUSE_SECONDS,
    HISTORY_SETTLE_MINUTES,
    HISTORY_WAKE_SECONDS,
    STARTUP_DELAY_SECONDS,
)

if TYPE_CHECKING:
    from homeassistant.components.recorder.statistics import StatisticsRow
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

    from .coordinator import SinacCoordinator
    from .sensor import SinacParameterSensor

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1


@dataclass(slots=True, kw_only=True)
class HistoryData:
    """Progress of the download and the values, kept between restarts."""

    known: list[int] = field(default_factory=list)
    """Analyses that have been seen in a report."""
    pending: list[int] = field(default_factory=list)
    """Analyses to download."""
    failures: int = 0
    """Times in a row that the first pending analysis failed."""
    values: dict[str, dict[str, list[float]]] = field(default_factory=dict)
    """Values by parameter code and day."""
    written: dict[str, dict[str, float]] = field(default_factory=dict)
    """Mean by sensor and day that is already in the statistics."""
    changed_at: str | None = None
    """Last time that the analyses could change the state of a sensor."""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable copy."""
        return asdict(self)


def _noon(day: date) -> datetime:
    return datetime.combine(day, time(12), dt_util.get_default_time_zone())


def _store(hass: HomeAssistant, entry: ConfigEntry) -> Store[dict[str, Any]]:
    return Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}.history")


async def async_remove_history(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete the stored values. The statistics belong to the user and stay."""
    await _store(hass, entry).async_remove()


class SinacHistory:
    """Download the analyses listed in the reports and fill the statistics.

    An analysis is published days or weeks after its sample. Meanwhile, the recorder
    writes the previous value every hour, so those hours are corrected afterwards.
    """

    def __init__(self, hass: HomeAssistant, coordinator: SinacCoordinator) -> None:
        """Initialize the history."""
        self.hass = hass
        self.data = HistoryData()
        self._coordinator = coordinator
        self._entry = coordinator.config_entry
        self._municipality: str = self._entry.data[CONF_MUNICIPALITY]
        self._network_id: int = self._entry.data[CONF_NETWORK]
        self._store = _store(hass, self._entry)
        self._sensors: dict[str, SinacParameterSensor] = {}
        self._ready = False
        self._timer: CALLBACK_TYPE | None = None
        self._due: datetime | None = None
        self._task: asyncio.Task[None] | None = None

    async def async_setup(self) -> None:
        """Load the progress and continue in the background."""
        if RECORDER_DOMAIN not in self.hass.config.components:
            return
        stored = await self._store.async_load()
        if stored is not None and stored["network"] == self._network_id:
            self.data = self._load(stored["data"])
        elif stored is not None:
            # The entities are the same, but their statistics are of another network.
            registry = er.async_get(self.hass)
            get_instance(self.hass).async_clear_statistics(
                [
                    item.entity_id
                    for item in er.async_entries_for_config_entry(registry, self._entry.entry_id)
                    if item.domain == "sensor"
                ]
            )
            await self._async_save()
        self._entry.async_on_unload(self._cancel_timer)
        self._entry.async_on_unload(self._coordinator.async_add_listener(self._wake))
        delay = HISTORY_WAKE_SECONDS
        if self.hass.state is not CoreState.running:
            delay = random.randint(*STARTUP_DELAY_SECONDS)  # noqa: S311

        @callback
        def started(_: HomeAssistant) -> None:
            self._ready = True
            self._wake(delay)

        self._entry.async_on_unload(async_at_started(self.hass, started))

    def _load(self, stored: dict[str, Any]) -> HistoryData:
        if "changed_at" in stored:
            return HistoryData(**stored)
        now = dt_util.utcnow().isoformat()
        if "known" in stored:
            # In version 2026.12.4 the sensors ignored the analyses: correct those hours.
            return replace(HistoryData(**stored), written={}, changed_at=now)
        # Version 2026.12.3 only downloaded the analyses of the first report.
        data = HistoryData(
            pending=stored["pending"] or [],
            failures=stored["failures"],
            values=stored["values"],
            changed_at=now,
        )
        days = {day for values in data.values.values() for day in values}
        report = self._coordinator.data.report
        data.known = data.pending + [
            item.id
            for item in (report.bulletins if report else ())
            if item.id not in data.pending and item.sampled_on.isoformat() in days
        ]
        return data

    async def _async_save(self) -> None:
        await self._store.async_save({"network": self._network_id, "data": self.data.to_dict()})

    @callback
    def async_add_sensor(self, sensor: SinacParameterSensor) -> CALLBACK_TYPE:
        """Fill the statistics of a sensor, now or when the values arrive."""
        key = sensor.entity_description.key
        self._sensors[key] = sensor
        self._wake()

        @callback
        def remove() -> None:
            del self._sensors[key]

        return remove

    @callback
    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer()
            self._timer = None

    @callback
    def _wake(self, delay: float = HISTORY_WAKE_SECONDS) -> None:
        """Continue in a moment, when the new sensors have a state."""
        due = dt_util.utcnow() + timedelta(seconds=delay)
        if not self._ready or (self._timer and self._due and self._due <= due):
            return
        self._cancel_timer()
        self._due = due

        @callback
        def run(_: datetime) -> None:
            self._timer = None
            if self._task is not None and not self._task.done():
                self._wake(HISTORY_BUSY_SECONDS)
            else:
                self._task = self._entry.async_create_background_task(
                    self.hass, self._async_run(), f"{DOMAIN}_history"
                )

        self._timer = async_call_later(self.hass, delay, run)

    async def _async_run(self) -> None:
        report = self._coordinator.data.report
        if report is None:
            return
        newest_first = sorted(report.bulletins, key=lambda item: item.sampled_on, reverse=True)
        if new := [item.id for item in newest_first if item.id not in self.data.known]:
            self.data.known += new
            self.data.pending = new + self.data.pending
            await self._async_save()
        while self.data.pending and self._coordinator.last_update_success:
            if not await self._async_download(self.data.pending[0]):
                break  # it continues after the next check
        await self._async_import()

    async def _async_download(self, bulletin_id: int) -> bool:
        """Keep the values of one analysis. Return whether SINAC answered."""
        data = self.data
        async with self._coordinator.turn:
            await asyncio.sleep(HISTORY_PAUSE_SECONDS)
            try:
                detail = await self._coordinator.client.get_bulletin(
                    self._municipality, self._network_id, bulletin_id
                )
            except SinacError as err:
                _LOGGER.debug("Could not read a previous analysis: %s", err)
                detail = None
        report = self._coordinator.data.report
        if detail is None or report is None:
            data.failures += 1
        else:
            day = detail.sampled_on.isoformat()
            for code, value in report.official_values(detail).items():
                data.values.setdefault(code, {}).setdefault(day, []).append(value)
            data.changed_at = dt_util.utcnow().isoformat()
            for sensor in self._sensors.values():
                sensor.async_write_ha_state()
        if detail is not None or data.failures >= HISTORY_ATTEMPTS:
            data.failures = 0
            data.pending = [item for item in data.pending if item != bulletin_id]
        await self._async_save()
        return detail is not None

    def newest(self, code: str) -> tuple[date, float] | None:
        """Return the day and the mean of the newest analysis with a parameter.

        SINAC does not always update the last value of the report. For example, the
        hardness in French degrees of an analysis is not in the report.
        """
        days = self.data.values.get(code)
        if not days:
            return None
        day = max(days)
        return date.fromisoformat(day), fmean(days[day])

    def _days(self, code: str) -> dict[date, list[float]]:
        """Return the values of a parameter by day.

        The report has a last value for every parameter, sometimes of an analysis that
        it does not list.
        """
        days = {
            date.fromisoformat(day): values
            for day, values in self.data.values.get(code, {}).items()
        }
        report = self._coordinator.data.report
        last = report.parameters.get(code) if report else None
        if last is not None and last.sampled_on and last.official_value is not None:
            days.setdefault(last.sampled_on, [last.official_value])
        return days

    async def _async_import(self) -> None:
        changed_at = self._coordinator.data.checked_at or dt_util.utcnow()
        if self.data.changed_at is not None:
            changed_at = max(changed_at, datetime.fromisoformat(self.data.changed_at))
        # The hour in which the value changed has a mixture of both until it is corrected.
        settled = changed_at.replace(
            minute=HISTORY_SETTLE_MINUTES, second=0, microsecond=0
        ) + timedelta(hours=1)
        wait = (settled - dt_util.utcnow()).total_seconds()
        changed = False
        for key in sorted(self._sensors):
            sensor = self._sensors.get(key)
            if sensor is None:
                continue
            means = await self._async_import_sensor(sensor)
            changed = changed or bool(means)
            if means and wait <= 0:
                self.data.written.setdefault(key, {}).update(means)
        if changed and wait > 0:
            self._wake(wait)
        elif changed:
            await self._async_save()

    async def _async_import_sensor(self, sensor: SinacParameterSensor) -> dict[str, float]:
        """Write the new values in the statistics of a sensor and return their means."""
        description = sensor.entity_description
        days = self._days(description.info.code)
        written = self.data.written.get(description.key, {})
        limit = dt_util.utcnow() - timedelta(hours=2)
        means = {
            day: mean
            for day, values in days.items()
            if (mean := fmean(values)) != written.get(day.isoformat()) and _noon(day) <= limit
        }
        found = await async_list_statistic_ids(self.hass, {sensor.entity_id})
        if not means or not found:  # nothing new, or the recorder ignores the sensor
            return {}
        unit, unit_class = found[0]["statistics_unit_of_measurement"], found[0]["unit_class"]
        native = sensor.native_unit_of_measurement
        factor = 1 / description.divisor
        if unit != native:
            converter = UNIT_CLASS_TO_UNIT_CONVERTER.get(unit_class)
            if converter is None or not {unit, native} <= converter.VALID_UNITS:
                return {}
            factor *= converter.convert(1, native, unit)
        rows = [
            StatisticData(
                start=_noon(day),
                mean=mean * factor,
                min=min(days[day]) * factor,
                max=max(days[day]) * factor,
            )
            for day, mean in means.items()
        ]
        recorded = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period,
            self.hass,
            dt_util.start_of_local_day(min(means)),
            None,
            {sensor.entity_id},
            "hour",
            {unit_class: unit} if unit_class else None,
            {"mean"},
        )
        rows += self._corrections(description.info.code, days, recorded, sensor.entity_id, factor)
        async_import_statistics(
            self.hass,
            StatisticMetaData(
                mean_type=StatisticMeanType.ARITHMETIC,
                has_sum=False,
                name=None,
                source=RECORDER_DOMAIN,
                statistic_id=sensor.entity_id,
                unit_class=unit_class,
                unit_of_measurement=unit,
            ),
            rows,
        )
        return {day.isoformat(): mean for day, mean in means.items()}

    def _corrections(
        self,
        code: str,
        days: dict[date, list[float]],
        recorded: dict[str, list[StatisticsRow]],
        statistic_id: str,
        factor: float,
    ) -> list[StatisticData]:
        """Return the recorded hours that have the value of an older sample.

        Only the hours that the recorder has written: it fails if it finds others.
        """
        report = self._coordinator.data.report
        last = report.parameters.get(code) if report else None
        samples = sorted(days)
        rows = []
        for row in recorded.get(statistic_id, []):
            start = dt_util.utc_from_timestamp(row["start"])
            day = dt_util.as_local(start).date()
            sample = samples[bisect_right(samples, day) - 1]
            if start == _noon(sample):
                continue
            value = fmean(days[sample])
            if day != sample and last is not None and last.sampled_on == sample:
                # The state of the sensor since then.
                value = value if last.official_value is None else last.official_value
            value *= factor
            if not isclose(row["mean"] or 0, value, rel_tol=1e-6, abs_tol=1e-12):
                rows.append(StatisticData(start=start, mean=value, min=value, max=value))
        return rows
