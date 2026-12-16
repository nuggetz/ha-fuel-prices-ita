from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.fuel_prices_italy.const import DOMAIN, LOGOS_KEY


async def test_card_is_served_and_logo_store_ready(hass, hass_client):
    assert await async_setup_component(hass, DOMAIN, {})
    assert hass.data[LOGOS_KEY] is not None
    client = await hass_client()
    resp = await client.get("/fuel_prices_italy/fuel-stations-card.js")
    assert resp.status == 200
    assert "fuel-stations-card" in await resp.text()


async def test_logo_folder_is_outside_storage(hass):
    assert await async_setup_component(hass, DOMAIN, {})
    folder = hass.data[LOGOS_KEY]._folder
    assert folder == Path(hass.config.path("fuel_prices_italy_logos"))
    assert ".storage" not in folder.parts


@pytest.mark.parametrize("entries", [1, 2])
async def test_logos_go_with_the_last_entry(hass, mock_config_entry, entries):
    from custom_components.fuel_prices_italy import async_remove_entry

    assert await async_setup_component(hass, DOMAIN, {})
    mock_config_entry.add_to_hass(hass)
    if entries == 2:
        MockConfigEntry(domain=DOMAIN, data=dict(mock_config_entry.data)).add_to_hass(hass)
    store = hass.data[LOGOS_KEY]
    with patch.object(store, "async_remove", AsyncMock()) as remove:
        await async_remove_entry(hass, mock_config_entry)
    assert remove.called is (entries == 1)
