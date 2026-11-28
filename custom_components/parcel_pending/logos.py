"""Courier logo discovery and on-disk cache for Parcel Pending."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote_to_bytes

from .const import LOGGER

if TYPE_CHECKING:
    from aiohttp import ClientSession

SITE_ORIGIN = "https://myaccount.us.parcelpending.com"
_DEFAULT_SLUG = "default"
_INDEX_NAME = "_index.json"
_CACHE_ROOT = Path(__file__).parent / "cache" / "logisticians"

_FALLBACK_SVG = (
    b"<svg xmlns='http://www.w3.org/2000/svg' width='56' height='56' "
    b"viewBox='0 0 56 56'>"
    b"<rect width='56' height='56' rx='8' fill='#231f20'/>"
    b"<path d='M16 28h24M28 16v24' stroke='#ff4200' stroke-width='4' "
    b"stroke-linecap='round'/></svg>"
)

_MODULE_RE = re.compile(
    r'"\.\./assets/images/logisticians/([^"]+)\.svg"'
    r":\(\)=>a\(\(\)=>import\(`\./([^`]+)`\)"
)
_NAME_MAP_RE = re.compile(r"R=\{(.*?)\},z=\{\}", re.DOTALL)
_NAME_PAIR_RE = re.compile(r'(?:"([^"]+)"|([A-Za-z0-9_]+)):`([^`]+)`')
_DATA_URL_RE = re.compile(r"`(data:image/svg\+xml,[^`]+)`")
_ASSET_PATH_RE = re.compile(r"`(/assets/[^`]+\.svg)`")
_MAIN_JS_RE = re.compile(r'src="(/assets/main-[^"]+\.js)"')
_UTILS_JS_RE = re.compile(r"utils-[A-Za-z0-9_-]+\.js")
_SLUG_RE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass
class _LogoIndex:
    """Parsed courier maps from the Parcel Pending utils bundle."""

    names: dict[str, str]
    modules: dict[str, str]
    default_data_url: str | None = None


class LogoCache:
    """Download courier logos once and keep them under the persistent cache."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        """Store logos under the integration cache directory."""
        self._dir = cache_dir or _CACHE_ROOT
        self._locks: dict[str, asyncio.Lock] = {}
        self._index: _LogoIndex | None = None

    def _lock_for(self, slug: str) -> asyncio.Lock:
        """Return a per-slug lock."""
        lock = self._locks.get(slug)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[slug] = lock
        return lock

    def _path_for(self, slug: str) -> Path:
        """
        Return the on-disk path for one logo.

        Rejects slugs that could escape the cache directory.
        """
        if not _is_safe_slug(slug):
            message = f"Unsafe logo slug: {slug}"
            raise ValueError(message)
        root = self._dir.resolve()
        path = (self._dir / f"{slug}.svg").resolve()
        if not path.is_relative_to(root):
            message = f"Logo path escapes cache: {slug}"
            raise ValueError(message)
        return path

    def _index_path(self) -> Path:
        """Return the persisted index path."""
        return self._dir / _INDEX_NAME

    def _slug_for(self, carrier: str | None, index: _LogoIndex) -> str:
        """Resolve a carrier name to a logo slug using the live name map."""
        if not carrier:
            return _DEFAULT_SLUG
        slug = index.names.get(carrier.lower(), _DEFAULT_SLUG)
        if not _is_safe_slug(slug):
            return _DEFAULT_SLUG
        return slug

    async def async_get(self, session: ClientSession, carrier: str | None) -> bytes:
        """Return SVG bytes for a carrier, downloading when needed."""
        index = await self._async_index(session)
        slug = self._slug_for(carrier, index)
        path = self._path_for(slug)
        if path.is_file():
            return await asyncio.to_thread(path.read_bytes)

        async with self._lock_for(slug):
            if path.is_file():
                return await asyncio.to_thread(path.read_bytes)
            try:
                needs_refresh = slug not in index.modules and not (
                    slug == _DEFAULT_SLUG and index.default_data_url
                )
                if needs_refresh:
                    index = await self._async_index(session, force=True)
                    slug = self._slug_for(carrier, index)
                    path = self._path_for(slug)
                    if path.is_file():
                        return await asyncio.to_thread(path.read_bytes)
                data = await self._async_download(session, index, slug)
            except Exception:  # noqa: BLE001
                LOGGER.exception("Could not download courier logo for %s", slug)
                return _FALLBACK_SVG
            await asyncio.to_thread(self._write_svg, path, data)
            return data

    def _write_svg(self, path: Path, data: bytes) -> None:
        """Create the cache directory and write one SVG."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def _async_download(
        self,
        session: ClientSession,
        index: _LogoIndex,
        slug: str,
    ) -> bytes:
        """Fetch one logo using the discovered module map."""
        if slug == _DEFAULT_SLUG and index.default_data_url:
            return _decode_data_url(index.default_data_url)
        module = index.modules.get(slug)
        if module is None:
            if index.default_data_url:
                return _decode_data_url(index.default_data_url)
            message = f"No logo module for {slug}"
            raise LookupError(message)
        text = await self._async_text(session, f"{SITE_ORIGIN}/assets/{module}")
        return await self._async_svg_from_module(session, text)

    async def _async_svg_from_module(self, session: ClientSession, text: str) -> bytes:
        """Extract SVG bytes from a Vite logo module."""
        match = _DATA_URL_RE.search(text)
        if match:
            return _decode_data_url(match.group(1))
        match = _ASSET_PATH_RE.search(text)
        if match:
            return await self._async_bytes(session, f"{SITE_ORIGIN}{match.group(1)}")
        message = "Unrecognized courier logo module"
        raise ValueError(message)

    async def _async_index(
        self,
        session: ClientSession,
        *,
        force: bool = False,
    ) -> _LogoIndex:
        """Return the name and module maps, loading from disk or the site."""
        if self._index is not None and not force:
            return self._index
        if not force:
            loaded = await asyncio.to_thread(self._load_index)
            if loaded is not None:
                self._index = loaded
                return loaded
        index = await self._async_fetch_index(session)
        self._index = index
        await asyncio.to_thread(self._save_index, index)
        return index

    def _load_index(self) -> _LogoIndex | None:
        """Read a previously saved index."""
        path = self._index_path()
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except OSError, json.JSONDecodeError:
            return None
        if not isinstance(raw, dict):
            return None
        names = raw.get("names")
        modules = raw.get("modules")
        if not isinstance(names, dict) or not isinstance(modules, dict):
            return None
        default_url = raw.get("default_data_url")
        if default_url is not None and not isinstance(default_url, str):
            default_url = None
        return _LogoIndex(
            names={
                str(key).lower(): str(value)
                for key, value in names.items()
                if _is_safe_slug(str(value))
            },
            modules={
                str(key): str(value)
                for key, value in modules.items()
                if _is_safe_slug(str(key))
            },
            default_data_url=default_url,
        )

    def _save_index(self, index: _LogoIndex) -> None:
        """Persist the discovered maps beside the logos."""
        self._dir.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "names": index.names,
            "modules": index.modules,
        }
        if index.default_data_url is not None:
            payload["default_data_url"] = index.default_data_url
        self._index_path().write_text(json.dumps(payload), encoding="utf-8")

    async def _async_fetch_index(self, session: ClientSession) -> _LogoIndex:
        """Discover the current utils chunk and parse courier maps."""
        html = await self._async_text(session, f"{SITE_ORIGIN}/")
        main_match = _MAIN_JS_RE.search(html)
        if main_match is None:
            message = "Parcel Pending main bundle not found"
            raise LookupError(message)
        main_js = await self._async_text(session, f"{SITE_ORIGIN}{main_match.group(1)}")
        utils_js: str | None = None
        utils_name: str | None = None
        for name in _UTILS_JS_RE.findall(main_js):
            candidate = await self._async_text(session, f"{SITE_ORIGIN}/assets/{name}")
            if "images/logisticians" in candidate:
                utils_name = name
                utils_js = candidate
                break
        if utils_js is None:
            for href in re.findall(r'href="(/assets/[^"]+\.js)"', html):
                if "utils-" not in href:
                    continue
                candidate = await self._async_text(session, f"{SITE_ORIGIN}{href}")
                if "images/logisticians" in candidate:
                    utils_name = href.rsplit("/", 1)[-1]
                    utils_js = candidate
                    break
        if utils_js is None or utils_name is None:
            message = "Parcel Pending logo utils bundle not found"
            raise LookupError(message)
        names = _parse_name_map(utils_js)
        modules = {
            key: value
            for key, value in _MODULE_RE.findall(utils_js)
            if _is_safe_slug(key)
        }
        default_match = _DATA_URL_RE.search(utils_js)
        default_url = None if default_match is None else default_match.group(1)
        LOGGER.debug(
            "Loaded %s courier names and %s logo modules from %s",
            len(names),
            len(modules),
            utils_name,
        )
        return _LogoIndex(names=names, modules=modules, default_data_url=default_url)

    async def _async_text(self, session: ClientSession, url: str) -> str:
        """GET a URL and return the response body as text."""
        async with session.get(url) as response:
            response.raise_for_status()
            return await response.text()

    async def _async_bytes(self, session: ClientSession, url: str) -> bytes:
        """GET a URL and return the response body as bytes."""
        async with session.get(url) as response:
            response.raise_for_status()
            data = await response.read()
        if data.lstrip().startswith((b"<!DOCTYPE", b"<html", b"<HTML")):
            message = f"Expected SVG from {url}, got HTML"
            raise ValueError(message)
        return data


def _parse_name_map(utils_js: str) -> dict[str, str]:
    """Extract the live carrier name → slug map from the utils chunk."""
    match = _NAME_MAP_RE.search(utils_js)
    if match is None:
        return {}
    names: dict[str, str] = {}
    for quoted, bare, slug in _NAME_PAIR_RE.findall(match.group(1)):
        if not _is_safe_slug(slug):
            continue
        key = (quoted or bare).lower()
        names[key] = slug
    return names


def _is_safe_slug(slug: str) -> bool:
    """Return True when slug is a single path segment safe for cache files."""
    return bool(_SLUG_RE.fullmatch(slug))


def _decode_data_url(data_url: str) -> bytes:
    """Decode a data:image/svg+xml URL to SVG bytes."""
    header, _, payload = data_url.partition(",")
    if "base64" in header:
        return base64.b64decode(payload)
    return unquote_to_bytes(payload)
