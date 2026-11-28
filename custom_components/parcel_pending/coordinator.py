"""Data update coordinator for Parcel Pending."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import (
    ParcelPendingAuthError,
    ParcelPendingConnectionError,
    ParcelPendingError,
)
from .const import (
    ATTR_CARRIER,
    ATTR_PARCEL_ID,
    CONF_TOKEN,
    DOMAIN,
    EVENT_NEW_PARCEL,
    EVENT_PARCEL_COLLECTED,
    LOGGER,
    UPDATE_INTERVAL,
)
from .models import ParcelState, parcel_state

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .client import ParcelPending
    from .data import ParcelPendingConfigEntry


class ParcelPendingCoordinator(DataUpdateCoordinator[dict[str, ParcelState]]):
    """Fetch pending parcels once for every entity."""

    config_entry: ParcelPendingConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ParcelPendingConfigEntry,
        client: ParcelPending,
    ) -> None:
        """Store the shared client and polling interval."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self._seen: set[str] | None = None
        self._previous: dict[str, ParcelState] = {}

    async def _async_update_data(self) -> dict[str, ParcelState]:
        """Load pending parcels and their pickup codes."""
        try:
            parcels = await self.client.async_get_pending_parcels()
            states: dict[str, ParcelState] = {}
            for parcel in parcels:
                pin = None
                if parcel.id:
                    pin = await self.client.async_get_pin_code(parcel.id)
                state = parcel_state(parcel, pin)
                if state is not None:
                    states[state.parcel_id] = state
        except ParcelPendingAuthError as err:
            raise ConfigEntryAuthFailed from err
        except ParcelPendingConnectionError as err:
            message = "Parcel Pending could not be reached"
            raise UpdateFailed(message) from err
        except ParcelPendingError as err:
            message = "Parcel Pending returned an unexpected response"
            raise UpdateFailed(message) from err
        else:
            self._publish_changes(states)
            self._store_token()
            return states

    def _publish_changes(self, states: dict[str, ParcelState]) -> None:
        """Fire arrival and collection events after the first poll."""
        current = set(states)
        if self._seen is None:
            self._seen = current
            self._previous = states
            return
        for parcel_id in current - self._seen:
            self._fire(EVENT_NEW_PARCEL, states[parcel_id])
        for parcel_id in self._seen - current:
            self._fire(EVENT_PARCEL_COLLECTED, self._previous[parcel_id])
        self._seen = current
        self._previous = states

    def _fire(self, event_type: str, state: ParcelState) -> None:
        """Publish one parcel event without the pickup code."""
        self.hass.bus.async_fire(
            event_type,
            {
                ATTR_PARCEL_ID: state.parcel_id,
                ATTR_CARRIER: state.carrier,
            },
        )

    def _store_token(self) -> None:
        """Persist a renewed access token."""
        token = self.client.auth.token
        if token is None:
            return
        stored = self.config_entry.data.get(CONF_TOKEN)
        if stored == token:
            return
        data = dict(self.config_entry.data)
        data[CONF_TOKEN] = dict(token)
        self.hass.config_entries.async_update_entry(self.config_entry, data=data)

    def parcels_at(self, location_id: str) -> list[ParcelState]:
        """Return pending parcels for one locker."""
        if not self.data:
            return []
        return [
            parcel for parcel in self.data.values() if parcel.location_id == location_id
        ]
