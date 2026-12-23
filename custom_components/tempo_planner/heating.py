"""The house learnt every night, and the heating preheated before a shed day.

Learning: each night, the 5-minute statistics of the days not read yet (the
recorder keeps them ten days) are read into samples (see house_model.py): the
indoor temperature, the mean of the rooms chosen; the outdoor one; the
heating's power, its appliance's own sensor; the house's power, less every
appliance with a sensor. The model they make feeds the early return on the
battery, and the preheat.

Preheat: the night before a day the heating is shed (its appliance's colours,
red without one), the climates chosen are raised to the target, late enough to
reach it at the end of the off-peak hours and not before the time set (after
the hot water tank's heating, say); their setpoints are put back then. The
target keeps the house above its floor until the end of the peak hours, as it
cools, up to the highest setpoint allowed. In observation, it only says when it
would have started.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import logging
import math
from typing import Any

from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import const
from .house_model import (
    HouseModel,
    Learned,
    Samples,
    cooling_samples,
    evening_sample,
    less,
    mean_series,
    model_of,
    night_time,
    preheat_start,
    preheat_target,
    relaunch_samples,
)
from .load_shedding import LoadShedder, signal_update
from .planner import Color, Settings, next_night
from .shedding import Appliance

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# The recorder keeps its 5-minute statistics ten days, by default.
LOOKBACK_DAYS = 9
# Days remembered as read.
PROCESSED_KEPT = 30
# Read each night, once the day before is complete.
LEARN_AT = time(0, 15)
TICK = timedelta(minutes=1)


def _time(value: Any) -> str | None:
    if not value:
        return None
    return str(value)[:5]


@dataclass(frozen=True)
class HeatingSettings:
    # Learn the house.
    enabled: bool = False
    # Temperature sensors of the rooms: their mean is the indoor temperature.
    indoor_entities: tuple[str, ...] = ()
    outdoor_entity: str | None = None
    # The heating among the appliances: its power sensor, its colours.
    appliance_id: str | None = None
    # Never below this while shed (the heating's reduced setpoint): a fixed guard.
    floor_c: float = 19.0
    preheat_enabled: bool = False
    # Off: only says when it would have started.
    preheat_act: bool = False
    preheat_entities: tuple[str, ...] = ()
    # The highest setpoint the preheat may set: a fixed guard.
    preheat_max_c: float = 22.0
    # Not before this time ("HH:MM"): after the hot water tank's heating, say.
    preheat_not_before: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "indoor_entities": list(self.indoor_entities),
            "outdoor_entity": self.outdoor_entity,
            "appliance_id": self.appliance_id,
            "floor_c": self.floor_c,
            "preheat_enabled": self.preheat_enabled,
            "preheat_act": self.preheat_act,
            "preheat_entities": list(self.preheat_entities),
            "preheat_max_c": self.preheat_max_c,
            "preheat_not_before": self.preheat_not_before,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> HeatingSettings:
        default = cls()
        return cls(
            enabled=bool(data.get("enabled", default.enabled)),
            indoor_entities=tuple(data.get("indoor_entities") or ()),
            outdoor_entity=data.get("outdoor_entity") or None,
            appliance_id=data.get("appliance_id") or None,
            floor_c=float(data.get("floor_c", default.floor_c)),
            preheat_enabled=bool(data.get("preheat_enabled", default.preheat_enabled)),
            preheat_act=bool(data.get("preheat_act", default.preheat_act)),
            preheat_entities=tuple(data.get("preheat_entities") or ()),
            preheat_max_c=float(data.get("preheat_max_c", default.preheat_max_c)),
            preheat_not_before=_time(data.get("preheat_not_before")),
        )

    def problems(self) -> list[str]:
        found = []
        if self.enabled and not self.indoor_entities:
            found.append("no_indoor")
        if self.preheat_enabled and not self.preheat_entities:
            found.append("no_preheat_climate")
        if self.preheat_enabled and not self.indoor_entities:
            found.append("no_indoor")
        if self.preheat_max_c <= self.floor_c:
            found.append("preheat_max_below_floor")
        return sorted(set(found))

    @property
    def learnt_from(self) -> tuple:
        """What the samples depend on: changed, they are learnt again."""
        return (self.indoor_entities, self.outdoor_entity, self.appliance_id)


def _missing(state: State | None) -> bool:
    return state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)


class Heating:
    """Learns the house, and preheats it before a shed day."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        settings: Settings,
        shedder: LoadShedder,
        forecast: Callable[[date], float | None] = lambda _: None,
    ) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self._settings = settings
        self._shedder = shedder
        self._forecast = forecast
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, const.store_key(entry_id, const.STORE_HEATING)
        )
        self.settings = HeatingSettings()
        self.samples = Samples()
        self.model = HouseModel()
        # The days read already.
        self.processed: set[date] = set()
        # The heating's power sensor the samples were read with.
        self.learnt_power: str | None = None
        # Tonight's preheat: its day, target, start, and the setpoints to put back.
        self.preheat: dict[str, Any] = {}
        self._unsubs: list[Callable[[], None]] = []
        self._learning = False

    # --- Life cycle -------------------------------------------------------

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        try:
            self.settings = HeatingSettings.from_dict(stored.get("settings") or {})
        except (TypeError, ValueError):
            _LOGGER.warning("Ignoring stored heating settings that cannot be read")
        self.samples = Samples.from_dict(stored.get("samples") or {})
        self.model = model_of(self.samples)
        for day in stored.get("processed") or []:
            try:
                self.processed.add(date.fromisoformat(day))
            except ValueError:
                continue
        self.preheat = stored.get("preheat") or {}
        self.learnt_power = stored.get("power_entity")

    async def async_start(self) -> None:
        self._shedder.learned = self.learned
        self._unsubs.append(
            async_track_time_change(
                self.hass,
                self._on_learn_time,
                hour=LEARN_AT.hour,
                minute=LEARN_AT.minute,
                second=0,
            )
        )
        self._unsubs.append(async_track_time_interval(self.hass, self._on_tick, TICK))
        end = self._settings.offpeak_end
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._on_tick, hour=end.hour, minute=end.minute, second=end.second
            )
        )
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._shedder.learned = lambda: None
        await self._store.async_save(self._data())

    async def async_save(self, data: Mapping[str, Any]) -> HeatingSettings:
        new = HeatingSettings.from_dict(data)
        if new.learnt_from != self.settings.learnt_from:
            # Other sensors: what was learnt from the old ones no longer holds.
            self.samples = Samples()
            self.model = HouseModel()
            self.processed = set()
        self.settings = new
        if not new.preheat_enabled and not self.preheat.get("saved"):
            self.preheat = {}
        self._save()
        self.hass.async_create_background_task(
            self.async_learn(), f"{const.DOMAIN} learn the house"
        )
        async_dispatcher_send(self.hass, signal_update(self.entry_id))
        return self.settings

    @callback
    def _on_started(self, _: HomeAssistant) -> None:
        self.hass.async_create_background_task(
            self.async_learn(), f"{const.DOMAIN} learn the house"
        )

    @callback
    def _on_learn_time(self, _: datetime) -> None:
        self.hass.async_create_background_task(
            self.async_learn(), f"{const.DOMAIN} learn the house"
        )

    @callback
    def _on_tick(self, _: datetime) -> None:
        self.hass.async_create_task(self.async_preheat_step())

    # --- What the shedder reads ------------------------------------------

    @property
    def appliance(self) -> Appliance | None:
        if self.settings.appliance_id is None:
            return None
        return self._shedder.appliances.get(self.settings.appliance_id)

    def learned(self) -> Learned | None:
        """The model, for the early return; None while learning is off."""
        if not self.settings.enabled:
            return None
        return Learned(self.model, self.settings.appliance_id, self._outdoor_now())

    def _number(self, entity_id: str | None) -> float | None:
        state = self.hass.states.get(entity_id) if entity_id else None
        if _missing(state):
            return None
        try:
            return float(state.state)
        except ValueError:
            return None

    def _outdoor_now(self) -> float | None:
        return self._number(self.settings.outdoor_entity)

    def _indoor_now(self) -> float | None:
        values = [v for e in self.settings.indoor_entities if (v := self._number(e)) is not None]
        if not values or len(values) < math.ceil(len(self.settings.indoor_entities) / 2):
            return None
        return sum(values) / len(values)

    # --- Learning ---------------------------------------------------------

    def _power_entities(self) -> tuple[str | None, list[str]]:
        """The heating's power sensor, and every appliance's."""
        heating = self.appliance
        parts = sorted(
            {a.power_entity for a in self._shedder.appliances.values() if a.power_entity}
        )
        return (heating.power_entity if heating else None), parts

    async def async_learn(self, now: datetime | None = None) -> None:
        """Read the days not read yet into samples."""
        settings = self.settings
        if not settings.enabled or not settings.indoor_entities or self._learning:
            return
        now = now or dt_util.now()
        today = now.date()
        heat_entity, parts = self._power_entities()
        if heat_entity != self.learnt_power:
            # The heating's power sensor is set on its appliance, not here: another
            # one, or a first one, and the days read without it are read again.
            self.samples = Samples()
            self.model = HouseModel()
            self.processed = set()
            self.learnt_power = heat_entity
        days = [
            day
            for offset in range(LOOKBACK_DAYS, 0, -1)
            if (day := today - timedelta(days=offset)) not in self.processed
        ]
        if not days:
            return
        self._learning = True
        try:
            house_entity = self._shedder.power.house_entity
            wanted = {
                *settings.indoor_entities,
                *([settings.outdoor_entity] if settings.outdoor_entity else []),
                *([heat_entity] if heat_entity else []),
                *([house_entity] if house_entity else []),
                *parts,
            }
            start = datetime.combine(days[0], time(0), now.tzinfo)
            end = datetime.combine(today, time(0), now.tzinfo)
            series = await self._async_series(sorted(wanted), start, end)
        finally:
            self._learning = False
        if self.settings is not settings:
            # Saved again meanwhile: the next reading is for the new sensors.
            return

        least = math.ceil(len(settings.indoor_entities) / 2)
        indoor = mean_series([series.get(e, {}) for e in settings.indoor_entities], least)
        outdoor = series.get(settings.outdoor_entity, {}) if settings.outdoor_entity else {}
        heat = series.get(heat_entity, {}) if heat_entity else {}
        base = (
            less(series.get(house_entity, {}), [series.get(p, {}) for p in parts])
            if house_entity
            else {}
        )
        heating = self.appliance
        idle_kw = (heating.running_above if heating else 50.0) / 1000
        first = self._shedder.power.early_start.hour
        last = self._settings.offpeak_start.hour
        cooling, relaunch, evenings = [], [], []
        for day in days:

            def of(values: Mapping[datetime, float], day: date = day) -> dict[datetime, float]:
                return {at: v for at, v in values.items() if at.date() == day}

            day_in, day_out, day_heat = of(indoor), of(outdoor), of(heat)
            if heat:
                cooling += cooling_samples(day_in, day_out, day_heat, idle_kw)
                relaunch += relaunch_samples(day_in, day_out, day_heat, idle_kw)
            if base and (evening := evening_sample(day, of(base), first, last)) is not None:
                evenings.append(evening)
            self.processed.add(day)
        self.processed = set(sorted(self.processed)[-PROCESSED_KEPT:])
        self.samples.add(cooling, relaunch, evenings)
        self.model = model_of(self.samples)
        _LOGGER.debug(
            "Learnt from %s to %s: %d cooling, %d relaunch, %d evening samples",
            days[0],
            days[-1],
            len(cooling),
            len(relaunch),
            len(evenings),
        )
        self._save()
        async_dispatcher_send(self.hass, signal_update(self.entry_id))

    async def _async_series(
        self, entity_ids: list[str], start: datetime, end: datetime
    ) -> dict[str, dict[datetime, float]]:
        """The 5-minute means of each sensor, in kW and °C, by the start of their 5 minutes."""
        if not entity_ids or "recorder" not in self.hass.config.components:
            return {}

        # Imported here: the recorder is only an after-dependency.
        from homeassistant.components.recorder import get_instance, statistics

        try:
            found = await get_instance(self.hass).async_add_executor_job(
                statistics.statistics_during_period,
                self.hass,
                dt_util.as_utc(start),
                dt_util.as_utc(end),
                set(entity_ids),
                "5minute",
                {"power": "kW", "temperature": "°C"},
                {"mean"},
            )
        except Exception:  # noqa: BLE001 - nothing learnt tonight, the next night will do
            _LOGGER.exception("Cannot read the statistics of %s", entity_ids)
            return {}
        return {
            entity_id: {
                dt_util.as_local(dt_util.utc_from_timestamp(row["start"])): row["mean"]
                for row in rows
                if row.get("mean") is not None
            }
            for entity_id, rows in found.items()
        }

    # --- Preheat ----------------------------------------------------------

    def _shed_colors(self) -> frozenset[Color]:
        heating = self.appliance
        return heating.colors if heating else frozenset({Color.RED})

    def _peak_hours(self) -> float:
        start = datetime.combine(date(2000, 1, 1), self._settings.offpeak_end)
        end = datetime.combine(date(2000, 1, 1), self._settings.offpeak_start)
        return (end - start).total_seconds() / 3600

    def _setpoint(self, entity_id: str) -> float | None:
        state = self.hass.states.get(entity_id)
        if _missing(state) or state.state == STATE_OFF:
            return None
        value = state.attributes.get("temperature")
        try:
            return None if value is None else float(value)
        except (TypeError, ValueError):
            return None

    async def async_preheat_step(self, now: datetime | None = None) -> None:
        """Start the preheat when it is time, and put the setpoints back at its end."""
        now = now or dt_util.now()
        if self.preheat.get("saved") is not None and self._preheat_over(now):
            await self._restore(now)
        settings = self.settings
        if not settings.preheat_enabled or not settings.preheat_entities:
            return
        night_start, night_end = next_night(now, self._settings)
        if not night_start <= now < night_end:
            return
        day = night_end.date()
        if self.preheat.get("date") != day.isoformat():
            if self.preheat.get("saved"):
                return
            self.preheat = {"date": day.isoformat()}
        if self.preheat.get("started"):
            return
        color = self._shedder.next_color()
        changed = self.preheat.get("color") != str(color)
        self.preheat["color"] = str(color)
        if color not in self._shed_colors():
            self.preheat.update(needed=False, target=None, start=None, reason="color")
            if changed:
                self._updated()
            return

        setpoints = [v for e in settings.preheat_entities if (v := self._setpoint(e)) is not None]
        if not setpoints:
            if self.preheat.get("reason") != "setpoint":
                self.preheat.update(needed=False, target=None, start=None, reason="setpoint")
                self._updated()
            return
        outdoor = self._forecast(day)
        if outdoor is None:
            outdoor = self._outdoor_now()
        model = self.model
        target = preheat_target(
            model.cooling_k.usable,
            max(setpoints),
            settings.floor_c,
            settings.preheat_max_c,
            outdoor,
            self._peak_hours(),
        )
        indoor = self._indoor_now()
        not_before = (
            night_time(time.fromisoformat(settings.preheat_not_before), night_start, night_end)
            if settings.preheat_not_before
            else None
        )
        start = (
            preheat_start(night_end, indoor, target, model.rate.usable, not_before)
            if target is not None
            else None
        )
        before = (self.preheat.get("target"), self.preheat.get("start"))
        self.preheat.update(
            needed=target is not None,
            target=target,
            start=start.isoformat() if start else None,
            outdoor=None if outdoor is None else round(outdoor, 1),
            indoor=None if indoor is None else round(indoor, 2),
            observing=not settings.preheat_act,
            learnt={"k": model.cooling_k.usable is not None, "rate": model.rate.usable is not None},
            floor=settings.floor_c,
            reason=None if target is not None else "mild",
        )
        if start is None or now < start:
            if before != (self.preheat["target"], self.preheat["start"]):
                self._updated()
            return
        self.preheat["started"] = now.isoformat()
        if settings.preheat_act:
            self.preheat["saved"] = await self._raise(target)
            self.preheat["set_to"] = target
            _LOGGER.info("Preheat to %s °C until %s", target, night_end)
        self._updated()

    async def _raise(self, target: float) -> dict[str, float]:
        """Raise each climate to the target; their setpoints before, to put back."""
        saved: dict[str, float] = {}
        for entity_id in self.settings.preheat_entities:
            current = self._setpoint(entity_id)
            if current is None or current >= target:
                continue
            state = self.hass.states.get(entity_id)
            ceiling = state.attributes.get("max_temp") if state else None
            value = min(target, float(ceiling)) if ceiling is not None else target
            if await self._set(entity_id, value):
                saved[entity_id] = current
        return saved

    def _preheat_over(self, now: datetime) -> bool:
        try:
            day = date.fromisoformat(self.preheat.get("date") or "")
        except ValueError:
            return True
        return now >= datetime.combine(day, self._settings.offpeak_end, now.tzinfo)

    async def _restore(self, now: datetime) -> None:
        """The setpoints back as they were, where the preheat's is still set."""
        saved: dict[str, float] = self.preheat.get("saved") or {}
        set_to = self.preheat.get("set_to")
        for entity_id, value in saved.items():
            state = self.hass.states.get(entity_id)
            current = None if _missing(state) else state.attributes.get("temperature")
            # Changed by hand since: left as it is.
            if current is not None and set_to is not None and float(current) != float(set_to):
                continue
            await self._set(entity_id, value)
        self.preheat["saved"] = None
        self.preheat["restored"] = now.isoformat()
        self._updated()

    async def _set(self, entity_id: str, value: float) -> bool:
        try:
            await self.hass.services.async_call(
                "climate",
                "set_temperature",
                {"entity_id": entity_id, "temperature": value},
                blocking=True,
            )
        except HomeAssistantError:
            _LOGGER.warning("Cannot set %s to %s °C", entity_id, value, exc_info=True)
            return False
        return True

    # --- Store and panel --------------------------------------------------

    def _updated(self) -> None:
        self._save()
        async_dispatcher_send(self.hass, signal_update(self.entry_id))

    def _save(self) -> None:
        self._store.async_delay_save(self._data, 1)

    def _data(self) -> dict[str, Any]:
        return {
            "settings": self.settings.to_dict(),
            "samples": self.samples.to_dict(),
            "processed": [d.isoformat() for d in sorted(self.processed)],
            "preheat": self.preheat,
            "power_entity": self.learnt_power,
        }

    def to_dict(self) -> dict[str, Any]:
        last = max(self.processed) if self.processed else None
        return {
            **self.settings.to_dict(),
            "model": self.model.to_dict(),
            "days": len(self.processed),
            "last_day": last.isoformat() if last else None,
            "draw_now": self.model.draw_at(self._outdoor_now()),
            "preheat_status": self.preheat,
        }
