"""Config and options flow."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import selector
import voluptuous as vol

from . import const
from .coordinator import entry_config
from .planner import Settings

_SENSOR = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
_NUMBER = selector.EntitySelector(
    selector.EntitySelectorConfig(domain=["sensor", "number", "input_number"])
)
_ENERGY = selector.EntitySelector(
    selector.EntitySelectorConfig(domain="sensor", device_class="energy")
)
_CALENDAR = selector.EntitySelector(selector.EntitySelectorConfig(domain="calendar"))
_PLUG = selector.EntitySelector(selector.EntitySelectorConfig(domain=["binary_sensor", "sensor"]))

_ENTITY_SELECTORS = {
    const.CONF_TOMORROW_COLOR: _SENSOR,
    const.CONF_TODAY_COLOR: _SENSOR,
    const.CONF_SOLAR_TOMORROW: _SENSOR,
    const.CONF_SOLAR_PEAK: _SENSOR,
    const.CONF_BATTERY_SOC: _SENSOR,
    const.CONF_CAR_SOC: _SENSOR,
    const.CONF_CAR_PLUGGED: _PLUG,
    const.CONF_CAR_CHARGING: _PLUG,
    const.CONF_TRIP_CALENDAR: _CALENDAR,
    const.CONF_CAR_TARGET: _NUMBER,
    const.CONF_HOUSE_ENERGY: _ENERGY,
    const.CONF_CAR_ENERGY: _ENERGY,
    **{conf: _NUMBER for conf in const.CONF_PRICES.values()},
}


def config_errors(values: dict[str, Any]) -> dict[str, str]:
    """The car's meter is taken out of the house's: the same meter would leave nothing."""
    car = values.get(const.CONF_CAR_ENERGY)
    if car and car == values.get(const.CONF_HOUSE_ENERGY):
        return {const.CONF_CAR_ENERGY: "same_meter"}
    return {}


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
    }


def config_schema() -> vol.Schema:
    """Everything the panel sets: the entities, then the house."""
    fields: dict[Any, Any] = {
        (vol.Required if key == const.CONF_TOMORROW_COLOR else vol.Optional)(key): sel
        for key, sel in _ENTITY_SELECTORS.items()
    }
    # Optional: the values sent are completed with the current ones first.
    fields |= {vol.Optional(key): sel for key, (_, sel) in settings_fields().items()}
    return vol.Schema(fields)


def config_values(config: dict[str, Any]) -> dict[str, Any]:
    """The setup's values, with the defaults of the settings left unset."""
    values = {key: default for key, (default, _) in settings_fields().items()}
    values |= {
        key: value
        for key, value in config.items()
        if key in _ENTITY_SELECTORS or key in values
        if value is not None and value != ""
    }
    return values


_COLORS = {const.CONF_TOMORROW_COLOR: True, const.CONF_TODAY_COLOR: False}


def _colors_schema(values: dict[str, Any]) -> vol.Schema:
    """The Tempo colours: all the setup asks, the rest is set in the panel."""
    return vol.Schema(
        {
            (
                vol.Required(key, default=values.get(key, vol.UNDEFINED))
                if required
                else vol.Optional(key, description={"suggested_value": values.get(key)})
            ): _SENSOR
            for key, required in _COLORS.items()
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
            options = {**entry_config(entry), const.CONF_TODAY_COLOR: None, **user_input}
            return self.async_update_reload_and_abort(entry, data={}, options=options)
        return self.async_show_form(
            step_id="reconfigure", data_schema=_colors_schema(entry_config(entry))
        )
