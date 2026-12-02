"""Energy per Tempo day, colour and period, without Home Assistant."""

from datetime import date, datetime

from custom_components.tempo_planner.energy import add_rows, energy_by_day, season_start
from custom_components.tempo_planner.planner import DEFAULT_PRICES, Color, Settings

from .conftest import PARIS


def at(day: int, hour: int) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=PARIS)


def test_season_start():
    assert season_start(date(2026, 9, 1)) == date(2026, 9, 1)
    assert season_start(date(2026, 12, 2)) == date(2026, 9, 1)
    assert season_start(date(2027, 8, 31)) == date(2026, 9, 1)


def test_energy_by_day():
    colors = {date(2026, 11, 21): Color.RED, date(2026, 11, 22): Color.BLUE}
    prices = {"red_offpeak": 0.2, "blue_peak": 0.15, "blue_offpeak": 0.1}
    rows = [
        (at(22, 5), 1.0),  # the end of the red day's night
        (at(22, 6), 2.0),  # the blue day starts: peak
        (at(22, 21), 3.0),
        (at(22, 22), 4.0),  # its night
        (at(23, 5), 0.5),
        (at(23, 6), -1.0),  # a meter reset: left out
        (at(23, 7), 0.0),
    ]
    days = energy_by_day(rows, lambda d: colors.get(d, Color.UNKNOWN), Settings(), prices)
    assert [d.to_dict() for d in days] == [
        {
            "day": "2026-11-21",
            "color": "red",
            "offpeak_kwh": 1.0,
            "peak_kwh": 0.0,
            "offpeak_eur": 0.2,
            "peak_eur": 0.0,
        },
        {
            "day": "2026-11-22",
            "color": "blue",
            "offpeak_kwh": 4.5,
            "peak_kwh": 5.0,
            "offpeak_eur": 0.45,
            "peak_eur": 0.75,
        },
    ]


def test_unknown_days_are_priced_as_white():
    days = energy_by_day([(at(22, 12), 2.0)], lambda d: Color.UNKNOWN, Settings(), {})
    assert days[0].color is Color.UNKNOWN
    assert days[0].peak_eur == 2.0 * DEFAULT_PRICES["white_peak"]


def test_add_rows():
    assert add_rows([(at(22, 6), 1.0), (at(22, 7), 2.0)], [(at(22, 7), 0.5)]) == [
        (at(22, 6), 1.0),
        (at(22, 7), 2.5),
    ]
