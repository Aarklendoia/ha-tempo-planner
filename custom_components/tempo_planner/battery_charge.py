"""Drive the home battery's grid charge: the plan's slot, up to its target.

Any battery: an entity that homeassistant.turn_on and turn_off drive allows
the grid charge (an EcoFlow charging window, an input_boolean an automation
follows…), and an optional number sets its power, in W or kW. The charge is
switched on in the plan's slot, at its power, and off at its end or as soon as
the battery reaches its target; not again that night, so that a level read
around the target does not switch it on and off.

The battery's level unknown for a while (EcoFlow's cloud drops out for half a
minute now and then) is not the target reached: the last plan that knew it is
followed, this night, until the level is back.

While the charge is on, the power follows the plan only by a minimum gap: the
plan's power, recomputed as each point of charge goes in, would otherwise be
written back and forth between two neighbouring steps all night, each write a
command the device may fail to acknowledge.

A device may not follow (EcoFlow's AI mode refuses the charging windows, its
cloud drops a command now and then): the command is sent again each minute,
and after a few tries a Repairs issue says so.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
import logging
import math
from typing import Any

from homeassistant.const import (
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import issues
from .planner import Plan, Reason, Settings, next_night

_LOGGER = logging.getLogger(__name__)

# How often the device is compared with the plan, and a refused command sent again.
CHECK_EVERY = timedelta(minutes=1)
# Commands sent for one change before Repairs says it.
TRIES = 4
# A command is not sent again before this: the device may take a while to
# report it (EcoFlow's cloud shows a new power 20 to 60 s later).
SWITCH_AGAIN = timedelta(seconds=45)
POWER_AGAIN = timedelta(minutes=2)
# While the charge is on, a smaller change of power is not written.
POWER_GAP_KW = 0.2
# The power entity's units, in kW.
UNITS = {"w": 0.001, "kw": 1.0}


def wanted(now: datetime, plan: Plan | None, reached: datetime | None) -> bool:
    """Whether the grid charge should be on: in the plan's slot, target not reached tonight."""
    if plan is None or plan.battery is None:
        return False
    if reached is not None and reached == plan.night_start:
        return False
    return plan.battery.start <= now < plan.battery.end


def _unit(attributes: Mapping[str, Any]) -> str:
    return str(attributes.get("unit_of_measurement") or "").strip().lower()


def power_value(power_kw: float, attributes: dict[str, Any]) -> float | None:
    """The power to write in the entity's unit and step, within its range; None: unknown unit."""
    if (factor := UNITS.get(_unit(attributes))) is None:
        return None
    value = power_kw / factor
    step = float(attributes.get("step") or 0)
    if step > 0:
        # Rounded up: the battery reaches its target before the end.
        value = math.ceil(round(value / step, 6)) * step
    if (low := attributes.get("min")) is not None:
        value = max(value, float(low))
    if (high := attributes.get("max")) is not None:
        value = min(value, float(high))
    value = round(value, 3)
    return int(value) if value.is_integer() else value


class BatteryCharge:
    """Switches the battery's grid charge as the plan says."""

    def __init__(
        self,
        hass: HomeAssistant,
        settings: Settings,
        charge_entity: str | None,
        power_entity: str | None,
        plan: Callable[[], Plan | None],
    ) -> None:
        self.hass = hass
        self._settings = settings
        self.charge_entity = charge_entity
        self.power_entity = power_entity if charge_entity else None
        self._plan = plan
        # The last plan that knew the battery's level.
        self._known: Plan | None = None
        # The start of the night the battery reached its target.
        self._reached: datetime | None = None
        # Whether the planner switched the charge on, this night.
        self._on: bool = False
        # Commands sent for the state wanted now, and that state.
        self._tries = 0
        self._for: bool | None = None
        self._sent: datetime | None = None
        # The last power written, and when.
        self._power: tuple[float, datetime] | None = None
        # The minute's check and the plan's change may come together.
        self._lock = asyncio.Lock()
        self._unsub: Callable[[], None] | None = None

    @property
    def enabled(self) -> bool:
        return self.charge_entity is not None

    def async_start(self) -> None:
        if not self.enabled:
            issues.resolve(self.hass, issues.BATTERY_CHARGE)
            return
        self._unsub = async_track_time_interval(self.hass, self._tick, CHECK_EVERY)

    def async_stop(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    async def async_release(self) -> None:
        """The entry disabled or removed: stopped, and the grid charge switched off.

        The planner owns the entity: outside its slot it switches it off anyway.
        Left on, it would charge from the grid with nothing to stop it.
        """
        self.async_stop()
        if not self.enabled:
            return
        async with self._lock:
            state = self.hass.states.get(self.charge_entity)
            if state is None or state.state != STATE_ON:
                return
            try:
                await self.hass.services.async_call(
                    "homeassistant",
                    SERVICE_TURN_OFF,
                    {"entity_id": self.charge_entity},
                    blocking=True,
                )
            except HomeAssistantError:
                _LOGGER.warning(
                    "Cannot switch off the battery's grid charge %s",
                    self.charge_entity,
                    exc_info=True,
                )

    def to_dict(self) -> dict[str, Any]:
        """For the panel: what is driven, and whether it charges now."""
        now = dt_util.now()
        plan = self._followed(now, self._plan())
        on = self.enabled and wanted(now, plan, self._reached)
        return {
            "entity": self.charge_entity,
            "power_entity": self.power_entity,
            "charging": on,
            "power_kw": plan.battery.power_kw if on and plan and plan.battery else None,
        }

    @callback
    def async_plan_changed(self) -> None:
        """The plan changed (the battery's level, say): compare at once."""
        if self.enabled:
            self.hass.async_create_task(self.async_check())

    async def _tick(self, _: datetime) -> None:
        await self.async_check()

    async def async_check(self) -> None:
        if not self.enabled:
            return
        async with self._lock:
            await self._async_check()

    async def _async_check(self) -> None:
        now = dt_util.now()
        plan = self._followed(now, self._plan())
        self._note_target(now, plan)
        on = wanted(now, plan, self._reached)
        state = self.hass.states.get(self.charge_entity)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            # Gone, or the device offline: the settings check and the next minute tell.
            return
        if (
            on
            and plan is not None
            and plan.battery is not None
            and not await self._set_power(now, plan.battery.power_kw)
        ):
            return
        if on != self._for:
            self._for, self._tries, self._sent = on, 0, None
        self._on = on
        if (state.state == STATE_ON) == on and state.state in (STATE_ON, STATE_OFF):
            # Followed, the power set: whatever went wrong before no longer tells.
            issues.resolve(self.hass, issues.BATTERY_CHARGE)
            self._tries = 0
            return
        if self._sent is not None and now - self._sent < SWITCH_AGAIN:
            return
        if self._tries >= TRIES:
            # Said already; tried again each minute, in case the device comes round.
            issues.report(
                self.hass,
                issues.BATTERY_CHARGE,
                "battery_charge_refused",
                target=self.charge_entity,
                state="on" if on else "off",
            )
        self._tries += 1
        self._sent = now
        try:
            await self.hass.services.async_call(
                "homeassistant",
                SERVICE_TURN_ON if on else SERVICE_TURN_OFF,
                {"entity_id": self.charge_entity},
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Cannot switch the battery's grid charge", exc_info=True)
            if self._tries >= TRIES:
                issues.report(
                    self.hass,
                    issues.BATTERY_CHARGE,
                    "battery_charge_failed",
                    target=self.charge_entity,
                    error=issues.error_text(err),
                )

    def _followed(self, now: datetime, plan: Plan | None) -> Plan | None:
        """The plan to follow: while the level is unknown, the last one that knew it, tonight."""
        if plan is not None and Reason.BATTERY_UNKNOWN_SOC not in plan.reasons:
            self._known = plan
            return plan
        known = self._known
        if known is not None and known.night_start <= now < known.night_end:
            return known
        return plan

    def _note_target(self, now: datetime, plan: Plan | None) -> None:
        """Switched on this night and no charge left: the target is reached."""
        night_start, night_end = next_night(now, self._settings)
        if not night_start <= now < night_end:
            self._on = False
            return
        # Only a plan that knows the level says so: an unknown one is no target reached.
        if (
            self._on
            and plan is not None
            and plan.battery is None
            and Reason.BATTERY_UNKNOWN_SOC not in plan.reasons
        ):
            self._reached = night_start

    async def _set_power(self, now: datetime, power_kw: float) -> bool:
        """Write the power if it changed; False when it cannot be."""
        if self.power_entity is None:
            return True
        state = self.hass.states.get(self.power_entity)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return True
        value = power_value(power_kw, dict(state.attributes))
        if value is None:
            unit = state.attributes.get("unit_of_measurement")
            issues.report(
                self.hass,
                issues.BATTERY_CHARGE,
                "battery_charge_unit",
                target=self.power_entity,
                unit=unit or "-",
            )
            return False
        try:
            current = float(state.state)
        except ValueError:
            current = None
        if current is not None:
            if math.isclose(current, value, abs_tol=1e-6):
                return True
            gap_kw = abs(current - value) * UNITS[_unit(state.attributes)]
            if self._on and gap_kw < POWER_GAP_KW - 1e-6:
                # Charging already, close enough: the plan corrects itself.
                return True
        if (
            self._power is not None
            and self._power[0] == value
            and now - self._power[1] < POWER_AGAIN
        ):
            # Sent already, not shown yet.
            return True
        self._power = (value, now)
        try:
            await self.hass.services.async_call(
                self.power_entity.split(".")[0],
                "set_value",
                {"entity_id": self.power_entity, "value": value},
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Cannot set the battery's grid charging power", exc_info=True)
            issues.report(
                self.hass,
                issues.BATTERY_CHARGE,
                "battery_charge_failed",
                target=self.power_entity,
                error=issues.error_text(err),
            )
            return False
        return True
