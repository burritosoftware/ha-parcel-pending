"""Diagnostics tests for Parcel Pending."""

from __future__ import annotations

from unittest.mock import patch

from common import TOKEN, USERNAME, entry_data, make_client, make_parcel
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.parcel_pending.const import DOMAIN
from custom_components.parcel_pending.diagnostics import (
    async_get_config_entry_diagnostics,
)


async def test_diagnostics_redact_sensitive_fields(hass: HomeAssistant) -> None:
    """Diagnostics redact account identifiers and omit pickup codes."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=USERNAME,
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
    assert USERNAME not in dumped
    assert TOKEN["account_holder_id"] not in dumped
    assert result["entry"]["title"] == "**REDACTED**"
    assert result["entry"]["account_holder_id"] == "**REDACTED**"
    assert "pickup_code" not in result["parcels"][0]
    assert "pin_type" not in result["parcels"][0]
