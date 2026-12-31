"""Tests for the entities and the diagnostics."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from sinac import Rating, Supply

from custom_components.sinac.const import DOMAIN
from custom_components.sinac.diagnostics import async_get_config_entry_diagnostics

from .common import SOON, advance, entity_id, set_up, state_of
from .conftest import load_report

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

ENABLED = {
    "recommendation",
    "latest_analysis",
    "latest_analysis_date",
    "newest_data",
    "refresh",
    "localities",
    "last_check",
    "001",
    "026",
    "045",
    "047",
    "051",
    "054",
    "065",
}


async def test_enabled_entities(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert {state_of(hass, entry, key).state for key in ENABLED} == {"unknown"}

    await advance(hass, frozen, SOON)
    items = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    prefix = f"{entry.entry_id}_"
    enabled = {item.unique_id.removeprefix(prefix) for item in items if not item.disabled}
    assert enabled == ENABLED
    disabled = {item.unique_id.removeprefix(prefix) for item in items if item.disabled}
    assert {"052", "037", "hardness_french", "hardness_german", "operator", "origin"} <= disabled
    assert not any("," in key or len(key) == 4 for key in disabled if key[0].isdigit())
    assert "004" not in disabled  # València has no data of it

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    assert device is not None
    assert (device.name, device.model) == (
        "Water in València",
        "RED DE DISTRIBUCION DE VALENCIA -1",
    )


async def test_values_of_valencia(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    values = {
        key: (
            float(state_of(hass, entry, key).state),
            state_of(hass, entry, key).attributes.get("unit_of_measurement"),
        )
        for key in ("001", "026", "045", "047", "051", "054", "065")
    }
    assert values == {
        "001": (0, "UFC/100 mL"),
        "026": (4, "mg/L"),
        "045": (0.8, "mg/L"),
        "047": (1090, "\u03bcS/cm"),
        "051": (7.6, None),
        "054": (0.3, "UNF"),
        "065": (420, "mg/L"),
    }
    assert state_of(hass, entry, "047").state == "1090"
    chlorine = state_of(hass, entry, "045").attributes
    assert chlorine["sampled_on"] == date(2026, 12, 14)
    assert chlorine["laboratory"] == "GLOBAL OMNIUM SERVICIOS (GAMASER)"
    assert chlorine["legal_limit"] == 1
    assert chlorine["sinac_code"] == "045"
    assert "SINAC" in chlorine["attribution"]
    ph = state_of(hass, entry, "051").attributes
    assert (ph["legal_minimum"], ph["legal_limit"]) == (6.5, 9.5)
    assert "legal_limit" not in state_of(hass, entry, "065").attributes

    latest = state_of(hass, entry, "latest_analysis")
    assert latest.state == "fit"
    assert latest.attributes["analysis_type"] == "control"
    assert latest.attributes["sampling_point"] == "FUENTE DE LA PLAZA"
    assert latest.attributes["official_text"] == "AGUA APTA PARA EL CONSUMO"
    assert state_of(hass, entry, "latest_analysis_date").state == "2026-12-14"
    localities = state_of(hass, entry, "localities")
    assert localities.state == "Casas de Bàrcena, Pueblo Nuevo, València"
    assert localities.attributes["localities"][2]["percentage"] == 95
    assert state_of(hass, entry, "recommendation").state == "off"


async def test_unfit_water(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    client.get_report.return_value = load_report("carpesa")
    await set_up(hass, entry, frozen)
    latest = state_of(hass, entry, "latest_analysis")
    assert (latest.state, latest.attributes["analysis_type"]) == ("unfit", "complete")
    recommendation = state_of(hass, entry, "recommendation")
    assert recommendation.state == "on"
    assert "lactantes" in recommendation.attributes["official_text"]
    assert float(state_of(hass, entry, "026").state) == 67


@pytest.mark.parametrize(
    ("text", "state"),
    [
        (None, "off"),
        ("AGUA APTA PARA EL CONSUMO", "off"),
        ("AGUA APTA PARA EL CONSUMO, con restricciones", "on"),
    ],
)
async def test_recommendation(
    hass: HomeAssistant,
    client: MagicMock,
    entry: MockConfigEntry,
    frozen: FrozenDateTimeFactory,
    text: str | None,
    state: str,
) -> None:
    client.get_report.return_value = replace(load_report("valencia"), recommendation=text)
    await set_up(hass, entry, frozen)
    assert state_of(hass, entry, "recommendation").state == state


async def test_newest_data_can_be_newer_than_the_listed_analyses(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    assert state_of(hass, entry, "newest_data").state == "2026-12-14"

    report = load_report("valencia")
    parameters = dict(report.parameters)
    parameters["045"] = replace(parameters["045"], sampled_on=date(2026, 12, 22))
    parameters["026"] = replace(parameters["026"], sampled_on=None)
    client.get_report.return_value = replace(report, parameters=parameters)
    await advance(hass, frozen, timedelta(days=1, minutes=1))
    assert state_of(hass, entry, "newest_data").state == "2026-12-22"
    assert state_of(hass, entry, "latest_analysis_date").state == "2026-12-14"

    client.get_report.return_value = replace(report, parameters={}, bulletins=())
    await advance(hass, frozen, timedelta(days=1, minutes=1))
    assert state_of(hass, entry, "newest_data").state == "unknown"


async def test_old_values_are_unknown_but_keep_their_date(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    client.get_report.return_value = load_report("bilbao")
    await set_up(hass, entry, frozen)
    assert state_of(hass, entry, "latest_analysis").state == "fit"  # 2025-12-02
    assert float(state_of(hass, entry, "001").state) == 0  # published as NMP
    nitrate = state_of(hass, entry, "026")
    assert (nitrate.state, nitrate.attributes["sampled_on"]) == ("unknown", date(2024, 6, 4))

    client.get_report.return_value = replace(
        load_report("bilbao"),
        bulletins=tuple(
            replace(item, sampled_on=item.sampled_on - timedelta(days=730), rating=Rating.FIT)
            for item in load_report("bilbao").bulletins
        ),
    )
    await advance(hass, frozen, timedelta(days=1, minutes=1))
    assert state_of(hass, entry, "latest_analysis").state == "unknown"
    assert state_of(hass, entry, "latest_analysis_date").state == "2023-12-03"


async def test_unusual_parameters(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    report = load_report("valencia")
    parameters = dict(report.parameters)
    parameters["026"] = replace(parameters["026"], unit="other")
    parameters["045"] = replace(parameters["045"], sampled_on=None)
    parameters["054"] = replace(parameters["054"], value=None)
    del parameters["065"]
    client.get_report.return_value = replace(
        report,
        parameters=parameters,
        supplies=(Supply(locality="X" * 300, population=None, percentage=None),),
    )
    await set_up(hass, entry, frozen)
    for key in ("026", "045", "054", "065"):
        assert state_of(hass, entry, key).state == "unknown"
    assert "sampled_on" not in state_of(hass, entry, "065").attributes
    assert len(state_of(hass, entry, "localities").state) == 255


async def test_disabled_entities_can_be_enabled(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    keys = ("hardness_french", "hardness_german", "operator", "origin", "037")
    for key in keys:
        er.async_get(hass).async_update_entity(entity_id(hass, entry, key), disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert float(state_of(hass, entry, "hardness_french").state) == 42
    assert float(state_of(hass, entry, "hardness_german").state) == pytest.approx(23.53, abs=0.01)
    assert state_of(hass, entry, "operator").state == "GLOBAL OMNIUM"
    assert state_of(hass, entry, "origin").state == "Río/Embalse/Canal (3), Pozo Entubado (9)"
    client.get_report.return_value = replace(load_report("valencia"), origins=())
    # Home Assistant reloads the entry after enabling entities.
    await advance(hass, frozen, timedelta(minutes=1))
    await advance(hass, frozen, timedelta(days=1))
    assert state_of(hass, entry, "origin").state == "unknown"
    trihalomethanes = state_of(hass, entry, "037")
    assert float(trihalomethanes.state) == 21
    assert trihalomethanes.attributes["unit_of_measurement"] == "\u03bcg/L"


async def test_diagnostics_do_not_tell_where_the_user_lives(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    empty: dict[str, Any] = await async_get_config_entry_diagnostics(hass, entry)
    assert empty["report"] is None

    await hass.async_block_till_done()
    await advance(hass, frozen, SOON)
    data = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(data, ensure_ascii=False).casefold().replace("value", "")
    for secret in ("val", "46250", "red de", "global", "plaza", "19224617", "agua"):
        assert secret not in text, secret
    assert "187" not in json.dumps(data["checks"])
    assert data["report"]["parameters"]["045"]["value"] == 0.8
    assert len(data["report"]["bulletins"]) == 25
