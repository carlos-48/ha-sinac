"""Diagnostics for the SINAC integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import SinacConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,  # noqa: ARG001
    entry: SinacConfigEntry,
) -> dict[str, Any]:
    """Return the state of the checks, without anything that tells where the user lives."""
    state = entry.runtime_data.data
    report = state.report
    data = state.to_dict()
    for key in ("report", "bulletin_id", "sampling_point"):
        del data[key]
    return {
        "checks": data,
        "has_sampling_point": state.sampling_point is not None,
        "report": None
        if report is None
        else {
            "supplies": len(report.supplies),
            "origins": len(report.origins),
            "treatments": len(report.treatments),
            "has_recommendation": report.recommendation is not None,
            "has_incidents": report.incidents is not None,
            "bulletins": [
                {
                    "kind": item.kind.value,
                    "sampled_on": item.sampled_on.isoformat(),
                    "rating": item.rating.value,
                }
                for item in report.bulletins
            ],
            "parameters": {
                item.code: {
                    "value": item.value,
                    "unit": item.unit,
                    "sampled_on": item.sampled_on.isoformat() if item.sampled_on else None,
                }
                for item in report.parameters.values()
            },
        },
    }
