"""The panel: its registration and the live snapshot it reads."""

from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tempo_planner import const

from .test_init import ENTITIES, SETTINGS


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_panel_registered_with_the_frontend(hass: HomeAssistant, house) -> None:
    hass.config.components.add("frontend")
    with (
        patch(
            "homeassistant.components.panel_custom.async_register_panel", AsyncMock()
        ) as register,
        patch("homeassistant.components.frontend.async_remove_panel") as remove,
        patch(
            "homeassistant.components.http.HomeAssistantHTTP.async_register_static_paths",
            AsyncMock(),
        ) as static_paths,
    ):
        entry = await setup(hass)
        kwargs = register.call_args.kwargs
        assert kwargs["frontend_url_path"] == "tempo-planner"
        assert kwargs["webcomponent_name"] == "tempo-planner-panel"
        # The Configure button keeps opening the options.
        assert "config_panel_domain" not in kwargs
        assert kwargs["require_admin"] is True
        assert kwargs["module_url"].startswith("/tempo_planner_static/tempo-planner-panel.js?v=")
        static = static_paths.call_args.args[0][0]
        assert static.url_path == "/tempo_planner_static"
        assert static.path.endswith("tempo_planner/frontend")

        # Reloaded: the panel again, the files only once.
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert register.call_count == 2
        assert static_paths.call_count == 1
        assert remove.call_count == 1


async def test_no_panel_without_the_frontend(hass: HomeAssistant, house) -> None:
    with patch(
        "homeassistant.components.panel_custom.async_register_panel", AsyncMock()
    ) as register:
        await setup(hass)
    register.assert_not_called()


async def test_subscribe(hass: HomeAssistant, house, hass_ws_client) -> None:
    await setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "tempo_planner/subscribe"})
    assert (await client.receive_json())["success"]
    snapshot = (await client.receive_json())["event"]
    assert snapshot["today"] == "blue"
    assert snapshot["tomorrow"] == "white"
    # 16:00: peak hours.
    assert snapshot["offpeak"] is False
    assert snapshot["offpeak_start"] == "22:00"
    assert snapshot["offpeak_end"] == "06:00"
    assert snapshot["today_color_entity"] == "sensor.rte_tempo_couleur_actuelle"
    assert snapshot["appliances"] == []
    # Today's colour remembered, for the calendar.
    assert list(snapshot["colors"].values())[-1:] == ["blue"]
    # The fixture's battery at 20 %, the car at 50 % and plugged in; no RTE
    # Tempo sensors: the days left counted (today blue, tomorrow white).
    home = snapshot["house"]
    assert (home["battery_soc"], home["car_soc"], home["car_plugged"]) == (20, 50, True)
    assert home["dishwasher_start"] is not None
    assert (home["red_left"], home["white_left"], home["days_left_source"]) == (22, 42, "count")

    # An appliance added: a new snapshot with it.
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/appliances/save",
            "appliance": {"name": "Tree", "entity_id": "light.tree"},
        }
    )
    names = []
    while True:
        message = await client.receive_json()
        if message.get("type") == "event":
            names = [a["name"] for a in message["event"]["appliances"]]
            if names:
                break
    assert names == ["Tree"]


async def test_days_left_from_rte_tempo(hass: HomeAssistant, house, hass_ws_client) -> None:
    """The RTE Tempo integration's own count, found by the colour entity's integration."""
    rte = MockConfigEntry(domain="rtetempo")
    rte.add_to_hass(hass)
    registry = er.async_get(hass)
    # Registered under its own id: the fixture's state would take it.
    color = hass.states.get("sensor.rte_tempo_couleur_actuelle")
    hass.states.async_remove("sensor.rte_tempo_couleur_actuelle")
    for key, entity_id in (
        ("current_color", "sensor.rte_tempo_couleur_actuelle"),
        ("days_left_red", "sensor.rte_red_left"),
        ("days_left_white", "sensor.rte_white_left"),
    ):
        registry.async_get_or_create(
            "sensor",
            "rtetempo",
            f"rtetempo_{rte.entry_id}_{key}",
            config_entry=rte,
            suggested_object_id=entity_id.split(".")[1],
        )
    hass.states.async_set("sensor.rte_tempo_couleur_actuelle", color.state)
    hass.states.async_set("sensor.rte_red_left", "20")
    hass.states.async_set("sensor.rte_white_left", "34")
    await setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "tempo_planner/subscribe"})
    assert (await client.receive_json())["success"]
    home = (await client.receive_json())["event"]["house"]
    assert (home["red_left"], home["white_left"], home["days_left_source"]) == (20, 34, "rte")
