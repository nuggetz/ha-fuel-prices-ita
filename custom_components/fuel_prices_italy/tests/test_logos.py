from __future__ import annotations

import re
import time

import pytest
from aioresponses import aioresponses
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.fuel_prices_italy.logos import (
    ERROR_RETRY_SECONDS,
    NSI_URL,
    RETRY_SECONDS,
    LogoStore,
    slug,
)

WIKIDATA = re.compile(r"^https://www\.wikidata\.org/w/api\.php\?.*")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
NSI = {
    "items": [
        {"displayName": "Q8", "locationSet": {"include": ["it", "nl"]}, "matchNames": ["q8italia"],
         "tags": {"brand": "Q8", "brand:wikidata": "Q1"}},
        {"displayName": "Europam", "locationSet": {"include": ["it"]},
         "tags": {"brand": "Europam", "brand:wikidata": "Q2"}},
        {"displayName": "Shell", "locationSet": {"include": ["us"]},
         "tags": {"brand": "Shell", "brand:wikidata": "Q3"}},
    ]
}


def _claims(**claims):
    return {"entities": {"Q": {"claims": {
        p: [{"mainsnak": {"datavalue": {"value": v}}}] for p, v in claims.items()}}}}


@pytest.fixture
async def store(hass, tmp_path):
    s = LogoStore(hass, async_get_clientsession(hass), tmp_path / "logos", "0.0.0")
    await s.async_load()
    return s


def test_slug_matches_mimit_flags():
    assert slug("San Marco Petroli") == "san-marco-petroli"
    assert slug("Api-Ip") == "api-ip"
    assert slug("Dill s") == "dill-s"


async def test_wikidata_logo_is_downloaded(store):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\.wikimedia\.org/wiki/Special:FilePath/Q8"),
              body=PNG, content_type="image/png")
        assert await store.async_ensure(["Q8"]) is True
    assert store.url("Q8") == "/fuel_prices_italy/logos/q8.png"


async def test_unknown_brand_is_not_retried_for_a_week(store):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        assert await store.async_ensure(["Pompe Bianche", "Shell"]) is False
        # second call: no request at all (aioresponses would raise on an unmocked URL)
        assert await store.async_ensure(["Pompe Bianche", "Shell"]) is False
    assert store.url("Pompe Bianche") is None
    assert store.url("Shell") is None  # Shell is in the index only for the US


async def test_retry_after_a_week(store):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        await store.async_ensure(["Europam"])  # Wikidata not mocked -> error, no logo
    assert store.url("Europam") is None
    store._index["europam"]["checked"] = time.time() - RETRY_SECONDS - 1
    with aioresponses() as m:
        m.get(WIKIDATA, payload=_claims(P154="Europam logo.png"))
        m.get(re.compile(r"^https://commons\."), body=PNG, content_type="image/png")
        assert await store.async_ensure(["Europam"]) is True


async def test_network_errors_never_raise(store):
    with aioresponses() as m:
        m.get(NSI_URL, status=503)
        assert await store.async_ensure(["Q8"]) is False
    assert store.url("Q8") is None


async def test_not_an_image_is_rejected(store):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=b"<html>", content_type="text/html")
        await store.async_ensure(["Q8"])
    assert store.url("Q8") is None


async def test_index_survives_a_restart(hass, tmp_path):
    session = async_get_clientsession(hass)
    first = LogoStore(hass, session, tmp_path / "logos", "0.0.0")
    await first.async_load()
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=PNG, content_type="image/png")
        await first.async_ensure(["Q8"])
    second = LogoStore(hass, session, tmp_path / "logos", "0.0.0")
    await second.async_load()
    assert second.url("Q8") == "/fuel_prices_italy/logos/q8.png"


async def test_svg_is_never_saved(store):
    # an SVG served from Home Assistant's origin could run scripts when opened directly
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=b"<svg/>", content_type="image/svg+xml")
        await store.async_ensure(["Q8"])
    assert store.url("Q8") is None


async def test_wikidata_website_is_not_followed(store):
    # P856 is editable by anyone: never fetched
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P856="https://evil.example/"))
        assert await store.async_ensure(["Europam"]) is False
    assert not any("evil.example" in str(url) for _, url in m.requests)


async def test_network_error_retries_after_an_hour_not_a_week(store):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, status=503)
        await store.async_ensure(["Q8"])
    entry = store._index["q8"]
    assert entry["error"] is True
    entry["checked"] = time.time() - ERROR_RETRY_SECONDS - 1
    with aioresponses() as m:
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=PNG, content_type="image/png")
        assert await store.async_ensure(["Q8"]) is True


async def test_index_unreachable_stops_the_round(store):
    with aioresponses() as m:
        m.get(NSI_URL, status=503)  # mocked once: a second NSI request would raise instead
        assert await store.async_ensure(["Q8", "Europam", "Tamoil"]) is False
    assert all(store._index[s]["error"] for s in ("q8", "europam", "tamoil"))


async def test_unbranded_stations_make_no_request(store):
    with aioresponses():
        assert await store.async_ensure(["Pompe Bianche"]) is False


async def test_index_is_not_in_the_served_folder(store, tmp_path):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        await store.async_ensure(["Pompe Bianche", "Tamoil"])
    assert not (tmp_path / "logos" / "index.json").exists()


async def test_bytes_that_are_not_an_image_are_refused(store):
    # seen for real: a 1-byte body sent as image/png
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=b"\n", content_type="image/png")
        assert await store.async_ensure(["Q8"]) is False
    assert store.url("Q8") is None


async def test_image_server_busy_counts_as_network_trouble(store):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), status=429)
        assert await store.async_ensure(["Q8"]) is False
    assert store._index["q8"]["error"] is True


async def test_whole_body_is_read_when_it_arrives_in_pieces():
    import asyncio
    from unittest.mock import MagicMock

    import aiohttp

    from custom_components.fuel_prices_italy.logos import _read

    loop = asyncio.get_running_loop()
    reader = aiohttp.StreamReader(MagicMock(), 2**16, loop=loop)
    reader.feed_data(b"\x89")  # the network hands over one byte first (seen for real)
    loop.call_soon(reader.feed_data, b"PNG rest of the file")
    loop.call_soon(reader.feed_eof)
    assert await _read(reader, 1000) == b"\x89PNG rest of the file"
    # and it stops past the limit
    big = aiohttp.StreamReader(MagicMock(), 2**16, loop=loop)
    big.feed_data(b"x" * 50)
    big.feed_eof()
    assert len(await _read(big, 10)) == 11


async def test_no_facebook_or_brand_websites(store):
    """Only GitHub (the brand index) and Wikimedia are contacted, even without a logo there."""
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P2013="europam.S.p.a", P856="https://www.europam.it/"))
        assert await store.async_ensure(["Europam", "Loro"]) is False
    hosts = {url.host for _, url in m.requests}
    assert hosts == {"raw.githubusercontent.com", "www.wikidata.org"}


async def test_redirect_off_wikimedia_is_refused(store):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), status=302,
              headers={"Location": "https://example.com/q8.png"})
        assert await store.async_ensure(["Q8"]) is False
    assert not any(url.host == "example.com" for _, url in m.requests)


async def test_user_agent_names_the_integration_only(store):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=PNG, content_type="image/png")
        await store.async_ensure(["Q8"])
    agents = {call.kwargs["headers"]["User-Agent"] for calls in m.requests.values() for call in calls}
    assert agents == {"ha-fuel-prices-ita/0.0.0 (https://github.com/nuggetz/ha-fuel-prices-ita)"}


@pytest.mark.parametrize("redirected", ["index", "wikidata"])
async def test_json_redirects_are_not_followed(store, redirected):
    away = {"status": 302, "headers": {"Location": "https://example.com/data.json"}}
    with aioresponses() as m:
        if redirected == "index":
            m.get(NSI_URL, **away)
            m.get("https://example.com/data.json", payload=NSI)
            m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        else:
            m.get(NSI_URL, payload=NSI)
            m.get(WIKIDATA, **away)
            m.get("https://example.com/data.json", payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=PNG, content_type="image/png")
        assert await store.async_ensure(["Q8"]) is False
    # followed, the redirect would have led to a logo
    assert store.url("Q8") is None


async def test_remove_deletes_logos_and_index(store, tmp_path):
    with aioresponses() as m:
        m.get(NSI_URL, payload=NSI)
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=PNG, content_type="image/png")
        await store.async_ensure(["Q8"])
    assert (tmp_path / "logos" / "q8.png").exists()
    await store.async_remove()
    assert not (tmp_path / "logos").exists()
    assert not (tmp_path / "logos-index.json").exists()
    assert store.url("Q8") is None
    # a new entry added afterwards can still save logos
    with aioresponses() as m:
        m.get(WIKIDATA, payload=_claims(P154="Q8 logo.svg"))
        m.get(re.compile(r"^https://commons\."), body=PNG, content_type="image/png")
        assert await store.async_ensure(["Q8"]) is True
    assert (tmp_path / "logos" / "q8.png").exists()
