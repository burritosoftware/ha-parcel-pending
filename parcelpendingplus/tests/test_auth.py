"""Tests for Parcel Pending login and token renewal."""

from __future__ import annotations

from typing import TYPE_CHECKING

import aiohttp
import pytest
from support import FakeSession, load_json, make_jwt

from parcelpendingplus import (
    Auth,
    ParcelPending,
    ParcelPendingAuthError,
    ParcelPendingConnectionError,
)

if TYPE_CHECKING:
    from parcelpendingplus.auth import AccessToken

LOGIN = "/login"
RENEW = "/renew"
PARCELS = "tracking-parcel/parcels"
ACCOUNT_ID = "account-1"
EXPIRES_AT = 1_795_781_249


def _client(session: FakeSession, token: AccessToken | None = None) -> ParcelPending:
    """Build a client around the fake session."""
    return ParcelPending(Auth(session, token))


def _saved_token() -> AccessToken:
    """Return a token dict the client can renew."""
    return {
        "access_token": make_jwt(ACCOUNT_ID, EXPIRES_AT),
        "expires_at": EXPIRES_AT,
        "account_holder_id": ACCOUNT_ID,
    }


async def test_login_stores_token_without_sending_authorization() -> None:
    """Login posts the credentials and keeps id plus expiry from the JWT."""
    token = make_jwt(ACCOUNT_ID, EXPIRES_AT)
    session = FakeSession()
    session.add("POST", LOGIN, payload={"token": token})
    client = _client(session)

    saved = await client.async_login("user@example.com", "secret")

    call = session.calls[0]
    assert call.json == {"login": "user@example.com", "password": "secret"}
    assert call.headers["Content-Type"] == "application/json"
    assert "Authorization" not in call.headers
    assert saved == {
        "access_token": token,
        "expires_at": EXPIRES_AT,
        "account_holder_id": ACCOUNT_ID,
    }
    assert client.auth.token == saved


async def test_unauthorized_request_renews_once_and_retries() -> None:
    """A 401 renews the token and the following request uses the new bearer."""
    current = _saved_token()
    renewed = make_jwt(ACCOUNT_ID, EXPIRES_AT + 7200)
    session = FakeSession()
    session.add("GET", PARCELS, status=401, payload={"error": "unauthorized"})
    session.add("GET", RENEW, payload=renewed)
    session.add("GET", PARCELS, payload=load_json("empty_parcels.json"))
    client = _client(session, current)

    parcels = await client.async_get_pending_parcels()

    parcel_calls = [call for call in session.calls if PARCELS in call.url]
    assert parcels == []
    assert len(parcel_calls) == 2
    assert parcel_calls[1].headers["Authorization"] == f"Bearer {renewed}"
    assert current["access_token"] == renewed
    assert current["expires_at"] == EXPIRES_AT + 7200


async def test_renew_rejection_raises_auth_error() -> None:
    """A failed renew does not retry forever."""
    session = FakeSession()
    session.add("GET", PARCELS, status=401, payload={"error": "unauthorized"})
    session.add("GET", RENEW, status=401, payload={"error": "unauthorized"})
    client = _client(session, _saved_token())

    with pytest.raises(ParcelPendingAuthError):
        await client.async_get_pending_parcels()


async def test_connection_error() -> None:
    """Network failures become connection errors."""
    session = FakeSession()
    session.add("POST", LOGIN, exception=aiohttp.ClientConnectionError())
    client = _client(session)

    with pytest.raises(ParcelPendingConnectionError):
        await client.async_login("user@example.com", "secret")
