"""Tests for courier logo caching."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any, Self
from unittest.mock import MagicMock
from urllib.parse import quote

import pytest

from custom_components.parcel_pending import logos
from custom_components.parcel_pending.logos import LogoCache

if TYPE_CHECKING:
    from pathlib import Path

SVG = b"<svg xmlns='http://www.w3.org/2000/svg'><rect/></svg>"
DEFAULT_SVG = b"<svg xmlns='http://www.w3.org/2000/svg' id='default'/>"
DATA_URL = "data:image/svg+xml," + quote(SVG.decode("ascii"))
DEFAULT_DATA_URL = "data:image/svg+xml," + quote(DEFAULT_SVG.decode("ascii"))


class _Resp:
    """Minimal aiohttp response stub."""

    def __init__(self, *, text: str | None = None, data: bytes | None = None) -> None:
        self._text = text
        self._data = data

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    async def text(self) -> str:
        assert self._text is not None
        return self._text

    async def read(self) -> bytes:
        assert self._data is not None
        return self._data


def _session(mapping: dict[str, _Resp]) -> MagicMock:
    """Return a session whose get() looks up responses by URL suffix."""

    def _get(url: str, **_kwargs: Any) -> _Resp:
        for key, resp in mapping.items():
            if url.endswith(key) or url == key:
                return resp
        message = f"unexpected url {url}"
        raise AssertionError(message)

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    return session


def _utils_js() -> str:
    """Return a fake utils chunk with a sample live name map."""
    return (
        "var L=`default`,"
        'R={"example carrier":`example-carrier`,"other co":`other-co`},z={};'
        f"ignored=`{DEFAULT_DATA_URL}`;"
        '"../assets/images/logisticians/example-carrier.svg":'
        "()=>a(()=>import(`./example-carrier-test.js`),__vite__mapDeps([0,1]))"
        '"../assets/images/logisticians/other-co.svg":'
        "()=>a(()=>import(`./other-co-test.js`),__vite__mapDeps([1,1]))"
    )


def _site_mapping() -> dict[str, _Resp]:
    """Return a site graph shaped like the real HomePage → ParcelsList → utils path."""
    return {
        "https://example.test/": _Resp(
            text='<script type="module" src="/assets/main-test.js"></script>'
        ),
        "/assets/main-test.js": _Resp(text="import(`./HomePage-test.js`)"),
        "/assets/HomePage-test.js": _Resp(text="import(`./ParcelsList-test.js`)"),
        "/assets/ParcelsList-test.js": _Resp(text='from"./utils-test.js"'),
        "/assets/utils-test.js": _Resp(text=_utils_js()),
        "/assets/example-carrier-test.js": _Resp(
            text=f"var t;t=`{DATA_URL}`;export{{t as default}};"
        ),
    }


@pytest.mark.asyncio
async def test_logo_cache_parses_live_map_and_caches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A miss discovers maps from the site, writes SVG, and later hits disk."""
    monkeypatch.setattr(logos, "SITE_ORIGIN", "https://example.test")
    session = _session(_site_mapping())

    cache = LogoCache(cache_dir=tmp_path)
    first = await cache.async_get(session, "Example Carrier")
    assert first == SVG
    assert (tmp_path / "example-carrier.svg").is_file()
    index = json.loads((tmp_path / "_index.json").read_text(encoding="utf-8"))
    assert index["names"]["example carrier"] == "example-carrier"
    assert "example-carrier" in index["modules"]

    session.get.reset_mock()
    second = await cache.async_get(session, "Example Carrier")
    assert second == SVG
    session.get.assert_not_called()


@pytest.mark.asyncio
async def test_unknown_carrier_uses_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Carriers missing from the live map use the default logo."""
    monkeypatch.setattr(logos, "SITE_ORIGIN", "https://example.test")
    mapping = _site_mapping()
    mapping.pop("/assets/example-carrier-test.js")
    session = _session(mapping)

    cache = LogoCache(cache_dir=tmp_path)
    data = await cache.async_get(session, "SpeedX")
    assert data == DEFAULT_SVG
    assert (tmp_path / "default.svg").is_file()


@pytest.mark.asyncio
async def test_unsafe_slug_does_not_escape_cache(tmp_path: Path) -> None:
    """Path-like slugs fall back to default and never write outside the cache."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    (cache_dir / "_index.json").write_text(
        json.dumps(
            {
                "names": {"evil co": "../../../evil"},
                "modules": {},
                "default_data_url": DEFAULT_DATA_URL,
            }
        ),
        encoding="utf-8",
    )

    cache = LogoCache(cache_dir=cache_dir)
    data = await cache.async_get(MagicMock(), "Evil Co")
    assert data == DEFAULT_SVG
    assert (cache_dir / "default.svg").is_file()
    assert not (tmp_path / "evil.svg").exists()
    assert not any("evil.svg" in files for _root, _dirs, files in os.walk(tmp_path))


def test_path_for_rejects_traversal(tmp_path: Path) -> None:
    """_path_for refuses slugs that are not a single safe segment."""
    cache = LogoCache(cache_dir=tmp_path)
    with pytest.raises(ValueError, match="Unsafe logo slug"):
        cache._path_for("../../evil")  # noqa: SLF001


@pytest.mark.asyncio
async def test_discovery_failure_returns_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Index discovery errors become the in-memory fallback, not an HTTP 500."""
    monkeypatch.setattr(logos, "SITE_ORIGIN", "https://example.test")
    session = _session(
        {
            "https://example.test/": _Resp(
                text='<script type="module" src="/assets/main-test.js"></script>'
            ),
            "/assets/main-test.js": _Resp(text="import(`./HomePage-test.js`)"),
            "/assets/HomePage-test.js": _Resp(text="// no logo maps here"),
        }
    )

    cache = LogoCache(cache_dir=tmp_path)
    data = await cache.async_get(session, "Example Carrier")
    assert data.startswith(b"<svg")
    assert not (tmp_path / "_index.json").exists()


@pytest.mark.asyncio
async def test_get_cached_reads_prefetch_without_network(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After prefetch, get_cached serves bytes and does not call the session."""
    monkeypatch.setattr(logos, "SITE_ORIGIN", "https://example.test")
    session = _session(_site_mapping())
    cache = LogoCache(cache_dir=tmp_path)

    await cache.async_prefetch(session, {"Example Carrier"})
    session.get.reset_mock()

    assert cache.get_cached("Example Carrier") == SVG
    session.get.assert_not_called()


def test_get_cached_is_memory_only(tmp_path: Path) -> None:
    """get_cached ignores on-disk files until async_get has loaded them."""
    (tmp_path / "example-carrier.svg").write_bytes(SVG)
    (tmp_path / "_index.json").write_text(
        json.dumps(
            {
                "names": {"example carrier": "example-carrier"},
                "modules": {"example-carrier": "example-carrier-test.js"},
            }
        ),
        encoding="utf-8",
    )
    cache = LogoCache(cache_dir=tmp_path)

    assert cache.get_cached("Example Carrier") == logos._FALLBACK_SVG  # noqa: SLF001
