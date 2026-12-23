"""Constants for Tempo Planner."""

from __future__ import annotations

DOMAIN = "tempo_planner"

# What each entry keeps in .storage, by part of its key: all removed with it.
STORE_COORDINATOR = ""
STORE_ANNOUNCEMENTS = "announcements"
STORE_CONSO = "conso"
STORE_DISHWASHER = "dishwasher"
STORE_RTE = "rte"
STORE_APPLIANCES = "appliances"
STORE_HEATING = "heating"
STORE_SETUP = "setup"
STORES = (
    STORE_COORDINATOR,
    STORE_ANNOUNCEMENTS,
    STORE_CONSO,
    STORE_DISHWASHER,
    STORE_RTE,
    STORE_APPLIANCES,
    STORE_HEATING,
    STORE_SETUP,
)


def store_key(entry_id: str, part: str = STORE_COORDINATOR) -> str:
    """An entry's key in .storage."""
    return f"{DOMAIN}.{entry_id}.{part}" if part else f"{DOMAIN}.{entry_id}"


# Entities read by the planner.
CONF_TOMORROW_COLOR = "tomorrow_color_entity"
CONF_TODAY_COLOR = "today_color_entity"
# The tariff period in progress as the Linky gives it (TIC): the colour it bills.
CONF_TARIFF_PERIOD = "tariff_period_entity"
CONF_SOLAR_TOMORROW = "solar_tomorrow_entity"
CONF_SOLAR_PEAK = "solar_peak_entity"
CONF_BATTERY_SOC = "battery_soc_entity"
CONF_CAR_SOC = "car_soc_entity"
CONF_CAR_PLUGGED = "car_plugged_entity"
CONF_CAR_CHARGING = "car_charging_entity"
CONF_TRIP_CALENDAR = "trip_calendar_entity"
CONF_CAR_TARGET = "car_target_entity"
# Driven, not read: the battery's grid charge (anything turn_on/turn_off
# drives, like an EcoFlow charging window) and its power (a number, W or kW).
CONF_BATTERY_CHARGE = "battery_charge_entity"
CONF_BATTERY_POWER = "battery_power_entity"
# The daily forecast of a weather entity: the probable colours of the days to come.
CONF_WEATHER = "weather_entity"
# An application of data.rte-france.com: RTE's forecasts of the net
# consumption, for the probable colours. The secret is never sent back.
CONF_RTE_CLIENT_ID = "rte_client_id"
CONF_RTE_CLIENT_SECRET = "rte_client_secret"
# Read from the recorder's statistics once a day, not watched.
CONF_HOUSE_ENERGY = "house_energy_entity"
# Subtracted from the house history when the house meter includes the charger.
CONF_CAR_ENERGY = "car_energy_entity"
# What the energy tab counts as drawn from the grid, instead of the Energy
# dashboard's: a meter of one's own, to compare with the billed ones.
CONF_GRID_ENERGY = "grid_energy_entity"
HISTORY_KEYS = (CONF_HOUSE_ENERGY, CONF_CAR_ENERGY, CONF_GRID_ENERGY)
# Entities read on each refresh but whose changes trigger none.
UNWATCHED_KEYS = (CONF_WEATHER, CONF_BATTERY_CHARGE, CONF_BATTERY_POWER)

# One price entity per colour and period, keyed like planner.DEFAULT_PRICES.
PRICE_KEYS = (
    "blue_offpeak",
    "blue_peak",
    "white_offpeak",
    "white_peak",
    "red_offpeak",
    "red_peak",
)
CONF_PRICES = {key: f"price_{key}_entity" for key in PRICE_KEYS}

# The billed meters, compared with what the planner counts, in one of three
# forms: the Linky's six Tempo registers, keyed like the prices; an off-peak
# and a peak meter; or one meter of everything (an Enedis import), split by
# the off-peak hours. Long-term statistics, entities or not, read on demand.
BILLED_PERIODS = ("offpeak", "peak")
BILLED_TOTAL = "total"
BILLED_FORMS = (PRICE_KEYS, BILLED_PERIODS, (BILLED_TOTAL,))
CONF_BILLED = {key: f"billed_{key}_entity" for form in BILLED_FORMS for key in form}
# A Conso API token: the Linky's index read from Enedis, without hardware.
CONF_CONSO_TOKEN = "conso_api_token"

# The families chosen in the panel for the Energy dashboard's devices, by meter:
# kept in the options, beside the settings.
CONF_FAMILIES = "device_families"

ENTITY_KEYS = (
    CONF_TOMORROW_COLOR,
    CONF_TODAY_COLOR,
    CONF_TARIFF_PERIOD,
    CONF_SOLAR_TOMORROW,
    CONF_SOLAR_PEAK,
    CONF_BATTERY_SOC,
    CONF_BATTERY_CHARGE,
    CONF_BATTERY_POWER,
    CONF_CAR_SOC,
    CONF_CAR_PLUGGED,
    CONF_CAR_CHARGING,
    CONF_TRIP_CALENDAR,
    CONF_CAR_TARGET,
    CONF_WEATHER,
    CONF_HOUSE_ENERGY,
    CONF_CAR_ENERGY,
    CONF_GRID_ENERGY,
    *CONF_PRICES.values(),
)

# Settings (options); the defaults are those of planner.Settings.
CONF_OFFPEAK_START = "offpeak_start"
CONF_OFFPEAK_END = "offpeak_end"
CONF_MAX_POWER = "max_power_kw"
CONF_BATTERY_CAPACITY = "battery_capacity_kwh"
CONF_BATTERY_RESERVE = "battery_reserve_pct"
CONF_BATTERY_CHARGE_KW = "battery_charge_kw"
# In euro cents per kWh in the options.
CONF_BATTERY_MIN_GAIN = "battery_min_gain_ct"
CONF_PEAK_LOAD = "peak_load_kwh"
CONF_PEAK_LOAD_DAYS = "peak_load_days"
CONF_CAR_CAPACITY = "car_capacity_kwh"
CONF_CAR_CHARGE_KW = "car_charge_kw"
CONF_CAR_TARGET_PCT = "car_target_pct"
CONF_CAR_MIN = "car_min_kwh"
CONF_CAR_STARTS_AT_OFFPEAK = "car_starts_at_offpeak"
CONF_CAR_START = "car_start"
CONF_CAR_RESERVE = "car_reserve_pct"
CONF_CAR_DAILY = "car_daily_kwh"
CONF_TRIP_KEYWORD = "trip_keyword"
CONF_INVERTER_KW = "inverter_kw"
# In euro cents per kWh in the options.
CONF_RESALE = "resale_ct"
DEFAULT_TRIP_KEYWORD = "Voyage"
# Calendar events read ahead for trips.
TRIP_LOOKAHEAD_DAYS = 3
CONF_DISHWASHER_MINUTES = "dishwasher_minutes"
CONF_DISHWASHER_SOLAR = "dishwasher_solar_kwh"
CONF_FORECAST_OFFSET = "forecast_offset_c"
