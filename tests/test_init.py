"""Setup, sensors and options, inside Home Assistant."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.tempo_planner import const

ENTITIES = {
    const.CONF_TOMORROW_COLOR: "sensor.rte_tempo_prochaine_couleur",
    const.CONF_TODAY_COLOR: "sensor.rte_tempo_couleur_actuelle",
    const.CONF_SOLAR_TOMORROW: "sensor.energy_production_tomorrow",
    const.CONF_BATTERY_SOC: "sensor.battery_soc",
    const.CONF_CAR_SOC: "sensor.car_battery",
    const.CONF_CAR_PLUGGED: "sensor.car_plug",
    const.CONF_CAR_TARGET: "number.car_target",
    const.CONF_PRICES["white_peak"]: "sensor.price_white_peak",
}


SETTINGS = {
    const.CONF_OFFPEAK_START: "22:00:00",
    const.CONF_OFFPEAK_END: "06:00:00",
    const.CONF_MAX_POWER: 9,
    const.CONF_PEAK_LOAD: 8,
    const.CONF_PEAK_LOAD_DAYS: 14,
    const.CONF_BATTERY_CAPACITY: 10,
    const.CONF_BATTERY_RESERVE: 5,
    const.CONF_BATTERY_CHARGE_KW: 3,
    const.CONF_INVERTER_KW: 6,
    const.CONF_RESALE: 4,
    const.CONF_BATTERY_MIN_GAIN: 3,
    const.CONF_CAR_CAPACITY: 87,
    const.CONF_CAR_CHARGE_KW: 7.4,
    const.CONF_CAR_TARGET_PCT: 60,
    const.CONF_CAR_MIN: 3,
    const.CONF_CAR_STARTS_AT_OFFPEAK: True,
    const.CONF_CAR_RESERVE: 20,
    const.CONF_CAR_DAILY: 8,
    const.CONF_TRIP_KEYWORD: "Voyage",
    const.CONF_DISHWASHER_MINUTES: 310,
    const.CONF_DISHWASHER_SOLAR: 6,
}


COLORS = {k: ENTITIES[k] for k in (const.CONF_TOMORROW_COLOR, const.CONF_TODAY_COLOR)}


async def test_config_flow(hass: HomeAssistant, house) -> None:
    """Only the Tempo colours: the rest is set in the panel."""
    result = await hass.config_entries.flow.async_init(const.DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], COLORS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == COLORS
    assert result["options"] == {}

    # Only one planner per house.
    result = await hass.config_entries.flow.async_init(const.DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT


async def test_reconfigure_the_colours(hass: HomeAssistant, house) -> None:
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    # Today's colour left empty: cleared; the rest kept.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {const.CONF_TOMORROW_COLOR: "sensor.next_color"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.options[const.CONF_TOMORROW_COLOR] == "sensor.next_color"
    assert entry.options[const.CONF_TODAY_COLOR] is None
    assert entry.options[const.CONF_CAR_SOC] == "sensor.car_battery"
    assert entry.options[const.CONF_MAX_POWER] == 9


async def test_sensors_follow_the_inputs(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    assert hass.states.get("sensor.tempo_planner_tomorrow").state == "white"
    assert hass.states.get("sensor.tempo_planner_home_battery_target").state == "55"
    tomorrow = hass.states.get("sensor.tempo_planner_tomorrow")
    assert "The home battery" not in tomorrow.attributes["explanation"][0]
    assert tomorrow.attributes["explanation"][0].startswith("The battery charges")
    # As late as possible: it ends with the off-peak hours, 3.89 kWh at 3 kW.
    assert hass.states.get("sensor.tempo_planner_home_battery_charge_start").state == (
        "2026-11-24T03:42:12+00:00"
    )
    assert hass.states.get("sensor.tempo_planner_home_battery_charge_end").state == (
        "2026-11-24T05:00:00+00:00"
    )
    # The car's own program starts at 22:00.
    assert hass.states.get("sensor.tempo_planner_car_charge_start").state == (
        "2026-11-23T21:00:00+00:00"
    )

    # Blue night before a white day: worth it with the default prices.
    grid = hass.states.get("sensor.tempo_planner_home_battery_grid_charge")
    assert grid.attributes["offpeak_price"] == 0.1356
    assert grid.attributes["gain_per_kwh"] == pytest.approx(0.1921 - 0.1356 / 0.9, abs=1e-4)

    # A cheaper white peak hour read from its entity: no longer worth it.
    hass.states.async_set("sensor.price_white_peak", "0.16")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.tempo_planner_home_battery_target").state == "5"
    hass.states.async_remove("sensor.price_white_peak")

    hass.states.async_set("sensor.rte_tempo_prochaine_couleur", "Bleu")
    # Past the coordinator's refresh cooldown.
    freezer.tick(timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.tempo_planner_tomorrow").state == "blue"
    assert hass.states.get("sensor.tempo_planner_home_battery_target").state == "5"

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_car_advice_and_trips(hass: HomeAssistant, house) -> None:
    from homeassistant.core import ServiceCall, SupportsResponse

    calls = []

    async def get_events(call: ServiceCall) -> dict:
        calls.append(call.data)
        return {
            "calendar.family": {
                "events": [
                    {"start": "2026-11-24T09:00:00+01:00", "summary": "Dentist"},
                    {"start": "2026-11-25", "summary": "Voyage à Lyon"},
                ]
            }
        }

    hass.services.async_register(
        "calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY
    )
    hass.states.async_set("sensor.car_plug", "unplugged")
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data={**ENTITIES, const.CONF_TRIP_CALENDAR: "calendar.family"},
        options=SETTINGS,
        unique_id=const.DOMAIN,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Monday 23, blue tonight, white tomorrow, trip on Wednesday 25: fill tonight.
    advice = hass.states.get("sensor.tempo_planner_recommended_car_target")
    assert advice.state == "100"
    assert advice.attributes["advice"] == "car_advice_trip_early"
    assert advice.attributes["trip"] == "2026-11-25"
    assert advice.attributes["explanation"].startswith("Trip the day after tomorrow")
    assert hass.states.get("binary_sensor.tempo_planner_plug_in_the_car_tonight").state == "on"
    assert calls[0]["entity_id"] == "calendar.family"


async def test_removed_with_everything_it_stored(
    hass: HomeAssistant, house, hass_storage, freezer: FrozenDateTimeFactory
) -> None:
    """Removed: none of the entry's files is left in .storage, not even written late."""
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    for part in const.STORES:
        key = const.store_key(entry.entry_id, part)
        hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": {}}
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    # Past every delayed save.
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [key for key in hass_storage if entry.entry_id in key] == []
