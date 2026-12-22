"""Start the dishwasher at the planned time: its delayed start set when it is prepared.

When the trigger entity turns on (the dishwasher switched on, say), the
appliance's own delayed start is set to the time the plan chose: the solar
peak of a sunny blue day, or a slot in the off-peak hours; the start of the
off-peak hours without a plan. In off-peak hours, nothing: it starts at once.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import math
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import const, issues
from .energy import is_offpeak
from .load_shedding import signal_update
from .planner import Plan, Settings, next_night

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# The appliance's own app may set a delay as it is switched on (Home Connect
# sets the start of the off-peak hours): written after it.
WRITE_AFTER = 3
# Closer than this, not worth a delay.
LEAST = timedelta(minutes=5)
# The units a delayed start comes in, in seconds.
UNITS = {"s": 1, "min": 60, "h": 3600}


@dataclass(frozen=True)
class DishwasherSettings:
    enabled: bool = False
    # Turns on when the dishwasher is prepared: its power switch, say.
    trigger_entity: str | None = None
    # The appliance's delayed start (a number, in s, min or h).
    delay_entity: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "trigger_entity": self.trigger_entity,
            "delay_entity": self.delay_entity,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DishwasherSettings:
        return cls(
            enabled=bool(data.get("enabled")),
            trigger_entity=data.get("trigger_entity") or None,
            delay_entity=data.get("delay_entity") or None,
        )

    def problems(self) -> list[str]:
        if not self.enabled:
            return []
        found = []
        if not self.trigger_entity:
            found.append("no_trigger_entity")
        if not self.delay_entity:
            found.append("no_delay_entity")
        return found


def start_at(now: datetime, planned: datetime | None, settings: Settings) -> datetime | None:
    """When the dishwasher should start; None: at once."""
    if is_offpeak(now, settings):
        return None
    if planned is not None and now < planned <= now + timedelta(days=1):
        target = planned
    else:
        target = next_night(now, settings)[0]
    return target if target - now >= LEAST else None


def delay_value(
    now: datetime, target: datetime, unit: str | None, maximum: float | None
) -> float | None:
    """The delay to write, in the entity's unit, up to its maximum; None: unknown unit."""
    if (seconds := UNITS.get((unit or "s").strip().lower())) is None:
        return None
    # Rounded up: never before the planned time.
    value = math.ceil((target - now).total_seconds() / seconds)
    return min(value, maximum) if maximum is not None else value


class DishwasherStart:
    """Sets the dishwasher's delayed start when it is prepared."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        settings: Settings,
        plan: Callable[[], Plan | None],
    ) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self._settings = settings
        self._plan = plan
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, const.store_key(entry_id, const.STORE_DISHWASHER)
        )
        self.settings = DishwasherSettings()
        # The last delay set: when, and for what start.
        self.last: dict[str, str] | None = None
        self._unsubs: list[Callable[[], None]] = []
        self._pending: Callable[[], None] | None = None

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self.settings = DishwasherSettings.from_dict(stored.get("settings") or {})
        self.last = stored.get("last")

    async def async_start(self) -> None:
        if self.settings.enabled and self.settings.trigger_entity:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, self.settings.trigger_entity, self._on_trigger
                )
            )

    async def async_stop(self) -> None:
        await self._store.async_save(self._data())
        self._cancel()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    async def async_save(self, data: dict[str, Any]) -> DishwasherSettings:
        self.settings = DishwasherSettings.from_dict(data)
        self._save()
        # New entities: the last failure no longer tells.
        issues.resolve(self.hass, issues.DISHWASHER)
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self.async_start()
        async_dispatcher_send(self.hass, signal_update(self.entry_id))
        return self.settings

    def to_dict(self) -> dict[str, Any]:
        return {**self.settings.to_dict(), "last": self.last}

    @callback
    def _on_trigger(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if new is None or new.state != STATE_ON or (old is not None and old.state == STATE_ON):
            return
        self._cancel()
        self._pending = async_call_later(self.hass, WRITE_AFTER, self._write)

    def _cancel(self) -> None:
        if self._pending is not None:
            self._pending()
            self._pending = None

    async def _write(self, _: datetime) -> None:
        self._pending = None
        entity_id = self.settings.delay_entity
        delay = self.hass.states.get(entity_id) if entity_id else None
        if delay is None or delay.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            _LOGGER.warning("The dishwasher's delayed start %s is not available", entity_id)
            self._failed("dishwasher_unavailable", target=entity_id)
            return
        now = dt_util.now()
        plan = self._plan()
        planned = plan.dishwasher.start if plan and plan.dishwasher else None
        if (target := start_at(now, planned, self._settings)) is None:
            return
        value = delay_value(
            now,
            target,
            delay.attributes.get("unit_of_measurement"),
            delay.attributes.get("max"),
        )
        if value is None:
            unit = delay.attributes.get("unit_of_measurement")
            _LOGGER.warning("Unknown unit %s for %s", unit, entity_id)
            self._failed("dishwasher_unit", target=entity_id, unit=unit or "-")
            return
        try:
            await self.hass.services.async_call(
                entity_id.split(".")[0],
                "set_value",
                {"entity_id": entity_id, "value": value},
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Cannot set the dishwasher's delayed start", exc_info=True)
            self._failed("dishwasher_failed", target=entity_id, error=issues.error_text(err))
            return
        issues.resolve(self.hass, issues.DISHWASHER)
        self.last = {"at": now.isoformat(), "start": target.isoformat()}
        self._save()
        async_dispatcher_send(self.hass, signal_update(self.entry_id))

    def _failed(self, translation_key: str, **placeholders: Any) -> None:
        """The delay not set: the dishwasher starts at once, said in Repairs."""
        issues.report(self.hass, issues.DISHWASHER, translation_key, **placeholders)

    def _save(self) -> None:
        self._store.async_delay_save(self._data, 1)

    def _data(self) -> dict[str, Any]:
        return {"settings": self.settings.to_dict(), "last": self.last}
