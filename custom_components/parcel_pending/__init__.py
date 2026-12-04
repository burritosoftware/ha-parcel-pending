"""Parcel Pending locker parcels for Home Assistant."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.const import Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from parcelpendingplus import Auth, ParcelPending

from .const import CONF_TOKEN
from .coordinator import ParcelPendingCoordinator
from .data import ParcelPendingData
from .logos import LogoCache
from .services import async_setup_services

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import ParcelPendingConfigEntry

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.IMAGE]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ParcelPendingConfigEntry,
) -> bool:
    """Set up Parcel Pending from a config entry."""
    token = dict(entry.data[CONF_TOKEN])
    client = ParcelPending(Auth(async_get_clientsession(hass), token))
    coordinator = ParcelPendingCoordinator(hass, entry, client)
    entry.runtime_data = ParcelPendingData(
        client=client,
        coordinator=coordinator,
        logo_cache=LogoCache(),
    )
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_setup_services(hass)
    return True


async def async_unload_entry(
    hass: HomeAssistant,
    entry: ParcelPendingConfigEntry,
) -> bool:
    """Unload Parcel Pending."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
