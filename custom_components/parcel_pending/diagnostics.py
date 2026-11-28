"""Diagnostics for Parcel Pending."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data

from .const import CONF_TOKEN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import ParcelPendingConfigEntry

TO_REDACT = {
    "password",
    "token",
    "access_token",
    "pickup_code",
    "pin_code",
    "data",
    "title",
    "account_holder_id",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ParcelPendingConfigEntry,
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""
    del hass
    parcels = []
    if entry.runtime_data.coordinator.data:
        parcels = [
            parcel.as_dict()
            for parcel in entry.runtime_data.coordinator.data.values()
        ]
    return async_redact_data(
        {
            "entry": {
                "title": entry.title,
                "account_holder_id": entry.data.get(CONF_TOKEN, {}).get(
                    "account_holder_id",
                ),
            },
            "parcels": parcels,
        },
        TO_REDACT,
    )
