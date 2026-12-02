"""Energy used per Tempo day, colour and period, what it cost and what was saved.

Pure Python, no Home Assistant import: everything here can be tested on its own.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, fields
from datetime import date, datetime, timedelta

from .planner import DEFAULT_PRICES, Color, Settings, price_key, tempo_day

# The Tempo year starts on 1 September.
SEASON_MONTH = 9


def season_start(day: date) -> date:
    """First Tempo day of the Tempo year a day belongs to."""
    year = day.year if day.month >= SEASON_MONTH else day.year - 1
    return date(year, SEASON_MONTH, 1)


# Days of each colour in a Tempo year; the rest are blue.
QUOTAS = {Color.RED: 22, Color.WHITE: 43}


def days_left(colors: dict[date, Color], today: date, tomorrow: Color) -> dict[Color, int]:
    """Red and white days left in the Tempo year, counted from the colours known.

    Today counts as used, and tomorrow too once its colour is known.
    """
    first = season_start(today)
    known = {d: c for d, c in colors.items() if first <= d <= today}
    known[today] = colors.get(today, Color.UNKNOWN)
    if season_start(next_day := today + timedelta(days=1)) == first:
        known[next_day] = tomorrow
    return {
        color: max(0, quota - sum(1 for c in known.values() if c is color))
        for color, quota in QUOTAS.items()
    }


def is_offpeak(at: datetime, settings: Settings) -> bool:
    return not (settings.offpeak_end <= at.time() < settings.offpeak_start)


@dataclass
class Flows:
    """The energy that went through each meter during a period, in kWh."""

    grid: float = 0.0  # drawn from the grid
    export: float = 0.0  # sent to the grid
    solar: float = 0.0  # produced
    charge: float = 0.0  # into the battery
    discharge: float = 0.0  # out of the battery
    avoided: float = 0.0  # not drawn thanks to the shedding (estimated)
    car: float = 0.0  # into the car


@dataclass
class Period:
    """A Tempo day's off-peak or peak hours."""

    # Drawn from the grid, and its price: what is billed.
    kwh: float = 0.0
    eur: float = 0.0
    # Solar used by the house as it was produced, and the purchase it avoided.
    solar_kwh: float = 0.0
    solar_eur: float = 0.0
    # Given back by the battery, and its gain: the purchase it avoided less what
    # the energy cost when it was charged.
    battery_kwh: float = 0.0
    battery_eur: float = 0.0
    # Of the energy drawn, what went into the battery and into the car, and its price.
    charge_kwh: float = 0.0
    charge_eur: float = 0.0
    car_kwh: float = 0.0
    car_eur: float = 0.0
    # Sent to the grid, and what it was sold for.
    export_kwh: float = 0.0
    export_eur: float = 0.0
    # Not drawn thanks to the shedding, and its price (estimated).
    shed_kwh: float = 0.0
    shed_eur: float = 0.0


@dataclass
class DayEnergy:
    """What a Tempo day used, off-peak and peak."""

    day: date
    color: Color
    offpeak: Period = field(default_factory=Period)
    peak: Period = field(default_factory=Period)

    def to_dict(self) -> dict[str, str | float]:
        result: dict[str, str | float] = {"day": self.day.isoformat(), "color": str(self.color)}
        for name, period in (("offpeak", self.offpeak), ("peak", self.peak)):
            for f in fields(Period):
                value = getattr(period, f.name)
                digits = 4 if f.name.endswith("eur") else 3
                # "offpeak_kwh", "offpeak_solar_eur"…
                key = f"{name}_{f.name}"
                result[key] = round(value, digits)
        return result


class Battery:
    """What the energy in the battery cost, charge after charge.

    A charge from the grid costs its price at that hour; one from solar, the
    sale it gave up. The losses are paid on the way in. Energy found in the
    battery before anything was counted costs the cheapest off-peak price.
    """

    def __init__(self, settings: Settings, prices: dict[str, float]) -> None:
        self._efficiency = settings.battery_efficiency or 1.0
        self._capacity = settings.battery_capacity_kwh
        self._kwh = 0.0
        self._eur = 0.0
        self._fallback = (
            prices.get("blue_offpeak", DEFAULT_PRICES["blue_offpeak"]) / self._efficiency
        )

    def charge(self, kwh: float, unit_eur: float) -> None:
        self._kwh += kwh * self._efficiency
        self._eur += kwh * unit_eur
        if self._capacity and self._kwh > self._capacity:
            # More than it holds: the efficiency or a meter is off; keep the mean cost.
            self._eur *= self._capacity / self._kwh
            self._kwh = self._capacity

    def discharge(self, kwh: float) -> float:
        """What the energy given back had cost."""
        taken = min(kwh, self._kwh)
        unit = self._eur / self._kwh if self._kwh > 0 else self._fallback
        self._kwh -= taken
        self._eur -= taken * unit
        return taken * unit + (kwh - taken) * self._fallback


@dataclass
class HourEnergy:
    """What an hour used, in the colour of its Tempo day and in its period."""

    start: datetime
    day: date
    color: Color
    offpeak: bool
    energy: Period = field(default_factory=Period)

    def to_dict(self) -> dict[str, str | float | bool]:
        result: dict[str, str | float | bool] = {
            "start": self.start.isoformat(),
            "color": str(self.color),
            "offpeak": self.offpeak,
        }
        for f in fields(Period):
            digits = 4 if f.name.endswith("eur") else 3
            result[f.name] = round(getattr(self.energy, f.name), digits)
        return result


def energy_by_hour(
    rows: list[tuple[datetime, Flows]],
    color_of: Callable[[date], Color],
    settings: Settings,
    prices: dict[str, float],
) -> list[HourEnergy]:
    """Each hour's energy, priced, in time order.

    `rows` are the flows during periods (an hour, five minutes) that start at
    the given local time, in time order; a period counts in its hour. A day of
    unknown colour is priced as white. A price missing from `prices` is the
    default one.

    Within a period, the solar not sent to the grid charges the battery first,
    the house gets the rest; the grid charges the battery with what solar did
    not give it, and the car with what it gave besides.
    """
    resale = settings.resale_eur_kwh
    battery = Battery(settings, prices)
    colors: dict[date, Color] = {}
    hours: dict[datetime, HourEnergy] = {}
    for start, flows in rows:
        hour_start = start.replace(minute=0, second=0, microsecond=0)
        if (hour := hours.get(hour_start)) is None:
            day = tempo_day(hour_start, settings)
            if day not in colors:
                colors[day] = color_of(day)
            hour = hours[hour_start] = HourEnergy(
                hour_start, day, colors[day], is_offpeak(hour_start, settings)
            )
        key = price_key(hour.color, hour.offpeak)
        price = prices.get(key, DEFAULT_PRICES[key])
        period = hour.energy

        # A meter that went back (a reset) counts as nothing.
        grid, export, solar, charge, discharge = (
            max(0.0, v)
            for v in (flows.grid, flows.export, flows.solar, flows.charge, flows.discharge)
        )
        spare = max(0.0, solar - export)
        from_solar = min(charge, spare)
        from_grid = min(charge - from_solar, grid)
        # The car takes from what the grid gave besides the battery.
        car = min(max(0.0, flows.car), grid - from_grid)

        period.kwh += grid
        period.eur += grid * price
        period.solar_kwh += spare - from_solar
        period.solar_eur += (spare - from_solar) * price
        period.charge_kwh += from_grid
        period.charge_eur += from_grid * price
        period.car_kwh += car
        period.car_eur += car * price
        period.export_kwh += export
        period.export_eur += export * resale
        if flows.avoided > 0:
            period.shed_kwh += flows.avoided
            period.shed_eur += flows.avoided * price
        if from_solar:
            battery.charge(from_solar, resale)
        if from_grid:
            battery.charge(from_grid, price)
        if discharge:
            period.battery_kwh += discharge
            period.battery_eur += discharge * price - battery.discharge(discharge)
    return [hours[h] for h in sorted(hours)]


def energy_by_day(hours: list[HourEnergy]) -> list[DayEnergy]:
    """The hours added up by Tempo day and period, in day order."""
    days: dict[date, DayEnergy] = {}
    for hour in hours:
        if (found := days.get(hour.day)) is None:
            found = days[hour.day] = DayEnergy(hour.day, hour.color)
        period = found.offpeak if hour.offpeak else found.peak
        for f in fields(Period):
            setattr(period, f.name, getattr(period, f.name) + getattr(hour.energy, f.name))
    return [days[d] for d in sorted(days)]


def add_flows(
    **meters: list[list[tuple[datetime, float]]],
) -> list[tuple[datetime, Flows]]:
    """Each meter's periods added into flows, period by period.

    `meters` maps a field of Flows to the rows of one or more meters (a grid
    with two import meters adds them up).
    """
    total: dict[datetime, Flows] = {}
    for name, series in meters.items():
        for rows in series:
            for start, kwh in rows:
                flows = total.setdefault(start, Flows())
                setattr(flows, name, getattr(flows, name) + kwh)
    return sorted(total.items(), key=lambda item: item[0])


HOUR = timedelta(hours=1)


def avoided_kw(
    start: datetime,
    end: datetime,
    means: dict[datetime, float],
    switched_off: bool,
    fallback_kw: float | None,
) -> float:
    """What a shedding spared, in kW: an estimate.

    Before: the appliance's mean power over the hour before the shedding
    started, else its set power. During: nothing when it is switched off,
    else its mean power over the hours shed, else half of before. `means` are
    the appliance's hourly mean powers, by the start of their hour.
    """
    hour = start.replace(minute=0, second=0, microsecond=0)
    before = means.get(hour - HOUR)
    if before is None:
        before = fallback_kw or 0.0
    if switched_off:
        return max(0.0, before)
    seconds = known = 0.0
    while hour < end:
        overlap = (min(hour + HOUR, end) - max(hour, start)).total_seconds()
        if (mean := means.get(hour)) is not None and overlap > 0:
            seconds += overlap
            known += mean * overlap
        hour += HOUR
    during = known / seconds if seconds else before / 2
    return max(0.0, before - during)


def spread_by_hour(spells: list[tuple[datetime, datetime, float]]) -> list[tuple[datetime, float]]:
    """The energy of spells at a steady power (start, end, kW), hour by hour, in kWh."""
    total: dict[datetime, float] = {}
    for start, end, kw in spells:
        if kw <= 0:
            continue
        hour = start.replace(minute=0, second=0, microsecond=0)
        while hour < end:
            overlap = (min(hour + HOUR, end) - max(hour, start)).total_seconds()
            if overlap > 0:
                total[hour] = total.get(hour, 0.0) + kw * overlap / 3600
            hour += HOUR
    return sorted(total.items())
