"""The panel: its registration and the live snapshot it reads."""

from datetime import time
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tempo_planner import const
from custom_components.tempo_planner.config_flow import config_errors
from custom_components.tempo_planner.coordinator import entry_config, settings_from

from .test_init import ENTITIES, SETTINGS


async def reply(client) -> dict:
    """The answer to the last command, past the snapshots."""
    while (message := await client.receive_json()).get("type") == "event":
        pass
    return message


async def setup(hass: HomeAssistant, entities: dict | None = None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data={**ENTITIES, **(entities or {})},
        options=SETTINGS,
        unique_id=const.DOMAIN,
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
        # Every user: read-only for non-admins.
        assert kwargs["require_admin"] is False
        # The integration's Configure button opens it.
        assert kwargs["config_panel_domain"] == const.DOMAIN
        assert kwargs["module_url"].startswith("/tempo_planner_static/tempo-planner-panel.js?v=")
        static = static_paths.call_args.args[0][0]
        assert static.url_path == "/tempo_planner_static"
        assert static.path.endswith("tempo_planner/frontend")

        # Reloaded, its settings saved: the panel stays open.
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert register.call_count == 1
        assert static_paths.call_count == 1
        remove.assert_not_called()

        # Removed: the panel goes.
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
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
    # Its charge is planned, so it is not to plug in.
    assert home["car_plug_tonight"] is False
    assert home["car_start"] == "2026-11-23T22:00:00+01:00"
    assert home["car_target_pct"] == 80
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


@pytest.mark.parametrize(
    ("red", "expected"),
    [("21", (21, 40, "jourtempo")), ("inf", (22, 42, "count"))],
)
async def test_days_left_from_jour_tempo(
    hass: HomeAssistant, house, hass_ws_client, red, expected
) -> None:
    """The Jour Tempo integration's own count, its colours in lower case; counted
    when one of its figures is not a number."""
    jourtempo = MockConfigEntry(domain="jourtempo")
    jourtempo.add_to_hass(hass)
    registry = er.async_get(hass)
    for key in (
        "couleur_aujourdhui",
        "couleur_demain",
        "jours_restants_bleu",
        "jours_restants_blanc",
        "jours_restants_rouge",
    ):
        registry.async_get_or_create(
            "sensor",
            "jourtempo",
            f"jourtempo_{key}",
            config_entry=jourtempo,
            suggested_object_id=f"jourtempo_{key}",
        )
    hass.states.async_set("sensor.jourtempo_couleur_aujourdhui", "bleu")
    hass.states.async_set("sensor.jourtempo_couleur_demain", "blanc")
    hass.states.async_set("sensor.jourtempo_jours_restants_bleu", "250")
    hass.states.async_set("sensor.jourtempo_jours_restants_blanc", "40")
    hass.states.async_set("sensor.jourtempo_jours_restants_rouge", red)
    await setup(
        hass,
        {
            const.CONF_TODAY_COLOR: "sensor.jourtempo_couleur_aujourdhui",
            const.CONF_TOMORROW_COLOR: "sensor.jourtempo_couleur_demain",
        },
    )
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "tempo_planner/subscribe"})
    assert (await client.receive_json())["success"]
    event = (await client.receive_json())["event"]
    # Its lower-case colours are read like the others.
    assert (event["today"], event["tomorrow"]) == ("blue", "white")
    home = event["house"]
    assert (home["red_left"], home["white_left"], home["days_left_source"]) == expected


async def test_settings(hass: HomeAssistant, house, hass_ws_client) -> None:
    """Read and saved in the panel: the rest kept, reloaded, the snapshot still coming."""
    entry = await setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "tempo_planner/subscribe"})
    assert (await client.receive_json())["success"]
    await client.receive_json()

    await client.send_json_auto_id({"type": "tempo_planner/settings/get"})
    message = await reply(client)
    result = message["result"]
    fields = {field["name"]: field for field in result["schema"]}
    # Left empty, the colours are read from RTE.
    assert fields[const.CONF_TOMORROW_COLOR]["required"] is False
    assert fields[const.CONF_MAX_POWER]["selector"]["number"]["unit_of_measurement"] == "kW"
    values = result["values"]
    assert values[const.CONF_CAR_TARGET] == "number.car_target"
    assert values[const.CONF_MAX_POWER] == 9
    # Unset: its default.
    assert values[const.CONF_INVERTER_KW] == 6

    # The house's meter as the car's: refused.
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/settings/save",
            "settings": {
                const.CONF_HOUSE_ENERGY: "sensor.house_energy",
                const.CONF_CAR_ENERGY: "sensor.house_energy",
            },
        }
    )
    assert (await reply(client))["error"]["code"] == "invalid_settings"
    # The billed meters: an off-peak one alone, or with a register, refused.
    assert fields[const.CONF_BILLED["peak"]]["selector"] == {"statistic": {"multiple": False}}
    for billed in (
        {const.CONF_BILLED["offpeak"]: "sensor.linky_hc"},
        {
            const.CONF_BILLED["offpeak"]: "sensor.linky_hc",
            const.CONF_BILLED["peak"]: "sensor.linky_hp",
            const.CONF_BILLED["blue_peak"]: "sensor.linky_bleu_hp",
        },
        {const.CONF_BILLED["total"]: "linky:123", const.CONF_BILLED["peak"]: "sensor.linky_hp"},
    ):
        await client.send_json_auto_id({"type": "tempo_planner/settings/save", "settings": billed})
        error = (await reply(client))["error"]
        assert error["code"] == "invalid_settings"
        assert error["message"] in ("billed_incomplete", "billed_mixed")
    # The car's own program starting in the peak hours: refused; later in the night: kept.
    assert const.CONF_CAR_START not in values
    for clock in ("21:00:00", "06:00:00"):
        await client.send_json_auto_id(
            {"type": "tempo_planner/settings/save", "settings": {const.CONF_CAR_START: clock}}
        )
        assert (await reply(client))["error"]["message"] == "car_start_peak"
    assert config_errors({const.CONF_CAR_START: "23:00:00"}) == {}
    assert config_errors({const.CONF_CAR_START: "01:30:00"}) == {}
    assert settings_from({const.CONF_CAR_START: "23:00:00"}).car_start == time(23, 0)
    assert settings_from({}).car_start is None
    # Out of range: refused.
    await client.send_json_auto_id(
        {"type": "tempo_planner/settings/save", "settings": {const.CONF_MAX_POWER: 99}}
    )
    assert (await reply(client))["error"]["code"] == "invalid_format"

    # The car's target entity cleared: the settings' target applies.
    await client.send_json_auto_id(
        {"type": "tempo_planner/settings/save", "settings": {const.CONF_CAR_TARGET: None}}
    )
    message = await reply(client)
    assert message["success"]
    assert const.CONF_CAR_TARGET not in message["result"]["values"]
    await hass.async_block_till_done()
    assert const.CONF_CAR_TARGET not in entry_config(entry)
    assert entry_config(entry)[const.CONF_CAR_SOC] == "sensor.car_battery"
    # 10 % of 87 kWh at 90 %: 9.67 kWh.
    assert hass.states.get("sensor.tempo_planner_car_charge_energy").state == "9.67"

    # Reloaded: the snapshot still comes, from the new coordinator.
    hass.states.async_set("sensor.rte_tempo_prochaine_couleur", "Rouge")
    await hass.async_block_till_done()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    while (message := await client.receive_json())["event"]["tomorrow"] != "red":
        pass


def test_reliability() -> None:
    """The reviews for the panel's card: each part only when it applies."""
    from datetime import date, datetime

    from custom_components.tempo_planner.planner import Color, Plan
    from custom_components.tempo_planner.review import (
        BatteryOutcome,
        CarNight,
        ColorAccuracy,
        DayReview,
        Summary,
    )
    from custom_components.tempo_planner.websocket import reliability

    from .conftest import PARIS

    assert reliability(None) == {}
    plan = Plan(
        night_start=datetime(2026, 11, 23, 22, tzinfo=PARIS),
        night_end=datetime(2026, 11, 24, 6, tzinfo=PARIS),
        tomorrow=Color.WHITE,
    )
    # Nothing reviewed yet: no part, the card is not shown.
    plan.color_accuracy = ColorAccuracy()
    assert reliability(plan) == {}

    plan.color_accuracy = ColorAccuracy(
        days=3,
        right=2,
        by_color={Color.BLUE: (2, 2), Color.RED: (1, 0)},
        misses=((date(2026, 11, 20), Color.WHITE, Color.RED),),
        only_blue=1,
    )
    plan.review = DayReview(
        day=date(2026, 11, 22), color=Color.BLUE, forecast_kwh=12.0, actual_kwh=13.5
    )
    plan.night_review = DayReview(
        day=date(2026, 11, 23),
        planned_charge=True,
        soc_start=20,
        soc_max=60,
        soc_end=58,
        car_planned_start=datetime(2026, 11, 22, 22, tzinfo=PARIS),
        car_planned_kwh=6.0,
        car=CarNight(start=datetime(2026, 11, 22, 22, 20, tzinfo=PARIS), grid_kwh=5.5),
    )
    plan.summary = Summary(mean_abs_error_kwh=1.2, error_days=9, agreement_pct=90, nights=10)
    found = reliability(plan)
    # Under a week: no share, the card says how many days are still needed.
    assert found["colors"] == {
        "right_pct": None,
        "days": 3,
        "right": 2,
        "minimum": 7,
        "only_blue": 1,
        "by_color": {"blue": {"days": 2, "right": 2}, "red": {"days": 1, "right": 0}},
        "misses": [{"day": "2026-11-20", "forecast": "white", "color": "red"}],
    }
    assert found["peak"] == {
        "day": "2026-11-22",
        "color": "blue",
        "forecast": 12.0,
        "actual": 13.5,
        "error": -1.5,
        "mean_abs_error": 1.2,
        "days": 9,
    }
    assert found["battery"] == {
        "day": "2026-11-23",
        "outcome": str(BatteryOutcome.AGREED_CHARGE),
        "agreement": 90,
        "nights": 10,
    }
    assert found["car"]["kwh"] == 5.5
    assert found["car"]["planned_kwh"] == 6.0
    assert found["car"]["start_offset"] == 20

    # No battery nor car set: those parts are left out.
    plan.night_review = DayReview(day=date(2026, 11, 23))
    assert set(reliability(plan)) == {"colors", "peak"}


async def test_read_only_for_a_user_who_is_not_admin(
    hass: HomeAssistant, house, hass_ws_client, hass_read_only_access_token
) -> None:
    """The plan, the energy and the uses read; nothing changed, no secret nor setting given."""
    await setup(hass)
    client = await hass_ws_client(hass, hass_read_only_access_token)

    await client.send_json_auto_id({"type": "tempo_planner/subscribe"})
    assert (await client.receive_json())["success"]
    event = (await client.receive_json())["event"]
    assert "today" in event and "appliances" in event
    assert "announcements" not in event

    await client.send_json_auto_id({"type": "tempo_planner/power/history"})
    assert (await client.receive_json())["success"]
    await client.send_json_auto_id({"type": "tempo_planner/energy/history"})
    assert (await client.receive_json())["success"]

    for message in (
        {"type": "tempo_planner/settings/get"},
        {"type": "tempo_planner/families/get"},
        {"type": "tempo_planner/appliances/list"},
        {"type": "tempo_planner/settings/save", "settings": {}},
        {"type": "tempo_planner/appliances/delete", "appliance_id": "x"},
    ):
        await client.send_json_auto_id(message)
        reply = await client.receive_json()
        assert reply["error"]["code"] == "unauthorized", message
