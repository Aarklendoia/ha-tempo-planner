"""The power chart's series, read from the recorder."""

import dataclasses
from datetime import datetime
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
)

from custom_components.tempo_planner import const, power_history
from custom_components.tempo_planner.power_history import async_power_history

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS

W = {"unit_of_measurement": "W"}


@pytest.fixture
def mock_recorder_before_hass(async_setup_recorder_instance) -> None:
    """Start the recorder before Home Assistant."""


async def test_power_history(
    recorder_mock, hass: HomeAssistant, house, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    async_mock_service(hass, "input_select", "select_option")
    hass.states.async_set("sensor.grid_power", "1000", W)
    hass.states.async_set("sensor.house_power", "1200", W)
    hass.states.async_set("sensor.radiator_power", "1500", W)
    hass.states.async_set("input_select.radiator", "Confort")
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/appliances/save",
            "appliance": {
                "name": "Radiator",
                "entity_id": "input_select.radiator",
                "behaviour": "reduced",
                "reduced_option": "Eco",
                "power_entity": "sensor.radiator_power",
            },
        }
    )
    assert (await client.receive_json())["success"]
    # Watched only: it charges during the red day, but nothing is shed.
    hass.states.async_set("sensor.charger_power", "7400", W)
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/appliances/save",
            "appliance": {
                "name": "Car",
                "entity_id": "sensor.charger_power",
                "behaviour": "alert",
                "priority": 5,
            },
        }
    )
    assert (await client.receive_json())["success"]
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/power/save",
            "power": {
                "power_entity": "sensor.grid_power",
                "house_entity": "sensor.house_power",
                "soft_limit_kw": 6,
                "hard_limit_kw": 9,
                "soft_limits": {"red_peak": 3},
            },
        }
    )
    assert (await client.receive_json())["success"]
    # The command answers (the clock moving on below would expire the connection).
    await client.send_json_auto_id({"type": "tempo_planner/power/history", "hours": 1})
    reply = await client.receive_json()
    assert reply["success"], reply
    assert reply["result"]["count"] == 12
    await async_wait_recording_done(hass)

    # 16:30: 7 kW; 17:00: a red day starts, the radiator is shed.
    freezer.move_to(datetime(2026, 11, 23, 16, 30, tzinfo=PARIS))
    hass.states.async_set("sensor.grid_power", "7000", W)
    await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 17, 0, tzinfo=PARIS))
    hass.states.async_set("sensor.rte_tempo_couleur_actuelle", "Rouge")
    await hass.async_block_till_done()
    hass.states.async_set("sensor.radiator_power", "100", W)
    await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 17, 32, tzinfo=PARIS))

    chart = await async_power_history(hass, entry.runtime_data, 2)
    # 2 hours of 5-minute buckets, up to 17:35.
    assert chart["step"] == 300
    assert chart["count"] == 24
    assert chart["start"] == "2026-11-23T15:35:00+01:00"
    grid = chart["grid"]
    # 15:35-16:00: no history before the sensor was set, then 1 kW, then 7 kW.
    assert grid[0] is None
    assert grid[6] == 1.0  # 16:05
    assert grid[13] == 7.0  # 16:40
    assert chart["house"][13] == 1.2
    # Today is red: 3 kW in peak hours all along, the hard limit as set.
    assert set(chart["soft"]) == {3}
    # Shown behind the curves: the colour of the day and the period.
    assert set(chart["colors"]) == {"red"}
    assert set(chart["offpeak"]) == {False}
    assert chart["hard"] == 9
    radiator = chart["appliances"][0]
    assert radiator["name"] == "Radiator"
    assert radiator["slot"] == 0
    assert radiator["power"][13] == 1.5
    assert radiator["power"][-1] == 0.1
    assert radiator["shed"] == [
        {
            "start": "2026-11-23T17:00:00+01:00",
            "end": "2026-11-23T17:32:00+01:00",
            "reason": "tariff",
            "avoided_kw": 1.5,
        }
    ]
    car = chart["appliances"][1]
    assert car["name"] == "Car"
    assert car["shed"] == []

    # A grid sensor of its own for the chart: the shedding keeps reading the other one.
    hass.states.async_set("sensor.clamp_power", "-500", W)
    await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 17, 33, tzinfo=PARIS))
    shedder = entry.runtime_data.shedder
    shedder.power = dataclasses.replace(shedder.power, chart_entity="sensor.clamp_power")
    chart = await async_power_history(hass, entry.runtime_data, 2)
    assert chart["grid"][-1] == -0.5
    assert entry.runtime_data.shedder.power.power_entity == "sensor.grid_power"


async def test_power_history_from_statistics(
    recorder_mock, hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    """The recorder's 5-minute means first, the raw states after them."""
    assert await async_setup_component(hass, "sensor", {})
    attributes = {**W, "state_class": "measurement", "device_class": "power"}
    hass.states.async_set("sensor.grid_power", "1000", attributes)
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await entry.runtime_data.shedder.async_save_power(
        {"power_entity": "sensor.grid_power", "hard_limit_kw": 9}
    )
    await async_wait_recording_done(hass)

    # 16:00-16:05: 1 kW then 3 kW half way; compiled into one 2 kW mean.
    freezer.move_to(datetime(2026, 11, 23, 16, 2, 30, tzinfo=PARIS))
    hass.states.async_set("sensor.grid_power", "3000", attributes)
    await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 16, 6, tzinfo=PARIS))
    do_adhoc_statistics(hass, start=dt_util.as_utc(datetime(2026, 11, 23, 16, 0, tzinfo=PARIS)))
    await async_wait_recording_done(hass)
    # The state history of 16:00-16:05 is gone: only the statistics can tell.
    hass.states.async_set("sensor.grid_power", "5000", attributes)
    await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 16, 8, tzinfo=PARIS))

    with patch(
        "custom_components.tempo_planner.power_history._async_states",
        wraps=power_history._async_states,
    ) as states:
        chart = await async_power_history(hass, entry.runtime_data, 1)
    # The raw states are read from the end of the statistics only.
    assert states.call_args_list[0].args[2] == datetime(2026, 11, 23, 16, 5, tzinfo=PARIS)
    assert chart["start"] == "2026-11-23T15:10:00+01:00"
    grid = chart["grid"]
    assert grid[10] == 2.0  # 16:00, the mean
    assert grid[11] == 4.333  # 16:05-16:08, raw: 3 kW for 1 min, then 5 kW for 2


async def test_power_history_devices(
    recorder_mock, hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    """The Energy dashboard's devices with a power sensor, other than the appliances."""
    hass.states.async_set("sensor.grid_power", "3000", W)
    hass.states.async_set("sensor.radiator_power", "1500", W)
    hass.states.async_set("sensor.oven_power", "2000", {**W, "friendly_name": "Oven sensor"})
    hass.states.async_set("input_select.radiator", "Confort")
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    shedder = entry.runtime_data.shedder
    await shedder.async_save_power({"power_entity": "sensor.grid_power", "hard_limit_kw": 9})
    await shedder.async_save_appliance(
        {
            "name": "Radiator",
            "entity_id": "input_select.radiator",
            "behaviour": "reduced",
            "reduced_option": "Eco",
            "power_entity": "sensor.radiator_power",
        }
    )

    # Without the Energy dashboard: no device.
    chart = await async_power_history(hass, entry.runtime_data, 1)
    assert chart["devices"] == []

    assert await async_setup_component(hass, "energy", {})
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    await manager.async_update(
        {
            "device_consumption": [
                # An appliance already: drawn as one.
                {
                    "stat_consumption": "sensor.radiator_energy",
                    "stat_rate": "sensor.radiator_power",
                },
                # Named after its sensor.
                {"stat_consumption": "sensor.oven_energy", "stat_rate": "sensor.oven_power"},
                {
                    "stat_consumption": "sensor.fridge_energy",
                    "name": "Fridge",
                    "stat_rate": "sensor.fridge_power",
                },
                # An energy meter only.
                {"stat_consumption": "sensor.rack_energy", "name": "Rack"},
            ]
        }
    )
    await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 16, 30, tzinfo=PARIS))

    chart = await async_power_history(hass, entry.runtime_data, 1)
    # The fridge's sensor has no history: left out.
    assert [(d["name"], d["power_entity"]) for d in chart["devices"]] == [
        ("Oven sensor", "sensor.oven_power")
    ]
    assert chart["devices"][0]["power"][-1] == 2.0
    assert [a["name"] for a in chart["appliances"]] == ["Radiator"]


async def test_a_shared_meter_is_drawn_and_spared_once(
    recorder_mock, hass: HomeAssistant, house, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    async_mock_service(hass, "input_select", "select_option")
    hass.states.async_set("sensor.grid_power", "3000", W)
    hass.states.async_set("sensor.heat_pump", "2000", W)
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    for priority, name in enumerate(("Heating", "Water")):
        entity = f"input_select.{name.lower()}"
        hass.states.async_set(entity, "Confort")
        await client.send_json_auto_id(
            {
                "type": "tempo_planner/appliances/save",
                "appliance": {
                    "name": name,
                    "entity_id": entity,
                    "behaviour": "reduced",
                    "reduced_option": "Eco",
                    "priority": priority,
                    "power_entity": "sensor.heat_pump",
                },
            }
        )
        assert (await client.receive_json())["success"]
    await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 17, 0, tzinfo=PARIS))
    hass.states.async_set("sensor.rte_tempo_couleur_actuelle", "Rouge")
    await hass.async_block_till_done()
    hass.states.async_set("sensor.heat_pump", "100", W)
    await async_wait_recording_done(hass)
    freezer.move_to(datetime(2026, 11, 23, 17, 32, tzinfo=PARIS))

    chart = await async_power_history(hass, entry.runtime_data, 2)
    heating, water = chart["appliances"]
    assert heating["power"][-1] == 0.1
    assert heating["power_name"] == "Heating + Water"
    assert water["power"] is None
    assert [a["shed"][0]["avoided_kw"] for a in (heating, water)] == [1.0, 1.0]
