"""Colours read with the Tempo day they are for (Jour Tempo switched at midnight before 1.0.3)."""

from datetime import date, datetime

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.tempo_planner import const
from custom_components.tempo_planner.colors import dated_color, meter_color
from custom_components.tempo_planner.planner import Color, Settings

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import SHED, move_to, save

TODAY = ENTITIES[const.CONF_TODAY_COLOR]
TOMORROW = ENTITIES[const.CONF_TOMORROW_COLOR]


@pytest.mark.parametrize(
    ("value", "day", "expected"),
    [
        ("rouge", "2026-12-07", (date(2026, 12, 7), Color.RED)),
        ("Bleu", None, (date(2026, 12, 6), Color.BLUE)),
        ("blanc", "not a date", (date(2026, 12, 6), Color.WHITE)),
        ("unknown", "2026-12-08", (date(2026, 12, 8), Color.UNKNOWN)),
    ],
)
def test_dated_color(value, day, expected) -> None:
    assert dated_color(value, day, date(2026, 12, 6)) == expected


@pytest.fixture
async def planner(hass: HomeAssistant, house) -> MockConfigEntry:
    # As Jour Tempo gives them on the 23rd in the afternoon.
    hass.states.async_set(TODAY, "bleu", {"date": "2026-11-23"})
    hass.states.async_set(TOMORROW, "rouge", {"date": "2026-11-24"})
    entry = MockConfigEntry(
        domain=const.DOMAIN, data=ENTITIES, options=SETTINGS, unique_id=const.DOMAIN
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_jour_tempo_before_1_0_3_at_midnight(
    hass: HomeAssistant, planner, freezer: FrozenDateTimeFactory
) -> None:
    coordinator = planner.runtime_data
    shedder = coordinator.shedder
    await coordinator.async_refresh()
    assert coordinator.read_inputs().tomorrow is Color.RED

    # 00:08: Jour Tempo already gives the 24th as today, the 25th as tomorrow.
    await move_to(hass, freezer, datetime(2026, 11, 24, 0, 8, tzinfo=PARIS))
    hass.states.async_set(TODAY, "rouge", {"date": "2026-11-24"})
    hass.states.async_set(TOMORROW, "unknown", {"date": "2026-11-25"})
    await hass.async_block_till_done()
    await coordinator.async_refresh()

    # The night still belongs to the blue 23rd; the red 24th is still next.
    assert shedder.color() is Color.BLUE
    assert shedder.next_color() is Color.RED
    inputs = coordinator.read_inputs()
    assert (inputs.today, inputs.tomorrow) == (Color.BLUE, Color.RED)
    assert coordinator._colors[date(2026, 11, 23)] is Color.BLUE

    # 06:00: the red day starts, its colour unchanged since midnight.
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, tzinfo=PARIS))
    await coordinator.async_refresh()
    assert shedder.color() is Color.RED
    inputs = coordinator.read_inputs()
    assert (inputs.today, inputs.tomorrow) == (Color.RED, Color.UNKNOWN)
    assert coordinator._colors[date(2026, 11, 23)] is Color.BLUE
    assert coordinator._colors[date(2026, 11, 24)] is Color.RED


async def test_jour_tempo_at_six(
    hass: HomeAssistant, planner, freezer: FrozenDateTimeFactory
) -> None:
    """Since Jour Tempo 1.0.3, its sensors move to the next day at 06:00, with the bill."""
    coordinator = planner.runtime_data
    shedder = coordinator.shedder
    await coordinator.async_refresh()

    # 00:08: still the 23rd and the 24th, as the bill.
    await move_to(hass, freezer, datetime(2026, 11, 24, 0, 8, tzinfo=PARIS))
    await coordinator.async_refresh()
    assert shedder.color() is Color.BLUE
    assert shedder.next_color() is Color.RED
    inputs = coordinator.read_inputs()
    assert (inputs.today, inputs.tomorrow) == (Color.BLUE, Color.RED)

    # 06:00, Jour Tempo not moved on yet: the red announced the day before counts.
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, tzinfo=PARIS))
    assert shedder.color() is Color.RED

    # Moved on a few seconds later: the same red day.
    hass.states.async_set(TODAY, "rouge", {"date": "2026-11-24"})
    hass.states.async_set(TOMORROW, "unknown", {"date": "2026-11-25"})
    await hass.async_block_till_done()
    await coordinator.async_refresh()
    assert shedder.color() is Color.RED
    inputs = coordinator.read_inputs()
    assert (inputs.today, inputs.tomorrow) == (Color.RED, Color.UNKNOWN)
    assert coordinator._colors[date(2026, 11, 23)] is Color.BLUE
    assert coordinator._colors[date(2026, 11, 24)] is Color.RED


PERIOD = "sensor.linky_period"


@pytest.mark.parametrize(
    ("value", "hour", "expected"),
    [
        ("peak_blue_day", 12, Color.BLUE),
        ("off_peak_red_day", 23, Color.RED),
        ("off_peak_white_day", 3, Color.WHITE),
        ("HPJR", 12, Color.RED),
        ("HCJW", 23, Color.WHITE),
        # The meter is late at 22:00: still the same Tempo day.
        ("peak_red_day", 22, Color.RED),
        # Late at 06:00, or early before: another Tempo day's.
        ("off_peak_red_day", 6, Color.UNKNOWN),
        ("peak_red_day", 5, Color.UNKNOWN),
        # Not on Tempo, or not read.
        ("peak", 12, Color.UNKNOWN),
        ("unavailable", 12, Color.UNKNOWN),
    ],
)
async def test_meter_color(hass: HomeAssistant, value, hour, expected) -> None:
    hass.states.async_set(PERIOD, value)
    now = datetime(2026, 11, 24, hour, 0, 5, tzinfo=PARIS)
    assert meter_color(hass, PERIOD, Settings(), now) is expected


async def test_no_meter(hass: HomeAssistant) -> None:
    now = datetime(2026, 11, 24, 12, tzinfo=PARIS)
    assert meter_color(hass, None, Settings(), now) is Color.UNKNOWN
    assert meter_color(hass, PERIOD, Settings(), now) is Color.UNKNOWN


async def test_the_meter_wins_over_the_announced_colour(
    hass: HomeAssistant, house, freezer: FrozenDateTimeFactory, hass_ws_client
) -> None:
    """RTE says blue, the meter bills red: shed, then RTE's again without the meter."""
    async_mock_service(hass, "light", "turn_off")
    async_mock_service(hass, "light", "turn_on")
    hass.states.async_set("light.tree", "on")
    hass.states.async_set(PERIOD, "peak_blue_day")
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data={**ENTITIES, const.CONF_TARIFF_PERIOD: PERIOD},
        options=SETTINGS,
        unique_id=const.DOMAIN,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    assert (await save(client, name="Tree", entity_id="light.tree"))["success"]
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert hass.states.get(SHED).state == "off"

    hass.states.async_set(PERIOD, "peak_red_day")
    await hass.async_block_till_done()
    assert hass.states.get(SHED).state == "on"
    assert coordinator.shedder.color() is Color.RED
    assert coordinator.read_inputs().today is Color.RED
    assert coordinator.next_red_day() == (date(2026, 11, 23), "tempo")

    # Tomorrow is still the announced colour.
    assert coordinator.read_inputs().tomorrow is Color.WHITE

    # 06:00, the meter still in yesterday's red night: the announced white.
    await move_to(hass, freezer, datetime(2026, 11, 23, 22, 0, tzinfo=PARIS))
    hass.states.async_set(PERIOD, "off_peak_red_day")
    await move_to(hass, freezer, datetime(2026, 11, 24, 6, 0, tzinfo=PARIS))
    assert coordinator.shedder.color() is Color.WHITE
    assert hass.states.get(SHED).state == "off"

    hass.states.async_set(PERIOD, "unavailable")
    hass.states.async_set(TODAY, "Blanc")
    await hass.async_block_till_done()
    assert coordinator.shedder.color() is Color.WHITE
    assert coordinator.read_inputs().today is Color.WHITE
