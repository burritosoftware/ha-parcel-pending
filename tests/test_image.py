"""Image entity tests for Parcel Pending."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from common import TOKEN, entry_data, make_client, make_parcel
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.parcel_pending.const import DOMAIN, EVENT_PARCEL_COLLECTED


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
    """Set up the entry with a mocked client and logo cache."""
    entry.add_to_hass(hass)
    with (
        patch(
            "custom_components.parcel_pending.ParcelPending",
            return_value=client,
        ),
        patch(
            "custom_components.parcel_pending.logos.LogoCache.async_get",
            new_callable=AsyncMock,
            return_value=b"<svg/>",
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def _image_entity_id(hass: HomeAssistant, parcel_id: str = "parcel-1") -> str | None:
    """Return the entity id of a parcel image."""
    return er.async_get(hass).async_get_entity_id(
        "image",
        DOMAIN,
        f"{TOKEN['account_holder_id']}_{parcel_id}",
    )


async def test_parcel_image_entity(hass: HomeAssistant) -> None:
    """A pending parcel creates an image named by tracking number."""
    client = make_client([make_parcel()])
    entry = _entry()
    await _setup(hass, entry, client)

    entity_id = _image_entity_id(hass)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.name == "Parcel Pending Parcel TRACK1"
    assert state.attributes["content_type"] == "image/svg+xml"
    # Image state is image_last_updated; keep it at delivery time.
    assert state.state == "2026-11-27T15:00:00+00:00"

    locker_id = er.async_get(hass).async_get_entity_id(
        "sensor",
        DOMAIN,
        f"{TOKEN['account_holder_id']}_property-1_A",
    )
    assert locker_id is not None
    locker = hass.states.get(locker_id)
    assert locker is not None
    parcel_attrs = dict(locker.attributes["parcels"][0])
    image_attrs = {
        key: state.attributes[key] for key in parcel_attrs if key in state.attributes
    }
    assert image_attrs == parcel_attrs


async def test_collected_parcel_removes_image(hass: HomeAssistant) -> None:
    """Collecting a parcel removes its image entity."""
    client = make_client([make_parcel()])
    entry = _entry()
    events: list[str] = []
    hass.bus.async_listen(
        EVENT_PARCEL_COLLECTED,
        lambda event: events.append(event.data["parcel_id"]),
    )
    await _setup(hass, entry, client)

    entity_id = _image_entity_id(hass)
    assert entity_id is not None

    client.async_get_pending_parcels.return_value = []
    with patch(
        "custom_components.parcel_pending.logos.LogoCache.async_get",
        new_callable=AsyncMock,
        return_value=b"<svg/>",
    ):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

    assert _image_entity_id(hass) is None
    assert events == ["parcel-1"]


async def test_new_parcel_adds_image(hass: HomeAssistant) -> None:
    """A parcel that appears after startup gets an image entity."""
    client = make_client([])
    entry = _entry()
    await _setup(hass, entry, client)
    assert _image_entity_id(hass, "parcel-2") is None

    client.async_get_pending_parcels.return_value = [make_parcel("parcel-2")]
    with patch(
        "custom_components.parcel_pending.logos.LogoCache.async_get",
        new_callable=AsyncMock,
        return_value=b"<svg/>",
    ):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

    entity_id = _image_entity_id(hass, "parcel-2")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.name == "Parcel Pending Parcel TRACK1"


async def test_refresh_does_not_prefetch_existing_parcels(
    hass: HomeAssistant,
) -> None:
    """Unchanged parcels do not re-prefetch logos or bump image_last_updated."""
    client = make_client([make_parcel()])
    entry = _entry()
    await _setup(hass, entry, client)

    entity_id = _image_entity_id(hass)
    assert entity_id is not None
    before = hass.states.get(entity_id)
    assert before is not None
    assert before.state == "2026-11-27T15:00:00+00:00"

    with patch(
        "custom_components.parcel_pending.logos.LogoCache.async_prefetch",
        new_callable=AsyncMock,
    ) as prefetch:
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

    prefetch.assert_not_called()
    after = hass.states.get(entity_id)
    assert after is not None
    assert after.state == before.state
