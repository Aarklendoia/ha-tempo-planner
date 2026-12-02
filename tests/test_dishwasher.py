"""The dishwasher's delayed start, set to the planned time when it is prepared."""

from datetime import datetime, timedelta
import math

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.tempo_planner import const
from custom_components.tempo_planner.dishwasher import delay_value, start_at
from custom_components.tempo_planner.planner import Settings

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS


def at(hour: int, minute: int = 0, day: int = 23) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=PARIS)


def test_start_at():
    s = Settings()
    # The plan's time, the solar peak of a sunny blue day included.
    assert start_at(at(8), at(12, 30), s) == at(12, 30)
    assert start_at(at(18), at(22, 30), s) == at(22, 30)
    # No plan, or a past one: the start of the off-peak hours.
    assert start_at(at(18), None, s) == at(22)
    assert start_at(at(18), at(12, 30), s) == at(22)
    # In off-peak hours, or about to start: at once.
    assert start_at(at(23), at(23, 30), s) is None
    assert start_at(at(21, 57), None, s) is None


def test_delay_value():
    assert delay_value(at(18), at(22, 30), "s", 86400) == 16200
    assert delay_value(at(18), at(22, 30) - timedelta(seconds=30), "min", None) == 270
    # Rounded up, never early; up to the entity's maximum.
    assert delay_value(at(18), at(22, 30) + timedelta(seconds=1), "h", 4) == 4
    assert delay_value(at(18), at(22, 30), "days", None) is None


async def test_set_when_prepared(
    hass: HomeAssistant, house, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    set_value = async_mock_service(hass, "number", "set_value")
    hass.states.async_set("switch.dishwasher_power", "off")
    hass.states.async_set(
        "number.dishwasher_delay", "0", {"unit_of_measurement": "s", "max": 86400}
    )
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/dishwasher/save",
            "dishwasher": {
                "enabled": True,
                "trigger_entity": "switch.dishwasher_power",
                "delay_entity": "number.dishwasher_delay",
            },
        }
    )
    assert (await client.receive_json())["success"]
    await client.send_json_auto_id(
        {"type": "tempo_planner/dishwasher/save", "dishwasher": {"enabled": True}}
    )
    reply = await client.receive_json()
    assert reply["error"]["code"] == "invalid_dishwasher"

    # 16:00, switched on: the delay set 3 s later, to the plan's start.
    planned = entry.runtime_data.data.dishwasher.start
    hass.states.async_set("switch.dishwasher_power", "on")
    await hass.async_block_till_done()
    assert set_value == []
    freezer.tick(timedelta(seconds=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(set_value) == 1
    assert set_value[0].data["entity_id"] == "number.dishwasher_delay"
    now = datetime(2026, 11, 23, 16, 0, 3, tzinfo=PARIS)
    assert set_value[0].data["value"] == math.ceil((planned - now).total_seconds())
    assert entry.runtime_data.dishwasher.to_dict()["last"]["start"] == planned.isoformat()
