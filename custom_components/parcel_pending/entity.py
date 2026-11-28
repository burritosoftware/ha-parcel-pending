"""Base entity for Parcel Pending."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_TOKEN, DOMAIN, MANUFACTURER
from .coordinator import ParcelPendingCoordinator


class ParcelPendingEntity(CoordinatorEntity[ParcelPendingCoordinator]):
    """Entity attached to one Parcel Pending account."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ParcelPendingCoordinator) -> None:
        """Attach the account device."""
        super().__init__(coordinator)
        account_id = coordinator.config_entry.data[CONF_TOKEN]["account_holder_id"]
        self._account_id = account_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, account_id)},
            manufacturer=MANUFACTURER,
            model="Parcel Pending",
            name="Parcel Pending",
        )
