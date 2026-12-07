"""Fixtures for the Home Assistant tests."""

from datetime import datetime
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.tempo_planner.pp import PP_URL

PARIS = ZoneInfo("Europe/Paris")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/ in every test."""
    yield


def pp_signals(**days: bool) -> dict:
    """An answer of RTE's PP signals: the days as `d2026_11_24=True`."""
    return {
        "updatedDate": "2026-11-23T12:00:02",
        "signals": [
            {"date": f"{key[1:].replace('_', '-')}T00:00:00+01:00", "isPp": pp}
            for key, pp in days.items()
        ],
    }


@pytest.fixture(autouse=True)
def no_pp_signal(aioclient_mock: AiohttpClientMocker) -> None:
    """RTE signals no PP day, unless a test says otherwise."""
    aioclient_mock.get(PP_URL, json=pp_signals())


@pytest.fixture
async def house(hass: HomeAssistant, freezer: FrozenDateTimeFactory):
    await hass.config.async_set_time_zone("Europe/Paris")
    freezer.move_to(datetime(2026, 11, 23, 16, 0, tzinfo=PARIS))
    hass.states.async_set("sensor.rte_tempo_prochaine_couleur", "Blanc")
    hass.states.async_set("sensor.rte_tempo_couleur_actuelle", "Bleu")
    hass.states.async_set("sensor.energy_production_tomorrow", "3")
    hass.states.async_set("sensor.battery_soc", "20")
    hass.states.async_set("sensor.car_battery", "50")
    hass.states.async_set("sensor.car_plug", "plugged")
    hass.states.async_set("number.car_target", "80")
