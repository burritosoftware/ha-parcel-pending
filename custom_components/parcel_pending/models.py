"""Snapshots of pending parcels stored by the coordinator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from parcelpendingplus.models import Parcel, PinCode


@dataclass(frozen=True)
class ParcelState:
    """Fields exposed for one pending parcel."""

    parcel_id: str
    location_id: str
    location_name: str
    carrier: str | None
    tracking_number: str | None
    status: str | None
    location: str | None
    box_number: str | None
    box_size: str | None
    delivery_date: str | None
    expiration_date: str | None
    perishable: bool | None
    pickup_code: str | None
    pin_type: str | None

    def as_dict(self, *, include_pickup_code: bool = True) -> dict[str, Any]:
        """Return the attribute mapping for this parcel."""
        data = {
            "id": self.parcel_id,
            "carrier": self.carrier,
            "tracking_number": self.tracking_number,
            "status": self.status,
            "location": self.location,
            "box_number": self.box_number,
            "box_size": self.box_size,
            "delivery_date": self.delivery_date,
            "expiration_date": self.expiration_date,
            "perishable": self.perishable,
            "pin_type": self.pin_type,
        }
        if include_pickup_code:
            data["pickup_code"] = self.pickup_code
        return data


def _attributes(parcel: Parcel) -> dict[str, Any]:
    """Return the tracking attributes, or an empty mapping."""
    raw = parcel.raw
    if not isinstance(raw, dict):
        return {}
    source = raw.get("_source")
    if not isinstance(source, dict):
        return {}
    attributes = source.get("attributes")
    if isinstance(attributes, dict):
        return attributes
    return {}


def _named(value: Any, key: str) -> str | None:
    """Return a non-empty string field from a nested object."""
    if not isinstance(value, dict):
        return None
    field = value.get(key)
    if isinstance(field, str) and field:
        return field
    return None


def parcel_state(parcel: Parcel, pin: PinCode | None) -> ParcelState | None:
    """Build a snapshot from a library parcel and its pickup code."""
    if not parcel.id:
        return None
    locker = parcel.locker if isinstance(parcel.locker, dict) else {}
    box_number = locker.get("boxNumber")
    box_size = locker.get("size")
    attributes = _attributes(parcel)
    device_location_id = _named(attributes.get("logistician"), "deviceLocationId")
    property_name = _named(attributes.get("property"), "name")
    property_id = _named(attributes.get("property"), "id")
    if property_name and device_location_id:
        location_name = f"{property_name} - {device_location_id}"
    else:
        location_name = property_name or device_location_id or "Locker"
    if property_id and device_location_id:
        location_id = f"{property_id}_{device_location_id}"
    else:
        location_id = device_location_id or location_name
    return ParcelState(
        parcel_id=parcel.id,
        location_id=location_id,
        location_name=location_name,
        carrier=parcel.carrier,
        tracking_number=parcel.parcel_number,
        status=parcel.event_status,
        location=parcel.device_location_clue,
        box_number=box_number if isinstance(box_number, str) else None,
        box_size=box_size if isinstance(box_size, str) else None,
        delivery_date=parcel.delivery_date,
        expiration_date=parcel.expiration_date,
        perishable=parcel.perishable,
        pickup_code=None if pin is None else pin.pin_code,
        pin_type=None if pin is None else pin.pin_type,
    )
