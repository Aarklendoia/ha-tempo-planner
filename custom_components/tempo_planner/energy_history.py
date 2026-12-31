"""The energy tab: the recorder's statistics read into Tempo days, and priced."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
import logging
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import const
from .announcements import DaySummary
from .chart import on_intervals
from .conso import statistic_id
from .coordinator import TempoPlannerCoordinator, entry_config
from .energy import (
    Billed,
    DayEnergy,
    Device,
    DeviceUse,
    Flows,
    HourEnergy,
    add_flows,
    avoided_kw,
    billed_by_day,
    devices_by_day,
    energy_by_day,
    energy_by_hour,
    is_offpeak,
    season_start,
    spread_by_hour,
)
from .planner import DEFAULT_PRICES, Color, Settings, price_key, tempo_day
from .shedding import Behaviour
from .usages import described

_LOGGER = logging.getLogger(__name__)

# Read before the days asked for: what the battery holds then, and its cost.
BATTERY_LEAD = timedelta(days=7)


async def async_energy_history(
    hass: HomeAssistant,
    coordinator: TempoPlannerCoordinator,
    first: date | None = None,
    last: date | None = None,
    hourly: bool = False,
    devices: bool = False,
    calendar: bool = False,
) -> dict[str, Any]:
    """The prices, and the energy of each Tempo day from `first` to `last`.

    By default, the Tempo year so far. With `hourly`, each hour's too; with
    `devices`, what each device of the Energy dashboard used each day. With
    `calendar`, calendar days, from midnight to midnight, instead of Tempo days.
    """
    settings = coordinator.settings
    now = dt_util.now()
    today = tempo_day(now, settings)
    current = now.date() if calendar else today
    season = season_start(today)
    first = first or season
    last = min(last or current, current)
    start, end = _bounds(first - BATTERY_LEAD, last, settings, calendar, now)

    read = coordinator.read_inputs().prices
    prices = {key: read.get(key, DEFAULT_PRICES[key]) for key in const.PRICE_KEYS}
    today_color = coordinator.shedder.color()

    kind, meters = await _async_sources(hass, coordinator)
    rows = await _async_rows(hass, meters, start, end) if meters and start < end else []
    if start < end and (avoided := await _async_avoided(hass, coordinator, start, end)):
        rows = add_flows(
            **{name: [[(at, getattr(f, name)) for at, f in rows]] for name in _FLOWS},
            avoided=[avoided],
        )

    def color_of(day: date) -> Color:
        return today_color if day == today else coordinator.color_of(day)

    hours = [
        hour
        for hour in energy_by_hour(rows, color_of, settings, prices)
        if first <= (hour.start.date() if calendar else hour.day) <= last
    ]
    days = energy_by_day(hours, calendar)
    for day in days:
        # A calendar day with only its early hours so far.
        if day.color is Color.UNKNOWN:
            day.color = color_of(day.day)
    used = (
        await _async_device_uses(hass, settings, prices, days, now, calendar, hours)
        if devices and kind
        else {}
    )
    billed_ids, billed = (
        await _async_billed(hass, coordinator, days, color_of, prices, calendar, now)
        if days
        else (_billed_ids(coordinator), {})
    )
    for day in days:
        day.billed = billed.get(day.day)
    families = await async_device_families(hass, coordinator) if devices and kind else []
    return {
        "source": kind,
        "entities": meters.get("grid", []),
        # The billed meters the days are compared with.
        "billed": billed_ids,
        # What the house has besides the grid: their series are left out otherwise.
        "solar": bool(meters.get("solar")),
        "battery": bool(meters.get("charge") or meters.get("discharge")),
        "car": bool(meters.get("car")),
        "shedding": any(
            a.behaviour is not Behaviour.ALERT for a in coordinator.shedder.appliances.values()
        ),
        "prices": prices,
        "default_prices": [key for key in const.PRICE_KEYS if key not in read],
        "current": price_key(today_color, is_offpeak(now, settings)),
        "today": current.isoformat(),
        "calendar": calendar,
        "season_start": season.isoformat(),
        "first": first.isoformat(),
        "last": last.isoformat(),
        "offpeak_start": settings.offpeak_start.strftime("%H:%M"),
        "offpeak_end": settings.offpeak_end.strftime("%H:%M"),
        "days": [
            {
                **day.to_dict(),
                **({"devices": [u.to_dict() for u in used.get(day.day, [])]} if devices else {}),
            }
            for day in days
        ],
        **({"hours": [hour.to_dict() for hour in hours]} if hourly else {}),
        # Each device's family of uses, in the dashboard's order.
        **({"families": families} if devices else {}),
    }


async def async_day_summary(
    hass: HomeAssistant, coordinator: TempoPlannerCoordinator, day: date
) -> DaySummary | None:
    """What a Tempo day used in its peak hours, by device; None without a meter."""
    data = await async_energy_history(hass, coordinator, day, day, devices=True)
    if not data["source"] or not data["days"]:
        return None
    return DaySummary.from_day(data["days"][0])


async def _async_device_uses(
    hass: HomeAssistant,
    settings: Settings,
    prices: dict[str, float],
    days: list[DayEnergy],
    now: datetime,
    calendar: bool = False,
    hours: list[HourEnergy] | None = None,
) -> dict[date, list[DeviceUse]]:
    """What each device of the Energy dashboard used on each day, split by source."""
    if not days or not (devices := await async_devices(hass)):
        return {}
    start, end = _bounds(days[0].day, days[-1].day, settings, calendar, now)
    rows = await _async_changes(hass, sorted({d.id for d in devices}), start, end)
    return devices_by_day(devices, rows, days, settings, prices, calendar, hours)


def _billed_meters(coordinator: TempoPlannerCoordinator) -> dict[str, str]:
    """The billed meters set, by register, period or total; none unless all of a form are."""
    config = entry_config(coordinator.config_entry)
    for keys in const.BILLED_FORMS:
        found = {key: meter for key in keys if (meter := config.get(const.CONF_BILLED[key]))}
        if len(found) == len(keys):
            return found
    return {}


def _reads_enedis(coordinator: TempoPlannerCoordinator) -> bool:
    """Whether a Conso API token is set."""
    return bool(entry_config(coordinator.config_entry).get(const.CONF_CONSO_TOKEN))


def _enedis_registers(coordinator: TempoPlannerCoordinator) -> dict[str, str]:
    """The registers read from Enedis, with a Conso API token.

    Or once read with one, when billed meters took over: what was imported
    still gives the days before them, without the token.
    """
    if _reads_enedis(coordinator) or _billed_meters(coordinator):
        return {key: statistic_id(key) for key in const.PRICE_KEYS}
    return {}


def _billed_ids(coordinator: TempoPlannerCoordinator, imported: bool = False) -> list[str]:
    """Every meter the days may be compared with.

    Enedis' registers without a token only when `imported` ones cover the days.
    """
    ids = set(_billed_meters(coordinator).values())
    if imported or _reads_enedis(coordinator):
        ids |= set(_enedis_registers(coordinator).values())
    return sorted(ids)


async def _async_billed(
    hass: HomeAssistant,
    coordinator: TempoPlannerCoordinator,
    days: list[DayEnergy],
    color_of: Callable[[date], Color],
    prices: dict[str, float],
    calendar: bool,
    now: datetime,
) -> tuple[list[str], dict[date, Billed]]:
    """The billed meters, and what they counted on each day.

    The meters set, from their first whole day on; before it, the registers
    read from Enedis. The day the meters start in is not whole: it waits for
    Enedis rather than show a difference that is not one.
    """
    settings = coordinator.settings
    chosen = _billed_meters(coordinator)
    enedis = _enedis_registers(coordinator)
    start, end = _bounds(days[0].day, days[-1].day, settings, calendar, now)
    # Read from before the days asked for: a gap of a few hours at their start
    # is not taken for the meters' first reading.
    chosen_rows = await _async_changes(
        hass, sorted(set(chosen.values())), start - BATTERY_LEAD, end
    )
    enedis_rows = await _async_changes(hass, sorted(enedis.values()), start, end)

    def by_day(
        meters: dict[str, str], rows: dict[str, list[tuple[datetime, float]]]
    ) -> dict[date, Billed]:
        return billed_by_day(
            {key: rows.get(meter, []) for key, meter in meters.items()},
            color_of,
            settings,
            prices,
            calendar,
        )

    billed = by_day(enedis, enedis_rows)
    if not calendar:
        # Enedis' registers come by calendar day: a Tempo day is whole once
        # the next calendar day, with the end of its night, is read.
        read_through = max(
            (at.date() for rows in enedis_rows.values() for at, _ in rows), default=None
        )
        billed = {day: b for day, b in billed.items() if read_through and day < read_through}
    if since := min((rows[0][0] for rows in chosen_rows.values() if rows), default=None):
        billed |= {
            day: value
            for day, value in by_day(chosen, chosen_rows).items()
            if _bounds(day, day, settings, calendar, now)[0] >= since
        }
    return _billed_ids(coordinator, imported=any(enedis_rows.values())), billed


def _bounds(
    first: date, last: date, settings: Settings, calendar: bool, now: datetime
) -> tuple[datetime, datetime]:
    """From the start of the first day to the end of the last one, or now."""
    starts = time() if calendar else settings.offpeak_end
    return (
        datetime.combine(first, starts, now.tzinfo),
        min(now, datetime.combine(last + timedelta(days=1), starts, now.tzinfo)),
    )


async def async_device_families(
    hass: HomeAssistant, coordinator: TempoPlannerCoordinator
) -> list[dict[str, Any]]:
    """The Energy dashboard's devices, each with its family of uses."""
    chosen = entry_config(coordinator.config_entry).get(const.CONF_FAMILIES) or {}
    return described(await async_devices(hass), chosen)


async def async_devices(hass: HomeAssistant) -> list[Device]:
    """The Energy dashboard's devices, with their energy meter."""
    if "energy" not in hass.config.components:
        return []
    try:
        from homeassistant.components.energy.data import async_get_manager

        manager = await async_get_manager(hass)
    except Exception:  # noqa: BLE001 - the day without them is still a day
        _LOGGER.debug("Cannot read the Energy dashboard's devices", exc_info=True)
        return []
    found: dict[str, Device] = {}
    for device in (manager.data or {}).get("device_consumption", []):
        if not (meter := device.get("stat_consumption")) or meter in found:
            continue
        name = device.get("name")
        if not name and (state := hass.states.get(meter)):
            name = state.name
        found[meter] = Device(meter, name or meter, device.get("included_in_stat") or None)
    return list(found.values())


_FLOWS = ("grid", "export", "solar", "charge", "discharge", "car")


async def _async_avoided(
    hass: HomeAssistant, coordinator: TempoPlannerCoordinator, start: datetime, end: datetime
) -> list[tuple[datetime, float]]:
    """What the shedding spared, hour by hour, in kWh: an estimate.

    The sheddings come from the shedder's log, completed by the recorder's
    history of the shed sensors for the days before the log.
    """
    shedder = coordinator.shedder
    appliances = {
        a.id: a for a in shedder.appliances.values() if a.behaviour is not Behaviour.ALERT
    }
    spells = [s for s in shedder.shed_spells(start, end) if s[0] in appliances]
    for spell in await _async_recorded_sheds(hass, coordinator, list(appliances), start, end):
        if not any(s[0] == spell[0] and s[1] < spell[2] and spell[1] < s[2] for s in spells):
            spells.append(spell)
    if not spells:
        return []
    powers = sorted({a.power_entity for a in appliances.values() if a.power_entity})
    means = await _async_hourly_means(hass, powers, start - timedelta(hours=1), end)

    def hour_of(at: datetime) -> datetime:
        return at.replace(minute=0, second=0, microsecond=0)

    # Shed in the same hour on a shared meter: they split what it read before.
    together: dict[tuple[str | None, datetime], set[str]] = {}
    for appliance_id, begin, _ in spells:
        key = (appliances[appliance_id].power_entity, hour_of(begin))
        together.setdefault(key, set()).add(appliance_id)
    spared = []
    for appliance_id, begin, finish in spells:
        appliance = appliances[appliance_id]
        read = means.get(appliance.power_entity or "", {})
        kw = avoided_kw(
            begin, finish, read, appliance.behaviour is Behaviour.OFF, appliance.power_kw
        )
        if hour_of(begin) - timedelta(hours=1) in read:
            kw /= len(together[appliance.power_entity, hour_of(begin)])
        spared.append((begin, finish, kw))
    return spread_by_hour(spared)


async def _async_recorded_sheds(
    hass: HomeAssistant,
    coordinator: TempoPlannerCoordinator,
    appliance_ids: list[str],
    start: datetime,
    end: datetime,
) -> list[tuple[str, datetime, datetime]]:
    """The sheddings the recorder still has (ten days by default)."""
    if not appliance_ids or "recorder" not in hass.config.components:
        return []
    registry = er.async_get(hass)
    entity_ids = {
        entity_id: appliance_id
        for appliance_id in appliance_ids
        if (
            entity_id := registry.async_get_entity_id(
                "binary_sensor", const.DOMAIN, f"{coordinator.shedder.entry_id}_{appliance_id}_shed"
            )
        )
    }
    if not entity_ids:
        return []

    from homeassistant.components.recorder import get_instance, history

    try:
        found = await get_instance(hass).async_add_executor_job(
            history.get_significant_states,
            hass,
            start,
            end,
            list(entity_ids),
            None,
            True,  # include_start_time_state
            False,  # significant_changes_only
            False,  # minimal_response
            True,  # no_attributes
        )
    except Exception:  # noqa: BLE001 - the log will do
        _LOGGER.exception("Cannot read the history of %s", list(entity_ids))
        return []
    spells = []
    for entity_id, states in found.items():
        samples = [
            (state.last_changed, state.state == STATE_ON, None)
            for state in sorted(states, key=lambda st: st.last_changed)
            if state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        ]
        spells.extend(
            (entity_ids[entity_id], dt_util.as_local(begin), dt_util.as_local(finish))
            for begin, finish, _ in on_intervals(samples, start, end)
        )
    return spells


async def _async_hourly_means(
    hass: HomeAssistant, entity_ids: list[str], start: datetime, end: datetime
) -> dict[str, dict[datetime, float]]:
    """The appliances' hourly mean powers, in kW, by the start of their hour."""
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
            "hour",
            {"power": "kW"},
            {"mean"},
        )
    except Exception:  # noqa: BLE001 - the set powers will do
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


async def _async_sources(
    hass: HomeAssistant, coordinator: TempoPlannerCoordinator
) -> tuple[str | None, dict[str, list[str]]]:
    """The meters of the Energy dashboard, by field of Flows.

    The grid meter of the setup, if any, replaces the dashboard's. Without a
    grid, the house meter of the setup, alone.
    """
    config = entry_config(coordinator.config_entry)
    own_grid = config.get(const.CONF_GRID_ENERGY)
    source = "own_grid" if own_grid else "grid"
    if "energy" in hass.config.components:
        try:
            from homeassistant.components.energy.data import async_get_manager

            manager = await async_get_manager(hass)
            found: dict[str, set[str]] = {f: set() for f in ("grid", "export", "solar")}
            found |= {"charge": set(), "discharge": set()}
            pairs = {
                "grid": (("grid", "stat_energy_from"), ("export", "stat_energy_to")),
                "solar": (("solar", "stat_energy_from"),),
                "battery": (("discharge", "stat_energy_from"), ("charge", "stat_energy_to")),
            }
            for item in (manager.data or {}).get("energy_sources", []):
                for name, key in pairs.get(item.get("type"), ()):
                    if stat := item.get(key):
                        found[name].add(stat)
                # Older Home Assistant: lists of import and export meters.
                for name, flows in (("grid", "flow_from"), ("export", "flow_to")):
                    for flow in item.get(flows, []):
                        if stat := flow.get(f"stat_energy_{flows.removeprefix('flow_')}"):
                            found[name].add(stat)
            if own_grid:
                found["grid"] = {own_grid}
            if found["grid"]:
                # The car's charging, from the setup: the dashboard's devices are not told apart.
                if car := config.get(const.CONF_CAR_ENERGY):
                    found["car"] = {car}
                return source, {name: sorted(ids) for name, ids in found.items() if ids}
        except Exception:  # noqa: BLE001 - the house meter will do
            _LOGGER.debug("Cannot read the Energy dashboard's meters", exc_info=True)
    if own_grid:
        return source, {"grid": [own_grid]}
    if house := config.get(const.CONF_HOUSE_ENERGY):
        return "house", {"grid": [house]}
    return None, {}


async def _async_rows(
    hass: HomeAssistant, meters: dict[str, list[str]], start: datetime, end: datetime
) -> list[tuple[datetime, Flows]]:
    """The flows of each hour, then of each 5 minutes the hours don't cover yet."""
    rows = await _async_changes(
        hass, sorted({e for ids in meters.values() for e in ids}), start, end
    )
    return add_flows(**{name: [rows.get(e, []) for e in ids] for name, ids in meters.items()})


async def _async_changes(
    hass: HomeAssistant, entity_ids: list[str], start: datetime, end: datetime
) -> dict[str, list[tuple[datetime, float]]]:
    """Each meter's energy by hour, then by 5 minutes the hours don't cover yet."""
    if not entity_ids or "recorder" not in hass.config.components:
        return {}

    # Imported here: the recorder is only an after-dependency.
    from homeassistant.components.recorder import get_instance, statistics

    async def changes(period: str, since: datetime) -> dict[str, list[tuple[datetime, float]]]:
        try:
            found = await get_instance(hass).async_add_executor_job(
                statistics.statistics_during_period,
                hass,
                dt_util.as_utc(since),
                dt_util.as_utc(end),
                set(entity_ids),
                period,
                {"energy": "kWh"},
                {"change"},
            )
        except Exception:  # noqa: BLE001 - an empty tab is still a tab
            _LOGGER.exception("Cannot read the statistics of %s", entity_ids)
            return {}
        return {
            entity_id: [
                (dt_util.as_local(dt_util.utc_from_timestamp(row["start"])), row["change"])
                for row in rows
                if row.get("change") is not None
            ]
            for entity_id, rows in found.items()
        }

    hours = await changes("hour", start)
    # Each meter completed by its 5-minute periods after its last hour.
    since = {
        entity_id: (rows[-1][0] + timedelta(hours=1) if (rows := hours.get(entity_id)) else start)
        for entity_id in entity_ids
    }
    recent = await changes("5minute", min(since.values()))
    return {
        entity_id: hours.get(entity_id, [])
        + [(at, kwh) for at, kwh in recent.get(entity_id, []) if at >= since[entity_id]]
        for entity_id in entity_ids
    }
