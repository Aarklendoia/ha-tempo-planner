"""The battery's grid charge, driven as the plan says."""

from datetime import datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.tempo_planner import const, issues
from custom_components.tempo_planner.battery_charge import TRIES, power_value, wanted
from custom_components.tempo_planner.planner import Color, Plan, Slot

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS

CHARGE = "switch.powerocean_charging_window_1"
POWER = "number.powerocean_charging_window_1_power"
WATTS = {"unit_of_measurement": "W", "min": 200, "max": 6000, "step": 100}


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=PARIS)


def test_wanted_in_the_slot_until_the_target():
    plan = Plan(night_start=at(23, 22), night_end=at(24, 6), tomorrow=Color.WHITE)
    assert not wanted(at(23, 23), plan, None)
    plan.battery = Slot(at(24, 2), at(24, 6), 3.0)
    assert not wanted(at(23, 23), plan, None)
    assert wanted(at(24, 2), plan, None)
    assert not wanted(at(24, 6), plan, None)
    # Reached tonight: not again; reached last night: again.
    assert not wanted(at(24, 3), plan, at(23, 22))
    assert wanted(at(24, 3), plan, at(22, 22))
    assert not wanted(at(24, 3), None, None)


def test_power_value():
    # 0.49 kW: rounded up to the step, never below the minimum.
    assert power_value(0.49, WATTS) == 500
    assert power_value(0.1, WATTS) == 200
    assert power_value(9, WATTS) == 6000
    assert power_value(1.5, {"unit_of_measurement": "kW", "step": 0.5}) == 1.5
    assert power_value(1.2, {"unit_of_measurement": "kW"}) == 1.2
    assert power_value(1.2, {"unit_of_measurement": "A"}) is None
    assert power_value(1.2, {}) is None


async def _setup(hass: HomeAssistant, power: bool = True) -> MockConfigEntry:
    hass.states.async_set(CHARGE, "off", {"window": "22:00-06:00"})
    hass.states.async_set(POWER, "1400", WATTS)
    options = {**SETTINGS, const.CONF_BATTERY_CHARGE: CHARGE}
    if power:
        options[const.CONF_BATTERY_POWER] = POWER
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=options, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _at(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: datetime) -> None:
    freezer.move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


async def test_a_night_of_charge(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    set_value = async_mock_service(hass, "number", "set_value")
    entry = await _setup(hass)
    plan = entry.runtime_data.data
    # 3.89 kWh spread over the night: 0.5 kW, to 55 % at 06:00.
    assert plan.battery == Slot(at(23, 22), at(24, 6), 0.5)
    assert entry.runtime_data.house()["battery_control"]["charging"] is False

    # The afternoon: nothing.
    await _at(hass, freezer, at(23, 18))
    assert not turn_on and not turn_off and not set_value

    # 22:00: the power, then the charge.
    await _at(hass, freezer, at(23, 22, 0) + timedelta(seconds=30))
    assert [c.data for c in set_value] == [{"entity_id": POWER, "value": 500}]
    assert [c.data for c in turn_on] == [{"entity_id": CHARGE}]
    hass.states.async_set(POWER, "500", WATTS)
    hass.states.async_set(CHARGE, "on", {"window": "22:00-06:00"})
    await _at(hass, freezer, at(23, 22, 2))
    assert len(turn_on) == 1 and len(set_value) == 1
    control = entry.runtime_data.house()["battery_control"]
    assert control["charging"] is True and control["power_kw"] == 0.5

    # Charging: one step off is left as it is, two steps off are written back.
    hass.states.async_set(POWER, "600", WATTS)
    await _at(hass, freezer, at(23, 22, 10))
    assert len(set_value) == 1
    hass.states.async_set(POWER, "700", WATTS)
    await _at(hass, freezer, at(23, 22, 11))
    assert [c.data for c in set_value][1:] == [{"entity_id": POWER, "value": 500}]
    hass.states.async_set(POWER, "500", WATTS)

    # The target reached early: off at once, and not again tonight.
    hass.states.async_set("sensor.battery_soc", "55")
    await hass.async_block_till_done()
    assert [c.data for c in turn_off] == [{"entity_id": CHARGE}]
    hass.states.async_set(CHARGE, "off", {"window": "22:00-06:00"})
    hass.states.async_set("sensor.battery_soc", "53")
    await _at(hass, freezer, at(24, 3, 30))
    await _at(hass, freezer, at(24, 3, 31))
    assert len(turn_on) == 1

    # Switched on by hand in the day: off again.
    hass.states.async_set(CHARGE, "on", {"window": "22:00-06:00"})
    await _at(hass, freezer, at(24, 9))
    assert len(turn_off) == 2


async def test_disabled_or_removed_while_charging(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    """Nothing would switch the grid charge off: it is, as the entry goes."""
    turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "number", "set_value")
    entry = await _setup(hass)
    await _at(hass, freezer, at(23, 22, 0) + timedelta(seconds=30))
    hass.states.async_set(CHARGE, "on", {"window": "22:00-06:00"})

    # A reload: left as it is, the next start takes it over.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert turn_off == []

    await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert [c.data for c in turn_off] == [{"entity_id": CHARGE}]

    # Removed while switched on again by hand: off too.
    await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await hass.async_block_till_done()
    hass.states.async_set(CHARGE, "on", {"window": "22:00-06:00"})
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert [c.data for c in turn_off][-1] == {"entity_id": CHARGE}


async def test_the_level_lost_for_half_a_minute(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    """The night of 20 December: EcoFlow's cloud gone 30 s, the charge kept to 06:00."""
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    async_mock_service(hass, "number", "set_value")
    entry = await _setup(hass)
    await _at(hass, freezer, at(23, 22, 0) + timedelta(seconds=30))
    assert len(turn_on) == 1
    hass.states.async_set(CHARGE, "on", {"window": "22:00-06:00"})
    hass.states.async_set("sensor.battery_soc", "40")
    await _at(hass, freezer, at(24, 0, 50))

    # 00:51:19: the level and the window gone; the plan no longer knows the level.
    hass.states.async_set("sensor.battery_soc", "unavailable")
    hass.states.async_set(CHARGE, "unavailable")
    await _at(hass, freezer, at(24, 0, 51) + timedelta(seconds=19))
    assert entry.runtime_data.data.battery is None
    assert entry.runtime_data.house()["battery_control"]["charging"] is True
    # 00:51:49: back; the window still on, and kept on.
    hass.states.async_set(CHARGE, "on", {"window": "22:00-06:00"})
    await _at(hass, freezer, at(24, 0, 51) + timedelta(seconds=49))
    await _at(hass, freezer, at(24, 0, 53))
    hass.states.async_set("sensor.battery_soc", "41")
    await _at(hass, freezer, at(24, 0, 54))
    assert not turn_off

    # Lost again, and the window dropped meanwhile: switched on again.
    hass.states.async_set("sensor.battery_soc", "unavailable")
    hass.states.async_set(CHARGE, "off", {"window": "22:00-06:00"})
    await _at(hass, freezer, at(24, 1, 30))
    assert len(turn_on) == 2 and not turn_off
    hass.states.async_set(CHARGE, "on", {"window": "22:00-06:00"})

    # Still unknown at 06:00: the last plan ends with the night.
    await _at(hass, freezer, at(24, 6, 1))
    assert [c.data for c in turn_off] == [{"entity_id": CHARGE}]


async def test_without_power_as_late_as_possible(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    set_value = async_mock_service(hass, "number", "set_value")
    entry = await _setup(hass, power=False)
    plan = entry.runtime_data.data
    assert plan.battery.end == at(24, 6) and plan.battery.power_kw == 3
    await _at(hass, freezer, at(23, 23))
    assert not turn_on
    await _at(hass, freezer, plan.battery.start + timedelta(seconds=30))
    assert [c.data for c in turn_on] == [{"entity_id": CHARGE}]
    assert not set_value


async def test_a_device_that_does_not_follow(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "number", "set_value")
    await _setup(hass)
    registry = ir.async_get(hass)
    for minute in range(TRIES):
        await _at(hass, freezer, at(23, 22, minute) + timedelta(seconds=30))
        assert registry.async_get_issue(const.DOMAIN, issues.BATTERY_CHARGE) is None
    await _at(hass, freezer, at(23, 22, TRIES) + timedelta(seconds=30))
    issue = registry.async_get_issue(const.DOMAIN, issues.BATTERY_CHARGE)
    assert issue.translation_key == "battery_charge_refused"
    assert len(turn_on) == TRIES + 1
    # It follows at last: the issue goes.
    hass.states.async_set(CHARGE, "on", {"window": "22:00-06:00"})
    await _at(hass, freezer, at(23, 22, TRIES + 1) + timedelta(seconds=30))
    assert registry.async_get_issue(const.DOMAIN, issues.BATTERY_CHARGE) is None


async def test_unknown_power_unit(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    await _setup(hass)
    hass.states.async_set(POWER, "10", {"unit_of_measurement": "A"})
    await _at(hass, freezer, at(23, 22, 1))
    issue = ir.async_get(hass).async_get_issue(const.DOMAIN, issues.BATTERY_CHARGE)
    assert issue.translation_key == "battery_charge_unit"
    assert not turn_on


async def test_a_power_alone_is_refused(hass: HomeAssistant, house, hass_ws_client) -> None:
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "tempo_planner/settings/save", "settings": {const.CONF_BATTERY_POWER: POWER}}
    )
    reply = await client.receive_json()
    assert not reply["success"]
    assert reply["error"]["message"] == "battery_charge_missing"
