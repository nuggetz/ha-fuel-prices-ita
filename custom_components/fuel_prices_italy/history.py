"""Local rolling price history.

MIMIT publishes only the current price, with no historical endpoint, so the
7-day view has to be accumulated on the user's own instance: one snapshot per
calendar day, persisted in ``.storage`` so it survives Home Assistant restarts.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    HISTORY_DAYS,
    KEY_AVG_7D,
    KEY_DAYS_COLLECTED,
    KEY_HISTORY,
    KEY_MAX_7D,
    KEY_MIN_7D,
    KEY_TREND_7D,
    STAT_AVG,
    STAT_MAX,
    STAT_MIN,
    STORAGE_KEY_TEMPLATE,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

type Samples = dict[str, dict[str, dict[str, float]]]


def _slot_key(fuel_type: str, is_self: bool) -> str:
    """Build the JSON-safe storage key for one fuel type + mode combination."""
    return f"{fuel_type}|{'self' if is_self else 'servito'}"


class PriceHistoryStore:
    """Keeps one daily min/avg snapshot per fuel type + mode, for HISTORY_DAYS days."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY_TEMPLATE.format(entry_id=entry_id)
        )
        # slot key -> ISO date -> {"min": float, "avg": float}
        self._samples: Samples = {}
        # [lat, lon, radius_km] the samples were collected in; None = not known yet
        self._zone: list[float] | None = None

    async def async_load(self) -> None:
        """Read persisted samples. A corrupt or missing store starts empty."""
        stored = await self._store.async_load()
        if not stored:
            return
        samples = stored.get("samples")
        if isinstance(samples, dict):
            self._samples = samples
        else:
            _LOGGER.warning("Stored price history is malformed, starting fresh")
        # Stores written before the zone was saved have none: they adopt the current one.
        if isinstance(stored.get("zone"), list):
            self._zone = stored["zone"]

    async def async_remove(self) -> None:
        """Delete the persisted history (called when the config entry is removed)."""
        await self._store.async_remove()

    def record(self, fuel_type: str, is_self: bool, aggregate: dict[str, Any]) -> None:
        """Store today's snapshot for one combination, overwriting an earlier one.

        Later updates on the same day replace the sample rather than adding one, so
        the window always holds at most one point per calendar day.
        """
        slot = self._samples.setdefault(_slot_key(fuel_type, is_self), {})
        slot[dt_util.now().date().isoformat()] = {
            STAT_MIN: aggregate[STAT_MIN],
            STAT_AVG: aggregate[STAT_AVG],
            STAT_MAX: aggregate[STAT_MAX],
        }

    def prune(self) -> None:
        """Drop samples older than the retention window, and slots left empty."""
        cutoff = (dt_util.now().date() - timedelta(days=HISTORY_DAYS - 1)).isoformat()
        for key in list(self._samples):
            self._samples[key] = {
                day: sample
                for day, sample in self._samples[key].items()
                if day >= cutoff
            }
            if not self._samples[key]:
                del self._samples[key]

    def set_zone(self, latitude: float, longitude: float, radius_km: float) -> None:
        """Start the history again if the samples belong to another zone.

        A different centre or radius has different stations, so the old samples
        would make the trend jump for reasons unrelated to price.
        """
        zone = [latitude, longitude, radius_km]
        if self._zone is not None and self._zone != zone:
            self._samples = {}
        self._zone = zone

    async def async_save(self) -> None:
        """Persist the current window."""
        await self._store.async_save({"samples": self._samples, "zone": self._zone})

    def stats(self, fuel_type: str, is_self: bool, today_avg: float) -> dict[str, Any]:
        """Derive the 7-day figures for one combination.

        ``trend_7d`` is today's area average against the average of the retained
        days, in percent: negative means prices are below their recent norm. It is
        computed on the area average rather than the minimum because a single
        station changing its price would swing the minimum on its own.

        Returns empty 7-day values while only today's sample exists, so the sensors
        read as unknown instead of reporting a 0% trend against themselves.
        """
        window = self._samples.get(_slot_key(fuel_type, is_self), {})
        history = [
            {"date": day, **sample} for day, sample in sorted(window.items())
        ]
        if len(history) < 2:
            return {
                KEY_AVG_7D: None,
                KEY_MIN_7D: None,
                KEY_MAX_7D: None,
                KEY_TREND_7D: None,
                KEY_DAYS_COLLECTED: len(history),
                KEY_HISTORY: history,
            }

        avg_7d = sum(point[STAT_AVG] for point in history) / len(history)
        return {
            KEY_AVG_7D: round(avg_7d, 4),
            KEY_MIN_7D: min(point[STAT_MIN] for point in history),
            KEY_MAX_7D: max(point[STAT_MAX] for point in history),
            KEY_TREND_7D: round((today_avg - avg_7d) / avg_7d * 100, 2),
            KEY_DAYS_COLLECTED: len(history),
            KEY_HISTORY: history,
        }
