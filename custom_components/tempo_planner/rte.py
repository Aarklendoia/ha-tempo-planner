"""Tempo colours read straight from RTE, without an account.

RTE's website reads them from two endpoints that are open to anyone but not
documented: `tempoLight` gives today's and tomorrow's colour, `tempo` every
colour of a season. Should they change, a colour entity (RTE Tempo, Jour
Tempo) can still be chosen instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import logging
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import const, issues
from .energy import SEASON_MONTH, days_left, season_start
from .planner import Color, Settings, parse_color, tempo_day

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://www.services-rte.com/cms/open_data/v1"
TIMEOUT = aiohttp.ClientTimeout(total=30)
# Often enough to have tomorrow's colour soon after RTE gives it; once it is
# known, RTE is not asked again before the next day.
UPDATE_INTERVAL = timedelta(minutes=15)
STORAGE_VERSION = 1

# The planner's colour sensors, by the setting they stand for: the end of their
# unique id, and of their entity id.
OWN_COLORS = {
    const.CONF_TODAY_COLOR: ("rte_today", "today_color"),
    const.CONF_TOMORROW_COLOR: ("rte_tomorrow", "tomorrow_color"),
}

# The days left sensors, by colour: the end of their unique id.
DAYS_LEFT_KEYS = {Color.RED: "rte_red_days_left", Color.WHITE: "rte_white_days_left"}


def remove_own_sensors(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """A colour entity is chosen: the planner's RTE sensors would stay unavailable."""
    registry = er.async_get(hass)
    keys = [key for key, _ in OWN_COLORS.values()] + list(DAYS_LEFT_KEYS.values())
    for key in keys:
        entity_id = registry.async_get_entity_id(
            Platform.SENSOR, const.DOMAIN, f"{entry.entry_id}_{key}"
        )
        if entity_id is not None:
            registry.async_remove(entity_id)


def own_color_entities(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str]:
    """The entity ids of the planner's colour sensors, by the setting they stand for.

    Registered ahead of the sensor platform: the planner, the load shedder and
    the announcer follow them from the start, as they would the entities chosen.
    """
    registry = er.async_get(hass)
    return {
        conf: registry.async_get_or_create(
            Platform.SENSOR,
            const.DOMAIN,
            f"{entry.entry_id}_{key}",
            suggested_object_id=f"{const.DOMAIN}_{object_id}",
            config_entry=entry,
        ).entity_id
        for conf, (key, object_id) in OWN_COLORS.items()
    }


def parse_values(payload: Any) -> dict[date, Color]:
    """The known colours of a `tempoLight` or `tempo` answer, by day.

    Its keys are ISO days, along with `<day>-fallback` flags, skipped.
    """
    values = payload.get("values") if isinstance(payload, dict) else None
    colors: dict[date, Color] = {}
    for key, value in (values or {}).items():
        try:
            day = date.fromisoformat(key)
        except (TypeError, ValueError):
            continue
        if (color := parse_color(str(value))) is not Color.UNKNOWN:
            colors[day] = color
    return colors


def season_name(day: date) -> str:
    """The season `day` falls in, as RTE names it: 2026-2027 from September 2026."""
    start = season_start(day).year
    return f"{start}-{start + 1}"


@dataclass
class RteColors:
    """What RTE gave: the colour of each day, today's and tomorrow's included."""

    colors: dict[date, Color] = field(default_factory=dict)
    # The day the season was last read, to read it once a day.
    season_read: date | None = None

    def color(self, day: date) -> Color:
        return self.colors.get(day, Color.UNKNOWN)

    def days_left(self, today: date) -> dict[Color, int]:
        return days_left(self.colors, today, self.color(today + timedelta(days=1)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "colors": {d.isoformat(): str(c) for d, c in sorted(self.colors.items())},
            "season_read": self.season_read.isoformat() if self.season_read else None,
        }

    @classmethod
    def from_dict(cls, data: Any) -> RteColors:
        """What was kept; what cannot be read is left out."""
        if not isinstance(data, dict):
            return cls()
        colors = parse_values({"values": data.get("colors")})
        try:
            season_read = date.fromisoformat(data["season_read"])
        except (KeyError, TypeError, ValueError):
            season_read = None
        return cls(colors, season_read)


class RteCoordinator(DataUpdateCoordinator[RteColors]):
    """Asks RTE for the colours, keeping the last ones when it does not answer."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, settings: Settings) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{entry.domain} RTE",
            update_interval=UPDATE_INTERVAL,
        )
        self._settings = settings
        self._session = async_get_clientsession(hass)
        self.outage = issues.Outage(hass, issues.RTE_COLORS)
        # The colours RTE gave, kept: a restart while RTE is down does not lose them.
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, const.store_key(entry.entry_id, const.STORE_RTE)
        )

    async def async_load(self) -> None:
        """The colours kept, before RTE is asked again."""
        stored = RteColors.from_dict(await self._store.async_load())
        if stored.colors:
            self.data = stored

    @callback
    def async_start(self) -> None:
        """At the start of each Tempo day, move the colours on and ask for the next one."""
        end = self._settings.offpeak_end

        @callback
        def _new_day(_: datetime) -> None:
            self.async_update_listeners()
            self.hass.async_create_task(self.async_request_refresh())

        self.config_entry.async_on_unload(
            async_track_time_change(
                self.hass, _new_day, hour=end.hour, minute=end.minute, second=end.second
            )
        )

    def today(self, now: datetime | None = None) -> date:
        """The Tempo day in progress: it starts at the end of the off-peak hours."""
        return tempo_day(now or dt_util.now(), self._settings)

    async def _async_get(self, path: str) -> dict[date, Color]:
        async with self._session.get(f"{BASE_URL}/{path}", timeout=TIMEOUT) as response:
            response.raise_for_status()
            return parse_values(await response.json(content_type=None))

    async def _async_read(self, path: str) -> dict[date, Color] | None:
        """The colours at `path`; None when RTE does not answer."""
        try:
            found = await self._async_get(path)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            # The colours already known stay right; tried again in 15 minutes.
            # Logged once an outage, and said in Repairs once it lasts.
            if not self.outage.failing:
                _LOGGER.warning("Cannot read the Tempo colours from RTE (%s): %s", path, err)
            self.outage.failed(err)
            return None
        if self.outage.failing:
            _LOGGER.info("The Tempo colours from RTE are back")
        self.outage.answered()
        return found

    async def _async_update_data(self) -> RteColors:
        known = self.data or RteColors()
        today = self.today()
        tomorrow = today + timedelta(days=1)
        colors = dict(known.colors)
        season_read = known.season_read
        if season_read != today:
            # On the season's last day, tomorrow is in the next season.
            seasons = {season_name(today), season_name(tomorrow)}
            read = [await self._async_read(f"tempo?season={s}") for s in sorted(seasons)]
            for found in read:
                colors.update(found or {})
            if None not in read:
                season_read = today
        if Color.UNKNOWN in (colors.get(today, Color.UNKNOWN), colors.get(tomorrow, Color.UNKNOWN)):
            colors.update(await self._async_read("tempoLight") or {})
        # Two seasons are enough for the days left and the calendar.
        oldest = date(today.year - 2, SEASON_MONTH, 1)
        result = RteColors({d: c for d, c in colors.items() if d >= oldest}, season_read)
        if result != known:
            await self._store.async_save(result.to_dict())
        return result
