"""The blueprint sends a readable message."""

from __future__ import annotations

import asyncio
import shutil
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service

from .common import entity_id
from .conftest import load_report

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

SOURCE = Path(__file__).parent.parent / "blueprints/automation/sinac/aviso_agua.yaml"


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """Use a configuration folder that has the blueprint."""
    folder = tmp_path / "blueprints/automation/sinac"
    folder.mkdir(parents=True)
    shutil.copy(SOURCE, folder)
    root = Path(__file__).parent.parent / "custom_components"
    (tmp_path / "custom_components").symlink_to(root)
    return str(tmp_path)


async def _run_for(hass: HomeAssistant, frozen: FrozenDateTimeFactory, *, seconds: int) -> None:
    """Move the clock second by second, so that the delays of the automation end."""
    for _ in range(seconds):
        frozen.tick(timedelta(seconds=1))
        async_fire_time_changed(hass)
        for _ in range(50):
            await asyncio.sleep(0)


async def test_notice(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    client.get_report.return_value = load_report("carpesa")
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    calls = async_mock_service(hass, "persistent_notification", "create")
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "use_blueprint": {
                    "path": "sinac/aviso_agua.yaml",
                    "input": {
                        "recommendation": entity_id(hass, entry, "recommendation"),
                        "analysis": entity_id(hass, entry, "latest_analysis"),
                    },
                }
            }
        },
    )
    await hass.async_block_till_done()
    await _run_for(hass, frozen, seconds=20)
    messages = [call.data["message"] for call in calls]
    assert len(messages) == 2
    assert any("lactantes" in message for message in messages)
    for message in messages:
        assert "Último análisis: 03/11/2026, en FUENTE DE LA PLAZA." in message

    # A restart does not repeat the notice.
    await hass.config_entries.async_reload(entry.entry_id)
    await _run_for(hass, frozen, seconds=20)
    assert len(calls) == 2
