"""RTE's PP signals: the peak days of the capacity mechanism, known two days ahead.

Since November 2026, the red Tempo days are the PP days. RTE signals a PP day
the day before last, around noon (by 19:00 the day before at the latest), when
the Tempo colour comes only the day before: a PP day is a red day known a day
earlier. A day signalled without PP is only "not red": white or blue.
"""

from __future__ import annotations

from datetime import date, timedelta
import logging
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import issues
from .planner import Color

_LOGGER = logging.getLogger(__name__)

PP_URL = "https://www.services-rte.com/api/public/signalsPp"
TIMEOUT = aiohttp.ClientTimeout(total=30)
# RTE signals around noon; once the day after tomorrow is known, it is not
# asked again before the next day.
UPDATE_INTERVAL = timedelta(minutes=30)
# Signals kept, for the panel and the checks.
KEPT = timedelta(days=7)


def parse_signals(payload: Any) -> dict[date, bool]:
    """Whether each signalled day is a PP day, by day."""
    signals = payload.get("signals") if isinstance(payload, dict) else None
    found: dict[date, bool] = {}
    for signal in signals if isinstance(signals, list) else []:
        if not isinstance(signal, dict) or not isinstance(signal.get("isPp"), bool):
            continue
        # The day RTE names, whatever the offset written with it.
        day = str(signal.get("date", ""))[:10]
        try:
            found[date.fromisoformat(day)] = signal["isPp"]
        except ValueError:
            continue
    return found


def pp_color(signal: bool | None) -> Color:
    """The colour a PP signal tells: red on a PP day, otherwise still unknown."""
    return Color.RED if signal else Color.UNKNOWN


class PpCoordinator(DataUpdateCoordinator[dict[date, bool]]):
    """Asks RTE for the PP signals, keeping the last ones when it does not answer."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{entry.domain} PP",
            update_interval=UPDATE_INTERVAL,
        )
        self._session = async_get_clientsession(hass)
        self.outage = issues.Outage(hass, issues.RTE_PP)

    def signal(self, day: date) -> bool | None:
        """Whether `day` is a PP day; None when RTE has not said."""
        return (self.data or {}).get(day)

    def color(self, day: date) -> Color:
        return pp_color(self.signal(day))

    def signals(self) -> dict[str, bool]:
        """The signals, by ISO day, in day order."""
        return {d.isoformat(): pp for d, pp in sorted((self.data or {}).items())}

    async def _async_read(self) -> dict[date, bool] | None:
        try:
            async with self._session.get(PP_URL, timeout=TIMEOUT) as response:
                response.raise_for_status()
                found = parse_signals(await response.json(content_type=None))
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            # Once, not every 30 minutes: the Tempo colours do without.
            if not self.outage.failing:
                _LOGGER.warning("Cannot read the PP signals from RTE: %s", err)
            self.outage.failed(err)
            return None
        self.outage.answered()
        return found

    async def _async_update_data(self) -> dict[date, bool]:
        known = dict(self.data or {})
        today = dt_util.now().date()
        if today + timedelta(days=2) not in known:
            known.update(await self._async_read() or {})
        oldest = today - KEPT
        return {d: pp for d, pp in known.items() if d >= oldest}
