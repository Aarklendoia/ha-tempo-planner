"""The Linky's index read from Enedis through Conso API, without any hardware.

Conso API (https://conso.boris.sh) hands on Enedis' data to anyone holding a
token, given for three years once the meter's holder has consented. It is run
by one person, with rules of its own, and it bans an address that breaks them
without a word: one request a day per meter, at a random time between 6:00 and
10:00, at most one retry in the early afternoon, no loop, not even after a
restart, and one week at most per request. The reader keeps to them: it saves
each attempt before making it, and plans the next one from what it saved.

Enedis gives a day's index the next morning, around 8:00: the morning attempt
is made between 8:00 and 10:00.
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

# Raised in Repairs: the token refused, or the meter's data not given.
REFUSED = "conso_refused"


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


def next_attempt(state: ConsoState, now: datetime, rng: random.Random) -> datetime:
    """When to ask Conso API next, by its rules.

    Once a day, in the morning; again in the early afternoon only when the
    morning's attempt failed on Enedis' side. Not asked again the day the data
    is already read through yesterday. Started too late for the morning, the
    day's one attempt is made in the afternoon.
    """
    today = now.date()
    tomorrow = today + timedelta(days=1)
    tried_today = state.last_attempt is not None and state.last_attempt.date() == today
    up_to_date = state.read_through is not None and state.read_through >= today - timedelta(days=1)
    at = None
    if not tried_today and not up_to_date:
        at = random_time(today, MORNING, now, rng) or random_time(today, AFTERNOON, now, rng)
    elif tried_today and state.retry_wanted and state.last_attempt.time() < AFTERNOON[0]:
        at = random_time(today, AFTERNOON, now, rng)
    return at or random_time(tomorrow, MORNING, datetime.combine(tomorrow, time(), now.tzinfo), rng)


def request_days(state: ConsoState, today: date) -> tuple[date, date] | None:
    """The days to ask for, the last one excluded; None when nothing is missing.

    From the day after the last one read, a week at most, up to yesterday.
    """
    start = today - timedelta(days=MAX_DAYS)
    if state.read_through is not None:
        start = max(start, state.read_through + timedelta(days=1))
    return (start, today) if start < today else None


def parse_index(payload: Any) -> dict[date, dict[str, float]]:
    """The index of each day, in kWh, by register (keyed like the prices).

    To be written from a live answer (#139): the ids of Enedis' Tempo
    classes, the unit and the time of each index are not documented.
    """
    return {}


class ConsoReader:
    """Reads the Linky's index from Conso API, once a day, by its rules."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        token: str,
        rng: random.Random | None = None,
    ) -> None:
        self.hass = hass
        self._entry = entry
        self._token = token.strip()
        self.prm = prm_of(token)
        self._rng = rng or random.Random()
        self._session = async_get_clientsession(hass)
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{const.DOMAIN}.{entry.entry_id}.conso"
        )
        self.state = ConsoState()
        self.next_at: datetime | None = None
        self._cancel: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[dict[date, dict[str, float]]], None]] = []

    async def async_load(self) -> None:
        self.state = ConsoState.from_dict(await self._store.async_load())

    @callback
    def async_add_listener(self, listener: Callable[[dict[date, dict[str, float]]], None]) -> None:
        """Called with the index of the days read."""
        self._listeners.append(listener)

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
        now = dt_util.now()
        days = request_days(self.state, now.date())
        retry = self.state.last_attempt is not None and self.state.last_attempt.date() == now.date()
        if days is not None:
            self.state.last_attempt = now
            self.state.retry_wanted = False
            await self._store.async_save(self.state.to_dict())
            self.state.retry_wanted = await self._async_read(*days) and not retry
            await self._store.async_save(self.state.to_dict())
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
        if index:
            self.state.read_through = max(index)
            for listener in self._listeners:
                listener(index)
        return False
