"""Parcel operations for the Parcel Pending PLUS consumer API."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

if TYPE_CHECKING:
    from parcelpendingplus.auth import AccessToken, Auth
from parcelpendingplus.exceptions import (
    ParcelPendingAuthError,
    ParcelPendingError,
)
from parcelpendingplus.models import Parcel, PinCode

PENDING_STATUSES = ("LIVCFP", "LIVEXP", "LIVBLK")
PENDING_PHASE = "delivered"
PAGE_SIZE = 100


def _raise_for_status(status: int) -> None:
    """Raise when a parcel request failed."""
    if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        message = "Parcel Pending rejected the access token"
        raise ParcelPendingAuthError(message)
    if status >= HTTPStatus.BAD_REQUEST:
        message = f"Parcel Pending returned HTTP {status}"
        raise ParcelPendingError(message)


def _page_parcels(body: Any) -> tuple[list[Parcel], int]:
    """Read one tracking-parcel page."""
    if not isinstance(body, dict):
        message = "Parcel Pending parcel page was not an object"
        raise ParcelPendingError(message)
    hits = body.get("data")
    total = body.get("total")
    if not isinstance(hits, list) or not isinstance(total, int):
        message = "Parcel Pending parcel page is missing data or total"
        raise ParcelPendingError(message)
    parcels: list[Parcel] = []
    for hit in hits:
        if not isinstance(hit, dict):
            message = "Parcel Pending parcel hit was not an object"
            raise ParcelPendingError(message)
        parcels.append(Parcel(hit))
    return parcels, total


class ParcelPending:
    """Talk to the Parcel Pending PLUS consumer parcel API."""

    def __init__(self, auth: Auth) -> None:
        """Store the authentication helper."""
        self.auth = auth

    async def async_login(self, login: str, password: str) -> AccessToken:
        """Log in and return the token dict."""
        return await self.auth.async_login(login, password)

    async def async_renew(self) -> AccessToken:
        """Renew the access token and return the token dict."""
        return await self.auth.async_renew()

    async def async_get_pending_parcels(self) -> list[Parcel]:
        """Return parcels still in the locker."""
        parcels: list[Parcel] = []
        offset = 0
        while True:
            status, body = await self.auth.request(
                "GET",
                "tracking-parcel/parcels",
                params={
                    "size": PAGE_SIZE,
                    "from": offset,
                    "fterms_events.status.keyword": ",".join(PENDING_STATUSES),
                    "fterms_current.phase.name.keyword": PENDING_PHASE,
                    "sortfield": "attributes.deliveryDate",
                    "sortorder": "asc",
                },
            )
            _raise_for_status(status)
            page, total = _page_parcels(body)
            parcels.extend(page)
            offset += PAGE_SIZE
            if offset >= total or not page:
                return parcels

    async def async_get_pin_code(self, parcel_id: str) -> PinCode | None:
        """Return the pickup code for a pending parcel, or None when absent."""
        account_holder_id = self.auth.account_holder_id
        if account_holder_id is None:
            message = "Parcel Pending token is missing an account-holder id"
            raise ParcelPendingAuthError(message)
        path = (
            "account-holders/"
            f"{quote(account_holder_id, safe='')}/consumerPinCode/"
            f"{quote(parcel_id, safe='')}"
        )
        status, body = await self.auth.request("GET", path)
        if status == HTTPStatus.NOT_FOUND:
            return None
        _raise_for_status(status)
        if not isinstance(body, dict):
            message = "Parcel Pending pin response was not an object"
            raise ParcelPendingError(message)
        pin = PinCode(parcel_id, body)
        if not pin.pin_code:
            message = "Parcel Pending pin response did not include pinCode"
            raise ParcelPendingError(message)
        return pin
