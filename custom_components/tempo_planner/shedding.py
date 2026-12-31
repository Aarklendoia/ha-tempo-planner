"""Load shedding: which appliances to shed, and until when.

Pure Python, no Home Assistant import: everything here can be tested on its own.

An appliance is shed by tariff when the current Tempo day has one of its colours:
during the peak hours only, or for the whole Tempo day (06:00 to 06:00).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
from enum import StrEnum
from typing import Any

from .planner import Color, price_key


class Behaviour(StrEnum):
    """What shedding does to an appliance."""

    # Turned off, and back on afterwards if it was on.
    OFF = "off"
    # An option, preset or operation mode forced, the previous one restored afterwards.
    REDUCED = "reduced"
    # Nothing can be driven: a notification when it runs while shed.
    ALERT = "alert"


class Hours(StrEnum):
    """When a tariff shedding applies on a day of the appliance's colours."""

    PEAK = "peak"
    DAY = "day"


class ShedReason(StrEnum):
    """Why an appliance is shed."""

    TARIFF = "tariff"
    POWER = "power"


class PowerLevel(StrEnum):
    """How hard the house is shedding by power."""

    NONE = "none"
    SOFT = "soft"
    HARD = "hard"


# Domains each behaviour can drive.
OFF_DOMAINS = frozenset(
    {
        "light",
        "switch",
        "fan",
        "input_boolean",
        "climate",
        "water_heater",
        "humidifier",
        "media_player",
    }
)
REDUCED_DOMAINS = frozenset({"select", "input_select", "climate", "water_heater"})


@dataclass(frozen=True)
class Appliance:
    """An appliance the planner may shed."""

    id: str
    name: str
    entity_id: str
    behaviour: Behaviour = Behaviour.OFF
    # Forced while shed, for the reduced behaviour: an option, preset or operation mode.
    reduced_option: str | None = None
    # Tells when the appliance runs, for the alert behaviour; the entity itself without it.
    running_entity: str | None = None
    # A numeric state (a power, in W) above this means running.
    running_above: float = 50.0
    # Otherwise, these states mean running.
    running_states: tuple[str, ...] = ("on",)
    colors: frozenset[Color] = field(default_factory=lambda: frozenset({Color.RED}))
    hours: Hours = Hours.PEAK
    # A notify service, e.g. "notify.mobile_app_phone".
    notify: str | None = None
    # Shed first when low; used by the power trigger.
    priority: int = 0
    # The appliance's own power: a sensor, or a declared value.
    power_entity: str | None = None
    power_kw: float | None = None
    # The power of its electric backup, measured apart (a heat pump's resistance).
    backup_entity: str | None = None
    enabled: bool = True
    # A schedule per colour: on while it is on, off (or reduced) otherwise.
    schedule_blue: str | None = None
    schedule_white: str | None = None
    schedule_red: str | None = None
    # The mode while a schedule is on, for the reduced behaviour.
    normal_option: str | None = None
    # Shed by power above the hard limit only (stopping it costs, like a car's charge).
    hard_only: bool = False
    # Not shed by its tariff once this entity reads at most `keep_at` (a hot water
    # tank nearly empty): handed back until the end of that shedding.
    keep_entity: str | None = None
    keep_at: float | None = None
    # Brought back before the end of its peak-hour shedding while the battery
    # covers it until then, with what it draws once back (its power otherwise).
    early_return: bool = False
    early_kw: float | None = None

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]

    def schedule_for(self, color: Color) -> str | None:
        """The schedule the appliance follows on a day of this colour."""
        return {
            Color.BLUE: self.schedule_blue,
            Color.WHITE: self.schedule_white,
            Color.RED: self.schedule_red,
        }.get(color)

    @property
    def schedules(self) -> list[str]:
        return [s for s in (self.schedule_blue, self.schedule_white, self.schedule_red) if s]

    @property
    def watched_entity(self) -> str:
        """The entity whose changes matter while shed."""
        if self.behaviour is Behaviour.ALERT and self.running_entity:
            return self.running_entity
        return self.entity_id

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["behaviour"] = str(self.behaviour)
        data["hours"] = str(self.hours)
        data["colors"] = sorted(str(c) for c in self.colors)
        data["running_states"] = list(self.running_states)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Appliance:
        default = cls(id="", name="", entity_id="")
        return cls(
            id=data["id"],
            name=data["name"],
            entity_id=data["entity_id"],
            behaviour=Behaviour(data.get("behaviour", default.behaviour)),
            reduced_option=data.get("reduced_option"),
            running_entity=data.get("running_entity"),
            running_above=float(data.get("running_above", default.running_above)),
            running_states=tuple(data.get("running_states", default.running_states)),
            colors=frozenset(Color(c) for c in data.get("colors", ("red",))),
            hours=Hours(data.get("hours", default.hours)),
            notify=data.get("notify"),
            priority=int(data.get("priority", default.priority)),
            power_entity=data.get("power_entity"),
            power_kw=data.get("power_kw"),
            backup_entity=data.get("backup_entity"),
            enabled=bool(data.get("enabled", True)),
            schedule_blue=data.get("schedule_blue"),
            schedule_white=data.get("schedule_white"),
            schedule_red=data.get("schedule_red"),
            normal_option=data.get("normal_option"),
            hard_only=bool(data.get("hard_only", False)),
            keep_entity=data.get("keep_entity"),
            keep_at=_float(data.get("keep_at")),
            early_return=bool(data.get("early_return", False)),
            early_kw=_float(data.get("early_kw")),
        )


def problems(appliance: Appliance) -> list[str]:
    """What prevents an appliance from working, as translation keys."""
    found = []
    if appliance.behaviour is Behaviour.OFF and appliance.domain not in OFF_DOMAINS:
        found.append("domain_cannot_turn_off")
    if appliance.behaviour is Behaviour.REDUCED:
        if appliance.domain not in REDUCED_DOMAINS:
            found.append("domain_has_no_mode")
        if not appliance.reduced_option:
            found.append("reduced_option_missing")
    if appliance.notify and not appliance.notify.startswith("notify."):
        found.append("notify_not_a_notify_service")
    if appliance.schedules:
        if appliance.behaviour is Behaviour.ALERT:
            found.append("alert_has_no_schedule")
        if appliance.behaviour is Behaviour.REDUCED and not appliance.normal_option:
            found.append("normal_option_missing")
        if any(not s.startswith("schedule.") for s in appliance.schedules):
            found.append("schedule_not_a_schedule")
    if not appliance.colors:
        found.append("no_color")
    if bool(appliance.keep_entity) != (appliance.keep_at is not None):
        found.append("keep_incomplete")
    if appliance.early_return:
        if appliance.hours is not Hours.PEAK:
            found.append("early_return_not_peak")
        if appliance.behaviour is Behaviour.ALERT:
            found.append("early_return_alert")
        if appliance.early_kw is None and appliance.power_kw is None:
            found.append("early_return_no_power")
    return found


def needs_keeping(appliance: Appliance, state: str | None) -> bool:
    """Whether the keep entity's state says the appliance must not be shed.

    A state that is no number (unavailable, unknown) does not: a sensor that
    drops out for a few seconds must not hand the appliance back for the day.
    """
    if appliance.keep_entity is None or appliance.keep_at is None or state is None:
        return False
    try:
        return float(state) <= appliance.keep_at
    except ValueError:
        return False


def tariff_until(
    appliance: Appliance,
    now: datetime,
    color: Color,
    offpeak_start: time,
    offpeak_end: time,
) -> datetime | None:
    """End of the tariff shedding in progress; None when the appliance is not shed.

    `color` is the colour of the Tempo day in progress, which changes at the end
    of the off-peak hours.
    """
    if not appliance.enabled or color not in appliance.colors:
        return None
    clock = now.time()
    if appliance.hours is Hours.PEAK:
        if offpeak_end <= clock < offpeak_start:
            return datetime.combine(now.date(), offpeak_start, now.tzinfo)
        return None
    # The whole Tempo day: until it ends, at the end of the off-peak hours.
    day = now.date() if clock < offpeak_end else now.date() + timedelta(days=1)
    return datetime.combine(day, offpeak_end, now.tzinfo)


def is_running(appliance: Appliance, state: str | None) -> bool:
    """Whether the state of the running entity says the appliance runs."""
    if state is None:
        return False
    try:
        return float(state) > appliance.running_above
    except ValueError:
        return state in appliance.running_states


def current_color(
    entity_color: Color,
    entity_updated: datetime | None,
    announced: Color | None,
    day_start: datetime,
) -> Color:
    """Colour of the Tempo day in progress.

    The current colour entity switches a few seconds after the day starts: until
    it has been updated since `day_start`, the colour announced the day before
    for this day wins.
    """
    stale = entity_updated is None or entity_updated < day_start
    if stale and announced is not None and announced is not Color.UNKNOWN:
        return announced
    return entity_color


def scheduled_state(appliance: Appliance, schedule_on: bool) -> str | None:
    """What a schedule asks of an appliance: "on"/"off", or a mode."""
    if appliance.behaviour is Behaviour.OFF:
        return "on" if schedule_on else "off"
    if appliance.behaviour is Behaviour.REDUCED:
        return appliance.normal_option if schedule_on else appliance.reduced_option
    return None


@dataclass(frozen=True)
class PowerSettings:
    """Load shedding by power: what to read and the limits to keep under."""

    enabled: bool = False
    # The power drawn from the grid, in W or kW.
    power_entity: str | None = None
    # What the house uses, for the chart only: the gap with the grid is the battery.
    house_entity: str | None = None
    # The grid for the chart and the early return, when the shedding reads another
    # sensor: the meter's apparent power never goes below zero and overstates what is
    # drawn on the battery, a clamp shows the real power and what is exported.
    chart_entity: str | None = None
    # Not above, if possible: shed gently, one appliance at a time.
    soft_limit_kw: float | None = None
    # Never for long: shed fast, as many as needed.
    hard_limit_kw: float | None = None
    # The soft limit by colour and period, keyed like the prices ("red_peak").
    soft_limits: dict[str, float] = field(default_factory=dict)
    # An appliance comes back only this far under the soft limit, with its own power.
    restore_margin_kw: float = 0.5
    soft_delay_s: int = 120
    hard_delay_s: int = 5
    restore_delay_s: int = 300
    # Early return on the battery: appliances shed in the peak hours come back
    # once the battery covers them until the off-peak hours.
    early_enabled: bool = False
    # Off: it only tells what it would do (observation).
    early_act: bool = False
    # Not before this time, "HH:MM".
    early_from: str = "17:00"
    # Kept in the battery on top of what the house and the appliances need.
    early_margin_kwh: float = 1.0
    # Shed again when the house draws more than this from the grid for this long.
    early_grid_kw: float = 0.5
    early_grid_delay_s: int = 300
    # How long the battery must cover an appliance before it comes back.
    early_confirm_s: int = 600

    def soft_for(self, color: Color, offpeak: bool) -> float | None:
        override = self.soft_limits.get(price_key(color, offpeak))
        return override if override is not None else self.soft_limit_kw

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PowerSettings:
        default = cls()
        return cls(
            enabled=bool(data.get("enabled", default.enabled)),
            power_entity=data.get("power_entity"),
            house_entity=data.get("house_entity"),
            chart_entity=data.get("chart_entity"),
            soft_limit_kw=_float(data.get("soft_limit_kw")),
            hard_limit_kw=_float(data.get("hard_limit_kw")),
            soft_limits={
                k: float(v) for k, v in (data.get("soft_limits") or {}).items() if v is not None
            },
            restore_margin_kw=float(data.get("restore_margin_kw", default.restore_margin_kw)),
            soft_delay_s=int(data.get("soft_delay_s", default.soft_delay_s)),
            hard_delay_s=int(data.get("hard_delay_s", default.hard_delay_s)),
            restore_delay_s=int(data.get("restore_delay_s", default.restore_delay_s)),
            early_enabled=bool(data.get("early_enabled", default.early_enabled)),
            early_act=bool(data.get("early_act", default.early_act)),
            early_from=str(data.get("early_from") or default.early_from)[:5],
            early_margin_kwh=float(data.get("early_margin_kwh", default.early_margin_kwh)),
            early_grid_kw=float(data.get("early_grid_kw", default.early_grid_kw)),
            early_grid_delay_s=int(data.get("early_grid_delay_s", default.early_grid_delay_s)),
            early_confirm_s=int(data.get("early_confirm_s", default.early_confirm_s)),
        )

    @property
    def early_start(self) -> time:
        """The time from which an appliance may come back early."""
        try:
            return time.fromisoformat(self.early_from)
        except ValueError:
            return time(17, 0)


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


@dataclass
class PowerTimers:
    """Since when each condition holds; a shedding step restarts its timer."""

    above_soft: datetime | None = None
    above_hard: datetime | None = None
    below: datetime | None = None
    missing: datetime | None = None


@dataclass(frozen=True)
class Candidate:
    """An appliance that can be shed by power now, with what it draws (None: unknown)."""

    appliance: Appliance
    power_kw: float | None


@dataclass(frozen=True)
class PowerShed:
    """An appliance shed by power, with what it drew then."""

    appliance_id: str
    power_kw: float | None


@dataclass(frozen=True)
class PowerDecision:
    shed: tuple[str, ...] = ()
    restore: tuple[str, ...] = ()


def power_level(power_kw: float | None, soft: float | None, hard: float | None) -> PowerLevel:
    if power_kw is None:
        return PowerLevel.NONE
    if hard is not None and power_kw > hard:
        return PowerLevel.HARD
    if soft is not None and power_kw > soft:
        return PowerLevel.SOFT
    return PowerLevel.NONE


def power_step(
    now: datetime,
    power_kw: float | None,
    soft: float | None,
    hard: float | None,
    settings: PowerSettings,
    timers: PowerTimers,
    shed: list[PowerShed],
    candidates: list[Candidate],
) -> PowerDecision:
    """What to shed or bring back now.

    `shed` is in the order the appliances were shed; `candidates` in the order
    to shed them (lowest priority first). `timers` is updated in place.
    """
    if power_kw is None:
        # No reading: nothing new is shed, and what was shed comes back after a while.
        timers.above_soft = timers.above_hard = timers.below = None
        timers.missing = timers.missing or now
        if shed and _since(now, timers.missing) >= settings.restore_delay_s:
            timers.missing = now
            return PowerDecision(restore=tuple(p.appliance_id for p in reversed(shed)))
        return PowerDecision()
    timers.missing = None
    power_kw = max(power_kw, 0.0)

    if hard is not None and power_kw > hard:
        timers.below = timers.above_soft = None
        timers.above_hard = timers.above_hard or now
        if _since(now, timers.above_hard) < settings.hard_delay_s:
            return PowerDecision()
        timers.above_hard = now
        ids: list[str] = []
        left = power_kw
        for candidate in candidates:
            if left <= hard:
                break
            ids.append(candidate.appliance.id)
            if candidate.power_kw is None:
                # What it frees is unknown: measure again before going on.
                break
            left -= candidate.power_kw
        return PowerDecision(shed=tuple(ids))
    timers.above_hard = None

    if soft is not None and power_kw > soft:
        timers.below = None
        timers.above_soft = timers.above_soft or now
        if _since(now, timers.above_soft) < settings.soft_delay_s:
            return PowerDecision()
        timers.above_soft = now
        gentle = [c for c in candidates if not c.appliance.hard_only]
        return PowerDecision(shed=(gentle[0].appliance.id,) if gentle else ())
    timers.above_soft = None

    ceiling = soft if soft is not None else hard
    if not shed or ceiling is None:
        timers.below = None
        return PowerDecision()
    last = shed[-1]
    if power_kw + (last.power_kw or 0.0) > ceiling - settings.restore_margin_kw:
        timers.below = None
        return PowerDecision()
    timers.below = timers.below or now
    if _since(now, timers.below) < settings.restore_delay_s:
        return PowerDecision()
    timers.below = now
    return PowerDecision(restore=(last.appliance_id,))


# --- Early return on the battery -----------------------------------------


@dataclass
class EarlyTimers:
    """Since when a condition holds for one appliance, this evening."""

    # The battery covers it until the end of the peak hours.
    covered: datetime | None = None
    # Brought back: the battery no longer covers it.
    short: datetime | None = None
    # Brought back: the house draws from the grid.
    grid: datetime | None = None


@dataclass(frozen=True)
class EarlyCandidate:
    """An appliance shed in the peak hours that may come back early."""

    appliance_id: str
    # What it draws once back, in kW.
    kw: float
    # Brought back early, now.
    back: bool = False
    # Shed again this evening: it stays shed until the end.
    done: bool = False


@dataclass(frozen=True)
class EarlyDecision:
    release: tuple[str, ...] = ()
    shed: tuple[str, ...] = ()
    # What the battery has left at the end of the peak hours, margin taken,
    # with the next appliance back too (or with those back, if none is left).
    surplus_kwh: float | None = None
    # The appliance that surplus counts in, not back yet.
    next_id: str | None = None


def usable_kwh(soc_pct: float, capacity_kwh: float, reserve_pct: float) -> float:
    """What the battery can still give, above its reserve."""
    return max(0.0, (soc_pct - reserve_pct) / 100 * capacity_kwh)


def early_return_step(
    now: datetime,
    until: datetime,
    usable: float,
    base_kw: float,
    house_kw: float,
    grid_kw: float | None,
    inverter_kw: float,
    settings: PowerSettings,
    candidates: list[EarlyCandidate],
    timers: dict[str, EarlyTimers],
    base_kwh: float | None = None,
) -> EarlyDecision:
    """What to bring back early, or shed again, now.

    `candidates` comes in the order to bring them back (the most wanted first);
    `base_kw` is what the house draws without the appliances brought back, and
    `house_kw` with them. `base_kwh`, when known (learnt from the evenings
    before), is what the house will use until then without them, instead of
    `base_kw` all along. One appliance moves at a time. `timers` is updated in
    place.
    """
    hours = max(0.0, (until - now).total_seconds() / 3600)
    base = base_kwh if base_kwh is not None else base_kw * hours
    back = [c for c in candidates if c.back]
    back_kw = sum(c.kw for c in back)
    for c in candidates:
        timers.setdefault(c.appliance_id, EarlyTimers())

    # Those back first: the battery must still cover them, without the margin
    # (it is the leeway that keeps them from coming and going).
    if back:
        last = timers[back[-1].appliance_id]
        short = usable - base - back_kw * hours < 0
        last.short = (last.short or now) if short else None
        over = grid_kw is not None and grid_kw > settings.early_grid_kw
        last.grid = (last.grid or now) if over else None
        if (last.short and _since(now, last.short) >= settings.early_grid_delay_s) or (
            last.grid and _since(now, last.grid) >= settings.early_grid_delay_s
        ):
            last.short = last.grid = None
            return EarlyDecision(shed=(back[-1].appliance_id,))

    waiting = [c for c in candidates if not c.back and not c.done]
    if not waiting:
        surplus = usable - base - back_kw * hours - settings.early_margin_kwh
        return EarlyDecision(surplus_kwh=round(surplus, 2) if back else None)
    nxt = waiting[0]
    for c in waiting[1:]:
        timers[c.appliance_id].covered = None
    surplus = usable - base - (back_kw + nxt.kw) * hours - settings.early_margin_kwh
    # Through the inverter, with what the house draws already.
    fits = house_kw + nxt.kw <= inverter_kw
    timer = timers[nxt.appliance_id]
    if surplus < 0 or not fits:
        timer.covered = None
        return EarlyDecision(surplus_kwh=round(surplus, 2), next_id=nxt.appliance_id)
    timer.covered = timer.covered or now
    if _since(now, timer.covered) < settings.early_confirm_s:
        return EarlyDecision(surplus_kwh=round(surplus, 2), next_id=nxt.appliance_id)
    timer.covered = None
    return EarlyDecision(
        release=(nxt.appliance_id,), surplus_kwh=round(surplus, 2), next_id=nxt.appliance_id
    )


def _since(now: datetime, then: datetime) -> float:
    return (now - then).total_seconds()


def to_kw(value: str | None, unit: str | None) -> float | None:
    """A power state in kW; None when it can't be read.

    An apparent power, the meter's own (VA, kVA), reads the same way: in kVA,
    against the subscription.
    """
    if value is None:
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if (unit or "").strip().lower() in ("kw", "kva") else number / 1000
