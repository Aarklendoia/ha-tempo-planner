"""What the house teaches: how it cools, how fast it heats, what its evenings use.

Pure Python, no Home Assistant import: everything here can be tested on its own.

Learnt every night from the recorder's 5-minute statistics of the day before:
the indoor temperature (the mean of the rooms chosen), the outdoor one, the
heating's power (its appliance's own sensor) and the house's power less every
appliance that has a sensor. No model of the walls: three kinds of samples,
the last ones kept.

- Cooling: the heating idle for two hours at least. How fast the house cools
  for each degree it is warmer than outside, per hour (k). The first half hour
  after the heating stops is left out (the air cools faster than the walls),
  and so is a spell where the house warms up by itself (the sun, the oven).
- Relaunch: the heating starting again on a cooled house, the indoor
  temperature up 1 °C or more within 90 minutes. How many °C an hour, the
  heating's mean power over its first 90 minutes, and the kWh each °C took.
- Evening: the base load, hour by hour, from the time an appliance may come
  back early to the end of the peak hours.

Each value is the mean of the samples kept, the atypical ones left out (more
than three deviations from the median, a robust deviation: an evening with a
guest, a sunny afternoon). It is used once MIN_SAMPLES are there; until then
the declared values stand.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
import math
import statistics
from typing import Any

# A series: 5-minute means, by the start of their 5 minutes.
type Series = Mapping[datetime, float]

STEP = timedelta(minutes=5)
# Samples each value needs before it replaces the declared one.
MIN_SAMPLES = 5
# Samples of each kind kept, the latest.
KEPT = 40
# Evenings averaged, the latest.
EVENINGS = 14

# Cooling: the spell left out after the heating stops, the least kept, the most
# in one sample (a long spell gives several), the least gap with outside.
COOL_SETTLE = timedelta(minutes=30)
COOL_LEAST = timedelta(hours=2)
COOL_MOST = timedelta(hours=3)
COOL_GAP = 4.0

# Relaunch: the rise that tells one, over the span its rate, its power and its
# energy are read over (the thermostat's own swing stays well below it).
RISE_LEAST = 1.0
RELAUNCH_SPAN = timedelta(minutes=90)
# Beyond these, a fault in the data (a sensor read as 0 °C), not the house.
MOST_RATE = 5.0
MOST_K = 0.2
# The heating's power, at least, during a relaunch.
RELAUNCH_KW = 0.2
# A relaunch starts at the lowest point of the half hour before it, the latest
# point that stays this close to it.
RELAUNCH_LOOKBACK = timedelta(minutes=30)
RELAUNCH_FLAT = 0.05

# An hour of the evening needs this many 5-minute means.
HOUR_LEAST = 9
# A rise in °C an hour, until one is learnt.
DEFAULT_RATE = 1.0
# The preheat starts this much earlier than the rise needs, and lasts this long at least.
PRESLACK = timedelta(minutes=15)
PRELEAST = timedelta(minutes=30)
# Setpoints come in half degrees.
SETPOINT_STEP = 0.5


def _iso(value: datetime) -> str:
    return value.isoformat()


@dataclass(frozen=True)
class Cooling:
    """A spell with the heating idle."""

    start: datetime
    hours: float
    # Per hour, for each °C warmer than outside.
    k: float
    gap: float
    outdoor: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": _iso(self.start),
            "hours": round(self.hours, 2),
            "k": round(self.k, 5),
            "gap": round(self.gap, 2),
            "outdoor": round(self.outdoor, 2),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Cooling:
        return cls(
            datetime.fromisoformat(data["start"]),
            float(data["hours"]),
            float(data["k"]),
            float(data["gap"]),
            float(data["outdoor"]),
        )


@dataclass(frozen=True)
class Relaunch:
    """The heating starting again on a cooled house."""

    start: datetime
    # °C an hour, over its steepest hour.
    rate: float
    # The heating's mean power over the first 90 minutes.
    kw: float
    # kWh per °C gained over the first 90 minutes (None in older samples).
    kwh_per_c: float | None
    outdoor: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": _iso(self.start),
            "rate": round(self.rate, 3),
            "kw": round(self.kw, 3),
            "kwh_per_c": None if self.kwh_per_c is None else round(self.kwh_per_c, 3),
            "outdoor": None if self.outdoor is None else round(self.outdoor, 2),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Relaunch:
        return cls(
            datetime.fromisoformat(data["start"]),
            float(data["rate"]),
            float(data["kw"]),
            None if data.get("kwh_per_c") is None else float(data["kwh_per_c"]),
            None if data.get("outdoor") is None else float(data["outdoor"]),
        )


@dataclass(frozen=True)
class Evening:
    """The base load of an evening, in kW, by hour."""

    day: date
    kw: dict[int, float]

    @property
    def kwh(self) -> float:
        return sum(self.kw.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "day": self.day.isoformat(),
            "kw": {str(h): round(v, 3) for h, v in self.kw.items()},
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Evening:
        return cls(
            date.fromisoformat(data["day"]),
            {int(h): float(v) for h, v in data["kw"].items()},
        )


@dataclass
class Samples:
    """The samples kept."""

    cooling: list[Cooling] = field(default_factory=list)
    relaunch: list[Relaunch] = field(default_factory=list)
    evening: list[Evening] = field(default_factory=list)

    def add(
        self, cooling: Iterable[Cooling], relaunch: Iterable[Relaunch], evening: Iterable[Evening]
    ) -> None:
        self.cooling = sorted([*self.cooling, *cooling], key=lambda s: s.start)[-KEPT:]
        self.relaunch = sorted([*self.relaunch, *relaunch], key=lambda s: s.start)[-KEPT:]
        days = {s.day: s for s in [*self.evening, *evening]}
        self.evening = [days[d] for d in sorted(days)][-KEPT:]

    def to_dict(self) -> dict[str, Any]:
        return {
            "cooling": [s.to_dict() for s in self.cooling],
            "relaunch": [s.to_dict() for s in self.relaunch],
            "evening": [s.to_dict() for s in self.evening],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Samples:
        found = cls()
        for key, kind in (("cooling", Cooling), ("relaunch", Relaunch), ("evening", Evening)):
            items = []
            for item in data.get(key) or []:
                try:
                    items.append(kind.from_dict(item))
                except (KeyError, TypeError, ValueError):
                    continue
            setattr(found, key, items)
        return found


# --- Series ---------------------------------------------------------------


def mean_series(series: Iterable[Series], least: int = 1) -> dict[datetime, float]:
    """The mean of several series, where at least `least` of them have a value."""
    values: dict[datetime, list[float]] = {}
    for one in series:
        for at, value in one.items():
            values.setdefault(at, []).append(value)
    return {at: sum(v) / len(v) for at, v in sorted(values.items()) if len(v) >= least}


def less(total: Series, parts: Iterable[Series]) -> dict[datetime, float]:
    """A total less its parts, where they are known; never below zero."""
    parts = list(parts)
    return {
        at: max(0.0, value - sum(part.get(at, 0.0) for part in parts))
        for at, value in sorted(total.items())
    }


def _slope(points: list[tuple[float, float]]) -> float | None:
    """The least-squares slope of (x, y) points."""
    if len(points) < 2:
        return None
    mx = sum(x for x, _ in points) / len(points)
    my = sum(y for _, y in points) / len(points)
    den = sum((x - mx) ** 2 for x, _ in points)
    if den == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in points) / den


def _hours(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600


# --- Samples from a day's series ------------------------------------------


def cooling_samples(indoor: Series, outdoor: Series, heat: Series, idle_kw: float) -> list[Cooling]:
    """The spells with the heating idle, two to three hours each."""
    spells: list[list[datetime]] = []
    current: list[datetime] = []
    for at in sorted(indoor):
        idle = at in outdoor and at in heat and heat[at] <= idle_kw
        if idle and current and at - current[-1] == STEP:
            current.append(at)
        else:
            if current:
                spells.append(current)
            current = [at] if idle else []
    if current:
        spells.append(current)

    found = []
    for spell in spells:
        # The air first: it cools faster than the walls.
        settled = [at for at in spell if at - spell[0] >= COOL_SETTLE]
        size = int(COOL_MOST / STEP)
        for i in range(0, len(settled), size):
            chunk = settled[i : i + size]
            if len(chunk) < 2 or chunk[-1] - chunk[0] < COOL_LEAST - STEP:
                continue
            slope = _slope([(_hours(chunk[0], at), indoor[at]) for at in chunk])
            mean_in = sum(indoor[at] for at in chunk) / len(chunk)
            mean_out = sum(outdoor[at] for at in chunk) / len(chunk)
            gap = mean_in - mean_out
            # Warming up by itself: the sun, the oven, not the walls.
            if slope is None or slope >= 0 or gap < COOL_GAP or -slope / gap > MOST_K:
                continue
            found.append(
                Cooling(
                    chunk[0],
                    _hours(chunk[0], chunk[-1]) + STEP / timedelta(hours=1),
                    -slope / gap,
                    gap,
                    mean_out,
                )
            )
    return found


def relaunch_samples(
    indoor: Series, outdoor: Series, heat: Series, idle_kw: float
) -> list[Relaunch]:
    """The heating starting again on a cooled house."""
    least_kw = max(RELAUNCH_KW, 3 * idle_kw)
    span = int(RELAUNCH_SPAN / STEP)
    back = int(RELAUNCH_LOOKBACK / STEP)
    window = int(timedelta(hours=1) / STEP)

    def from_(at: datetime) -> Relaunch | None:
        last = at + RELAUNCH_SPAN
        if last not in indoor or heat.get(at, 0.0) < least_kw:
            return None
        gained = indoor[last] - indoor[at]
        # A real relaunch, not the thermostat's own swing around its setpoint.
        if gained < RISE_LEAST:
            return None
        powers = [heat[t] for i in range(span) if (t := at + i * STEP) in heat]
        if len(powers) < span * 0.8:
            return None
        kw = sum(powers) / len(powers)
        if kw < least_kw:
            return None
        # Its speed over its steepest hour: the start waits for the heating's air.
        slopes = [
            _slope(
                [
                    (_hours(at, t), indoor[t])
                    for i in range(first, first + window + 1)
                    if (t := at + i * STEP) in indoor
                ]
            )
            for first in range(span - window + 1)
        ]
        rate = max((r for r in slopes if r is not None), default=None)
        if rate is None or not 0 < rate <= MOST_RATE:
            return None
        outside = [outdoor[t] for i in range(span) if (t := at + i * STEP) in outdoor]
        return Relaunch(
            at,
            rate,
            kw,
            kw * _hours(at, last) / gained,
            sum(outside) / len(outside) if outside else None,
        )

    found = []
    skip_until: datetime | None = None
    for at in sorted(indoor):
        if skip_until is not None and at < skip_until:
            continue
        before = [indoor[t] for i in range(1, back + 1) if (t := at - i * STEP) in indoor]
        # From its lowest point, so that it starts where the heating did.
        if before and min(before) < indoor[at]:
            continue
        if from_(at) is None:
            continue
        # The latest of that lowest point: the heating may hold a setpoint
        # there a while (its reduced one) before it relaunches.
        low = indoor[at] + RELAUNCH_FLAT
        start = at
        for i in range(1, span // 2 + 1):
            if (t := at + i * STEP) in indoor and indoor[t] <= low:
                start = t
        sample = from_(start) or from_(at)
        if sample is None:
            continue
        found.append(sample)
        skip_until = sample.start + RELAUNCH_SPAN
    return found


def evening_sample(day: date, base: Series, first: int, last: int) -> Evening | None:
    """The base load of the evening of `day`, hour by hour, from `first` to `last` (excluded).

    None when an hour is short of data.
    """
    kw = {}
    for hour in range(first, last):
        values = [v for at, v in base.items() if at.date() == day and at.hour == hour]
        if len(values) < HOUR_LEAST:
            return None
        kw[hour] = sum(values) / len(values)
    return Evening(day, kw) if kw else None


# --- The model ------------------------------------------------------------


def robust(values: list[float]) -> list[float]:
    """The values, the atypical ones left out: farther than three deviations from the median."""
    if len(values) < 3:
        return list(values)
    median = statistics.median(values)
    gaps = [abs(v - median) for v in values]
    spread = statistics.median(gaps) * 1.4826
    if spread == 0:
        # Most alike: the mean gap tells the few apart.
        spread = statistics.mean(gaps) * 1.2533
    if spread == 0:
        return list(values)
    return [v for v in values if abs(v - median) <= 3 * spread]


@dataclass(frozen=True)
class Learnt:
    """A value learnt and the samples it stands on."""

    value: float | None = None
    samples: int = 0

    @property
    def usable(self) -> float | None:
        return self.value if self.samples >= MIN_SAMPLES else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": None if self.value is None else round(self.value, 4),
            "samples": self.samples,
            "usable": self.samples >= MIN_SAMPLES,
        }


def _learnt(values: list[float]) -> Learnt:
    kept = robust(values)
    return Learnt(sum(kept) / len(kept), len(kept)) if kept else Learnt()


@dataclass(frozen=True)
class HouseModel:
    """What the house taught."""

    # Per hour, for each °C warmer than outside.
    cooling_k: Learnt = Learnt()
    # °C an hour while the heating relaunches.
    rate: Learnt = Learnt()
    # kWh per °C gained.
    kwh_per_c: Learnt = Learnt()
    # The heating's mean power once relaunched, and how it follows the outdoor
    # temperature: kW per °C around the samples' mean outdoor temperature,
    # bounded by the samples' own powers.
    draw: Learnt = Learnt()
    draw_slope: float = 0.0
    draw_outdoor: float | None = None
    draw_bounds: tuple[float, float] | None = None
    # The evening's base load, in kW by hour, and the evenings it stands on.
    evening: dict[int, float] = field(default_factory=dict)
    evenings: int = 0

    def draw_at(self, outdoor: float | None) -> float | None:
        """The heating's power once relaunched, at this outdoor temperature; None: not learnt."""
        value = self.draw.usable
        if value is None:
            return None
        if outdoor is None or self.draw_outdoor is None or self.draw_bounds is None:
            return value
        low, high = self.draw_bounds
        return min(high, max(low, value + self.draw_slope * (outdoor - self.draw_outdoor)))

    def base_kwh(self, now: datetime, until: datetime) -> float | None:
        """The base load from now until then, from the evenings learnt; None: not learnt."""
        if self.evenings < MIN_SAMPLES or not self.evening:
            return None
        mean = sum(self.evening.values()) / len(self.evening)
        total = 0.0
        at = now
        while at < until:
            edge = min(until, at.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
            total += self.evening.get(at.hour, mean) * _hours(at, edge)
            at = edge
        return total

    def to_dict(self) -> dict[str, Any]:
        return {
            "cooling_k": self.cooling_k.to_dict(),
            "rate": self.rate.to_dict(),
            "kwh_per_c": self.kwh_per_c.to_dict(),
            "draw": self.draw.to_dict(),
            "draw_slope": round(self.draw_slope, 4),
            "draw_outdoor": None if self.draw_outdoor is None else round(self.draw_outdoor, 2),
            "evening": {str(h): round(v, 3) for h, v in sorted(self.evening.items())},
            "evenings": self.evenings,
            "usable_evening": self.evenings >= MIN_SAMPLES,
        }


def model_of(samples: Samples) -> HouseModel:
    """What the samples kept say."""
    relaunch = samples.relaunch
    draw = _learnt([s.kw for s in relaunch])
    slope, mid, bounds = 0.0, None, None
    kept = [
        s for s in relaunch if s.outdoor is not None and s.kw in robust([r.kw for r in relaunch])
    ]
    if len(kept) >= MIN_SAMPLES:
        outs = [s.outdoor for s in kept if s.outdoor is not None]
        # The power follows the outdoor temperature only over a spread worth it.
        if max(outs) - min(outs) >= 3:
            found = _slope([(s.outdoor, s.kw) for s in kept if s.outdoor is not None])
            # Colder, never less power.
            slope = min(0.0, found or 0.0)
        mid = sum(outs) / len(outs)
        bounds = (min(s.kw for s in kept), max(s.kw for s in kept))

    evenings = samples.evening[-EVENINGS:]
    totals = robust([e.kwh for e in evenings])
    usual = [e for e in evenings if e.kwh in totals]
    profile: dict[int, float] = {}
    for hour in sorted({h for e in usual for h in e.kw}):
        values = [e.kw[hour] for e in usual if hour in e.kw]
        profile[hour] = sum(values) / len(values)

    return HouseModel(
        cooling_k=_learnt([s.k for s in samples.cooling]),
        rate=_learnt([s.rate for s in relaunch]),
        kwh_per_c=_learnt([s.kwh_per_c for s in relaunch if s.kwh_per_c is not None]),
        draw=draw,
        draw_slope=slope,
        draw_outdoor=mid,
        draw_bounds=bounds,
        evening=profile,
        evenings=len(usual),
    )


@dataclass(frozen=True)
class Learned:
    """What the early return reads: the model, the heating, the outdoor temperature now."""

    model: HouseModel
    appliance_id: str | None
    outdoor_c: float | None


# --- The preheat ----------------------------------------------------------


def preheat_target(
    k: float | None,
    normal_c: float,
    floor_c: float,
    max_c: float,
    outdoor_c: float | None,
    hours: float,
) -> float | None:
    """The setpoint to reach by the start of the shed day; None: no preheat.

    Enough for the house to reach its floor no earlier than the end of the
    peak hours, as it cools by k (per hour, per °C warmer than outside), up to
    `max_c`. Without k or the outdoor temperature, `max_c`.
    """
    if max_c <= normal_c:
        return None
    if k is None or outdoor_c is None:
        return max_c
    gap = floor_c - outdoor_c
    if gap <= 0:
        # Never as cold as the floor: nothing to store.
        return None
    needed = outdoor_c + gap * math.exp(k * hours)
    if needed <= normal_c:
        return None
    return min(max_c, math.ceil(needed / SETPOINT_STEP) * SETPOINT_STEP)


def preheat_start(
    end: datetime,
    indoor_c: float | None,
    target: float,
    rate: float | None,
    not_before: datetime | None = None,
) -> datetime:
    """When the preheat must start to reach `target` by `end`, not before `not_before`."""
    speed = rate if rate and rate > 0 else DEFAULT_RATE
    if indoor_c is None:
        # Unknown: as if 1.5 °C were to gain.
        needed = timedelta(hours=1.5 / speed)
    else:
        needed = timedelta(hours=max(0.0, target - indoor_c) / speed)
    start = end - max(PRELEAST, needed) - PRESLACK
    return max(start, not_before) if not_before is not None else start


def night_time(at: time, night_start: datetime, night_end: datetime) -> datetime:
    """A time of the night, as the moment it falls on between its start and its end."""
    on_end_day = datetime.combine(night_end.date(), at, night_end.tzinfo)
    if night_start <= on_end_day < night_end:
        return on_end_day
    return datetime.combine(night_start.date(), at, night_start.tzinfo)
