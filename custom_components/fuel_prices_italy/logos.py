"""Brand logos for the stations, downloaded on demand and served by Home Assistant.

MIMIT only gives the brand name ("Bandiera"). The logo comes from OpenStreetMap's
name-suggestion-index on GitHub, which ties fuel brands to Wikidata, and then from
the brand's logo image on Wikimedia Commons (Wikidata property P154). Brands
without one get no logo.

Only those open, non-profit sources are contacted: every redirect is checked
before it is followed, and the website in Wikidata (editable by anyone) is never
used. Images are PNG, JPEG or WebP only, since they are served from Home
Assistant's own origin.

Only brands that actually show up near the user are fetched, once; a brand
without a logo is tried again after a week, after an hour on network trouble.
Nothing here may break the integration: every failure just means "no logo".
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

import aiohttp
from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

URL_PATH = "/fuel_prices_italy/logos"
NSI_URL = (
    "https://raw.githubusercontent.com/osmlab/name-suggestion-index/main/"
    "data/brands/amenity/fuel.json"
)
WIKIDATA_URL = "https://www.wikidata.org/w/api.php"
RETRY_SECONDS = 7 * 24 * 3600
ERROR_RETRY_SECONDS = 3600  # network trouble: try again soon
MAX_BYTES = 512 * 1024
TIMEOUT = aiohttp.ClientTimeout(total=20)
# Wikimedia asks for a descriptive User-Agent (https://w.wiki/4wJS): the integration
# and its repository, nothing about the user.
USER_AGENT = "ha-fuel-prices-ita/{version} (https://github.com/nuggetz/ha-fuel-prices-ita)"
# no SVG: it can carry scripts, and the files are served from Home Assistant's origin
TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
IMAGE_HOSTS = ("wikimedia.org",)
MAX_REDIRECTS = 5
SKIP = {"pompe-bianche"}  # unbranded stations


def slug(brand: str) -> str:
    """MIMIT flag -> file name: lowercase, anything but letters and digits becomes '-'."""
    return re.sub(r"[^a-z0-9]+", "-", brand.lower()).strip("-")


def _allowed(url: str, hosts: Iterable[str]) -> bool:
    """https only, and the host is one of `hosts` or a subdomain of one."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith(f".{h}") for h in hosts)


def _is_image(data: bytes, ext: str) -> bool:
    """The bytes start like the declared type (servers do send empty "image/png")."""
    if ext == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == "jpg":
        return data.startswith(b"\xff\xd8\xff")
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


async def _read(content: aiohttp.StreamReader, limit: int) -> bytes:
    """Read until the end or past `limit` (one read() returns only what has arrived so far)."""
    data = b""
    while len(data) <= limit and (chunk := await content.read(limit + 1 - len(data))):
        data += chunk
    return data


class _NetworkError(Exception):
    """A source could not be reached: try again soon, not in a week."""


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


class LogoStore:
    """Logo files in a folder, with an index of what was tried and when."""

    def __init__(
        self, hass: HomeAssistant, session: aiohttp.ClientSession, folder: Path, version: str
    ) -> None:
        self._hass = hass
        self._session = session
        self._folder = folder
        self._headers = {"User-Agent": USER_AGENT.format(version=version)}
        # kept beside the served folder, not in it: the list of brands near home is nobody's business
        self._index_path = folder.with_name(f"{folder.name}-index.json")
        self._index: dict[str, dict[str, Any]] = {}
        self._brands: dict[str, str] | None = None  # normalised name -> Wikidata id
        self._lock = asyncio.Lock()

    async def async_load(self) -> None:
        def load() -> dict:
            self._folder.mkdir(parents=True, exist_ok=True)
            path = self._index_path
            return json.loads(path.read_text()) if path.exists() else {}

        try:
            self._index = await self._hass.async_add_executor_job(load)
        except (OSError, ValueError) as err:
            _LOGGER.debug("Logo index unreadable, starting empty: %s", err)
            self._index = {}

    async def async_remove(self) -> None:
        """Delete the logo files and the index (the integration is being removed)."""

        def remove() -> None:
            shutil.rmtree(self._folder, ignore_errors=True)
            self._index_path.unlink(missing_ok=True)

        async with self._lock:
            self._index = {}
            await self._hass.async_add_executor_job(remove)

    def url(self, brand: str | None) -> str | None:
        """URL of the brand's logo, or None when there is none (yet)."""
        entry = self._index.get(slug(brand or ""))
        return f"{URL_PATH}/{entry['file']}" if entry and entry.get("file") else None

    async def async_ensure(self, brands: Iterable[str]) -> bool:
        """Fetch the logos still missing. Returns True when at least one new logo arrived."""
        async with self._lock:
            now = time.time()

            def due(s: str) -> bool:
                entry = self._index.get(s, {})
                wait = ERROR_RETRY_SECONDS if entry.get("error") else RETRY_SECONDS
                return not entry.get("file") and now - entry.get("checked", 0) > wait

            todo = {slug(b): b for b in brands if b and slug(b) not in SKIP and due(slug(b))}
            if not todo:
                return False
            new = False
            for s, brand in todo.items():
                try:
                    try:
                        brands_index = await self._nsi()
                    except _NetworkError:
                        # the index is needed by every brand: stop here, all of them retry soon
                        for rest in todo:
                            if not self._index.get(rest, {}).get("file"):
                                self._index[rest] = {"checked": now, "error": True}
                        break
                    data, ext = await self._find(brand, brands_index)
                except _NetworkError as err:
                    _LOGGER.debug("Logo for %s not reachable now: %s", brand, err)
                    self._index[s] = {"checked": now, "error": True}
                    continue
                except (ValueError, KeyError, TypeError, AttributeError) as err:
                    _LOGGER.debug("No logo for %s: %s", brand, err)
                    data = None
                if data:
                    await self._hass.async_add_executor_job(self._save, f"{s}.{ext}", data)
                    self._index[s] = {"file": f"{s}.{ext}", "checked": now}
                    new = True
                else:
                    self._index[s] = {"checked": now}
            try:
                await self._hass.async_add_executor_job(
                    self._index_path.write_text, json.dumps(self._index)
                )
            except OSError as err:
                _LOGGER.debug("Logo index not saved: %s", err)
            return new

    def _save(self, name: str, data: bytes) -> None:
        # the folder is gone if the last entry was removed and a new one added since
        self._folder.mkdir(parents=True, exist_ok=True)
        (self._folder / name).write_bytes(data)

    async def _find(self, brand: str, brands_index: dict[str, str]) -> tuple[bytes | None, str]:
        qid = brands_index.get(_norm(brand))
        if not qid:
            return None, ""
        payload = await self._json(
            WIKIDATA_URL,
            {"action": "wbgetentities", "ids": qid, "props": "claims", "format": "json"},
        )
        claims = next(iter(payload.get("entities", {}).values()), {}).get("claims", {})
        for claim in claims.get("P154", []):  # logo image, a file on Wikimedia Commons
            logo = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(logo, str):
                url = f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(logo)}?width=256"
                return await self._image(url, IMAGE_HOSTS) or (None, "")
        return None, ""

    async def _nsi(self) -> dict[str, str]:
        """Fuel brands the index places in Italy, Europe or everywhere: name -> Wikidata id."""
        if self._brands is None:
            data = await self._json(NSI_URL)
            brands: dict[str, str] = {}
            for item in data.get("items", []):
                places = set(item.get("locationSet", {}).get("include") or [])
                qid = item.get("tags", {}).get("brand:wikidata")
                if not qid or not places & {"it", "150", "001"}:
                    continue
                names = [item.get("displayName", ""), item["tags"].get("brand", "")]
                for name in names + item.get("matchNames", []):
                    brands.setdefault(_norm(name), qid)
            self._brands = brands
        return self._brands

    async def _json(self, url: str, params: dict | None = None) -> dict:
        try:
            async with self._session.get(
                url, params=params, headers=self._headers, timeout=TIMEOUT, allow_redirects=False
            ) as r:
                # a redirect could lead anywhere: no data, rather than leaving GitHub/Wikimedia
                if 300 <= r.status < 400:
                    raise ValueError(f"{url}: redirect refused (HTTP {r.status})")
                r.raise_for_status()
                return await r.json(content_type=None)
        except (TimeoutError, aiohttp.ClientError) as err:
            raise _NetworkError(f"{url}: {err}") from err

    async def _get(
        self, url: str, hosts: Iterable[str]
    ) -> tuple[int, str, bytes] | None:
        """GET following redirects by hand, each hop https and on an allowed host.
        Returns (status, content type, at most MAX_BYTES + 1 bytes), None when refused."""
        for _ in range(MAX_REDIRECTS + 1):
            if not _allowed(url, hosts):
                return None
            async with self._session.get(
                url, headers=self._headers, timeout=TIMEOUT, allow_redirects=False
            ) as r:
                if r.status in (301, 302, 303, 307, 308) and "Location" in r.headers:
                    url = urljoin(url, r.headers["Location"])
                    continue
                return r.status, r.content_type, await _read(r.content, MAX_BYTES)
        return None

    async def _image(self, url: str, hosts: Iterable[str]) -> tuple[bytes, str] | None:
        try:
            got = await self._get(url, hosts)
        except (TimeoutError, aiohttp.ClientError) as err:
            raise _NetworkError(f"{url}: {err}") from err
        if not got:
            return None
        status, ctype, data = got
        if status == 429 or status >= 500:
            raise _NetworkError(f"{url}: HTTP {status}")
        ext = TYPES.get(ctype)
        if status != 200 or not ext or len(data) > MAX_BYTES or not _is_image(data, ext):
            return None
        return data, ext
