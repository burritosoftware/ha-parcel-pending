"""
Live calls against a Parcel Pending account.

Reads PARCELPENDING_LOGIN and PARCELPENDING_PASSWORD from the environment.
A gitignored .env file at the repository root is loaded when those variables
are not already set. The test is skipped when neither source has both values.
"""

from __future__ import annotations

import os
from pathlib import Path

import aiohttp
import pytest
from parcelpendingplus.api import PENDING_STATUSES

from parcelpendingplus import Auth, ParcelPending

_ROOT = Path(__file__).resolve().parents[2]


def _load_env_file(path: Path) -> None:
    """Load KEY=VALUE lines without overriding existing variables."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _credential(name: str) -> str:
    """Return one credential, loading .env files on first use."""
    _load_env_file(_ROOT / ".env")
    _load_env_file(_ROOT / "parcelpendingplus" / ".env")
    return os.environ.get(name, "")


pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not _credential("PARCELPENDING_LOGIN")
        or not _credential("PARCELPENDING_PASSWORD"),
        reason=(
            "Set PARCELPENDING_LOGIN and PARCELPENDING_PASSWORD, "
            "or add them to the gitignored .env file"
        ),
    ),
]


async def test_live_pending_parcels() -> None:
    """Log in, list locker parcels, fetch pickup codes, and renew the token."""
    async with aiohttp.ClientSession() as session:
        client = ParcelPending(Auth(session))
        token = await client.async_login(
            _credential("PARCELPENDING_LOGIN"),
            _credential("PARCELPENDING_PASSWORD"),
        )
        parcels = await client.async_get_pending_parcels()
        pins = []
        for parcel in parcels:
            assert parcel.id
            pins.append(await client.async_get_pin_code(parcel.id))
        assert parcels
        for parcel, pin in zip(parcels, pins, strict=True):
            assert parcel.event_status in PENDING_STATUSES
            if parcel.has_pin_code:
                assert pin is not None
                assert pin.pin_code
                assert pin.parcel_id == parcel.id
        renewed = await client.async_renew()
        again = await client.async_get_pending_parcels()

    assert token["account_holder_id"]
    assert token["expires_at"] > 0
    assert token["access_token"].count(".") == 2
    assert renewed["account_holder_id"] == token["account_holder_id"]
    assert renewed["expires_at"] > 0
    assert renewed["access_token"].count(".") == 2
    assert {parcel.id for parcel in again} == {parcel.id for parcel in parcels}
    statuses = sorted({parcel.event_status for parcel in parcels})
    found = sum(pin is not None for pin in pins)
    print(f"pending={len(parcels)} statuses={statuses} pins={found}")  # noqa: T201
