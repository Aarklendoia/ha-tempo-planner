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
    # its charge from the grid cost (a charge from solar cost nothing).
    battery_kwh: float = 0.0
    battery_eur: float = 0.0
    # What the energy given back had cost when it was charged from the grid.
    battery_paid_eur: float = 0.0
    # The sale given up: solar used rather than sold, as it was produced and
    # through the battery, at the resale price. Not paid: shown beside.
    solar_lost_eur: float = 0.0
    battery_lost_eur: float = 0.0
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
class Billed:
    """What the billed meters counted on a day, off-peak and peak, priced.

    Off-peak holds all of a calendar day's off-peak hours, its early ones too.
    """

    offpeak_kwh: float = 0.0
    offpeak_eur: float = 0.0
    peak_kwh: float = 0.0
    peak_eur: float = 0.0

    def add(self, offpeak: bool, kwh: float, price: float) -> None:
        period = "offpeak" if offpeak else "peak"
        setattr(self, f"{period}_kwh", getattr(self, f"{period}_kwh") + kwh)
        setattr(self, f"{period}_eur", getattr(self, f"{period}_eur") + kwh * price)

    def to_dict(self) -> dict[str, float]:
        # "billed_offpeak_kwh"…
        return {
            f"billed_{f.name}": round(getattr(self, f.name), 4 if f.name.endswith("eur") else 3)
            for f in fields(self)
        }


def billed_by_day(
    meters: dict[str, list[tuple[datetime, float]]],
    color_of: Callable[[date], Color],
    settings: Settings,
    prices: dict[str, float],
    calendar: bool = False,
) -> dict[date, Billed]:
    """What the billed meters counted, by Tempo day (or calendar day), priced.

    `meters` maps a register ("blue_peak"…), a period ("offpeak", "peak") or
    "total" to its energy during periods that start at the given local time. A
    register counts in its own colour and period; a period meter, in the colour
    of the Tempo day of its hour; the total, in that colour and in the period
    of its hour. A day is there as soon as a meter has a period in it.
    """
    days: dict[date, Billed] = {}
    for meter, rows in meters.items():
        for start, kwh in rows:
            day = tempo_day(start, settings)
            if meter == "total":
                offpeak = is_offpeak(start, settings)
            elif meter in ("offpeak", "peak"):
                offpeak = meter == "offpeak"
            else:
                offpeak = meter.endswith("_offpeak")
            key = meter if "_" in meter else price_key(color_of(day), offpeak)
            price = prices.get(key, DEFAULT_PRICES[key])
            # A meter that went back (a reset) counts as nothing.
            days.setdefault(start.date() if calendar else day, Billed()).add(
                offpeak, max(0.0, kwh), price
            )
    return dict(sorted(days.items()))


@dataclass
class DayEnergy:
    """What a day used, off-peak and peak.

    A Tempo day by default. A calendar day starts with the end of the night
    of the Tempo day before: those hours are its `early` part, priced in that
    day's colour, `early_color`.
    """

    day: date
    color: Color
    offpeak: Period = field(default_factory=Period)
    peak: Period = field(default_factory=Period)
    early: Period | None = None
    early_color: Color | None = None
    # What the billed meters counted, when they cover the day.
    billed: Billed | None = None

    def to_dict(self) -> dict[str, str | float]:
        result: dict[str, str | float] = {"day": self.day.isoformat(), "color": str(self.color)}
        if self.billed is not None:
            result |= self.billed.to_dict()
        parts = [("offpeak", self.offpeak), ("peak", self.peak)]
        if self.early is not None:
            result["early_color"] = str(self.early_color)
            parts.append(("early", self.early))
        for name, period in parts:
            for f in fields(Period):
                value = getattr(period, f.name)
                digits = 4 if f.name.endswith("eur") else 3
                # "offpeak_kwh", "offpeak_solar_eur"…
                key = f"{name}_{f.name}"
                result[key] = round(value, digits)
        return result


class Battery:
    """What the energy in the battery cost, charge after charge.

    A charge from the grid costs its price at that hour; one from solar costs
    nothing paid, but gives up its sale, kept apart. The losses are paid on the
    way in. Energy found in the battery before anything was counted costs the
    cheapest off-peak price.
    """

    def __init__(self, settings: Settings, prices: dict[str, float]) -> None:
        self._efficiency = settings.battery_efficiency or 1.0
        self._capacity = settings.battery_capacity_kwh
        self._kwh = 0.0
        self._eur = 0.0
        self._lost = 0.0
        self._fallback = (
            prices.get("blue_offpeak", DEFAULT_PRICES["blue_offpeak"]) / self._efficiency
        )

    def charge(self, kwh: float, unit_eur: float, lost_eur: float = 0.0) -> None:
        """`unit_eur` paid a kWh, `lost_eur` a kWh of sale given up."""
        self._kwh += kwh * self._efficiency
        self._eur += kwh * unit_eur
        self._lost += kwh * lost_eur
        if self._capacity and self._kwh > self._capacity:
            # More than it holds: the efficiency or a meter is off; keep the mean cost.
            self._eur *= self._capacity / self._kwh
            self._lost *= self._capacity / self._kwh
            self._kwh = self._capacity

    def discharge(self, kwh: float) -> tuple[float, float]:
        """What the energy given back had cost, paid, and the sale it gave up."""
        taken = min(kwh, self._kwh)
        unit = self._eur / self._kwh if self._kwh > 0 else self._fallback
        lost = self._lost / self._kwh if self._kwh > 0 else 0.0
        self._kwh -= taken
        self._eur -= taken * unit
        self._lost -= taken * lost
        return taken * unit + (kwh - taken) * self._fallback, taken * lost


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
        period.solar_lost_eur += (spare - from_solar) * resale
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
            battery.charge(from_solar, 0.0, resale)
        if from_grid:
            battery.charge(from_grid, price)
        if discharge:
            paid, lost = battery.discharge(discharge)
            period.battery_kwh += discharge
            period.battery_eur += discharge * price - paid
            period.battery_paid_eur += paid
            period.battery_lost_eur += lost
    return [hours[h] for h in sorted(hours)]


def energy_by_day(hours: list[HourEnergy], calendar: bool = False) -> list[DayEnergy]:
    """The hours added up by Tempo day and period, in day order.

    With `calendar`, by calendar day: the hours of the Tempo day before go into
    each day's early part. A day with only those has an unknown colour.
    """
    days: dict[date, DayEnergy] = {}
    for hour in hours:
        key = hour.start.date() if calendar else hour.day
        if (found := days.get(key)) is None:
            found = days[key] = DayEnergy(key, Color.UNKNOWN)
            if calendar:
                found.early = Period()
        if hour.day == key:
            found.color = hour.color
            period = found.offpeak if hour.offpeak else found.peak
        else:
            found.early_color = hour.color
            period = found.early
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


# --- What each device used --------------------------------------------------

# The line for what the house used besides its metered devices.
UNIDENTIFIED = "unidentified"
# Under this, a device's use is left out (kWh).
LEAST_KWH = 0.001


@dataclass(frozen=True)
class Device:
    """A device of the Energy dashboard: its energy meter and its name."""

    id: str
    name: str
    # The meter of the device it is part of: counted within it, not besides.
    parent: str | None = None


# Where the house's energy came from: what it drew from the grid, what the
# battery gave back, and solar used as it was produced.
SOURCES = ("grid", "battery", "solar")


@dataclass
class DeviceUse:
    """What a device used on a Tempo day, and what it was paid.

    Its energy is split, hour by hour, as the house's was: from the grid, at
    the hour's price; from the battery, at what its charge from the grid cost;
    from solar, for nothing. The sale given up, solar used rather than sold,
    is kept apart.
    """

    id: str
    name: str
    parent: str | None = None
    # Drawn from the grid, off-peak and peak, at the price of each hour.
    offpeak_kwh: float = 0.0
    offpeak_eur: float = 0.0
    peak_kwh: float = 0.0
    peak_eur: float = 0.0
    # Given by the battery, at what its charge cost, and by solar, paid nothing.
    offpeak_battery_kwh: float = 0.0
    offpeak_battery_eur: float = 0.0
    peak_battery_kwh: float = 0.0
    peak_battery_eur: float = 0.0
    offpeak_solar_kwh: float = 0.0
    peak_solar_kwh: float = 0.0
    # The sale given up, at the resale price: not paid.
    lost_eur: float = 0.0
    # kWh by part of the day ("offpeak", "peak", and "early" for a calendar
    # day) and by source.
    parts: dict[tuple[str, str], float] = field(default_factory=dict, repr=False, compare=False)
    # A calendar day's early hours, counted in its off-peak ones too: the night
    # before's end, at the Tempo day before's price.
    early_eur: float = field(default=0.0, repr=False, compare=False)

    @property
    def kwh(self) -> float:
        return sum(self.parts.values())

    @property
    def eur(self) -> float:
        """What was paid: the grid's part, and the battery's charge."""
        return self.offpeak_eur + self.peak_eur + self.offpeak_battery_eur + self.peak_battery_eur

    def part_kwh(self, part: str, source: str | None = None) -> float:
        return sum(v for (p, s), v in self.parts.items() if p == part and source in (None, s))

    def add(
        self,
        offpeak: bool,
        kwh: float,
        eur: float,
        part: str | None = None,
        source: str = "grid",
        lost: float = 0.0,
    ) -> None:
        part = part or ("offpeak" if offpeak else "peak")
        self.parts[(part, source)] = self.parts.get((part, source), 0.0) + kwh
        self.lost_eur += lost
        period = "offpeak" if offpeak else "peak"
        if source == "grid":
            if part == "early":
                self.early_eur += eur
            setattr(self, f"{period}_kwh", getattr(self, f"{period}_kwh") + kwh)
            setattr(self, f"{period}_eur", getattr(self, f"{period}_eur") + eur)
            return
        setattr(self, f"{period}_{source}_kwh", getattr(self, f"{period}_{source}_kwh") + kwh)
        if source == "battery":
            setattr(self, f"{period}_battery_eur", getattr(self, f"{period}_battery_eur") + eur)

    def to_dict(self) -> dict[str, str | float | None]:
        result: dict[str, str | float | None] = {
            "id": self.id,
            "name": self.name,
            "parent": self.parent,
        }
        for f in fields(self):
            if f.type in ("float", float) and f.name != "early_eur":
                digits = 4 if f.name.endswith("eur") else 3
                result[f.name] = round(getattr(self, f.name), digits)
        if early := self.part_kwh("early", "grid"):
            result |= {"early_kwh": round(early, 3), "early_eur": round(self.early_eur, 4)}
        return result


def _shares(period: Period | None) -> dict[str, float]:
    """The share of the house's energy each source gave in an hour; all grid unknown."""
    if period is None:
        return {"grid": 1.0}
    took = {
        "grid": max(0.0, period.kwh - period.charge_kwh),
        "battery": max(0.0, period.battery_kwh),
        "solar": max(0.0, period.solar_kwh),
    }
    house = sum(took.values())
    if house <= 0:
        return {"grid": 1.0}
    return {source: kwh / house for source, kwh in took.items() if kwh > 0}


def _source_costs(period: Period | None, source: str, price: float) -> tuple[float, float]:
    """What a kWh from `source` was paid in `period`, and the sale it gave up."""
    if source == "grid":
        return price, 0.0
    if period is None:
        return 0.0, 0.0
    if source == "battery":
        if period.battery_kwh <= 0:
            return 0.0, 0.0
        return (
            period.battery_paid_eur / period.battery_kwh,
            period.battery_lost_eur / period.battery_kwh,
        )
    return 0.0, period.solar_lost_eur / period.solar_kwh if period.solar_kwh > 0 else 0.0


def house_kwh(period: Period) -> float:
    """What the house used in a period: from the grid, solar and the battery."""
    return max(0.0, period.kwh - period.charge_kwh + period.solar_kwh + period.battery_kwh)


def devices_by_day(
    devices: list[Device],
    rows: dict[str, list[tuple[datetime, float]]],
    days: list[DayEnergy],
    settings: Settings,
    prices: dict[str, float],
    calendar: bool = False,
    hours: list[HourEnergy] | None = None,
) -> dict[date, list[DeviceUse]]:
    """What each device used on each of `days`, most expensive first.

    `rows` are each meter's periods, as for the flows. A device's energy is
    split each hour as the house's was, from `hours`: the grid's part at the
    price of the hour's colour and period, the battery's at what its charge
    cost, solar's for nothing (see DeviceUse). Without `hours`, all of it is
    from the grid. What the house used besides its devices comes last, as the
    "unidentified" line; a device within another is not taken off twice. With
    `calendar`, the days are calendar days, as `energy_by_day` gives them: their
    early hours count as off-peak.
    """
    known = {d.id for d in devices}
    by_day = {day.day: day for day in days}
    by_hour = {h.start: h.energy for h in hours or []}
    found: dict[date, dict[str, DeviceUse]] = {}
    for device in devices:
        parent = device.parent if device.parent in known else None
        for start, kwh in rows.get(device.id, []):
            hour = start.replace(minute=0, second=0, microsecond=0)
            tempo = tempo_day(hour, settings)
            day = by_day.get(hour.date() if calendar else tempo)
            if day is None or kwh <= 0:
                continue
            offpeak = is_offpeak(hour, settings)
            early = tempo != day.day
            color = day.early_color if early and day.early_color else day.color
            key = price_key(color, offpeak)
            price = prices.get(key, DEFAULT_PRICES[key])
            use = found.setdefault(day.day, {}).setdefault(
                device.id, DeviceUse(device.id, device.name, parent)
            )
            period = by_hour.get(hour)
            for source, share in _shares(period).items():
                paid, lost = _source_costs(period, source, price)
                part = kwh * share
                use.add(
                    offpeak,
                    part,
                    part * paid,
                    "early" if early else None,
                    source,
                    part * lost,
                )
    result: dict[date, list[DeviceUse]] = {}
    for day in days:
        uses = [u for u in found.get(day.day, {}).values() if u.kwh >= LEAST_KWH]
        rest = DeviceUse(UNIDENTIFIED, UNIDENTIFIED)
        parts = [("offpeak", True, day.offpeak, day.color), ("peak", False, day.peak, day.color)]
        if day.early is not None:
            parts.append(("early", True, day.early, day.early_color or day.color))
        for part, offpeak, period, color in parts:
            key = price_key(color, offpeak)
            price = prices.get(key, DEFAULT_PRICES[key])
            took = (
                {
                    "grid": max(0.0, period.kwh - period.charge_kwh),
                    "battery": period.battery_kwh,
                    "solar": period.solar_kwh,
                }
                if hours is not None
                else {"grid": house_kwh(period)}
            )
            for source, total in took.items():
                metered = sum(u.part_kwh(part, source) for u in uses if u.parent is None)
                if (kwh := total - metered) > 0:
                    paid, lost = _source_costs(period, source, price)
                    rest.add(offpeak, kwh, kwh * paid, part, source, kwh * lost)
        uses.sort(key=lambda u: (-round(u.eur, 4), -u.kwh, u.name))
        if rest.kwh >= LEAST_KWH:
            uses.append(rest)
        result[day.day] = uses
    return result
