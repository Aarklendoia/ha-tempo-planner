"""Load shedding inside Home Assistant: drive the appliances, keep their state."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import logging
from typing import Any
import uuid

from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import const, issues
from .colors import dated_color, meter_color, read_colors
from .house_model import Learned
from .planner import Color, Settings, tempo_day
from .shedding import (
    Appliance,
    Behaviour,
    Candidate,
    EarlyCandidate,
    EarlyTimers,
    Hours,
    PowerLevel,
    PowerSettings,
    PowerShed,
    PowerTimers,
    ShedReason,
    current_color,
    early_return_step,
    is_running,
    needs_keeping,
    power_level,
    power_step,
    scheduled_state,
    tariff_until,
    to_kw,
    usable_kwh,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1

_MISSING = (None, STATE_UNAVAILABLE, STATE_UNKNOWN)

# The power delays are counted on this tick, between readings.
POWER_TICK = timedelta(seconds=5)
# How often the early return on the battery is weighed.
EARLY_TICK = timedelta(minutes=1)
# Finished sheddings kept, to estimate what they saved.
SHEDS_KEPT = timedelta(days=400)
# Below this, an appliance draws nothing worth shedding.
IDLE_KW = 0.05

# Service and field that force a mode, and where the current mode is read.
_MODES: dict[str, tuple[str, str, str | None]] = {
    "select": ("select_option", "option", None),
    "input_select": ("select_option", "option", None),
    "climate": ("set_preset_mode", "preset_mode", "preset_mode"),
    "water_heater": ("set_operation_mode", "operation_mode", None),
}

_TEXTS = {
    "en": {
        "title": "⚡ Load shedding",
        "turned_on": "{name} was turned back on while shed: turned off again until {until}."
        " Turn its load shedding off to keep it on.",
        "mode_changed": "{name} left its reduced mode while shed: set back until {until}."
        " Turn its load shedding off to keep it.",
        "running": "{name} runs while it should not, until {until}.",
        "until_power": "the power comes down",
    },
    "fr": {
        "title": "⚡ Délestage",
        "turned_on": "{name} a été rallumé pendant le délestage : recoupé jusqu'à {until}."
        " Désactive son délestage pour le garder allumé.",
        "mode_changed": "{name} a quitté son mode réduit pendant le délestage : remis jusqu'à"
        " {until}. Désactive son délestage pour le garder.",
        "running": "{name} fonctionne alors qu'il ne devrait pas, jusqu'à {until}.",
        "until_power": "ce que la consommation baisse",
    },
}


def signal_update(entry_id: str) -> str:
    """Sent when the shedding state of the appliances changes."""
    return f"{const.DOMAIN}_{entry_id}_shedding"


def signal_added(entry_id: str) -> str:
    """Sent with an appliance that needs its entities."""
    return f"{const.DOMAIN}_{entry_id}_appliance_added"


@dataclass
class ShedState:
    """Where an appliance stands; kept across restarts."""

    shed: bool = False
    reason: ShedReason | None = None
    until: datetime | None = None
    # The state to restore: "on"/"off", or the mode before the reduced one.
    saved: str | None = None
    # The alert behaviour notifies once per running spell.
    running: bool = False
    # The state seen when the shedding started (its context): no override, even
    # when its change event is handled after the start.
    seen: str | None = None
    # Shed by power: when, and what it drew then.
    since: datetime | None = None
    power_kw: float | None = None
    # When the shedding started, whatever its reason.
    started: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "shed": self.shed,
            "reason": str(self.reason) if self.reason else None,
            "until": self.until.isoformat() if self.until else None,
            "saved": self.saved,
            "running": self.running,
            "seen": self.seen,
            "since": self.since.isoformat() if self.since else None,
            "power_kw": self.power_kw,
            "started": self.started.isoformat() if self.started else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShedState:
        return cls(
            shed=bool(data.get("shed")),
            reason=ShedReason(r) if (r := data.get("reason")) else None,
            until=dt_util.parse_datetime(u) if (u := data.get("until")) else None,
            saved=data.get("saved"),
            running=bool(data.get("running")),
            seen=data.get("seen"),
            since=dt_util.parse_datetime(t) if (t := data.get("since")) else None,
            power_kw=data.get("power_kw"),
            started=dt_util.parse_datetime(t) if (t := data.get("started")) else None,
        )


class LoadShedder:
    """Holds the appliances and sheds them."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        settings: Settings,
        config: dict,
        pp: Callable[[date], Color] = lambda _: Color.UNKNOWN,
    ):
        self.hass = hass
        self.entry_id = entry_id
        self._settings = settings
        self._color_entity: str | None = config.get(const.CONF_TODAY_COLOR)
        self._tomorrow_entity: str | None = config.get(const.CONF_TOMORROW_COLOR)
        self._period_entity: str | None = config.get(const.CONF_TARIFF_PERIOD)
        # The colour RTE's PP signals tell of a day: red on a PP day, until its
        # Tempo colour comes.
        self._pp = pp
        # The colour of each Tempo day as announced the day before, or as given by
        # an entity that names its day.
        self._announced: dict[date, Color] = {}
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, const.store_key(entry_id, const.STORE_APPLIANCES)
        )
        self.appliances: dict[str, Appliance] = {}
        self.states: dict[str, ShedState] = {}
        # Finished sheddings: the appliance, its start and its end.
        self.sheds: list[tuple[str, datetime, datetime]] = []
        self._lock = asyncio.Lock()
        self._unsubs: list[Callable[[], None]] = []
        self._unsub_watch: Callable[[], None] | None = None
        self._unsub_schedules: Callable[[], None] | None = None
        self._unsub_keep: Callable[[], None] | None = None
        # Appliances handed back by their keep entity, until the end of that shedding.
        self.kept: dict[str, datetime] = {}
        # The colour whose schedules the appliances follow; they switch when it changes.
        self._schedule_color: Color | None = None
        # Load shedding by power.
        self.power = PowerSettings()
        self.power_kw: float | None = None
        self.level = PowerLevel.NONE
        self._timers = PowerTimers()
        self._unsub_power: list[Callable[[], None]] = []
        # Early return on the battery.
        self._battery_entity: str | None = config.get(const.CONF_BATTERY_SOC)
        self._early_timers: dict[str, EarlyTimers] = {}
        # Brought back early, and shed again since: until the end of the peak hours.
        self.early_back: dict[str, datetime] = {}
        self.early_done: dict[str, datetime] = {}
        # What it weighed last, for the panel; in observation, what it would have done.
        self.early: dict[str, Any] = {}
        # What the house taught (heating.py): the model, the heating appliance and
        # the outdoor temperature now; None while nothing is learnt.
        self.learned: Callable[[], Learned | None] = lambda: None

    # --- Life cycle -------------------------------------------------------

    async def async_load(self) -> None:
        """Read the appliances, before their entities are set up."""
        stored = await self._store.async_load() or {}
        for data in stored.get("appliances", []):
            try:
                appliance = Appliance.from_dict(data)
            except (KeyError, ValueError, TypeError):
                _LOGGER.warning("Ignoring a stored appliance that cannot be read: %s", data)
                _report_unreadable(self.hass, data)
                continue
            self.appliances[appliance.id] = appliance
        self.states = {
            key: ShedState.from_dict(data)
            for key, data in stored.get("states", {}).items()
            if key in self.appliances
        }
        try:
            self.power = PowerSettings.from_dict(stored.get("power") or {})
        except (TypeError, ValueError):
            _LOGGER.warning("Ignoring stored power settings that cannot be read")
            issues.report(self.hass, issues.UNREADABLE_POWER, "unreadable_power", persistent=True)
        for appliance_id, start, end in stored.get("sheds", []):
            if (begin := dt_util.parse_datetime(start)) and (finish := dt_util.parse_datetime(end)):
                self.sheds.append((appliance_id, begin, finish))
        for appliance_id, until in stored.get("kept", {}).items():
            if appliance_id in self.appliances and (end := dt_util.parse_datetime(until)):
                self.kept[appliance_id] = end
        for key, target in (("early_back", self.early_back), ("early_done", self.early_done)):
            for appliance_id, until in stored.get(key, {}).items():
                if appliance_id in self.appliances and (end := dt_util.parse_datetime(until)):
                    target[appliance_id] = end
        for day, color in stored.get("announced", {}).items():
            try:
                self._announced[date.fromisoformat(day)] = Color(color)
            except ValueError:
                continue

    async def async_start(self) -> None:
        """Follow the tariff and the appliances, and shed what must be."""
        for boundary in (self._settings.offpeak_start, self._settings.offpeak_end):
            self._unsubs.append(
                async_track_time_change(
                    self.hass,
                    self._on_time,
                    hour=boundary.hour,
                    minute=boundary.minute,
                    second=boundary.second,
                )
            )
        if self._color_entity:
            self._unsubs.append(
                async_track_state_change_event(self.hass, self._color_entity, self._on_color)
            )
        if self._period_entity:
            self._unsubs.append(
                async_track_state_change_event(self.hass, self._period_entity, self._on_period)
            )
        if self._tomorrow_entity:
            self._unsubs.append(
                async_track_state_change_event(self.hass, self._tomorrow_entity, self._on_tomorrow)
            )
            self._remember_colors()
        self._watch()
        # Started in the middle of a day: schedules act at their next change only,
        # like an automation, so a manual change made meanwhile is kept.
        self._schedule_color = self.color()
        await self.async_evaluate()
        self._start_power()
        self._unsubs.append(async_track_time_interval(self.hass, self._on_early_tick, EARLY_TICK))

    async def async_stop(self, release: bool = False) -> None:
        """Stop acting.

        Appliances stay as they are and are taken over on the next start (a
        restart, a reload); with release, for an entry disabled, they are
        handed back first.
        """
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._unwatch()
        self._stop_power()
        if release:
            await self.async_release_all()
        await self._store.async_save(self._data())

    async def async_release_all(self) -> None:
        """Hand back every appliance shed, as it was, whatever its schedules say."""
        async with self._lock:
            for appliance in self.appliances.values():
                state = self.states.get(appliance.id)
                if state is not None and state.shed:
                    await self._release(appliance, state, follow_schedule=False)
            self.kept.clear()

    async def async_remove_store(self) -> None:
        """The entry removed: nothing of it is kept."""
        await self._store.async_remove()

    @callback
    def _unwatch(self) -> None:
        for unsub in (self._unsub_watch, self._unsub_schedules, self._unsub_keep):
            if unsub:
                unsub()
        self._unsub_watch = self._unsub_schedules = self._unsub_keep = None

    @callback
    def _watch(self) -> None:
        self._unwatch()
        watched = sorted({a.watched_entity for a in self.appliances.values()})
        if watched:
            self._unsub_watch = async_track_state_change_event(
                self.hass, watched, self._on_appliance
            )
        schedules = sorted({s for a in self.appliances.values() for s in a.schedules})
        if schedules:
            self._unsub_schedules = async_track_state_change_event(
                self.hass, schedules, self._on_schedule
            )
        keep = sorted({a.keep_entity for a in self.appliances.values() if a.keep_entity})
        if keep:
            self._unsub_keep = async_track_state_change_event(self.hass, keep, self._on_keep)

    # --- Changes from the API and the switches ------------------------------

    async def async_save_appliance(self, data: dict[str, Any]) -> Appliance:
        """Add an appliance, or replace the one with the same id."""
        appliance_id = data.get("id") or uuid.uuid4().hex
        appliance = Appliance.from_dict({**data, "id": appliance_id})
        old = self.appliances.get(appliance_id)
        async with self._lock:
            state = self._state(appliance_id)
            if old is not None and state.shed and _drives_otherwise(old, appliance):
                # Restored with the old settings, shed again with the new ones.
                await self._release(old, state)
            self.appliances[appliance_id] = appliance
            self._save()
        issues.resolve(self.hass, issues.UNREADABLE_APPLIANCE + appliance.name)
        self._watch()
        if old is None:
            async_dispatcher_send(self.hass, signal_added(self.entry_id), appliance)
        await self.async_evaluate()
        if old is None or _schedules_of(old) != _schedules_of(appliance):
            # New schedules apply at once.
            async with self._lock:
                if not self._state(appliance_id).shed:
                    await self._follow_schedule(appliance, self.color())
        if old is not None and old.name != appliance.name:
            # Entity names are translated once: reloading renames them.
            self.hass.config_entries.async_schedule_reload(self.entry_id)
        return appliance

    async def async_delete_appliance(self, appliance_id: str) -> None:
        appliance = self.appliances.get(appliance_id)
        if appliance is None:
            raise KeyError(appliance_id)
        async with self._lock:
            if self._state(appliance_id).shed:
                # Handed back as it was, whatever its schedules say.
                await self._release(appliance, self._state(appliance_id), follow_schedule=False)
            del self.appliances[appliance_id]
            self.states.pop(appliance_id, None)
            self.kept.pop(appliance_id, None)
            self._save()
        issues.resolve(self.hass, issues.APPLIANCE_FAILED + appliance_id)
        self._watch()
        registry = er.async_get(self.hass)
        for platform, suffix in (("switch", "shed_enabled"), ("binary_sensor", "shed")):
            unique_id = f"{self.entry_id}_{appliance_id}_{suffix}"
            if entity_id := registry.async_get_entity_id(platform, const.DOMAIN, unique_id):
                registry.async_remove(entity_id)
        async_dispatcher_send(self.hass, signal_update(self.entry_id))

    async def async_set_enabled(self, appliance_id: str, enabled: bool) -> None:
        appliance = self.appliances[appliance_id]
        await self.async_save_appliance({**appliance.to_dict(), "enabled": enabled})

    # --- Evaluation -------------------------------------------------------

    @callback
    def _on_time(self, _: datetime) -> None:
        self.hass.async_create_task(self.async_evaluate())

    @callback
    def _on_keep(self, _: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(self.async_evaluate())

    @callback
    def _on_color(self, _: Event[EventStateChangedData]) -> None:
        # Jour Tempo's colour of the day turned into the next day's at midnight
        # before its 1.0.3, and does at 6:00 since.
        self._remember_colors()
        self.hass.async_create_task(self.async_evaluate())

    @callback
    def _on_period(self, _: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(self.async_evaluate())

    @callback
    def _on_tomorrow(self, _: Event[EventStateChangedData]) -> None:
        self._remember_colors()

    @callback
    def _remember_colors(self) -> None:
        """Keep the colours to come, and today's when the entity names its day.

        RTE Tempo's current colour lags behind at 06:00, and Jour Tempo's turned
        into the next day's at midnight before its 1.0.3: the colour kept wins
        over both.
        """
        today = tempo_day(dt_util.now(), self._settings)
        known = {d: c for d, c in self._read_colors(today).items() if d > today}
        state = self.hass.states.get(self._color_entity) if self._color_entity else None
        if state is not None and "date" in state.attributes:
            when, color = dated_color(state.state, state.attributes["date"], today)
            if when == today and color is not Color.UNKNOWN:
                known[today] = color
        colors = {d: c for d, c in self._announced.items() if d >= today} | known
        if not known or colors == self._announced:
            return
        self._announced = colors
        self._save()

    def _read_colors(self, day: date) -> dict[date, Color]:
        return read_colors(self.hass, self._color_entity, self._tomorrow_entity, day)

    def color(self) -> Color:
        """Colour of the Tempo day in progress: the one the meter bills, else as announced."""
        now = dt_util.now()
        billed = meter_color(self.hass, self._period_entity, self._settings, now)
        if billed is not Color.UNKNOWN:
            return billed
        day = tempo_day(now, self._settings)
        day_start = datetime.combine(day, self._settings.offpeak_end, now.tzinfo)
        state = self.hass.states.get(self._color_entity) if self._color_entity else None
        dated = state is not None and "date" in state.attributes
        when, color = dated_color(
            state.state if state else None,
            state.attributes.get("date") if state else None,
            day,
        )
        if when != day:
            # Jour Tempo before 1.0.3, from midnight to 06:00: the next day's colour.
            color, updated = Color.UNKNOWN, None
        elif dated:
            # The day it names is the one in progress: no lag to fear.
            updated = day_start
        else:
            updated = state.last_updated if state else None
        color = current_color(color, updated, self._announced.get(day), day_start)
        return self._pp(day) if color is Color.UNKNOWN else color

    def next_color(self) -> Color:
        """Colour of the next Tempo day, as the colour entities give it now.

        Red on a PP day until its colour comes.
        """
        day = tempo_day(dt_util.now(), self._settings)
        tomorrow = day + timedelta(days=1)
        return self._read_colors(day).get(tomorrow, self._pp(tomorrow))

    async def async_evaluate(self) -> None:
        """Shed or release every appliance by the current tariff."""
        now = dt_util.now()
        color = self.color()
        async with self._lock:
            changed = False
            kept = len(self.kept)
            self.kept = {k: end for k, end in self.kept.items() if end > now}
            self.early_back = {k: end for k, end in self.early_back.items() if end > now}
            self.early_done = {k: end for k, end in self.early_done.items() if end > now}
            # Released by this pass: already put where their schedule wants them.
            released: set[str] = set()
            for appliance in list(self.appliances.values()):
                state = self._state(appliance.id)
                until = tariff_until(
                    appliance,
                    now,
                    color,
                    self._settings.offpeak_start,
                    self._settings.offpeak_end,
                )
                if until is not None and self._kept(appliance, until):
                    # Its keep entity is low: handed back until this shedding ends.
                    until = None
                # The colour entity is briefly unavailable: no flicker, the
                # shedding in progress goes on until its end.
                if (
                    color is Color.UNKNOWN
                    and state.shed
                    and appliance.enabled
                    and state.until is not None
                    and now < state.until
                ):
                    continue
                if state.shed and not appliance.enabled:
                    # Its switch is off: handed back, whatever the reason.
                    await self._release(appliance, state)
                    released.add(appliance.id)
                    changed = True
                elif until is not None and not state.shed:
                    await self._shed(appliance, state, until)
                    changed = True
                elif until is not None and state.reason is ShedReason.POWER:
                    # Already shed by power: the tariff takes over, with the same
                    # state to restore.
                    state.reason, state.until = ShedReason.TARIFF, until
                    state.since = state.power_kw = None
                    changed = True
                elif until is not None and state.until != until:
                    state.until = until
                    changed = True
                elif until is None and state.shed and state.reason is ShedReason.TARIFF:
                    await self._release(appliance, state)
                    released.add(appliance.id)
                    changed = True
            if changed or kept != len(self.kept):
                self._save()
            if color is not Color.UNKNOWN and color != self._schedule_color:
                # A new Tempo day: each appliance follows the schedule of its colour.
                self._schedule_color = color
                for appliance in list(self.appliances.values()):
                    if appliance.id not in released and not self._state(appliance.id).shed:
                        await self._follow_schedule(appliance, color)
        async_dispatcher_send(self.hass, signal_update(self.entry_id))

    def _kept(self, appliance: Appliance, until: datetime) -> bool:
        """Whether the appliance escapes the tariff shedding that ends at `until`."""
        if self.kept.get(appliance.id) == until:
            return True
        if appliance.keep_entity is None:
            return False
        current = self.hass.states.get(appliance.keep_entity)
        if not needs_keeping(appliance, None if _missing(current) else current.state):
            return False
        self.kept[appliance.id] = until
        _LOGGER.info(
            "%s handed back until %s: %s is low", appliance.name, until, appliance.keep_entity
        )
        return True

    def _state(self, appliance_id: str) -> ShedState:
        return self.states.setdefault(appliance_id, ShedState())

    async def _shed(
        self,
        appliance: Appliance,
        state: ShedState,
        until: datetime | None,
        reason: ShedReason = ShedReason.TARIFF,
    ) -> None:
        state.shed, state.reason, state.until = True, reason, until
        state.started = dt_util.now()
        if (seen := self.hass.states.get(appliance.watched_entity)) is not None:
            state.seen = seen.context.id
        current = self.hass.states.get(appliance.entity_id)
        if appliance.behaviour is Behaviour.OFF:
            state.saved = None if _missing(current) else _on_off(current)
            if state.saved == "on":
                await self._call(appliance, "turn_off")
        elif appliance.behaviour is Behaviour.REDUCED:
            mode = _mode(appliance, current)
            state.saved = mode
            if mode is not None and mode != appliance.reduced_option:
                await self._set_mode(appliance, appliance.reduced_option)
        else:
            state.saved = None
            watched = self.hass.states.get(appliance.watched_entity)
            state.running = is_running(appliance, None if _missing(watched) else watched.state)
            if state.running:
                await self._notify(appliance, "running", until)

    async def _release(
        self, appliance: Appliance, state: ShedState, follow_schedule: bool = True
    ) -> None:
        self.states[appliance.id] = ShedState()
        self._log_shed(appliance, state)
        # With a schedule for today's colour, it says what the appliance does next.
        if follow_schedule and await self._follow_schedule(appliance, self.color()):
            return
        current = self.hass.states.get(appliance.entity_id)
        if appliance.behaviour is Behaviour.OFF:
            if state.saved == "on" and not _missing(current) and _on_off(current) == "off":
                await self._call(appliance, "turn_on")
        elif appliance.behaviour is Behaviour.REDUCED:
            mode = _mode(appliance, current)
            if state.saved and mode == appliance.reduced_option and state.saved != mode:
                await self._set_mode(appliance, state.saved)

    def _log_shed(self, appliance: Appliance, state: ShedState) -> None:
        """Remember a finished shedding; an alert-only appliance avoided nothing."""
        if state.started is None or appliance.behaviour is Behaviour.ALERT:
            return
        now = dt_util.now()
        oldest = now - SHEDS_KEPT
        self.sheds = [s for s in self.sheds if s[2] >= oldest]
        self.sheds.append((appliance.id, state.started, now))

    def shed_spells(self, start: datetime, end: datetime) -> list[tuple[str, datetime, datetime]]:
        """The sheddings within [start, end], the ones in progress included."""
        now = dt_util.now()
        spells = list(self.sheds)
        for appliance_id, state in self.states.items():
            appliance = self.appliances.get(appliance_id)
            if (
                state.shed
                and state.started is not None
                and appliance is not None
                and appliance.behaviour is not Behaviour.ALERT
            ):
                spells.append((appliance_id, state.started, now))
        return [
            (appliance_id, max(begin, start), min(finish, end))
            for appliance_id, begin, finish in spells
            if begin < end and finish > start
        ]

    # --- Schedules --------------------------------------------------------

    @callback
    def _on_schedule(self, event: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(
            self._async_schedule_changed(event.data["entity_id"], event.data["new_state"])
        )

    async def _async_schedule_changed(self, entity_id: str, new: State | None) -> None:
        if _missing(new):
            return
        async with self._lock:
            color = self.color()
            for appliance in list(self.appliances.values()):
                if (
                    appliance.enabled
                    and appliance.schedule_for(color) == entity_id
                    and not self._state(appliance.id).shed
                ):
                    await self._apply(appliance, scheduled_state(appliance, new.state == "on"))

    async def _follow_schedule(self, appliance: Appliance, color: Color) -> bool:
        """Put the appliance where its schedule for `color` wants it; False without one."""
        if not appliance.enabled or (schedule := appliance.schedule_for(color)) is None:
            return False
        state = self.hass.states.get(schedule)
        if _missing(state):
            return False
        await self._apply(appliance, scheduled_state(appliance, state.state == "on"))
        return True

    async def _apply(self, appliance: Appliance, target: str | None) -> None:
        current = self.hass.states.get(appliance.entity_id)
        if target is None or _missing(current):
            return
        if appliance.behaviour is Behaviour.OFF:
            if _on_off(current) != target:
                service = "turn_on" if target == "on" else "turn_off"
                await self._call(appliance, service)
        elif appliance.behaviour is Behaviour.REDUCED and _mode(appliance, current) != target:
            await self._set_mode(appliance, target)

    # --- Appliances changed by someone else --------------------------------

    @callback
    def _on_appliance(self, event: Event[EventStateChangedData]) -> None:
        # Read now, in the order of the events: a change made before a shedding
        # started is no override, even when handled after it.
        entity_id = event.data["entity_id"]
        shed = [
            a.id
            for a in self.appliances.values()
            if a.watched_entity == entity_id and self.status(a.id).shed
        ]
        if shed:
            self.hass.async_create_task(self._async_enforce(shed, event.data["new_state"]))

    async def _async_enforce(self, appliance_ids: list[str], current: State | None) -> None:
        async with self._lock:
            changed = False
            for appliance_id in appliance_ids:
                appliance = self.appliances.get(appliance_id)
                state = self.states.get(appliance_id)
                if appliance is None or state is None or not state.shed:
                    continue
                changed |= await self._enforce(appliance, state, current)
            if changed:
                self._save()
        if changed:
            # An alert-only appliance started or stopped running.
            async_dispatcher_send(self.hass, signal_update(self.entry_id))

    async def _enforce(self, appliance: Appliance, state: ShedState, current: State | None) -> bool:
        if _missing(current) or current.context.id == state.seen:
            return False
        if appliance.behaviour is Behaviour.OFF:
            if _on_off(current) != "on":
                return False
            first = state.saved is None
            if first:
                # Unavailable when the shedding started: it was on.
                state.saved = "on"
            await self._call(appliance, "turn_off")
            if not first:
                await self._notify(appliance, "turned_on", state.until)
            return first
        if appliance.behaviour is Behaviour.REDUCED:
            mode = _mode(appliance, current)
            if mode is None or mode == appliance.reduced_option:
                return False
            first = state.saved is None
            if first:
                state.saved = mode
            await self._set_mode(appliance, appliance.reduced_option)
            if not first:
                await self._notify(appliance, "mode_changed", state.until)
            return first
        running = is_running(appliance, current.state)
        if running and not state.running:
            await self._notify(appliance, "running", state.until)
        if running != state.running:
            state.running = running
            return True
        return False

    # --- Load shedding by power ----------------------------------------------

    @callback
    def _start_power(self) -> None:
        if not self.power.enabled or not self.power.power_entity:
            return
        self._unsub_power = [
            async_track_state_change_event(
                self.hass, self.power.power_entity, self._on_power_reading
            ),
            async_track_time_interval(self.hass, self._on_power_tick, POWER_TICK),
        ]

    @callback
    def _stop_power(self) -> None:
        for unsub in self._unsub_power:
            unsub()
        self._unsub_power = []
        self._timers = PowerTimers()

    @callback
    def _on_power_reading(self, _: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(self.async_power_step())

    @callback
    def _on_power_tick(self, _: datetime) -> None:
        self.hass.async_create_task(self.async_power_step())

    async def async_save_power(self, data: dict[str, Any]) -> PowerSettings:
        """New power settings: what was shed by power comes back, then it starts over."""
        settings = PowerSettings.from_dict(data)
        self._stop_power()
        async with self._lock:
            for appliance in list(self.appliances.values()):
                state = self._state(appliance.id)
                if state.shed and state.reason is ShedReason.POWER:
                    await self._release(appliance, state)
            self.power = settings
            self.level, self.power_kw = PowerLevel.NONE, None
            if not (settings.early_enabled and settings.early_act):
                # No longer driven: what came back early is shed again.
                for appliance_id in self.early_back:
                    self.kept.pop(appliance_id, None)
                self.early_back.clear()
            self._save()
        issues.resolve(self.hass, issues.UNREADABLE_POWER)
        self._start_power()
        await self.async_evaluate()
        await self.async_power_step()
        async_dispatcher_send(self.hass, signal_update(self.entry_id))
        return settings

    # --- Early return on the battery ---------------------------------------

    @callback
    def _on_early_tick(self, _: datetime) -> None:
        self.hass.async_create_task(self.async_early_step())

    def _read_number(self, entity_id: str | None) -> float | None:
        state = self.hass.states.get(entity_id) if entity_id else None
        if _missing(state):
            return None
        try:
            return float(state.state)
        except ValueError:
            return None

    async def async_early_step(self) -> None:
        """Bring back early, or shed again, what the battery covers or no longer does."""
        if not self.power.early_enabled:
            self.early = {}
            return
        now = dt_util.now()
        end = self._settings.offpeak_start
        until = datetime.combine(now.date(), end, now.tzinfo)
        changed = False
        async with self._lock:
            if not self.power.early_start <= now.time() < end:
                self._early_timers.clear()
                return
            candidates: list[EarlyCandidate] = []
            drawn = 0.0
            meters: set[str] = set()
            learned = self.learned()
            taught: list[str] = []
            ordered = sorted(self.appliances.values(), key=lambda a: (-a.priority, a.name))
            for appliance in ordered:
                kw = appliance.early_kw if appliance.early_kw is not None else appliance.power_kw
                if (
                    learned is not None
                    and appliance.id == learned.appliance_id
                    and (draw := learned.model.draw_at(learned.outdoor_c)) is not None
                ):
                    # What it drew once relaunched, the evenings before.
                    kw = draw
                    taught.append(appliance.id)
                if (
                    not appliance.enabled
                    or not appliance.early_return
                    or appliance.hours is not Hours.PEAK
                    or appliance.behaviour is Behaviour.ALERT
                    or kw is None
                ):
                    continue
                state = self._state(appliance.id)
                back = self.early_back.get(appliance.id) == until
                shed = state.shed and state.reason is ShedReason.TARIFF and state.until == until
                if not back and not shed:
                    continue
                if back:
                    measured = self._read_kw(appliance.power_entity)
                    if measured is None:
                        drawn += kw
                    elif appliance.power_entity not in meters:
                        # A meter shared by several appliances counts once.
                        meters.add(appliance.power_entity)
                        drawn += measured
                candidates.append(
                    EarlyCandidate(
                        appliance.id,
                        kw,
                        back=back,
                        done=self.early_done.get(appliance.id) == until,
                    )
                )
            if self.early.get("date") != now.date().isoformat():
                self.early = {"date": now.date().isoformat(), "would": {}}
            soc = self._read_number(self._battery_entity)
            house = self._read_kw(self.power.house_entity)
            self.early.update(at=now.isoformat(), observing=not self.power.early_act)
            base_kwh = learned.model.base_kwh(now, until) if learned is not None else None
            self.early["learned"] = {
                "base": base_kwh is not None,
                "appliances": taught,
            }
            if not candidates:
                self.early.update(surplus_kwh=None, next=None, missing=None)
                return
            if soc is None or house is None:
                # Nothing to weigh: nothing moves.
                self.early.update(
                    surplus_kwh=None,
                    next=None,
                    missing="battery" if soc is None else "house",
                )
                return
            decision = early_return_step(
                now,
                until,
                usable_kwh(
                    soc, self._settings.battery_capacity_kwh, self._settings.battery_reserve_pct
                ),
                max(0.0, house - drawn),
                house,
                self._early_grid_kw(),
                self._settings.inverter_kw,
                self.power,
                candidates,
                self._early_timers,
                base_kwh,
            )
            self.early.update(surplus_kwh=decision.surplus_kwh, next=decision.next_id, missing=None)
            for appliance_id in decision.shed:
                self.kept.pop(appliance_id, None)
                self.early_back.pop(appliance_id, None)
                self.early_done[appliance_id] = until
                _LOGGER.info("%s shed again: the battery no longer covers it", appliance_id)
                changed = True
            for appliance_id in decision.release:
                if not self.power.early_act:
                    # Observation: what it would have done, the first time this evening.
                    self.early["would"].setdefault(appliance_id, now.isoformat())
                    continue
                self.kept[appliance_id] = until
                self.early_back[appliance_id] = until
                _LOGGER.info(
                    "%s brought back early: the battery covers it until %s", appliance_id, until
                )
                changed = True
            if changed:
                self._save()
        if changed:
            await self.async_evaluate()
        else:
            async_dispatcher_send(self.hass, signal_update(self.entry_id))

    async def async_set_power_enabled(self, enabled: bool) -> None:
        await self.async_save_power({**self.power.to_dict(), "enabled": enabled})

    def limits(self) -> tuple[float | None, float | None]:
        """The soft and hard limits now, in kW."""
        now = dt_util.now().time()
        offpeak = not (self._settings.offpeak_end <= now < self._settings.offpeak_start)
        return self.power.soft_for(self.color(), offpeak), self.power.hard_limit_kw

    def _read_kw(self, entity_id: str | None) -> float | None:
        state = self.hass.states.get(entity_id) if entity_id else None
        if _missing(state):
            return None
        return to_kw(state.state, state.attributes.get("unit_of_measurement"))

    def _early_grid_kw(self) -> float | None:
        """What the house really draws from the grid, for the early return.

        The shedding may read the meter's apparent power (VA), which stays well above
        zero while the battery covers the house: the chart's sensor comes first.
        """
        real = self._read_kw(self.power.chart_entity)
        return real if real is not None else self._read_kw(self.power.power_entity)

    def _draws(self, appliance: Appliance) -> tuple[bool, float | None]:
        """Whether shedding the appliance frees something, and how much (None: unknown)."""
        current = self.hass.states.get(appliance.entity_id)
        if _missing(current):
            return False, None
        if appliance.behaviour is Behaviour.OFF and _on_off(current) == "off":
            return False, None
        if appliance.behaviour is Behaviour.REDUCED and (
            _mode(appliance, current) == appliance.reduced_option
        ):
            return False, None
        measured = self._read_kw(appliance.power_entity)
        if measured is not None:
            return measured > IDLE_KW, measured
        return True, appliance.power_kw

    def _meter_told_apart(self, appliance: Appliance) -> bool:
        """Whether its power sensor reads it alone: no other appliance on it may draw now."""
        return self._read_kw(appliance.power_entity) is None or not any(
            a.id != appliance.id
            and a.power_entity == appliance.power_entity
            and not self.is_shed(a.id)
            and self._draws(a)[0]
            for a in self.appliances.values()
        )

    async def async_power_step(self) -> None:
        """Shed or bring back one step by the power drawn now."""
        if not self.power.enabled or not self.power.power_entity:
            return
        now = dt_util.now()
        async with self._lock:
            power_kw = self._read_kw(self.power.power_entity)
            soft, hard = self.limits()
            candidates = []
            freed: dict[str, float | None] = {}
            for appliance in sorted(self.appliances.values(), key=lambda a: (a.priority, a.name)):
                if (
                    not appliance.enabled
                    or appliance.behaviour is Behaviour.ALERT
                    or self._state(appliance.id).shed
                ):
                    continue
                draws, kw = self._draws(appliance)
                if draws:
                    # On a shared meter, what shedding this one frees is unknown: the
                    # power is measured again before going on. The whole reading is
                    # kept as the most its return may add.
                    alone = self._meter_told_apart(appliance)
                    candidates.append(Candidate(appliance, kw if alone else None))
                    freed[appliance.id] = kw
            shed = sorted(
                (
                    (state.since or now, PowerShed(appliance_id, state.power_kw))
                    for appliance_id, state in self.states.items()
                    if state.shed and state.reason is ShedReason.POWER
                ),
                key=lambda item: item[0],
            )
            decision = power_step(
                now,
                power_kw,
                soft,
                hard,
                self.power,
                self._timers,
                [p for _, p in shed],
                candidates,
            )
            for appliance_id in decision.shed:
                state = self._state(appliance_id)
                await self._shed(self.appliances[appliance_id], state, None, ShedReason.POWER)
                state.since, state.power_kw = now, freed.get(appliance_id)
            for appliance_id in decision.restore:
                if (appliance := self.appliances.get(appliance_id)) is not None:
                    await self._release(appliance, self._state(appliance_id))
            if decision.shed or decision.restore:
                self._save()
            level = power_level(power_kw, soft, hard)
            moved = (
                level is not self.level
                or (power_kw is None) != (self.power_kw is None)
                or (
                    power_kw is not None
                    and self.power_kw is not None
                    and abs(power_kw - self.power_kw) >= 0.1
                )
            )
            if moved:
                self.level, self.power_kw = level, power_kw
        if decision.shed or decision.restore or moved:
            async_dispatcher_send(self.hass, signal_update(self.entry_id))

    # --- Service calls ----------------------------------------------------

    async def _call(self, appliance: Appliance, service: str, **data: Any) -> None:
        """Drive the appliance; a refusal is said in Repairs until a call goes through."""
        domain, entity_id = appliance.domain, appliance.entity_id
        issue_id = issues.APPLIANCE_FAILED + appliance.id
        try:
            await self.hass.services.async_call(
                domain, service, {"entity_id": entity_id, **data}, blocking=True
            )
        except HomeAssistantError as err:
            _LOGGER.warning(
                "Load shedding: %s.%s on %s failed: %s", domain, service, entity_id, err
            )
            issues.report(
                self.hass,
                issue_id,
                "appliance_failed",
                name=appliance.name,
                target=entity_id,
                service=f"{domain}.{service}",
                error=issues.error_text(err),
            )
            return
        issues.resolve(self.hass, issue_id)

    async def _set_mode(self, appliance: Appliance, mode: str | None) -> None:
        service, field, _ = _MODES[appliance.domain]
        await self._call(appliance, service, **{field: mode})

    async def _notify(self, appliance: Appliance, key: str, until: datetime | None) -> None:
        if not appliance.notify:
            return
        texts = _TEXTS.get(self.hass.config.language.split("-")[0], _TEXTS["en"])
        local = dt_util.as_local(until).strftime("%H:%M") if until else texts["until_power"]
        message = texts[key].format(name=appliance.name, until=local)
        domain, service = appliance.notify.split(".", 1)
        try:
            await self.hass.services.async_call(
                domain, service, {"title": texts["title"], "message": message}, blocking=True
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Load shedding: cannot notify with %s: %s", appliance.notify, err)
            issues.report_service_failed(self.hass, appliance.notify, err)
            return
        issues.resolve_service_failed(self.hass, appliance.notify)

    # --- Storage ----------------------------------------------------------

    def _save(self) -> None:
        self._store.async_delay_save(self._data, 1)

    def _data(self) -> dict[str, Any]:
        return {
            "appliances": [a.to_dict() for a in self.appliances.values()],
            "states": {k: s.to_dict() for k, s in self.states.items() if s.shed},
            "announced": {d.isoformat(): str(c) for d, c in self._announced.items()},
            "power": self.power.to_dict(),
            "sheds": [[a, s.isoformat(), e.isoformat()] for a, s, e in self.sheds],
            "kept": {a: end.isoformat() for a, end in self.kept.items()},
            "early_back": {a: end.isoformat() for a, end in self.early_back.items()},
            "early_done": {a: end.isoformat() for a, end in self.early_done.items()},
        }

    def status(self, appliance_id: str) -> ShedState:
        return self.states.get(appliance_id) or ShedState()

    def watched(self, appliance_id: str) -> bool:
        """An alert-only appliance in its period: nothing is shed, it is watched."""
        appliance = self.appliances.get(appliance_id)
        return (
            appliance is not None
            and appliance.behaviour is Behaviour.ALERT
            and self.status(appliance_id).shed
        )

    def is_shed(self, appliance_id: str) -> bool:
        """Shed for real: an alert-only appliance never is."""
        return self.status(appliance_id).shed and not self.watched(appliance_id)

    def power_shared(self, appliance: Appliance) -> list[str]:
        """The other appliances behind the same power sensor: it can't tell which one draws."""
        if appliance.power_entity is None:
            return []
        return sorted(
            a.name
            for a in self.appliances.values()
            if a.id != appliance.id and a.power_entity == appliance.power_entity
        )

    def as_list(self) -> list[dict[str, Any]]:
        """The appliances with where they stand, for the API and the panel."""
        return [
            {
                **a.to_dict(),
                "status": {
                    **self.status(a.id).to_dict(),
                    "shed": self.is_shed(a.id),
                    "watched": self.watched(a.id),
                    "kept_until": k.isoformat() if (k := self.kept.get(a.id)) else None,
                    "early_back": a.id in self.early_back,
                    "early_done": a.id in self.early_done,
                    "power_shared": self.power_shared(a),
                },
            }
            for a in sorted(self.appliances.values(), key=lambda a: (a.priority, a.name))
        ]


def _unreadable_name(data: Any) -> str:
    name = data.get("name") if isinstance(data, dict) else None
    return str(name) if name else "?"


def _report_unreadable(hass: HomeAssistant, data: Any) -> None:
    """An appliance dropped: kept in Repairs until it is saved again, or the issue ignored."""
    name = _unreadable_name(data)
    issues.report(
        hass,
        issues.UNREADABLE_APPLIANCE + name,
        "unreadable_appliance",
        persistent=True,
        name=name,
    )


def _schedules_of(appliance: Appliance) -> tuple:
    return (
        appliance.schedule_blue,
        appliance.schedule_white,
        appliance.schedule_red,
        appliance.normal_option,
        appliance.enabled,
    )


def _drives_otherwise(old: Appliance, new: Appliance) -> bool:
    """Whether a change of settings changes what a shedding in progress does."""
    return (old.entity_id, old.behaviour, old.reduced_option) != (
        new.entity_id,
        new.behaviour,
        new.reduced_option,
    )


def _missing(state: State | None) -> bool:
    return state is None or state.state in _MISSING


def _on_off(state: State) -> str:
    return "off" if state.state == STATE_OFF else "on"


def _mode(appliance: Appliance, state: State | None) -> str | None:
    if _missing(state):
        return None
    _, _, attribute = _MODES.get(appliance.domain, (None, None, None))
    return state.attributes.get(attribute) if attribute else state.state
