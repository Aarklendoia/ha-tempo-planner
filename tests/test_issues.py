"""Repairs issues: what the planner can no longer do, said where it shows."""

from datetime import datetime

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.tempo_planner import const, issues
from custom_components.tempo_planner.announcements import Channel
from custom_components.tempo_planner.pp import PP_URL

from .conftest import PARIS, pp_signals
from .test_init import COLORS, ENTITIES, SETTINGS
from .test_load_shedding import move_to
from .test_rte import LIGHT, SEASON, season

BATTERY = ENTITIES[const.CONF_BATTERY_SOC]
MISSING_BATTERY = f"missing_settings_{const.CONF_BATTERY_SOC}_{BATTERY}"


def issue(hass: HomeAssistant, issue_id: str) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(const.DOMAIN, issue_id)


def raised(hass: HomeAssistant) -> set[str]:
    return {i for d, i in ir.async_get(hass).issues if d == const.DOMAIN}


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    # Every entity of the settings exists.
    hass.states.async_set(ENTITIES[const.CONF_PRICES["white_peak"]], "0.2")
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data=ENTITIES,
        options=SETTINGS,
        unique_id=const.DOMAIN,
        entry_id="planner",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _send(client, message: dict) -> dict:
    await client.send_json_auto_id(message)
    reply = await client.receive_json()
    assert reply["success"], reply
    return reply


async def test_entity_gone_and_back(hass: HomeAssistant, house) -> None:
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "ecoflow", "soc", suggested_object_id="battery_soc")
    await _setup(hass)
    assert raised(hass) == set()

    # Recreated under another id by its integration: the old one is gone.
    registry.async_remove(BATTERY)
    hass.states.async_remove(BATTERY)
    await hass.async_block_till_done()
    found = issue(hass, MISSING_BATTERY)
    assert found.translation_key == "missing_entity_settings"
    assert found.translation_placeholders == {"target": BATTERY}

    # Recreated under another id, then renamed to the old one: the issue goes.
    new = registry.async_get_or_create(
        "sensor", "ecoflow", "soc", suggested_object_id="battery_soc"
    )
    await hass.async_block_till_done()
    assert issue(hass, MISSING_BATTERY) is not None
    registry.async_update_entity(new.entity_id, new_entity_id=BATTERY)
    await hass.async_block_till_done()
    assert issue(hass, MISSING_BATTERY) is None


async def test_not_before_started(hass: HomeAssistant, house) -> None:
    # Integrations slow to load are not taken for gone.
    hass.set_state(CoreState.not_running)
    hass.states.async_remove(BATTERY)
    await _setup(hass)
    assert issue(hass, MISSING_BATTERY) is None

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert issue(hass, MISSING_BATTERY) is not None


async def test_appliance_entity_and_notify_service(
    hass: HomeAssistant, house, hass_ws_client
) -> None:
    hass.states.async_set("switch.heater", "on")
    await _setup(hass)
    client = await hass_ws_client(hass)
    reply = await _send(
        client,
        {
            "type": "tempo_planner/appliances/save",
            "appliance": {
                "name": "Radiateur",
                "entity_id": "switch.heater",
                "running_entity": "sensor.heater_power",
                "notify": "notify.phone",
            },
        },
    )
    appliance_id = reply["result"]["appliance"]["id"]
    running = issue(hass, f"missing_appliance_{appliance_id}_running_entity_sensor.heater_power")
    assert running.translation_key == "missing_entity_appliance"
    assert running.translation_placeholders == {
        "target": "sensor.heater_power",
        "name": "Radiateur",
    }
    notify_id = f"missing_appliance_{appliance_id}_notify_notify.phone"
    assert issue(hass, notify_id).translation_key == "missing_service_appliance"

    # The service comes: its issue goes.
    async_mock_service(hass, "notify", "phone")
    await hass.async_block_till_done()
    assert issue(hass, notify_id) is None

    # A disabled appliance is not checked.
    await _send(
        client,
        {
            "type": "tempo_planner/appliances/save",
            "appliance": {**reply["result"]["appliance"], "enabled": False},
        },
    )
    assert not any(i.startswith("missing_appliance") for i in raised(hass))


async def test_announcements(hass: HomeAssistant, house, hass_ws_client) -> None:
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    announcements = {
        "notify_enabled": True,
        "notify_targets": ["notify.famille"],
        "voice_enabled": True,
        "tts_entity": "tts.google",
        "media_players": ["media_player.cuisine"],
    }
    await _send(
        client, {"type": "tempo_planner/announcements/save", "announcements": announcements}
    )
    assert {
        "missing_announcements_notify_notify.famille",
        "missing_announcements_tts_tts.google",
        "missing_announcements_media_player_media_player.cuisine",
    } <= raised(hass)

    # A notify service that refuses: said until a call goes through.
    def refuse(_: ServiceCall) -> None:
        raise HomeAssistantError("phone unreachable")

    hass.services.async_register("notify", "famille", refuse)
    await hass.async_block_till_done()
    assert "missing_announcements_notify_notify.famille" not in raised(hass)
    await entry.runtime_data.announcer.async_test(Channel.NOTIFY)
    failed = issue(hass, "service_failed_notify.famille")
    assert failed.translation_placeholders == {
        "service": "notify.famille",
        "error": "phone unreachable",
    }

    hass.services.async_remove("notify", "famille")
    async_mock_service(hass, "notify", "famille")
    await entry.runtime_data.announcer.async_test(Channel.NOTIFY)
    assert issue(hass, "service_failed_notify.famille") is None


async def test_appliance_not_driven(hass: HomeAssistant, house) -> None:
    entry = await _setup(hass)
    shedder = entry.runtime_data.shedder
    hass.states.async_set("switch.heater", "on")
    appliance = await shedder.async_save_appliance(
        {"name": "Radiateur", "entity_id": "switch.heater"}
    )
    calls: list[ServiceCall] = []

    def turn_off(call: ServiceCall) -> None:
        calls.append(call)
        if len(calls) == 1:
            raise HomeAssistantError("device offline")

    hass.services.async_register("switch", "turn_off", turn_off)
    await shedder._call(appliance, "turn_off")
    found = issue(hass, f"appliance_failed_{appliance.id}")
    assert found.translation_placeholders == {
        "name": "Radiateur",
        "target": "switch.heater",
        "service": "switch.turn_off",
        "error": "device offline",
    }
    await shedder._call(appliance, "turn_off")
    assert issue(hass, f"appliance_failed_{appliance.id}") is None


async def test_dishwasher_delay_not_set(
    hass: HomeAssistant, house, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set("switch.dishwasher_power", "off")
    hass.states.async_set("number.dishwasher_delay", "unavailable")
    await _setup(hass)
    client = await hass_ws_client(hass)
    dishwasher = {
        "enabled": True,
        "trigger_entity": "switch.dishwasher_power",
        "delay_entity": "number.dishwasher_delay",
    }
    await _send(client, {"type": "tempo_planner/dishwasher/save", "dishwasher": dishwasher})

    hass.states.async_set("switch.dishwasher_power", "on")
    await hass.async_block_till_done()
    when = datetime(2026, 11, 23, 16, 0, 5, tzinfo=PARIS)
    freezer.move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()
    found = issue(hass, "dishwasher_delay")
    assert found.translation_key == "dishwasher_unavailable"
    assert found.translation_placeholders == {"target": "number.dishwasher_delay"}

    # Saved again, with the right entity: the failure no longer tells.
    await _send(client, {"type": "tempo_planner/dishwasher/save", "dishwasher": dishwasher})
    assert issue(hass, "dishwasher_delay") is None


async def test_unreadable_settings(
    hass: HomeAssistant, house, hass_storage, hass_ws_client
) -> None:
    hass_storage["tempo_planner.planner.appliances"] = {
        "version": 1,
        "key": "tempo_planner.planner.appliances",
        "data": {
            "appliances": [{"name": "Radiateur", "entity_id": "switch.heater"}],
            "power": {"soft_limit_kw": "beaucoup"},
        },
    }
    hass_storage["tempo_planner.planner.announcements"] = {
        "version": 1,
        "key": "tempo_planner.planner.announcements",
        "data": {"settings": {"voice_time": "au dîner"}},
    }
    await _setup(hass)
    dropped = issue(hass, "unreadable_appliance_Radiateur")
    assert dropped.translation_placeholders == {"name": "Radiateur"}
    assert dropped.is_persistent
    assert issue(hass, "unreadable_power") is not None
    assert issue(hass, "unreadable_announcements") is not None

    # Saved again: the issues go.
    hass.states.async_set("switch.heater", "on")
    client = await hass_ws_client(hass)
    await _send(
        client,
        {
            "type": "tempo_planner/appliances/save",
            "appliance": {"name": "Radiateur", "entity_id": "switch.heater"},
        },
    )
    await _send(client, {"type": "tempo_planner/power/save", "power": {}})
    await _send(client, {"type": "tempo_planner/announcements/save", "announcements": {}})
    assert not {
        "unreadable_appliance_Radiateur",
        "unreadable_power",
        "unreadable_announcements",
    } & (raised(hass))


TOMORROW = ENTITIES[const.CONF_TOMORROW_COLOR]


async def test_tomorrow_unknown_at_offpeak_start(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set(TOMORROW, "unknown")
    await _setup(hass)
    # 16:00: still time for the colour to come.
    assert issue(hass, "tomorrow_color_unknown") is None

    await move_to(hass, freezer, datetime(2026, 11, 23, 22, 0, tzinfo=PARIS))
    found = issue(hass, "tomorrow_color_unknown")
    assert found.translation_placeholders == {"source": TOMORROW}

    # The colour comes: the issue goes, with the plan.
    hass.states.async_set(TOMORROW, "Rouge")
    await move_to(hass, freezer, datetime(2026, 11, 23, 22, 1, tzinfo=PARIS))
    assert issue(hass, "tomorrow_color_unknown") is None

    # Never known, it goes at the end of the off-peak hours.
    hass.states.async_set(TOMORROW, "unknown")
    await move_to(hass, freezer, datetime(2026, 11, 23, 22, 2, tzinfo=PARIS))
    assert issue(hass, "tomorrow_color_unknown") is not None
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, tzinfo=PARIS))
    assert issue(hass, "tomorrow_color_unknown") is None


async def test_tomorrow_red_from_a_pp_signal(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory, aioclient_mock
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(PP_URL, json=pp_signals(d2026_11_24=True))
    hass.states.async_set(TOMORROW, "unknown")
    await _setup(hass)
    await move_to(hass, freezer, datetime(2026, 11, 23, 22, 0, tzinfo=PARIS))
    assert issue(hass, "tomorrow_color_unknown") is None


async def test_tomorrow_unknown_from_rte(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory, aioclient_mock
) -> None:
    # Restarted in the night, RTE giving nothing: said once started.
    freezer.move_to(datetime(2026, 11, 23, 23, 0, tzinfo=PARIS))
    aioclient_mock.get(SEASON, params={"season": "2026-2027"}, json=season())
    aioclient_mock.get(LIGHT, json=season(d2026_11_23="BLUE"))
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data={k: v for k, v in ENTITIES.items() if k not in COLORS},
        options=SETTINGS,
        unique_id=const.DOMAIN,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert issue(hass, "tomorrow_color_unknown").translation_placeholders == {"source": "RTE"}


async def test_an_outage_is_said_once_it_lasts(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    outage = issues.Outage(hass, issues.RTE_PP)
    outage.failed(TimeoutError())
    # A single missed poll: nothing yet.
    assert issue(hass, issues.RTE_PP) is None
    freezer.tick(issues.OUTAGE)
    outage.failed(ValueError("bad answer"))
    raised = issue(hass, issues.RTE_PP)
    assert raised.translation_key == "rte_pp_unreachable"
    assert raised.translation_placeholders == {"error": "bad answer", "since": "23/11 16:00"}
    outage.answered()
    assert issue(hass, issues.RTE_PP) is None
    assert not outage.failing

    # Refused: said at once.
    forecast = issues.Outage(hass, issues.RTE_FORECAST)
    forecast.failed(PermissionError("HTTP 401"), refused=True)
    assert issue(hass, issues.RTE_FORECAST).translation_key == "rte_forecast_refused"


def test_outage_texts() -> None:
    """Each RTE source's issues have their text, in each language."""
    import json
    from pathlib import Path

    folder = Path(issues.__file__).parent
    keys = {
        f"{source}_unreachable"
        for source in (issues.RTE_COLORS, issues.RTE_PP, issues.RTE_FORECAST)
    } | {f"{issues.RTE_FORECAST}_refused"}
    for path in (folder / "strings.json", *(folder / "translations").glob("*.json")):
        texts = json.loads(path.read_text())["issues"]
        for key in keys:
            assert "{since}" in texts[key]["description"] or key.endswith("_refused"), path
            assert "{error}" in texts[key]["description"], path


async def test_rte_down_for_an_hour(
    hass: HomeAssistant,
    house,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The colours and the PP signals from RTE: said in Repairs, gone when RTE is back."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(SEASON, params={"season": "2026-2027"}, status=503)
    aioclient_mock.get(LIGHT, status=503)
    aioclient_mock.get(PP_URL, status=503)
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data={k: v for k, v in ENTITIES.items() if k not in COLORS},
        options=SETTINGS,
        unique_id=const.DOMAIN,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for minute in (16, 31, 46):
        await move_to(hass, freezer, datetime(2026, 11, 23, 16, minute, tzinfo=PARIS))
    assert issue(hass, issues.RTE_COLORS) is None
    await move_to(hass, freezer, datetime(2026, 11, 23, 17, 1, tzinfo=PARIS))
    colors = issue(hass, issues.RTE_COLORS)
    assert colors.translation_key == "rte_colors_unreachable"
    assert colors.translation_placeholders["since"] == "23/11 16:00"
    await move_to(hass, freezer, datetime(2026, 11, 23, 17, 31, tzinfo=PARIS))
    assert issue(hass, issues.RTE_PP).translation_key == "rte_pp_unreachable"

    aioclient_mock.clear_requests()
    aioclient_mock.get(SEASON, params={"season": "2026-2027"}, json=season(d2026_11_23="WHITE"))
    aioclient_mock.get(LIGHT, json=season(d2026_11_23="WHITE", d2026_11_24="BLUE"))
    aioclient_mock.get(PP_URL, json=pp_signals())
    await move_to(hass, freezer, datetime(2026, 11, 23, 17, 46, tzinfo=PARIS))
    assert issue(hass, issues.RTE_COLORS) is None
    await move_to(hass, freezer, datetime(2026, 11, 23, 18, 1, tzinfo=PARIS))
    assert issue(hass, issues.RTE_PP) is None
