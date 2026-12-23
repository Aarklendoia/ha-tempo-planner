"""The setup wizard: whether it is still to do, and what it suggests.

Each step of the wizard saves through the panel's own commands, checked as
the Settings tab checks them; here only what the wizard needs of its own: the
entities it recognises, and whether it was gone through.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import re
from typing import Any

from homeassistant.components.weather import WeatherEntityFeature
from homeassistant.const import ATTR_SUPPORTED_FEATURES
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from . import const

STORAGE_VERSION = 1

# Integrations of home batteries: their charge is a battery sensor.
HOME_BATTERIES = frozenset(
    {
        "powerocean",
        "ecoflow_cloud",
        "huawei_solar",
        "solaredge",
        "enphase_envoy",
        "victron",
        "growatt_server",
        "fronius",
        "sma",
        "powerwall",
        "tesla_fleet",
        "goodwe",
        "solax",
        "foxess",
        "sungrow",
        "solarman",
        "deye",
        "zendure_ha",
        "marstek",
    }
)
# The weather integrations, the likeliest first, when there are several.
WEATHERS = ("meteo_france", "met", "open_meteo", "openweathermap", "accuweather")

_PRICE = re.compile(r"^tarif_edf_Tarif (Bleu|Blanc|Rouge) Tempo Heures (creuses|pleines) TTC$")
_COLORS = {"Bleu": "blue", "Blanc": "white", "Rouge": "red"}
_PERIODS = {"creuses": "offpeak", "pleines": "peak"}

_GRID = {"soutir": 3, "import": 3, "grid": 2, "reseau": 2, "réseau": 2, "linky": 1}
_HOUSE = {"maison": 2, "house": 2, "home": 1, "conso": 1, "load": 1}
_OUTDOOR = {"exterieur": 2, "extérieur": 2, "outdoor": 2, "outside": 2, "dehors": 2}


@dataclass(frozen=True)
class Candidate:
    """An entity, as much of it as the suggestions read."""

    entity_id: str
    platform: str
    unique_id: str = ""
    translation_key: str | None = None
    device_class: str | None = None
    device_id: str | None = None
    name: str = ""
    state: str | None = None
    unit: str | None = None
    # A weather entity that forecasts by day.
    daily: bool = False

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]

    @property
    def words(self) -> str:
        """Where the keywords are looked for: the id and the name, in lower case."""
        return f"{self.entity_id} {self.name}".lower()


def _one(found: Iterable[Candidate]) -> Candidate | None:
    """The only one: several is not a suggestion, but a choice to leave."""
    found = list(found)
    return found[0] if len(found) == 1 else None


def _best(found: Iterable[Candidate], keywords: Mapping[str, int]) -> Candidate | None:
    """The one that names its use best, if no other names it as well."""
    scored = [(sum(v for k, v in keywords.items() if k in c.words), c) for c in found]
    scored = [(score, c) for score, c in scored if score > 0]
    if not scored:
        return None
    top = max(score for score, _ in scored)
    return _one(c for score, c in scored if score == top)


def _number(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def _colors(entities: list[Candidate]) -> dict[str, str]:
    """Jour Tempo's colours first (they give the days left), else RTE Tempo's."""
    jour = {
        key: _one(
            c
            for c in entities
            if c.platform == "jourtempo" and c.unique_id == f"jourtempo_couleur_{suffix}"
        )
        for key, suffix in (
            (const.CONF_TODAY_COLOR, "aujourdhui"),
            (const.CONF_TOMORROW_COLOR, "demain"),
        )
    }
    rte = {
        key: _one(c for c in entities if c.platform == "rtetempo" and c.unique_id.endswith(suffix))
        for key, suffix in (
            (const.CONF_TODAY_COLOR, "_current_color"),
            (const.CONF_TOMORROW_COLOR, "_next_color"),
        )
    }
    for pair in (jour, rte):
        if all(pair.values()):
            return {key: c.entity_id for key, c in pair.items() if c}
    return {}


def _prices(entities: list[Candidate]) -> dict[str, str]:
    """The six Tempo prices of Tarif EDF, all of them or none."""
    found: dict[str, list[str]] = {}
    for c in entities:
        if c.platform == "tarif_edf" and (match := _PRICE.match(c.unique_id)):
            color, period = _COLORS[match[1]], _PERIODS[match[2]]
            found.setdefault(f"{color}_{period}", []).append(c.entity_id)
    prices = {key: ids[0] for key, ids in found.items() if len(ids) == 1}
    if set(prices) != set(const.CONF_PRICES):
        return {}
    return {const.CONF_PRICES[key]: entity_id for key, entity_id in prices.items()}


def _subscribed(entities: list[Candidate]) -> float | None:
    """The subscribed power, in kVA, as Tarif EDF or the Linky gives it."""
    for c in entities:
        tarif = c.platform == "tarif_edf" and "Puissance souscrite" in c.unique_id
        pref = c.platform == "teleinfo" and c.unique_id.endswith("_PREF")
        if tarif or pref:
            value = _number(c.state)
        elif c.platform == "teleinfo" and c.unique_id.endswith("_ISOUSC"):
            # In amperes: 30 A make 6 kVA, as Enedis counts.
            amps = _number(c.state)
            value = amps / 5 if amps is not None else None
        else:
            continue
        if value is not None and 1 <= value <= 36:
            return value
    return None


def _battery(entities: list[Candidate], battery_devices: set[str]) -> Candidate | None:
    charges = [
        c
        for c in entities
        if c.domain == "sensor" and c.device_class == "battery" and c.unit in (None, "%")
    ]
    if battery_devices:
        found = [c for c in charges if c.device_id in battery_devices]
    else:
        found = [c for c in charges if c.platform in HOME_BATTERIES]
    if len(found) > 1:
        # Several packs: the system's own charge names itself.
        found = [c for c in found if "soc" in f"{c.unique_id} {c.translation_key}".lower()] or found
    return _one(found)


def _solar(entities: list[Candidate], *suffixes: str) -> Candidate | None:
    return _one(
        c
        for c in entities
        if c.platform in ("forecast_solar", "solcast_solar")
        and (c.translation_key in suffixes or c.unique_id.endswith(suffixes))
    )


def _weather(entities: list[Candidate]) -> Candidate | None:
    daily = [c for c in entities if c.domain == "weather" and c.daily]
    if len(daily) <= 1:
        return _one(daily)
    for platform in WEATHERS:
        if found := _one(c for c in daily if c.platform == platform):
            return found
    return None


def suggestions(
    candidates: Iterable[Candidate], battery_devices: set[str] | None = None
) -> dict[str, Any]:
    """The settings the entities make likely, by key: only those no other entity contends.

    The keys are the integration's own, then `power_entity` and `house_entity`
    for the shedding and `outdoor_entity` for the heating. `battery_devices`
    are the devices of the Energy dashboard's batteries.
    """
    entities = [c for c in candidates if c.platform != const.DOMAIN]
    found: dict[str, Any] = {**_colors(entities), **_prices(entities)}
    picks: dict[str, Candidate | None] = {
        const.CONF_TARIFF_PERIOD: _one(
            c
            for c in entities
            if c.platform == "teleinfo" and c.translation_key == "current_tariff_period"
        ),
        const.CONF_WEATHER: _weather(entities),
        const.CONF_BATTERY_SOC: _battery(entities, battery_devices or set()),
        const.CONF_SOLAR_TOMORROW: _solar(
            entities, "energy_production_tomorrow", "total_kwh_forecast_tomorrow"
        ),
        const.CONF_SOLAR_PEAK: _solar(
            entities, "power_highest_peak_time_tomorrow", "peak_w_time_tomorrow"
        ),
    }
    power = [
        c
        for c in entities
        if c.domain == "sensor" and c.device_class == "power" and c.unit in ("W", "kW")
    ]
    picks["power_entity"] = _best(power, _GRID)
    picks["house_entity"] = _best(
        (c for c in power if not any(k in c.words for k in _GRID)), _HOUSE
    )
    picks["outdoor_entity"] = _best(
        (c for c in entities if c.domain == "sensor" and c.device_class == "temperature"),
        _OUTDOOR,
    )
    found |= {key: c.entity_id for key, c in picks.items() if c is not None}
    if (kva := _subscribed(entities)) is not None:
        # The subscription is shedding's hard limit; the night's planned loads
        # get it less what the house draws then, which is not known yet.
        found["hard_limit_kw"] = kva
    return found


def configured(config: Mapping[str, Any], appliances: int, power_entity: str | None) -> bool:
    """Whether the house was set up already, without the wizard.

    The colours are all the integration's setup asks: they say nothing.
    """
    keys = {const.CONF_TOMORROW_COLOR, const.CONF_TODAY_COLOR}
    own = any(value not in (None, "") for key, value in config.items() if key not in keys)
    return own or appliances > 0 or power_entity is not None


# --- Home Assistant -------------------------------------------------------


def _candidates(hass: HomeAssistant) -> list[Candidate]:
    found = []
    for entry in er.async_get(hass).entities.values():
        if entry.disabled_by is not None:
            continue
        state = hass.states.get(entry.entity_id)
        attributes = state.attributes if state else {}
        features = attributes.get(ATTR_SUPPORTED_FEATURES) or 0
        found.append(
            Candidate(
                entity_id=entry.entity_id,
                platform=entry.platform,
                unique_id=str(entry.unique_id),
                translation_key=entry.translation_key,
                device_class=entry.device_class or entry.original_device_class,
                device_id=entry.device_id,
                name=str(attributes.get("friendly_name") or entry.original_name or ""),
                state=state.state if state else None,
                unit=attributes.get("unit_of_measurement"),
                daily=bool(features & WeatherEntityFeature.FORECAST_DAILY),
            )
        )
    return found


async def _battery_devices(hass: HomeAssistant) -> set[str]:
    """The devices of the Energy dashboard's batteries, if it has any."""
    try:
        from homeassistant.components.energy.data import async_get_manager
    except ImportError:
        return set()
    try:
        manager = await async_get_manager(hass)
    except Exception:  # noqa: BLE001 - no dashboard is no suggestion, not a failure
        return set()
    sources = (manager.data or {}).get("energy_sources") or []
    registry = er.async_get(hass)
    devices = set()
    for source in sources:
        if source.get("type") != "battery":
            continue
        for key in ("stat_energy_from", "stat_energy_to"):
            entry = registry.async_get(source.get(key) or "")
            if entry and entry.device_id:
                devices.add(entry.device_id)
    return devices


async def async_suggestions(hass: HomeAssistant) -> dict[str, Any]:
    return suggestions(_candidates(hass), await _battery_devices(hass))


class SetupWizard:
    """Whether the wizard was gone through, or put aside: it no longer opens by itself."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, const.store_key(entry_id, const.STORE_SETUP)
        )
        self.done = False

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self.done = bool(stored.get("done"))

    async def async_finish(self) -> None:
        self.done = True
        await self._store.async_save({"done": True})

    def pending(self, configured_: Callable[[], bool]) -> bool:
        return not self.done and not configured_()
