"""Load shedding rules, without Home Assistant."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from custom_components.tempo_planner.planner import Color
from custom_components.tempo_planner.shedding import (
    Appliance,
    Behaviour,
    EarlyCandidate,
    Hours,
    PowerSettings,
    early_return_step,
    is_running,
    needs_keeping,
    problems,
    tariff_until,
    usable_kwh,
)

PARIS = ZoneInfo("Europe/Paris")
START, END = time(22), time(6)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=PARIS)


TREE = Appliance(id="tree", name="Tree", entity_id="light.tree")


def test_shed_during_red_peak_hours_only():
    assert tariff_until(TREE, at(26, 6), Color.RED, START, END) == at(26, 22)
    assert tariff_until(TREE, at(26, 21, 59), Color.RED, START, END) == at(26, 22)
    assert tariff_until(TREE, at(26, 22), Color.RED, START, END) is None
    # Before 06:00 the day in progress is still the previous one.
    assert tariff_until(TREE, at(26, 5, 59), Color.RED, START, END) is None


def test_not_shed_on_other_colours_or_when_disabled():
    assert tariff_until(TREE, at(26, 10), Color.WHITE, START, END) is None
    assert tariff_until(TREE, at(26, 10), Color.UNKNOWN, START, END) is None
    disabled = Appliance(id="t", name="T", entity_id="light.t", enabled=False)
    assert tariff_until(disabled, at(26, 10), Color.RED, START, END) is None


def test_white_days_when_chosen():
    both = Appliance(
        id="t", name="T", entity_id="light.t", colors=frozenset({Color.WHITE, Color.RED})
    )
    assert tariff_until(both, at(26, 10), Color.WHITE, START, END) == at(26, 22)


def test_whole_tempo_day():
    day = Appliance(id="t", name="T", entity_id="light.t", hours=Hours.DAY)
    assert tariff_until(day, at(26, 10), Color.RED, START, END) == at(27, 6)
    assert tariff_until(day, at(26, 23), Color.RED, START, END) == at(27, 6)
    # After midnight, the red day goes on until 06:00.
    assert tariff_until(day, at(27, 3), Color.RED, START, END) == at(27, 6)


def test_running():
    car = Appliance(id="c", name="Car", entity_id="sensor.car", behaviour=Behaviour.ALERT)
    assert is_running(car, "3000")
    assert not is_running(car, "20")
    assert is_running(car, "on")
    assert not is_running(car, "off")
    assert not is_running(car, None)
    plug = Appliance(
        id="c",
        name="Car",
        entity_id="sensor.car",
        behaviour=Behaviour.ALERT,
        running_states=("charge_in_progress",),
    )
    assert is_running(plug, "charge_in_progress")
    assert not is_running(plug, "waiting_for_current_charge")


def test_problems():
    assert problems(TREE) == []
    assert problems(Appliance(id="s", name="S", entity_id="sensor.s")) == ["domain_cannot_turn_off"]
    reduced = Appliance(
        id="r", name="R", entity_id="input_select.radiator", behaviour=Behaviour.REDUCED
    )
    assert problems(reduced) == ["reduced_option_missing"]
    assert problems(
        Appliance(
            id="r", name="R", entity_id="light.r", behaviour=Behaviour.REDUCED, reduced_option="Eco"
        )
    ) == ["domain_has_no_mode"]
    assert problems(
        Appliance(id="t", name="T", entity_id="light.t", notify="persistent_notification")
    ) == ["notify_not_a_notify_service"]
    assert problems(Appliance(id="t", name="T", entity_id="light.t", colors=frozenset())) == [
        "no_color"
    ]


def test_round_trip():
    appliance = Appliance(
        id="r",
        name="Radiator",
        entity_id="climate.bathroom",
        behaviour=Behaviour.REDUCED,
        reduced_option="eco",
        colors=frozenset({Color.WHITE, Color.RED}),
        hours=Hours.DAY,
        notify="notify.phone",
        priority=3,
        power_kw=1.5,
    )
    data = appliance.to_dict()
    assert data["colors"] == ["red", "white"]
    assert Appliance.from_dict(data) == appliance


def test_current_color_at_the_start_of_the_day():
    from custom_components.tempo_planner.shedding import current_color

    start = at(27, 6)
    # 06:00:00, the entity still shows yesterday's red: the announced white wins.
    assert current_color(Color.RED, at(26, 6), Color.WHITE, start) is Color.WHITE
    # Updated since the day started: the entity wins.
    assert current_color(Color.WHITE, at(27, 6, 1), Color.WHITE, start) is Color.WHITE
    assert current_color(Color.BLUE, at(27, 6, 1), Color.WHITE, start) is Color.BLUE
    # Nothing announced: the entity, as before.
    assert current_color(Color.RED, at(26, 6), None, start) is Color.RED
    assert current_color(Color.RED, at(26, 6), Color.UNKNOWN, start) is Color.RED
    assert current_color(Color.UNKNOWN, None, Color.RED, start) is Color.RED


def test_schedules():
    from custom_components.tempo_planner.shedding import scheduled_state

    tree = Appliance(
        id="t",
        name="Tree",
        entity_id="light.tree",
        schedule_blue="schedule.tree",
        schedule_white="schedule.tree_white",
    )
    assert tree.schedule_for(Color.BLUE) == "schedule.tree"
    assert tree.schedule_for(Color.WHITE) == "schedule.tree_white"
    assert tree.schedule_for(Color.RED) is None
    assert tree.schedule_for(Color.UNKNOWN) is None
    assert tree.schedules == ["schedule.tree", "schedule.tree_white"]
    assert scheduled_state(tree, True) == "on"
    assert scheduled_state(tree, False) == "off"
    assert Appliance.from_dict(tree.to_dict()) == tree

    radiator = Appliance(
        id="r",
        name="R",
        entity_id="input_select.r",
        behaviour=Behaviour.REDUCED,
        reduced_option="Eco",
        normal_option="Confort",
        schedule_blue="schedule.r",
    )
    assert scheduled_state(radiator, True) == "Confort"
    assert scheduled_state(radiator, False) == "Eco"
    assert problems(radiator) == []


def test_schedule_problems():
    assert problems(
        Appliance(
            id="r",
            name="R",
            entity_id="input_select.r",
            behaviour=Behaviour.REDUCED,
            reduced_option="Eco",
            schedule_blue="schedule.r",
        )
    ) == ["normal_option_missing"]
    assert problems(
        Appliance(
            id="c",
            name="C",
            entity_id="sensor.c",
            behaviour=Behaviour.ALERT,
            schedule_red="schedule.c",
        )
    ) == ["alert_has_no_schedule"]
    assert problems(
        Appliance(id="t", name="T", entity_id="light.t", schedule_blue="input_boolean.t")
    ) == ["schedule_not_a_schedule"]


def _power():
    from custom_components.tempo_planner.shedding import PowerSettings

    return PowerSettings(
        enabled=True,
        power_entity="sensor.grid",
        soft_limit_kw=6,
        hard_limit_kw=9,
        soft_delay_s=120,
        hard_delay_s=5,
        restore_delay_s=300,
    )


def _candidates():
    from custom_components.tempo_planner.shedding import Candidate

    tree = Appliance(id="tree", name="Tree", entity_id="light.tree", priority=0)
    radiator = Appliance(id="rad", name="Rad", entity_id="switch.rad", priority=1)
    car = Appliance(id="car", name="Car", entity_id="switch.car", priority=2, hard_only=True)
    return [Candidate(tree, 0.1), Candidate(radiator, 1.5), Candidate(car, 7.0)]


def test_power_soft_limit_one_at_a_time():
    from custom_components.tempo_planner.shedding import PowerTimers, power_step

    settings, timers, candidates = _power(), PowerTimers(), _candidates()
    t0 = at(26, 10)
    from datetime import timedelta

    assert power_step(t0, 7, 6, 9, settings, timers, [], candidates).shed == ()
    assert (
        power_step(t0 + timedelta(seconds=119), 7, 6, 9, settings, timers, [], candidates).shed
        == ()
    )
    decision = power_step(t0 + timedelta(seconds=120), 7, 6, 9, settings, timers, [], candidates)
    assert decision.shed == ("tree",)
    # The delay starts again before the next one.
    later = t0 + timedelta(seconds=180)
    assert power_step(later, 7, 6, 9, settings, timers, [], candidates[1:]).shed == ()
    # A short peak under the limit resets it.
    assert power_step(later, 5, 6, 9, settings, timers, [], candidates[1:]).shed == ()
    assert (
        power_step(
            later + timedelta(seconds=150), 7, 6, 9, settings, timers, [], candidates[1:]
        ).shed
        == ()
    )


def test_power_soft_limit_leaves_hard_only_appliances():
    from custom_components.tempo_planner.shedding import PowerTimers, power_step

    settings, timers = _power(), PowerTimers()
    car_only = _candidates()[2:]
    power_step(at(26, 10), 7, 6, 9, settings, timers, [], car_only)
    assert power_step(at(26, 10, 5), 7, 6, 9, settings, timers, [], car_only).shed == ()


def test_power_hard_limit_sheds_as_many_as_needed():
    from datetime import timedelta

    from custom_components.tempo_planner.shedding import Candidate, PowerTimers, power_step

    settings, timers, candidates = _power(), PowerTimers(), _candidates()
    t0 = at(26, 10)
    assert power_step(t0, 10, 6, 9, settings, timers, [], candidates).shed == ()
    decision = power_step(t0 + timedelta(seconds=5), 10, 6, 9, settings, timers, [], candidates)
    # 10 - 0.1 - 1.5 = 8.4 kW: under 9 after the radiator, the car stays.
    assert decision.shed == ("tree", "rad")
    # Unknown power: one, then measure again.
    unknown = [Candidate(c.appliance, None) for c in candidates]
    timers = PowerTimers()
    power_step(t0, 12, 6, 9, settings, timers, [], unknown)
    assert power_step(t0 + timedelta(seconds=5), 12, 6, 9, settings, timers, [], unknown).shed == (
        "tree",
    )
    # Hard-only appliances go too above the hard limit.
    timers = PowerTimers()
    power_step(t0, 15, 6, 9, settings, timers, [], candidates)
    assert power_step(
        t0 + timedelta(seconds=5), 15, 6, 9, settings, timers, [], candidates
    ).shed == (
        "tree",
        "rad",
        "car",
    )


def test_power_restores_the_last_one_with_room_for_it():
    from datetime import timedelta

    from custom_components.tempo_planner.shedding import PowerShed, PowerTimers, power_step

    settings, timers = _power(), PowerTimers()
    shed = [PowerShed("tree", 0.1), PowerShed("rad", 1.5)]
    t0 = at(26, 10)
    # 4.5 + 1.5 = 6 > 6 - 0.5: no room for the radiator.
    assert power_step(t0, 4.5, 6, 9, settings, timers, shed, []).restore == ()
    assert (
        power_step(t0 + timedelta(seconds=400), 4.5, 6, 9, settings, timers, shed, []).restore == ()
    )
    # 3 + 1.5 = 4.5 < 5.5: back after the delay, the last one first.
    assert power_step(t0, 3, 6, 9, settings, timers, shed, []).restore == ()
    assert power_step(t0 + timedelta(seconds=300), 3, 6, 9, settings, timers, shed, []).restore == (
        "rad",
    )


def test_power_reading_lost():
    from datetime import timedelta

    from custom_components.tempo_planner.shedding import PowerShed, PowerTimers, power_step

    settings, timers = _power(), PowerTimers()
    shed = [PowerShed("tree", 0.1), PowerShed("rad", 1.5)]
    assert power_step(at(26, 10), None, 6, 9, settings, timers, shed, _candidates()).shed == ()
    decision = power_step(
        at(26, 10) + timedelta(seconds=300), None, 6, 9, settings, timers, shed, _candidates()
    )
    assert decision.restore == ("rad", "tree")


def test_power_helpers():
    from custom_components.tempo_planner.shedding import (
        PowerLevel,
        PowerSettings,
        power_level,
        to_kw,
    )

    settings = PowerSettings(soft_limit_kw=6, hard_limit_kw=9, soft_limits={"red_peak": 3})
    assert settings.soft_for(Color.RED, offpeak=False) == 3
    assert settings.soft_for(Color.RED, offpeak=True) == 6
    assert settings.soft_for(Color.UNKNOWN, offpeak=False) == 6
    assert PowerSettings.from_dict(settings.to_dict()) == settings
    assert to_kw("1500", "W") == 1.5
    assert to_kw("1.5", "kW") == 1.5
    # The meter's apparent power, against the subscription in kVA.
    assert to_kw("4500", "VA") == 4.5
    assert to_kw("4.5", "kVA") == 4.5
    assert to_kw("unknown", "W") is None
    assert power_level(10, 6, 9) is PowerLevel.HARD
    assert power_level(7, 6, 9) is PowerLevel.SOFT
    assert power_level(5, 6, 9) is PowerLevel.NONE
    assert power_level(None, 6, 9) is PowerLevel.NONE


WATER = Appliance(
    id="water",
    name="Hot water",
    entity_id="select.dhw_mode",
    behaviour=Behaviour.REDUCED,
    reduced_option="Off",
    keep_entity="sensor.dhw_level",
    keep_at=2,
)


def test_kept_while_the_keep_entity_is_low():
    assert needs_keeping(WATER, "2.0")
    assert needs_keeping(WATER, "1")
    assert not needs_keeping(WATER, "3.0")
    # A sensor out for a while hands nothing back.
    assert not needs_keeping(WATER, None)
    assert not needs_keeping(WATER, "unavailable")
    assert not needs_keeping(TREE, "0")


def test_keep_needs_both_fields():
    assert problems(WATER) == []
    half = Appliance.from_dict({**WATER.to_dict(), "keep_at": None})
    assert problems(half) == ["keep_incomplete"]
    assert Appliance.from_dict(WATER.to_dict()) == WATER


# --- Early return on the battery ---------------------------------------------

EARLY = PowerSettings(early_enabled=True, early_act=True)
HEATING = EarlyCandidate("heating", 2.2)


def early(now, soc, base, *candidates, house=None, grid=0.0, timers=None, settings=EARLY):
    return early_return_step(
        now,
        at(22, 22),
        usable_kwh(soc, 10, 5),
        base,
        base if house is None else house,
        grid,
        6.0,
        settings,
        list(candidates) or [HEATING],
        {} if timers is None else timers,
    )


def test_usable_above_the_reserve():
    assert usable_kwh(54, 10, 5) == 4.9
    assert usable_kwh(3, 10, 5) == 0


def test_the_evening_of_22_december_replayed():
    """Heating at 2.2 kW on top of 0.6 kW, 1 kWh of margin: what the battery held."""
    # 18:00, 75 %: 7 kWh, but 4 hours at 2.8 kW need 11.2.
    assert early(at(22, 18), 75, 0.6).surplus_kwh == -5.2
    # 20:30, 54 %: 4.9 kWh against 4.2, short of the margin.
    assert early(at(22, 20, 30), 54, 0.6).release == ()
    # 21:00, 47 %: 4.2 kWh against 2.8, the margin kept: covered.
    timers: dict = {}
    covered = early(at(22, 21), 47, 0.6, timers=timers)
    assert covered.surplus_kwh == 0.4
    assert covered.release == ()
    # Back once covered for ten minutes.
    assert early(at(22, 21, 10), 46, 0.6, timers=timers).release == ("heating",)


def test_back_only_once_covered_long_enough():
    timers: dict = {}
    assert early(at(22, 21), 60, 0.6, timers=timers).release == ()
    # Short for a moment: the ten minutes start again.
    assert early(at(22, 21, 5), 20, 0.6, timers=timers).release == ()
    assert early(at(22, 21, 12), 60, 0.6, timers=timers).release == ()
    assert early(at(22, 21, 22), 60, 0.6, timers=timers).release == ("heating",)


def test_shed_again_when_the_battery_no_longer_covers_it():
    back = EarlyCandidate("heating", 2.2, back=True)
    timers: dict = {}
    # 1 hour left: 2.8 kWh needed, 3.0 left. The margin is gone but it still holds.
    assert early(at(22, 21), 35, 0.6, back, timers=timers).shed == ()
    # Short now, but for five minutes before it is shed again.
    assert early(at(22, 21, 1), 30, 0.6, back, timers=timers).shed == ()
    assert early(at(22, 21, 6), 29, 0.6, back, timers=timers).shed == ("heating",)


def test_shed_again_when_the_house_draws_from_the_grid():
    back = EarlyCandidate("heating", 2.2, back=True)
    timers: dict = {}
    assert early(at(22, 21), 80, 0.6, back, grid=1.2, timers=timers).shed == ()
    assert early(at(22, 21, 5), 80, 0.6, back, grid=1.2, timers=timers).shed == ("heating",)


def test_never_back_twice_in_an_evening():
    done = EarlyCandidate("heating", 2.2, done=True)
    assert early(at(22, 21), 100, 0.6, done).release == ()


def test_the_most_wanted_first_one_at_a_time():
    heating = EarlyCandidate("heating", 2.2)
    towel = EarlyCandidate("towel", 0.5)
    timers: dict = {}
    first = early(at(22, 20), 100, 0.6, heating, towel, timers=timers)
    assert first.next_id == "heating"
    assert early(at(22, 20, 10), 100, 0.6, heating, towel, timers=timers).release == ("heating",)
    # The heating back counts in what the towel rail needs.
    heating = EarlyCandidate("heating", 2.2, back=True)
    nxt = early(at(22, 20, 11), 100, 0.6, heating, towel, house=2.8, timers=timers)
    assert nxt.next_id == "towel"
    assert nxt.surplus_kwh == round(9.5 - (0.6 + 2.2 + 0.5) * (109 / 60) - 1, 2)


def test_not_over_the_inverter():
    timers: dict = {}
    early(at(22, 21), 100, 4.5, timers=timers)
    # 4.5 kW drawn already: 2.2 more would go over the 6 kW inverter.
    assert early(at(22, 21, 10), 100, 4.5, timers=timers).release == ()


def test_the_evenings_learnt_instead_of_the_power_now():
    # 21:00, 47 %: 4.2 kWh. Cooking now (1.5 kW), but the evenings before used
    # 0.4 kWh from 21:00 to 22:00: covered, the margin kept.
    learnt = early_return_step(
        at(22, 21),
        at(22, 22),
        usable_kwh(47, 10, 5),
        1.5,
        1.5,
        0.0,
        6.0,
        EARLY,
        [HEATING],
        {},
        base_kwh=0.4,
    )
    assert learnt.surplus_kwh == 0.6
    # The power now all along: short.
    assert early(at(22, 21), 47, 1.5).surplus_kwh == -0.5
