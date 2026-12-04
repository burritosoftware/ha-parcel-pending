"""Config flow for Parcel Pending."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from parcelpendingplus import (
    Auth,
    ParcelPending,
    ParcelPendingAuthError,
    ParcelPendingConnectionError,
    ParcelPendingError,
)

from .const import CONF_TOKEN, DOMAIN, LOGGER

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_DOCUMENTATION_URL = "https://github.com/burritosoftware/ha-parcel-pending"
_PASSWORD_FIELD = {
    vol.Required(CONF_PASSWORD): selector.TextSelector(
        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD),
    ),
}


def _credential_schema(username: str | None = None) -> vol.Schema:
    """Return the email and password form."""
    default = username if username is not None else vol.UNDEFINED
    return vol.Schema(
        {
            vol.Required(CONF_USERNAME, default=default): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT),
            ),
            **_PASSWORD_FIELD,
        },
    )


async def _async_login(
    hass: HomeAssistant,
    username: str,
    password: str,
) -> dict[str, Any]:
    """Check the account and return its token."""
    client = ParcelPending(Auth(async_get_clientsession(hass)))
    return await client.async_login(username, password)


def _flow_error(err: Exception) -> str:
    """Map a client error to a config-flow error key."""
    if isinstance(err, ParcelPendingAuthError):
        return "invalid_auth"
    if isinstance(err, ParcelPendingConnectionError):
        return "cannot_connect"
    return "unknown"


class ParcelPendingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a Parcel Pending config flow."""

    VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Ask for the Parcel Pending login."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                token = await _async_login(
                    self.hass,
                    user_input[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                )
            except ParcelPendingError as err:
                LOGGER.debug("Parcel Pending login failed: %s", type(err).__name__)
                errors["base"] = _flow_error(err)
            else:
                await self.async_set_unique_id(token["account_holder_id"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=user_input[CONF_USERNAME],
                    data={**user_input, CONF_TOKEN: token},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_credential_schema(
                None if user_input is None else user_input.get(CONF_USERNAME),
            ),
            description_placeholders={"documentation_url": _DOCUMENTATION_URL},
            errors=errors,
        )

    async def async_step_reauth(
        self,
        entry_data: dict[str, Any],
    ) -> ConfigFlowResult:
        """Start a reauth flow."""
        del entry_data
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Ask for the password again."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            try:
                token = await _async_login(
                    self.hass,
                    entry.data[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                )
            except ParcelPendingError as err:
                LOGGER.debug("Parcel Pending reauth failed: %s", type(err).__name__)
                errors["base"] = _flow_error(err)
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_TOKEN: token,
                    },
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(_PASSWORD_FIELD),
            errors=errors,
        )

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Replace the stored email and password."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            try:
                token = await _async_login(
                    self.hass,
                    user_input[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                )
            except ParcelPendingError as err:
                LOGGER.debug(
                    "Parcel Pending reconfigure failed: %s",
                    type(err).__name__,
                )
                errors["base"] = _flow_error(err)
            else:
                await self.async_set_unique_id(token["account_holder_id"])
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_TOKEN: token,
                    },
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_credential_schema(entry.data[CONF_USERNAME]),
            errors=errors,
        )
