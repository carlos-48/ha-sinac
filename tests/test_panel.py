"""Tests for the dashboard template in the documentation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from pytest_homeassistant.common import MockConfigEntry

from custom_components.sinac.const import DOMAIN

from .common import set_up
from .conftest import load_report

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

PANEL = Path(__file__).parent.parent / "docs" / "panel.jinja"


def _render(hass: HomeAssistant, network: int = 0) -> dict[str, Any]:
    source = PANEL.read_text(encoding="utf-8")
    assert source.count("red = 0 ") == source.count("solo_vista = false ") == 1
    source = source.replace("red = 0 ", f"red = {network} ")
    panel = Template(source, hass).async_render(parse_result=False)
    only_view = source.replace("solo_vista = false ", "solo_vista = true ")
    view: dict[str, Any] = json.loads(Template(only_view, hass).async_render(parse_result=False))
    assert json.loads(panel) == {"views": [view]}
    return view


@pytest.mark.parametrize("network", ["valencia", "carpesa", "bilbao"])
@pytest.mark.parametrize("language", ["es", "en", "ca"])
async def test_panel(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    network: str,
    language: str,
) -> None:
    hass.config.language = language
    client.get_report.return_value = load_report(network)
    await set_up(hass, entry, frozen)
    few = _render(hass)

    registry = er.async_get(hass)
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.disabled_by:
            registry.async_update_entity(item.entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    view = _render(hass)
    assert len(str(view)) > len(str(few))

    charts = [
        card
        for section in view["sections"]
        for card in section["cards"]
        if card["type"] == "custom:apexcharts-card"
    ]
    drawn = [chart["series"][0]["entity"] for chart in charts]
    expected = {
        state.entity_id
        for state in hass.states.async_all("sensor")
        if "sinac_code" in state.attributes and state.state != "unknown"
    }
    assert len(drawn) == len(set(drawn))
    assert set(drawn) == expected

    summary = view["sections"][0]["cards"]
    tiles = [card["entity"] for card in summary if card["type"] == "tile"]
    assert len(tiles) == 6
    assert all(hass.states.get(entity) for entity in tiles)
    for card in summary:
        if card["type"] == "markdown":
            Template(card["content"], hass).async_render(parse_result=False)
    assert all(not chart["header"]["title"].startswith("València") for chart in charts)


async def test_panel_of_the_second_network(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    client.get_report.return_value = load_report("carpesa")
    second = MockConfigEntry(
        domain=DOMAIN,
        title="Carpesa",
        unique_id="9492",
        data=dict(entry.data) | {"network": 9492, "municipality_name": "Carpesa"},
    )
    second.add_to_hass(hass)
    await set_up(hass, second, frozen)

    registry = er.async_get(hass)
    for network, expected in enumerate((entry, second)):
        used = set(
            re.findall(r"(?:binary_sensor|sensor|button)\.\w+", json.dumps(_render(hass, network)))
        )
        owners = {item.config_entry_id for item in map(registry.async_get, used) if item}
        assert owners == {expected.entry_id}
