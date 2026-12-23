"""What the house teaches, from its series: pure tests."""

from datetime import date, datetime, time, timedelta
import math
from zoneinfo import ZoneInfo

import pytest

from custom_components.tempo_planner.house_model import (
    KEPT,
    STEP,
    Cooling,
    Evening,
    HouseModel,
    Learnt,
    Relaunch,
    Samples,
    cooling_samples,
    evening_sample,
    less,
    mean_series,
    model_of,
    night_time,
    preheat_start,
    preheat_target,
    relaunch_samples,
    robust,
)

PARIS = ZoneInfo("Europe/Paris")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PARIS)


def steps(start: datetime, hours: float) -> list[datetime]:
    return [start + i * STEP for i in range(int(hours * 12))]


def test_mean_of_the_rooms():
    a = {at(1, 0): 20.0, at(1, 0, 5): 21.0}
    b = {at(1, 0): 22.0}
    assert mean_series([a, b]) == {at(1, 0): 21.0, at(1, 0, 5): 21.0}
    # Half the rooms at least.
    assert mean_series([a, b], 2) == {at(1, 0): 21.0}


def test_base_load_is_the_house_less_its_appliances():
    house = {at(1, 18): 2.5, at(1, 18, 5): 0.4}
    heating = {at(1, 18): 2.0, at(1, 18, 5): 0.6}
    # Never below zero: two sensors read a little apart.
    assert less(house, [heating]) == {at(1, 18): 0.5, at(1, 18, 5): 0.0}


def cooling_house(k: float, outdoor: float, start_c: float, hours: float, start: datetime):
    times = steps(start, hours)
    indoor = {
        t: outdoor + (start_c - outdoor) * math.exp(-k * (t - start) / timedelta(hours=1))
        for t in times
    }
    return indoor, dict.fromkeys(times, outdoor), dict.fromkeys(times, 0.01)


def test_how_fast_the_house_cools():
    # 22 December: 21.9 °C at 06:00, 7 °C outside, the heating off till 15:30.
    indoor, outdoor, heat = cooling_house(0.025, 7.0, 21.9, 6.5, at(22, 6))
    found = cooling_samples(indoor, outdoor, heat, 0.05)
    # The first half hour left out, then three hours a sample.
    assert [s.start for s in found] == [at(22, 6, 30), at(22, 9, 30)]
    for sample in found:
        assert sample.k == pytest.approx(0.025, rel=0.05)
        assert sample.outdoor == 7.0
    assert found[0].hours == 3.0


def test_no_cooling_while_heated_warming_or_too_short():
    indoor, outdoor, heat = cooling_house(0.025, 7.0, 21.9, 6.5, at(22, 6))
    heated = dict.fromkeys(heat, 1.5)
    assert cooling_samples(indoor, outdoor, heated, 0.05) == []
    # Warming up by itself: the sun.
    sunny = {t: 19.0 + 0.1 * i for i, t in enumerate(sorted(indoor))}
    assert cooling_samples(sunny, outdoor, heat, 0.05) == []
    # Two hours idle: an hour and a half once settled, too short.
    short, out, idle = cooling_house(0.025, 7.0, 21.9, 2, at(22, 6))
    assert cooling_samples(short, out, idle, 0.05) == []
    # A gap in the data breaks the spell.
    holed = {t: v for t, v in indoor.items() if t != at(22, 8)}
    # 06:00-07:55 too short once settled, 11:35-12:25 too.
    assert [s.start for s in cooling_samples(holed, outdoor, heat, 0.05)] == [at(22, 8, 35)]


def relaunch_house(rate: float, kw: float, start: datetime):
    """An hour at 19 °C, the heating off; then it rises at `rate` for two hours."""
    indoor, heat = {}, {}
    for t in steps(start - timedelta(hours=1), 3):
        hours = (t - start) / timedelta(hours=1)
        indoor[t] = 19.0 + max(0.0, hours) * rate
        heat[t] = kw if t >= start else 0.01
    return indoor, dict.fromkeys(indoor, 6.0), heat


def test_how_fast_the_heating_relaunches():
    indoor, outdoor, heat = relaunch_house(1.2, 2.3, at(22, 20, 30))
    [found] = relaunch_samples(indoor, outdoor, heat, 0.05)
    assert found.start == at(22, 20, 30)
    assert found.rate == pytest.approx(1.2)
    assert found.kw == pytest.approx(2.3)
    # 3.45 kWh over 90 minutes, for 1.8 °C.
    assert found.kwh_per_c == pytest.approx(2.3 * 1.5 / 1.8)
    assert found.outdoor == 6.0


def test_the_thermostats_swing_is_no_relaunch():
    # Up and down by 0.6 °C around 21 °C, the heating on and off.
    start = at(22, 0)
    indoor, heat = {}, {}
    for i, t in enumerate(steps(start, 6)):
        phase = (i % 24) / 12
        indoor[t] = 20.7 + 0.6 * (phase if phase <= 1 else 2 - phase)
        heat[t] = 1.0 if phase <= 1 else 0.01
    assert relaunch_samples(indoor, dict.fromkeys(indoor, 6.0), heat, 0.05) == []


def test_a_fault_in_the_data_is_no_relaunch():
    indoor, outdoor, heat = relaunch_house(12.0, 2.0, at(22, 20, 30))
    assert relaunch_samples(indoor, outdoor, heat, 0.05) == []


def test_no_relaunch_without_the_heating():
    # Warmer by itself (the sun): the heating at its idle power.
    indoor, outdoor, heat = relaunch_house(1.2, 0.05, at(22, 13))
    assert relaunch_samples(indoor, outdoor, heat, 0.05) == []


def evening_base(day: date, kw: dict[int, float], missing: int | None = None):
    base = {}
    for hour, value in kw.items():
        for t in steps(datetime.combine(day, time(hour), PARIS), 1):
            if hour == missing and t.minute >= 15:
                continue
            base[t] = value
    return base


def test_an_evening_hour_by_hour():
    day = date(2026, 12, 22)
    base = evening_base(day, {17: 0.3, 18: 1.0, 19: 0.4, 20: 0.4, 21: 0.4})
    sample = evening_sample(day, base, 17, 22)
    assert sample.day == day
    assert sample.kw == pytest.approx({17: 0.3, 18: 1.0, 19: 0.4, 20: 0.4, 21: 0.4})
    assert sample.kwh == pytest.approx(2.5)
    # An hour short of data: no evening.
    holed = evening_base(day, {17: 0.3, 18: 1.0, 19: 0.4, 20: 0.4, 21: 0.4}, missing=19)
    assert evening_sample(day, holed, 17, 22) is None


def test_the_atypical_left_out():
    assert robust([2.4, 2.5, 3.1, 2.6, 9.0]) == [2.4, 2.5, 3.1, 2.6]
    # Most alike: the odd one out still left out.
    assert robust([1.0, 1.0, 1.0, 1.0, 5.0]) == [1.0, 1.0, 1.0, 1.0]
    # All alike, or too few to tell: all kept.
    assert robust([1.0, 1.0, 1.0]) == [1.0, 1.0, 1.0]
    assert robust([1.0, 9.0]) == [1.0, 9.0]


def relaunches(*pairs: tuple[float, float]) -> list[Relaunch]:
    return [
        Relaunch(at(1, 20) + timedelta(days=i), 1.1, kw, 2.0, outdoor)
        for i, (kw, outdoor) in enumerate(pairs)
    ]


def test_used_only_once_enough_samples():
    samples = Samples(relaunch=relaunches((2.0, 6.0), (2.2, 6.0), (2.1, 6.0), (2.3, 6.0)))
    model = model_of(samples)
    assert model.draw == Learnt(pytest.approx(2.15), 4)
    assert model.draw_at(6.0) is None
    samples.add([], relaunches((2.4, 6.0)), [])
    assert model_of(samples).draw_at(6.0) == pytest.approx(2.2)


def test_the_heating_draws_more_when_colder():
    model = model_of(
        Samples(relaunch=relaunches((1.6, 12.0), (1.8, 10.0), (2.0, 8.0), (2.2, 6.0), (2.4, 4.0)))
    )
    assert model.draw_slope == pytest.approx(-0.1)
    assert model.draw_at(8.0) == pytest.approx(2.0)
    assert model.draw_at(5.0) == pytest.approx(2.3)
    # Not beyond what was seen.
    assert model.draw_at(-5.0) == pytest.approx(2.4)
    assert model.draw_at(None) == pytest.approx(2.0)
    # Over a narrow spread of temperatures, the mean.
    narrow = model_of(
        Samples(
            relaunch=relaunches(*((kw, 6.0 + kw) for kw in (1.6, 1.8, 2.0)), (2.2, 7.0), (2.4, 7.5))
        )
    )
    assert narrow.draw_slope == 0.0


def test_cooling_and_relaunch_learnt():
    cooling = [
        Cooling(at(1 + i, 6), 3.0, k, 12.0, 7.0)
        for i, k in enumerate((0.024, 0.026, 0.025, 0.022, 0.028, 0.09))
    ]
    model = model_of(Samples(cooling=cooling, relaunch=relaunches(*[(2.0, 6.0)] * 5)))
    # The sunny morning's 0.09 left out.
    assert model.cooling_k == Learnt(pytest.approx(0.025), 5)
    assert model.rate.usable == pytest.approx(1.1)
    assert model.kwh_per_c.usable == pytest.approx(2.0)


def test_the_evenings_learnt():
    days = [date(2026, 12, d) for d in range(1, 8)]
    evenings = [Evening(d, {20: 0.4, 21: 0.6}) for d in days[:6]]
    # A guest, or the car: left out.
    evenings.append(Evening(days[6], {20: 3.0, 21: 3.0}))
    model = model_of(Samples(evening=evenings))
    assert model.evenings == 6
    assert model.evening == {20: pytest.approx(0.4), 21: pytest.approx(0.6)}
    # From 20:30 to 22:00: half an hour at 0.4, an hour at 0.6.
    assert model.base_kwh(at(22, 20, 30), at(22, 22)) == pytest.approx(0.8)
    # An hour not learnt: the mean of those learnt.
    assert model.base_kwh(at(22, 19), at(22, 20)) == pytest.approx(0.5)
    assert HouseModel().base_kwh(at(22, 20), at(22, 22)) is None


def test_samples_kept_and_read_back():
    samples = Samples()
    samples.add(
        [Cooling(at(1, 6), 3.0, 0.025, 12.0, 7.0)],
        relaunches(*[(2.0, 6.0)] * (KEPT + 3)),
        [Evening(date(2026, 12, 1), {20: 0.4})],
    )
    assert len(samples.relaunch) == KEPT
    # The latest kept.
    assert samples.relaunch[-1].start == at(1, 20) + timedelta(days=KEPT + 2)
    # The same evening read twice: once.
    samples.add([], [], [Evening(date(2026, 12, 1), {20: 0.5})])
    assert samples.evening == [Evening(date(2026, 12, 1), {20: 0.5})]
    again = Samples.from_dict(samples.to_dict())
    assert again.cooling == samples.cooling
    assert again.evening == samples.evening
    assert [s.kw for s in again.relaunch] == [s.kw for s in samples.relaunch]
    # A sample that cannot be read is skipped.
    assert Samples.from_dict({"cooling": [{"start": "nope"}]}).cooling == []


def test_the_preheat_target():
    # Without k: the highest setpoint allowed.
    assert preheat_target(None, 21, 19, 22, 7.0, 16) == 22
    # 7 °C outside, k = 0.025: 22 °C is far short of what 16 hours need.
    assert preheat_target(0.025, 21, 19, 22, 7.0, 16) == 22
    # 15 °C outside: 21 °C holds the floor till 22:00.
    assert preheat_target(0.025, 21, 19, 22, 15.0, 16) is None
    # 14 °C: a little more, in half degrees.
    assert preheat_target(0.025, 21, 19, 23, 14.0, 16) == 21.5
    # Never as cold as the floor outside.
    assert preheat_target(0.025, 21, 19, 22, 20.0, 16) is None
    # Nothing above the setpoint allowed.
    assert preheat_target(0.025, 22, 19, 22, 7.0, 16) is None


def test_the_preheat_start():
    end = at(22, 6)
    # 1.5 °C to gain at 1 °C an hour, a quarter of an hour early.
    assert preheat_start(end, 20.5, 22, 1.0) == at(22, 4, 15)
    assert preheat_start(end, 20.5, 22, 1.5) == at(22, 4, 45)
    # Not before 05:00 (the hot water tank).
    assert preheat_start(end, 20.5, 22, 1.0, at(22, 5)) == at(22, 5)
    # Warm already: half an hour, to hold it.
    assert preheat_start(end, 22.3, 22, 1.0) == at(22, 5, 15)
    # Indoor unknown, rate unknown: as if 1.5 °C were to gain at 1 °C an hour.
    assert preheat_start(end, None, 22, None) == at(22, 4, 15)


def test_a_time_of_the_night():
    start, end = at(21, 22), at(22, 6)
    assert night_time(time(4), start, end) == at(22, 4)
    assert night_time(time(23), start, end) == at(21, 23)
