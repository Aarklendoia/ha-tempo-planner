"""The energy tab, read from the recorder's statistics."""

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.tempo_planner.energy_history import async_energy_history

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

    await client.send_json_auto_id(
        {"type": "tempo_planner/energy/history", "first": "2026-11-22", "last": "2026-11-21"}
    )
    assert not (await client.receive_json())["success"]
    assert entry.runtime_data is not None


async def test_energy_from_the_energy_dashboard(recorder_mock, hass: HomeAssistant, house) -> None:
    """The grid import of the Energy dashboard, rather than the house meter."""
    entry = await setup_planner(hass)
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
    await async_wait_recording_done(hass)

    result = await async_energy_history(hass, entry.runtime_data)
    assert result["source"] == "grid"
    assert result["entities"] == ["sensor.grid_import"]
    assert (result["solar"], result["battery"]) == (True, True)
    days = by_day(result)
    assert days["2026-11-21"]["peak_kwh"] == 8
    # The 21st's noon solar, all to the house; the battery's evening.
    assert days["2026-11-21"]["peak_solar_kwh"] == 1
    assert days["2026-11-21"]["peak_battery_kwh"] == 0.5
    # Charged from the grid the night before, at the 20th's off-peak hours.
    assert days["2026-11-20"]["offpeak_charge_kwh"] == 1
