"""The families of uses the Energy dashboard's devices are sorted into."""

from datetime import date

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.tempo_planner import const
from custom_components.tempo_planner.coordinator import entry_config
from custom_components.tempo_planner.energy import Device
from custom_components.tempo_planner.usages import Family, described, guess, to_keep

from .test_history import import_hours, setup_planner


@pytest.fixture
def mock_recorder_before_hass(async_setup_recorder_instance) -> None:
    """Start the recorder before Home Assistant."""


@pytest.mark.parametrize(
    ("name", "family"),
    [
        ("Plaque à induction", Family.KITCHEN),
        ("Four Bora X-BO", Family.KITCHEN),
        ("Micro-ondes", Family.KITCHEN),
        ("Réfrigérateur", Family.KITCHEN),
        ("Congélateur", Family.KITCHEN),
        ("Lave-vaisselle", Family.KITCHEN),
        ("Dishwasher", Family.KITCHEN),
        ("T.One (unité extérieure)", Family.HEATING),
        ("T.One appoint eau chaude", Family.HEATING),
        ("Sèche-serviettes", Family.HEATING),
        ("Heat pump", Family.HEATING),
        ("Lave-linge", Family.LAUNDRY),
        ("Sèche-linge", Family.LAUNDRY),
        ("Télévision", Family.LEISURE),
        ("TV salon", Family.LEISURE),
        ("Barre de son", Family.LEISURE),
        ("Caisson + enceintes arrière (estimé)", Family.LEISURE),
        ("Nintendo Switch 2", Family.LEISURE),
        ("Xbox Série X", Family.LEISURE),
        ("Baie réseau", Family.OFFICE),
        ("Switch réseau (bureau)", Family.OFFICE),
        ("Écran ordinateur", Family.OFFICE),
        ("Imprimante", Family.OFFICE),
        ("Voiture", Family.VEHICLE),
        ("Borne Mobilize (compteur borne)", Family.VEHICLE),
        # Whole words: neither an oven, nor a car, nor a television.
        ("Fournil", Family.OTHER),
        ("Carillon", Family.OTHER),
        ("Téléphone", Family.OTHER),
        ("Aquarium", Family.OTHER),
        ("", Family.OTHER),
    ],
)
def test_guess(name, family) -> None:
    assert guess(name) is family


DEVICES = [
    Device("sensor.pump", "Heat pump"),
    Device("sensor.backup", "Backup", "sensor.pump"),
    Device("sensor.tv", "TV"),
    # Within a device no longer there: by itself.
    Device("sensor.lamp", "Lamp", "sensor.gone"),
]


def test_described() -> None:
    found = described(DEVICES, {"sensor.tv": "office", "sensor.lamp": "not a family"})
    assert [(d["id"], d["family"]) for d in found] == [
        ("sensor.pump", "heating"),
        ("sensor.tv", "office"),
        ("sensor.lamp", "other"),
    ]


def test_to_keep() -> None:
    before = {"sensor.tv": "office", "sensor.away": "laundry"}
    # Back to the guess: no longer kept. A device not there: kept.
    assert to_keep(DEVICES, {"sensor.tv": "leisure", "sensor.lamp": "kitchen"}, before) == {
        "sensor.away": "laundry",
        "sensor.lamp": "kitchen",
    }


async def test_families_in_the_panel(
    recorder_mock, hass: HomeAssistant, house, hass_ws_client
) -> None:
    entry = await setup_planner(hass)
    assert await async_setup_component(hass, "energy", {})
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    manager.data = {
        "energy_sources": [{"type": "grid", "stat_energy_from": "sensor.house_energy"}],
        "device_consumption": [
            {"stat_consumption": "sensor.pump", "name": "Heat pump"},
            {"stat_consumption": "sensor.aquarium", "name": "Aquarium"},
        ],
    }
    import_hours(hass, {20: 1.0, 21: 1.0})
    import_hours(hass, {20: 0.5, 21: 0.5}, statistic_id="sensor.pump")
    await async_wait_recording_done(hass)
    client = await hass_ws_client(hass)

    async def call(**msg) -> dict:
        await client.send_json_auto_id(msg)
        return await client.receive_json()

    result = (await call(type="tempo_planner/families/get"))["result"]
    assert result["families"] == [str(f) for f in Family]
    assert [d["family"] for d in result["devices"]] == ["heating", "other"]

    families = {"sensor.pump": "heating", "sensor.aquarium": "leisure"}
    result = (await call(type="tempo_planner/families/save", families=families))["result"]
    assert [d["family"] for d in result["devices"]] == ["heating", "leisure"]
    # Only what differs from the guess.
    assert entry_config(entry)[const.CONF_FAMILIES] == {"sensor.aquarium": "leisure"}
    bad = await call(type="tempo_planner/families/save", families={"sensor.pump": "garden"})
    assert not bad["success"]

    # The settings saved: the families stay.
    saved = await call(type="tempo_planner/settings/save", settings={const.CONF_MAX_POWER: 8})
    assert saved["success"]
    await hass.async_block_till_done()
    assert entry_config(entry)[const.CONF_FAMILIES] == {"sensor.aquarium": "leisure"}

    # Over several days, with the energy of each.
    msg = {"type": "tempo_planner/energy/history", "first": "2026-11-20", "last": "2026-11-21"}
    result = (await call(**msg, devices=True))["result"]
    assert [(d["id"], d["family"]) for d in result["families"]] == [
        ("sensor.pump", "heating"),
        ("sensor.aquarium", "leisure"),
    ]
    assert [d["day"] for d in result["days"]] == ["2026-11-20", "2026-11-21"]
    assert all(d["devices"][0]["id"] == "sensor.pump" for d in result["days"])
    assert "families" not in (await call(**msg))["result"]
    assert date.fromisoformat(result["last"]) == date(2026, 11, 21)
