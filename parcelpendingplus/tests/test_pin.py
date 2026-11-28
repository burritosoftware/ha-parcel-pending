"""Tests for pickup-code retrieval."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from support import HOST, FakeSession, load_json, make_jwt

from parcelpendingplus import Auth, ParcelPending, ParcelPendingAuthError

if TYPE_CHECKING:
    from parcelpendingplus.auth import AccessToken

ACCOUNT_ID = "account-1"
PARCEL_ID = "parcel-1"
EXPIRES_AT = 1_795_781_249


def _client(session: FakeSession) -> ParcelPending:
    """Return a client signed in as the fixture account."""
    token: AccessToken = {
        "access_token": make_jwt(ACCOUNT_ID, EXPIRES_AT),
        "expires_at": EXPIRES_AT,
        "account_holder_id": ACCOUNT_ID,
    }
    return ParcelPending(Auth(session, token))


async def test_pin_code() -> None:
    """A pending parcel returns its pinCode field."""
    session = FakeSession()
    session.add("GET", "/consumerPinCode/", payload=load_json("pin.json"))
    client = _client(session)

    pin = await client.async_get_pin_code(PARCEL_ID)

    assert pin is not None
    assert pin.parcel_id == PARCEL_ID
    assert pin.pin_code == "482193"
    assert pin.pin_type == "text-code"
    assert pin.raw["pinCode"]["value"] == "482193"
    assert session.calls[0].url == (
        f"{HOST}/account-holders/{ACCOUNT_ID}/consumerPinCode/{PARCEL_ID}"
    )
    assert session.calls[0].headers["Authorization"].startswith("Bearer ")


async def test_missing_pin_code() -> None:
    """HTTP 404 means the parcel has no pickup code."""
    session = FakeSession()
    session.add(
        "GET",
        "/consumerPinCode/",
        status=404,
        payload=load_json("pin_not_found.json"),
    )
    client = _client(session)

    pin = await client.async_get_pin_code(PARCEL_ID)

    assert pin is None


async def test_pin_requires_account_holder() -> None:
    """A token without an account-holder id cannot request a pickup code."""
    client = ParcelPending(Auth(FakeSession()))

    with pytest.raises(ParcelPendingAuthError):
        await client.async_get_pin_code(PARCEL_ID)
