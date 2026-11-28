"""Shared helpers for the Parcel Pending integration tests."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

from custom_components.parcel_pending.const import CONF_TOKEN

TOKEN: dict[str, Any] = {
    "access_token": "header.payload.sig",
    "expires_at": 1_795_781_249,
    "account_holder_id": "account-1",
}
USERNAME = "user@example.com"
PASSWORD = "secret"


def entry_data(token: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return config-entry data for the fixture account."""
    return {
        CONF_USERNAME: USERNAME,
        CONF_PASSWORD: PASSWORD,
        CONF_TOKEN: dict(TOKEN if token is None else token),
    }


def make_parcel(
    parcel_id: str = "parcel-1",
    *,
    tracking_number: str = "TRACK1",
    status: str = "LIVCFP",
) -> MagicMock:
    """Return a parcel object with the fields the coordinator reads."""
    parcel = MagicMock()
    parcel.id = parcel_id
    parcel.carrier = "Example Carrier"
    parcel.parcel_number = tracking_number
    parcel.event_status = status
    parcel.device_location_clue = "Near the mailboxes"
    parcel.raw = {
        "_source": {
            "attributes": {
                "property": {"id": "property-1", "name": "27 North"},
                "logistician": {"deviceLocationId": "A"},
            },
        },
    }
    parcel.locker = {"boxNumber": "12", "size": "S"}
    parcel.delivery_date = "2026-11-27T15:00:00.000Z"
    parcel.expiration_date = "2026-11-29T15:00:00.000Z"
    parcel.perishable = False
    return parcel


def make_pin(code: str = "482193") -> MagicMock:
    """Return a pickup code object."""
    pin = MagicMock()
    pin.pin_code = code
    pin.pin_type = "text-code"
    return pin


def make_client(
    parcels: list[MagicMock] | None = None,
    *,
    login_side_effect: Any = None,
) -> MagicMock:
    """Return a client mock that serves the given parcels."""
    client = MagicMock()
    client.auth.token = dict(TOKEN)
    client.async_login = AsyncMock(
        side_effect=login_side_effect,
        return_value=dict(TOKEN),
    )
    client.async_get_pending_parcels = AsyncMock(
        return_value=[] if parcels is None else parcels,
    )
    client.async_get_pin_code = AsyncMock(return_value=make_pin())
    return client
