"""The probable colours of the days to come, from the weather forecast."""

import asyncio
from dataclasses import replace
from datetime import date, datetime, timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, SupportsResponse
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.tempo_planner import const
from custom_components.tempo_planner.coordinator import WEATHER_TIMEOUT
from custom_components.tempo_planner.forecast import (
    HORIZON,
    Thresholds,
    _easter,
    daily_means,
    estimate,
    holidays,
    probable_colors,
    red_allowed,
    white_allowed,
)
from custom_components.tempo_planner.planner import Color
from custom_components.tempo_planner.websocket import snapshot

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import move_to

WEATHER = "weather.maison"
# Monday 23 November 2026, the house's day: tomorrow is white.
MONDAY = date(2026, 11, 23)


def test_easter_and_holidays() -> None:
    assert _easter(2025) == date(2025, 4, 20)
    assert _easter(2026) == date(2026, 4, 5)
    assert _easter(2027) == date(2027, 3, 28)
    assert _easter(2038) == date(2038, 4, 25)
    found = holidays(2027)
    # Easter Monday, Ascension, Whit Monday.
    assert {date(2027, 3, 29), date(2027, 5, 6), date(2027, 5, 17)} <= found
    assert date(2027, 12, 25) in found
    assert len(found) == 11


def test_calendar_rules() -> None:
    # A weekday in winter, not a holiday.
    assert red_allowed(date(2026, 12, 16))
    # Not on a weekend, a holiday, or outside November to March.
    assert not red_allowed(date(2026, 12, 19))
    assert not red_allowed(date(2026, 12, 25))
    assert not red_allowed(date(2026, 11, 11))
    assert not red_allowed(date(2026, 10, 14))
    assert not red_allowed(date(2027, 4, 1))
    # White any day but Sunday.
    assert white_allowed(date(2026, 12, 19))
    assert not white_allowed(date(2026, 12, 20))


def test_thresholds_rise_with_the_season_and_the_stock() -> None:
    t = Thresholds()
    december, february = date(2026, 12, 16), date(2027, 2, 16)
    assert t.red(february, 10) > t.red(december, 10)
    assert t.red(december, 20) > t.red(december, 10)
    assert t.white(december, 10, 40) > t.white(december, 10, 10)


def test_estimate() -> None:
    wednesday = date(2026, 12, 16)
    assert estimate(12, wednesday, 18, 27) is Color.BLUE
    assert estimate(6, wednesday, 18, 27) is Color.WHITE
    assert estimate(-2, wednesday, 18, 27) is Color.RED
    # No red left: white; nothing left: blue.
    assert estimate(-2, wednesday, 0, 27) is Color.WHITE
    assert estimate(-2, wednesday, 0, 0) is Color.BLUE
    # Saturday: white at most; Sunday: always blue.
    assert estimate(-2, date(2026, 12, 19), 18, 27) is Color.WHITE
    assert estimate(-10, date(2026, 12, 20), 18, 27) is Color.BLUE
    # Late March with many red days left: red above white's threshold.
    march = date(2027, 3, 31)
    t = Thresholds()
    assert t.red(march, 22) > 10 > t.white(march, 22, 0)
    assert estimate(10, march, 22, 0) is Color.RED


def test_probable_colors() -> None:
    temps = {MONDAY + timedelta(days=n): t for n, t in enumerate([9, 9, 1, 5, 10, 0, 0, 0])}
    found = probable_colors(
        temps,
        {MONDAY: Color.BLUE, MONDAY + timedelta(days=1): Color.WHITE},
        {},
        MONDAY,
        22,
        42,
    )
    # From Wednesday, tomorrow being known; six days ahead at most.
    assert found == {
        date(2026, 11, 25): Color.RED,
        date(2026, 11, 26): Color.WHITE,
        date(2026, 11, 27): Color.BLUE,
        date(2026, 11, 28): Color.WHITE,
        date(2026, 11, 29): Color.BLUE,
    }
    assert max(found) == MONDAY + timedelta(days=HORIZON)


def test_probable_colors_follow_rte() -> None:
    temps = {MONDAY + timedelta(days=n): 10.0 for n in range(7)}
    temps[date(2026, 11, 26)] = -5.0
    found = probable_colors(
        temps,
        {MONDAY: Color.BLUE},
        # Tuesday signalled PP, however mild; Thursday not, however cold.
        {date(2026, 11, 24): True, date(2026, 11, 26): False},
        MONDAY,
        22,
        43,
    )
    assert found[date(2026, 11, 24)] is Color.RED
    assert found[date(2026, 11, 25)] is Color.BLUE
    assert found[date(2026, 11, 26)] is Color.WHITE


def test_probable_colors_use_up_the_stock_and_stop_with_the_forecast() -> None:
    temps = {MONDAY + timedelta(days=n): -8.0 for n in range(4)}
    found = probable_colors(temps, {}, {}, MONDAY, 1, 1)
    # One red, one white left: Tuesday red, Wednesday white, then blue; no
    # forecast after Thursday.
    assert found == {
        date(2026, 11, 24): Color.RED,
        date(2026, 11, 25): Color.WHITE,
        date(2026, 11, 26): Color.BLUE,
    }


def test_probable_colors_shift_by_the_offset() -> None:
    temps = {date(2026, 11, 25): 7.0}
    known = {MONDAY + timedelta(days=1): Color.WHITE}
    assert probable_colors(temps, known, {}, MONDAY, 22, 42) == {date(2026, 11, 25): Color.BLUE}
    # A place 1.5 °C warmer than France: 7 °C there is 5.5 °C for France.
    assert probable_colors(temps, known, {}, MONDAY, 22, 42, 1.5) == {
        date(2026, 11, 25): Color.WHITE
    }


def test_probable_colors_start_a_new_season() -> None:
    # 29 August, the old season's stock spent: from 1 September, a full one.
    today = date(2026, 8, 29)
    temps = {today + timedelta(days=n): 0.0 for n in range(1, 4)}
    assert probable_colors(temps, {}, {}, today, 0, 0) == {
        date(2026, 8, 30): Color.BLUE,
        date(2026, 8, 31): Color.BLUE,
        date(2026, 9, 1): Color.WHITE,
    }


def test_daily_means() -> None:
    assert daily_means(
        [
            {"datetime": "2026-11-25", "temperature": 6, "templow": 0},
            # No low: a typical half range below the high.
            {"datetime": "2026-11-26T12:00:00+01:00", "temperature": 8},
            {"datetime": "2026-11-26", "temperature": 20, "templow": 10},
            {"datetime": "2026-11-27", "temperature": None},
            {"datetime": "nope", "temperature": 3},
            {"temperature": 3},
        ]
    ) == {date(2026, 11, 25): 3.0, date(2026, 11, 26): 5.0}


def weather_forecast(hass: HomeAssistant, days: dict[date, tuple[float, float]]) -> list:
    """The weather entity's daily forecast: highs and lows, given at local midnight."""
    return async_mock_service(
        hass,
        "weather",
        "get_forecasts",
        response={
            WEATHER: {
                "forecast": [
                    {
                        # Midnight in Paris, 23:00 UTC the day before.
                        "datetime": (datetime.combine(day, datetime.min.time(), PARIS)).isoformat(),
                        "temperature": high,
                        "templow": low,
                        "condition": "cloudy",
                    }
                    for day, (high, low) in days.items()
                ]
            }
        },
    )


async def _setup(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data={**ENTITIES, const.CONF_WEATHER: WEATHER},
        options={**SETTINGS, **options},
        unique_id=const.DOMAIN,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_probable_colours_in_the_panel(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    calls = weather_forecast(
        hass,
        {
            date(2026, 11, 24): (12, 6),
            date(2026, 11, 25): (4, -2),
            date(2026, 11, 26): (8, 2),
            date(2026, 11, 27): (14, 6),
        },
    )
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    # Tomorrow is RTE's white; Wednesday cold, Thursday cool, Friday mild.
    assert snapshot(coordinator)["probable"] == {
        "2026-11-25": "red",
        "2026-11-26": "white",
        "2026-11-27": "blue",
    }
    assert calls[0].data == {"entity_id": WEATHER, "type": "daily"}
    # The plan itself still reads only RTE.
    assert coordinator.data.day_after is Color.UNKNOWN

    # Read again after half an hour, not at every refresh.
    await coordinator.async_refresh()
    assert len(calls) == 1
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 31, tzinfo=PARIS))
    assert len(calls) == 2


async def test_offset(hass: HomeAssistant, house) -> None:
    weather_forecast(hass, {date(2026, 11, 25): (10, 4)})
    # 7 °C here, 2 °C warmer than France: 5 °C there, a white day.
    entry = await _setup(hass, **{const.CONF_FORECAST_OFFSET: 2})
    assert snapshot(entry.runtime_data)["probable"] == {"2026-11-25": "white"}


async def test_no_weather_entity(hass: HomeAssistant, house) -> None:
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert snapshot(entry.runtime_data)["probable"] == {}


async def test_weather_failing(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory, caplog
) -> None:
    calls = async_mock_service(
        hass,
        "weather",
        "get_forecasts",
        supports_response=SupportsResponse.ONLY,
        raise_exception=RuntimeError("no forecast"),
    )
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    assert snapshot(coordinator)["probable"] == {}
    # Not asked again at each refresh, but sooner than after a success.
    await coordinator.async_refresh()
    assert len(calls) == 1
    # The next refresh, a quarter of an hour later: within the half hour kept
    # after a success.
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 16, tzinfo=PARIS))
    assert len(calls) == 2

    def warnings() -> list:
        return [
            r
            for r in caplog.records
            if r.levelname == "WARNING"
            and r.getMessage().startswith("Cannot read the daily forecast")
        ]

    # Once per outage, without the traceback: that one is for debugging.
    assert len(warnings()) == 1
    assert not warnings()[0].exc_info


async def test_weather_too_slow(hass: HomeAssistant, house, freezer: FrozenDateTimeFactory) -> None:
    asked = asyncio.Event()

    async def never(call):
        asked.set()
        await asyncio.Event().wait()

    hass.services.async_register(
        "weather", "get_forecasts", never, supports_response=SupportsResponse.ONLY
    )
    setting_up = hass.async_create_task(_setup(hass))
    await asyncio.wait_for(asked.wait(), 5)
    # The clock is frozen: past the timeout by hand.
    freezer.tick(timedelta(seconds=WEATHER_TIMEOUT + 1))
    entry = await asyncio.wait_for(setting_up, 5)
    # The plan is made all the same, without probable colours.
    assert entry.runtime_data.data is not None
    assert snapshot(entry.runtime_data)["probable"] == {}


async def colors(coordinator, inputs) -> dict[date, Color]:
    return {d: p.color for d, p in (await coordinator._async_probable(inputs)).items()}


async def test_tomorrow_red_from_pp_uses_up_a_red(hass: HomeAssistant, house) -> None:
    weather_forecast(hass, {date(2026, 11, 25): (-2, -8)})
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    inputs = replace(coordinator.read_inputs(), tomorrow=Color.RED)
    left = {"red_left": 1, "white_left": 40, "days_left_source": "rte"}
    with patch.object(coordinator, "_days_left", return_value=left):
        # Tomorrow red only from RTE's PP signal: RTE Tempo has not counted it.
        assert await colors(coordinator, inputs) == {date(2026, 11, 25): Color.WHITE}
        # Tomorrow's red given by RTE: already counted.
        hass.states.async_set("sensor.rte_tempo_prochaine_couleur", "Rouge")
        assert await colors(coordinator, inputs) == {date(2026, 11, 25): Color.RED}


async def test_weather_changes_trigger_no_refresh(hass: HomeAssistant, house) -> None:
    weather_forecast(hass, {date(2026, 11, 25): (4, -2)})
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    assert WEATHER not in coordinator.watched
    assert const.CONF_WEATHER in const.ENTITY_KEYS
