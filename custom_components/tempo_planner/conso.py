"""The Linky's index read from Enedis through Conso API, without any hardware.

Conso API (https://conso.boris.sh) hands on Enedis' data to anyone holding a
token, given for three years once the meter's holder has consented. It is run
by one person, with rules of its own, and it bans an address that breaks them
without a word: one request a day per meter, at a random time between 6:00 and
10:00, at most one retry in the early afternoon, no loop, not even after a
restart, and one week at most per request. The reader keeps to them: it saves
each attempt before making it, and plans the next one from what it saved.

Enedis reads the index at midnight, and gives them the next morning, around
8:00: the morning attempt is made between 8:00 and 10:00. The index dated
D 00:00 is the one at the start of day D, the last one is yesterday's: a day's
energy is known two days later. Of the meter's calendars, the supplier's
gives the six Tempo registers EDF bills.

Each register's energy is imported as a statistic of its own, keyed like the
prices (`tempo_planner:linky_red_peak`), hour by hour where it fell: the peak
hours at midday, the off-peak ones before their end (the night before) or
after their start (the evening), as the colours of the two Tempo days tell.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import json
import logging
import random
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import const, issues
from .planner import Color, Settings

_LOGGER = logging.getLogger(__name__)

INDEX_URL = "https://conso.boris.sh/api/index_consommation"
# Conso API asks its users to say who they are.
USER_AGENT = "github.com/Aarklendoia/ha-tempo-planner"
TIMEOUT = aiohttp.ClientTimeout(total=60)
STORAGE_VERSION = 1

# The morning attempt, once the day before is known; the retry, early afternoon.
MORNING = (time(8, 0), time(10, 0))
AFTERNOON = (time(13, 0), time(15, 0))
# One request covers a week at most.
MAX_DAYS = 7

# Raised in Repairs: the token refused.
REFUSED = "conso_refused"

# The supplier calendar's Tempo classes, by Enedis' id, keyed like the prices.
CLASSES = {
    "BUHC": "blue_offpeak",
    "BUHP": "blue_peak",
    "BCHC": "white_offpeak",
    "BCHP": "white_peak",
    "RHC": "red_offpeak",
    "RHP": "red_peak",
}
UNITS = {"Wh": 0.001, "kWh": 1.0}


def statistic_id(key: str) -> str:
    """The statistic a register is imported as."""
    return f"{const.DOMAIN}:linky_{key}"


def prm_of(token: str | None) -> str | None:
    """The meter (PRM) a Conso API token is for: the `sub` of the JWT, 14 digits.

    None for a token that cannot be read. A token for several meters gives the
    first one.
    """
    if not token:
        return None
    parts = token.strip().split(".")
    if len(parts) != 3:
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except (ValueError, UnicodeDecodeError):
        return None
    sub = payload.get("sub") if isinstance(payload, dict) else None
    prms = sub if isinstance(sub, list) else [sub]
    return next(
        (str(prm) for prm in prms if isinstance(prm, str) and len(prm) == 14 and prm.isdigit()),
        None,
    )


@dataclass
class ConsoState:
    """What the reader keeps over a restart."""

    # The last request sent, saved before sending it.
    last_attempt: datetime | None = None
    # It failed on Enedis' side or on the way: one retry is allowed that day.
    retry_wanted: bool = False
    # The last day whose index were read.
    read_through: date | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "last_attempt": self.last_attempt.isoformat() if self.last_attempt else None,
            "retry_wanted": self.retry_wanted,
            "read_through": self.read_through.isoformat() if self.read_through else None,
        }

    @classmethod
    def from_dict(cls, data: Any) -> ConsoState:
        """What was kept; what cannot be read is left out."""
        if not isinstance(data, dict):
            return cls()
        try:
            last_attempt = datetime.fromisoformat(data["last_attempt"])
        except (KeyError, TypeError, ValueError):
            last_attempt = None
        try:
            read_through = date.fromisoformat(data["read_through"])
        except (KeyError, TypeError, ValueError):
            read_through = None
        return cls(last_attempt, bool(data.get("retry_wanted")), read_through)


def random_time(
    day: date, window: tuple[time, time], after: datetime, rng: random.Random
) -> datetime | None:
    """A random time of `day` in `window`, after `after`, never on a round minute.

    None when the window is over.
    """
    tz = after.tzinfo
    start = max(datetime.combine(day, window[0], tz), after + timedelta(minutes=1))
    end = datetime.combine(day, window[1], tz)
    if start >= end - timedelta(minutes=2):
        return None
    at = start + timedelta(seconds=rng.randrange(int((end - start).total_seconds()) - 60))
    if at.minute % 5 == 0:
        at += timedelta(minutes=1)
    return at


def last_known(today: date) -> date:
    """The last day whose energy Enedis can give: the day before yesterday."""
    return today - timedelta(days=2)


def next_attempt(state: ConsoState, now: datetime, rng: random.Random) -> datetime:
    """When to ask Conso API next, by its rules.

    Once a day, in the morning; again in the early afternoon only when the
    morning's attempt failed on Enedis' side. Not asked the day all that
    Enedis can give is already read. Started too late for the morning, the
    day's one attempt is made in the afternoon.
    """
    today = now.date()
    tomorrow = today + timedelta(days=1)
    tried_today = state.last_attempt is not None and state.last_attempt.date() == today
    up_to_date = state.read_through is not None and state.read_through >= last_known(today)
    at = None
    if not tried_today and not up_to_date:
        at = random_time(today, MORNING, now, rng) or random_time(today, AFTERNOON, now, rng)
    elif tried_today and state.retry_wanted and state.last_attempt.time() < AFTERNOON[0]:
        at = random_time(today, AFTERNOON, now, rng)
    return at or random_time(tomorrow, MORNING, datetime.combine(tomorrow, time(), now.tzinfo), rng)


def request_days(state: ConsoState, today: date) -> tuple[date, date] | None:
    """The index to ask for, the last day excluded; None when nothing is missing.

    From the start of the first day not read, a week at most, up to
    yesterday's index: the energy of the days before it. After a long
    outage, the days missed are caught up a week a day.
    """
    if state.read_through is None:
        start = today - timedelta(days=MAX_DAYS)
    else:
        start = state.read_through + timedelta(days=1)
    end = min(today, start + timedelta(days=MAX_DAYS))
    return (start, end) if start <= last_known(today) else None


def parse_index(payload: Any) -> dict[date, dict[str, float]]:
    """The index at the start of each day, in kWh, by register keyed like the prices.

    Read from the supplier calendar's Tempo classes, active energy consumed;
    only the days with all six.
    """
    found: dict[date, dict[str, float]] = {}
    contexts = payload.get("contexte") if isinstance(payload, dict) else None
    quantities = [
        quantity
        for context in (contexts if isinstance(contexts, list) else [])
        if isinstance(context, dict)
        for quantity in context.get("grandeur") or []
        # Active energy consumed.
        if isinstance(quantity, dict)
        and quantity.get("grandeurMetier") == "CONS"
        and quantity.get("grandeurPhysique") == "EA"
    ]
    for quantity in quantities:
        if (factor := UNITS.get(quantity.get("unite"))) is None:
            continue
        for calendar in quantity.get("calendrier") or []:
            if not isinstance(calendar, dict):
                continue
            for class_ in calendar.get("classeTemporelle") or []:
                if (
                    not isinstance(class_, dict)
                    or (key := CLASSES.get(class_.get("idClasseTemporelle"))) is None
                ):
                    continue
                for value in class_.get("valeur") or []:
                    try:
                        day = datetime.fromisoformat(value["d"]).date()
                        found.setdefault(day, {})[key] = float(value["v"]) * factor
                    except (KeyError, TypeError, ValueError):
                        continue
    return {day: index for day, index in sorted(found.items()) if len(index) == len(CLASSES)}


def registers_by_day(index: dict[date, dict[str, float]]) -> dict[date, dict[str, float]]:
    """Each register's energy of each day, from its index and the next day's.

    A day Enedis left out shares the energy from the index before it to the
    one after, evenly: the sum keeps up with the index.
    """
    days = sorted(index)
    found: dict[date, dict[str, float]] = {}
    for day, next_day in zip(days, days[1:], strict=False):
        span = (next_day - day).days
        for n in range(span):
            found[day + timedelta(days=n)] = {
                key: max(0.0, index[next_day][key] - value) / span
                for key, value in index[day].items()
            }
    return found


def place(
    day: date, key: str, kwh: float, color_of: Callable[[date], Color], settings: Settings
) -> list[tuple[datetime, float]]:
    """Where a register's energy of a day fell, by hour.

    The peak hours belong to the day's own Tempo day: at midday. The off-peak
    ones are the end of the night before, a Tempo day earlier (from midnight),
    and the evening (from the start of the off-peak hours): the register's
    colour tells which, split by their length when both days had it.
    """
    tz = dt_util.get_default_time_zone()
    if not key.endswith("_offpeak"):
        return [(datetime.combine(day, time(12), tz), kwh)]
    color = key.removesuffix("_offpeak")
    night = datetime.combine(day, time(), tz)
    evening = datetime.combine(day, time(settings.offpeak_start.hour), tz)
    before = color_of(day - timedelta(days=1)) == color
    after = color_of(day) == color
    if before != after:
        return [(night if before else evening, kwh)]
    night_hours = settings.offpeak_end.hour + settings.offpeak_end.minute / 60
    evening_hours = 24 - settings.offpeak_start.hour - settings.offpeak_start.minute / 60
    share = night_hours / (night_hours + evening_hours)
    return [(night, kwh * share), (evening, kwh * (1 - share))]


async def async_import(
    hass: HomeAssistant,
    index: dict[date, dict[str, float]],
    color_of: Callable[[date], Color],
    settings: Settings,
) -> date | None:
    """Import the registers' energy as statistics; the last day imported.

    Each statistic sums from where it was, its state the register's index.
    The hours already imported are skipped: reading a day again changes nothing.
    """
    days = registers_by_day(index)
    if not days or "recorder" not in hass.config.components:
        return None
    # Imported here: the recorder is only an after-dependency.
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.models import StatisticMeanType, StatisticMetaData
    from homeassistant.components.recorder.statistics import (
        async_add_external_statistics,
        get_last_statistics,
    )

    for key in CLASSES.values():
        stat_id = statistic_id(key)
        last = await get_instance(hass).async_add_executor_job(
            get_last_statistics, hass, 1, stat_id, False, {"sum", "state"}
        )
        rows = last.get(stat_id) or []
        total = (rows[0]["sum"] or 0.0) if rows else 0.0
        since = dt_util.utc_from_timestamp(rows[0]["start"]) if rows else None
        statistics = []
        done = 0.0
        for day, energy in days.items():
            done = index[day][key] if day in index else done
            for start, kwh in place(day, key, energy[key], color_of, settings):
                done += kwh
                if since is not None and start <= since:
                    continue
                total += kwh
                statistics.append({"start": start, "state": round(done, 3), "sum": round(total, 3)})
        if statistics:
            metadata: dict[str, Any] = {
                "mean_type": StatisticMeanType.NONE,
                "has_sum": True,
                "name": f"Linky {key.replace('_', ' ')}",
                "source": const.DOMAIN,
                "statistic_id": stat_id,
                "unit_of_measurement": "kWh",
            }
            # Unknown to older recorders, required from 2026.11.
            if "unit_class" in StatisticMetaData.__annotations__:
                metadata["unit_class"] = "energy"
            async_add_external_statistics(hass, metadata, statistics)
    return max(days)


class ConsoReader:
    """Reads the Linky's index from Conso API, once a day, by its rules."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        token: str,
        color_of: Callable[[date], Color],
        settings: Settings,
        rng: random.Random | None = None,
    ) -> None:
        self.hass = hass
        self._entry = entry
        self._token = token.strip()
        self._color_of = color_of
        self._settings = settings
        self.prm = prm_of(token)
        self._rng = rng or random.Random()
        self._session = async_get_clientsession(hass)
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, const.store_key(entry.entry_id, const.STORE_CONSO)
        )
        self.state = ConsoState()
        self.next_at: datetime | None = None
        self._cancel: CALLBACK_TYPE | None = None

    async def async_load(self) -> None:
        self.state = ConsoState.from_dict(await self._store.async_load())

    @callback
    def async_start(self) -> None:
        self._entry.async_on_unload(self.async_stop)
        self._schedule()

    @callback
    def async_stop(self) -> None:
        if self._cancel is not None:
            self._cancel()
            self._cancel = None

    @callback
    def _schedule(self) -> None:
        self.async_stop()
        self.next_at = next_attempt(self.state, dt_util.now(), self._rng)
        _LOGGER.debug("Next Conso API request at %s", self.next_at)
        self._cancel = async_track_point_in_time(self.hass, self._on_time, self.next_at)

    @callback
    def _on_time(self, _: datetime) -> None:
        self._cancel = None
        self._entry.async_create_background_task(
            self.hass, self.async_attempt(), f"{const.DOMAIN} Conso API"
        )

    async def async_attempt(self) -> None:
        """One request: saved before it is sent, so that a restart cannot repeat it."""
        try:
            now = dt_util.now()
            days = request_days(self.state, now.date())
            retry = (
                self.state.last_attempt is not None and self.state.last_attempt.date() == now.date()
            )
            if days is not None:
                self.state.last_attempt = now
                self.state.retry_wanted = False
                await self._store.async_save(self.state.to_dict())
                self.state.retry_wanted = await self._async_read(*days) and not retry
                await self._store.async_save(self.state.to_dict())
        except Exception:
            _LOGGER.exception("Cannot read the Linky's index from Conso API")
        finally:
            # Whatever happened, tomorrow is another day.
            self._schedule()

    async def _async_read(self, start: date, end: date) -> bool:
        """Ask for the index of `start` to `end` (excluded); True when worth a retry."""
        params = {"pointId": self.prm or "", "dateDebut": str(start), "dateFin": str(end)}
        headers = {"Authorization": f"Bearer {self._token}", "User-Agent": USER_AGENT}
        try:
            async with self._session.get(
                INDEX_URL, params=params, headers=headers, timeout=TIMEOUT
            ) as response:
                status = response.status
                payload = await response.json(content_type=None) if status == 200 else None
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            _LOGGER.warning("Cannot read the Linky's index from Conso API: %s", err)
            return True
        if status in (401, 403):
            issues.report(self.hass, REFUSED, REFUSED, prm=self.prm or "?")
            _LOGGER.warning("Conso API refused the token (HTTP %s)", status)
            return False
        if status != 200:
            _LOGGER.warning("Conso API could not give the Linky's index (HTTP %s)", status)
            return status >= 500
        issues.resolve(self.hass, REFUSED)
        index = parse_index(payload)
        if (last := await async_import(self.hass, index, self._color_of, self._settings)) is None:
            _LOGGER.warning("Conso API gave no Tempo index for %s to %s", start, end)
        else:
            self.state.read_through = last
        return False
