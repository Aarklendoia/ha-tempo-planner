"""The house learnt from the recorder, and the preheat before a shed day."""

from datetime import date, datetime, time, timedelta
import math
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.tempo_planner import const
from custom_components.tempo_planner.heating import Heating
from custom_components.tempo_planner.house_model import (
    Cooling,
    HouseModel,
    Learnt,
    Samples,
    model_of,
)

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import HOUSE, early_house, move_to, red_day, save, tick

TOMORROW = "sensor.rte_tempo_prochaine_couleur"
LIVING = "sensor.living_temperature"
BEDROOM = "sensor.bedroom_temperature"
OUTSIDE = "sensor.outside_temperature"
HEAT = "sensor.heating_power"
CLIMATE = "climate.living"


@pytest.fixture
async def planner(hass: HomeAssistant, house) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def calls(hass: HomeAssistant) -> dict[str, list]:
    return {"select": async_mock_service(hass, "input_select", "select_option")}


async def save_heating(client, **heating) -> dict:
    await client.send_json_auto_id({"type": "tempo_planner/heating/save", "heating": heating})
    return await client.receive_json()


async def snapshot(client) -> dict:
    await client.send_json_auto_id({"type": "tempo_planner/subscribe"})
    reply = await client.receive_json()
    assert reply["success"], reply
    event = await client.receive_json()
    return event["event"]


def heating_of(entry: MockConfigEntry) -> Heating:
    return entry.runtime_data.heating


async def test_settings_saved_and_checked(hass: HomeAssistant, planner, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    reply = await save_heating(client, enabled=True)
    assert reply["error"]["code"] == "invalid_heating"
    assert "no_indoor" in reply["error"]["message"]
    reply = await save_heating(client, enabled=True, indoor_entities=[LIVING], appliance_id="nope")
    assert "unknown_appliance" in reply["error"]["message"]
    reply = await save_heating(client, preheat_enabled=True, indoor_entities=[LIVING])
    assert "no_preheat_climate" in reply["error"]["message"]
    reply = await save_heating(client, indoor_entities=[CLIMATE])
    assert reply["error"]["code"] == "invalid_format"

    with patch.object(Heating, "_async_series", AsyncMock(return_value={})):
        reply = await save_heating(
            client,
            enabled=True,
            indoor_entities=[LIVING, BEDROOM],
            outdoor_entity=OUTSIDE,
            preheat_not_before="04:00:00",
        )
        assert reply["success"], reply
        assert reply["result"]["heating"]["preheat_not_before"] == "04:00"
        await hass.async_block_till_done()
    heating = (await snapshot(client))["heating"]
    assert heating["indoor_entities"] == [LIVING, BEDROOM]
    assert heating["model"]["cooling_k"] == {"value": None, "samples": 0, "usable": False}
    # Nothing in the recorder: the days are read all the same, and not again.
    assert heating["days"] == 9


def day_series(day: date) -> dict[str, dict[datetime, float]]:
    """A day of 5-minute means: the heating off from 06:00 to 15:00, back at 20:30."""
    living, bedroom, outside, heat, house = {}, {}, {}, {}, {}
    start = datetime.combine(day, time(0), PARIS)
    temperature = 21.0
    for i in range(288):
        at = start + i * timedelta(minutes=5)
        hour = (at - start) / timedelta(hours=1)
        if 6 <= hour < 15:
            # Cooling towards 7 °C, k = 0.025.
            temperature = 7 + (21.5 - 7) * math.exp(-0.025 * (hour - 6))
            power = 0.008
        elif 15 <= hour < 20.5:
            power = 0.3
        elif 20.5 <= hour < 22:
            temperature += 1.2 / 12
            power = 2.2
        else:
            power = 0.4
        living[at] = temperature + 0.2
        bedroom[at] = temperature - 0.2
        outside[at] = 7.0
        heat[at] = power
        house[at] = power + (1.0 if 18 <= hour < 19 else 0.4)
    return {LIVING: living, BEDROOM: bedroom, OUTSIDE: outside, HEAT: heat, HOUSE: house}


async def learning_house(hass: HomeAssistant, client) -> str:
    """A heating appliance with its power sensor, and the house's power."""
    hass.states.async_set("input_select.heating", "Confort")
    reply = await save(
        client,
        name="Heating",
        entity_id="input_select.heating",
        behaviour="reduced",
        reduced_option="Eco",
        power_entity=HEAT,
        early_return=True,
        early_kw=2.0,
    )
    assert reply["success"], reply
    await client.send_json_auto_id(
        {"type": "tempo_planner/power/save", "power": {"house_entity": HOUSE}}
    )
    assert (await client.receive_json())["success"]
    return reply["result"]["appliance"]["id"]


async def test_learnt_from_the_recorder(hass: HomeAssistant, planner, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    appliance = await learning_house(hass, client)
    heating = heating_of(planner)
    days = [date(2026, 11, 14) + timedelta(days=i) for i in range(9)]
    series: dict[str, dict] = {}
    for day in days:
        for entity_id, values in day_series(day).items():
            series.setdefault(entity_id, {}).update(values)
    read = AsyncMock(return_value=series)
    with patch.object(Heating, "_async_series", read):
        reply = await save_heating(
            client,
            enabled=True,
            indoor_entities=[LIVING, BEDROOM],
            outdoor_entity=OUTSIDE,
            appliance_id=appliance,
        )
        assert reply["success"], reply
        await hass.async_block_till_done()
    # The nine days before today, at once.
    [call] = read.await_args_list
    _, start, end = call.args
    assert (start, end) == (
        datetime(2026, 11, 14, tzinfo=PARIS),
        datetime(2026, 11, 23, tzinfo=PARIS),
    )
    assert set(call.args[0]) == {LIVING, BEDROOM, OUTSIDE, HEAT, HOUSE}

    model = heating.model
    assert model.cooling_k.usable == pytest.approx(0.025, rel=0.1)
    assert model.rate.usable == pytest.approx(1.2, rel=0.1)
    assert model.draw_at(7.0) == pytest.approx(2.2, rel=0.05)
    # The house less the heating: 0.4 kW, 1 kW from 18:00 to 19:00.
    assert model.evening == pytest.approx({17: 0.4, 18: 1.0, 19: 0.4, 20: 0.4, 21: 0.4})
    assert model.evenings == 9

    # Read already: not again tonight.
    with patch.object(Heating, "_async_series", read):
        await heating.async_learn()
    assert read.await_count == 1

    # Other sensors: learnt again from scratch.
    with patch.object(Heating, "_async_series", AsyncMock(return_value={})):
        reply = await save_heating(
            client, enabled=True, indoor_entities=[LIVING], appliance_id=appliance
        )
        await hass.async_block_till_done()
    assert heating.model.cooling_k.samples == 0
    assert len(heating.processed) == 9


async def test_learnt_power_in_the_early_return(
    hass: HomeAssistant, planner, calls, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    appliance = await early_house(hass, client)
    heating = heating_of(planner)
    with patch.object(Heating, "_async_series", AsyncMock(return_value={})):
        await save_heating(client, enabled=True, indoor_entities=[LIVING], appliance_id=appliance)
        await hass.async_block_till_done()
    # Learnt: 3 kW once relaunched, 0.2 kW of base load each evening hour.
    heating.model = HouseModel(
        draw=Learnt(3.0, 6), evening={h: 0.2 for h in range(17, 22)}, evenings=6
    )
    shedder = planner.runtime_data.shedder
    await red_day(hass)
    hass.states.async_set("input_select.heating", "Eco")
    await move_to(hass, freezer, datetime(2026, 11, 23, 21, 0, tzinfo=PARIS))
    await tick(hass, freezer, 60)
    assert shedder.early["learned"] == {"base": True, "appliances": [appliance]}
    # 90 %: 8.5 kWh, less 3 kW and 0.2 kW for the hour left, less the margin.
    assert shedder.early["surplus_kwh"] == pytest.approx(8.5 - 3.2 * 59 / 60 - 1, abs=0.02)


async def preheat_house(hass: HomeAssistant, client, act: bool = True, **extra) -> None:
    hass.states.async_set(LIVING, "20.5")
    hass.states.async_set(CLIMATE, "heat", {"temperature": 21, "max_temp": 30})
    with patch.object(Heating, "_async_series", AsyncMock(return_value={})):
        reply = await save_heating(
            client,
            enabled=True,
            indoor_entities=[LIVING],
            preheat_enabled=True,
            preheat_act=act,
            preheat_entities=[CLIMATE],
            preheat_max_c=22,
            **extra,
        )
        assert reply["success"], reply
        await hass.async_block_till_done()


async def test_preheat_before_a_red_day(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    climate = async_mock_service(hass, "climate", "set_temperature")
    await preheat_house(hass, client, preheat_not_before="04:00")
    hass.states.async_set(TOMORROW, "Rouge")
    heating = heating_of(planner)

    # 23:00: nothing learnt yet, 22 °C; 1.5 °C to gain at 1 °C an hour.
    await move_to(hass, freezer, datetime(2026, 11, 23, 23, 0, tzinfo=PARIS))
    status = heating.preheat
    assert status["date"] == "2026-11-24"
    assert status["target"] == 22
    assert status["start"] == "2026-11-24T04:15:00+01:00"
    assert climate == []

    await move_to(hass, freezer, datetime(2026, 11, 24, 4, 15, tzinfo=PARIS))
    assert [c.data for c in climate] == [{"entity_id": CLIMATE, "temperature": 22}]
    hass.states.async_set(CLIMATE, "heat", {"temperature": 22, "max_temp": 30})
    assert heating.preheat["saved"] == {CLIMATE: 21}

    # 06:00: back as it was.
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, tzinfo=PARIS))
    assert climate[-1].data == {"entity_id": CLIMATE, "temperature": 21}
    assert heating.preheat["saved"] is None
    assert len(climate) == 2


async def test_preheat_not_before_the_time_set(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    climate = async_mock_service(hass, "climate", "set_temperature")
    await preheat_house(hass, client, preheat_not_before="05:00")
    hass.states.async_set(TOMORROW, "Rouge")
    await move_to(hass, freezer, datetime(2026, 11, 24, 4, 30, tzinfo=PARIS))
    assert climate == []
    await move_to(hass, freezer, datetime(2026, 11, 24, 5, 0, tzinfo=PARIS))
    assert len(climate) == 1


async def test_preheat_changed_by_hand_is_left_as_it_is(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    climate = async_mock_service(hass, "climate", "set_temperature")
    await preheat_house(hass, client)
    hass.states.async_set(TOMORROW, "Rouge")
    await move_to(hass, freezer, datetime(2026, 11, 24, 4, 30, tzinfo=PARIS))
    assert len(climate) == 1
    hass.states.async_set(CLIMATE, "heat", {"temperature": 20, "max_temp": 30})
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, tzinfo=PARIS))
    assert len(climate) == 1


async def test_preheat_observed_only(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    climate = async_mock_service(hass, "climate", "set_temperature")
    await preheat_house(hass, client, act=False)
    hass.states.async_set(TOMORROW, "Rouge")
    heating = heating_of(planner)
    await move_to(hass, freezer, datetime(2026, 11, 24, 4, 30, tzinfo=PARIS))
    assert climate == []
    assert heating.preheat["started"] == "2026-11-24T04:30:00+01:00"
    assert heating.preheat["observing"] is True
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, tzinfo=PARIS))
    assert climate == []


async def test_no_preheat_before_a_blue_day(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    climate = async_mock_service(hass, "climate", "set_temperature")
    await preheat_house(hass, client)
    hass.states.async_set(TOMORROW, "Bleu")
    heating = heating_of(planner)
    await move_to(hass, freezer, datetime(2026, 11, 24, 4, 30, tzinfo=PARIS))
    assert climate == []
    assert heating.preheat["needed"] is False


async def test_no_preheat_on_a_mild_day(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    climate = async_mock_service(hass, "climate", "set_temperature")
    hass.states.async_set(OUTSIDE, "16")
    await preheat_house(hass, client, outdoor_entity=OUTSIDE)
    heating = heating_of(planner)
    # It cools slowly, and 16 °C outside: 21 °C holds the 19 °C floor till 22:00.
    heating.samples = Samples(
        cooling=[
            Cooling(datetime(2026, 11, d, 6, tzinfo=PARIS), 3.0, 0.025, 12.0, 7.0)
            for d in range(1, 7)
        ]
    )
    heating.model = model_of(heating.samples)
    hass.states.async_set(TOMORROW, "Rouge")
    await move_to(hass, freezer, datetime(2026, 11, 24, 4, 30, tzinfo=PARIS))
    assert climate == []
    assert heating.preheat["needed"] is False
    assert heating.preheat["outdoor"] == 16


async def test_learnt_again_once_the_heating_has_a_power_sensor(
    hass: HomeAssistant, planner, hass_ws_client
) -> None:
    client = await hass_ws_client(hass)
    appliance = await learning_house(hass, client)
    heating = heating_of(planner)
    series: dict[str, dict] = {}
    for day in [date(2026, 11, 14) + timedelta(days=i) for i in range(9)]:
        for entity_id, values in day_series(day).items():
            series.setdefault(entity_id, {}).update(values)
    # The heating chosen before its power sensor was given: the days are read
    # without it, and nothing is learnt but the evenings.
    without = {**planner.runtime_data.shedder.appliances[appliance].to_dict(), "power_entity": None}
    assert (await save(client, **without))["success"]
    read = AsyncMock(return_value=series)
    with patch.object(Heating, "_async_series", read):
        reply = await save_heating(
            client,
            enabled=True,
            indoor_entities=[LIVING, BEDROOM],
            outdoor_entity=OUTSIDE,
            appliance_id=appliance,
        )
        assert reply["success"], reply
        await hass.async_block_till_done()
    assert heating.model.cooling_k.samples == 0
    assert len(heating.processed) == 9

    # Its sensor given on the appliance: the same days are read again, with it.
    assert (await save(client, **{**without, "power_entity": HEAT}))["success"]
    with patch.object(Heating, "_async_series", read):
        await heating.async_learn()
    assert read.await_count == 2
    assert HEAT in read.await_args.args[0]
    assert heating.model.cooling_k.usable == pytest.approx(0.025, rel=0.1)
    assert heating.learnt_power == HEAT


PHONE = "notify.mobile_app_phone"
FAMILY = "notify.famille"
READY = HouseModel(
    cooling_k=Learnt(0.02, 6),
    rate=Learnt(1.5, 6),
    draw=Learnt(2.5, 6),
    evening={h: 0.4 for h in range(17, 22)},
    evenings=6,
)


async def notify_to(hass: HomeAssistant, client) -> dict[str, list]:
    sent = {
        PHONE: async_mock_service(hass, "notify", "mobile_app_phone"),
        FAMILY: async_mock_service(hass, "notify", "famille"),
    }
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/announcements/save",
            "announcements": {"notify_targets": [PHONE, FAMILY]},
        }
    )
    assert (await client.receive_json())["success"]
    return sent


async def test_preheat_proposed_then_driven_from_the_phone(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    sent = await notify_to(hass, client)
    await move_to(hass, freezer, datetime(2026, 11, 24, 8, 0, tzinfo=PARIS))
    await preheat_house(hass, client, act=False)
    heating = heating_of(planner)
    heating.model = READY

    # Not in the night: from 09:00.
    await move_to(hass, freezer, datetime(2026, 11, 24, 8, 59, tzinfo=PARIS))
    assert sent[PHONE] == []
    await move_to(hass, freezer, datetime(2026, 11, 24, 9, 0, tzinfo=PARIS))
    [phone] = sent[PHONE]
    actions = phone.data["data"]["actions"]
    assert [a["title"] for a in actions] == ["Turn on", "No thanks"]
    assert phone.data["title"] == "🌡️ The preheat can drive"
    # Elsewhere, no button: told where to turn it on.
    [family] = sent[FAMILY]
    assert family.data["message"].endswith("Turn it on in the Tempo Planner panel.")
    assert "data" not in family.data
    assert heating.to_dict()["suggestions"] == ["preheat"]

    # Once only.
    await move_to(hass, freezer, datetime(2026, 11, 24, 9, 5, tzinfo=PARIS))
    assert len(sent[PHONE]) == 1

    hass.bus.async_fire("mobile_app_notification_action", {"action": actions[0]["action"]})
    await hass.async_block_till_done()
    assert heating.settings.preheat_act is True
    assert heating.suggestions() == []
    # The answer replaces the proposal on the phone.
    done = sent[PHONE][-1].data
    assert done["title"] == "🌡️ Preheat on"
    assert done["data"] == {"tag": phone.data["data"]["tag"]}


async def test_early_return_proposed_once_its_power_is_learnt(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    sent = await notify_to(hass, client)
    appliance = await early_house(hass, client, act=False)
    with patch.object(Heating, "_async_series", AsyncMock(return_value={})):
        await save_heating(client, enabled=True, indoor_entities=[LIVING], appliance_id=appliance)
        await hass.async_block_till_done()
    heating = heating_of(planner)
    # The evenings learnt, not yet the heating's power.
    heating.model = HouseModel(evening={h: 0.4 for h in range(17, 22)}, evenings=6)
    assert await heating.async_suggest(datetime(2026, 11, 24, 10, 0, tzinfo=PARIS)) == []

    heating.model = READY
    assert await heating.async_suggest(datetime(2026, 11, 24, 10, 0, tzinfo=PARIS)) == ["early"]
    assert "2.5 kW" in sent[PHONE][0].data["message"]

    await client.send_json_auto_id(
        {"type": "tempo_planner/heating/suggestion", "suggestion": "early", "accept": True}
    )
    reply = await client.receive_json()
    assert reply["result"] == {"drives": True}
    assert planner.runtime_data.shedder.power.early_act is True
    assert heating.suggestions() == []


async def test_proposal_turned_down_in_the_panel(
    hass: HomeAssistant, planner, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    sent = await notify_to(hass, client)
    await preheat_house(hass, client, act=False)
    heating = heating_of(planner)
    heating.model = READY
    await client.send_json_auto_id(
        {"type": "tempo_planner/heating/suggestion", "suggestion": "preheat", "accept": False}
    )
    assert (await client.receive_json())["result"] == {"drives": False}
    assert heating.settings.preheat_act is False
    assert heating.suggestions() == []
    # Never notified, then.
    assert await heating.async_suggest(datetime(2026, 11, 24, 10, 0, tzinfo=PARIS)) == []
    assert sent[PHONE] == []
