"""Tests of the review alone (no Home Assistant needed)."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.tempo_planner.forecast import only_blue
from custom_components.tempo_planner.planner import Color, Inputs, Settings, make_plan
from custom_components.tempo_planner.review import (
    BatteryOutcome,
    CarNight,
    DayReview,
    Forecast,
    ProbableEntry,
    car_night,
    charging_span,
    color_accuracy,
    day_before_forecast,
    night_before,
    review_day,
    soc_during,
    summarize,
)

PARIS = ZoneInfo("Europe/Paris")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=PARIS)


def test_night_before_a_day():
    assert night_before(date(2026, 11, 23), Settings(), PARIS) == (at(22, 22), at(23, 6))


def test_battery_level_during_the_night():
    start, end = at(22, 22), at(23, 6)
    samples = [(at(22, 18), 30.0), (at(22, 23), 25.0), (at(23, 2), 70.0), (at(23, 5), 68.0)]
    assert soc_during(samples, start, end) == (30.0, 70.0, 68.0)
    # Nothing recorded during the night: the level stayed put.
    assert soc_during([(at(22, 18), 30.0)], start, end) == (30.0, 30.0, 30.0)
    assert soc_during([], start, end) == (None, None, None)
    # Nothing before the night: its first value stands for the start.
    assert soc_during([(at(23, 1), 40.0)], start, end) == (40.0, 40.0, 40.0)


@pytest.mark.parametrize(
    ("planned", "soc_max", "soc_end", "outcome"),
    [
        (True, 60, 60, BatteryOutcome.AGREED_CHARGE),
        (True, 60, None, BatteryOutcome.AGREED_CHARGE),
        # Like the night of 20 December: charged, then back near its start by 06:00.
        (True, 45, 10, BatteryOutcome.CHARGE_SPENT),
        (True, 45, 14, BatteryOutcome.CHARGE_SPENT),
        (True, 45, 15, BatteryOutcome.AGREED_CHARGE),
        (True, 12, 12, BatteryOutcome.PLANNER_ONLY),
        (False, 12, 12, BatteryOutcome.AGREED_IDLE),
        (False, 60, 10, BatteryOutcome.BATTERY_ONLY),
        (None, 60, 60, None),
    ],
)
def test_battery_outcome(planned, soc_max, soc_end, outcome):
    review = DayReview(
        day=date(2026, 11, 23),
        planned_charge=planned,
        soc_start=10,
        soc_max=soc_max,
        soc_end=soc_end,
    )
    assert review.battery_outcome is outcome


def test_review_day():
    forecast = Forecast(date(2026, 11, 23), Color.WHITE, 12.0, True, 95)
    review = review_day(date(2026, 11, 23), forecast, 14.5, (10, 80, 75), None)
    # Forecast 2.5 kWh too low.
    assert review.error_kwh == -2.5
    assert review.color is Color.WHITE
    assert review.battery_outcome is BatteryOutcome.AGREED_CHARGE
    assert review_day(date(2026, 11, 23), None, None, (None, None, None), None) is None
    # Without a forecast, the measure is still kept.
    alone = review_day(date(2026, 11, 23), None, 9.0, (None, None, None), Color.BLUE)
    assert (alone.actual_kwh, alone.error_kwh, alone.color) == (9.0, None, Color.BLUE)


def test_summary():
    reviews = [
        DayReview(day=date(2026, 11, d), forecast_kwh=10, actual_kwh=10 + err)
        for d, err in ((20, 2), (21, -1), (22, 3))
    ] + [
        DayReview(day=date(2026, 11, 23), planned_charge=True, soc_start=10, soc_max=80),
        DayReview(day=date(2026, 11, 24), planned_charge=False, soc_start=10, soc_max=80),
        # Charged as planned, spent before the morning: the battery still followed.
        DayReview(day=date(2026, 11, 25), planned_charge=True, soc_start=5, soc_max=40, soc_end=5),
        DayReview(day=date(2026, 11, 26), planned_charge=True, soc_start=10, soc_max=10),
    ]
    summary = summarize(reviews)
    assert summary.mean_abs_error_kwh == 2.0
    assert summary.error_days == 3
    assert (summary.agreement_pct, summary.nights) == (50, 4)
    # Only the most recent days count.
    assert summarize(reviews, days=1).mean_abs_error_kwh == 3.0
    assert summarize([]).agreement_pct is None


def test_forecast_from_a_plan_and_back():
    plan = make_plan(
        Inputs(now=at(22, 16), today=Color.BLUE, tomorrow=Color.WHITE, battery_soc=5),
        Settings(),
    )
    forecast = Forecast.from_plan(plan)
    assert forecast.day == date(2026, 11, 23)
    assert forecast.color is Color.WHITE
    assert forecast.battery_charge is True
    assert Forecast.from_dict(forecast.day, forecast.to_dict()) == forecast
    review = review_day(forecast.day, forecast, 9.0, (5, 60, 55), Color.WHITE)
    assert DayReview.from_dict(review.day, review.to_dict()) == review


def test_charging_span():
    start, end = at(22, 22), at(23, 6)
    # The car's program: from 22:00 to 22:42.
    samples = [(at(22, 18), False), (at(22, 22), True), (at(22, 22, 42), False)]
    assert charging_span(samples, start, end) == (at(22, 22), at(22, 22, 42))
    # Two sessions: first start, last stop.
    samples += [(at(23, 3), True), (at(23, 3, 30), False)]
    assert charging_span(samples, start, end) == (at(22, 22), at(23, 3, 30))
    # Already charging at the start, still charging at the end.
    assert charging_span([(at(22, 21), True)], start, end) == (start, end)
    # Plugged in all night but never charging.
    assert charging_span([(at(22, 18), False)], start, end) == (None, None)


def test_car_night():
    start, end = at(22, 22), at(23, 6)
    night = car_night(
        [(at(22, 22), True), (at(22, 22, 42), False)],
        [(at(22, 18), 75.0), (at(22, 22, 43), 80.0)],
        start,
        end,
        Settings(car_capacity_kwh=87, car_efficiency=0.9),
    )
    # 5 % of 87 kWh stored, 4.83 kWh from the grid.
    assert night == CarNight(at(22, 22), at(22, 22, 42), 75.0, 80.0, 4.83)
    assert car_night([], [], start, end, Settings()) is None


def test_car_review_against_the_plan():
    forecast = Forecast(
        date(2026, 11, 23), Color.WHITE, 12.0, False, 5, at(22, 22), at(22, 22, 40), 4.5
    )
    car = CarNight(at(22, 22, 25), at(22, 22, 50), 77.0, 80.0, 2.9)
    review = review_day(date(2026, 11, 23), forecast, None, (None, None, None), None, car)
    assert review.car_start_offset_min == 25
    assert review.car_planned_kwh == 4.5
    assert DayReview.from_dict(review.day, review.to_dict()) == review
    assert Forecast.from_dict(forecast.day, forecast.to_dict()) == forecast


def test_car_daily_use():
    from custom_components.tempo_planner.review import car_daily_use

    def day(d, start, end):
        return DayReview(day=date(2026, 11, d), car=CarNight(soc_start=start, soc_end=end))

    # Mornings and the next evenings: 80 → 76, 80 → 77, 77 → 74 (no charge on 22),
    # and a day with a charge during the day (evening above morning) skipped.
    reviews = [
        day(20, 70, 80),
        day(21, 76, 80),
        day(22, 77, 77),
        day(23, 74, 74),
        day(24, 90, 80),
    ]
    use = car_daily_use(reviews, 100)
    assert use == round((4 + 3 + 3) / 3, 2)
    assert car_daily_use(reviews[:3], 100) is None


def _entry(at: datetime, color: Color, source: str = "weather") -> ProbableEntry:
    return ProbableEntry(at, color, source)


def test_the_forecast_of_the_day_before() -> None:
    """The model's last word before 06:00 the day before; RTE's own words left out."""
    day = date(2026, 11, 25)
    entries = [
        _entry(datetime(2026, 11, 20, 16, tzinfo=PARIS), Color.BLUE),
        _entry(datetime(2026, 11, 23, 16, tzinfo=PARIS), Color.WHITE, "rte"),
        # PP signal, then the colour published: RTE saying it, no forecast.
        _entry(datetime(2026, 11, 23, 12, 30, tzinfo=PARIS), Color.RED, "pp"),
        _entry(datetime(2026, 11, 24, 10, 40, tzinfo=PARIS), Color.RED, "rte_published"),
        # After 06:00 the day before: too late.
        _entry(datetime(2026, 11, 24, 6, 0, tzinfo=PARIS), Color.RED, "rte"),
    ]
    assert day_before_forecast(entries, day, Settings(), PARIS) is Color.WHITE
    assert day_before_forecast(entries[2:], day, Settings(), PARIS) is None
    assert day_before_forecast([], day, Settings(), PARIS) is None


def test_color_accuracy() -> None:
    today = date(2026, 11, 30)
    history, colors = {}, {}
    # Ten days: forecast blue at 16:00 two days before, a red day missed.
    for n in range(10):
        day = today - timedelta(days=n)
        history[day] = [
            _entry(datetime.combine(day - timedelta(days=2), time(16), PARIS), Color.BLUE)
        ]
        colors[day] = Color.RED if n == 3 else Color.BLUE
    # Out of the 30 days, its colour unknown, or no forecast: not counted.
    history[today - timedelta(days=30)] = [
        _entry(datetime(2026, 10, 29, 16, tzinfo=PARIS), Color.RED)
    ]
    colors[today - timedelta(days=30)] = Color.RED
    history[today + timedelta(days=1)] = [
        _entry(datetime(2026, 11, 29, 16, tzinfo=PARIS), Color.RED)
    ]
    history[date(2026, 11, 10)] = []
    colors[date(2026, 11, 10)] = Color.WHITE

    accuracy = color_accuracy(history, colors, today, Settings(), PARIS)
    # The two Sundays could only be blue: left out.
    assert accuracy.only_blue == 2
    assert (accuracy.days, accuracy.right, accuracy.right_pct) == (8, 7, 88)
    assert accuracy.by_color == {Color.BLUE: (7, 7), Color.RED: (1, 0)}
    assert accuracy.misses == ((date(2026, 11, 27), Color.BLUE, Color.RED),)

    # Under a week: no share yet.
    few = color_accuracy(history, colors, today, Settings(), PARIS, days=6)
    assert few.days == 5 and few.right_pct is None


def test_only_blue() -> None:
    """A day counts when red or white was possible on it, with days of it left."""
    assert only_blue(date(2027, 4, 11), {})  # a Sunday
    # A Saturday in April: white is possible all year, red is not.
    assert not only_blue(date(2027, 4, 10), {})
    whites = {date(2026, 9, 1) + timedelta(days=n): Color.WHITE for n in range(43)}
    assert only_blue(date(2027, 4, 10), whites)
    # A weekday in November with no white left: red still possible.
    assert not only_blue(date(2026, 11, 23), whites)
    reds = {date(2026, 11, 2) + timedelta(days=n): Color.RED for n in range(22)}
    assert only_blue(date(2026, 12, 1), {**whites, **reds})
    # The colours of the year before do not count, nor the day itself.
    assert not only_blue(date(2027, 9, 6), whites)
    assert not only_blue(
        date(2026, 10, 13),
        {date(2026, 10, 13): Color.WHITE}
        | {d: c for d, c in whites.items() if d < date(2026, 10, 12)},
    )
