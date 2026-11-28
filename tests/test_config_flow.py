"""Config flow tests for Parcel Pending."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from common import PASSWORD, TOKEN, USERNAME, entry_data, make_client
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.parcel_pending.client import (
    ParcelPendingAuthError,
    ParcelPendingConnectionError,
    ParcelPendingError,
)
from custom_components.parcel_pending.const import CONF_TOKEN, DOMAIN


async def _start(hass: HomeAssistant, client: object) -> dict:
    """Open the user step with a mocked client."""
    with patch(
        "custom_components.parcel_pending.config_flow.ParcelPending",
        return_value=client,
    ):
        return await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": "user"},
        )


async def test_user_flow_creates_entry(hass: HomeAssistant) -> None:
    """A valid login creates one config entry."""
    client = make_client()
    result = await _start(hass, client)
    assert result["type"] is FlowResultType.FORM

    with patch(
        "custom_components.parcel_pending.config_flow.ParcelPending",
        return_value=client,
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == USERNAME
    assert result["result"].unique_id == TOKEN["account_holder_id"]
    assert result["result"].data[CONF_TOKEN] == TOKEN


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (ParcelPendingAuthError("rejected"), "invalid_auth"),
        (ParcelPendingConnectionError("offline"), "cannot_connect"),
        (ParcelPendingError("bad"), "unknown"),
    ],
)
async def test_user_flow_recovers(
    hass: HomeAssistant,
    error: Exception,
    key: str,
) -> None:
    """A failed login can be corrected on the next submit."""
    client = make_client(login_side_effect=[error, dict(TOKEN)])
    result = await _start(hass, client)
    with patch(
        "custom_components.parcel_pending.config_flow.ParcelPending",
        return_value=client,
    ):
        failed = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
        )
        assert failed["type"] is FlowResultType.FORM
        assert failed["errors"]["base"] == key
        created = await hass.config_entries.flow.async_configure(
            failed["flow_id"],
            {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
        )
    assert created["type"] is FlowResultType.CREATE_ENTRY


async def test_duplicate_account_aborts(hass: HomeAssistant) -> None:
    """The same account cannot be added twice."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=TOKEN["account_holder_id"],
        data=entry_data(),
    ).add_to_hass(hass)
    client = make_client()
    result = await _start(hass, client)
    with patch(
        "custom_components.parcel_pending.config_flow.ParcelPending",
        return_value=client,
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_password(hass: HomeAssistant) -> None:
    """Reauth stores a new password and token."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=TOKEN["account_holder_id"],
        data=entry_data(),
    )
    entry.add_to_hass(hass)
    client = make_client()
    renewed = {**TOKEN, "access_token": "header.payload.new"}
    client.async_login.return_value = renewed
    with patch(
        "custom_components.parcel_pending.config_flow.ParcelPending",
        return_value=client,
    ):
        result = await entry.start_reauth_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_PASSWORD: "new-secret"},
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "new-secret"
    assert entry.data[CONF_TOKEN]["access_token"] == "header.payload.new"
