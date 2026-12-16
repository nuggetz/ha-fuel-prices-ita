from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest

from custom_components.fuel_prices_italy.history import PriceHistoryStore
from homeassistant.util import dt as dt_util


def _aggregate(minimum=1.70, average=1.80, maximum=1.90):
    return {"min": minimum, "avg": average, "max": maximum}


def _seed(store, days_ago_to_avg, fuel="gasoline", is_self=True):
    """Record one sample per (days_ago, avg) pair by shifting 'today'."""
    base = dt_util.now()
    for days_ago, average in days_ago_to_avg.items():
        with patch(
            "custom_components.fuel_prices_italy.history.dt_util.now",
            return_value=base - timedelta(days=days_ago),
        ):
            store.record(fuel, is_self, _aggregate(average - 0.1, average, average + 0.1))


@pytest.fixture
def store(hass) -> PriceHistoryStore:
    return PriceHistoryStore(hass, "entry_under_test")


def test_stats_unknown_with_a_single_day(store):
    """One data point cannot describe a trend, so the 7-day values stay empty."""
    store.record("gasoline", True, _aggregate())
    stats = store.stats("gasoline", True, today_avg=1.80)

    assert stats["avg_7d"] is None
    assert stats["trend_7d"] is None
    assert stats["days_collected"] == 1


def test_stats_across_multiple_days(store):
    _seed(store, {2: 1.90, 1: 1.80, 0: 1.70})
    stats = store.stats("gasoline", True, today_avg=1.70)

    assert stats["days_collected"] == 3
    assert stats["avg_7d"] == pytest.approx(1.80)
    assert stats["min_7d"] == pytest.approx(1.60)
    assert stats["max_7d"] == pytest.approx(2.00)


def test_trend_is_negative_when_today_is_cheaper(store):
    _seed(store, {2: 2.00, 1: 2.00, 0: 1.80})
    stats = store.stats("gasoline", True, today_avg=1.80)

    assert stats["trend_7d"] < 0


def test_trend_is_positive_when_today_is_dearer(store):
    _seed(store, {2: 1.60, 1: 1.60, 0: 1.80})
    stats = store.stats("gasoline", True, today_avg=1.80)

    assert stats["trend_7d"] > 0


def test_same_day_record_overwrites_instead_of_appending(store):
    """Four updates a day must not consume four days of the window."""
    store.record("gasoline", True, _aggregate(average=1.80))
    store.record("gasoline", True, _aggregate(average=1.85))

    stats = store.stats("gasoline", True, today_avg=1.85)
    assert stats["days_collected"] == 1


def test_prune_drops_samples_outside_the_window(store):
    _seed(store, {9: 1.50, 8: 1.55, 3: 1.70, 0: 1.80})
    store.prune()

    stats = store.stats("gasoline", True, today_avg=1.80)
    assert stats["days_collected"] == 2
    assert [point["date"] for point in stats["history"]] == sorted(
        point["date"] for point in stats["history"]
    )


def test_prune_removes_emptied_slots(store):
    _seed(store, {30: 1.50})
    store.prune()

    assert store.stats("gasoline", True, today_avg=1.80)["days_collected"] == 0


def test_slots_are_independent_per_fuel_and_mode(store):
    _seed(store, {1: 1.80, 0: 1.70}, fuel="gasoline", is_self=True)
    _seed(store, {0: 1.60}, fuel="diesel", is_self=True)
    _seed(store, {0: 1.95}, fuel="gasoline", is_self=False)

    assert store.stats("gasoline", True, 1.70)["days_collected"] == 2
    assert store.stats("diesel", True, 1.60)["days_collected"] == 1
    assert store.stats("gasoline", False, 1.95)["days_collected"] == 1


async def test_history_survives_a_restart(hass):
    """Samples must come back after a reload, which is the point of persisting them."""
    original = PriceHistoryStore(hass, "restart_entry")
    _seed(original, {1: 1.90, 0: 1.80})
    await original.async_save()

    reloaded = PriceHistoryStore(hass, "restart_entry")
    await reloaded.async_load()

    assert reloaded.stats("gasoline", True, today_avg=1.80)["days_collected"] == 2


async def test_load_with_no_stored_data_starts_empty(store):
    await store.async_load()
    assert store.stats("gasoline", True, today_avg=1.80)["days_collected"] == 0


async def test_load_ignores_malformed_payload(hass, hass_storage):
    hass_storage["fuel_prices_italy.history.broken_entry"] = {
        "version": 1,
        "data": {"samples": "not-a-dict"},
    }
    store = PriceHistoryStore(hass, "broken_entry")
    await store.async_load()

    assert store.stats("gasoline", True, today_avg=1.80)["days_collected"] == 0


async def test_remove_deletes_the_stored_history(hass):
    store = PriceHistoryStore(hass, "removable_entry")
    store.record("gasoline", True, _aggregate())
    await store.async_save()
    await store.async_remove()

    reloaded = PriceHistoryStore(hass, "removable_entry")
    await reloaded.async_load()
    assert reloaded.stats("gasoline", True, today_avg=1.80)["days_collected"] == 0


def test_same_zone_keeps_the_samples(store):
    store.set_zone(41.9, 12.48, 10)
    _seed(store, {1: 1.90, 0: 1.80})
    store.set_zone(41.9, 12.48, 10)
    assert store.stats("gasoline", True, today_avg=1.80)["days_collected"] == 2


@pytest.mark.parametrize("zone", [(41.9, 12.48, 5), (45.46, 9.19, 10)])
def test_new_radius_or_centre_restarts_the_history(store, zone):
    store.set_zone(41.9, 12.48, 10)
    _seed(store, {1: 1.90, 0: 1.80})
    store.set_zone(*zone)
    assert store.stats("gasoline", True, today_avg=1.80)["days_collected"] == 0


async def test_zone_change_across_a_restart_restarts_the_history(hass):
    """A reload after changing the options must not keep the old zone's samples."""
    original = PriceHistoryStore(hass, "zone_entry")
    original.set_zone(41.9, 12.48, 10)
    _seed(original, {1: 1.90, 0: 1.80})
    await original.async_save()

    reloaded = PriceHistoryStore(hass, "zone_entry")
    await reloaded.async_load()
    reloaded.set_zone(41.9, 12.48, 20)
    assert reloaded.stats("gasoline", True, today_avg=1.80)["days_collected"] == 0


async def test_history_saved_before_zones_keeps_its_samples(hass, hass_storage):
    """Stores from earlier versions have no zone: they adopt the current one."""
    day = dt_util.now().date().isoformat()
    hass_storage["fuel_prices_italy.history.old_entry"] = {
        "version": 1,
        "data": {"samples": {"gasoline|self": {day: _aggregate()}}},
    }
    store = PriceHistoryStore(hass, "old_entry")
    await store.async_load()
    store.set_zone(41.9, 12.48, 10)
    assert store.stats("gasoline", True, today_avg=1.80)["days_collected"] == 1
