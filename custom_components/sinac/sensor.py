"""Sensors for the SINAC integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfConductivity
from homeassistant.core import callback

from sinac import PARAMETERS, ParameterInfo, Rating

from .entity import SinacEntity, is_recent
from .names import place_name

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import date, datetime

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from sinac import Parameter

    from .coordinator import SinacConfigEntry, SinacCoordinator
    from .store import SinacState

PARALLEL_UPDATES = 0

PH = "051"
CONDUCTIVITY = "047"
HARDNESS = "065"
# Always present: E. coli, nitrate, free chlorine, conductivity, pH, turbidity, hardness.
MAIN_PARAMETERS = ("001", "026", "045", CONDUCTIVITY, PH, "054", HARDNESS)

# Units of the royal decree as Home Assistant writes them.
UNITS: dict[str, str | None] = {
    "µg/L": "\u03bcg/L",
    "µS/cm a 20ºC": UnitOfConductivity.MICROSIEMENS_PER_CM,
    "UFC/100 ml": "UFC/100 mL",
    "UFC/1 ml": "UFC/mL",
    "UFP/100 ml": "UFP/100 mL",
    "mg O2 /L": "mg/L",
    "mg Pt-Co/L": "mg/L Pt-Co",
    "Unidades pH": None,
    "In. Dil.": None,
}
DEVICE_CLASSES = {PH: SensorDeviceClass.PH, CONDUCTIVITY: SensorDeviceClass.CONDUCTIVITY}

MAX_STATE_LENGTH = 255


def _latest_rating(state: SinacState) -> str | None:
    latest = state.report.latest if state.report else None
    return latest.rating.value if latest and is_recent(latest.sampled_on) else None


def _latest_date(state: SinacState) -> date | None:
    latest = state.report.latest if state.report else None
    return latest.sampled_on if latest else None


def _newest_data(state: SinacState) -> date | None:
    """Return the date of the newest sample.

    SINAC can publish values of an analysis before it lists the analysis itself.
    """
    if state.report is None:
        return None
    days = [bulletin.sampled_on for bulletin in state.report.bulletins]
    days += [item.sampled_on for item in state.report.parameters.values() if item.sampled_on]
    return max(days, default=None)


def _latest_attributes(state: SinacState) -> dict[str, Any] | None:
    latest = state.report.latest if state.report else None
    if latest is None:
        return None
    return {
        "sampled_on": latest.sampled_on,
        "analysis_type": latest.kind.value,
        "sampling_point": state.sampling_point if state.bulletin_id == latest.id else None,
        "official_text": latest.rating_text,
    }


def _localities(state: SinacState) -> str | None:
    if state.report is None or not state.report.supplies:
        return None
    text = ", ".join(place_name(supply.locality) for supply in state.report.supplies)
    if len(text) > MAX_STATE_LENGTH:
        return f"{text[: MAX_STATE_LENGTH - 1]}…"
    return text


def _localities_attributes(state: SinacState) -> dict[str, Any] | None:
    if state.report is None:
        return None
    return {
        "localities": [
            {
                "name": place_name(supply.locality),
                "population": supply.population,
                "percentage": supply.percentage,
            }
            for supply in state.report.supplies
        ]
    }


def _origin(state: SinacState) -> str | None:
    if state.report is None or not state.report.origins:
        return None
    return ", ".join(state.report.origins)[:MAX_STATE_LENGTH]


@dataclass(frozen=True, kw_only=True)
class SinacSensorDescription(SensorEntityDescription):
    """Describes a sensor about the network."""

    value_fn: Callable[[SinacState], str | date | datetime | None]
    attributes_fn: Callable[[SinacState], dict[str, Any] | None] = lambda _: None


@dataclass(frozen=True, kw_only=True)
class SinacParameterDescription(SensorEntityDescription):
    """Describes a sensor with the last value of a parameter."""

    info: ParameterInfo
    divisor: float = 1


SENSORS = (
    SinacSensorDescription(
        key="latest_analysis",
        translation_key="latest_analysis",
        device_class=SensorDeviceClass.ENUM,
        options=[rating.value for rating in Rating],
        value_fn=_latest_rating,
        attributes_fn=_latest_attributes,
    ),
    SinacSensorDescription(
        key="latest_analysis_date",
        translation_key="latest_analysis_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=_latest_date,
    ),
    SinacSensorDescription(
        key="newest_data",
        translation_key="newest_data",
        device_class=SensorDeviceClass.DATE,
        value_fn=_newest_data,
    ),
    SinacSensorDescription(
        key="localities",
        translation_key="localities",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_localities,
        attributes_fn=_localities_attributes,
    ),
    SinacSensorDescription(
        key="last_check",
        translation_key="last_check",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: state.checked_at,
    ),
    SinacSensorDescription(
        key="operator",
        translation_key="operator",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda state: state.report.operator if state.report else None,
    ),
    SinacSensorDescription(
        key="origin",
        translation_key="origin",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_origin,
    ),
)

PARAMETER_SENSORS = {
    code: SinacParameterDescription(
        key=code,
        translation_key=info.key,
        device_class=DEVICE_CLASSES.get(code),
        native_unit_of_measurement=UNITS.get(info.unit, info.unit),
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0 if code == CONDUCTIVITY else None,
        entity_registry_enabled_default=code in MAIN_PARAMETERS,
        info=info,
    )
    for code, info in PARAMETERS.items()
}
HARDNESS_SENSORS = tuple(
    SinacParameterDescription(
        key=key,
        translation_key=key,
        native_unit_of_measurement=unit,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_registry_enabled_default=False,
        info=PARAMETERS[HARDNESS],
        divisor=divisor,
    )
    # Milligrams of calcium carbonate per litre in one degree.
    for key, unit, divisor in (
        ("hardness_french", "°fH", 10),
        ("hardness_german", "°dH", 17.848),
    )
)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: SinacConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    known = set(MAIN_PARAMETERS)
    async_add_entities(
        [
            *(SinacSensor(coordinator, description) for description in SENSORS),
            *(SinacParameterSensor(coordinator, PARAMETER_SENSORS[code]) for code in known),
            *(SinacParameterSensor(coordinator, item) for item in HARDNESS_SENSORS),
        ]
    )

    @callback
    def add_new_parameters() -> None:
        """Add the other parameters when the network has data of them."""
        report = coordinator.data.report
        new = (report.parameters.keys() if report else set()) & PARAMETER_SENSORS.keys() - known
        if new:
            known.update(new)
            async_add_entities(
                SinacParameterSensor(coordinator, PARAMETER_SENSORS[code]) for code in sorted(new)
            )

    entry.async_on_unload(coordinator.async_add_listener(add_new_parameters))
    add_new_parameters()


class SinacSensor(SinacEntity, SensorEntity):
    """A sensor about the network."""

    entity_description: SinacSensorDescription
    _unrecorded_attributes = frozenset({"localities", "official_text"})

    def __init__(self, coordinator: SinacCoordinator, description: SinacSensorDescription) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description, description.key)

    @property
    @override
    def native_value(self) -> str | date | datetime | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the attributes."""
        return self.entity_description.attributes_fn(self.coordinator.data)


class SinacParameterSensor(SinacEntity, SensorEntity):
    """Last value of a parameter."""

    entity_description: SinacParameterDescription
    _unrecorded_attributes = frozenset({"laboratory", "legal_limit", "legal_minimum", "sinac_code"})

    def __init__(
        self, coordinator: SinacCoordinator, description: SinacParameterDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description, description.key)

    @override
    async def async_added_to_hass(self) -> None:
        """Ask for the previous values."""
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.history.async_add_sensor(self))

    @property
    def _parameter(self) -> Parameter | None:
        if self.report is None:
            return None
        return self.report.parameters.get(self.entity_description.info.code)

    @property
    def _newer(self) -> tuple[date, float] | None:
        """Return the day and the value of an analysis that is newer than the report."""
        newest = self.coordinator.history.newest(self.entity_description.info.code)
        parameter = self._parameter
        if newest is None or parameter is None or parameter.sampled_on is None:
            return None
        return newest if newest[0] > parameter.sampled_on else None

    @property
    @override
    def native_value(self) -> float | None:
        """Return the last value, unless it is too old."""
        parameter = self._parameter
        sampled_on = parameter.sampled_on if parameter else None
        value = parameter.official_value if parameter else None
        if newer := self._newer:
            sampled_on, value = newer
        if value is None or not is_recent(sampled_on):
            return None
        value /= self.entity_description.divisor
        return int(value) if value.is_integer() else value

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the date and the laboratory of the sample, the code and the legal limits."""
        parameter = self._parameter
        if parameter is None:
            return None
        info = self.entity_description.info
        newer = self._newer
        attributes: dict[str, Any] = {
            "sampled_on": newer[0] if newer else parameter.sampled_on,
            "laboratory": None if newer else parameter.laboratory,
            "sinac_code": info.code,
        }
        if info.lower_limit is not None:
            attributes["legal_minimum"] = info.lower_limit
        if info.upper_limit is not None:
            attributes["legal_limit"] = info.upper_limit
        return attributes
