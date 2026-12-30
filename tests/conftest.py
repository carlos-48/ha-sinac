"""Fixtures for the SINAC tests: reports are real ones of December 2026."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from sinac import (
    BulletinDetail,
    Network,
    NetworkReport,
    Place,
    Rating,
    SinacClient,
)

from custom_components.sinac.const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Generator

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)
VALENCIA = 187
CARPESA = 9492
NETWORKS = (
    Network(id=CARPESA, name="RED CLUB VALENCIANO DE NATACIÓN - CARPESA (VALENCIA)"),
    Network(id=VALENCIA, name="RED DE DISTRIBUCION DE VALENCIA -1"),
)
ENTRY_DATA = {
    "community": "10",
    "province": "46",
    "municipality": "46250",
    "municipality_name": "València",
    "network": VALENCIA,
    "network_name": "RED DE DISTRIBUCION DE VALENCIA -1",
}


def load_report(name: str) -> NetworkReport:
    """Return a saved report."""
    path = Path(__file__).parent / "fixtures" / f"{name}.json"
    return NetworkReport.from_dict(json.loads(path.read_text(encoding="utf-8")))


def detail(bulletin_id: int, point: str = "FUENTE DE LA PLAZA") -> BulletinDetail:
    """Return the detail of an analysis."""
    return BulletinDetail(
        id=bulletin_id,
        network=None,
        sampling_point=point,
        supply_zone=None,
        sampled_on=date(2026, 12, 14),
        analysis_type=None,
        laboratories=(),
        rating=Rating.FIT,
        rating_text="",
        measurements=(),
    )


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Enable custom integrations."""


@pytest.fixture(autouse=True)
def frozen(freezer: FrozenDateTimeFactory) -> FrozenDateTimeFactory:
    """Freeze the clock when the reports were saved."""
    freezer.move_to(NOW)
    return freezer


@pytest.fixture
def client() -> Generator[MagicMock]:
    """Replace the client: the tests never reach SINAC."""
    client = MagicMock(spec=SinacClient)
    client.get_provinces.return_value = (
        Place(code="12", name="Castellón/Castelló"),
        Place(code="46", name="Valencia/València"),
    )
    client.get_municipalities.return_value = (
        Place(code="46014", name="ALBALAT DE LA RIBERA"),
        Place(code="46250", name="VALÈNCIA"),
    )
    client.get_networks.return_value = NETWORKS
    client.get_report.return_value = load_report("valencia")
    client.get_bulletin.side_effect = lambda _place, _network, bulletin: detail(bulletin)
    with (
        patch("custom_components.sinac.SinacClient", return_value=client),
        patch("custom_components.sinac.config_flow.SinacClient", return_value=client),
    ):
        yield client


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return an entry added to Home Assistant."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="València: RED DE DISTRIBUCION DE VALENCIA -1",
        unique_id=str(VALENCIA),
        data=ENTRY_DATA,
    )
    entry.add_to_hass(hass)
    return entry
