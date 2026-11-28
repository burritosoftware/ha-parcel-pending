"""Load the bundled parcelpendingplus package without publishing it."""

from __future__ import annotations

import sys
from pathlib import Path

_COMPONENT_ROOT = str(Path(__file__).resolve().parent)
if _COMPONENT_ROOT not in sys.path:
    sys.path.insert(0, _COMPONENT_ROOT)

from parcelpendingplus import (  # noqa: E402
    Auth,
    ParcelPending,
    ParcelPendingAuthError,
    ParcelPendingConnectionError,
    ParcelPendingError,
)

__all__ = [
    "Auth",
    "ParcelPending",
    "ParcelPendingAuthError",
    "ParcelPendingConnectionError",
    "ParcelPendingError",
]
