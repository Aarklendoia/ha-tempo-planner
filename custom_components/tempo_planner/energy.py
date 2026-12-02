"""Energy used per Tempo day, colour and period, and what it cost.

Pure Python, no Home Assistant import: everything here can be tested on its own.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from .planner import DEFAULT_PRICES, Color, Settings, price_key, tempo_day

# The Tempo year starts on 1 September.
SEASON_MONTH = 9


def season_start(day: date) -> date:
    """First Tempo day of the Tempo year a day belongs to."""
    year = day.year if day.month >= SEASON_MONTH else day.year - 1
    return date(year, SEASON_MONTH, 1)


def is_offpeak(at: datetime, settings: Settings) -> bool:
    return not (settings.offpeak_end <= at.time() < settings.offpeak_start)


@dataclass
class DayEnergy:
    """What a Tempo day used, off-peak and peak, in kWh and euros."""

    day: date
    color: Color
    offpeak_kwh: float = 0.0
    peak_kwh: float = 0.0
    offpeak_eur: float = 0.0
    peak_eur: float = 0.0

    def to_dict(self) -> dict[str, str | float]:
        return {
            "day": self.day.isoformat(),
            "color": str(self.color),
            "offpeak_kwh": round(self.offpeak_kwh, 3),
            "peak_kwh": round(self.peak_kwh, 3),
            "offpeak_eur": round(self.offpeak_eur, 4),
            "peak_eur": round(self.peak_eur, 4),
        }


def energy_by_day(
    rows: list[tuple[datetime, float]],
    color_of: Callable[[date], Color],
    settings: Settings,
    prices: dict[str, float],
) -> list[DayEnergy]:
    """Each Tempo day's energy, split by period and priced, in day order.

    `rows` are the energy used during periods (an hour, five minutes) that start
    at the given local time; a period is counted in the period and the Tempo day
    of its start. A day of unknown colour is priced as white. A price missing
    from `prices` is the default one.
    """
    days: dict[date, DayEnergy] = {}
    for start, kwh in rows:
        if kwh is None or kwh <= 0:
            # Nothing used, or a meter that went back (a reset).
            continue
        day = tempo_day(start, settings)
        if (found := days.get(day)) is None:
            found = days[day] = DayEnergy(day, color_of(day))
        offpeak = is_offpeak(start, settings)
        key = price_key(found.color, offpeak)
        eur = kwh * prices.get(key, DEFAULT_PRICES[key])
        if offpeak:
            found.offpeak_kwh += kwh
            found.offpeak_eur += eur
        else:
            found.peak_kwh += kwh
            found.peak_eur += eur
    return [days[d] for d in sorted(days)]


def add_rows(
    *series: list[tuple[datetime, float]],
) -> list[tuple[datetime, float]]:
    """Several meters added period by period (a grid with two import meters)."""
    total: dict[datetime, float] = {}
    for rows in series:
        for start, kwh in rows:
            total[start] = total.get(start, 0.0) + kwh
    return sorted(total.items())
