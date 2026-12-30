"""Binary sensor for the SINAC integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)

from .entity import SinacEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import SinacConfigEntry

PARALLEL_UPDATES = 0

# A recommendation that recommends nothing.
FIT_TEXT = "agua apta para el consumo"

RECOMMENDATION = BinarySensorEntityDescription(
    key="recommendation", translation_key="recommendation"
)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: SinacConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensor."""
    async_add_entities([SinacRecommendation(entry.runtime_data, RECOMMENDATION, "recommendation")])


class SinacRecommendation(SinacEntity, BinarySensorEntity):
    """Whether the health authority publishes a recommendation for the network."""

    _unrecorded_attributes = frozenset({"official_text", "incidents"})

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether there is a recommendation."""
        if self.report is None:
            return None
        text = self.report.recommendation
        return text is not None and text.casefold().rstrip(".") != FIT_TEXT

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the official texts, complete."""
        if self.report is None:
            return None
        return {
            "official_text": self.report.recommendation,
            "incidents": self.report.incidents,
        }
