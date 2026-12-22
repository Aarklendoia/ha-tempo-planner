"""Energy per Tempo day, colour and period, without Home Assistant."""

from datetime import date, datetime

import pytest

from custom_components.tempo_planner.energy import (
    UNIDENTIFIED,
    Battery,
    Device,
    Flows,
    add_flows,
    avoided_kw,
    billed_by_day,
    days_left,
    devices_by_day,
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


def test_grid_by_calendar_day():
    """Midnight to midnight: the hours before 06:00 are the Tempo day before's."""
    prices = {"red_offpeak": 0.2, "blue_peak": 0.15, "blue_offpeak": 0.1}
    rows = [
        (at(22, 5), Flows(grid=1.0)),  # the red day's night, on the 22nd
        (at(22, 6), Flows(grid=2.0)),
        (at(22, 22), Flows(grid=4.0)),
        (at(23, 1), Flows(grid=0.5)),  # the blue day's night, on the 23rd
    ]
    hours = energy_by_hour(rows, color_of, Settings(), prices)
    days = {d.day.day: d for d in energy_by_day(hours, calendar=True)}
    assert sorted(days) == [22, 23]
    blue = days[22]
    assert (blue.color, blue.early_color) == (Color.BLUE, Color.RED)
    assert blue.early is not None
    assert (blue.early.kwh, blue.early.eur) == (1.0, 0.2)
    assert (blue.peak.kwh, blue.offpeak.kwh) == (2.0, 4.0)
    assert blue.to_dict()["early_color"] == "red"
    assert blue.to_dict()["early_eur"] == 0.2
    # Only its early hours so far: its own colour is not known from them.
    assert days[23].color is Color.UNKNOWN
    assert days[23].early_color is Color.BLUE
    assert days[23].early is not None and days[23].early.eur == pytest.approx(0.05)
    # Tempo days have no early part.
    assert "early_kwh" not in energy_by_day(hours)[0].to_dict()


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
    # Used rather than sold: its sale given up, apart.
    assert blue.peak.solar_lost_eur == pytest.approx(1.5 * 0.04)
    assert blue.peak.export_kwh == 0.5
    assert blue.peak.export_eur == pytest.approx(0.02)
    assert blue.offpeak.kwh == 3.0
    assert blue.offpeak.charge_kwh == 2.0
    assert blue.peak.battery_kwh == 0
    # In the battery: 0.9 kWh of solar, paid nothing (its sale given up: 0.04 €),
    # and 1.8 kWh bought at 0.10 a kWh drawn: 0.20 € paid for 2.7 kWh. 2 kWh
    # of it replace red peak hours.
    red = days[23]
    assert red.peak.battery_kwh == 2.0
    assert red.peak.battery_paid_eur == pytest.approx(2 * 0.20 / 2.7)
    assert red.peak.battery_eur == pytest.approx(2 * 0.7 - 2 * 0.20 / 2.7)
    assert red.peak.battery_lost_eur == pytest.approx(2 * 0.04 / 2.7)


def test_battery_found_full_and_overfilled():
    settings = Settings(battery_efficiency=0.9, battery_capacity_kwh=1.0)
    battery = Battery(settings, {"blue_offpeak": 0.09})
    # Nothing counted in it yet: the cheapest off-peak price, losses included.
    assert battery.discharge(1.0) == pytest.approx((0.1, 0.0))
    # Three times its capacity: kept at the capacity, at the mean cost.
    battery.charge(1.0, 0.1)
    battery.charge(2.0, 0.4, 0.06)
    assert battery.discharge(1.0) == pytest.approx((0.9 / 2.7, 0.12 / 2.7))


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


def test_what_each_device_used():
    """Each device valued at its hour's price; the house's rest unidentified."""
    prices = {"red_peak": 0.7, "red_offpeak": 0.2, "blue_offpeak": 0.1}
    settings = Settings()
    # 05:00 on the 21st, the 20th's night (colour unknown: white); then the red 21st.
    rows = [(at(21, h), Flows(grid=2.0)) for h in (5, 6, 22)]
    days = energy_by_day(energy_by_hour(rows, color_of, settings, prices))
    devices = [
        Device("sensor.heat_pump", "Heat pump"),
        # Within the heat pump: not taken off the house twice.
        Device("sensor.heat_pump_backup", "Backup", parent="sensor.heat_pump"),
        Device("sensor.fridge", "Fridge"),
        # Part of a device not in the dashboard: counted on its own.
        Device("sensor.lamp", "Lamp", parent="sensor.gone"),
        Device("sensor.charger", "Charger"),
    ]
    meters = {
        "sensor.heat_pump": [(at(21, 5), 1.0), (at(21, 6), 1.5), (at(21, 22), 0.5)],
        "sensor.heat_pump_backup": [(at(21, 6), 0.5)],
        "sensor.fridge": [(at(21, 6), 0.1), (at(21, 22), 0.0)],
        "sensor.lamp": [(at(21, 6), 0.05)],
        # A trace: left out.
        "sensor.charger": [(at(21, 6), 0.0004)],
    }
    used = devices_by_day(devices, meters, days, settings, prices)
    # The 20th: its night's last hour, 05:00-06:00.
    night = {u.id: u for u in used[date(2026, 11, 20)]}
    assert night["sensor.heat_pump"].offpeak_eur == pytest.approx(DEFAULT_PRICES["white_offpeak"])
    assert night[UNIDENTIFIED].offpeak_kwh == pytest.approx(1.0)
    red = used[date(2026, 11, 21)]
    # The most expensive first, the rest last; the charger's trace left out.
    assert [u.id for u in red] == [
        "sensor.heat_pump",
        "sensor.heat_pump_backup",
        "sensor.fridge",
        "sensor.lamp",
        UNIDENTIFIED,
    ]
    pump = red[0]
    assert (pump.peak_kwh, pump.offpeak_kwh) == (1.5, 0.5)
    assert pump.peak_eur == pytest.approx(1.05)
    assert pump.offpeak_eur == pytest.approx(0.1)
    assert red[1].parent == "sensor.heat_pump"
    assert red[3].parent is None
    # 2 kWh at 06:00 less the pump, the fridge and the lamp; at 22:00, less the pump.
    rest = red[-1]
    assert rest.peak_kwh == pytest.approx(0.35)
    assert rest.offpeak_kwh == pytest.approx(1.5)
    assert rest.to_dict()["peak_eur"] == pytest.approx(0.245)


def test_what_each_device_used_by_calendar_day():
    """A calendar day's early hours valued at the Tempo day before's colour."""
    prices = {"red_peak": 0.7, "red_offpeak": 0.2, "blue_offpeak": 0.1, "blue_peak": 0.15}
    settings = Settings()
    rows = [(at(22, h), Flows(grid=2.0)) for h in (5, 6, 22)]
    days = energy_by_day(energy_by_hour(rows, color_of, settings, prices), calendar=True)
    meters = {"sensor.pump": [(at(22, 5), 1.0), (at(22, 6), 0.5), (at(22, 22), 1.5)]}
    used = devices_by_day(
        [Device("sensor.pump", "Pump")], meters, days, settings, prices, calendar=True
    )
    pump, rest = used[date(2026, 11, 22)]
    # 05:00 at the red off-peak price, 22:00 at the blue one: both off-peak.
    assert pump.offpeak_kwh == 2.5
    assert pump.offpeak_eur == pytest.approx(0.2 + 0.15)
    assert pump.peak_eur == pytest.approx(0.075)
    # The rest of each part, at its own price.
    assert rest.id == UNIDENTIFIED
    assert rest.offpeak_kwh == pytest.approx(1.5)
    assert rest.offpeak_eur == pytest.approx(0.2 + 0.05)
    assert rest.peak_kwh == pytest.approx(1.5)


def test_devices_above_the_house_leave_no_rest():
    settings = Settings()
    rows = [(at(21, 10), Flows(grid=1.0))]
    days = energy_by_day(energy_by_hour(rows, color_of, settings, {}))
    used = devices_by_day(
        [Device("sensor.oven", "Oven")], {"sensor.oven": [(at(21, 10), 1.2)]}, days, settings, {}
    )
    assert [u.id for u in used[date(2026, 11, 21)]] == ["sensor.oven"]


def test_billed_registers_count_in_their_own_colour_and_period():
    """The Linky's registers: each in its colour and period, whatever the day's colour."""
    prices = {"red_offpeak": 0.2, "blue_peak": 0.15}
    meters = {
        "red_offpeak": [(at(22, 5), 1.0)],  # the end of the red day's night
        "blue_peak": [(at(22, 6), 2.0), (at(22, 21), -3.0)],  # a reset: left out
        "white_peak": [],
    }
    days = billed_by_day(meters, color_of, Settings(), prices)
    assert list(days) == [date(2026, 11, 21), date(2026, 11, 22)]
    red = days[date(2026, 11, 21)]
    assert (red.offpeak_kwh, red.offpeak_eur) == (1.0, 0.2)
    blue = days[date(2026, 11, 22)]
    assert (blue.peak_kwh, blue.offpeak_kwh) == (2.0, 0.0)
    assert blue.peak_eur == pytest.approx(0.3)
    assert blue.to_dict() == {
        "billed_offpeak_kwh": 0.0,
        "billed_offpeak_eur": 0.0,
        "billed_peak_kwh": 2.0,
        "billed_peak_eur": 0.3,
    }


def test_billed_periods_take_the_colour_of_their_tempo_day():
    """An off-peak and a peak meter: priced in the colour of the hour's Tempo day."""
    meters = {
        "offpeak": [(at(22, 5), 1.0), (at(22, 22), 2.0)],
        "peak": [(at(22, 6), 3.0)],
    }
    days = billed_by_day(meters, color_of, Settings(), DEFAULT_PRICES)
    red, blue = days[date(2026, 11, 21)], days[date(2026, 11, 22)]
    assert red.offpeak_eur == pytest.approx(DEFAULT_PRICES["red_offpeak"])
    assert (blue.offpeak_kwh, blue.peak_kwh) == (2.0, 3.0)
    assert blue.peak_eur == pytest.approx(3 * DEFAULT_PRICES["blue_peak"])

    # By calendar day: the night's end counts in the day it falls on, still red.
    days = billed_by_day(meters, color_of, Settings(), DEFAULT_PRICES, calendar=True)
    assert list(days) == [date(2026, 11, 22)]
    assert days[date(2026, 11, 22)].offpeak_kwh == 3.0
    assert days[date(2026, 11, 22)].offpeak_eur == pytest.approx(
        DEFAULT_PRICES["red_offpeak"] + 2 * DEFAULT_PRICES["blue_offpeak"]
    )


def test_billed_total_is_split_by_the_offpeak_hours():
    """One meter of everything (an Enedis import): each hour in its period."""
    meters = {"total": [(at(22, 5), 1.0), (at(22, 6), 2.0), (at(22, 22), 4.0)]}
    days = billed_by_day(meters, color_of, Settings(), DEFAULT_PRICES)
    red, blue = days[date(2026, 11, 21)], days[date(2026, 11, 22)]
    assert (red.offpeak_kwh, red.peak_kwh) == (1.0, 0.0)
    assert red.offpeak_eur == pytest.approx(DEFAULT_PRICES["red_offpeak"])
    assert (blue.offpeak_kwh, blue.peak_kwh) == (4.0, 2.0)
    assert blue.peak_eur == pytest.approx(2 * DEFAULT_PRICES["blue_peak"])


def test_devices_split_by_source():
    """A red afternoon the battery and solar covered: little paid at the red price."""
    prices = {"blue_offpeak": 0.1, "red_peak": 0.7}
    settings = Settings(battery_efficiency=1.0, resale_eur_kwh=0.04)
    rows = [
        # The blue 22nd's night: 2 kWh drawn into the battery.
        (at(22, 23), Flows(grid=2.0, charge=2.0)),
        # Noon on the red 23rd: 1 kWh of solar into the battery.
        (at(23, 12), Flows(solar=1.0, charge=1.0)),
        # 18:00: the house takes 0.2 from the grid, 1.6 from the battery, 0.2 from solar.
        (at(23, 18), Flows(grid=0.2, discharge=1.6, solar=0.2)),
    ]
    hours = energy_by_hour(rows, color_of, settings, prices)
    days = energy_by_day(hours)
    meters = {"sensor.oven": [(at(23, 18), 1.0)]}
    used = devices_by_day(
        [Device("sensor.oven", "Oven")], meters, days, settings, prices, hours=hours
    )
    oven, rest = used[date(2026, 11, 23)]
    # As the house: 10 % grid, 80 % battery, 10 % solar.
    assert oven.peak_kwh == pytest.approx(0.1)
    assert oven.peak_eur == pytest.approx(0.07)
    assert oven.peak_battery_kwh == pytest.approx(0.8)
    # The battery holds 2 kWh paid 0.20 € and 1 kWh of solar, paid nothing.
    assert oven.peak_battery_eur == pytest.approx(0.8 * 0.2 / 3)
    assert oven.peak_solar_kwh == pytest.approx(0.1)
    assert oven.kwh == pytest.approx(1.0)
    assert oven.eur == pytest.approx(0.07 + 0.8 * 0.2 / 3)
    # Sale given up: the battery's solar share, and solar used as produced.
    assert oven.lost_eur == pytest.approx(0.8 * 0.04 / 3 + 0.1 * 0.04)
    data = oven.to_dict()
    assert data["peak_battery_kwh"] == 0.8
    assert data["peak_solar_kwh"] == 0.1
    # The rest of the house, split the same way.
    assert rest.id == UNIDENTIFIED
    assert rest.peak_kwh == pytest.approx(0.1)
    assert rest.peak_battery_kwh == pytest.approx(0.8)
    assert rest.peak_solar_kwh == pytest.approx(0.1)
