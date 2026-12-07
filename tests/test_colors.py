"""Colours read with the Tempo day they are for (Jour Tempo switches at midnight)."""

from datetime import date, datetime

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tempo_planner import const
from custom_components.tempo_planner.colors import dated_color
from custom_components.tempo_planner.planner import Color

from .conftest import PARIS
from .test_init import ENTITIES, SETTINGS
from .test_load_shedding import move_to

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


async def test_jour_tempo_at_midnight(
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
