"""The power chart: the recorder's history read into series for the panel."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import const
from .chart import bucket_means, merge_means, on_intervals, value_before
from .coordinator import TempoPlannerCoordinator
from .planner import tempo_day
from .shedding import Behaviour, to_kw

_LOGGER = logging.getLogger(__name__)

STEP = timedelta(minutes=5)


async def async_power_history(
    hass: HomeAssistant, coordinator: TempoPlannerCoordinator, hours: int
) -> dict[str, Any]:
    """The last hours of grid power, limits, appliance power and shedding."""
    shedder = coordinator.shedder
    settings = coordinator.settings
    end = dt_util.now()
    # Buckets on round 5 minutes, the last one in progress.
    end_bucket = end.replace(second=0, microsecond=0)
    end_bucket += timedelta(minutes=5 - end_bucket.minute % 5)
    start = end_bucket - timedelta(hours=hours)
    count = int((end_bucket - start) // STEP)

    registry = er.async_get(hass)
    appliances = sorted(shedder.appliances.values(), key=lambda a: (a.priority, a.name))
    shed_entities = {
        a.id: registry.async_get_entity_id(
            "binary_sensor", const.DOMAIN, f"{shedder.entry_id}_{a.id}_shed"
        )
        for a in appliances
    }
    # The chart's own grid sensor, else the one the shedding reads.
    grid = shedder.power.chart_entity or shedder.power.power_entity
    house = shedder.power.house_entity
    # The Energy dashboard's devices with a power sensor, other than the appliances.
    known = {a.power_entity for a in appliances} | {grid, house}
    devices = [d for d in await _async_devices(hass) if d["power_entity"] not in known]
    powers = sorted(e for e in known | {d["power_entity"] for d in devices} if e)
    # The recorder's 5-minute means, then the raw states where they stop: the
    # minutes not compiled yet, or a sensor without statistics.
    means = await _async_means(hass, powers, start, end)
    since = min(
        (rows[-1][0] + STEP if (rows := means.get(e)) else start for e in powers),
        default=start,
    )
    states = await _async_states(hass, powers, max(start, min(since, end)), end, attributes=False)
    sheds = await _async_states(
        hass, [e for e in shed_entities.values() if e], start, end, attributes=True
    )

    def series(entity_id: str | None) -> list[float | None] | None:
        if not entity_id:
            return None
        current = hass.states.get(entity_id)
        unit = current.attributes.get("unit_of_measurement") if current else None
        samples = [
            (state.last_changed, None if _missing(state) else to_kw(state.state, unit))
            for state in states.get(entity_id, [])
        ]
        rows = [(at, to_kw(str(mean), unit)) for at, mean in means.get(entity_id, [])]
        return merge_means(bucket_means(samples, start, end, STEP)[:count], rows, start, STEP)

    soft = []
    # The colour and the period of each bucket, shown behind the curves.
    colors = []
    periods = []
    for index in range(count):
        at = dt_util.as_local(start + STEP * index)
        day = tempo_day(at, settings)
        color = shedder.color() if day == tempo_day(end, settings) else coordinator.color_of(day)
        offpeak = not (settings.offpeak_end <= at.time() < settings.offpeak_start)
        soft.append(shedder.power.soft_for(color, offpeak))
        colors.append(str(color))
        periods.append(offpeak)

    slots = {appliance_id: index for index, appliance_id in enumerate(shedder.appliances)}
    spells: dict[str, list[tuple[datetime, datetime, Any]]] = {}
    # Shed in the same bucket on a shared meter: they split what it read before.
    together: dict[tuple[str | None, int], set[str]] = {}
    for appliance in appliances:
        samples = [
            (state.last_changed, state.state == STATE_ON, state.attributes.get("reason"))
            for state in sheds.get(shed_entities[appliance.id] or "", [])
            if not _missing(state)
        ]
        if appliance.behaviour is Behaviour.ALERT:
            # Watched, never shed: it avoided nothing.
            samples = []
        spells[appliance.id] = list(on_intervals(samples, start, end))
        for begin, _, _ in spells[appliance.id]:
            key = (appliance.power_entity, (begin - start) // STEP)
            together.setdefault(key, set()).add(appliance.id)

    result = []
    drawn: set[str] = set()
    for appliance in appliances:
        meter = appliance.power_entity
        power = series(meter)
        shed = []
        for begin, finish, reason in spells[appliance.id]:
            avoided = value_before(power, start, begin, STEP) if power else None
            if avoided is None:
                avoided = appliance.power_kw
            else:
                avoided /= len(together[meter, (begin - start) // STEP])
            shed.append(
                {
                    "start": dt_util.as_local(begin).isoformat(),
                    "end": dt_util.as_local(finish).isoformat(),
                    "reason": reason,
                    "avoided_kw": avoided,
                }
            )
        # A shared meter is drawn once, under the names of all its appliances.
        sharing = [a.name for a in appliances if meter and a.power_entity == meter]
        if meter in drawn:
            power = None
        elif meter:
            drawn.add(meter)
        result.append(
            {
                "id": appliance.id,
                "name": appliance.name,
                # Its colour follows the appliance (the order it was added), not its priority.
                "slot": slots[appliance.id],
                "power": power,
                "power_name": " + ".join(sharing) or appliance.name,
                "shed": shed,
            }
        )

    return {
        "start": start.isoformat(),
        "step": int(STEP.total_seconds()),
        "count": count,
        "now": end.isoformat(),
        "grid": series(grid),
        "house": series(house),
        "soft": soft,
        "colors": colors,
        "offpeak": periods,
        "hard": shedder.power.hard_limit_kw,
        "appliances": result,
        # Drawn as lines, to spot what draws power and is not shed.
        "devices": [
            {**device, "power": power}
            for device in devices
            if (power := series(device["power_entity"])) and any(v is not None for v in power)
        ],
    }


async def _async_devices(hass: HomeAssistant) -> list[dict[str, str]]:
    """The Energy dashboard's devices that have a power sensor."""
    if "energy" not in hass.config.components:
        return []
    try:
        from homeassistant.components.energy.data import async_get_manager

        manager = await async_get_manager(hass)
    except Exception:  # noqa: BLE001 - a chart without them is still a chart
        _LOGGER.debug("Cannot read the Energy dashboard's devices", exc_info=True)
        return []
    found: dict[str, dict[str, str]] = {}
    for device in (manager.data or {}).get("device_consumption", []):
        if (power := device.get("stat_rate")) and power not in found:
            name = device.get("name")
            if not name and (state := hass.states.get(power)):
                name = state.name
            found[power] = {"power_entity": power, "name": name or power}
    return list(found.values())


async def _async_means(
    hass: HomeAssistant, entity_ids: list[str], start: datetime, end: datetime
) -> dict[str, list[tuple[datetime, float]]]:
    """The 5-minute means the recorder compiled, by sensor."""
    if not entity_ids or "recorder" not in hass.config.components:
        return {}

    from homeassistant.components.recorder import get_instance, statistics

    try:
        found = await get_instance(hass).async_add_executor_job(
            statistics.statistics_during_period,
            hass,
            dt_util.as_utc(start),
            dt_util.as_utc(end),
            set(entity_ids),
            "5minute",
            None,
            {"mean"},
        )
    except Exception:  # noqa: BLE001 - the raw states will do
        _LOGGER.exception("Cannot read the statistics of %s", entity_ids)
        return {}
    return {
        entity_id: [
            (dt_util.utc_from_timestamp(row["start"]), row["mean"])
            for row in rows
            if row.get("mean") is not None
        ]
        for entity_id, rows in found.items()
        if rows
    }


async def _async_states(
    hass: HomeAssistant,
    entity_ids: list[str],
    start: datetime,
    end: datetime,
    attributes: bool,
) -> dict[str, list[State]]:
    if not entity_ids or "recorder" not in hass.config.components:
        return {}

    # Imported here: the recorder is only an after-dependency.
    from homeassistant.components.recorder import get_instance, history

    try:
        found = await get_instance(hass).async_add_executor_job(
            history.get_significant_states,
            hass,
            start,
            end,
            entity_ids,
            None,
            True,  # include_start_time_state
            False,  # significant_changes_only
            False,  # minimal_response
            not attributes,  # no_attributes
        )
    except Exception:  # noqa: BLE001 - a chart without history is still a chart
        _LOGGER.exception("Cannot read the history of %s", entity_ids)
        return {}
    return {
        entity_id: sorted(states, key=lambda s: s.last_changed)
        for entity_id, states in found.items()
    }


def _missing(state: State) -> bool:
    return state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
