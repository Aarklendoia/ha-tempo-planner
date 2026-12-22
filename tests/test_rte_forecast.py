"""The probable colours from RTE's consumption forecast, less the wind production."""

from datetime import date, datetime, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.tempo_planner import const, issues
from custom_components.tempo_planner.config_flow import config_values, keep_secret
from custom_components.tempo_planner.forecast import NetThresholds, estimate_net, probable_colors
from custom_components.tempo_planner.planner import Color
from custom_components.tempo_planner.rte_forecast import (
    CITIES,
    SHORT_TERM_URL,
    TOKEN_URL,
    WEEKLY_URL,
    WIND_URL,
    Slot,
    WindModel,
    net_consumption,
    parse_slots,
    parse_wind,
)
from custom_components.tempo_planner.websocket import snapshot

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS

MONDAY = date(2026, 11, 23)
CREDENTIALS = {const.CONF_RTE_CLIENT_ID: "id", const.CONF_RTE_CLIENT_SECRET: "secret"}


def hourly(days: dict[date, float], **extra) -> list[dict]:
    """A value each hour of each day, from midnight, in RTE's form."""
    return [
        {
            "start_date": (
                start := datetime.combine(day, datetime.min.time(), PARIS) + timedelta(hours=h)
            ).isoformat(),
            "end_date": (start + timedelta(hours=1)).isoformat(),
            "value": mw,
            **extra,
        }
        for day, mw in days.items()
        for h in range(24)
    ]


def slots(days: dict[date, float], kind: str = "", rank: int = 0) -> list[Slot]:
    return [
        Slot(s.start, s.end, s.value, kind, rank)
        for s in parse_slots({"x": [{"values": hourly(days)}]})
    ]


def test_parse_slots() -> None:
    payload = {
        "short_term": [
            {
                "type": "D-2",
                "values": [
                    {
                        "start_date": "2026-11-25T00:00:00+01:00",
                        "end_date": "2026-11-25T01:00:00+01:00",
                        "value": 60000,
                    },
                    # A value of its own horizon wins over its block's.
                    {
                        "start_date": "2026-11-25T01:00:00+01:00",
                        "end_date": "2026-11-25T02:00:00+01:00",
                        "value": "61000",
                        "type": "D-1",
                    },
                    {"start_date": "2026-11-25T02:00:00+01:00", "end_date": "bad", "value": 1},
                    {"start_date": "2026-11-25T03:00:00+01:00", "end_date": "x", "value": None},
                    "nope",
                ],
            },
            "nope",
        ]
    }
    assert [(s.value, s.rank) for s in parse_slots(payload)] == [(60000, 2), (61000, 3)]
    assert parse_slots([]) == parse_slots({"a": None}) == []


def test_parse_wind() -> None:
    def city(*winds) -> dict:
        return {
            "daily": {
                "time": ["2026-11-24", "2026-11-25", "2026-11-26"][: len(winds)],
                "wind_speed_10m_mean": list(winds),
            }
        }

    # The mean of the cities, for the days they all give.
    assert parse_wind([city(10, 20, 30), city(20, 30)]) == {
        date(2026, 11, 24): 15.0,
        date(2026, 11, 25): 25.0,
    }
    # One place: not a list.
    assert parse_wind(city(10)) == {date(2026, 11, 24): 10.0}
    assert parse_wind([city(10), {"error": True}]) == {}
    assert parse_wind([city(None, 12)]) == {date(2026, 11, 25): 12.0}


def test_wind_model() -> None:
    model = WindModel()
    day = date(2026, 11, 25)
    # More wind, more production; beyond the fitted winds, no more.
    assert 0 < model.production(5, day) < model.production(15, day) < model.production(25, day)
    assert model.production(60, day) == model.production(model.highest, day)
    assert model.production(0, day) == model.production(model.lowest, day)
    # The wind farms grow.
    assert model.production(15, date(2027, 11, 25)) > model.production(15, day)


async def test_net_consumption(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("Europe/Paris")
    span = {date(2026, 11, d): 0 for d in range(25, 29)}
    consumption = slots(dict.fromkeys(span, 70000)) + slots(
        # A more recent forecast for the 26th and the 27th.
        {date(2026, 11, 26): 66000, date(2026, 11, 27): 66000},
        rank=3,
    )
    flat = WindModel(0, 100, 0, 0, 0, 0, 0, 100)  # 100 MW per km/h
    winds = {date(2026, 11, 25): 30.0, date(2026, 11, 26): 10.0}
    days = [date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 27)]
    # The 25th to 6:00: 18 hours at 70 GW, then 6 of the 26th's newer 66 GW;
    # no wind forecast for the 27th.
    assert net_consumption(consumption, winds, days, flat) == {
        date(2026, 11, 25): 66.0,
        date(2026, 11, 26): 65.0,
    }


async def test_weekly_versions(hass: HomeAssistant) -> None:
    """RTE's weekly forecasts give each day several times: the latest counts."""
    await hass.config.async_set_time_zone("Europe/Paris")
    span = {date(2026, 11, 25): 0, date(2026, 11, 26): 0}

    def version(made: str, mw: float) -> dict:
        return {"updated_date": made, "values": hourly(dict.fromkeys(span, mw))}

    weekly = parse_slots(
        {
            "weekly_forecasts": [
                version("2026-11-20T11:00:00+01:00", 70000),
                version("2026-11-23T11:00:00+01:00", 60000),
                version("2026-11-22T11:00:00+01:00", 65000),
            ]
        }
    )
    still = WindModel(0, 0, 0, 0, 0, 0, 0, 100)
    days = [date(2026, 11, 25)]
    assert net_consumption(weekly, {days[0]: 10}, days, still) == {days[0]: 60.0}


def test_estimate_net() -> None:
    wednesday = date(2026, 11, 25)
    thresholds = NetThresholds()
    assert thresholds.white(wednesday, 22, 43) < thresholds.red(wednesday, 22)
    assert estimate_net(64, wednesday, 22, 43) is Color.RED
    assert estimate_net(64, wednesday, 0, 43) is Color.WHITE
    assert estimate_net(57, wednesday, 22, 43) is Color.WHITE
    assert estimate_net(50, wednesday, 22, 43) is Color.BLUE
    # Sunday: blue, whatever the consumption.
    assert estimate_net(80, date(2026, 11, 29), 22, 43) is Color.BLUE


def test_probable_colors_prefer_rte() -> None:
    # Mild for the weather, but the net consumption says white; then the weather.
    temps = {MONDAY + timedelta(days=n): 12.0 for n in range(1, 4)}
    net = {date(2026, 11, 24): 57.0}
    assert probable_colors(temps, {}, {}, MONDAY, 22, 43, net=net) == {
        date(2026, 11, 24): Color.WHITE,
        date(2026, 11, 25): Color.BLUE,
        date(2026, 11, 26): Color.BLUE,
    }
    # The net consumption alone, without the weather.
    assert probable_colors({}, {}, {}, MONDAY, 22, 43, net=net) == {date(2026, 11, 24): Color.WHITE}


def answer_wind(aioclient_mock: AiohttpClientMocker, wind: float = 3.0, **kwargs) -> None:
    """Open-Meteo's wind forecast, the same in the ten cities."""
    days = [(MONDAY + timedelta(days=n)).isoformat() for n in range(10)]
    city = {"daily": {"time": days, "wind_speed_10m_mean": [wind] * 10}}
    aioclient_mock.get(WIND_URL, json=[city] * len(CITIES), **kwargs)


def answer_rte(aioclient_mock: AiohttpClientMocker) -> None:
    """RTE's consumption, 6:00 to 6:00: 64 GW on Wednesday, 57 on Thursday, 52 on Friday."""
    span = [date(2026, 11, d) for d in range(24, 29)]
    consumption = dict(zip(span, (60000, 66000, 59000, 52000, 52000), strict=True))
    aioclient_mock.post(
        TOKEN_URL, json={"access_token": "tok", "token_type": "Bearer", "expires_in": 3600}
    )
    aioclient_mock.get(SHORT_TERM_URL, json={"short_term": []})
    aioclient_mock.get(WEEKLY_URL, json={"weekly_forecasts": [{"values": hourly(consumption)}]})
    # Hardly any wind: about 1 GW of wind production.
    answer_wind(aioclient_mock)


async def _setup(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data=ENTITIES,
        options={**SETTINGS, **CREDENTIALS, **options},
        unique_id=const.DOMAIN,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def test_probable_colours_from_rte(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker
) -> None:
    answer_rte(aioclient_mock)
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    await hass.async_block_till_done(wait_background_tasks=True)
    view = snapshot(coordinator)
    # Tomorrow is RTE's white; then the net consumption.
    assert view["probable"] == {
        "2026-11-25": "red",
        "2026-11-26": "white",
        "2026-11-27": "blue",
    }
    assert set(view["probable_sources"].values()) == {"rte"}
    calls = aioclient_mock.mock_calls
    token = next(c for c in calls if str(c[1]) == TOKEN_URL)
    assert token[3]["Authorization"] == "Basic aWQ6c2VjcmV0"  # base64("id:secret")
    asked = [c for c in calls if str(c[1]).startswith(WEEKLY_URL)]
    assert all(c[3]["Authorization"] == "Bearer tok" for c in asked)
    # One token for all; Open-Meteo gets the cities, and no key.
    assert sum(str(c[1]) == TOKEN_URL for c in calls) == 1
    wind = next(c for c in calls if str(c[1]).startswith(WIND_URL))
    assert wind[1].query["latitude"].split(",")[0] == str(CITIES[0][0])
    assert not wind[3]


async def test_refused_parameters_asked_again(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker
) -> None:
    span = [date(2026, 11, d) for d in range(24, 29)]
    aioclient_mock.post(TOKEN_URL, json={"access_token": "tok", "expires_in": 3600})
    aioclient_mock.get(SHORT_TERM_URL, params={"type": "D-1,D-2"}, status=400)
    aioclient_mock.get(SHORT_TERM_URL, json={"short_term": []})
    aioclient_mock.get(
        WEEKLY_URL, json={"weekly_forecasts": [{"values": hourly(dict.fromkeys(span, 61000))}]}
    )
    answer_wind(aioclient_mock)
    entry = await _setup(hass)
    day = date(2026, 11, 25)
    wind = WindModel().production(WindModel().lowest, day)
    assert entry.runtime_data.rte_forecast.data[day] == round((61000 - wind) / 1000, 3)


async def test_not_subscribed(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker, caplog
) -> None:
    """An application without the Consumption API: said so."""
    aioclient_mock.post(TOKEN_URL, json={"access_token": "tok", "expires_in": 3600})
    aioclient_mock.get(SHORT_TERM_URL, status=403)
    await _setup(hass)
    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert any("no subscription to consumption" in w for w in warnings)
    # Asking again will not mend it: said in Repairs at once.
    raised = ir.async_get(hass).async_get_issue(const.DOMAIN, issues.RTE_FORECAST)
    assert raised.translation_key == "rte_forecast_refused"
    assert "no subscription to consumption" in raised.translation_placeholders["error"]


async def test_no_wind(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker, caplog
) -> None:
    """Open-Meteo not answering: the weather, as without RTE."""
    span = [date(2026, 11, d) for d in range(24, 29)]
    aioclient_mock.post(TOKEN_URL, json={"access_token": "tok", "expires_in": 3600})
    aioclient_mock.get(SHORT_TERM_URL, json={"short_term": []})
    aioclient_mock.get(
        WEEKLY_URL, json={"weekly_forecasts": [{"values": hourly(dict.fromkeys(span, 61000))}]}
    )
    aioclient_mock.get(WIND_URL, status=502)
    entry = await _setup(hass)
    assert entry.runtime_data.rte_forecast.data == {}
    assert any("wind forecasts" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("status", [401, 500])
async def test_rte_failing(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker, caplog, status: int
) -> None:
    aioclient_mock.post(TOKEN_URL, status=status)
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    assert snapshot(coordinator)["probable"] == {}
    await coordinator.rte_forecast.async_refresh()
    warnings = [
        r for r in caplog.records if r.levelname == "WARNING" and r.name.endswith("rte_forecast")
    ]
    # Once per outage.
    assert len(warnings) == 1
    assert ("refused" in warnings[0].getMessage()) is (status == 401)
    # A refusal is said at once; RTE not answering, once it lasts.
    raised = ir.async_get(hass).async_get_issue(const.DOMAIN, issues.RTE_FORECAST)
    assert (raised is not None) is (status == 401)


async def test_no_credentials(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker
) -> None:
    entry = await _setup(hass, **dict.fromkeys(CREDENTIALS, ""))
    assert entry.runtime_data.rte_forecast is None
    assert not any(str(c[1]) in (TOKEN_URL, WIND_URL) for c in aioclient_mock.mock_calls)


def test_the_secret_is_only_written() -> None:
    saved = {**SETTINGS, **CREDENTIALS}
    assert config_values(saved)[const.CONF_RTE_CLIENT_SECRET] == ""
    assert config_values(saved)[const.CONF_RTE_CLIENT_ID] == "id"
    # Not typed again: kept.
    assert (
        keep_secret({const.CONF_RTE_CLIENT_ID: "id"}, saved)[const.CONF_RTE_CLIENT_SECRET]
        == "secret"
    )
    # A new one.
    new = {const.CONF_RTE_CLIENT_ID: "id", const.CONF_RTE_CLIENT_SECRET: "other"}
    assert keep_secret(dict(new), saved) == new
    # The client id cleared: the secret goes with it.
    assert const.CONF_RTE_CLIENT_SECRET not in keep_secret(
        {const.CONF_RTE_CLIENT_SECRET: "secret"}, saved
    )


async def test_settings_never_send_the_secret(
    hass: HomeAssistant, house, aioclient_mock: AiohttpClientMocker, hass_ws_client
) -> None:
    answer_rte(aioclient_mock)
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "tempo_planner/settings/get"})
    values = (await client.receive_json())["result"]["values"]
    assert values[const.CONF_RTE_CLIENT_SECRET] == ""
    # Saved as shown, the secret stays.
    await client.send_json_auto_id(
        {"type": "tempo_planner/settings/save", "settings": {**values, "forecast_offset_c": 1}}
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options[const.CONF_RTE_CLIENT_SECRET] == "secret"
