"""Compare the plan with what actually happened.

Pure Python, no Home Assistant import, like the planner.

When the off-peak hours start, the plan's forecast for the next Tempo day is
frozen. Once that day is over, it is reviewed against the house meter and the
battery level recorded during the night before it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from enum import StrEnum
from typing import Any

from .forecast import only_blue
from .planner import Color, Plan, Settings, parse_color

# A rise of the battery level this large during the night means a grid charge.
CHARGED_POINTS = 5.0
# Reviews averaged in the summaries.
SUMMARY_DAYS = 14


class BatteryOutcome(StrEnum):
    """The planner's decision for a night against what the battery did."""

    AGREED_CHARGE = "agreed_charge"
    AGREED_IDLE = "agreed_idle"
    PLANNER_ONLY = "planner_only"
    BATTERY_ONLY = "battery_only"
    # Charged as planned, then given back before the morning: back near its start.
    CHARGE_SPENT = "charge_spent"


@dataclass(frozen=True)
class Forecast:
    """What the plan expected for a Tempo day, frozen when its night started."""

    day: date
    color: Color
    peak_load_kwh: float
    battery_charge: bool
    battery_target_pct: float | None
    # The car's slot during the night before the day, and its grid energy.
    car_start: datetime | None = None
    car_end: datetime | None = None
    car_energy_kwh: float = 0.0

    @classmethod
    def from_plan(cls, plan: Plan) -> Forecast:
        return cls(
            day=plan.night_end.date(),
            color=plan.tomorrow,
            peak_load_kwh=plan.peak_load_kwh,
            battery_charge=plan.battery is not None,
            battery_target_pct=plan.battery_target_pct,
            car_start=plan.car.start if plan.car else None,
            car_end=plan.car.end if plan.car else None,
            car_energy_kwh=plan.car_energy_kwh,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "color": str(self.color),
            "peak_load_kwh": self.peak_load_kwh,
            "battery_charge": self.battery_charge,
            "battery_target_pct": self.battery_target_pct,
            "car_start": _iso(self.car_start),
            "car_end": _iso(self.car_end),
            "car_energy_kwh": self.car_energy_kwh,
        }

    @classmethod
    def from_dict(cls, day: date, data: dict[str, Any]) -> Forecast:
        return cls(
            day=day,
            color=parse_color(data.get("color")),
            peak_load_kwh=data["peak_load_kwh"],
            battery_charge=data["battery_charge"],
            battery_target_pct=data.get("battery_target_pct"),
            car_start=_instant(data.get("car_start")),
            car_end=_instant(data.get("car_end")),
            car_energy_kwh=data.get("car_energy_kwh", 0.0),
        )


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _instant(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


@dataclass(frozen=True)
class ProbableEntry:
    """A probable colour forecast for a Tempo day, from when it was first seen."""

    at: datetime
    color: Color
    # As forecast.Probable: "rte", "weather", "pp" or "rte_published".
    source: str
    value: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "at": self.at.isoformat(),
            "color": str(self.color),
            "source": self.source,
            "value": self.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProbableEntry:
        return cls(
            at=datetime.fromisoformat(data["at"]),
            color=parse_color(data.get("color")),
            source=str(data.get("source", "")),
            value=data.get("value"),
        )


def note_probable(
    history: dict[date, list[ProbableEntry]],
    found: dict[date, ProbableEntry],
    oldest: date,
) -> bool:
    """Add each day's forecast when its colour or source changed; drop days before `oldest`.

    True when anything changed.
    """
    changed = False
    for day, entry in sorted(found.items()):
        entries = history.setdefault(day, [])
        last = entries[-1] if entries else None
        if last is not None and (last.color, last.source) == (entry.color, entry.source):
            continue
        entries.append(entry)
        changed = True
    for day in [d for d in history if d < oldest]:
        del history[day]
        changed = True
    return changed


# The forecasts a colour's review compares: the model's, from RTE's consumption
# forecast or the weather. A PP signal or the published colour is RTE saying it,
# no forecast.
FORECAST_SOURCES = ("rte", "weather")
# Days whose forecast is reviewed, and how many it takes for a share.
ACCURACY_DAYS = 30
ACCURACY_MINIMUM = 7


@dataclass(frozen=True)
class ColorAccuracy:
    """The colours forecast the day before, against the colours RTE gave."""

    days: int = 0
    right: int = 0
    # By the colour RTE gave: how many days, how many forecast right.
    by_color: dict[Color, tuple[int, int]] = field(default_factory=dict)
    # The days forecast wrong, oldest first: the day, the forecast, the colour.
    misses: tuple[tuple[date, Color, Color], ...] = ()
    # Days left out: they could only be blue (a Sunday, no red nor white left).
    only_blue: int = 0
    minimum: int = ACCURACY_MINIMUM

    @property
    def right_pct(self) -> int | None:
        if self.days < self.minimum:
            return None
        return round(100 * self.right / self.days)


def day_before_forecast(
    entries: list[ProbableEntry], day: date, settings: Settings, tz: tzinfo
) -> Color | None:
    """The model's colour for `day` as the Tempo day before it started (06:00 the day before).

    Then, RTE has published neither that colour (around 11:00 the day before)
    nor, for a red day, its PP signal of the day before last for long: the last
    forecast of the model before that time is the one reviewed.
    """
    cutoff = datetime.combine(day - timedelta(days=1), settings.offpeak_end, tz)
    made = [
        e
        for e in entries
        if e.source in FORECAST_SOURCES and e.at < cutoff and e.color is not Color.UNKNOWN
    ]
    return made[-1].color if made else None


def color_accuracy(
    history: dict[date, list[ProbableEntry]],
    colors: dict[date, Color],
    today: date,
    settings: Settings,
    tz: tzinfo,
    days: int = ACCURACY_DAYS,
) -> ColorAccuracy:
    """The last `days` Tempo days, today included, against their forecast of the day before.

    A day that could only be blue is left out: forecast blue, it is right by
    the calendar's rules alone.
    """
    counted = right = skipped = 0
    by_color: dict[Color, tuple[int, int]] = {}
    misses = []
    for day in sorted(history):
        if not today - timedelta(days=days) < day <= today:
            continue
        actual = colors.get(day, Color.UNKNOWN)
        if actual is Color.UNKNOWN:
            continue
        if (forecast := day_before_forecast(history[day], day, settings, tz)) is None:
            continue
        if only_blue(day, colors):
            skipped += 1
            continue
        hit = forecast is actual
        counted += 1
        right += hit
        seen, good = by_color.get(actual, (0, 0))
        by_color[actual] = (seen + 1, good + hit)
        if not hit:
            misses.append((day, forecast, actual))
    return ColorAccuracy(counted, right, by_color, tuple(misses), skipped)


@dataclass(frozen=True)
class CarNight:
    """What the car did during a night."""

    # First start and last stop of charging; None when it did not charge.
    start: datetime | None = None
    end: datetime | None = None
    soc_start: float | None = None
    soc_end: float | None = None
    grid_kwh: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": _iso(self.start),
            "end": _iso(self.end),
            "soc_start": self.soc_start,
            "soc_end": self.soc_end,
            "grid_kwh": self.grid_kwh,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CarNight:
        return cls(
            start=_instant(data.get("start")),
            end=_instant(data.get("end")),
            soc_start=data.get("soc_start"),
            soc_end=data.get("soc_end"),
            grid_kwh=data.get("grid_kwh"),
        )


def charging_span(
    samples: list[tuple[datetime, bool]], start: datetime, end: datetime
) -> tuple[datetime | None, datetime | None]:
    """When charging first started and last stopped during a night.

    `samples` are the recorded charging states in time order, the last one before
    the start included. A charge already running at the start counts from the
    start; one still running at the end, until the end.
    """
    before = [on for at, on in samples if at <= start]
    charging = bool(before and before[-1])
    first = start if charging else None
    last: datetime | None = None
    for at, on in samples:
        if not start < at <= end:
            continue
        if on and not charging:
            first = first or at
        elif charging and not on:
            last = at
        charging = on
    if charging:
        last = end
    return first, last if first else None


def car_night(
    charging: list[tuple[datetime, bool]],
    soc: list[tuple[datetime, float]],
    start: datetime,
    end: datetime,
    settings: Settings,
) -> CarNight | None:
    """The car during a night; None when nothing was recorded."""
    first, last = charging_span(charging, start, end)
    soc_start, _, soc_end = soc_during(soc, start, end)
    if first is None and soc_start is None:
        return None
    grid_kwh = None
    if soc_start is not None and soc_end is not None:
        gained = max(0.0, soc_end - soc_start) / 100 * settings.car_capacity_kwh
        grid_kwh = round(gained / settings.car_efficiency, 2)
    return CarNight(first, last, soc_start, soc_end, grid_kwh)


@dataclass(frozen=True)
class DayReview:
    """A Tempo day once over: the forecast and what was measured."""

    day: date
    color: Color = Color.UNKNOWN
    forecast_kwh: float | None = None
    actual_kwh: float | None = None
    planned_charge: bool | None = None
    # Battery level during the night before the day, %.
    soc_start: float | None = None
    soc_max: float | None = None
    soc_end: float | None = None
    # The car's planned slot and energy, and what it did.
    car_planned_start: datetime | None = None
    car_planned_end: datetime | None = None
    car_planned_kwh: float | None = None
    car: CarNight | None = None

    @property
    def car_start_offset_min(self) -> int | None:
        """Minutes between the planned and the actual start of the car's charge."""
        if self.car is None or self.car.start is None or self.car_planned_start is None:
            return None
        return round((self.car.start - self.car_planned_start).total_seconds() / 60)

    @property
    def error_kwh(self) -> float | None:
        """Forecast minus measured: positive when the forecast was too high."""
        if self.forecast_kwh is None or self.actual_kwh is None:
            return None
        return round(self.forecast_kwh - self.actual_kwh, 2)

    @property
    def battery_charged(self) -> bool | None:
        if self.soc_start is None or self.soc_max is None:
            return None
        return self.soc_max - self.soc_start >= CHARGED_POINTS

    @property
    def battery_outcome(self) -> BatteryOutcome | None:
        charged = self.battery_charged
        if self.planned_charge is None or charged is None:
            return None
        if self.planned_charge:
            if not charged:
                return BatteryOutcome.PLANNER_ONLY
            if self.soc_end is not None and self.soc_end - self.soc_start < CHARGED_POINTS:
                return BatteryOutcome.CHARGE_SPENT
            return BatteryOutcome.AGREED_CHARGE
        return BatteryOutcome.BATTERY_ONLY if charged else BatteryOutcome.AGREED_IDLE

    def to_dict(self) -> dict[str, Any]:
        return {
            "color": str(self.color),
            "forecast_kwh": self.forecast_kwh,
            "actual_kwh": self.actual_kwh,
            "planned_charge": self.planned_charge,
            "soc_start": self.soc_start,
            "soc_max": self.soc_max,
            "soc_end": self.soc_end,
            "car_planned_start": _iso(self.car_planned_start),
            "car_planned_end": _iso(self.car_planned_end),
            "car_planned_kwh": self.car_planned_kwh,
            "car": self.car.to_dict() if self.car else None,
        }

    @classmethod
    def from_dict(cls, day: date, data: dict[str, Any]) -> DayReview:
        return cls(
            day=day,
            color=parse_color(data.get("color")),
            forecast_kwh=data.get("forecast_kwh"),
            actual_kwh=data.get("actual_kwh"),
            planned_charge=data.get("planned_charge"),
            soc_start=data.get("soc_start"),
            soc_max=data.get("soc_max"),
            soc_end=data.get("soc_end"),
            car_planned_start=_instant(data.get("car_planned_start")),
            car_planned_end=_instant(data.get("car_planned_end")),
            car_planned_kwh=data.get("car_planned_kwh"),
            car=CarNight.from_dict(car) if (car := data.get("car")) else None,
        )


@dataclass(frozen=True)
class Summary:
    """The last reviews at a glance."""

    mean_abs_error_kwh: float | None = None
    error_days: int = 0
    agreement_pct: float | None = None
    nights: int = 0


def night_before(day: date, settings: Settings, tz: Any) -> tuple[datetime, datetime]:
    """The off-peak hours that end on the morning of a Tempo day."""
    return (
        datetime.combine(day - timedelta(days=1), settings.offpeak_start, tz),
        datetime.combine(day, settings.offpeak_end, tz),
    )


def soc_during(
    samples: list[tuple[datetime, float]], start: datetime, end: datetime
) -> tuple[float | None, float | None, float | None]:
    """Battery level at the start of a night, at its highest and at its end.

    `samples` are the recorded levels in time order, the last one before the
    start included.
    """
    before = [soc for at, soc in samples if at <= start]
    during = [soc for at, soc in samples if start < at <= end]
    first = before[-1] if before else (during[0] if during else None)
    if first is None:
        return None, None, None
    return first, max([first, *during]), during[-1] if during else first


def review_day(
    day: date,
    forecast: Forecast | None,
    actual_kwh: float | None,
    soc: tuple[float | None, float | None, float | None],
    color: Color | None,
    car: CarNight | None = None,
) -> DayReview | None:
    """Review a Tempo day; None when nothing is known about it."""
    soc_start, soc_max, soc_end = soc
    if forecast is None and actual_kwh is None and soc_start is None and car is None:
        return None
    return DayReview(
        day=day,
        color=color or (forecast.color if forecast else Color.UNKNOWN),
        forecast_kwh=forecast.peak_load_kwh if forecast else None,
        actual_kwh=None if actual_kwh is None else round(actual_kwh, 2),
        planned_charge=forecast.battery_charge if forecast else None,
        soc_start=soc_start,
        soc_max=soc_max,
        soc_end=soc_end,
        car_planned_start=forecast.car_start if forecast else None,
        car_planned_end=forecast.car_end if forecast else None,
        car_planned_kwh=forecast.car_energy_kwh if forecast else None,
        car=car,
    )


def summarize(reviews: list[DayReview], days: int = SUMMARY_DAYS) -> Summary:
    """Mean forecast error and agreement with the battery, over the last reviews."""
    recent = sorted(reviews, key=lambda r: r.day, reverse=True)
    errors = [e for r in recent if (e := r.error_kwh) is not None][:days]
    outcomes = [o for r in recent if (o := r.battery_outcome) is not None][:days]
    # A charge spent before the morning was still made as planned.
    agreed = sum(
        o in (BatteryOutcome.AGREED_CHARGE, BatteryOutcome.AGREED_IDLE, BatteryOutcome.CHARGE_SPENT)
        for o in outcomes
    )
    return Summary(
        mean_abs_error_kwh=round(sum(abs(e) for e in errors) / len(errors), 2) if errors else None,
        error_days=len(errors),
        agreement_pct=round(100 * agreed / len(outcomes)) if outcomes else None,
        nights=len(outcomes),
    )


def car_daily_use(
    reviews: list[DayReview], capacity_kwh: float, days: int = SUMMARY_DAYS, minimum: int = 3
) -> float | None:
    """Energy the car uses a day, from its level in the reviews.

    A day's use is the level at the end of the night before it minus the level
    at the start of the night after it, when both are known. None until
    `minimum` such days are known.
    """
    by_day = {r.day: r.car for r in reviews if r.car is not None}
    uses = []
    for day in sorted(by_day, reverse=True):
        morning = by_day[day].soc_end
        evening = (after := by_day.get(day + timedelta(days=1))) and after.soc_start
        if morning is None or evening is None or evening > morning:
            continue
        uses.append((morning - evening) / 100 * capacity_kwh)
        if len(uses) == days:
            break
    if len(uses) < minimum:
        return None
    return round(sum(uses) / len(uses), 2)
