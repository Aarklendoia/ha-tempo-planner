"""The probable colour of the Tempo days to come, from the weather forecast.

Pure Python, no Home Assistant import: everything here can be tested on its own.

RTE picks a colour from France's consumption, which follows the temperature:
the colder the day, the likelier white, then red. The thresholds rise as the
season goes on and with the days left to place, as in RTE's method. They were
fitted on the seasons 2022-2023 to 2025-2026, from the mean temperature of ten
large French cities: about four winter days in five right, when the
temperature is known (always blue: three in five). A local forecast is shifted
by how much warmer the house is than that mean.

RTE's forecast of the consumption, less the wind production estimated from the
wind forecast (see rte_forecast.py), does better: about 83 % right instead of
78 % on the same winters, held out season by season.

Only an estimate: the colour of a day is RTE's, known the day before.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta

from .energy import QUOTAS, season_start
from .planner import Color

# Half the gap between a winter day's high and low in France, in °C: the mean
# of a forecast that gives only the high.
HALF_RANGE = 3.0

# Days ahead estimated, today being 0: as far as the weather forecasts go well.
HORIZON = 6


@dataclass(frozen=True)
class Thresholds:
    """Mean temperatures below which a day turns white, or red, in °C.

    Each is `base + per_100_days * day / 100 + per_stock * share left`, the day
    counted from 1 September and the share left that of the season's quota.
    """

    red_base: float = -2.5
    red_per_100_days: float = 5.5
    red_per_stock: float = 1.0
    white_base: float = 3.0
    white_per_100_days: float = 3.0
    white_per_stock: float = 1.0

    def red(self, day: date, reds_left: int) -> float:
        return (
            self.red_base
            + self.red_per_100_days * _season_day(day) / 100
            + self.red_per_stock * reds_left / QUOTAS[Color.RED]
        )

    def white(self, day: date, reds_left: int, whites_left: int) -> float:
        quota = QUOTAS[Color.RED] + QUOTAS[Color.WHITE]
        return (
            self.white_base
            + self.white_per_100_days * _season_day(day) / 100
            + self.white_per_stock * (reds_left + whites_left) / quota
        )


@dataclass(frozen=True)
class NetThresholds:
    """France's mean net consumption above which a day turns white, or red, in GW.

    Each is `base - per_100_days * day / 100 - per_stock * share left`, as for
    the temperatures; fitted the same way, on RTE's eCO2mix consumption less
    the wind production estimated from the wind (see rte_forecast.WindModel).
    """

    red_base: float = 67.0
    red_per_100_days: float = 3.0
    red_per_stock: float = 2.0
    white_base: float = 60.0
    white_per_100_days: float = 3.0
    white_per_stock: float = 2.0

    def red(self, day: date, reds_left: int) -> float:
        return (
            self.red_base
            - self.red_per_100_days * _season_day(day) / 100
            - self.red_per_stock * reds_left / QUOTAS[Color.RED]
        )

    def white(self, day: date, reds_left: int, whites_left: int) -> float:
        quota = QUOTAS[Color.RED] + QUOTAS[Color.WHITE]
        return (
            self.white_base
            - self.white_per_100_days * _season_day(day) / 100
            - self.white_per_stock * (reds_left + whites_left) / quota
        )


def _season_day(day: date) -> int:
    """1 on 1 September."""
    return (day - season_start(day)).days + 1


def _easter(year: int) -> date:
    """Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month, day = divmod(h + l_ - 7 * m + 114, 31)
    return date(year, month, day + 1)


def holidays(year: int) -> set[date]:
    """France's public holidays."""
    easter = _easter(year)
    return {
        date(year, 1, 1),
        easter + timedelta(days=1),
        date(year, 5, 1),
        date(year, 5, 8),
        easter + timedelta(days=39),
        easter + timedelta(days=50),
        date(year, 7, 14),
        date(year, 8, 15),
        date(year, 11, 1),
        date(year, 11, 11),
        date(year, 12, 25),
    }


def red_allowed(day: date) -> bool:
    """Red: a weekday from November to March, not a holiday."""
    return (
        (day.month >= 11 or day.month <= 3) and day.weekday() < 5 and day not in holidays(day.year)
    )


def white_allowed(day: date) -> bool:
    """White: any day but Sunday."""
    return day.weekday() != 6


def left_before(colors: Mapping[date, Color], day: date) -> dict[Color, int]:
    """Red and white days left as `day` starts, from the colours known before it in its year."""
    first = season_start(day)
    used = [c for d, c in colors.items() if first <= d < day]
    return {color: max(0, quota - used.count(color)) for color, quota in QUOTAS.items()}


def only_blue(day: date, colors: Mapping[date, Color]) -> bool:
    """Whether `day` could only be blue: no red nor white allowed on it, or none left."""
    left = left_before(colors, day)
    red = red_allowed(day) and left[Color.RED] > 0
    white = white_allowed(day) and left[Color.WHITE] > 0
    return not (red or white)


def estimate(
    temperature: float,
    day: date,
    reds_left: int,
    whites_left: int,
    thresholds: Thresholds = Thresholds(),
) -> Color:
    """The likely colour of a day of that mean temperature, by RTE's rules.

    Red is weighed on its own: late in a season with many red days left, its
    threshold passes white's.
    """
    if red_allowed(day) and reds_left > 0 and temperature < thresholds.red(day, reds_left):
        return Color.RED
    if (
        white_allowed(day)
        and whites_left > 0
        and temperature < thresholds.white(day, reds_left, whites_left)
    ):
        return Color.WHITE
    return Color.BLUE


def estimate_net(
    net: float,
    day: date,
    reds_left: int,
    whites_left: int,
    thresholds: NetThresholds = NetThresholds(),
) -> Color:
    """The likely colour of a day of that net consumption, in GW, by RTE's rules."""
    if red_allowed(day) and reds_left > 0 and net > thresholds.red(day, reds_left):
        return Color.RED
    if (
        white_allowed(day)
        and whites_left > 0
        and net > thresholds.white(day, reds_left, whites_left)
    ):
        return Color.WHITE
    return Color.BLUE


@dataclass(frozen=True)
class Probable:
    """The probable colour of a day, and what it was read from."""

    color: Color
    # "rte": RTE's net consumption; "weather": the temperature; "pp": RTE's PP
    # signal; "rte_published": the colour RTE gave.
    source: str
    # The net consumption in GW, or the mean temperature in °C less the offset,
    # with the day's white and red thresholds; None where they do not apply.
    value: float | None = None
    white: float | None = None
    red: float | None = None


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def probable_days(
    temperatures: Mapping[date, float],
    known: Mapping[date, Color],
    pp: Mapping[date, bool],
    today: date,
    reds_left: int,
    whites_left: int,
    offset: float = 0.0,
    thresholds: Thresholds = Thresholds(),
    net: Mapping[date, float] | None = None,
) -> dict[date, Probable]:
    """The probable colour of each day ahead whose colour is not known yet.

    `known` holds the colours RTE gave (today's, tomorrow's), already counted in
    the days left; `pp` RTE's PP signals: a PP day is red, any other one not.
    `offset` is how much warmer than France's mean the temperatures are. `net`,
    RTE's forecast of the net consumption in GW, wins over the temperature on
    the days it covers. Each day estimated uses up its colour for the next ones.
    """
    found: dict[date, Probable] = {}
    for ahead in range(1, HORIZON + 1):
        day = today + timedelta(days=ahead)
        if day == season_start(day):
            # A new Tempo year: its whole quota to place.
            reds_left, whites_left = QUOTAS[Color.RED], QUOTAS[Color.WHITE]
        if known.get(day, Color.UNKNOWN) is not Color.UNKNOWN:
            continue
        signal = pp.get(day)
        red_open = red_allowed(day) and reds_left > 0
        white_open = white_allowed(day) and whites_left > 0
        if signal and reds_left > 0:
            probable = Probable(Color.RED, "pp")
        else:
            if net is not None and day in net:
                net_thresholds = NetThresholds()
                color = estimate_net(net[day], day, reds_left, whites_left)
                probable = Probable(
                    color,
                    "rte",
                    _rounded(net[day]),
                    _rounded(net_thresholds.white(day, reds_left, whites_left))
                    if white_open
                    else None,
                    _rounded(net_thresholds.red(day, reds_left)) if red_open else None,
                )
            elif (temperature := temperatures.get(day)) is not None:
                color = estimate(temperature - offset, day, reds_left, whites_left, thresholds)
                probable = Probable(
                    color,
                    "weather",
                    _rounded(temperature - offset),
                    _rounded(thresholds.white(day, reds_left, whites_left)) if white_open else None,
                    _rounded(thresholds.red(day, reds_left)) if red_open else None,
                )
            else:
                # No forecast that far: nothing further either.
                break
            if color is Color.RED and signal is False:
                # RTE says it is not a peak day: white at most.
                color = Color.WHITE if whites_left > 0 else Color.BLUE
                probable = replace(probable, color=color)
        if probable.color is Color.RED:
            reds_left -= 1
        elif probable.color is Color.WHITE:
            whites_left -= 1
        found[day] = probable
    return found


def probable_colors(
    temperatures: Mapping[date, float],
    known: Mapping[date, Color],
    pp: Mapping[date, bool],
    today: date,
    reds_left: int,
    whites_left: int,
    offset: float = 0.0,
    thresholds: Thresholds = Thresholds(),
    net: Mapping[date, float] | None = None,
) -> dict[date, Color]:
    """The probable colours alone, see probable_days."""
    found = probable_days(
        temperatures, known, pp, today, reds_left, whites_left, offset, thresholds, net
    )
    return {day: probable.color for day, probable in found.items()}


def daily_means(forecast: list[dict]) -> dict[date, float]:
    """Mean temperature of each day of a daily weather forecast, by local day.

    Each entry has the day's `datetime` already as a local date (YYYY-MM-DD
    first), its `temperature` (the high) and, often, its `templow`; without it,
    the mean is taken a typical half range below the high.
    """
    means: dict[date, float] = {}
    for entry in forecast:
        try:
            day = date.fromisoformat(str(entry["datetime"])[:10])
            high = float(entry["temperature"])
        except (KeyError, TypeError, ValueError):
            continue
        try:
            low = float(entry["templow"])
        except (KeyError, TypeError, ValueError):
            low = high - 2 * HALF_RANGE
        means.setdefault(day, (high + low) / 2)
    return means
