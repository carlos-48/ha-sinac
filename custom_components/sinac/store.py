"""Last report of a network, kept between restarts."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Self

from homeassistant.helpers.storage import Store

from sinac import NetworkReport

from .const import CONF_MUNICIPALITY, CONF_NETWORK, DOMAIN

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1


class Problem(StrEnum):
    """Why the last check failed."""

    UNAVAILABLE = "unavailable"
    WEBSITE_CHANGED = "website_changed"
    NETWORK_GONE = "network_gone"


@dataclass(frozen=True, slots=True, kw_only=True)
class SinacState:
    """Last report and the result of the last checks."""

    report: NetworkReport | None = None
    bulletin_id: int | None = None
    """Analysis that ``sampling_point`` belongs to."""
    sampling_point: str | None = None
    checked_at: datetime | None = None
    """Last check that worked."""
    attempted_at: datetime | None = None
    next_check: datetime | None = None
    report_seconds: float | None = None
    failures: int = 0
    failing_since: datetime | None = None
    problem: Problem | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable copy."""

        def text(value: datetime | None) -> str | None:
            return None if value is None else value.isoformat()

        return {
            "report": None if self.report is None else self.report.to_dict(),
            "bulletin_id": self.bulletin_id,
            "sampling_point": self.sampling_point,
            "checked_at": text(self.checked_at),
            "attempted_at": text(self.attempted_at),
            "next_check": text(self.next_check),
            "report_seconds": self.report_seconds,
            "failures": self.failures,
            "failing_since": text(self.failing_since),
            "problem": self.problem,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Rebuild the state from ``to_dict``.

        Raises:
            KeyError, TypeError, ValueError: if another version wrote it.

        """

        def moment(value: str | None) -> datetime | None:
            return None if value is None else datetime.fromisoformat(value)

        report, problem = data["report"], data["problem"]
        return cls(
            report=None if report is None else NetworkReport.from_dict(report),
            bulletin_id=data["bulletin_id"],
            sampling_point=data["sampling_point"],
            checked_at=moment(data["checked_at"]),
            attempted_at=moment(data["attempted_at"]),
            next_check=moment(data["next_check"]),
            report_seconds=data["report_seconds"],
            failures=data["failures"],
            failing_since=moment(data["failing_since"]),
            problem=None if problem is None else Problem(problem),
            error=data["error"],
        )


class SinacStore:
    """Storage of one config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the storage."""
        self._network = f"{entry.data[CONF_MUNICIPALITY]}/{entry.data[CONF_NETWORK]}"
        self._store: Store[dict[str, Any]] = Store(
            hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )

    async def async_load(self) -> SinacState:
        """Return the stored state, or an empty one if it is of another network."""
        data = await self._store.async_load()
        if not data or data.get("network") != self._network:
            return SinacState()
        try:
            return SinacState.from_dict(data["state"])
        except KeyError, TypeError, ValueError:
            _LOGGER.debug("Ignoring the report stored by another version")
            return SinacState()

    async def async_save(self, state: SinacState) -> None:
        """Store the state."""
        await self._store.async_save({"network": self._network, "state": state.to_dict()})

    async def async_remove(self) -> None:
        """Delete the stored state."""
        await self._store.async_remove()
