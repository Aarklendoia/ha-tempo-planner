"""The energy tab, read from the recorder's statistics."""

from datetime import date, datetime, timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.tempo_planner.energy_history import (
    _async_avoided,
    async_day_summary,
    async_energy_history,
)
from custom_components.tempo_planner.planner import DEFAULT_PRICES

from .conftest import PARIS
from .test_history import import_hours, setup_planner


@pytest.fixture
def mock_recorder_before_hass(async_setup_recorder_instance) -> None:
    """Start the recorder before Home Assistant."""


def by_day(result: dict) -> dict:
    return {d["day"]: d for d in result["days"]}


async def test_energy_from_the_house_meter(
    recorder_mock, hass: HomeAssistant, house, hass_ws_client
) -> None:
    hass.states.async_set("sensor.price_white_peak", "0.2")
    entry = await setup_planner(hass)
    import_hours(hass, {21: 1.0, 22: 1.0})
    await async_wait_recording_done(hass)

    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "tempo_planner/energy/history"})
    reply = await client.receive_json()
    assert reply["success"], reply
    result = reply["result"]
    assert result["source"] == "house"
    assert result["entities"] == ["sensor.house_energy"]
    assert (result["solar"], result["battery"]) == (False, False)
    assert result["today"] == "2026-11-23"
    assert result["season_start"] == "2026-09-01"
    # Today is blue (the fixture), in peak hours at 16:00.
    assert result["current"] == "blue_peak"
    assert result["prices"]["white_peak"] == 0.2
    assert "white_peak" not in result["default_prices"]

    days = by_day(result)
    # The 21st: 06:00 to 22:00 in peak hours, then its night up to 06:00 on the 22nd.
    assert days["2026-11-21"]["peak_kwh"] == 16
    assert days["2026-11-21"]["offpeak_kwh"] == 8
    # Colour unknown: priced as white.
    assert days["2026-11-21"]["color"] == "unknown"
    assert days["2026-11-21"]["peak_eur"] == pytest.approx(3.2)
    # The 22nd: its night is not over in the statistics (up to 23:00).
    assert days["2026-11-22"]["peak_kwh"] == 16
    assert days["2026-11-22"]["offpeak_kwh"] == 2

    # One day, hour by hour: its 24 hours from 06:00, the night's last.
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/energy/history",
            "first": "2026-11-21",
            "last": "2026-11-21",
            "hourly": True,
        }
    )
    reply = await client.receive_json()
    assert reply["success"], reply
    day = reply["result"]
    assert (day["first"], day["last"]) == ("2026-11-21", "2026-11-21")
    assert [d["day"] for d in day["days"]] == ["2026-11-21"]
    hours = day["hours"]
    assert len(hours) == 24
    assert hours[0]["start"] == "2026-11-21T06:00:00+01:00"
    assert (hours[0]["offpeak"], hours[-1]["offpeak"]) == (False, True)
    assert hours[0]["kwh"] == 1

    # The calendar day: from midnight, its first hours the 21st's night.
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/energy/history",
            "first": "2026-11-22",
            "last": "2026-11-22",
            "calendar": True,
            "hourly": True,
        }
    )
    reply = await client.receive_json()
    assert reply["success"], reply
    day = reply["result"]
    assert day["calendar"] is True
    assert [d["day"] for d in day["days"]] == ["2026-11-22"]
    assert day["hours"][0]["start"] == "2026-11-22T00:00:00+01:00"
    calendar = day["days"][0]
    assert (calendar["early_kwh"], calendar["peak_kwh"], calendar["offpeak_kwh"]) == (6, 16, 2)
    assert calendar["early_color"] == "unknown"

    await client.send_json_auto_id(
        {"type": "tempo_planner/energy/history", "first": "2026-11-22", "last": "2026-11-21"}
    )
    assert not (await client.receive_json())["success"]
    assert entry.runtime_data is not None


async def test_energy_from_the_energy_dashboard(recorder_mock, hass: HomeAssistant, house) -> None:
    """The grid import of the Energy dashboard, rather than the house meter."""
    entry = await setup_planner(hass, car_energy_entity="sensor.car_energy")
    assert await async_setup_component(hass, "energy", {})
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    await manager.async_update(
        {
            "energy_sources": [
                {
                    "type": "grid",
                    "stat_energy_from": "sensor.grid_import",
                    "stat_energy_to": None,
                    "stat_cost": None,
                    "entity_energy_price": None,
                    "number_energy_price": None,
                    "stat_compensation": None,
                    "entity_energy_price_export": None,
                    "number_energy_price_export": None,
                    "cost_adjustment_day": 0,
                },
                {"type": "solar", "stat_energy_from": "sensor.solar"},
                {
                    "type": "battery",
                    "stat_energy_from": "sensor.battery_out",
                    "stat_energy_to": "sensor.battery_in",
                },
            ]
        }
    )
    import_hours(hass, {21: 0.5, 22: 0.5}, statistic_id="sensor.grid_import")
    import_hours(hass, {21: 1.0, 22: 1.0})
    import_hours(hass, {21: 0.25}, statistic_id="sensor.solar", hours=range(10, 14))
    import_hours(hass, {21: 0.5}, statistic_id="sensor.battery_in", hours=range(2, 4))
    import_hours(hass, {21: 0.25}, statistic_id="sensor.battery_out", hours=range(18, 20))
    import_hours(hass, {21: 0.25}, statistic_id="sensor.car_energy", hours=range(22, 24))
    await async_wait_recording_done(hass)

    result = await async_energy_history(hass, entry.runtime_data)
    assert result["source"] == "grid"
    assert result["entities"] == ["sensor.grid_import"]
    assert (result["solar"], result["battery"], result["car"]) == (True, True, True)
    days = by_day(result)
    assert days["2026-11-21"]["peak_kwh"] == 8
    # The 21st's noon solar, all to the house; the battery's evening.
    assert days["2026-11-21"]["peak_solar_kwh"] == 1
    assert days["2026-11-21"]["peak_battery_kwh"] == 0.5
    # Charged from the grid the night before, at the 20th's off-peak hours.
    assert days["2026-11-20"]["offpeak_charge_kwh"] == 1
    # The car from 22:00 on the 21st, the start of its night.
    assert days["2026-11-21"]["offpeak_car_kwh"] == 0.5


async def test_what_the_shedding_saved(
    recorder_mock, hass: HomeAssistant, house, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    """A heater off over a red day's peak hours, priced at the red peak price."""
    async_mock_service(hass, "switch", "turn_off")
    async_mock_service(hass, "switch", "turn_on")
    hass.states.async_set("sensor.price_red_peak", "0.7")
    hass.states.async_set("switch.heater", "on")
    entry = await setup_planner(hass, **{"price_red_peak_entity": "sensor.price_red_peak"})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/appliances/save",
            "appliance": {"name": "Heater", "entity_id": "switch.heater", "power_kw": 1.5},
        }
    )
    assert (await client.receive_json())["success"]
    # 16:00, red: shed until 22:00.
    hass.states.async_set("sensor.rte_tempo_couleur_actuelle", "Rouge")
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)
    at = datetime(2026, 11, 23, 22, 0, tzinfo=PARIS)
    freezer.move_to(at)
    async_fire_time_changed(hass, at)
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)

    result = await async_energy_history(hass, entry.runtime_data)
    today = by_day(result)["2026-11-23"]
    # Its set power over six hours; the recorder's copy counted once.
    assert today["color"] == "red"
    assert today["peak_shed_kwh"] == pytest.approx(9)
    assert today["peak_shed_eur"] == pytest.approx(9 * 0.7)
    assert today["offpeak_shed_kwh"] == 0


async def test_what_each_device_used(recorder_mock, hass: HomeAssistant, house) -> None:
    """The Energy dashboard's devices, by Tempo day; without it, none."""
    entry = await setup_planner(hass)
    import_hours(hass, {21: 1.0})
    import_hours(hass, {21: 0.5}, statistic_id="sensor.pump_energy")
    import_hours(hass, {21: 0.1}, statistic_id="sensor.backup_energy", hours=range(7, 9))
    await async_wait_recording_done(hass)

    # The house meter alone: no device.
    result = await async_energy_history(
        hass, entry.runtime_data, date(2026, 11, 21), date(2026, 11, 21), devices=True
    )
    assert result["days"][0]["devices"] == []
    # Not asked for: not read.
    result = await async_energy_history(hass, entry.runtime_data, date(2026, 11, 21))
    assert "devices" not in result["days"][0]

    assert await async_setup_component(hass, "energy", {})
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    await manager.async_update(
        {
            "energy_sources": [
                {
                    "type": "grid",
                    "stat_energy_from": "sensor.house_energy",
                    "stat_energy_to": None,
                    "stat_cost": None,
                    "entity_energy_price": None,
                    "number_energy_price": None,
                    "stat_compensation": None,
                    "entity_energy_price_export": None,
                    "number_energy_price_export": None,
                    "cost_adjustment_day": 0,
                }
            ],
            "device_consumption": [
                {"stat_consumption": "sensor.pump_energy", "name": "Heat pump"},
                {
                    "stat_consumption": "sensor.backup_energy",
                    "name": "Backup",
                    "included_in_stat": "sensor.pump_energy",
                },
            ],
        }
    )
    result = await async_energy_history(
        hass, entry.runtime_data, date(2026, 11, 21), date(2026, 11, 21), devices=True
    )
    devices = {d["id"]: d for d in result["days"][0]["devices"]}
    # From 06:00 on the 21st: 16 hours of peak, the night up to midnight.
    pump = devices["sensor.pump_energy"]
    assert (pump["peak_kwh"], pump["offpeak_kwh"]) == (8.0, 1.0)
    # A Tempo day has no early hours.
    assert "early_kwh" not in pump
    assert devices["sensor.backup_energy"]["parent"] == "sensor.pump_energy"
    assert devices["sensor.backup_energy"]["peak_kwh"] == 0.2
    rest = devices["unidentified"]
    assert (rest["peak_kwh"], rest["offpeak_kwh"]) == (8.0, 1.0)

    # The calendar day, hour by hour, as the Uses tab asks for it: from midnight,
    # the night before's end in its off-peak hours.
    result = await async_energy_history(
        hass,
        entry.runtime_data,
        date(2026, 11, 21),
        date(2026, 11, 21),
        hourly=True,
        devices=True,
        calendar=True,
    )
    assert result["hours"][0]["start"] == "2026-11-21T00:00:00+01:00"
    assert len(result["hours"]) == 24
    pump = {d["id"]: d for d in result["days"][0]["devices"]}["sensor.pump_energy"]
    assert (pump["peak_kwh"], pump["offpeak_kwh"]) == (8.0, 3.0 + 1.0)
    # Of which the night before's end, told apart for its colour; unknown, priced as white.
    assert pump["early_kwh"] == 3.0
    assert pump["early_eur"] == pytest.approx(3.0 * DEFAULT_PRICES["white_offpeak"])

    summary = await async_day_summary(hass, entry.runtime_data, date(2026, 11, 21))
    assert summary is not None
    assert summary.peak_kwh == 16
    assert summary.top == [("Heat pump", 8.0, pytest.approx(8.0 * DEFAULT_PRICES["white_peak"]))]


async def test_energy_compared_with_the_billed_meters(
    recorder_mock, hass: HomeAssistant, house
) -> None:
    """An off-peak and a peak meter: the days they cover, side by side."""
    hass.states.async_set("sensor.price_white_peak", "0.2")
    entry = await setup_planner(
        hass,
        billed_offpeak_entity="sensor.linky_hc",
        billed_peak_entity="sensor.linky_hp",
    )
    import_hours(hass, {21: 1.0, 22: 1.0})
    import_hours(hass, {21: 0.5}, statistic_id="sensor.linky_hc", hours=range(22, 24))
    import_hours(hass, {21: 1.1}, statistic_id="sensor.linky_hp", hours=range(6, 22))
    await async_wait_recording_done(hass)

    result = await async_energy_history(hass, entry.runtime_data, date(2026, 11, 21))
    assert result["billed"] == ["sensor.linky_hc", "sensor.linky_hp"]
    days = by_day(result)
    day = days["2026-11-21"]
    assert (day["peak_kwh"], day["billed_peak_kwh"]) == (16, pytest.approx(17.6))
    assert day["billed_offpeak_kwh"] == 1
    # Colour unknown: priced as white, as the computed figures are.
    assert day["billed_peak_eur"] == pytest.approx(17.6 * 0.2)
    assert day["billed_offpeak_eur"] == pytest.approx(DEFAULT_PRICES["white_offpeak"])
    # Not covered by the billed meters yet: no comparison.
    assert "billed_peak_kwh" not in days["2026-11-22"]


async def test_billed_meters_left_out_when_incomplete(
    recorder_mock, hass: HomeAssistant, house
) -> None:
    entry = await setup_planner(hass, billed_offpeak_entity="sensor.linky_hc")
    import_hours(hass, {21: 1.0})
    import_hours(hass, {21: 0.5}, statistic_id="sensor.linky_hc")
    await async_wait_recording_done(hass)

    result = await async_energy_history(hass, entry.runtime_data, date(2026, 11, 21))
    assert result["billed"] == []
    assert "billed_offpeak_kwh" not in by_day(result)["2026-11-21"]


async def test_energy_compared_with_one_billed_meter(
    recorder_mock, hass: HomeAssistant, house
) -> None:
    """One meter of everything, as an Enedis import gives it: split by the off-peak hours."""
    entry = await setup_planner(hass, billed_total_entity="sensor.linky")
    import_hours(hass, {21: 1.0})
    import_hours(hass, {21: 1.0}, statistic_id="sensor.linky")
    await async_wait_recording_done(hass)

    result = await async_energy_history(hass, entry.runtime_data, date(2026, 11, 21))
    assert result["billed"] == ["sensor.linky"]
    day = by_day(result)["2026-11-21"]
    # Its night not over in the statistics: 22:00 to 24:00 only.
    assert (day["billed_peak_kwh"], day["billed_offpeak_kwh"]) == (16, 2)
    assert (day["peak_kwh"], day["offpeak_kwh"]) == (16, 2)


async def test_a_grid_meter_of_ones_own(recorder_mock, hass: HomeAssistant, house) -> None:
    """It replaces the Energy dashboard's import, not its solar; without the dashboard too."""
    entry = await setup_planner(hass, grid_energy_entity="sensor.clamp")
    import_hours(hass, {21: 1.0}, statistic_id="sensor.clamp")
    import_hours(hass, {21: 3.0}, statistic_id="sensor.linky")
    import_hours(hass, {21: 0.5}, statistic_id="sensor.solar")
    await async_wait_recording_done(hass)
    day = date(2026, 11, 21)
    result = await async_energy_history(hass, entry.runtime_data, day, day)
    assert (result["source"], result["entities"]) == ("own_grid", ["sensor.clamp"])
    assert by_day(result)["2026-11-21"]["peak_kwh"] == 16

    assert await async_setup_component(hass, "energy", {})
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    manager.data = {
        "energy_sources": [
            {"type": "grid", "stat_energy_from": "sensor.linky"},
            {"type": "solar", "stat_energy_from": "sensor.solar"},
        ],
        "device_consumption": [],
    }
    result = await async_energy_history(hass, entry.runtime_data, day, day)
    assert (result["source"], result["entities"]) == ("own_grid", ["sensor.clamp"])
    assert result["solar"] is True
    found = by_day(result)["2026-11-21"]
    assert (found["peak_kwh"], found["peak_solar_kwh"]) == (16, 8)


async def test_a_shared_meter_is_spared_once(
    recorder_mock, hass: HomeAssistant, house, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    """A heating and a hot water behind the one meter of their heat pump."""
    async_mock_service(hass, "switch", "turn_off")
    async_mock_service(hass, "switch", "turn_on")
    entry = await setup_planner(hass)
    client = await hass_ws_client(hass)
    for name in ("heating", "water"):
        hass.states.async_set(f"switch.{name}", "on")
        await client.send_json_auto_id(
            {
                "type": "tempo_planner/appliances/save",
                "appliance": {
                    "name": name,
                    "entity_id": f"switch.{name}",
                    "power_entity": "sensor.heat_pump",
                },
            }
        )
        assert (await client.receive_json())["success"]
    start = dt_util.now()
    hass.states.async_set("sensor.rte_tempo_couleur_actuelle", "Rouge")
    await hass.async_block_till_done()
    at = datetime(2026, 11, 23, 22, 0, tzinfo=PARIS)
    freezer.move_to(at)
    async_fire_time_changed(hass, at)
    await hass.async_block_till_done()

    before = start.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    with patch(
        "custom_components.tempo_planner.energy_history._async_hourly_means",
        return_value={"sensor.heat_pump": {before: 2.0}},
    ):
        spared = await _async_avoided(hass, entry.runtime_data, start, at)
    # 2 kW over the hours shed, not 2 kW for each.
    hours = (at - start).total_seconds() / 3600
    assert sum(kwh for _, kwh in spared) == pytest.approx(2 * hours, rel=0.01)
