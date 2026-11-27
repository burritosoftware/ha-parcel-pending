"""Tests for pending parcel retrieval."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from support import HOST, FakeSession, load_json, make_jwt

from parcelpendingplus import Auth, ParcelPending, ParcelPendingError

if TYPE_CHECKING:
    from parcelpendingplus.auth import AccessToken

ACCOUNT_ID = "account-1"
EXPIRES_AT = 1_795_781_249
PARCELS = "tracking-parcel/parcels"


def _client(session: FakeSession) -> ParcelPending:
    """Return a client that can list parcels."""
    token: AccessToken = {
        "access_token": make_jwt(ACCOUNT_ID, EXPIRES_AT),
        "expires_at": EXPIRES_AT,
        "account_holder_id": ACCOUNT_ID,
    }
    return ParcelPending(Auth(session, token))


async def test_pending_parcels_empty() -> None:
    """An empty locker returns no parcels."""
    session = FakeSession()
    session.add("GET", PARCELS, payload=load_json("empty_parcels.json"))
    client = _client(session)

    parcels = await client.async_get_pending_parcels()

    params = session.calls[0].params or {}
    assert parcels == []
    assert session.calls[0].url == f"{HOST}/{PARCELS}"
    assert session.calls[0].headers["Authorization"].startswith("Bearer ")
    assert params["fterms_events.status.keyword"] == "LIVCFP,LIVEXP,LIVBLK"
    assert params["fterms_current.phase.name.keyword"] == "delivered"
    assert params["sortfield"] == "attributes.deliveryDate"
    assert params["sortorder"] == "asc"
    assert params["size"] == 100
    assert params["from"] == 0


async def test_pending_parcel_fields() -> None:
    """Parcel properties expose the tracking document without renaming API fields."""
    session = FakeSession()
    session.add("GET", PARCELS, payload=load_json("parcel_page.json"))
    client = _client(session)

    parcels = await client.async_get_pending_parcels()

    parcel = parcels[0]
    assert parcel.id == "parcel-1"
    assert parcel.parcel_number == "TRACK1"
    assert parcel.delivery_date == "2026-09-26T15:00:00.000Z"
    assert parcel.expiration_date == "2026-09-28T15:00:00.000Z"
    assert parcel.perishable is False
    assert parcel.has_pin_code is True
    assert parcel.carrier == "Example Carrier"
    assert parcel.device_location_clue == "Near the mailboxes"
    assert parcel.phase_name == "delivered"
    assert parcel.event_status == "LIVCFP"
    assert parcel.locker == {"boxNumber": "12", "size": "Small", "boxAlias": "A12"}
    assert parcel.tracking_status == "LIVCFP"
    assert parcel.is_in_device is True
    assert parcel.is_blocked is False
    assert parcel.is_expired is False
    assert parcel.box_allocated == {
        "boxNumber": "12",
        "size": "Small",
        "boxAlias": "A12",
    }
    additionnal = parcel.raw["_source"]["attributes"]["additionnalInformation"]
    assert additionnal == {"parcelNumber": "TRACK1"}


async def test_pending_parcels_paginates() -> None:
    """Pages continue until the offset reaches the reported total."""
    hit = load_json("parcel_page.json")["data"][0]
    first_page = {
        "code": 200,
        "message": "OK",
        "size": 100,
        "from": 0,
        "total": 101,
        "totalPages": 2,
        "data": [{**hit, "_id": f"parcel-{index}"} for index in range(100)],
    }
    second_page = {
        "code": 200,
        "message": "OK",
        "size": 100,
        "from": 100,
        "total": 101,
        "totalPages": 2,
        "data": [{**hit, "_id": "parcel-100"}],
    }

    def respond(_url: str, **kwargs: Any) -> tuple[int, Any]:
        """Return the page selected by the from query parameter."""
        params = kwargs["params"]
        if params["from"] == 100:
            return 200, second_page
        return 200, first_page

    session = FakeSession()
    session.add("GET", PARCELS, callback=respond, repeat=True)
    client = _client(session)

    parcels = await client.async_get_pending_parcels()

    assert [call.params["from"] for call in session.calls if call.params] == [0, 100]
    assert len(parcels) == 101
    assert parcels[-1].id == "parcel-100"


async def test_malformed_page_raises() -> None:
    """A page without the expected envelope is an API error."""
    session = FakeSession()
    session.add("GET", PARCELS, payload={"code": 200})
    client = _client(session)

    with pytest.raises(ParcelPendingError, match="missing data or total"):
        await client.async_get_pending_parcels()
