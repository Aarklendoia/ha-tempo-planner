"""The energy tab: the recorder's statistics read into Tempo days, and priced."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import const
from .coordinator import TempoPlannerCoordinator, entry_config
from .energy import add_rows, energy_by_day, is_offpeak, season_start
from .planner import DEFAULT_PRICES, price_key, tempo_day

_LOGGER = logging.getLogger(__name__)

# Days in the history, even early in a Tempo year.
HISTORY_DAYS = 31
FIVE_MINUTES = timedelta(minutes=5)


async def async_energy_history(
    hass: HomeAssistant, coordinator: TempoPlannerCoordinator
) -> dict[str, Any]:
    """The prices, and each Tempo day's energy since the start of the Tempo year."""
    settings = coordinator.settings
    now = dt_util.now()
    today = tempo_day(now, settings)
    season = season_start(today)
    first = min(season, today - timedelta(days=HISTORY_DAYS - 1))
    start = datetime.combine(first, settings.offpeak_end, now.tzinfo)

    read = coordinator.read_inputs().prices
    prices = {key: read.get(key, DEFAULT_PRICES[key]) for key in const.PRICE_KEYS}
    today_color = coordinator.shedder.color()

    kind, entity_ids = await _async_sources(hass, coordinator)
    rows = await _async_rows(hass, entity_ids, start, now) if entity_ids else []
    days = energy_by_day(
        rows,
        lambda day: today_color if day == today else coordinator.color_of(day),
        settings,
        prices,
    )
    return {
        "source": kind,
        "entities": entity_ids,
        "prices": prices,
        "default_prices": [key for key in const.PRICE_KEYS if key not in read],
        "current": price_key(today_color, is_offpeak(now, settings)),
        "today": today.isoformat(),
        "season_start": season.isoformat(),
        "offpeak_start": settings.offpeak_start.strftime("%H:%M"),
        "offpeak_end": settings.offpeak_end.strftime("%H:%M"),
        "days": [day.to_dict() for day in days],
    }


async def _async_sources(
    hass: HomeAssistant, coordinator: TempoPlannerCoordinator
) -> tuple[str | None, list[str]]:
    """What the house draws from the grid, as the Energy dashboard reads it.

    Else the house meter of the setup.
    """
    if "energy" in hass.config.components:
        try:
            from homeassistant.components.energy.data import async_get_manager

            manager = await async_get_manager(hass)
            found: list[str] = []
            for source in (manager.data or {}).get("energy_sources", []):
                if source.get("type") != "grid":
                    continue
                if stat := source.get("stat_energy_from"):
                    found.append(stat)
                # Older Home Assistant: a list of import meters.
                found.extend(
                    stat
                    for flow in source.get("flow_from", [])
                    if (stat := flow.get("stat_energy_from"))
                )
            if found:
                return "grid", sorted(set(found))
        except Exception:  # noqa: BLE001 - the house meter will do
            _LOGGER.debug("Cannot read the Energy dashboard's grid", exc_info=True)
    if house := entry_config(coordinator.config_entry).get(const.CONF_HOUSE_ENERGY):
        return "house", [house]
    return None, []


async def _async_rows(
    hass: HomeAssistant, entity_ids: list[str], start: datetime, end: datetime
) -> list[tuple[datetime, float]]:
    """The energy of each hour, then of each 5 minutes the hours don't cover yet."""
    if "recorder" not in hass.config.components:
        return []

    # Imported here: the recorder is only an after-dependency.
    from homeassistant.components.recorder import get_instance, statistics

    async def changes(period: str, since: datetime) -> dict[str, list[tuple[datetime, float]]]:
        try:
            found = await get_instance(hass).async_add_executor_job(
                statistics.statistics_during_period,
                hass,
                dt_util.as_utc(since),
                dt_util.as_utc(end),
                set(entity_ids),
                period,
                {"energy": "kWh"},
                {"change"},
            )
        except Exception:  # noqa: BLE001 - an empty tab is still a tab
            _LOGGER.exception("Cannot read the statistics of %s", entity_ids)
            return {}
        return {
            entity_id: [
                (dt_util.as_local(dt_util.utc_from_timestamp(row["start"])), row["change"])
                for row in rows
                if row.get("change") is not None
            ]
            for entity_id, rows in found.items()
        }

    hours = await changes("hour", start)
    # Each meter completed by its 5-minute periods after its last hour.
    per_meter = []
    since = {
        entity_id: (rows[-1][0] + timedelta(hours=1) if (rows := hours.get(entity_id)) else start)
        for entity_id in entity_ids
    }
    recent = await changes("5minute", min(since.values()))
    for entity_id in entity_ids:
        rows = hours.get(entity_id, [])
        rows += [(at, kwh) for at, kwh in recent.get(entity_id, []) if at >= since[entity_id]]
        per_meter.append(rows)
    return add_rows(*per_meter)
