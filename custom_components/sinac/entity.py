"""Base entity for the SINAC integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    ATTRIBUTION,
    CONF_MUNICIPALITY_NAME,
    CONF_NETWORK_NAME,
    DOMAIN,
    MAX_AGE,
    SINAC_URL,
)
from .coordinator import SinacCoordinator

if TYPE_CHECKING:
    from datetime import date

    from homeassistant.helpers.entity import EntityDescription

    from sinac import NetworkReport


def is_recent(sampled_on: date | None) -> bool:
    """Return whether a sample is new enough to be shown as the current state."""
    return sampled_on is not None and dt_util.now().date() - sampled_on <= MAX_AGE


class SinacEntity(CoordinatorEntity[SinacCoordinator]):
    """An entity of one network."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(
        self, coordinator: SinacCoordinator, description: EntityDescription, unique_key: str
    ) -> None:
        """Initialize the entity.

        The IDs depend on the entry and not on the network, so they survive when the
        user chooses another network.
        """
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{unique_key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            translation_key="network",
            translation_placeholders={"municipality": entry.data[CONF_MUNICIPALITY_NAME]},
            model=entry.data[CONF_NETWORK_NAME],
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=SINAC_URL,
        )

    @property
    def report(self) -> NetworkReport | None:
        """Last report of the network."""
        return self.coordinator.data.report

    @property
    @override
    def available(self) -> bool:
        """Keep the last analysis when SINAC fails: it has its own date."""
        return True
