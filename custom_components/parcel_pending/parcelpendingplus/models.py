"""Parcel documents returned by the Parcel Pending consumer API."""

from __future__ import annotations

from typing import Any


def _dig(data: dict[str, Any], *path: str) -> Any:
    """Return a nested value, or None when any step is missing."""
    current: Any = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _as_str(value: Any) -> str | None:
    """Return value when it is a string."""
    if isinstance(value, str):
        return value
    return None


def _as_bool(value: Any) -> bool | None:
    """Return value when it is a boolean."""
    if isinstance(value, bool):
        return value
    return None


def _as_dict(value: Any) -> dict[str, Any] | None:
    """Return value when it is a dictionary."""
    if isinstance(value, dict):
        return value
    return None


class Parcel:
    """One parcel hit from the tracking search."""

    def __init__(self, raw: dict[str, Any]) -> None:
        """Store the Elasticsearch hit unchanged."""
        self.raw = raw

    @property
    def _source(self) -> dict[str, Any]:
        """Return the hit source, or an empty mapping."""
        return _as_dict(self.raw.get("_source")) or {}

    @property
    def id(self) -> str | None:
        """Return the hit id."""
        return _as_str(self.raw.get("_id"))

    @property
    def parcel_number(self) -> str | None:
        """Return attributes.parcelNumber."""
        return _as_str(_dig(self._source, "attributes", "parcelNumber"))

    @property
    def delivery_date(self) -> str | None:
        """Return attributes.deliveryDate."""
        return _as_str(_dig(self._source, "attributes", "deliveryDate"))

    @property
    def expiration_date(self) -> str | None:
        """Return attributes.expirationDate."""
        return _as_str(_dig(self._source, "attributes", "expirationDate"))

    @property
    def perishable(self) -> bool | None:
        """Return attributes.perishable."""
        return _as_bool(_dig(self._source, "attributes", "perishable"))

    @property
    def has_pin_code(self) -> bool | None:
        """Return attributes.hasPinCode."""
        return _as_bool(_dig(self._source, "attributes", "hasPinCode"))

    @property
    def carrier(self) -> str | None:
        """Return attributes.logistician.name."""
        return _as_str(_dig(self._source, "attributes", "logistician", "name"))

    @property
    def device_location_clue(self) -> str | None:
        """Return attributes.logistician.deviceLocationClue."""
        return _as_str(
            _dig(self._source, "attributes", "logistician", "deviceLocationClue"),
        )

    @property
    def phase_name(self) -> str | None:
        """Return current.phase.name."""
        return _as_str(_dig(self._source, "current", "phase", "name"))

    @property
    def event_status(self) -> str | None:
        """Return current.event.status."""
        return _as_str(_dig(self._source, "current", "event", "status"))

    @property
    def locker(self) -> dict[str, Any] | None:
        """Return current.event.locker."""
        return _as_dict(_dig(self._source, "current", "event", "locker"))

    @property
    def tracking_status(self) -> str | None:
        """Return trackingEvent.status."""
        return _as_str(_dig(self._source, "trackingEvent", "status"))

    @property
    def is_in_device(self) -> bool | None:
        """Return trackingEvent.isInDevice."""
        return _as_bool(_dig(self._source, "trackingEvent", "isInDevice"))

    @property
    def is_blocked(self) -> bool | None:
        """Return trackingEvent.isBlocked."""
        return _as_bool(_dig(self._source, "trackingEvent", "isBlocked"))

    @property
    def is_expired(self) -> bool | None:
        """Return trackingEvent.isExpired."""
        return _as_bool(_dig(self._source, "trackingEvent", "isExpired"))

    @property
    def box_allocated(self) -> dict[str, Any] | None:
        """Return trackingEvent.boxAllocated."""
        return _as_dict(_dig(self._source, "trackingEvent", "boxAllocated"))


class PinCode:
    """A pickup code for one pending parcel."""

    def __init__(self, parcel_id: str, raw: dict[str, Any]) -> None:
        """Store the parcel id and the pin response."""
        self.parcel_id = parcel_id
        self.raw = raw

    @property
    def _pin(self) -> dict[str, Any] | str | None:
        """Return the pinCode field as the API sent it."""
        pin = self.raw.get("pinCode")
        if isinstance(pin, (dict, str)):
            return pin
        return None

    @property
    def pin_code(self) -> str | None:
        """Return the pickup code from pinCode.value, or pinCode when it is a string."""
        pin = self._pin
        if isinstance(pin, str):
            return pin
        if isinstance(pin, dict):
            return _as_str(pin.get("value"))
        return None

    @property
    def pin_type(self) -> str | None:
        """Return pinCode.type when the API sent an object."""
        pin = self._pin
        if isinstance(pin, dict):
            return _as_str(pin.get("type"))
        return None
