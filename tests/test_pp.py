"""RTE's PP signals: a red day known two days ahead."""

from datetime import date, datetime, time

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.tempo_planner import const
from custom_components.tempo_planner.announcements import Channel, Tomorrow, compose, compose_pp
from custom_components.tempo_planner.planner import Color
from custom_components.tempo_planner.pp import PP_URL, parse_signals
from custom_components.tempo_planner.websocket import snapshot

from .conftest import PARIS, pp_signals
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import move_to

TODAY = ENTITIES[const.CONF_TODAY_COLOR]
TOMORROW = ENTITIES[const.CONF_TOMORROW_COLOR]
NEXT_RED = "sensor.tempo_planner_next_red_day"


def answer(aioclient_mock: AiohttpClientMocker, **days: bool) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(PP_URL, json=pp_signals(**days))


def pp_calls(aioclient_mock: AiohttpClientMocker) -> int:
    return sum(str(url) == PP_URL for _, url, _, _ in aioclient_mock.mock_calls)


def test_parse_signals() -> None:
    payload = {
        "updatedDate": "2026-12-06T12:00:02",
        "signals": [
            {"date": "2026-12-08T00:00:00+01:00", "isPp": True},
            {"date": "2026-12-07T00:00:00+01:00", "isPp": False},
            {"date": "not a day", "isPp": True},
            {"date": "2026-12-09T00:00:00+01:00", "isPp": "yes"},
        ],
    }
    assert parse_signals(payload) == {date(2026, 12, 8): True, date(2026, 12, 7): False}
    assert parse_signals({"signals": None}) == {}
    assert parse_signals([]) == {}


def test_texts() -> None:
    title, message = compose_pp(date(2026, 12, 8), time(22), time(6), "fr")
    assert title == "🔴 Jour rouge mardi"
    assert message == "RTE signale un jour de pointe : heures pleines de 6 h à 22 h au tarif rouge."
    assert compose_pp(date(2026, 12, 8), time(22), time(6), "en")[0] == "🔴 Red day on Tuesday"

    tomorrow = Tomorrow(Color.BLUE, time(22), time(6), day_after_red=True)
    assert compose(tomorrow, "fr", Channel.VOICE)[1] == (
        "Demain est un jour bleu. Après-demain sera un jour rouge."
    )


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_red_two_days_ahead(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker
) -> None:
    # Monday 23rd, 16:00: Tuesday white, Wednesday signalled PP.
    answer(aioclient_mock, d2026_11_24=False, d2026_11_25=True)
    entry = await _setup(hass)
    coordinator = entry.runtime_data

    assert coordinator.data.tomorrow is Color.WHITE
    assert coordinator.data.day_after is Color.RED
    state = hass.states.get(NEXT_RED)
    assert state.state == "2026-11-25"
    assert state.attributes["source"] == "pp"
    assert state.attributes["pp_signals"] == {"2026-11-24": False, "2026-11-25": True}
    assert coordinator.announcer.tomorrow().day_after_red
    panel = snapshot(coordinator)
    assert (panel["tomorrow"], panel["day_after"]) == ("white", "red")
    assert panel["pp"] == {"2026-11-24": False, "2026-11-25": True}


async def test_pp_day_red_until_its_colour_comes(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker
) -> None:
    # Tuesday signalled PP, its Tempo colour not published yet.
    hass.states.async_set(TOMORROW, "unknown")
    answer(aioclient_mock, d2026_11_24=True, d2026_11_25=False)
    entry = await _setup(hass)
    coordinator = entry.runtime_data

    assert coordinator.data.tomorrow is Color.RED
    assert coordinator.shedder.next_color() is Color.RED
    assert coordinator.data.day_after is Color.UNKNOWN
    assert hass.states.get(NEXT_RED).state == "2026-11-24"

    # The Tempo colour comes: it is what tells now.
    hass.states.async_set(TOMORROW, "Rouge")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(NEXT_RED).attributes["source"] == "tempo"


async def test_read_until_the_day_after_is_known(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    # Before noon: RTE only signals today and tomorrow.
    answer(aioclient_mock, d2026_11_23=False, d2026_11_24=False)
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    assert coordinator.data.day_after is Color.UNKNOWN
    assert hass.states.get(NEXT_RED).state == "unknown"

    # Noon: Wednesday signalled PP; the plan follows.
    answer(aioclient_mock, d2026_11_24=False, d2026_11_25=True)
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 31, tzinfo=PARIS))
    assert coordinator.data.day_after is Color.RED
    assert hass.states.get(NEXT_RED).state == "2026-11-25"

    # Known: RTE is not asked again that day.
    await move_to(hass, freezer, datetime(2026, 11, 23, 17, 2, tzinfo=PARIS))
    assert pp_calls(aioclient_mock) == 1

    # RTE down: the signals known stay.
    aioclient_mock.clear_requests()
    aioclient_mock.get(PP_URL, status=503)
    await move_to(hass, freezer, datetime(2026, 11, 24, 0, 1, tzinfo=PARIS))
    assert pp_calls(aioclient_mock) == 1
    assert coordinator.pp.signal(date(2026, 11, 25)) is True


@pytest.fixture
def notify(hass: HomeAssistant) -> list:
    return async_mock_service(hass, "notify", "famille")


async def test_notified_as_soon_as_signalled(
    hass: HomeAssistant,
    house,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    notify,
    hass_ws_client,
) -> None:
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "tempo_planner/announcements/save",
            "announcements": {"notify_enabled": True, "notify_targets": ["notify.famille"]},
        }
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    # Tomorrow white is notified; nothing of Wednesday yet.
    assert [c.data["title"] for c in notify] == ["⚪ White day tomorrow"]

    answer(aioclient_mock, d2026_11_24=False, d2026_11_25=True)
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 31, tzinfo=PARIS))
    assert [c.data["title"] for c in notify][1:] == ["🔴 Red day on Wednesday"]
    assert notify[1].data["message"] == (
        "RTE signals a peak day: peak hours from 06:00 to 22:00 at the red price."
    )

    # Once only, even after a restart.
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await entry.runtime_data.announcer.async_announce_pp() is False
    assert len(notify) == 2
