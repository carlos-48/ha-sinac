"""Button for the SINAC integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory

from .entity import SinacEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import SinacConfigEntry

PARALLEL_UPDATES = 0

REFRESH = ButtonEntityDescription(
    key="refresh", translation_key="refresh", entity_category=EntityCategory.DIAGNOSTIC
)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: SinacConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([SinacRefreshButton(entry.runtime_data, REFRESH, "refresh")])


class SinacRefreshButton(SinacEntity, ButtonEntity):
    """Ask SINAC for new data now."""

    @override
    async def async_press(self) -> None:
        """Start the request, without waiting for the answer."""
        self.coordinator.async_force_refresh()
