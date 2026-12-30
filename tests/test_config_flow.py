"""Tests for the config flow."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import probatio
import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry
from sinac import Place, SinacConnectionError, SinacResponseError

from custom_components.sinac.const import DOMAIN
from custom_components.sinac.names import place_name

from .common import SOON, advance, set_up, state_of
from .conftest import CARPESA, ENTRY_DATA, VALENCIA, load_report

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

STEPS = (
    ("user", {"community": "10"}),
    ("province", {"province": "46"}),
    ("municipality", {"municipality": "46250"}),
    ("network", {"network": str(VALENCIA)}),
)


async def _start(hass: HomeAssistant) -> Any:
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})


async def _walk(hass: HomeAssistant, result: Any, *steps: tuple[str, dict[str, str]]) -> Any:
    for step, answer in steps:
        assert (result["type"], result["step_id"]) == (FlowResultType.FORM, step)
        assert not result["errors"]
        result = await hass.config_entries.flow.async_configure(result["flow_id"], answer)
    return result


async def test_new_network(hass: HomeAssistant, client: MagicMock) -> None:
    result = await _walk(hass, await _start(hass), *STEPS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "València: RED DE DISTRIBUCION DE VALENCIA -1"
    assert result["data"] == ENTRY_DATA
    assert result["result"].unique_id == str(VALENCIA)
    # The report can take minutes: the flow never waits for it.
    client.get_report.assert_not_called()


async def test_same_network_twice(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry
) -> None:
    result = await _walk(hass, await _start(hass), *STEPS)
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "already_configured")


async def test_community_with_one_province(hass: HomeAssistant, client: MagicMock) -> None:
    client.get_provinces.return_value = (Place(code="28", name="Madrid"),)
    result = await _walk(hass, await _start(hass), ("user", {"community": "13"}))
    assert result["step_id"] == "municipality"
    client.get_municipalities.assert_awaited_once_with("28")
    result = await _walk(hass, result, *STEPS[2:])
    assert result["data"]["province"] == "28"


async def test_basque_country_warns_about_the_delay(hass: HomeAssistant, client: MagicMock) -> None:
    result = await hass.config_entries.flow.async_configure(
        (await _start(hass))["flow_id"], {"community": "16"}
    )
    assert result["step_id"] == "basque_country"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _walk(hass, result, *STEPS[1:])
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (SinacConnectionError("x"), "cannot_connect"),
        (SinacResponseError("x"), "website_changed"),
    ],
)
@pytest.mark.parametrize(
    ("position", "method"),
    [(0, "get_provinces"), (1, "get_municipalities"), (2, "get_networks")],
)
async def test_sinac_fails_and_recovers(
    hass: HomeAssistant,
    client: MagicMock,
    error: Exception,
    text: str,
    position: int,
    method: str,
) -> None:
    result = await _walk(hass, await _start(hass), *STEPS[:position])
    getattr(client, method).side_effect = error
    step, answer = STEPS[position]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], answer)
    assert (result["step_id"], result["errors"]) == (step, {"base": text})

    getattr(client, method).side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], answer)
    result = await _walk(hass, result, *STEPS[position + 1 :])
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_municipality_without_networks(hass: HomeAssistant, client: MagicMock) -> None:
    networks, client.get_networks.return_value = client.get_networks.return_value, ()
    result = await _walk(hass, await _start(hass), *STEPS[:3])
    assert (result["step_id"], result["errors"]) == ("municipality", {"base": "no_networks"})
    client.get_networks.return_value = networks
    result = await hass.config_entries.flow.async_configure(result["flow_id"], STEPS[2][1])
    assert result["step_id"] == "network"


@pytest.mark.parametrize("position", range(4))
async def test_nothing_is_selected_for_the_user(
    hass: HomeAssistant, client: MagicMock, position: int
) -> None:
    result = await _walk(hass, await _start(hass), *STEPS[:position])
    field = next(iter(result["data_schema"].schema))
    assert isinstance(field, probatio.Optional)
    assert field.description is None
    step, _ = STEPS[position]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert (result["step_id"], result["errors"]) == (step, {"base": "choose_one"})


async def test_reconfigure_keeps_the_entities(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry, frozen: FrozenDateTimeFactory
) -> None:
    await set_up(hass, entry, frozen)
    before = state_of(hass, entry, "026")
    assert float(before.state) == 4

    result = await entry.start_reconfigure_flow(hass)
    suggested = next(iter(result["data_schema"].schema)).description
    assert suggested == {"suggested_value": "10"}
    client.get_report.return_value = load_report("carpesa")
    result = await _walk(hass, result, *STEPS[:3], ("network", {"network": str(CARPESA)}))
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    # Nothing of the old network is shown while the new report arrives.
    assert state_of(hass, entry, "026").state == "unknown"

    await advance(hass, frozen, SOON)
    after = state_of(hass, entry, "026")
    assert (after.entity_id, float(after.state)) == (before.entity_id, 67)
    assert (entry.unique_id, entry.data["network"]) == (str(CARPESA), CARPESA)
    client.get_report.assert_awaited_with("46250", CARPESA)


async def test_reconfigure_to_a_network_of_another_entry(
    hass: HomeAssistant, client: MagicMock, entry: MockConfigEntry
) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=str(CARPESA)).add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await _walk(hass, result, *STEPS[:3], ("network", {"network": str(CARPESA)}))
    assert result["reason"] == "already_configured"
    assert entry.data["network"] == VALENCIA


@pytest.mark.parametrize(
    ("published", "shown"),
    [
        ("VALÈNCIA", "València"),
        ("ALBALAT DE LA RIBERA", "Albalat de la Ribera"),
        ("L'ELIANA", "L'Eliana"),
        ("LA POBLA DE VALLBONA", "La Pobla de Vallbona"),
        ("ALICANTE/ALACANT", "Alicante/Alacant"),
    ],
)
def test_place_names(published: str, shown: str) -> None:
    assert place_name(published) == shown
