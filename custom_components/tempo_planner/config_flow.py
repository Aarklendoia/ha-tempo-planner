"""Config and options flow."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import selector
import voluptuous as vol

from . import const
from .conso import prm_of
from .coordinator import entry_config, settings_from
from .planner import Settings

_SENSOR = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
_NUMBER = selector.EntitySelector(
    selector.EntitySelectorConfig(domain=["sensor", "number", "input_number"])
)
_ENERGY = selector.EntitySelector(
    selector.EntitySelectorConfig(domain="sensor", device_class="energy")
)
# Any statistic: an energy sensor, or one an integration imports (Enedis).
_STATISTIC = selector.StatisticSelector(selector.StatisticSelectorConfig())
_TOKEN = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))
_CALENDAR = selector.EntitySelector(selector.EntitySelectorConfig(domain="calendar"))
# Only a weather entity that gives a forecast by day.
_WEATHER = selector.EntitySelector(
    selector.EntitySelectorConfig(
        filter={
            "domain": "weather",
            "supported_features": ["weather.WeatherEntityFeature.FORECAST_DAILY"],
        }
    )
)
# Anything homeassistant.turn_on and turn_off drive.
_TOGGLE = selector.EntitySelector(selector.EntitySelectorConfig(domain=["switch", "input_boolean"]))
_SETTABLE = selector.EntitySelector(
    selector.EntitySelectorConfig(domain=["number", "input_number"])
)
_PLUG = selector.EntitySelector(selector.EntitySelectorConfig(domain=["binary_sensor", "sensor"]))

_ENTITY_SELECTORS = {
    const.CONF_TOMORROW_COLOR: _SENSOR,
    const.CONF_TODAY_COLOR: _SENSOR,
    const.CONF_TARIFF_PERIOD: _SENSOR,
    const.CONF_SOLAR_TOMORROW: _SENSOR,
    const.CONF_SOLAR_PEAK: _SENSOR,
    const.CONF_BATTERY_SOC: _SENSOR,
    const.CONF_BATTERY_CHARGE: _TOGGLE,
    const.CONF_BATTERY_POWER: _SETTABLE,
    const.CONF_CAR_SOC: _SENSOR,
    const.CONF_CAR_PLUGGED: _PLUG,
    const.CONF_CAR_CHARGING: _PLUG,
    const.CONF_TRIP_CALENDAR: _CALENDAR,
    const.CONF_CAR_TARGET: _NUMBER,
    const.CONF_WEATHER: _WEATHER,
    const.CONF_HOUSE_ENERGY: _ENERGY,
    const.CONF_CAR_ENERGY: _ENERGY,
    const.CONF_GRID_ENERGY: _ENERGY,
    **{conf: _NUMBER for conf in const.CONF_PRICES.values()},
    **{conf: _STATISTIC for conf in const.CONF_BILLED.values()},
    const.CONF_CONSO_TOKEN: _TOKEN,
    # No default: left empty, it follows the start of the off-peak hours.
    const.CONF_CAR_START: selector.TimeSelector(),
}


def config_errors(values: dict[str, Any]) -> dict[str, str]:
    """Settings that cannot work together.

    The car's meter is taken out of the house's: the same meter would leave
    nothing. The billed meters are one form, all of it: a missing meter would
    show as a difference. A Conso API token tells the meter it is for.
    """
    errors = {}
    car = values.get(const.CONF_CAR_ENERGY)
    if car and car == values.get(const.CONF_HOUSE_ENERGY):
        errors[const.CONF_CAR_ENERGY] = "same_meter"
    forms = [[const.CONF_BILLED[key] for key in keys] for keys in const.BILLED_FORMS]
    used = [[key for key in form if values.get(key)] for form in forms]
    if sum(1 for set_ in used if set_) > 1:
        errors[next(set_[0] for set_ in reversed(used) if set_)] = "billed_mixed"
    else:
        for form, set_ in zip(forms, used, strict=True):
            if set_ and len(set_) < len(form):
                errors[next(key for key in form if key not in set_)] = "billed_incomplete"
    # The power alone drives nothing: the grid charge is never switched on.
    if values.get(const.CONF_BATTERY_POWER) and not values.get(const.CONF_BATTERY_CHARGE):
        errors[const.CONF_BATTERY_CHARGE] = "battery_charge_missing"
    # A car's own program starting in the peak hours is no night charge.
    house = settings_from(values)
    if (
        house.car_starts_at_offpeak
        and house.car_start is not None
        and house.offpeak_end <= house.car_start < house.offpeak_start
    ):
        errors[const.CONF_CAR_START] = "car_start_peak"
    token = values.get(const.CONF_CONSO_TOKEN)
    if token and prm_of(token) is None:
        errors[const.CONF_CONSO_TOKEN] = "conso_token_invalid"
    return errors


def _num(lo: float, hi: float, step: float, unit: str) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=lo,
            max=hi,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def settings_fields() -> dict[str, tuple[Any, Any]]:
    """The house's settings: their default, as shown, and their selector."""
    d = Settings()
    return {
        const.CONF_OFFPEAK_START: (d.offpeak_start.isoformat(), selector.TimeSelector()),
        const.CONF_OFFPEAK_END: (d.offpeak_end.isoformat(), selector.TimeSelector()),
        const.CONF_MAX_POWER: (d.max_power_kw, _num(1, 36, 0.1, "kW")),
        const.CONF_PEAK_LOAD: (d.peak_load_kwh, _num(0, 100, 0.5, "kWh")),
        const.CONF_PEAK_LOAD_DAYS: (d.peak_load_days, _num(1, 60, 1, "d")),
        const.CONF_BATTERY_CAPACITY: (d.battery_capacity_kwh, _num(0, 100, 0.1, "kWh")),
        const.CONF_BATTERY_RESERVE: (d.battery_reserve_pct, _num(0, 100, 1, "%")),
        const.CONF_BATTERY_CHARGE_KW: (d.battery_charge_kw, _num(0.1, 22, 0.1, "kW")),
        const.CONF_INVERTER_KW: (d.inverter_kw, _num(0.5, 30, 0.1, "kW")),
        const.CONF_RESALE: (round(d.resale_eur_kwh * 100, 2), _num(0, 50, 0.1, "c€/kWh")),
        const.CONF_BATTERY_MIN_GAIN: (
            round(d.battery_min_gain_eur_kwh * 100, 2),
            _num(0, 50, 0.1, "c€/kWh"),
        ),
        const.CONF_CAR_CAPACITY: (d.car_capacity_kwh, _num(1, 200, 0.1, "kWh")),
        const.CONF_CAR_CHARGE_KW: (d.car_charge_kw, _num(1, 22, 0.1, "kW")),
        const.CONF_CAR_TARGET_PCT: (d.car_target_pct, _num(10, 100, 1, "%")),
        const.CONF_CAR_MIN: (d.car_min_kwh, _num(0, 50, 0.5, "kWh")),
        const.CONF_CAR_RESERVE: (d.car_reserve_pct, _num(0, 100, 1, "%")),
        const.CONF_CAR_DAILY: (d.car_daily_kwh, _num(0, 100, 0.5, "kWh")),
        const.CONF_TRIP_KEYWORD: (const.DEFAULT_TRIP_KEYWORD, selector.TextSelector()),
        const.CONF_CAR_STARTS_AT_OFFPEAK: (d.car_starts_at_offpeak, selector.BooleanSelector()),
        const.CONF_DISHWASHER_MINUTES: (
            d.dishwasher_duration.total_seconds() / 60,
            _num(10, 600, 5, "min"),
        ),
        const.CONF_DISHWASHER_SOLAR: (d.dishwasher_solar_kwh, _num(0, 100, 0.5, "kWh")),
        const.CONF_FORECAST_OFFSET: (d.forecast_offset_c, _num(-10, 10, 0.1, "°C")),
        const.CONF_RTE_CLIENT_ID: ("", selector.TextSelector()),
        const.CONF_RTE_CLIENT_SECRET: (
            "",
            selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        ),
    }


def config_schema() -> vol.Schema:
    """Everything the panel sets: the entities, then the house."""
    fields: dict[Any, Any] = {vol.Optional(key): sel for key, sel in _ENTITY_SELECTORS.items()}
    # Optional: the values sent are completed with the current ones first.
    fields |= {vol.Optional(key): sel for key, (_, sel) in settings_fields().items()}
    return vol.Schema(fields)


def config_values(config: dict[str, Any]) -> dict[str, Any]:
    """The setup's values, with the defaults of the settings left unset.

    Not the RTE secret: it is only ever written.
    """
    values = {key: default for key, (default, _) in settings_fields().items()}
    values |= {
        key: value
        for key, value in config.items()
        if key in _ENTITY_SELECTORS or key in values
        if value is not None and value != ""
    }
    values[const.CONF_RTE_CLIENT_SECRET] = ""
    return values


def keep_secret(values: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """The values to save: the RTE secret kept when none is typed, dropped with its client id."""
    if not values.get(const.CONF_RTE_CLIENT_ID):
        values.pop(const.CONF_RTE_CLIENT_SECRET, None)
    elif not values.get(const.CONF_RTE_CLIENT_SECRET) and (
        secret := config.get(const.CONF_RTE_CLIENT_SECRET)
    ):
        values[const.CONF_RTE_CLIENT_SECRET] = secret
    return values


_COLORS = (const.CONF_TOMORROW_COLOR, const.CONF_TODAY_COLOR)


def _colors_schema(values: dict[str, Any]) -> vol.Schema:
    """The Tempo colours: all the setup asks, the rest is set in the panel.

    Left empty, the colours are read from RTE.
    """
    return vol.Schema(
        {
            vol.Optional(key, description={"suggested_value": values.get(key)}): _SENSOR
            for key in _COLORS
        }
    )


class TempoPlannerConfigFlow(ConfigFlow, domain=const.DOMAIN):
    """Pick the Tempo colours; everything else is set in the panel."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(const.DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Tempo Planner", data=user_input)
        return self.async_show_form(step_id="user", data_schema=_colors_schema({}))

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The colours again, should the panel not open."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            options = {**entry_config(entry), **dict.fromkeys(_COLORS), **user_input}
            return self.async_update_reload_and_abort(entry, data={}, options=options)
        return self.async_show_form(
            step_id="reconfigure", data_schema=_colors_schema(entry_config(entry))
        )
