"""Tests of the planner alone (no Home Assistant needed)."""

from dataclasses import replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.tempo_planner.planner import (
    Color,
    Inputs,
    Reason,
    Settings,
    Slot,
    make_plan,
    next_night,
    night_peak,
    parse_color,
    subtract_hours,
)

PARIS = ZoneInfo("Europe/Paris")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=PARIS)


@pytest.mark.parametrize(
    ("value", "color"),
    [
        ("Bleu", Color.BLUE),
        ("blanc", Color.WHITE),
        (" ROUGE ", Color.RED),
        ("red", Color.RED),
        ("inconnu", Color.UNKNOWN),
        (None, Color.UNKNOWN),
    ],
)
def test_parse_color(value, color):
    assert parse_color(value) is color


def test_next_night():
    s = Settings()
    assert next_night(at(23, 15), s) == (at(23, 22), at(24, 6))
    assert next_night(at(23, 23), s) == (at(23, 22), at(24, 6))
    # Before 06:00 the window started the evening before.
    assert next_night(at(24, 3), s) == (at(23, 22), at(24, 6))
    assert next_night(at(24, 6), s) == (at(24, 22), at(25, 6))


def test_night_before_a_white_day_charges_the_battery_for_peak_hours():
    plan = make_plan(
        Inputs(
            now=at(22, 16),
            today=Color.BLUE,
            tomorrow=Color.WHITE,
            solar_tomorrow_kwh=3,
            battery_soc=20,
        ),
        Settings(peak_load_kwh=8, battery_capacity_kwh=10, battery_reserve_pct=5),
    )
    # 8 kWh needed, 3 from the sun: 5 kWh above the 5 % reserve.
    assert plan.battery_target_pct == 55
    assert plan.battery_grid_kwh == pytest.approx(3.5 / 0.9, abs=0.01)
    # At full power, as late as possible: kept for the peak hours.
    assert plan.battery.end == at(23, 6)
    assert plan.battery.start == at(23, 6) - timedelta(hours=plan.battery_grid_kwh / 3)
    assert plan.battery.power_kw == 3
    assert Reason.BATTERY_CHARGE in plan.reasons


def test_an_adjustable_power_spreads_the_charge_over_the_night():
    inputs = Inputs(
        now=at(22, 16),
        today=Color.BLUE,
        tomorrow=Color.WHITE,
        solar_tomorrow_kwh=3,
        battery_soc=20,
    )
    s = Settings(
        peak_load_kwh=8,
        battery_capacity_kwh=10,
        battery_reserve_pct=5,
        battery_power_adjustable=True,
    )
    plan = make_plan(inputs, s)
    # 3.89 kWh over the 8 hours of the night: 0.49 kW, rounded up.
    assert plan.battery == Slot(at(22, 22), at(23, 6), 0.5)
    # In the night, half charged: the rest over what is left of it.
    plan = make_plan(replace(inputs, now=at(23, 2), battery_soc=37.5), s)
    assert plan.battery == Slot(at(23, 2), at(23, 6), 0.5)
    # Never above the grid charging power.
    plan = make_plan(replace(inputs, now=at(23, 5), battery_soc=5), s)
    assert plan.battery == Slot(at(23, 5), at(23, 6), 3.0)


def test_a_battery_too_small_for_a_red_day():
    """13 kWh of peak hours, a 10 kWh battery with a 5 % reserve: 3.5 kWh from the grid."""
    plan = make_plan(
        Inputs(
            now=at(29, 16),
            today=Color.BLUE,
            tomorrow=Color.RED,
            solar_tomorrow_kwh=0,
            battery_soc=20,
            prices={"red_peak": 0.73},
        ),
        Settings(peak_load_kwh=13, battery_capacity_kwh=10, battery_reserve_pct=5),
    )
    assert plan.battery_target_pct == 100
    assert plan.battery_shortfall_kwh == 3.5
    assert plan.battery_shortfall_eur == pytest.approx(3.5 * 0.73, abs=0.01)
    assert Reason.BATTERY_TOO_SMALL in plan.reasons


def test_a_battery_large_enough_says_nothing():
    plan = make_plan(
        Inputs(now=at(29, 16), today=Color.BLUE, tomorrow=Color.RED, battery_soc=20),
        Settings(peak_load_kwh=9, battery_capacity_kwh=10, battery_reserve_pct=5),
    )
    assert plan.battery_shortfall_kwh == 0
    assert Reason.BATTERY_TOO_SMALL not in plan.reasons


@pytest.mark.parametrize(
    ("today", "tomorrow", "charges", "gain"),
    [
        # The night is billed at today's off-peak price, after 10 % of losses,
        # and saves tomorrow's peak price.
        (Color.BLUE, Color.WHITE, True, 0.1921 - 0.1356 / 0.9),  # about 4.1 c
        (Color.WHITE, Color.WHITE, False, 0.1921 - 0.1536 / 0.9),  # about 2.1 c
        (Color.BLUE, Color.BLUE, False, 0.1654 - 0.1356 / 0.9),  # about 1.5 c
        (Color.WHITE, Color.BLUE, False, 0.1654 - 0.1536 / 0.9),  # a loss
        (Color.BLUE, Color.RED, True, 0.73 - 0.1356 / 0.9),
        (Color.WHITE, Color.RED, True, 0.73 - 0.1536 / 0.9),
        (Color.RED, Color.RED, True, 0.73 - 0.1611 / 0.9),
        # Unknown colours count as white.
        (Color.UNKNOWN, Color.UNKNOWN, False, 0.1921 - 0.1536 / 0.9),
        (Color.BLUE, Color.UNKNOWN, True, 0.1921 - 0.1356 / 0.9),
    ],
)
def test_grid_charge_only_when_the_gap_pays_for_losses_and_wear(today, tomorrow, charges, gain):
    plan = make_plan(
        Inputs(
            now=at(23, 16),
            today=today,
            tomorrow=tomorrow,
            solar_tomorrow_kwh=1,
            battery_soc=5,
        ),
        Settings(battery_min_gain_eur_kwh=0.03),
    )
    assert plan.battery_gain_eur_kwh == pytest.approx(gain, abs=1e-4)
    assert (plan.battery is not None) is charges
    assert (Reason.BATTERY_NOT_WORTH in plan.reasons) is not charges
    if not charges:
        assert plan.battery_target_pct == 5


def test_price_entities_override_the_defaults():
    inputs = Inputs(
        now=at(23, 16),
        today=Color.WHITE,
        tomorrow=Color.WHITE,
        solar_tomorrow_kwh=0,
        battery_soc=5,
        prices={"white_offpeak": 0.10, "white_peak": 0.20},
    )
    plan = make_plan(inputs, Settings())
    assert plan.offpeak_price == 0.10
    assert plan.peak_price == 0.20
    assert plan.battery is not None


def test_a_lower_threshold_charges_on_white_nights():
    plan = make_plan(
        Inputs(
            now=at(23, 16),
            today=Color.WHITE,
            tomorrow=Color.WHITE,
            solar_tomorrow_kwh=0,
            battery_soc=5,
        ),
        Settings(battery_min_gain_eur_kwh=0.02),
    )
    assert plan.battery is not None


def test_enough_sun_means_no_charge():
    plan = make_plan(
        Inputs(now=at(23, 16), tomorrow=Color.RED, solar_tomorrow_kwh=12, battery_soc=30),
        Settings(peak_load_kwh=8),
    )
    assert plan.battery is None
    assert Reason.BATTERY_SOLAR_COVERS in plan.reasons


def test_unknown_colour_is_reported():
    plan = make_plan(
        Inputs(now=at(24, 7), tomorrow=Color.UNKNOWN, solar_tomorrow_kwh=0, battery_soc=5),
        Settings(peak_load_kwh=5),
    )
    assert Reason.COLOR_UNKNOWN in plan.reasons
    assert plan.peak_price == 0.1921


def test_car_finishes_before_the_end_of_off_peak():
    plan = make_plan(
        Inputs(now=at(23, 16), tomorrow=Color.WHITE, car_soc=50, car_target_pct=80),
        Settings(
            car_capacity_kwh=60,
            car_charge_kw=7.2,
            car_efficiency=0.9,
            car_starts_at_offpeak=False,
        ),
    )
    # 30 % of 60 kWh = 18 kWh, 20 kWh from the grid, 2 h 47 at 7.2 kW.
    assert plan.car_energy_kwh == 20
    assert plan.car.end == at(24, 5, 45)
    assert plan.car.start == plan.car.end - timedelta(hours=20 / 7.2)


def test_car_that_cannot_finish_starts_at_once():
    plan = make_plan(
        Inputs(now=at(23, 16), tomorrow=Color.RED, car_soc=0, car_target_pct=100),
        Settings(car_capacity_kwh=87, car_charge_kw=7.4),
    )
    assert plan.car.start == at(23, 22)
    assert plan.car.end > at(24, 6)
    assert Reason.CAR_OVERFLOWS_OFFPEAK in plan.reasons


def test_full_car_needs_nothing():
    plan = make_plan(
        Inputs(now=at(23, 16), tomorrow=Color.WHITE, car_soc=81, car_target_pct=80),
        Settings(),
    )
    assert plan.car is None
    assert Reason.CAR_FULL in plan.reasons


def test_small_car_top_up_is_skipped():
    plan = make_plan(
        Inputs(now=at(23, 16), tomorrow=Color.WHITE, car_soc=79, car_target_pct=80),
        Settings(car_capacity_kwh=87, car_min_kwh=3),
    )
    assert plan.car is None
    assert plan.car_energy_kwh == 0
    assert Reason.CAR_BELOW_MINIMUM in plan.reasons


def test_dishwasher_night_starts_after_the_battery():
    plan = make_plan(Inputs(now=at(23, 16), tomorrow=Color.WHITE), Settings())
    assert plan.dishwasher_mode == "night"
    assert plan.dishwasher.start == at(23, 22, 30)
    assert plan.dishwasher.end == at(24, 3, 40)


def test_dishwasher_runs_at_noon_on_a_sunny_blue_day():
    plan = make_plan(
        Inputs(
            now=at(23, 16),
            tomorrow=Color.BLUE,
            solar_tomorrow_kwh=9,
            solar_peak_tomorrow=at(24, 13),
        ),
        Settings(dishwasher_solar_kwh=6),
    )
    assert plan.dishwasher_mode == "solar"
    assert plan.dishwasher.start == at(24, 10, 25)
    assert plan.dishwasher.end == at(24, 15, 35)


def test_night_peak_and_limit():
    slots = [
        Slot(at(23, 22), at(24, 1), 3.0),
        Slot(at(23, 22, 30), at(24, 3, 40), 2.2),
        Slot(at(24, 0), at(24, 5), 7.4),
    ]
    assert night_peak(slots, at(23, 22), at(24, 6)) == 12.6
    plan = make_plan(
        Inputs(
            now=at(23, 16),
            tomorrow=Color.RED,
            solar_tomorrow_kwh=0,
            battery_soc=5,
            car_soc=10,
            car_target_pct=80,
        ),
        Settings(car_capacity_kwh=87),
    )
    assert plan.peak_kw > Settings().max_power_kw
    assert Reason.PEAK_OVER_LIMIT in plan.reasons


def test_explanations():
    from custom_components.tempo_planner.reasons import explain

    reasons = [Reason.BATTERY_CHARGE, Reason.CAR_NOT_PLUGGED]
    assert explain(reasons, "fr")[1] == "La voiture n'est pas branchée : pas de charge prévue."
    assert explain(reasons, "en-GB")[1] == "The car is not plugged in: no charge planned."
    # Unknown language: English. Every reason has a text in every language.
    assert explain(list(Reason), "de") == explain(list(Reason), "en")
    assert len(explain(list(Reason), "fr")) == len(Reason)


def hours_of(day: int, kwh_per_hour: float, first: int = 0, last: int = 24) -> list:
    return [(at(day, h), kwh_per_hour) for h in range(first, last)]


def test_peak_load_averages_complete_days():
    from custom_components.tempo_planner.planner import peak_load_from_history

    hours = [
        *hours_of(20, 0.5),  # 16 peak hours: 8 kWh
        *hours_of(21, 1.0),  # 16 kWh
        *hours_of(22, 1.0, last=20),  # missing 20:00 and 21:00: skipped
    ]
    result = peak_load_from_history(hours, Settings())
    assert result.kwh == 12.0
    assert result.days == 2


def test_peak_load_without_a_complete_day():
    from custom_components.tempo_planner.planner import peak_load_from_history

    assert peak_load_from_history([], Settings()) is None
    assert peak_load_from_history(hours_of(22, 1.0, first=10), Settings()) is None


def test_peak_load_skips_days_that_add_up_to_nothing():
    from custom_components.tempo_planner.planner import peak_load_from_history, peak_totals

    # The car's meter taken out of itself: every hour at 0.
    hours = [*hours_of(20, 0.0), *hours_of(21, 1.0)]
    assert peak_totals(hours, Settings()) == {at(21, 0).date(): 16.0}
    assert peak_load_from_history(hours, Settings()).kwh == 16.0
    # Nothing left: the setting applies.
    assert peak_load_from_history(hours_of(20, 0.0), Settings()) is None


def test_history_replaces_the_setting():
    from custom_components.tempo_planner.planner import PeakLoad

    inputs = Inputs(
        now=at(22, 16),
        today=Color.BLUE,
        tomorrow=Color.WHITE,
        solar_tomorrow_kwh=0,
        battery_soc=5,
    )
    s = Settings(peak_load_kwh=4, battery_capacity_kwh=10, battery_reserve_pct=5)
    assert make_plan(inputs, s).battery_target_pct == 45
    assert make_plan(inputs, s).peak_load_days is None

    from dataclasses import replace

    plan = make_plan(replace(inputs, peak_load=PeakLoad(kwh=6, days=14)), s)
    assert plan.peak_load_kwh == 6
    assert plan.peak_load_days == 14
    assert plan.battery_target_pct == 65


def test_peak_load_per_colour():
    from datetime import date

    from custom_components.tempo_planner.planner import peak_load_from_history

    hours = [*hours_of(17, 1.0), *hours_of(18, 1.0), *hours_of(19, 1.0)]
    hours += [*hours_of(20, 0.5), *hours_of(21, 0.5), *hours_of(22, 0.25)]
    colors = {date(2026, 11, d): Color.WHITE for d in (17, 18, 19)}
    colors |= {date(2026, 11, d): Color.BLUE for d in (20, 21, 22)}
    s = Settings(peak_load_days=2, peak_load_min_color_days=2)

    white = peak_load_from_history(hours, s, colors, Color.WHITE)
    # The two most recent white days.
    assert (white.kwh, white.days, white.color) == (16, 2, Color.WHITE)
    blue = peak_load_from_history(hours, s, colors, Color.BLUE)
    assert (blue.kwh, blue.days, blue.color) == (6, 2, Color.BLUE)
    # Unknown is planned as white.
    assert peak_load_from_history(hours, s, colors, Color.UNKNOWN).color is Color.WHITE
    # No red day: the two most recent days of any colour.
    red = peak_load_from_history(hours, s, colors, Color.RED)
    assert (red.kwh, red.days, red.color) == (6, 2, None)
    # Without colours, as before.
    assert peak_load_from_history(hours, s).color is None


def test_tempo_day_starts_at_the_end_of_off_peak():
    from datetime import date

    from custom_components.tempo_planner.planner import tempo_day

    assert tempo_day(at(23, 5, 59), Settings()) == date(2026, 11, 22)
    assert tempo_day(at(23, 6), Settings()) == date(2026, 11, 23)
    assert tempo_day(at(23, 23), Settings()) == date(2026, 11, 23)


def test_car_on_its_own_program_starts_at_the_start_of_off_peak():
    plan = make_plan(
        Inputs(now=at(23, 16), tomorrow=Color.WHITE, car_soc=75, car_target_pct=80),
        Settings(car_capacity_kwh=87, car_charge_kw=7.4, car_min_kwh=3),
    )
    # 5 % of 87 kWh at 90 %: 4.83 kWh, from 22:00.
    assert plan.car.start == at(23, 22)
    assert plan.car.end == at(23, 22) + timedelta(hours=4.83 / 7.4)


@pytest.mark.parametrize(
    ("clock", "start"), [(time(23, 0), at(23, 23)), (time(1, 30), at(24, 1, 30))]
)
def test_car_program_starting_later_in_the_night(clock, start):
    plan = make_plan(
        Inputs(now=at(23, 16), tomorrow=Color.WHITE, car_soc=75, car_target_pct=80),
        Settings(car_capacity_kwh=87, car_charge_kw=7.4, car_start=clock),
    )
    assert plan.car.start == start
    assert plan.car.end == start + timedelta(hours=4.83 / 7.4)
    assert Reason.CAR_OVERFLOWS_OFFPEAK not in plan.reasons


def test_car_starting_later_can_overflow_the_off_peak_hours():
    # 55 % of 87 kWh at 90 %: 7 h 11 at 7.4 kW, done by 06:00 from 22:00 only.
    inputs = Inputs(now=at(23, 16), tomorrow=Color.RED, car_soc=25, car_target_pct=80)
    house = Settings(car_capacity_kwh=87, car_charge_kw=7.4)
    assert Reason.CAR_OVERFLOWS_OFFPEAK not in make_plan(inputs, house).reasons
    later = make_plan(inputs, replace(house, car_start=time(23, 0)))
    assert Reason.CAR_OVERFLOWS_OFFPEAK in later.reasons


def test_unplugged_car_is_not_planned():
    plan = make_plan(
        Inputs(
            now=at(23, 21), tomorrow=Color.WHITE, car_soc=60, car_target_pct=80, car_plugged=False
        ),
        Settings(),
    )
    assert plan.car is None
    assert plan.car_energy_kwh == 0
    assert Reason.CAR_NOT_PLUGGED in plan.reasons


CAR = Settings(
    car_capacity_kwh=87, car_target_pct=80, car_reserve_pct=20, car_daily_kwh=8, car_min_kwh=2
)


def advise(now, today, tomorrow, soc, **kw):
    return make_plan(
        Inputs(now=now, today=today, tomorrow=tomorrow, car_soc=soc, car_target_pct=80, **kw),
        CAR,
    )


def test_car_advice_on_a_blue_night():
    # Monday 23: blue tonight.
    plan = advise(at(23, 16), Color.BLUE, Color.WHITE, 70)
    assert plan.car_advice is Reason.CAR_ADVICE_BLUE_NIGHT
    assert plan.car_advised_target_pct == 80
    assert plan.car_plug_tonight is True
    assert Reason.CAR_ADVICE_BLUE_NIGHT in plan.reasons


@pytest.mark.parametrize(("plugged", "expected"), [(True, False), (False, True), (None, True)])
def test_a_plugged_car_is_not_to_plug_in(plugged, expected):
    plan = advise(at(23, 16), Color.BLUE, Color.WHITE, 70, car_plugged=plugged)
    assert plan.car_plug_tonight is expected
    # The advice is the same.
    assert plan.car_advised_target_pct == 80


def test_car_advice_on_a_white_night_before_a_blue_day():
    # One day to drive: 20 % reserve + 8 kWh of 87 = 30 %; the car has 60 %.
    plan = advise(at(23, 16), Color.WHITE, Color.BLUE, 60)
    assert plan.car_advice is Reason.CAR_ADVICE_COVERED
    assert plan.car_advised_target_pct == 30
    assert plan.car_plug_tonight is False


def test_car_advice_bridges_to_sunday_for_a_heavy_driver():
    # Tomorrow Tuesday is white: next sure blue night is Sunday's, six days of
    # driving: 20 % + 48 kWh of 87 = 76 %.
    plan = advise(at(23, 16), Color.WHITE, Color.WHITE, 60)
    assert plan.car_advice is Reason.CAR_ADVICE_BRIDGE
    assert plan.car_advised_target_pct == 76
    assert plan.car_plug_tonight is True


def test_car_advice_for_a_light_driver():
    # Learnt from the reviews: 3 kWh a day, 20 % + 18 kWh of 87 = 41 %.
    plan = advise(at(23, 16), Color.WHITE, Color.WHITE, 60, car_daily_kwh=3)
    assert plan.car_advice is Reason.CAR_ADVICE_COVERED
    assert plan.car_advised_target_pct == 41
    assert plan.car_daily_kwh == 3


def test_car_advice_on_saturday_night():
    # Saturday 21, white: Sunday is always blue, one day to drive.
    plan = advise(at(21, 16), Color.WHITE, Color.UNKNOWN, 25)
    assert plan.car_advised_target_pct == 30
    assert plan.car_advice is Reason.CAR_ADVICE_BRIDGE
    # 5 % of 87 kWh at 90 %: 4.8 kWh, worth plugging in.
    assert plan.car_plug_tonight is True


def test_car_advice_trip_tomorrow():
    plan = advise(at(23, 16), Color.RED, Color.RED, 70, trip_departure=date(2026, 11, 24))
    assert plan.car_advice is Reason.CAR_ADVICE_TRIP
    assert plan.car_advised_target_pct == 100
    assert plan.trip_departure == date(2026, 11, 24)


def test_car_advice_fills_early_before_a_trip():
    trip = date(2026, 11, 25)
    # Blue tonight, white tomorrow night: fill tonight.
    early = advise(at(23, 16), Color.BLUE, Color.WHITE, 70, trip_departure=trip)
    assert early.car_advice is Reason.CAR_ADVICE_TRIP_EARLY
    assert early.car_advised_target_pct == 100
    # Blue tomorrow night as well: the usual target tonight, 100 % tomorrow.
    later = advise(at(23, 16), Color.BLUE, Color.BLUE, 70, trip_departure=trip)
    assert later.car_advice is Reason.CAR_ADVICE_BLUE_NIGHT
    # White tonight: nothing to gain tonight.
    white = advise(at(23, 16), Color.WHITE, Color.WHITE, 70, trip_departure=trip)
    assert white.car_advice is not Reason.CAR_ADVICE_TRIP_EARLY


def test_no_car_advice_without_its_level():
    plan = make_plan(Inputs(now=at(23, 16), today=Color.BLUE, tomorrow=Color.WHITE), CAR)
    assert plan.car_advice is None
    assert plan.car_plug_tonight is None


def test_subtract_hours():
    house = [(at(22, 10), 1.0), (at(22, 11), 0.5), (at(22, 12), 0.8)]
    # More than the house in one hour (meters are not read at the same instant),
    # and nothing recorded at 12:00.
    car = [(at(22, 10), 0.75), (at(22, 11), 0.6), (at(22, 13), 2.0)]
    assert subtract_hours(house, car) == [(at(22, 10), 0.25), (at(22, 11), 0.0), (at(22, 12), 0.8)]
    assert subtract_hours(house, []) == house
