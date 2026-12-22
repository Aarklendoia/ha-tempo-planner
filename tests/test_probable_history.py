"""The probable colours recorded: a sensor per day ahead, and each day's forecasts kept."""

from datetime import date, datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tempo_planner import const
from custom_components.tempo_planner.forecast import NetThresholds, probable_days
from custom_components.tempo_planner.planner import Color
from custom_components.tempo_planner.review import ProbableEntry, note_probable
from custom_components.tempo_planner.websocket import snapshot

from .conftest import PARIS
from .test_forecast import MONDAY, WEATHER
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import move_to

SENSOR = "sensor.tempo_planner_probable_colour_d_{}"
AT = datetime(2026, 11, 23, 16, 0, tzinfo=PARIS)


def test_probable_days_tell_their_source_and_value() -> None:
    wednesday, thursday, friday = (MONDAY + timedelta(days=n) for n in (2, 3, 4))
    found = probable_days(
        {wednesday: 1.0, thursday: 12.0, friday: 12.0},
        {MONDAY: Color.BLUE, MONDAY + timedelta(days=1): Color.WHITE},
        {friday: True},
        MONDAY,
        22,
        42,
        offset=0.5,
        net={thursday: 70.0},
    )
    # Wednesday from the weather, less the offset, under red's threshold.
    weather = found[wednesday]
    assert (weather.color, weather.source, weather.value) == (Color.RED, "weather", 0.5)
    assert weather.red is not None and weather.value < weather.red < weather.white
    # Thursday from RTE's net consumption, whatever the temperature.
    rte = found[thursday]
    assert (rte.color, rte.source, rte.value) == (Color.RED, "rte", 70.0)
    assert rte.red == round(NetThresholds().red(thursday, 21), 1)
    # Friday from RTE's PP signal: no value read.
    assert (found[friday].color, found[friday].source, found[friday].value) == (
        Color.RED,
        "pp",
        None,
    )


def test_probable_days_without_red_on_a_weekend() -> None:
    saturday = date(2026, 11, 28)
    # Mild until Friday, then cold: forecasts stop at the first day without one.
    temps = {MONDAY + timedelta(days=n): 12.0 for n in range(1, 5)} | {saturday: 0.0}
    found = probable_days(temps, {}, {}, MONDAY, 22, 42)
    # White at most on a Saturday: no red threshold that day.
    assert found[saturday].color is Color.WHITE
    assert found[saturday].red is None
    assert found[saturday].white is not None


def test_a_change_adds_one_entry() -> None:
    day = date(2026, 12, 22)
    history: dict[date, list[ProbableEntry]] = {}
    white = ProbableEntry(AT, Color.WHITE, "weather", 5.2)
    assert note_probable(history, {day: white}, MONDAY)
    # The same colour from the same source, its value moved: nothing new.
    later = AT + timedelta(hours=1)
    assert not note_probable(
        history, {day: ProbableEntry(later, Color.WHITE, "weather", 4.9)}, MONDAY
    )
    assert history == {day: [white]}
    # The same colour from RTE's forecast, then red: one entry each.
    rte = ProbableEntry(later, Color.WHITE, "rte", 63.0)
    red = ProbableEntry(later + timedelta(days=1), Color.RED, "rte", 68.0)
    assert note_probable(history, {day: rte}, MONDAY)
    assert note_probable(history, {day: red}, MONDAY)
    assert history == {day: [white, rte, red]}


def test_old_days_are_dropped() -> None:
    old, recent = date(2026, 10, 1), date(2026, 11, 20)
    entry = ProbableEntry(AT, Color.BLUE, "weather", 12.0)
    history = {old: [entry], recent: [entry]}
    assert note_probable(history, {}, date(2026, 10, 24))
    assert history == {recent: [entry]}
    assert not note_probable(history, {}, date(2026, 10, 24))


def test_an_entry_from_the_store() -> None:
    entry = ProbableEntry(AT, Color.RED, "rte_published")
    assert ProbableEntry.from_dict(entry.to_dict()) == entry


def weather(hass: HomeAssistant, days: dict[date, tuple[float, float]]) -> None:
    """A weather entity whose daily forecast is what `days` holds when asked."""

    async def forecast(call: ServiceCall) -> dict:
        return {
            WEATHER: {
                "forecast": [
                    {
                        "datetime": datetime.combine(day, datetime.min.time(), PARIS).isoformat(),
                        "temperature": high,
                        "templow": low,
                    }
                    for day, (high, low) in days.items()
                ]
            }
        }

    hass.services.async_register(
        "weather", "get_forecasts", forecast, supports_response=SupportsResponse.ONLY
    )


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data={**ENTITIES, const.CONF_WEATHER: WEATHER},
        options=SETTINGS,
        unique_id=const.DOMAIN,
        entry_id="planner",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_sensors_and_history(
    hass: HomeAssistant, house, hass_storage, freezer: FrozenDateTimeFactory
) -> None:
    days = {
        date(2026, 11, 25): (4, -2),
        date(2026, 11, 26): (8, 2),
        date(2026, 11, 27): (14, 6),
    }
    weather(hass, days)
    # A day forecast last month: dropped. One forecast last week: kept.
    old = {"at": "2026-10-01T16:00:00+02:00", "color": "blue", "source": "weather"}
    kept = {"at": "2026-11-15T16:00:00+01:00", "color": "white", "source": "weather"}
    hass_storage["tempo_planner.planner"] = {
        "version": 1,
        "data": {"probable": {"2026-10-02": [old], "2026-11-16": [kept]}},
    }
    entry = await _setup(hass)
    coordinator = entry.runtime_data

    # Tomorrow's colour, as RTE published it.
    d1 = hass.states.get(SENSOR.format(1))
    assert d1.state == "white"
    assert d1.attributes["day"] == "2026-11-24"
    assert d1.attributes["source"] == "rte_published"
    # Wednesday cold: red, from a mean of 1 °C.
    d2 = hass.states.get(SENSOR.format(2))
    assert d2.state == "red"
    assert d2.attributes["day"] == "2026-11-25"
    assert d2.attributes["source"] == "weather"
    assert d2.attributes["value"] == 1.0
    assert d2.attributes["value"] < d2.attributes["red_threshold"]
    assert hass.states.get(SENSOR.format(3)).state == "white"
    assert hass.states.get(SENSOR.format(4)).state == "blue"
    # Beyond the forecast: unknown, from nothing.
    d5 = hass.states.get(SENSOR.format(5))
    assert d5.state == "unknown"
    assert d5.attributes["source"] is None
    assert hass.states.get(SENSOR.format(6)).attributes["day"] == "2026-11-29"

    def history() -> dict:
        return {
            day: [(e["color"], e["source"]) for e in entries]
            for day, entries in snapshot(coordinator)["probable_history"].items()
        }

    assert history() == {
        "2026-11-16": [("white", "weather")],
        "2026-11-24": [("white", "rte_published")],
        "2026-11-25": [("red", "weather")],
        "2026-11-26": [("white", "weather")],
        "2026-11-27": [("blue", "weather")],
    }
    # Unchanged on the next refresh.
    await coordinator.async_refresh()
    assert len(snapshot(coordinator)["probable_history"]["2026-11-25"]) == 1

    # Wednesday milder at the next reading: white, one more entry for it.
    days[date(2026, 11, 25)] = (8, 2)
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 31, tzinfo=PARIS))
    assert hass.states.get(SENSOR.format(2)).state == "white"
    wednesday = snapshot(coordinator)["probable_history"]["2026-11-25"]
    assert [(e["color"], e["at"]) for e in wednesday] == [
        ("red", "2026-11-23T16:00:00+01:00"),
        ("white", "2026-11-23T16:31:00+01:00"),
    ]
    assert len(history()["2026-11-26"]) == 1

    # Kept across restarts.
    await move_to(hass, freezer, datetime(2026, 11, 23, 16, 32, tzinfo=PARIS))
    stored = hass_storage["tempo_planner.planner"]["data"]["probable"]
    assert "2026-10-02" not in stored
    assert [e["color"] for e in stored["2026-11-25"]] == ["red", "white"]


async def test_tomorrow_published_after_its_forecast(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set("sensor.rte_tempo_prochaine_couleur", "Inconnu")
    weather(hass, {date(2026, 11, 24): (4, -2)})
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    d1 = hass.states.get(SENSOR.format(1))
    assert (d1.state, d1.attributes["source"]) == ("red", "weather")

    # RTE gives tomorrow white: J+1 shows it, after the forecast in the history.
    hass.states.async_set("sensor.rte_tempo_prochaine_couleur", "Blanc")
    await hass.async_block_till_done()
    d1 = hass.states.get(SENSOR.format(1))
    assert (d1.state, d1.attributes["source"]) == ("white", "rte_published")
    assert [
        (e["color"], e["source"]) for e in snapshot(coordinator)["probable_history"]["2026-11-24"]
    ] == [("red", "weather"), ("white", "rte_published")]


async def test_colours_forecast_right(
    hass: HomeAssistant, house, hass_storage, freezer: FrozenDateTimeFactory
) -> None:
    """The last weeks' forecasts of the day before, against the colours RTE gave."""
    weather(hass, {})
    probable, colors = {}, {}
    for n in range(1, 11):
        day = MONDAY - timedelta(days=n)
        made = datetime.combine(day - timedelta(days=2), datetime.min.time(), PARIS)
        probable[day.isoformat()] = [
            {"at": made.isoformat(), "color": "white", "source": "weather"},
            # Published the day before: not the forecast reviewed.
            {
                "at": (made + timedelta(days=1, hours=11)).isoformat(),
                "color": "blue",
                "source": "rte_published",
            },
        ]
        colors[day.isoformat()] = "blue" if n == 2 else "white"
    hass_storage["tempo_planner.planner"] = {
        "version": 1,
        "data": {"probable": probable, "colors": colors},
    }
    await _setup(hass)
    state = hass.states.get("sensor.tempo_planner_colours_forecast_right")
    # Ten days, the two Sundays left out; today's colour is known, not its forecast.
    assert state.state == "88"
    assert state.attributes["only_blue"] == 2
    assert state.attributes["unit_of_measurement"] == "%"
    assert state.attributes["days"] == 8
    assert state.attributes["right"] == 7
    assert state.attributes["white"] == {"days": 7, "right": 7}
    assert state.attributes["blue"] == {"days": 1, "right": 0}
    assert state.attributes["red"] == {"days": 0, "right": 0}
    assert state.attributes["misses"] == [
        {"day": "2026-11-21", "forecast": "white", "color": "blue"}
    ]
