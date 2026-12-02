"""Energy per Tempo day, colour and period, without Home Assistant."""

from datetime import date, datetime

import pytest

from custom_components.tempo_planner.energy import (
    Battery,
    Flows,
    add_flows,
    avoided_kw,
    days_left,
    energy_by_day,
    energy_by_hour,
    season_start,
    spread_by_hour,
)
from custom_components.tempo_planner.planner import DEFAULT_PRICES, Color, Settings

from .conftest import PARIS

COLORS = {date(2026, 11, 21): Color.RED, date(2026, 11, 22): Color.BLUE}


def at(day: int, hour: int) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=PARIS)


def color_of(day: date) -> Color:
    return {**COLORS, date(2026, 11, 23): Color.RED}.get(day, Color.UNKNOWN)


def test_season_start():
    assert season_start(date(2026, 9, 1)) == date(2026, 9, 1)
    assert season_start(date(2026, 12, 2)) == date(2026, 9, 1)
    assert season_start(date(2027, 8, 31)) == date(2026, 9, 1)


def test_grid_by_day_and_period():
    prices = {"red_offpeak": 0.2, "blue_peak": 0.15, "blue_offpeak": 0.1}
    rows = [
        (at(22, 5), Flows(grid=1.0)),  # the end of the red day's night
        (at(22, 6), Flows(grid=2.0)),  # the blue day starts: peak
        (at(22, 21), Flows(grid=3.0)),
        (at(22, 22), Flows(grid=4.0)),  # its night
        (at(23, 5), Flows(grid=0.5)),
        (at(23, 6), Flows(grid=-1.0)),  # a meter reset: left out
    ]
    days = {d.day.day: d for d in energy_by_day(energy_by_hour(rows, color_of, Settings(), prices))}
    assert days[21].color is Color.RED
    assert (days[21].offpeak.kwh, days[21].offpeak.eur) == (1.0, 0.2)
    assert days[21].peak.kwh == 0
    assert days[22].offpeak.kwh == 4.5
    assert days[22].offpeak.eur == pytest.approx(0.45)
    assert days[22].peak.kwh == 5.0
    assert days[22].peak.eur == pytest.approx(0.75)
    assert days[23].peak.kwh == 0
    assert days[22].to_dict()["offpeak_kwh"] == 4.5


def test_unknown_days_are_priced_as_white():
    days = energy_by_day(energy_by_hour([(at(25, 12), Flows(grid=2.0))], color_of, Settings(), {}))
    assert days[0].color is Color.UNKNOWN
    assert days[0].peak.eur == 2.0 * DEFAULT_PRICES["white_peak"]


def test_solar_and_battery():
    """Solar and a cheap night fill the battery; a red afternoon empties it."""
    prices = {"blue_peak": 0.15, "blue_offpeak": 0.1, "red_peak": 0.7}
    settings = Settings(battery_efficiency=0.9, resale_eur_kwh=0.04)
    rows = [
        # Noon: 3 kWh of solar, 0.5 sold, 1 into the battery, 1.5 to the house.
        (at(22, 12), Flows(solar=3.0, export=0.5, charge=1.0)),
        # The night: 3 kWh drawn, 2 of them into the battery.
        (at(22, 23), Flows(grid=3.0, charge=2.0)),
        # A red afternoon: 2 kWh given back.
        (at(23, 18), Flows(discharge=2.0)),
    ]
    days = {d.day.day: d for d in energy_by_day(energy_by_hour(rows, color_of, settings, prices))}
    blue = days[22]
    assert blue.peak.solar_kwh == 1.5
    assert blue.peak.solar_eur == pytest.approx(1.5 * 0.15)
    assert blue.peak.export_kwh == 0.5
    assert blue.peak.export_eur == pytest.approx(0.02)
    assert blue.offpeak.kwh == 3.0
    assert blue.offpeak.charge_kwh == 2.0
    assert blue.peak.battery_kwh == 0
    # In the battery: 0.9 kWh of solar given up at 0.04, 1.8 kWh bought at 0.10
    # a kWh drawn: 0.24 € for 2.7 kWh. 2 kWh of it replace red peak hours.
    red = days[23]
    assert red.peak.battery_kwh == 2.0
    assert red.peak.battery_eur == pytest.approx(2 * 0.7 - 2 * 0.24 / 2.7)


def test_battery_found_full_and_overfilled():
    settings = Settings(battery_efficiency=0.9, battery_capacity_kwh=1.0)
    battery = Battery(settings, {"blue_offpeak": 0.09})
    # Nothing counted in it yet: the cheapest off-peak price, losses included.
    assert battery.discharge(1.0) == pytest.approx(0.1)
    # Three times its capacity: kept at the capacity, at the mean cost.
    battery.charge(1.0, 0.1)
    battery.charge(2.0, 0.4)
    assert battery.discharge(1.0) == pytest.approx(0.9 / 2.7)


def test_add_flows():
    flows = add_flows(
        grid=[[(at(22, 6), 1.0), (at(22, 7), 2.0)], [(at(22, 7), 0.5)]],
        solar=[[(at(22, 7), 3.0)]],
    )
    assert flows == [(at(22, 6), Flows(grid=1.0)), (at(22, 7), Flows(grid=2.5, solar=3.0))]


def test_five_minutes_add_up_in_their_hour():
    rows = [
        (at(22, 21), Flows(grid=1.0)),
        (at(22, 22).replace(minute=5), Flows(grid=0.25)),
        (at(22, 22).replace(minute=10), Flows(grid=0.25)),
    ]
    hours = energy_by_hour(rows, color_of, Settings(), {"blue_offpeak": 0.1})
    assert [(h.start.hour, h.offpeak, h.energy.kwh) for h in hours] == [
        (21, False, 1.0),
        (22, True, 0.5),
    ]
    assert hours[1].to_dict()["eur"] == 0.05


def test_avoided_kw():
    means = {at(22, 15): 2.0, at(22, 16): 0.5, at(22, 17): 0.7}
    # Switched off: what it drew the hour before.
    assert avoided_kw(at(22, 16), at(22, 18), means, True, 3.0) == 2.0
    # A reduced mode: less what it still drew.
    assert avoided_kw(at(22, 16), at(22, 18), means, False, 3.0) == pytest.approx(1.4)
    # Nothing measured: its set power; reduced, half of it.
    assert avoided_kw(at(22, 6), at(22, 8), {}, True, 3.0) == 3.0
    assert avoided_kw(at(22, 6), at(22, 8), {}, False, 3.0) == 1.5
    assert avoided_kw(at(22, 6), at(22, 8), {}, True, None) == 0


def test_shedding_is_priced_at_its_hours():
    spells = [(at(23, 21).replace(minute=30), at(23, 23), 2.0)]
    rows = spread_by_hour(spells)
    assert rows == [(at(23, 21), 1.0), (at(23, 22), 2.0)]
    days = energy_by_day(
        energy_by_hour(
            add_flows(avoided=[rows]), color_of, Settings(), {"red_peak": 0.7, "red_offpeak": 0.2}
        )
    )
    red = days[0]
    assert (red.peak.shed_kwh, red.offpeak.shed_kwh) == (1.0, 2.0)
    assert red.peak.shed_eur == pytest.approx(0.7)
    assert red.offpeak.shed_eur == pytest.approx(0.4)


def test_what_the_car_and_the_battery_took():
    """A night: the car and the battery charge, then the battery alone."""
    prices = {"blue_offpeak": 0.1}
    rows = [
        (at(22, 22), Flows(grid=10.0, charge=3.0, car=7.0)),
        (at(22, 23), Flows(grid=4.0, charge=3.0)),
        # The car's meter reads more than was drawn: it gets what is left.
        (at(23, 0), Flows(grid=2.0, charge=1.5, car=1.0)),
    ]
    night = energy_by_day(energy_by_hour(rows, color_of, Settings(), prices))[0].offpeak
    assert night.kwh == 16.0
    assert night.charge_kwh == 7.5
    assert night.charge_eur == pytest.approx(0.75)
    assert night.car_kwh == 7.5
    assert night.car_eur == pytest.approx(0.75)


def test_days_left():
    colors = {
        date(2026, 8, 30): Color.RED,  # the year before
        date(2026, 11, 20): Color.RED,
        date(2026, 11, 21): Color.WHITE,
        date(2026, 11, 22): Color.WHITE,
    }
    # Today white, tomorrow red: both used.
    left = days_left({**colors, date(2026, 11, 23): Color.WHITE}, date(2026, 11, 23), Color.RED)
    assert left == {Color.RED: 20, Color.WHITE: 40}
    # The last day of the year: tomorrow is the next one's.
    assert days_left({}, date(2027, 8, 31), Color.RED) == {Color.RED: 22, Color.WHITE: 43}
