"""The Linky's index read from Enedis through Conso API."""

import base64
from datetime import date, datetime, time
import json
import random
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.tempo_planner import const
from custom_components.tempo_planner.config_flow import config_errors
from custom_components.tempo_planner.conso import (
    AFTERNOON,
    CLASSES,
    INDEX_URL,
    MORNING,
    REFUSED,
    USER_AGENT,
    ConsoReader,
    ConsoState,
    async_import,
    next_attempt,
    parse_index,
    place,
    prm_of,
    random_time,
    registers_by_day,
    request_days,
    statistic_id,
)
from custom_components.tempo_planner.energy_history import async_energy_history
from custom_components.tempo_planner.planner import Color, Settings

from .conftest import PARIS
from .test_energy_history import by_day
from .test_history import import_hours, setup_planner
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import move_to

PRM = "12345678901234"


@pytest.fixture
def mock_recorder_before_hass(async_setup_recorder_instance) -> None:
    """Start the recorder before Home Assistant."""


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
        # All Enedis can give already read, up to the day before yesterday: nothing today.
        (ConsoState(read_through=date(2026, 12, 7)), at(9, 7), (at(10, 8), at(10, 10))),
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
    assert request_days(ConsoState(read_through=date(2026, 12, 7)), today) is None
    # After a long outage: caught up from the first day missed, a week at a time.
    assert request_days(ConsoState(read_through=date(2026, 11, 20)), today) == (
        date(2026, 11, 21),
        date(2026, 11, 28),
    )


async def reader(hass: HomeAssistant, entry: MockConfigEntry | None = None) -> ConsoReader:
    if entry is None:
        entry = MockConfigEntry(domain=const.DOMAIN)
        entry.add_to_hass(hass)
    conso = ConsoReader(hass, entry, token(), lambda _: Color.UNKNOWN, Settings(), random.Random(3))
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
    conso.state.read_through = date(2026, 12, 7)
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


def answer(index: dict[str, dict[str, int]], unit: str = "Wh") -> dict:
    """An answer of Conso API, shaped like Enedis': the index in Wh by day and class.

    Along with the distributor's calendar and the total, which are not billed.
    """

    def values(by_day: dict[str, int]) -> list[dict]:
        return [{"d": f"{day} 00:00:00", "iv": 0, "v": v} for day, v in by_day.items()]

    classes = {cls: {day: index[day][cls] for day in index} for cls in CLASSES}
    return {
        "idPrm": PRM,
        "periode": {"dateDebut": min(index), "dateFin": max(index)},
        "grandeur": [],
        "contexte": [
            {
                "contexteReleve": "COL",
                "etapeMetier": "BRUT",
                "typeReleve": "AQ",
                "grandeur": [
                    {
                        "grandeurMetier": "CONS",
                        "grandeurPhysique": "EA",
                        "unite": unit,
                        "points": [],
                        "cadranTotalisateur": {"codeCadran": "IDX_EAS_T", "valeur": []},
                        "calendrier": [
                            {
                                "idCalendrier": "DI000003",
                                "libelleCalendrier": "Avec différenciation temporelle",
                                "classeTemporelle": [
                                    {
                                        "idClasseTemporelle": "HCH",
                                        "libelleClasseTemporelle": "Heures Creuses Hiver",
                                        "codeCadran": "IDX_EAS_D3",
                                        "valeur": values(dict.fromkeys(index, 999)),
                                    }
                                ],
                            },
                            {
                                "idCalendrier": "FC000050",
                                "libelleCalendrier": "6 cadrans",
                                "classeTemporelle": [
                                    {
                                        "idClasseTemporelle": cls,
                                        "libelleClasseTemporelle": cls,
                                        "codeCadran": f"IDX_EAS_F{n}",
                                        "valeur": values(by_day),
                                    }
                                    for n, (cls, by_day) in enumerate(classes.items(), 1)
                                ],
                            },
                        ],
                    },
                    {
                        "grandeurMetier": "CONS",
                        "grandeurPhysique": "ERC",
                        "unite": "VArh",
                        "points": [],
                        "cadranTotalisateur": {"codeCadran": "IDX_ERS_C", "valeur": []},
                    },
                ],
            }
        ],
    }


def index(**days: dict[str, int]) -> dict[str, dict[str, int]]:
    """Index in Wh by day (`d2026_11_21`), every class at 1000 unless given."""
    return {
        key[1:].replace("_", "-"): {cls: 1000 for cls in CLASSES} | given
        for key, given in days.items()
    }


def test_parse_index() -> None:
    payload = answer(index(d2026_12_08={"RHP": 5000}, d2026_12_09={"RHP": 7500}))
    found = parse_index(payload)
    assert found[date(2026, 12, 8)]["red_peak"] == 5
    assert found[date(2026, 12, 9)] == {
        **dict.fromkeys(CLASSES.values(), 1.0),
        "red_peak": 7.5,
    }
    assert (
        parse_index(answer(index(d2026_12_08={}), unit="kWh"))[date(2026, 12, 8)]["blue_peak"]
        == 1000
    )
    # A day without all six registers is left out.
    partial = answer(index(d2026_12_08={}))
    partial["contexte"][0]["grandeur"][0]["calendrier"][1]["classeTemporelle"].pop()
    assert parse_index(partial) == {}
    for bad in (None, [], {"contexte": None}, {"contexte": [{"grandeur": [1]}]}):
        assert parse_index(bad) == {}


def test_registers_by_day() -> None:
    found = parse_index(
        answer(index(d2026_12_07={}, d2026_12_08={"RHP": 3000}, d2026_12_09={"RHP": 4000}))
    )
    days = registers_by_day(found)
    # The 9th's energy needs the 10th's index.
    assert list(days) == [date(2026, 12, 7), date(2026, 12, 8)]
    assert days[date(2026, 12, 7)]["red_peak"] == 2
    assert days[date(2026, 12, 8)]["red_peak"] == 1
    assert days[date(2026, 12, 8)]["blue_offpeak"] == 0
    # A day left out by Enedis: the energy across it shared evenly.
    gap = parse_index(answer(index(d2026_12_07={}, d2026_12_09={"RHP": 5000})))
    days = registers_by_day(gap)
    assert list(days) == [date(2026, 12, 7), date(2026, 12, 8)]
    assert days[date(2026, 12, 7)]["red_peak"] == days[date(2026, 12, 8)]["red_peak"] == 2


def test_parse_index_odd_shapes() -> None:
    payload = answer(index(d2026_12_08={}))
    grandeur = payload["contexte"][0]["grandeur"][0]
    grandeur["calendrier"].append("FC000050")
    grandeur["calendrier"][1]["classeTemporelle"].append(42)
    assert list(parse_index(payload)) == [date(2026, 12, 8)]


@pytest.mark.usefixtures("paris")
async def test_still_planned_after_an_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(INDEX_URL, json={"contexte": []})
    conso = await reader(hass)
    with patch("custom_components.tempo_planner.conso.parse_index", side_effect=RuntimeError):
        await conso.async_attempt()
    assert conso.next_at is not None and conso._cancel is not None
    conso.async_stop()


@pytest.mark.usefixtures("paris")
async def test_place() -> None:
    day = date(2026, 12, 8)
    colors = {date(2026, 12, 7): Color.RED, day: Color.WHITE}
    settings = Settings()

    def where(key: str, kwh: float = 8.0) -> list:
        return [(at.hour, kwh) for at, kwh in place(day, key, kwh, colors.get, settings)]

    assert where("white_peak") == [(12, 8)]
    # The red night before ends on the 8th, the white one starts in its evening.
    assert where("red_offpeak") == [(0, 8)]
    assert where("white_offpeak") == [(22, 8)]
    # Both days of a colour, or neither known: split by the hours, 6 and 2.
    colors[date(2026, 12, 7)] = Color.WHITE
    assert where("white_offpeak") == [(0, 6), (22, 2)]
    assert where("blue_offpeak") == [(0, 6), (22, 2)]


async def test_registers_compared_with_the_energy(
    recorder_mock, hass: HomeAssistant, house
) -> None:
    """The registers read from Enedis, imported, as the billed meters of the day."""
    hass.states.async_set("sensor.price_white_peak", "0.2")
    entry = await setup_planner(hass, conso_api_token=token())
    import_hours(hass, {21: 1.0, 22: 1.0})
    await async_wait_recording_done(hass)
    # The 20th blue, the 21st white, the 22nd blue.
    colors = {
        date(2026, 11, 20): Color.BLUE,
        date(2026, 11, 21): Color.WHITE,
        date(2026, 11, 22): Color.BLUE,
    }
    found = parse_index(
        answer(
            index(
                d2026_11_21={},
                d2026_11_22={"BCHP": 18000, "BCHC": 2000, "BUHC": 4000},
                d2026_11_23={"BCHP": 18000, "BCHC": 8000, "BUHC": 6000},
            )
        )
    )
    settings = entry.runtime_data.settings
    assert await async_import(hass, found, colors.get, settings) == date(2026, 11, 22)
    # Again: nothing more.
    assert await async_import(hass, found, colors.get, settings) == date(2026, 11, 22)
    await async_wait_recording_done(hass)

    result = await async_energy_history(hass, entry.runtime_data, date(2026, 11, 21))
    assert result["billed"] == sorted(statistic_id(key) for key in CLASSES.values())
    day = by_day(result)["2026-11-21"]
    # The 21st's white peak, its evening (the 21st's index) and its night (the 22nd's).
    assert day["billed_peak_kwh"] == 17
    assert day["billed_offpeak_kwh"] == 1 + 6
    assert day["billed_peak_eur"] == pytest.approx(17 * 0.2)
    # The 22nd's night is not read yet: no comparison for it.
    assert "billed_offpeak_kwh" not in by_day(result)["2026-11-22"]
    # By calendar day, the 22nd is whole: the end of the 21st's white night
    # and its own blue evening.
    result = await async_energy_history(hass, entry.runtime_data, date(2026, 11, 22), calendar=True)
    assert by_day(result)["2026-11-22"]["billed_offpeak_kwh"] == 6 + 2


async def test_enedis_before_the_meters_first_whole_day(
    recorder_mock, hass: HomeAssistant, house
) -> None:
    """A TIC module's registers start during the 21st: Enedis gives it, they give the 22nd."""
    tic = {const.CONF_BILLED[key]: f"sensor.tic_{key}" for key in CLASSES.values()}
    entry = await setup_planner(hass, conso_api_token=token(), **tic)
    import_hours(hass, {20: 1.0, 21: 1.0, 22: 1.0})
    for key in CLASSES.values():
        kwh = 2.0 if key == "white_peak" else 0.0
        import_hours(hass, {21: kwh}, statistic_id=f"sensor.tic_{key}", hours=range(9, 48))
    await async_wait_recording_done(hass)
    runtime = entry.runtime_data
    first = date(2026, 11, 20)

    # Enedis has not given the 21st yet: no comparison, rather than a part of it.
    days = by_day(await async_energy_history(hass, runtime, first))
    assert "billed_peak_kwh" not in days["2026-11-20"]
    assert "billed_peak_kwh" not in days["2026-11-21"]
    # 18 hours recorded from 06:00, all in the white peak register.
    assert days["2026-11-22"]["billed_peak_kwh"] == 36

    found = parse_index(
        answer(
            index(
                d2026_11_20={},
                d2026_11_21={"BCHP": 5000, "BCHC": 1000},
                d2026_11_22={"BCHP": 22000, "BCHC": 9000},
                d2026_11_23={"BCHP": 99000, "BCHC": 17000},
            )
        )
    )
    await async_import(hass, found, lambda _: Color.WHITE, runtime.settings)
    await async_wait_recording_done(hass)
    result = await async_energy_history(hass, runtime, first)
    assert set(result["billed"]) == {*tic.values(), *map(statistic_id, CLASSES.values())}
    days = by_day(result)
    assert days["2026-11-20"]["billed_peak_kwh"] == 4
    assert days["2026-11-21"]["billed_peak_kwh"] == 17
    assert days["2026-11-22"]["billed_peak_kwh"] == 36
    # Asked for alone, the same.
    for day in ("2026-11-21", "2026-11-22"):
        alone = await async_energy_history(
            hass, runtime, date.fromisoformat(day), date.fromisoformat(day)
        )
        assert by_day(alone)[day]["billed_peak_kwh"] == days[day]["billed_peak_kwh"]
    # By calendar day too, the 21st is Enedis'.
    result = await async_energy_history(hass, runtime, first, calendar=True)
    assert by_day(result)["2026-11-21"]["billed_peak_kwh"] == 17


async def test_enedis_days_kept_without_the_token(
    recorder_mock, hass: HomeAssistant, house
) -> None:
    """The token removed once a TIC module took over: the days already read stay compared."""
    tic = {const.CONF_BILLED[key]: f"sensor.tic_{key}" for key in CLASSES.values()}
    entry = await setup_planner(hass, **tic)
    runtime = entry.runtime_data
    assert runtime.conso is None
    import_hours(hass, {20: 1.0, 21: 1.0, 22: 1.0})
    for key in CLASSES.values():
        kwh = 2.0 if key == "white_peak" else 0.0
        import_hours(hass, {21: kwh}, statistic_id=f"sensor.tic_{key}", hours=range(9, 48))
    await async_wait_recording_done(hass)
    first = date(2026, 11, 20)

    # Never read from Enedis: the TIC module's registers alone.
    result = await async_energy_history(hass, runtime, first)
    assert set(result["billed"]) == set(tic.values())
    assert "billed_peak_kwh" not in by_day(result)["2026-11-20"]

    found = parse_index(
        answer(
            index(
                d2026_11_20={},
                d2026_11_21={"BCHP": 5000, "BCHC": 1000},
                d2026_11_22={"BCHP": 22000, "BCHC": 9000},
                d2026_11_23={"BCHP": 99000, "BCHC": 17000},
            )
        )
    )
    await async_import(hass, found, lambda _: Color.WHITE, runtime.settings)
    await async_wait_recording_done(hass)
    result = await async_energy_history(hass, runtime, first)
    assert set(result["billed"]) == {*tic.values(), *map(statistic_id, CLASSES.values())}
    days = by_day(result)
    assert days["2026-11-20"]["billed_peak_kwh"] == 4
    assert days["2026-11-21"]["billed_peak_kwh"] == 17
    # From its first whole day, the TIC module's.
    assert days["2026-11-22"]["billed_peak_kwh"] == 36


async def test_enedis_days_left_out_without_token_nor_meters(
    recorder_mock, hass: HomeAssistant, house
) -> None:
    """Neither a token nor billed meters: the comparison is off, whatever was imported."""
    entry = await setup_planner(hass)
    import_hours(hass, {20: 1.0})
    found = parse_index(
        answer(index(d2026_11_20={}, d2026_11_21={"BCHP": 5000}, d2026_11_22={"BCHP": 22000}))
    )
    settings = entry.runtime_data.settings
    await async_import(hass, found, lambda _: Color.WHITE, settings)
    await async_wait_recording_done(hass)
    result = await async_energy_history(hass, entry.runtime_data, date(2026, 11, 20))
    assert result["billed"] == []
    assert "billed_peak_kwh" not in by_day(result)["2026-11-20"]
