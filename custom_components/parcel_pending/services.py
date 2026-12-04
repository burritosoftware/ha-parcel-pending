"""Admin services for Parcel Pending."""

from __future__ import annotations

from typing import TYPE_CHECKING

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service as ha_service

from parcelpendingplus import (
    ParcelPendingAuthError,
    ParcelPendingConnectionError,
    ParcelPendingError,
)

from .const import ATTR_PARCEL_ID, DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import ServiceCall

    from .data import ParcelPendingConfigEntry

SERVICE_GET_PICKUP_CODE = "get_pickup_code"

SERVICE_GET_PICKUP_CODE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_PARCEL_ID): cv.string,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register admin-only services once."""
    if hass.services.has_service(DOMAIN, SERVICE_GET_PICKUP_CODE):
        return

    async def async_get_pickup_code(call: ServiceCall) -> ServiceResponse:
        """Fetch a pickup code on demand for admins only."""
        entry_id = call.data[ATTR_CONFIG_ENTRY_ID]
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            message = f"Invalid config entry: {entry_id}"
            raise ServiceValidationError(message)
        if entry.state is not ConfigEntryState.LOADED:
            message = "Parcel Pending is not loaded"
            raise ServiceValidationError(message)

        typed: ParcelPendingConfigEntry = entry
        parcel_id = call.data[ATTR_PARCEL_ID]
        coordinator = typed.runtime_data.coordinator
        if not coordinator.data or parcel_id not in coordinator.data:
            message = f"Unknown parcel: {parcel_id}"
            raise ServiceValidationError(message)

        try:
            pin = await typed.runtime_data.client.async_get_pin_code(parcel_id)
        except ParcelPendingAuthError as err:
            message = "Parcel Pending rejected the login"
            raise HomeAssistantError(message) from err
        except ParcelPendingConnectionError as err:
            message = "Parcel Pending could not be reached"
            raise HomeAssistantError(message) from err
        except ParcelPendingError as err:
            message = "Parcel Pending returned an unexpected response"
            raise HomeAssistantError(message) from err

        if pin is None or not pin.pin_code:
            message = f"No pickup code available for parcel: {parcel_id}"
            raise ServiceValidationError(message)

        return {
            ATTR_PARCEL_ID: parcel_id,
            "pickup_code": pin.pin_code,
            "pin_type": pin.pin_type,
        }

    ha_service.async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_GET_PICKUP_CODE,
        async_get_pickup_code,
        schema=SERVICE_GET_PICKUP_CODE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
