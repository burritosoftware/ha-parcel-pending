"""Image entities for pending Parcel Pending parcels."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.image import ImageEntity
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import CONF_TOKEN, DOMAIN, LOGGER
from .entity import ParcelPendingEntity

# Coordinator already serializes the fetch for this read-only platform.
PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from datetime import datetime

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
    entities: dict[str, ParcelImageEntity] = {}

    async def _async_prefetch(
        carriers: set[str | None],
        parcel_ids: set[str],
    ) -> None:
        """Download logos for new parcels, then refresh only those entities."""
        session = async_get_clientsession(hass)
        await entry.runtime_data.logo_cache.async_prefetch(session, carriers)
        for parcel_id in parcel_ids:
            entity = entities.get(parcel_id)
            if entity is not None:
                entity.async_mark_logo_ready()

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
        for entity in added:
            entities[entity.parcel_id] = entity
        for parcel_id in removed:
            entities.pop(parcel_id, None)
        if added:
            async_add_entities(added)
            # Prefetch only for new parcels (not on every coordinator poll).
            data = coordinator.data or {}
            parcel_ids = {entity.parcel_id for entity in added}
            carriers = {
                parcel.carrier
                for parcel_id in parcel_ids
                if (parcel := data.get(parcel_id)) is not None
            }
            hass.async_create_task(
                _async_prefetch(carriers, parcel_ids),
                name=f"{DOMAIN}_prefetch_logos",
            )
        if removed:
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
        # Image state is image_last_updated; use delivery time so it stays stable.
        self._attr_image_last_updated = self._delivery_updated(self._parcel)
        if self._parcel is not None:
            self._carrier = self._parcel.carrier

    @property
    def parcel_id(self) -> str:
        """Return the Parcel Pending parcel id."""
        return self._parcel_id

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

    @staticmethod
    def _delivery_updated(parcel: ParcelState | None) -> datetime:
        """Return delivery time for image state, or now if missing."""
        if parcel is not None and parcel.delivery_date:
            parsed = dt_util.parse_datetime(parcel.delivery_date)
            if parsed is not None:
                return dt_util.as_utc(parsed)
        return dt_util.utcnow()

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
    def async_mark_logo_ready(self) -> None:
        """Refresh the picture after a logo was prefetched; keep delivery state."""
        if self.hass is None:
            return
        self._attr_image_last_updated = self._delivery_updated(self._parcel)
        self._cached_image = None
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Refresh the name when tracking changes; reload logo on carrier change."""
        parcel = self._parcel
        if parcel is not None:
            self._attr_name = self._name_for(parcel)
            self._attr_image_last_updated = self._delivery_updated(parcel)
            if parcel.carrier != self._carrier:
                previous = self._carrier
                self._carrier = parcel.carrier
                self._cached_image = None
                LOGGER.debug(
                    "Carrier changed for %s (%s → %s); prefetching logo",
                    self._parcel_id,
                    previous,
                    parcel.carrier,
                )
                self.hass.async_create_task(
                    self._async_prefetch_carrier(parcel.carrier),
                    name=f"{DOMAIN}_prefetch_{self._parcel_id}",
                )
        super()._handle_coordinator_update()

    async def _async_prefetch_carrier(self, carrier: str | None) -> None:
        """Fetch one carrier logo, then refresh the entity picture."""
        session = async_get_clientsession(self.hass)
        await self.coordinator.config_entry.runtime_data.logo_cache.async_get(
            session,
            carrier,
        )
        self.async_mark_logo_ready()

    async def async_image(self) -> bytes | None:
        """Return the prefetched courier logo (no network)."""
        parcel = self._parcel
        carrier = None if parcel is None else parcel.carrier
        return self.coordinator.config_entry.runtime_data.logo_cache.get_cached(
            carrier,
        )
