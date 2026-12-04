"""Runtime types for Parcel Pending."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from parcelpendingplus import ParcelPending

    from .coordinator import ParcelPendingCoordinator
    from .logos import LogoCache


type ParcelPendingConfigEntry = ConfigEntry[ParcelPendingData]


@dataclass
class ParcelPendingData:
    """Objects kept for one Parcel Pending config entry."""

    client: ParcelPending
    coordinator: ParcelPendingCoordinator
    logo_cache: LogoCache
