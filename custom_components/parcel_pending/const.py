"""Constants for Parcel Pending."""

from __future__ import annotations

from datetime import timedelta
from logging import Logger, getLogger

LOGGER: Logger = getLogger(__package__)

DOMAIN = "parcel_pending"
MANUFACTURER = "Quadient"
CONF_TOKEN = "token"  # noqa: S105
UPDATE_INTERVAL = timedelta(minutes=5)

EVENT_NEW_PARCEL = "parcel_pending_new_parcel"
EVENT_PARCEL_COLLECTED = "parcel_pending_parcel_collected"

ATTR_PARCEL_ID = "parcel_id"
ATTR_CARRIER = "carrier"

STATUS_READY = "LIVCFP"
STATUS_EXPIRING = "LIVEXP"
STATUS_BLOCKED = "LIVBLK"
