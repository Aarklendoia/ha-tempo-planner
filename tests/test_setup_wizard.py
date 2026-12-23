"""The setup wizard: the entities it recognises, and when it opens by itself."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tempo_planner import const
from custom_components.tempo_planner.setup_wizard import Candidate, configured, suggestions

from .test_init import COLORS, ENTITIES, SETTINGS


def tarif(name: str, state: str = "0.15") -> Candidate:
    slug = name.lower().replace(" ", "_")
    return Candidate(f"sensor.tarif_edf_{slug}", "tarif_edf", f"tarif_edf_{name}", state=state)


PRICES = [
    tarif(f"Tarif {color} Tempo Heures {period} TTC")
    for color in ("Bleu", "Blanc", "Rouge")
    for period in ("creuses", "pleines")
]

HOUSE = [
    Candidate("sensor.jourtempo_couleur_aujourdhui", "jourtempo", "jourtempo_couleur_aujourdhui"),
    Candidate("sensor.jourtempo_couleur_demain", "jourtempo", "jourtempo_couleur_demain"),
    Candidate("sensor.rte_tempo_couleur_actuelle", "rtetempo", "rtetempo_x_current_color"),
    Candidate("sensor.rte_tempo_prochaine_couleur", "rtetempo", "rtetempo_x_next_color"),
    Candidate(
        "sensor.teleinfo_period",
        "teleinfo",
        "123_PTEC",
        translation_key="current_tariff_period",
    ),
    *PRICES,
    tarif("Puissance souscrite tempo 12kVA", "12"),
    Candidate(
        "sensor.home_battery_soc",
        "powerocean",
        "X_bpSoc",
        translation_key="bp_soc",
        device_class="battery",
        device_id="system",
        unit="%",
    ),
    Candidate(
        "sensor.pack_soc",
        "powerocean",
        "P_bpSoc",
        translation_key="bp_soc",
        device_class="battery",
        device_id="pack",
        unit="%",
    ),
    Candidate("sensor.phone_battery", "mobile_app", "phone", device_class="battery", unit="%"),
    Candidate(
        "sensor.puissance_soutiree_reseau",
        "template",
        name="Puissance soutirée réseau",
        device_class="power",
        unit="W",
    ),
    Candidate("sensor.inverter_gridpower", "powerocean", device_class="power", unit="W"),
    Candidate("sensor.inverter_housepower", "powerocean", device_class="power", unit="W"),
    Candidate("sensor.netatmo_exterieur", "netatmo", device_class="temperature", unit="°C"),
    Candidate("sensor.living_temperature", "aldes", device_class="temperature", unit="°C"),
    Candidate("weather.home", "met", daily=True),
    Candidate("weather.paris", "meteo_france", daily=True),
    Candidate("weather.hourly_only", "meteo_france"),
    # The planner's own: never suggested.
    Candidate("sensor.tempo_planner_power", const.DOMAIN, device_class="power", unit="W"),
]


def test_what_a_house_suggests() -> None:
    found = suggestions(HOUSE, {"system"})
    assert found == {
        # Jour Tempo before RTE Tempo: it gives the days left.
        const.CONF_TODAY_COLOR: "sensor.jourtempo_couleur_aujourdhui",
        const.CONF_TOMORROW_COLOR: "sensor.jourtempo_couleur_demain",
        const.CONF_TARIFF_PERIOD: "sensor.teleinfo_period",
        **{
            const.CONF_PRICES[f"{color}_{period}"]: (
                f"sensor.tarif_edf_tarif_{name}_tempo_heures_{hours}_ttc"
            )
            for color, name in (("blue", "bleu"), ("white", "blanc"), ("red", "rouge"))
            for period, hours in (("offpeak", "creuses"), ("peak", "pleines"))
        },
        "hard_limit_kw": 12.0,
        # The Energy dashboard's battery, not the pack nor the phone.
        const.CONF_BATTERY_SOC: "sensor.home_battery_soc",
        # Drawn from the grid says it best; the house's own power apart.
        "power_entity": "sensor.puissance_soutiree_reseau",
        "house_entity": "sensor.inverter_housepower",
        "outdoor_entity": "sensor.netatmo_exterieur",
        # Météo-France first, of those that forecast by day.
        const.CONF_WEATHER: "weather.paris",
    }


def test_nothing_suggested_when_several_contend() -> None:
    packs = [c for c in HOUSE if c.platform == "powerocean" and c.device_class == "battery"]
    outdoors = [
        Candidate(f"sensor.{name}_outdoor", "x", device_class="temperature", unit="°C")
        for name in ("north", "south")
    ]
    # Five prices of six are no prices at all.
    found = suggestions([*packs, *outdoors, *PRICES[:5]])
    assert found == {}


def test_rte_tempo_without_jour_tempo() -> None:
    found = suggestions([c for c in HOUSE if c.platform == "rtetempo"])
    assert found == {
        const.CONF_TODAY_COLOR: "sensor.rte_tempo_couleur_actuelle",
        const.CONF_TOMORROW_COLOR: "sensor.rte_tempo_prochaine_couleur",
    }


@pytest.mark.parametrize(
    ("unique_id", "state", "kva"),
    [("1_PREF", "9", 9.0), ("1_ISOUSC", "30", 6.0), ("1_ISOUSC", "unknown", None)],
)
def test_the_subscribed_power_from_the_meter(unique_id: str, state: str, kva) -> None:
    found = suggestions([Candidate("sensor.linky", "teleinfo", unique_id, state=state)])
    assert found.get("hard_limit_kw") == kva
    assert const.CONF_MAX_POWER not in found


def test_set_up_already() -> None:
    assert not configured(COLORS, 0, None)
    assert not configured({**COLORS, const.CONF_SOLAR_PEAK: ""}, 0, None)
    assert configured({**COLORS, const.CONF_MAX_POWER: 9}, 0, None)
    assert configured(COLORS, 1, None)
    assert configured({}, 0, "sensor.grid")


async def _setup(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(domain=const.DOMAIN, data=COLORS, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _ws(client, type_: str) -> dict:
    await client.send_json_auto_id({"type": type_})
    reply = await client.receive_json()
    assert reply["success"], reply
    return reply["result"]


async def test_opens_by_itself_until_gone_through(
    hass: HomeAssistant, house, hass_ws_client
) -> None:
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        "sensor",
        "teleinfo",
        "123_PTEC",
        suggested_object_id="linky_period",
        translation_key="current_tariff_period",
    )
    await _setup(hass)
    client = await hass_ws_client(hass)
    result = await _ws(client, "tempo_planner/setup/get")
    assert result["pending"] is True
    assert result["done"] is False
    assert result["suggestions"][const.CONF_TARIFF_PERIOD] == entry.entity_id
    # Only the colours were set up.
    assert const.CONF_MAX_POWER in result["unset"]
    assert const.CONF_TOMORROW_COLOR not in result["unset"]

    await client.send_json_auto_id({"type": "tempo_planner/subscribe"})
    assert (await client.receive_json())["success"]
    assert (await client.receive_json())["event"]["setup_pending"] is True

    assert await _ws(client, "tempo_planner/setup/finish") == {"done": True}
    result = await _ws(client, "tempo_planner/setup/get")
    assert result["pending"] is False
    assert result["done"] is True

    # Still done after a reload.
    planner = hass.config_entries.async_entries(const.DOMAIN)[0]
    await hass.config_entries.async_reload(planner.entry_id)
    await hass.async_block_till_done()
    assert (await _ws(client, "tempo_planner/setup/get"))["done"] is True


async def test_a_house_set_up_without_it(hass: HomeAssistant, house, hass_ws_client) -> None:
    await _setup(hass, **{**ENTITIES, **SETTINGS})
    client = await hass_ws_client(hass)
    result = await _ws(client, "tempo_planner/setup/get")
    assert result == {**result, "pending": False, "done": False}
