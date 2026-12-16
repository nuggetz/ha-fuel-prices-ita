from __future__ import annotations

from homeassistant.setup import async_setup_component

from custom_components.fuel_prices_italy.const import DOMAIN


async def test_card_is_served(hass, hass_client):
    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_client()
    resp = await client.get("/fuel_prices_italy/fuel-stations-card.js")
    assert resp.status == 200
    assert "fuel-stations-card" in await resp.text()
