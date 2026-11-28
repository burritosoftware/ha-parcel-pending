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
_JS_FILE_RE = re.compile(
    r"(?:import\([`\"]\./|from\"\./|/assets/)([A-Za-z0-9_.@%-]+\.js)"
)
_SLUG_RE = re.compile(r"^[A-Za-z0-9_-]+$")
# Cap discovery so a broken site cannot fan out forever.
_MAX_BUNDLE_FETCHES = 40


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
        # carrier.lower() → SVG bytes, filled by async_get / disk reads.
        self._by_carrier: dict[str, bytes] = {}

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

    @staticmethod
    def _carrier_key(carrier: str | None) -> str:
        """Normalize a carrier name for the in-memory map."""
        return (carrier or "").lower()

    def get_cached(self, carrier: str | None) -> bytes:
        """
        Return a previously fetched logo without touching the network.

        Used by the image proxy path so requests stay cheap after prefetch.
        """
        key = self._carrier_key(carrier)
        cached = self._by_carrier.get(key)
        if cached is not None:
            return cached
        index = self._index
        if index is None:
            index = self._load_index()
            self._index = index
        if index is None:
            return _FALLBACK_SVG
        try:
            slug = self._slug_for(carrier, index)
            path = self._path_for(slug)
        except ValueError:
            return _FALLBACK_SVG
        if path.is_file():
            data = path.read_bytes()
            self._by_carrier[key] = data
            return data
        return _FALLBACK_SVG

    async def async_prefetch(
        self,
        session: ClientSession,
        carriers: set[str | None],
    ) -> None:
        """Download logos for the given carriers into the persistent cache."""
        for carrier in carriers:
            await self.async_get(session, carrier)

    async def async_get(self, session: ClientSession, carrier: str | None) -> bytes:
        """Return SVG bytes for a carrier, downloading when needed."""
        key = self._carrier_key(carrier)
        cached = self._by_carrier.get(key)
        if cached is not None:
            return cached
        try:
            return await self._async_fetch(session, key, carrier)
        except Exception:  # noqa: BLE001
            LOGGER.exception("Could not download courier logo for %s", carrier)
            self._by_carrier[key] = _FALLBACK_SVG
            return _FALLBACK_SVG

    async def _async_fetch(
        self,
        session: ClientSession,
        key: str,
        carrier: str | None,
    ) -> bytes:
        """Resolve a logo from disk cache or download it."""
        index = await self._async_index(session)
        slug = self._slug_for(carrier, index)
        path = self._path_for(slug)
        data = await self._async_read_file(key, path)
        if data is not None:
            return data

        async with self._lock_for(slug):
            cached = self._by_carrier.get(key)
            if cached is not None:
                return cached
            data = await self._async_read_file(key, path)
            if data is not None:
                return data
            needs_refresh = slug not in index.modules and not (
                slug == _DEFAULT_SLUG and index.default_data_url
            )
            if needs_refresh:
                index = await self._async_index(session, force=True)
                slug = self._slug_for(carrier, index)
                path = self._path_for(slug)
                data = await self._async_read_file(key, path)
                if data is not None:
                    return data
            data = await self._async_download(session, index, slug)
            await asyncio.to_thread(self._write_svg, path, data)
            self._by_carrier[key] = data
            return data

    async def _async_read_file(self, key: str, path: Path) -> bytes | None:
        """Load an on-disk SVG into the in-memory map when present."""

        def _read() -> bytes | None:
            if not path.is_file():
                return None
            return path.read_bytes()

        data = await asyncio.to_thread(_read)
        if data is None:
            return None
        self._by_carrier[key] = data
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
        """Discover the logo utils chunk via a short BFS of site bundles."""
        html = await self._async_text(session, f"{SITE_ORIGIN}/")
        main_match = _MAIN_JS_RE.search(html)
        if main_match is None:
            message = "Parcel Pending main bundle not found"
            raise LookupError(message)
        seed = main_match.group(1).rsplit("/", 1)[-1]
        utils_name, utils_js = await self._async_find_logo_bundle(session, seed)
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

    async def _async_find_logo_bundle(
        self,
        session: ClientSession,
        seed_name: str,
    ) -> tuple[str, str]:
        """
        Walk JS imports from the main bundle until the logo maps are found.

        The courier maps live in a utils chunk imported by ParcelsList, which is
        only reachable through HomePage — not from main or HTML preloads.
        """
        queue: list[str] = [seed_name]
        seen: set[str] = set()
        fetched = 0
        while queue and fetched < _MAX_BUNDLE_FETCHES:
            name = queue.pop(0)
            if name in seen or not _is_bundle_candidate(name):
                continue
            seen.add(name)
            text = await self._async_text(session, f"{SITE_ORIGIN}/assets/{name}")
            fetched += 1
            if "images/logisticians" in text:
                return name, text
            for ref in _JS_FILE_RE.findall(text):
                if ref in seen or not _is_bundle_candidate(ref):
                    continue
                if _bundle_priority(ref) <= 1:
                    queue.insert(0, ref)
                else:
                    queue.append(ref)
        message = "Parcel Pending logo utils bundle not found"
        raise LookupError(message)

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


_LOCALE_JS_RE = re.compile(r"^[a-z]{2}(?:-[A-Za-z]+)?-[A-Za-z0-9_-]+\.js$")


def _is_bundle_candidate(name: str) -> bool:
    """Skip locale packs and non-js noise while walking the site graph."""
    if not name.endswith(".js") or "/" in name or ".." in name:
        return False
    return not _LOCALE_JS_RE.fullmatch(name)


def _bundle_priority(name: str) -> int:
    """Prefer parcels/homepage/utils chunks while discovering logo maps."""
    lower = name.lower()
    if lower.startswith("utils-") or "logistic" in lower:
        return 0
    if lower.startswith(("parcels", "homepage", "detail")):
        return 1
    return 2


def _decode_data_url(data_url: str) -> bytes:
    """Decode a data:image/svg+xml URL to SVG bytes."""
    header, _, payload = data_url.partition(",")
    if "base64" in header:
        return base64.b64decode(payload)
    return unquote_to_bytes(payload)
