"""Helpers for Parcel Pending client tests."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from collections.abc import Callable

FIXTURES = Path(__file__).parent / "fixtures"
HOST = "https://myaccount.us.parcelpending.com/api/consumer"


def load_json(name: str) -> Any:
    """Load a redacted JSON fixture."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_jwt(account_holder_id: str, expires_at: int) -> str:
    """Build an unsigned JWT with the claims the client reads."""

    def segment(value: dict[str, Any]) -> str:
        raw = json.dumps(value, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    header = segment({"alg": "HS256", "typ": "JWT"})
    payload = segment(
        {
            "id": account_holder_id,
            "exp": expires_at,
            "iat": expires_at - 7200,
        },
    )
    return f"{header}.{payload}.sig"


@dataclass
class Call:
    """One request observed by the fake session."""

    method: str
    url: str
    headers: dict[str, str]
    json: Any
    params: dict[str, str | int] | None


class _Response:
    """Async context manager that serves one canned body."""

    def __init__(self, status: int, payload: Any) -> None:
        """Store the status and JSON payload."""
        self.status = status
        self._payload = payload

    async def text(self) -> str:
        """Return the payload as JSON text."""
        return json.dumps(self._payload)

    async def __aenter__(self) -> Self:
        """Return this response."""
        return self

    async def __aexit__(self, *_exc: object) -> None:
        """Close the response."""


class _Route:
    """One scripted answer for a matching request."""

    def __init__(
        self,
        method: str,
        url_part: str,
        *,
        status: int,
        payload: Any,
        exception: BaseException | None,
        callback: Callable[..., tuple[int, Any]] | None,
        repeat: bool,
    ) -> None:
        """Store the match rule and the answer."""
        self.method = method
        self.url_part = url_part
        self.status = status
        self.payload = payload
        self.exception = exception
        self.callback = callback
        self.repeat = repeat
        self.used = False


class FakeSession:
    """Stand-in for aiohttp.ClientSession that records requests."""

    def __init__(self) -> None:
        """Start with no scripted routes."""
        self.calls: list[Call] = []
        self._routes: list[_Route] = []

    def add(
        self,
        method: str,
        url_part: str,
        *,
        status: int = 200,
        payload: Any = None,
        exception: BaseException | None = None,
        callback: Callable[..., tuple[int, Any]] | None = None,
        repeat: bool = False,
    ) -> None:
        """Queue a response for requests whose URL contains url_part."""
        self._routes.append(
            _Route(
                method,
                url_part,
                status=status,
                payload=payload,
                exception=exception,
                callback=callback,
                repeat=repeat,
            ),
        )

    def request(self, method: str, url: str, **kwargs: Any) -> _Response:
        """Record the call and return the next matching response."""
        self.calls.append(
            Call(
                method=method,
                url=url,
                headers=dict(kwargs.get("headers") or {}),
                json=kwargs.get("json"),
                params=kwargs.get("params"),
            ),
        )
        for route in self._routes:
            if route.method != method or route.url_part not in url:
                continue
            if route.used and not route.repeat:
                continue
            route.used = True
            if route.exception is not None:
                raise route.exception
            if route.callback is not None:
                status, payload = route.callback(url, **kwargs)
                return _Response(status, payload)
            return _Response(route.status, route.payload)
        message = f"Unexpected {method} {url}"
        raise AssertionError(message)
