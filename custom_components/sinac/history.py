"""Previous analyses of a network, downloaded once for the charts."""

from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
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
    HISTORY_PAUSE_SECONDS,
    HISTORY_WAKE_SECONDS,
    STARTUP_DELAY_SECONDS,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

    from .coordinator import SinacCoordinator
    from .sensor import SinacParameterSensor

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1


@dataclass(slots=True, kw_only=True)
class HistoryData:
    """Progress of the download and the values, kept between restarts."""

    pending: list[int] | None = None
    """Analyses to download; ``None`` until the first report tells them."""
    failures: int = 0
    """Times in a row that the first pending analysis failed."""
    values: dict[str, dict[str, list[float]]] = field(default_factory=dict)
    """Values by parameter code and day."""
    imported: list[str] = field(default_factory=list)
    """Sensors that already have the values in their statistics."""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable copy."""
        return asdict(self)


def _store(hass: HomeAssistant, entry: ConfigEntry) -> Store[dict[str, Any]]:
    return Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}.history")


async def async_remove_history(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete the stored values. The statistics belong to the user and stay."""
    await _store(hass, entry).async_remove()


class SinacHistory:
    """Download the analyses listed in the first report and fill the statistics.

    The analyses published later are recorded by Home Assistant like any other state.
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
        self._task: asyncio.Task[None] | None = None

    async def async_setup(self) -> None:
        """Load the progress and continue in the background."""
        if RECORDER_DOMAIN not in self.hass.config.components:
            return
        stored = await self._store.async_load()
        if stored is not None and stored["network"] == self._network_id:
            self.data = HistoryData(**stored["data"])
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
        if not self._ready or self._timer is not None:
            return

        @callback
        def run(_: datetime) -> None:
            self._timer = None
            if self._task is None or self._task.done():
                self._task = self._entry.async_create_background_task(
                    self.hass, self._async_run(), f"{DOMAIN}_history"
                )

        self._timer = async_call_later(self.hass, delay, run)

    async def _async_run(self) -> None:
        report = self._coordinator.data.report
        if report is None:
            return
        if self.data.pending is None and report.bulletins:
            newest_first = sorted(report.bulletins, key=lambda item: item.sampled_on, reverse=True)
            self.data.pending = [item.id for item in newest_first]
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
            data.imported = []
        if detail is not None or data.failures >= HISTORY_ATTEMPTS:
            data.failures = 0
            data.pending = [item for item in data.pending or [] if item != bulletin_id]
        await self._async_save()
        return detail is not None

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
        tried: set[str] = set()
        while todo := self._sensors.keys() - tried - set(self.data.imported):
            key = min(todo)
            tried.add(key)
            if await self._async_import_sensor(self._sensors[key]):
                self.data.imported.append(key)
        if tried:
            await self._async_save()

    async def _async_import_sensor(self, sensor: SinacParameterSensor) -> bool:
        """Add the values to the statistics of a sensor, at noon of their day."""
        description = sensor.entity_description
        days = self._days(description.info.code)
        found = await async_list_statistic_ids(self.hass, {sensor.entity_id})
        if not days or not found:  # no data, or the recorder ignores the sensor
            return False
        unit, unit_class = found[0]["statistics_unit_of_measurement"], found[0]["unit_class"]
        native = sensor.native_unit_of_measurement
        factor = 1 / description.divisor
        if unit != native:
            converter = UNIT_CLASS_TO_UNIT_CONVERTER.get(unit_class)
            if converter is None or not {unit, native} <= converter.VALID_UNITS:
                return False
            factor *= converter.convert(1, native, unit)
        zone = dt_util.get_default_time_zone()
        limit = dt_util.utcnow() - timedelta(hours=1)
        rows = [
            StatisticData(
                start=start,
                mean=sum(values) / len(values) * factor,
                min=min(values) * factor,
                max=max(values) * factor,
            )
            for day, values in sorted(days.items())
            if (start := datetime.combine(day, time(12), zone)) <= limit
        ]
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
        return True
