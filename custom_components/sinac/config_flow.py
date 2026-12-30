"""Config flow for the SINAC integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, override

import probatio
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from sinac import COMMUNITIES, SinacClient, SinacError, SinacResponseError

from .const import (
    BASQUE_COUNTRY,
    CONF_COMMUNITY,
    CONF_MUNICIPALITY,
    CONF_MUNICIPALITY_NAME,
    CONF_NETWORK,
    CONF_NETWORK_NAME,
    CONF_PROVINCE,
    DOMAIN,
)
from .names import place_name

if TYPE_CHECKING:
    from collections.abc import Mapping

_LOGGER = logging.getLogger(__name__)


CHOOSE_ONE = {"base": "choose_one"}


def _schema(
    key: str,
    options: Mapping[str, str],
    default: str | None = None,
    mode: SelectSelectorMode = SelectSelectorMode.DROPDOWN,
) -> probatio.Schema:
    selector = SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=code, label=name) for code, name in options.items()],
            mode=mode,
        )
    )
    suggested = {"suggested_value": default} if default in options else None
    # Not required: the frontend would select the first option of a required list, and
    # sending the form without looking would add the water of a sports club.
    return probatio.Schema({probatio.Optional(key, description=suggested): selector})


class SinacConfigFlow(ConfigFlow, domain=DOMAIN):
    """Choose a network. The report is not requested: it can take minutes."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._chosen: dict[str, str] = {}
        self._provinces: dict[str, str] = {}
        self._municipalities: dict[str, str] = {}
        self._networks: dict[str, str] = {}

    @property
    def _client(self) -> SinacClient:
        return SinacClient(async_get_clientsession(self.hass))

    def _suggested(self, key: str) -> str | None:
        """Return what the user chose the last time."""
        if key in self._chosen:
            return self._chosen[key]
        if self.source == SOURCE_RECONFIGURE:
            return str(self._get_reconfigure_entry().data[key])
        return None

    @staticmethod
    def _error(err: SinacError) -> dict[str, str]:
        _LOGGER.debug("SINAC failed: %s", err)
        changed = isinstance(err, SinacResponseError)
        return {"base": "website_changed" if changed else "cannot_connect"}

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the autonomous community."""
        errors: dict[str, str] = {}
        if user_input is not None and CONF_COMMUNITY not in user_input:
            errors = CHOOSE_ONE
        elif user_input is not None:
            self._chosen[CONF_COMMUNITY] = community = user_input[CONF_COMMUNITY]
            try:
                provinces = await self._client.get_provinces(community)
                self._provinces = {place.code: place.name for place in provinces}
                if len(provinces) == 1:
                    self._chosen[CONF_PROVINCE] = provinces[0].code
                    await self._async_load_municipalities()
            except SinacError as err:
                errors = self._error(err)
            else:
                if community == BASQUE_COUNTRY:
                    return await self.async_step_basque_country()
                if len(provinces) == 1:
                    return await self.async_step_municipality()
                return await self.async_step_province()
        return self.async_show_form(
            step_id="user",
            data_schema=_schema(
                CONF_COMMUNITY,
                {place.code: place.name for place in COMMUNITIES},
                self._suggested(CONF_COMMUNITY),
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose another network, keeping the entities."""
        return await self.async_step_user(user_input)

    async def async_step_basque_country(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Warn that the analyses arrive late."""
        if user_input is not None:
            return await self.async_step_province()
        return self.async_show_form(step_id="basque_country", data_schema=probatio.Schema({}))

    async def async_step_province(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the province."""
        errors: dict[str, str] = {}
        if user_input is not None and CONF_PROVINCE not in user_input:
            errors = CHOOSE_ONE
        elif user_input is not None:
            self._chosen[CONF_PROVINCE] = user_input[CONF_PROVINCE]
            try:
                await self._async_load_municipalities()
            except SinacError as err:
                errors = self._error(err)
            else:
                return await self.async_step_municipality()
        return self.async_show_form(
            step_id="province",
            data_schema=_schema(CONF_PROVINCE, self._provinces, self._suggested(CONF_PROVINCE)),
            errors=errors,
        )

    async def _async_load_municipalities(self) -> None:
        places = await self._client.get_municipalities(self._chosen[CONF_PROVINCE])
        self._municipalities = {place.code: place_name(place.name) for place in places}

    async def async_step_municipality(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the municipality."""
        errors: dict[str, str] = {}
        if user_input is not None and CONF_MUNICIPALITY not in user_input:
            errors = CHOOSE_ONE
        elif user_input is not None:
            self._chosen[CONF_MUNICIPALITY] = municipality = user_input[CONF_MUNICIPALITY]
            try:
                networks = await self._client.get_networks(municipality)
            except SinacError as err:
                errors = self._error(err)
            else:
                if networks:
                    self._networks = {str(network.id): network.name for network in networks}
                    return await self.async_step_network()
                errors = {"base": "no_networks"}
        return self.async_show_form(
            step_id="municipality",
            data_schema=_schema(
                CONF_MUNICIPALITY, self._municipalities, self._suggested(CONF_MUNICIPALITY)
            ),
            errors=errors,
        )

    async def async_step_network(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the network."""
        name = self._municipalities[self._chosen[CONF_MUNICIPALITY]]
        if user_input is None or CONF_NETWORK not in user_input:
            return self.async_show_form(
                step_id="network",
                errors=None if user_input is None else CHOOSE_ONE,
                data_schema=_schema(
                    CONF_NETWORK,
                    self._networks,
                    self._suggested(CONF_NETWORK),
                    SelectSelectorMode.LIST,
                ),
                description_placeholders={"municipality": name},
            )
        network = user_input[CONF_NETWORK]
        title = f"{name}: {self._networks[network]}"
        data = {
            **self._chosen,
            CONF_MUNICIPALITY_NAME: name,
            CONF_NETWORK: int(network),
            CONF_NETWORK_NAME: self._networks[network],
        }
        existing = await self.async_set_unique_id(network)
        if self.source == SOURCE_RECONFIGURE:
            entry = self._get_reconfigure_entry()
            if existing is not None and existing.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")
            return self.async_update_reload_and_abort(
                entry, unique_id=network, title=title, data=data
            )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=title, data=data)
