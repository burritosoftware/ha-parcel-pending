"""Diagnostics tests for Parcel Pending."""

from __future__ import annotations

from unittest.mock import patch

from common import TOKEN, entry_data, make_client, make_parcel
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.parcel_pending.const import DOMAIN
from custom_components.parcel_pending.diagnostics import (
    async_get_config_entry_diagnostics,
)


async def test_diagnostics_redact_pickup_code(hass: HomeAssistant) -> None:
    """Diagnostics omit the pickup code and the stored token."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=TOKEN["account_holder_id"],
        data=entry_data(),
    )
    entry.add_to_hass(hass)
    client = make_client([make_parcel()])
    with patch(
        "custom_components.parcel_pending.ParcelPending",
        return_value=client,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    result = await async_get_config_entry_diagnostics(hass, entry)
    dumped = str(result)
    assert "482193" not in dumped
    assert TOKEN["access_token"] not in dumped
    assert result["parcels"][0]["pickup_code"] == "**REDACTED**"
