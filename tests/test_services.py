"""Service tests for Parcel Pending."""

from __future__ import annotations

from unittest.mock import patch

from common import TOKEN, entry_data, make_client, make_parcel, make_pin
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.parcel_pending.const import ATTR_PARCEL_ID, DOMAIN
from custom_components.parcel_pending.services import SERVICE_GET_PICKUP_CODE


def _entry() -> MockConfigEntry:
    """Return a configured account entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=TOKEN["account_holder_id"],
        data=entry_data(),
    )


async def _setup(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: object,
) -> None:
    """Set up the entry with a mocked client."""
    entry.add_to_hass(hass)
    with patch(
        "custom_components.parcel_pending.ParcelPending",
        return_value=client,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def test_get_pickup_code_service(hass: HomeAssistant) -> None:
    """Admins can fetch a pickup code as a service response."""
    client = make_client([make_parcel()])
    entry = _entry()
    await _setup(hass, entry, client)

    client.async_get_pin_code.reset_mock()
    client.async_get_pin_code.return_value = make_pin("991122")

    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_GET_PICKUP_CODE,
        {
            ATTR_CONFIG_ENTRY_ID: entry.entry_id,
            ATTR_PARCEL_ID: "parcel-1",
        },
        blocking=True,
        return_response=True,
    )

    assert result == {
        ATTR_PARCEL_ID: "parcel-1",
        "pickup_code": "991122",
        "pin_type": "text-code",
    }
    client.async_get_pin_code.assert_awaited_once_with("parcel-1")


async def test_get_pickup_code_unknown_parcel(hass: HomeAssistant) -> None:
    """Unknown parcel ids are rejected before calling the API."""
    client = make_client([make_parcel()])
    entry = _entry()
    await _setup(hass, entry, client)
    client.async_get_pin_code.reset_mock()

    try:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_GET_PICKUP_CODE,
            {
                ATTR_CONFIG_ENTRY_ID: entry.entry_id,
                ATTR_PARCEL_ID: "missing",
            },
            blocking=True,
            return_response=True,
        )
    except ServiceValidationError:
        pass
    else:
        raise AssertionError("expected ServiceValidationError")

    client.async_get_pin_code.assert_not_called()
