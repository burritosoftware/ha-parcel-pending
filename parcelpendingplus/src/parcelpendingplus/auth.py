"""Authenticated requests to the Parcel Pending PLUS consumer API."""

from __future__ import annotations

import base64
import binascii
import json
import socket
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, Protocol, TypedDict

if TYPE_CHECKING:
    from contextlib import AbstractAsyncContextManager

import aiohttp
from aiohttp import ClientTimeout

from parcelpendingplus.exceptions import (
    ParcelPendingAuthError,
    ParcelPendingConnectionError,
)

DEFAULT_HOST = "https://myaccount.us.parcelpending.com/api/consumer"
DEFAULT_TIMEOUT = 30
_JWT_SEGMENTS = 3


class HttpResponse(Protocol):
    """Response body yielded by the caller's HTTP session."""

    status: int

    async def text(self) -> str:
        """Return the response body."""
        ...


class HttpSession(Protocol):
    """The slice of aiohttp.ClientSession this client uses."""

    def request(
        self,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> AbstractAsyncContextManager[HttpResponse]:
        """Start a request."""
        ...


class AccessToken(TypedDict):
    """JSON-serializable Parcel Pending access token."""

    access_token: str
    expires_at: int
    account_holder_id: str


def _b64decode(segment: str) -> bytes:
    """Decode one URL-safe JWT segment."""
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def token_from_jwt(access_token: str) -> AccessToken:
    """Read id and exp from a JWT without checking its signature."""
    parts = access_token.split(".")
    if len(parts) != _JWT_SEGMENTS:
        message = "Parcel Pending token is not a JWT"
        raise ParcelPendingAuthError(message)
    try:
        payload = json.loads(_b64decode(parts[1]))
    except (
        binascii.Error,
        json.JSONDecodeError,
        UnicodeDecodeError,
        ValueError,
    ) as err:
        message = "Parcel Pending token payload could not be read"
        raise ParcelPendingAuthError(message) from err
    if not isinstance(payload, dict):
        message = "Parcel Pending token payload is not an object"
        raise ParcelPendingAuthError(message)
    account_holder_id = payload.get("id")
    expires_at = payload.get("exp")
    if not isinstance(account_holder_id, str) or not isinstance(expires_at, int):
        message = "Parcel Pending token is missing id or exp"
        raise ParcelPendingAuthError(message)
    return {
        "access_token": access_token,
        "expires_at": expires_at,
        "account_holder_id": account_holder_id,
    }


def _extract_access_token(body: Any) -> str:
    """Return a JWT from a login or renew body."""
    if isinstance(body, str) and body.count(".") == _JWT_SEGMENTS - 1:
        return body
    if isinstance(body, dict):
        token = body.get("token")
        if not isinstance(token, str):
            token = body.get("access_token")
        if isinstance(token, str):
            return token
    message = "Parcel Pending response did not include a token"
    raise ParcelPendingAuthError(message)


async def _read_body(response: HttpResponse) -> Any:
    """Return JSON when the body is JSON, otherwise the response text."""
    text = await response.text()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


class Auth:
    """Make authenticated requests to the Parcel Pending API."""

    def __init__(
        self,
        session: HttpSession,
        token: AccessToken | None = None,
        *,
        host: str = DEFAULT_HOST,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> None:
        """Store the caller-owned session and any saved token."""
        self.session = session
        self.host = host.rstrip("/")
        self.timeout = timeout
        self._token = token

    @property
    def token(self) -> AccessToken | None:
        """Return the current token dict, if any."""
        return self._token

    @property
    def access_token(self) -> str | None:
        """Return the bearer token, if any."""
        if self._token is None:
            return None
        value = self._token.get("access_token")
        if isinstance(value, str) and value:
            return value
        return None

    @property
    def account_holder_id(self) -> str | None:
        """Return the account-holder id from the token, if any."""
        if self._token is None:
            return None
        value = self._token.get("account_holder_id")
        if isinstance(value, str) and value:
            return value
        return None

    def _store_access_token(self, access_token: str) -> AccessToken:
        """Save a JWT, updating an existing token dict in place."""
        parsed = token_from_jwt(access_token)
        if self._token is None:
            self._token = parsed
            return self._token
        self._token["access_token"] = parsed["access_token"]
        self._token["expires_at"] = parsed["expires_at"]
        self._token["account_holder_id"] = parsed["account_holder_id"]
        return self._token

    async def async_login(self, login: str, password: str) -> AccessToken:
        """Exchange a username and password for an access token."""
        status, body = await self.request(
            "POST",
            "login",
            json={"login": login, "password": password},
            authenticated=False,
        )
        if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            message = "Parcel Pending rejected the login"
            raise ParcelPendingAuthError(message)
        if status >= HTTPStatus.BAD_REQUEST:
            message = f"Parcel Pending login returned HTTP {status}"
            raise ParcelPendingAuthError(message)
        if not isinstance(body, dict) or not isinstance(body.get("token"), str):
            message = "Parcel Pending login response did not include a token"
            raise ParcelPendingAuthError(message)
        return self._store_access_token(body["token"])

    async def async_renew(self) -> AccessToken:
        """Refresh the access token. The API returns the next token."""
        if self.access_token is None:
            message = "Parcel Pending token cannot be renewed without an access token"
            raise ParcelPendingAuthError(message)
        status, body = await self.request("GET", "renew", retry=False)
        if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            message = "Parcel Pending rejected the access token"
            raise ParcelPendingAuthError(message)
        if status >= HTTPStatus.BAD_REQUEST:
            message = f"Parcel Pending renew returned HTTP {status}"
            raise ParcelPendingAuthError(message)
        return self._store_access_token(_extract_access_token(body))

    async def request(  # noqa: PLR0913
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, str | int] | None = None,
        authenticated: bool = True,
        retry: bool = True,
    ) -> tuple[int, Any]:
        """Send one request and renew the token once after HTTP 401."""
        status, body = await self._send(
            method,
            path,
            json=json,
            params=params,
            authenticated=authenticated,
        )
        if (
            status == HTTPStatus.UNAUTHORIZED
            and authenticated
            and retry
            and self.access_token is not None
        ):
            await self.async_renew()
            return await self.request(
                method,
                path,
                json=json,
                params=params,
                authenticated=authenticated,
                retry=False,
            )
        return status, body

    async def _send(
        self,
        method: str,
        path: str,
        *,
        json: Any,
        params: dict[str, str | int] | None,
        authenticated: bool,
    ) -> tuple[int, Any]:
        """Perform one HTTP call with the caller's session."""
        headers: dict[str, str] = {}
        if authenticated:
            access_token = self.access_token
            if access_token is None:
                message = "Parcel Pending request is missing an access token"
                raise ParcelPendingAuthError(message)
            headers["Authorization"] = f"Bearer {access_token}"
        request_kwargs: dict[str, Any] = {
            "headers": headers,
            "timeout": ClientTimeout(total=self.timeout),
        }
        if json is not None:
            headers["Content-Type"] = "application/json"
            request_kwargs["json"] = json
        if params is not None:
            request_kwargs["params"] = params
        url = f"{self.host}/{path.lstrip('/')}"
        try:
            async with self.session.request(method, url, **request_kwargs) as response:
                return response.status, await _read_body(response)
        except TimeoutError as err:
            message = "Timeout talking to Parcel Pending"
            raise ParcelPendingConnectionError(message) from err
        except (aiohttp.ClientError, socket.gaierror) as err:
            message = "Error talking to Parcel Pending"
            raise ParcelPendingConnectionError(message) from err
