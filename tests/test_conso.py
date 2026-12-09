"""The Linky's index read from Enedis through Conso API."""

import base64
from datetime import date, datetime, time
import json
import random

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.tempo_planner import const
from custom_components.tempo_planner.config_flow import config_errors
from custom_components.tempo_planner.conso import (
    AFTERNOON,
    INDEX_URL,
    MORNING,
    REFUSED,
    USER_AGENT,
    ConsoReader,
    ConsoState,
    next_attempt,
    prm_of,
    random_time,
    request_days,
)

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import move_to

PRM = "12345678901234"


def token(sub: object = (PRM,)) -> str:
    """A token as Conso API gives: a JWT whose `sub` lists the meters."""

    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    sub = list(sub) if isinstance(sub, tuple) else sub
    return f"{part({'alg': 'HS256'})}.{part({'sub': sub, 'exp': 1900000000})}.signature"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PARIS)


def test_prm_of() -> None:
    assert prm_of(token()) == PRM
    assert prm_of(token(PRM)) == PRM
    assert prm_of(f" {token()}\n") == PRM
    assert prm_of(token(("nope", PRM))) == PRM
    for bad in (None, "", "abc", "a.b.c", token(("123",)), token(None)):
        assert prm_of(bad) is None


def test_token_checked_in_the_settings() -> None:
    assert config_errors({const.CONF_CONSO_TOKEN: token()}) == {}
    assert config_errors({const.CONF_CONSO_TOKEN: "abc"}) == {
        const.CONF_CONSO_TOKEN: "conso_token_invalid"
    }


def test_state_kept() -> None:
    state = ConsoState(at(9, 8, 41), True, date(2026, 12, 8))
    assert ConsoState.from_dict(state.to_dict()) == state
    assert ConsoState.from_dict(None) == ConsoState()
    assert ConsoState.from_dict({"last_attempt": "x", "read_through": 3}) == ConsoState()


def test_random_time_in_its_window_never_round() -> None:
    rng = random.Random(1)
    for _ in range(500):
        when = random_time(date(2026, 12, 10), MORNING, at(9, 20), rng)
        assert at(10, 8) <= when < at(10, 10)
        assert when.minute % 5 != 0
    late = random_time(date(2026, 12, 9), MORNING, at(9, 9, 30), rng)
    assert at(9, 9, 31) <= late < at(9, 10)
    assert random_time(date(2026, 12, 9), MORNING, at(9, 9, 58), rng) is None


@pytest.mark.parametrize(
    ("state", "now", "window"),
    [
        # Nothing yet today: this morning.
        (ConsoState(), at(9, 7), (at(9, 8), at(9, 10))),
        # Started too late for the morning: the afternoon, once.
        (ConsoState(), at(9, 11), (at(9, 13), at(9, 15))),
        (ConsoState(), at(9, 16), (at(10, 8), at(10, 10))),
        # The morning failed on Enedis' side: one retry.
        (ConsoState(at(9, 8, 41), True), at(9, 8, 42), (at(9, 13), at(9, 15))),
        # It did not, or the retry is made: tomorrow.
        (ConsoState(at(9, 8, 41), False), at(9, 8, 42), (at(10, 8), at(10, 10))),
        (ConsoState(at(9, 13, 7), True), at(9, 13, 8), (at(10, 8), at(10, 10))),
        # Yesterday already read: nothing today.
        (ConsoState(read_through=date(2026, 12, 8)), at(9, 7), (at(10, 8), at(10, 10))),
    ],
)
def test_next_attempt(state: ConsoState, now: datetime, window: tuple) -> None:
    when = next_attempt(state, now, random.Random(2))
    assert window[0] <= when < window[1]
    assert when > now


def test_request_days() -> None:
    today = date(2026, 12, 9)
    assert request_days(ConsoState(), today) == (date(2026, 12, 2), today)
    assert request_days(ConsoState(read_through=date(2026, 12, 6)), today) == (
        date(2026, 12, 7),
        today,
    )
    assert request_days(ConsoState(read_through=date(2026, 12, 8)), today) is None


async def reader(hass: HomeAssistant, entry: MockConfigEntry | None = None) -> ConsoReader:
    if entry is None:
        entry = MockConfigEntry(domain=const.DOMAIN)
        entry.add_to_hass(hass)
    conso = ConsoReader(hass, entry, token(), random.Random(3))
    await conso.async_load()
    conso.async_start()
    return conso


@pytest.fixture
async def paris(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Paris")
    freezer.move_to(at(9, 7))


@pytest.mark.usefixtures("paris")
async def test_once_a_day_one_retry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    aioclient_mock.get(INDEX_URL, status=503, json={"status": 503})
    conso = await reader(hass)
    morning = conso.next_at
    assert at(9, 8) <= morning < at(9, 10)
    await move_to(hass, freezer, morning)
    calls = [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(INDEX_URL)]
    assert len(calls) == 1
    _, url, _, headers = calls[0]
    assert dict(url.query) == {"pointId": PRM, "dateDebut": "2026-12-02", "dateFin": "2026-12-09"}
    assert headers["User-Agent"] == USER_AGENT
    assert headers["Authorization"] == f"Bearer {token()}"
    assert conso.state.last_attempt == morning and conso.state.retry_wanted

    # A restart before the retry does not ask again.
    await hass.async_block_till_done()
    again = await reader(hass, conso._entry)
    assert again.state.last_attempt == morning
    assert datetime.combine(morning.date(), AFTERNOON[0], PARIS) <= again.next_at
    again.async_stop()

    await move_to(hass, freezer, conso.next_at)
    calls = [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(INDEX_URL)]
    assert len(calls) == 2
    assert not conso.state.retry_wanted
    assert conso.next_at.date() == date(2026, 12, 10)
    assert time(8) <= conso.next_at.time() < time(10)
    conso.async_stop()


@pytest.mark.usefixtures("paris")
async def test_token_refused(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    aioclient_mock.get(INDEX_URL, status=401, json={"status": 401})
    conso = await reader(hass)
    await move_to(hass, freezer, conso.next_at)
    issue = ir.async_get(hass).async_get_issue(const.DOMAIN, REFUSED)
    assert issue is not None and issue.translation_placeholders == {"prm": PRM}
    # Not worth a retry.
    assert conso.next_at.date() == date(2026, 12, 10)

    aioclient_mock.clear_requests()
    aioclient_mock.get(INDEX_URL, json={"contexte": []})
    await move_to(hass, freezer, conso.next_at)
    assert ir.async_get(hass).async_get_issue(const.DOMAIN, REFUSED) is None
    conso.async_stop()


@pytest.mark.usefixtures("paris")
async def test_nothing_asked_when_up_to_date(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    aioclient_mock.get(INDEX_URL, status=503)
    conso = await reader(hass)
    conso.state.read_through = date(2026, 12, 8)
    await conso.async_attempt()
    assert not [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(INDEX_URL)]
    assert conso.state.last_attempt is None
    assert conso.next_at.date() == date(2026, 12, 10)
    conso.async_stop()


async def test_set_up_with_a_token(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker
) -> None:
    """The reader starts with the integration, and asks nothing at once."""
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data=ENTITIES,
        options={**SETTINGS, const.CONF_CONSO_TOKEN: token()},
        unique_id=const.DOMAIN,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    conso = entry.runtime_data.conso
    assert conso is not None and conso.prm == PRM
    # Set up at 16:00: tomorrow morning.
    assert conso.next_at.date() == date(2026, 11, 24)
    assert not [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(INDEX_URL)]
    assert await hass.config_entries.async_unload(entry.entry_id)
