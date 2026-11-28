"""Sensors for Parcel Pending locker locations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass

from .entity import ParcelPendingEntity

# Coordinator already serializes the fetch for this read-only platform.
PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import ParcelPendingCoordinator
    from .data import ParcelPendingConfigEntry

ICON_WAITING = "mdi:package-variant"
ICON_EMPTY = "mdi:package-variant-closed-check"


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: ParcelPendingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create one sensor for each locker location."""
    coordinator = entry.runtime_data.coordinator
    known: set[str] = set()

    def _add_locations() -> None:
        """Add a sensor for each locker that has not been seen yet."""
        current = {
            parcel.location_id: parcel.location_name
            for parcel in (coordinator.data or {}).values()
        }
        added = [
            LocationSensor(coordinator, location_id, name)
            for location_id, name in current.items()
            if location_id not in known
        ]
        known.update(current)
        if added:
            async_add_entities(added)

    entry.async_on_unload(coordinator.async_add_listener(_add_locations))
    _add_locations()


class LocationSensor(ParcelPendingEntity, SensorEntity):
    """The number of parcels waiting at one locker."""

    _attr_native_unit_of_measurement = "parcels"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: ParcelPendingCoordinator,
        location_id: str,
        name: str,
    ) -> None:
        """Identify the sensor by the locker location."""
        super().__init__(coordinator)
        self._location_id = location_id
        self._attr_unique_id = f"{self._account_id}_{location_id}"
        self._attr_name = name

    @property
    def native_value(self) -> int:
        """Return how many parcels are waiting at this locker."""
        return len(self.coordinator.parcels_at(self._location_id))

    @property
    def icon(self) -> str:
        """Show an open package when something is waiting."""
        if self.native_value:
            return ICON_WAITING
        return ICON_EMPTY

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the parcels waiting at this locker."""
        parcels = self.coordinator.parcels_at(self._location_id)
        location = self._attr_name
        if parcels:
            location = parcels[0].location
        return {
            "location": location,
            "parcels": [
                parcel.as_dict() for parcel in parcels
            ],
        }
