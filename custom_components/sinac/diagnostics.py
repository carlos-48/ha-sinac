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
    history = entry.runtime_data.history.data
    data = state.to_dict()
    for key in ("report", "bulletin_id", "sampling_point"):
        del data[key]
    return {
        "checks": data,
        "history": {
            "pending": None if history.pending is None else len(history.pending),
            "failures": history.failures,
            "days": {code: len(days) for code, days in history.values.items()},
            "imported": len(history.imported),
        },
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
