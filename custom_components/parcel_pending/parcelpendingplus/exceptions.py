"""Errors raised by the Parcel Pending PLUS client."""


class ParcelPendingError(Exception):
    """Base error for the Parcel Pending PLUS client."""


class ParcelPendingAuthError(ParcelPendingError):
    """Credentials or the access token were rejected."""


class ParcelPendingConnectionError(ParcelPendingError):
    """The Parcel Pending API could not be reached."""
