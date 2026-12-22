"""Peak-hour consumption learnt from the recorder."""

from datetime import datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.tempo_planner import const

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS


@pytest.fixture
def mock_recorder_before_hass(async_setup_recorder_instance) -> None:
    """Start the recorder before Home Assistant."""


def import_hours(
    hass: HomeAssistant,
    kwh_per_hour: dict[int, float],
    statistic_id: str = "sensor.house_energy",
    hours: range = range(24),
) -> None:
    """Hourly statistics of an energy meter, for days of November."""
    rows = []
    total = 0.0
    for day, kwh in sorted(kwh_per_hour.items()):
        start = datetime(2026, 11, day, 0, 0, tzinfo=PARIS)
        for hour in hours:
            total += kwh
            rows.append({"start": dt_util.as_utc(start + timedelta(hours=hour)), "sum": total})
    async_import_statistics(
        hass,
        {
            "mean_type": StatisticMeanType.NONE,
            "has_sum": True,
            "name": None,
            "source": "recorder",
            "statistic_id": statistic_id,
            "unit_class": "energy",
            "unit_of_measurement": "kWh",
        },
        rows,
    )


async def setup_planner(hass: HomeAssistant, **extra: str) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        entry_id="planner",
        data={
            **ENTITIES,
            const.CONF_HOUSE_ENERGY: "sensor.house_energy",
            const.CONF_CAR_CHARGING: "binary_sensor.car_charging",
            **extra,
        },
        options=SETTINGS,
        unique_id=const.DOMAIN,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def later(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Past the refresh cooldown and the store's save delay."""
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def peak(hass: HomeAssistant):
    return hass.states.get("sensor.tempo_planner_peak_hour_consumption")


async def test_peak_load_from_the_recorder(recorder_mock, hass: HomeAssistant, house) -> None:
    # Two full days of history, colours unknown: 0.5 kWh an hour, then 1 kWh.
    import_hours(hass, {21: 0.5, 22: 1.0})
    await async_wait_recording_done(hass)
    await setup_planner(hass)

    # (8 + 16) / 2, instead of the 8 kWh setting.
    assert float(peak(hass).state) == 12.0
    assert peak(hass).attributes["source"] == "history"
    assert peak(hass).attributes["days"] == 2
    assert peak(hass).attributes["color"] == "all"
    # 12 kWh, 3 from the sun: 9 kWh above the 5 % reserve of a 10 kWh battery.
    assert hass.states.get("sensor.tempo_planner_home_battery_target").state == "95"


async def test_car_charging_is_taken_out_of_the_house(
    recorder_mock, hass: HomeAssistant, house
) -> None:
    # The house meter includes the charger: 1 kWh an hour on the 22nd, of which
    # the car took 0.75 kWh an hour from 10:00 to 13:59 (in the sun).
    import_hours(hass, {21: 0.5, 22: 1.0})
    import_hours(hass, {22: 0.75}, "sensor.car_energy", range(10, 14))
    await async_wait_recording_done(hass)
    await setup_planner(hass, **{const.CONF_CAR_ENERGY: "sensor.car_energy"})

    # 8 kWh, then 16 - 4 * 0.75 = 13 kWh: (8 + 13) / 2.
    assert float(peak(hass).state) == 10.5
    assert peak(hass).attributes["days"] == 2


async def test_peak_load_of_tomorrows_colour(
    recorder_mock, hass: HomeAssistant, house, hass_storage, freezer: FrozenDateTimeFactory
) -> None:
    hass_storage["tempo_planner.planner"] = {
        "version": 1,
        "key": "tempo_planner.planner",
        "data": {
            "colors": {
                "2026-11-18": "white",
                "2026-11-19": "white",
                "2026-11-20": "white",
                "2026-11-21": "blue",
                "2026-11-22": "blue",
            }
        },
    }
    # White days at 1 kWh an hour (16 kWh), blue days at 0.5 (8 kWh).
    import_hours(hass, {18: 1.0, 19: 1.0, 20: 1.0, 21: 0.5, 22: 0.5})
    await async_wait_recording_done(hass)
    await setup_planner(hass)

    # Tomorrow is white: the three white days.
    assert float(peak(hass).state) == 16.0
    assert peak(hass).attributes["color"] == "white"
    assert peak(hass).attributes["days"] == 3

    # Tomorrow is blue: only two blue days, so the recent days of any colour.
    hass.states.async_set("sensor.rte_tempo_prochaine_couleur", "Bleu")
    await later(hass, freezer)
    assert float(peak(hass).state) == (16 * 3 + 8 * 2) / 5
    assert peak(hass).attributes["color"] == "all"
    assert peak(hass).attributes["days"] == 5

    # Today's colour was remembered for the days to come.
    assert hass_storage["tempo_planner.planner"]["data"]["colors"]["2026-11-23"] == "blue"


async def test_colours_recorded_before_the_setup(
    recorder_mock, hass: HomeAssistant, house, hass_storage, freezer: FrozenDateTimeFactory
) -> None:
    # The recorder saw two days of today's colour before the planner was set up.
    for day, color in ((21, "Rouge"), (22, "Blanc")):
        freezer.move_to(datetime(2026, 11, day, 6, 30, tzinfo=PARIS))
        hass.states.async_set("sensor.rte_tempo_couleur_actuelle", color)
        await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 16, 0, tzinfo=PARIS))
    hass.states.async_set("sensor.rte_tempo_couleur_actuelle", "Bleu")
    await async_wait_recording_done(hass)

    await setup_planner(hass)
    await later(hass, freezer)
    colors = hass_storage["tempo_planner.planner"]["data"]["colors"]
    assert colors == {"2026-11-21": "red", "2026-11-22": "white", "2026-11-23": "blue"}


@pytest.mark.parametrize("stopped_over_midnight", [False, True])
async def test_review_of_the_last_day(
    recorder_mock,
    hass: HomeAssistant,
    house,
    hass_storage,
    freezer: FrozenDateTimeFactory,
    stopped_over_midnight: bool,
) -> None:
    async def at(day: int, hour: int, minute: int = 0) -> None:
        freezer.move_to(datetime(2026, 11, day, hour, minute, tzinfo=PARIS))
        # The coordinator's 15-minute timer runs on the loop's clock, which the
        # freezer does not move: fire it explicitly.
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))
        await hass.async_block_till_done(wait_background_tasks=True)

    # The afternoon before (the house fixture): a white day tomorrow, the battery
    # at 20 %.
    await setup_planner(hass)
    # 8 kWh forecast (no history yet), 3 from the sun: charge to 55 %.
    assert hass.states.get("sensor.tempo_planner_home_battery_target").state == "55"

    # The night: the EcoFlow battery charges as well, and the car tops up from
    # 22:00 to 22:42 on its own program.
    for day, hour, minute, entity, value in (
        (23, 21, 15, "sensor.battery_soc", "10"),
        (23, 21, 30, "sensor.car_battery", "75"),
        (23, 21, 30, "binary_sensor.car_charging", "off"),
        (23, 22, 0, "binary_sensor.car_charging", "on"),
        (23, 22, 42, "binary_sensor.car_charging", "off"),
        (23, 22, 43, "sensor.car_battery", "80"),
        (24, 1, 0, "sensor.battery_soc", "60"),
        (24, 5, 0, "sensor.battery_soc", "58"),
    ):
        await at(day, hour, minute)
        hass.states.async_set(entity, value)
        await async_wait_recording_done(hass)

    # The morning: the night just over is reviewed, the day not yet.
    await at(24, 6, 30)
    battery = hass.states.get("sensor.tempo_planner_last_night_s_battery")
    assert battery.state == "agreed_charge"
    assert battery.attributes["day"] == "2026-11-24"
    car = hass.states.get("sensor.tempo_planner_last_night_s_car_charge")
    assert float(car.state) == 4.83
    last_day = hass.states.get("sensor.tempo_planner_last_day_s_peak_hour_consumption")
    assert last_day.state == "unknown"

    # The white day uses 16 kWh during peak hours; the review comes after midnight.
    await at(24, 23)
    import_hours(hass, {24: 1.0})
    await async_wait_recording_done(hass)
    if stopped_over_midnight:
        # Not running when the 24th ended: only its night was reviewed; its
        # peak hours are reviewed with the next day's.
        await at(26, 0, 30)
        await at(26, 1)
        reviews = hass_storage["tempo_planner.planner"]["data"]["reviews"]
        assert reviews["2026-11-24"]["actual_kwh"] == 16.0
        assert reviews["2026-11-24"]["soc_max"] == 60.0
        return
    await at(25, 0, 30)

    last_day = hass.states.get("sensor.tempo_planner_last_day_s_peak_hour_consumption")
    assert float(last_day.state) == 16.0
    assert last_day.attributes["day"] == "2026-11-24"
    assert last_day.attributes["forecast"] == 8.0
    assert last_day.attributes["error"] == -8.0
    assert last_day.attributes["mean_abs_error"] == 8.0

    battery = hass.states.get("sensor.tempo_planner_last_night_s_battery")
    assert battery.state == "agreed_charge"
    assert battery.attributes["level_start"] == 10.0
    assert battery.attributes["level_max"] == 60.0
    assert battery.attributes["level_end"] == 58.0
    assert battery.attributes["agreement"] == 100

    car = hass.states.get("sensor.tempo_planner_last_night_s_car_charge")
    # 5 % of 87 kWh at 90 %.
    assert float(car.state) == 4.83
    assert car.attributes["start"] == "2026-11-23T22:00:00+01:00"
    assert car.attributes["end"] == "2026-11-23T22:42:00+01:00"
    assert car.attributes["planned_start"] == "2026-11-23T22:00:00+01:00"
    assert car.attributes["start_offset"] == 0

    # Kept for the summaries after a restart.
    await at(25, 1)
    reviews = hass_storage["tempo_planner.planner"]["data"]["reviews"]
    assert reviews["2026-11-24"]["actual_kwh"] == 16.0
