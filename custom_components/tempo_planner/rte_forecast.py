"""France's net consumption to come: the probable colours, better than the weather.

RTE picks the white days from the net consumption: the consumption less the
wind and solar production. RTE forecasts the consumption up to nine days ahead
(its "Consumption" API), but the wind production only for tomorrow, whose colour
is known by then. The wind production is estimated instead from the mean wind
forecast of ten large French cities (Open-Meteo, free, without a key: only
these cities' fixed coordinates are sent). The solar production, small in
winter, is left in the thresholds.

RTE's API needs an account on data.rte-france.com, free: an application
subscribed to the Consumption API, whose client id and secret are a setting.
Without them, nothing is asked.
"""

from __future__ import annotations

from base64 import b64encode
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import logging
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import issues

_LOGGER = logging.getLogger(__name__)

TOKEN_URL = "https://digital.iservices.rte-france.com/token/oauth/"
API_URL = "https://digital.iservices.rte-france.com/open_api"
# Tomorrow and the day after, then up to nine days ahead.
SHORT_TERM_URL = f"{API_URL}/consumption/v1/short_term"
WEEKLY_URL = f"{API_URL}/consumption/v1/weekly_forecasts"
WIND_URL = "https://api.open-meteo.com/v1/forecast"
# Paris, Lyon, Marseille, Lille, Toulouse, Bordeaux, Nantes, Strasbourg,
# Rennes, Tours: the cities the thresholds were fitted with.
CITIES = (
    (48.89, 2.29),
    (45.73, 4.83),
    (43.27, 5.38),
    (50.65, 3.03),
    (43.62, 1.49),
    (44.82, -0.56),
    (47.21, -1.62),
    (48.61, 7.74),
    (48.12, -1.65),
    (47.42, 0.74),
)
TIMEOUT = aiohttp.ClientTimeout(total=30)
# RTE updates its forecasts a few times a day.
UPDATE_INTERVAL = timedelta(hours=1)
# A token is asked again this long before it expires.
TOKEN_MARGIN = timedelta(minutes=5)
# Days ahead asked for: RTE's consumption, and the wind, today included.
DAYS_AHEAD = 9
WIND_DAYS = 10
# RTE's day for the colours: from 6:00 to 6:00 the next day.
DAY_START = time(6)
# The share of a day a series must cover for its mean to count.
COVERED = 0.9
# The more recent the forecast, the better: for one slot, the highest wins.
_RANK = {"D-3": 1, "D-2": 2, "D-1": 3, "ID": 4, "CURRENT": 5}


@dataclass(frozen=True)
class Slot:
    """A forecast value, in MW, over a time slot."""

    start: datetime
    end: datetime
    value: float
    kind: str  # the production type; empty for the consumption
    rank: int  # how near the forecast's horizon: see _RANK, 0 for a weekly one
    updated: str = ""  # when RTE made it, ISO: of two at one rank, the later wins


def parse_slots(payload: Any) -> list[Slot]:
    """Every value of an RTE API answer, whichever API.

    Each answer is `{"<resource>": [block, ...]}`, a block holding its
    `values`, each with `start_date`, `end_date` and `value`, and for some its
    `type` (the horizon, "D-1"), its `production_type` and its `updated_date`.
    The weekly forecasts come in several versions of each day, told apart by
    their `updated_date`.
    """
    slots: list[Slot] = []
    for blocks in payload.values() if isinstance(payload, dict) else []:
        for block in blocks if isinstance(blocks, list) else []:
            if not isinstance(block, dict):
                continue
            kind = str(block.get("production_type") or "")
            horizon = block.get("type")
            made = block.get("updated_date")
            for value in block.get("values") or []:
                if not isinstance(value, dict):
                    continue
                start = dt_util.parse_datetime(str(value.get("start_date", "")))
                end = dt_util.parse_datetime(str(value.get("end_date", "")))
                try:
                    mw = float(value["value"])
                except (KeyError, TypeError, ValueError):
                    continue
                if start is None or end is None or end <= start:
                    continue
                rank = _RANK.get(str(value.get("type") or horizon), 0)
                when = dt_util.parse_datetime(str(value.get("updated_date") or made or ""))
                updated = dt_util.as_utc(when).isoformat() if when else ""
                slots.append(Slot(start, end, mw, kind, rank, updated))
    return slots


def _best(slots: Iterable[Slot]) -> list[Slot]:
    """One value per slot: the most recent forecast's."""
    best: dict[tuple[datetime, str], Slot] = {}
    for slot in slots:
        key = (slot.start, slot.kind)
        if key not in best or (slot.rank, slot.updated) > (best[key].rank, best[key].updated):
            best[key] = slot
    return list(best.values())


def _daily_means(slots: list[Slot], days: Iterable[date]) -> dict[date, float]:
    """The mean of a series from 6:00 to 6:00, for each day it covers enough, in MW."""
    means: dict[date, float] = {}
    for day in days:
        start = dt_util.as_utc(datetime.combine(day, DAY_START, dt_util.get_default_time_zone()))
        end = dt_util.as_utc(
            datetime.combine(day + timedelta(days=1), DAY_START, dt_util.get_default_time_zone())
        )
        energy = covered = 0.0
        for slot in slots:
            overlap = (min(slot.end, end) - max(slot.start, start)).total_seconds()
            if overlap > 0:
                energy += slot.value * overlap
                covered += overlap
        if covered >= COVERED * (end - start).total_seconds():
            means[day] = energy / covered
    return means


@dataclass(frozen=True)
class WindModel:
    """France's mean wind production in MW, from the ten cities' mean wind in km/h.

    A cubic of the wind, plus `(growth + growth_per_kmh * w) * years`, the
    years counted from 1 September 2022: the wind farms grow. Fitted on RTE's
    eCO2mix figures and Open-Meteo's archive, September 2022 to December 2026.
    """

    base: float = 2505.0
    per_kmh: float = -876.86
    per_kmh2: float = 110.195
    per_kmh3: float = -2.3277
    growth: float = -170.6
    growth_per_kmh: float = 75.107
    # The fit holds between these winds; beyond, the nearest is taken.
    lowest: float = 3.9
    highest: float = 28.7

    def production(self, wind: float, day: date) -> float:
        w = min(max(wind, self.lowest), self.highest)
        years = (day - date(2022, 9, 1)).days / 365
        mw = self.base + w * (self.per_kmh + w * (self.per_kmh2 + w * self.per_kmh3))
        return max(0.0, mw + (self.growth + self.growth_per_kmh * w) * years)


def parse_wind(payload: Any) -> dict[date, float]:
    """The mean wind of each day all the cities forecast, in km/h."""
    places = payload if isinstance(payload, list) else [payload]
    by_day: dict[date, list[float]] = {}
    for place in places:
        daily = place.get("daily") if isinstance(place, dict) else None
        if not isinstance(daily, dict):
            return {}
        for day, wind in zip(
            daily.get("time") or [], daily.get("wind_speed_10m_mean") or [], strict=False
        ):
            try:
                by_day.setdefault(date.fromisoformat(str(day)), []).append(float(wind))
            except (TypeError, ValueError):
                continue
    return {d: sum(w) / len(w) for d, w in by_day.items() if len(w) == len(places)}


def net_consumption(
    consumption: list[Slot],
    winds: dict[date, float],
    days: Iterable[date],
    model: WindModel = WindModel(),
) -> dict[date, float]:
    """France's mean net consumption of each day both forecasts cover, in GW."""
    days = list(days)
    total = _daily_means(_best(consumption), days)
    return {
        day: round((total[day] - model.production(winds[day], day)) / 1000, 3)
        for day in days
        if day in total and day in winds
    }


class RteAuthError(Exception):
    """RTE refused the client id and secret."""


class RteForecastCoordinator(DataUpdateCoordinator[dict[date, float]]):
    """Asks RTE for its forecasts, keeping the last ones when it does not answer."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client_id: str, client_secret: str
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{entry.domain} RTE forecasts",
            update_interval=UPDATE_INTERVAL,
        )
        self._session = async_get_clientsession(hass)
        self._key = b64encode(f"{client_id}:{client_secret}".encode()).decode()
        self._token: str | None = None
        self._token_until: datetime | None = None
        self.outage = issues.Outage(hass, issues.RTE_FORECAST)

    async def _async_token(self) -> str:
        now = dt_util.utcnow()
        if self._token and self._token_until and now < self._token_until:
            return self._token
        async with self._session.post(
            TOKEN_URL,
            headers={"Authorization": f"Basic {self._key}"},
            data={"grant_type": "client_credentials"},
            timeout=TIMEOUT,
        ) as response:
            if response.status in (400, 401, 403):
                raise RteAuthError(f"HTTP {response.status}")
            response.raise_for_status()
            payload = await response.json(content_type=None)
        self._token = str(payload["access_token"])
        lifetime = timedelta(seconds=int(payload.get("expires_in", 3600)))
        self._token_until = now + lifetime - TOKEN_MARGIN
        return self._token

    async def _async_get(
        self, url: str, params: dict[str, str], required: dict[str, str] | None = None
    ) -> list[Slot]:
        """The values of an API; asked again with the `required` parameters only if refused."""
        token = await self._async_token()
        async with self._session.get(
            url, headers={"Authorization": f"Bearer {token}"}, params=params, timeout=TIMEOUT
        ) as response:
            if response.status == 400 and params != (required or {}):
                _LOGGER.debug("RTE refused %s %s: %s", url, params, await response.text())
                return await self._async_get(url, required or {}, required)
            if response.status == 401:
                # Expired early: a new token next time.
                self._token = None
            if response.status == 403:
                raise RteAuthError(f"no subscription to {url.split('/open_api/')[-1]}")
            response.raise_for_status()
            slots = parse_slots(await response.json(content_type=None))
        _LOGGER.debug("RTE %s %s: %d values", url, params, len(slots))
        return slots

    async def _async_wind(self) -> dict[date, float]:
        """The ten cities' mean wind forecast, by day."""
        params = {
            "latitude": ",".join(str(lat) for lat, _ in CITIES),
            "longitude": ",".join(str(lon) for _, lon in CITIES),
            "daily": "wind_speed_10m_mean",
            "timezone": "Europe/Paris",
            "forecast_days": str(WIND_DAYS),
        }
        async with self._session.get(WIND_URL, params=params, timeout=TIMEOUT) as response:
            response.raise_for_status()
            return parse_wind(await response.json(content_type=None))

    async def _async_read(self) -> dict[date, float]:
        tz = dt_util.get_default_time_zone()
        today = dt_util.now().date()
        start = datetime.combine(today, time(), tz)
        end = datetime.combine(today + timedelta(days=DAYS_AHEAD + 1), time(), tz)
        window = {"start_date": start.isoformat(), "end_date": end.isoformat()}
        consumption = await self._async_get(SHORT_TERM_URL, {"type": "D-1,D-2"})
        consumption += await self._async_get(WEEKLY_URL, window)
        winds = await self._async_wind()
        days = [today + timedelta(days=n) for n in range(1, DAYS_AHEAD + 1)]
        return net_consumption(consumption, winds, days)

    async def _async_update_data(self) -> dict[date, float]:
        try:
            found = await self._async_read()
        except RteAuthError as err:
            if not self.outage.failing:
                _LOGGER.warning(
                    "RTE refused the application of data.rte-france.com (%s): check "
                    "its client id and secret, and that it is subscribed to the "
                    "Consumption API",
                    err,
                )
            self.outage.failed(err, refused=True)
            return self._kept()
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as err:
            # Once per outage: the weather forecast does without.
            if not self.outage.failing:
                _LOGGER.warning("Cannot read the consumption or wind forecasts: %s", err)
            self.outage.failed(err)
            return self._kept()
        if self.outage.failing:
            _LOGGER.info("The consumption and wind forecasts are back")
        self.outage.answered()
        _LOGGER.debug("RTE net consumption forecast: %s", found)
        return found

    def _kept(self) -> dict[date, float]:
        """The last forecasts, for the days still to come."""
        today = dt_util.now().date()
        return {d: v for d, v in (self.data or {}).items() if d > today}
