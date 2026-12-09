"""Tempo colours read straight from RTE."""

from datetime import date, datetime

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.tempo_planner import const
from custom_components.tempo_planner.planner import Color
from custom_components.tempo_planner.pp import PP_URL
from custom_components.tempo_planner.rte import BASE_URL, parse_values, season_name

from .conftest import PARIS, pp_signals
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import move_to

SEASON = f"{BASE_URL}/tempo"
LIGHT = f"{BASE_URL}/tempoLight"
TODAY = "sensor.tempo_planner_today_color"
TOMORROW = "sensor.tempo_planner_tomorrow_color"
# No colour entity: the colours come from RTE.
OWN = {
    k: v
    for k, v in ENTITIES.items()
    if k not in (const.CONF_TODAY_COLOR, const.CONF_TOMORROW_COLOR)
}


def rte_calls(aioclient_mock: AiohttpClientMocker) -> int:
    """The colours asked of RTE, its PP signals left out."""
    return sum(str(url) != PP_URL for _, url, _, _ in aioclient_mock.mock_calls)


def clear(aioclient_mock: AiohttpClientMocker) -> None:
    """Forget the answers and the requests, RTE's PP signals still answered."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(PP_URL, json=pp_signals())


def season(**colors: str) -> dict:
    """An answer of RTE: the days as `d2026_11_23="RED"`, with their fallback flags."""
    values = {}
    for key, value in colors.items():
        day = key[1:].replace("_", "-")
        values[day] = value
        values[f"{day}-fallback"] = "false"
    return {"values": values}


def test_parse_values() -> None:
    payload = season(d2026_12_07="RED", d2026_12_08="WHITE", d2026_12_09="nope")
    assert parse_values(payload) == {date(2026, 12, 7): Color.RED, date(2026, 12, 8): Color.WHITE}
    assert parse_values({"values": None}) == {}
    assert parse_values([]) == {}


@pytest.mark.parametrize(
    ("day", "name"),
    [
        (date(2026, 12, 7), "2026-2027"),
        (date(2027, 8, 31), "2026-2027"),
        (date(2026, 9, 1), "2026-2027"),
        (date(2026, 8, 31), "2025-2026"),
    ],
)
def test_season_name(day: date, name: str) -> None:
    assert season_name(day) == name


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=const.DOMAIN, data=OWN, options=SETTINGS, unique_id=const.DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_colours_from_rte(
    hass: HomeAssistant,
    house,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    # The 23rd at 16:00: two red days and a white one used, tomorrow not given yet.
    aioclient_mock.get(
        SEASON,
        params={"season": "2026-2027"},
        json=season(d2026_11_20="RED", d2026_11_21="RED", d2026_11_22="WHITE", d2026_11_23="BLUE"),
    )
    aioclient_mock.get(LIGHT, json=season(d2026_11_23="BLUE"))
    entry = await _setup(hass)
    coordinator = entry.runtime_data

    assert hass.states.get(TODAY).state == "blue"
    assert hass.states.get(TODAY).attributes["date"] == "2026-11-23"
    assert hass.states.get(TOMORROW).state == "unknown"
    assert hass.states.get(TOMORROW).attributes["date"] == "2026-11-24"
    red_left = er.async_get(hass).async_get_entity_id(
        "sensor", const.DOMAIN, f"{entry.entry_id}_rte_red_days_left"
    )
    assert hass.states.get(red_left).state == "20"
    house_ = coordinator.house()
    assert (house_["red_left"], house_["white_left"], house_["days_left_source"]) == (20, 42, "rte")
    # The past days are known from the start, for the calendar and the history.
    assert coordinator.color_of(date(2026, 11, 21)) is Color.RED
    calls = rte_calls(aioclient_mock)

    # Tomorrow's colour comes: the planner and the announcer see it.
    clear(aioclient_mock)
    aioclient_mock.get(LIGHT, json=season(d2026_11_23="BLUE", d2026_11_24="RED"))
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 16, tzinfo=PARIS))
    assert hass.states.get(TOMORROW).state == "red"
    assert coordinator.read_inputs().tomorrow is Color.RED
    assert calls == 2

    # Known: RTE is not asked again before the next day.
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 32, tzinfo=PARIS))
    assert rte_calls(aioclient_mock) == 1

    # 06:00: the red day starts, the night before was blue.
    clear(aioclient_mock)
    aioclient_mock.get(
        SEASON,
        params={"season": "2026-2027"},
        json=season(d2026_11_23="BLUE", d2026_11_24="RED"),
    )
    aioclient_mock.get(LIGHT, json=season(d2026_11_24="RED"))
    await move_to(hass, freezer, datetime(2026, 11, 24, 5, 59, tzinfo=PARIS))
    assert hass.states.get(TODAY).state == "blue"
    assert coordinator.read_inputs().today is Color.BLUE
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, tzinfo=PARIS))
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, 11, tzinfo=PARIS))
    assert hass.states.get(TODAY).state == "red"
    assert hass.states.get(TODAY).attributes["date"] == "2026-11-24"
    assert hass.states.get(TOMORROW).state == "unknown"
    assert entry.runtime_data.shedder.color() is Color.RED
    assert coordinator.read_inputs().today is Color.RED


async def test_rte_not_answering(
    hass: HomeAssistant,
    house,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.get(SEASON, params={"season": "2026-2027"}, status=503)
    aioclient_mock.get(LIGHT, exc=TimeoutError)
    entry = await _setup(hass)
    # Set up all the same; the colours are unknown, the planner says so.
    assert hass.states.get(TODAY).state == "unknown"
    assert entry.runtime_data.read_inputs().tomorrow is Color.UNKNOWN

    # RTE back: the season is read again.
    clear(aioclient_mock)
    aioclient_mock.get(SEASON, params={"season": "2026-2027"}, json=season(d2026_11_23="WHITE"))
    aioclient_mock.get(LIGHT, json=season(d2026_11_23="WHITE", d2026_11_24="BLUE"))
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 16, tzinfo=PARIS))
    assert hass.states.get(TODAY).state == "white"
    assert hass.states.get(TOMORROW).state == "blue"

    # Down again: the colours known stay.
    clear(aioclient_mock)
    aioclient_mock.get(LIGHT, status=500)
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, 11, tzinfo=PARIS))
    assert hass.states.get(TODAY).state == "blue"


async def test_colours_kept_over_a_restart(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker
) -> None:
    """RTE down when Home Assistant starts again: the colours it gave stay."""
    aioclient_mock.get(
        SEASON,
        params={"season": "2026-2027"},
        json=season(d2026_11_21="RED", d2026_11_22="WHITE", d2026_11_23="WHITE"),
    )
    aioclient_mock.get(LIGHT, json=season(d2026_11_23="WHITE", d2026_11_24="BLUE"))
    entry = await _setup(hass)
    assert hass.states.get(TOMORROW).state == "blue"

    clear(aioclient_mock)
    aioclient_mock.get(SEASON, params={"season": "2026-2027"}, status=503)
    aioclient_mock.get(LIGHT, status=503)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(TODAY).state == "white"
    assert hass.states.get(TOMORROW).state == "blue"
    house_ = entry.runtime_data.house()
    assert (house_["red_left"], house_["white_left"]) == (21, 41)
    assert entry.runtime_data.color_of(date(2026, 11, 21)) is Color.RED


async def test_a_colour_entity_chosen(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(SEASON, params={"season": "2026-2027"}, json=season(d2026_11_23="BLUE"))
    aioclient_mock.get(LIGHT, json=season(d2026_11_23="BLUE"))
    entry = await _setup(hass)
    assert hass.states.get(TODAY) is not None

    # RTE Tempo chosen: the planner's own sensors go, RTE is not asked.
    clear(aioclient_mock)
    hass.config_entries.async_update_entry(entry, options={**SETTINGS, **ENTITIES})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get(TODAY) is None
    assert entry.runtime_data.rte is None
    assert rte_calls(aioclient_mock) == 0
    assert entry.runtime_data.read_inputs().tomorrow is Color.WHITE
