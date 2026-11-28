"""Sensor tests for Parcel Pending."""

from __future__ import annotations

from unittest.mock import patch

from common import TOKEN, entry_data, make_client, make_parcel
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.parcel_pending.const import (
    DOMAIN,
    EVENT_NEW_PARCEL,
    EVENT_PARCEL_COLLECTED,
)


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


def _location_entity_id(hass: HomeAssistant) -> str | None:
    """Return the entity id of the fixture locker sensor."""
    return er.async_get(hass).async_get_entity_id(
        "sensor",
        DOMAIN,
        f"{TOKEN['account_holder_id']}_property-1_A",
    )


async def test_location_sensor(hass: HomeAssistant) -> None:
    """A locker sensor counts the parcels waiting there."""
    client = make_client([make_parcel()])
    entry = _entry()
    await _setup(hass, entry, client)

    entity_id = _location_entity_id(hass)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "1"
    assert state.attributes["icon"] == "mdi:package-variant"
    assert state.name == "Parcel Pending 27 North - A"
    assert state.attributes["location"] == "Near the mailboxes"
    assert state.attributes["parcels"][0]["tracking_number"] == "TRACK1"
    assert "pickup_code" not in state.attributes["parcels"][0]
    assert "pin_type" not in state.attributes["parcels"][0]
    assert state.attributes["parcels"][0]["box_number"] == "12"
    client.async_get_pin_code.assert_not_called()


async def test_collected_parcel_is_removed(hass: HomeAssistant) -> None:
    """A parcel that leaves the locker removes its sensor and fires an event."""
    client = make_client([make_parcel()])
    entry = _entry()
    events: list[str] = []
    hass.bus.async_listen(
        EVENT_PARCEL_COLLECTED,
        lambda event: events.append(event.data["parcel_id"]),
    )
    hass.bus.async_listen(
        EVENT_NEW_PARCEL,
        lambda event: events.append(f"new:{event.data['parcel_id']}"),
    )
    await _setup(hass, entry, client)

    client.async_get_pending_parcels.return_value = []
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    entity_id = _location_entity_id(hass)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "0"
    assert state.attributes["icon"] == "mdi:package-variant-closed-check"
    assert events == ["parcel-1"]


async def test_new_parcel_event(hass: HomeAssistant) -> None:
    """A parcel that appears after startup fires an arrival event."""
    client = make_client([])
    entry = _entry()
    events: list[str] = []
    hass.bus.async_listen(
        EVENT_NEW_PARCEL,
        lambda event: events.append(event.data["parcel_id"]),
    )
    await _setup(hass, entry, client)

    client.async_get_pending_parcels.return_value = [make_parcel("parcel-2")]
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert events == ["parcel-2"]


async def test_unload(hass: HomeAssistant) -> None:
    """The config entry unloads its sensor platform."""
    client = make_client([make_parcel()])
    entry = _entry()
    await _setup(hass, entry, client)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    state = hass.states.get("sensor.parcel_pending_27_north_a")
    assert state is not None
    assert state.state == "unavailable"
