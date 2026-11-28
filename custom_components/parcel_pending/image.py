"""Image entities for pending Parcel Pending parcels."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.image import ImageEntity
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import CONF_TOKEN, DOMAIN
from .entity import ParcelPendingEntity

# Coordinator already serializes the fetch for this read-only platform.
PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import ParcelPendingCoordinator
    from .data import ParcelPendingConfigEntry
    from .models import ParcelState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ParcelPendingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create one image entity for each pending parcel."""
    coordinator = entry.runtime_data.coordinator
    known: set[str] = set()

    @callback
    def _sync_parcels() -> None:
        """Add new parcels and remove collected ones."""
        current = set(coordinator.data or {})
        added = [
            ParcelImageEntity(hass, coordinator, parcel_id)
            for parcel_id in current - known
        ]
        removed = known - current
        known.clear()
        known.update(current)
        if added:
            async_add_entities(added)
        if not removed:
            return
        registry = er.async_get(hass)
        account_id = entry.data[CONF_TOKEN]["account_holder_id"]
        for parcel_id in removed:
            entity_id = registry.async_get_entity_id(
                "image",
                DOMAIN,
                f"{account_id}_{parcel_id}",
            )
            if entity_id is not None:
                registry.async_remove(entity_id)

    entry.async_on_unload(coordinator.async_add_listener(_sync_parcels))
    _sync_parcels()


class ParcelImageEntity(ParcelPendingEntity, ImageEntity):
    """Courier logo for one pending parcel, with parcel fields as attributes."""

    _attr_content_type = "image/svg+xml"

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: ParcelPendingCoordinator,
        parcel_id: str,
    ) -> None:
        """Identify the image by the parcel id."""
        ParcelPendingEntity.__init__(self, coordinator)
        ImageEntity.__init__(self, hass)
        self._parcel_id = parcel_id
        self._attr_unique_id = f"{self._account_id}_{parcel_id}"
        self._carrier: str | None = None
        self._attr_name = self._name_for(self._parcel)
        self._attr_image_last_updated = dt_util.utcnow()
        if self._parcel is not None:
            self._carrier = self._parcel.carrier

    @property
    def _parcel(self) -> ParcelState | None:
        """Return the current snapshot for this parcel."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._parcel_id)

    @staticmethod
    def _name_for(parcel: ParcelState | None) -> str:
        """Return Parcel {tracking} or Parcel {id}."""
        if parcel is None:
            return "Parcel"
        tracking = parcel.tracking_number or parcel.parcel_id
        return f"Parcel {tracking}"

    @property
    def available(self) -> bool:
        """Only available while the parcel is still pending."""
        return self._parcel is not None and super().available

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the same fields as locker sensor parcels entries."""
        parcel = self._parcel
        if parcel is None:
            return {}
        return parcel.as_dict()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Refresh the name when tracking changes; reload logo on carrier change."""
        parcel = self._parcel
        if parcel is not None:
            self._attr_name = self._name_for(parcel)
            if parcel.carrier != self._carrier:
                self._carrier = parcel.carrier
                self._attr_image_last_updated = dt_util.utcnow()
                self._cached_image = None
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        """Return the courier logo SVG bytes."""
        parcel = self._parcel
        carrier = None if parcel is None else parcel.carrier
        session = async_get_clientsession(self.hass)
        return await self.coordinator.config_entry.runtime_data.logo_cache.async_get(
            session,
            carrier,
        )
