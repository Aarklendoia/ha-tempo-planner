"""Sensors exposing the plan."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_TODAY_COLOR, CONF_TOMORROW_COLOR, DOMAIN
from .coordinator import TempoPlannerConfigEntry, TempoPlannerCoordinator
from .entity import device_info
from .forecast import HORIZON
from .load_shedding import LoadShedder, signal_update
from .planner import Color, Plan, Slot
from .reasons import explain
from .review import BatteryOutcome
from .rte import DAYS_LEFT_KEYS, OWN_COLORS, RteCoordinator
from .shedding import PowerLevel


def _peak_review(plan: Plan, _: str) -> dict[str, Any]:
    review, summary = plan.review, plan.summary
    return {
        "day": review.day.isoformat() if review else None,
        "color": str(review.color) if review else None,
        "forecast": review.forecast_kwh if review else None,
        "error": review.error_kwh if review else None,
        "mean_abs_error": summary.mean_abs_error_kwh if summary else None,
        "days": summary.error_days if summary else 0,
    }


def _accuracy(plan: Plan, _: str) -> dict[str, Any]:
    accuracy = plan.color_accuracy
    if accuracy is None:
        return {}
    by_color = {
        str(color): {"days": days, "right": right}
        for color in (Color.BLUE, Color.WHITE, Color.RED)
        for days, right in [accuracy.by_color.get(color, (0, 0))]
    }
    return {
        "days": accuracy.days,
        "right": accuracy.right,
        **by_color,
        "only_blue": accuracy.only_blue,
        "misses": [
            {"day": day.isoformat(), "forecast": str(forecast), "color": str(color)}
            for day, forecast, color in accuracy.misses
        ],
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _car_review(plan: Plan, _: str) -> dict[str, Any]:
    review = plan.night_review
    car = review.car if review else None
    return {
        "day": review.day.isoformat() if review else None,
        "start": _iso(car.start) if car else None,
        "end": _iso(car.end) if car else None,
        "level_start": car.soc_start if car else None,
        "level_end": car.soc_end if car else None,
        "planned_start": _iso(review.car_planned_start) if review else None,
        "planned_end": _iso(review.car_planned_end) if review else None,
        "planned_energy": review.car_planned_kwh if review else None,
        "start_offset": review.car_start_offset_min if review else None,
    }


def _battery_review(plan: Plan, _: str) -> dict[str, Any]:
    review, summary = plan.night_review, plan.summary
    return {
        "day": review.day.isoformat() if review else None,
        "planned_charge": review.planned_charge if review else None,
        "level_start": review.soc_start if review else None,
        "level_max": review.soc_max if review else None,
        "level_end": review.soc_end if review else None,
        "agreement": summary.agreement_pct if summary else None,
        "nights": summary.nights if summary else 0,
    }


def _start(slot: Slot | None) -> datetime | None:
    return slot.start if slot else None


def _end(slot: Slot | None) -> datetime | None:
    return slot.end if slot else None


def _plan_attributes(plan: Plan, language: str) -> dict[str, Any]:
    return {
        "night_start": plan.night_start.isoformat(),
        "night_end": plan.night_end.isoformat(),
        "reasons": [str(r) for r in plan.reasons],
        "explanation": explain(plan.reasons, language),
    }


@dataclass(frozen=True, kw_only=True)
class PlanSensorDescription(SensorEntityDescription):
    value: Callable[[Plan], Any]
    attributes: Callable[[Plan, str], dict[str, Any]] | None = None


SENSORS: tuple[PlanSensorDescription, ...] = (
    PlanSensorDescription(
        key="tomorrow",
        translation_key="tomorrow",
        device_class=SensorDeviceClass.ENUM,
        options=[str(c) for c in Color],
        value=lambda p: str(p.tomorrow),
        attributes=_plan_attributes,
    ),
    PlanSensorDescription(
        key="peak_load",
        translation_key="peak_load",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda p: p.peak_load_kwh,
        attributes=lambda p, _: {
            "source": "setting" if p.peak_load_days is None else "history",
            "days": p.peak_load_days,
            "color": None if p.peak_load_days is None else str(p.peak_load_color or "all"),
        },
    ),
    PlanSensorDescription(
        key="battery_target",
        translation_key="battery_target",
        native_unit_of_measurement=PERCENTAGE,
        value=lambda p: p.battery_target_pct,
    ),
    PlanSensorDescription(
        key="battery_grid_energy",
        translation_key="battery_grid_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda p: p.battery_grid_kwh,
        attributes=lambda p, _: {
            "gain_per_kwh": p.battery_gain_eur_kwh,
            "offpeak_price": p.offpeak_price,
            "peak_price": p.peak_price,
        },
    ),
    PlanSensorDescription(
        key="battery_shortfall",
        translation_key="battery_shortfall",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda p: p.battery_shortfall_kwh,
        attributes=lambda p, _: {"cost": p.battery_shortfall_eur, "peak_price": p.peak_price},
    ),
    PlanSensorDescription(
        key="battery_charge_start",
        translation_key="battery_charge_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda p: _start(p.battery),
    ),
    PlanSensorDescription(
        key="battery_charge_end",
        translation_key="battery_charge_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda p: _end(p.battery),
    ),
    PlanSensorDescription(
        key="car_energy",
        translation_key="car_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda p: p.car_energy_kwh,
    ),
    PlanSensorDescription(
        key="car_charge_start",
        translation_key="car_charge_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda p: _start(p.car),
    ),
    PlanSensorDescription(
        key="car_charge_end",
        translation_key="car_charge_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda p: _end(p.car),
    ),
    PlanSensorDescription(
        key="dishwasher_start",
        translation_key="dishwasher_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda p: _start(p.dishwasher),
        attributes=lambda p, _: {"mode": p.dishwasher_mode},
    ),
    PlanSensorDescription(
        key="dishwasher_end",
        translation_key="dishwasher_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda p: _end(p.dishwasher),
    ),
    PlanSensorDescription(
        key="car_advised_target",
        translation_key="car_advised_target",
        native_unit_of_measurement=PERCENTAGE,
        value=lambda p: p.car_advised_target_pct,
        attributes=lambda p, language: {
            "advice": str(p.car_advice) if p.car_advice else None,
            "explanation": explain([p.car_advice], language)[0] if p.car_advice else None,
            "trip": p.trip_departure.isoformat() if p.trip_departure else None,
            "daily_energy": p.car_daily_kwh,
        },
    ),
    PlanSensorDescription(
        key="solar_car",
        translation_key="solar_car",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda p: p.solar.car_kwh if p.solar else None,
        attributes=lambda p, _: {
            "start": _iso(p.solar.start) if p.solar else None,
            "end": _iso(p.solar.end) if p.solar else None,
            "sold_energy": p.solar.sold_kwh if p.solar else None,
            "min_share": round(p.solar.min_share * 100) if p.solar else None,
        },
    ),
    PlanSensorDescription(
        key="last_day_peak_load",
        translation_key="last_day_peak_load",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda p: p.review.actual_kwh if p.review else None,
        attributes=_peak_review,
    ),
    PlanSensorDescription(
        key="last_night_battery",
        translation_key="last_night_battery",
        device_class=SensorDeviceClass.ENUM,
        options=[str(o) for o in BatteryOutcome],
        value=lambda p: (
            str(o) if p.night_review and (o := p.night_review.battery_outcome) else None
        ),
        attributes=_battery_review,
    ),
    PlanSensorDescription(
        key="last_night_car",
        translation_key="last_night_car",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda p: (
            p.night_review.car.grid_kwh if p.night_review and p.night_review.car else None
        ),
        attributes=_car_review,
    ),
    PlanSensorDescription(
        key="forecast_accuracy",
        translation_key="forecast_accuracy",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda p: p.color_accuracy.right_pct if p.color_accuracy else None,
        attributes=_accuracy,
    ),
    PlanSensorDescription(
        key="night_peak",
        translation_key="night_peak",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=1,
        value=lambda p: p.peak_kw,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TempoPlannerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PlanSensor(coordinator, d) for d in SENSORS)
    async_add_entities([NextRedDaySensor(coordinator)])
    async_add_entities(ProbableColorSensor(coordinator, days) for days in range(1, HORIZON + 1))
    async_add_entities(
        [
            ShedAppliancesSensor(coordinator.shedder),
            PowerHeadroomSensor(coordinator.shedder),
            PowerLevelSensor(coordinator.shedder),
        ]
    )
    if (rte := coordinator.rte) is not None:
        entry_id = entry.entry_id
        async_add_entities(
            [
                RteColorSensor(rte, entry_id, CONF_TODAY_COLOR, 0),
                RteColorSensor(rte, entry_id, CONF_TOMORROW_COLOR, 1),
                *(RteDaysLeftSensor(rte, entry_id, color) for color in DAYS_LEFT_KEYS),
            ]
        )


class PlanSensor(CoordinatorEntity[TempoPlannerCoordinator], SensorEntity):
    """One value of the plan."""

    _attr_has_entity_name = True
    entity_description: PlanSensorDescription

    def __init__(
        self, coordinator: TempoPlannerCoordinator, description: PlanSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Tempo Planner",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attributes is None:
            return None
        return self.entity_description.attributes(self.coordinator.data, self.hass.config.language)


class NextRedDaySensor(CoordinatorEntity[TempoPlannerCoordinator], SensorEntity):
    """The next red day known: from its Tempo colour, or two days ahead from RTE's PP signals."""

    _attr_has_entity_name = True
    _attr_translation_key = "next_red_day"
    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, coordinator: TempoPlannerCoordinator) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_next_red_day"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Tempo Planner",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> date | None:
        found = self.coordinator.next_red_day()
        return found[0] if found else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        found = self.coordinator.next_red_day()
        return {
            # "tempo": its colour is known; "pp": RTE signals a PP day.
            "source": found[1] if found else None,
            "pp_signals": self.coordinator.pp_signals(),
        }


class ProbableColorSensor(CoordinatorEntity[TempoPlannerCoordinator], SensorEntity):
    """The probable colour of a day ahead; tomorrow's, once RTE gave it.

    Recorded, it tells afterwards what was expected so many days ahead.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "probable_color"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [str(c) for c in Color]

    def __init__(self, coordinator: TempoPlannerCoordinator, days: int) -> None:
        super().__init__(coordinator)
        self._days = days
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_probable_color_d{days}"
        self._attr_translation_placeholders = {"days": str(days)}
        self._attr_device_info = device_info(entry_id)

    @property
    def native_value(self) -> str | None:
        found = self.coordinator.ahead(self._days)
        if found is None:
            return None
        _, probable = found
        return str(probable.color) if probable else str(Color.UNKNOWN)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        found = self.coordinator.ahead(self._days)
        day, probable = found if found else (None, None)
        return {
            "day": day.isoformat() if day else None,
            "source": probable.source if probable else None,
            "value": probable.value if probable else None,
            "white_threshold": probable.white if probable else None,
            "red_threshold": probable.red if probable else None,
        }


class ShedAppliancesSensor(SensorEntity):
    """How many appliances are shed now, and which."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "shed_appliances"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, shedder: LoadShedder) -> None:
        self._shedder = shedder
        self._attr_unique_id = f"{shedder.entry_id}_shed_appliances"
        self._attr_device_info = device_info(shedder.entry_id)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, signal_update(self._shedder.entry_id), self._updated
            )
        )

    @callback
    def _updated(self) -> None:
        self.async_write_ha_state()

    def _shed(self) -> list[dict[str, Any]]:
        return [a for a in self._shedder.as_list() if a["status"]["shed"]]

    @property
    def native_value(self) -> int:
        return len(self._shed())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "appliances": [
                {
                    "name": a["name"],
                    "appliance_entity": a["entity_id"],
                    "behaviour": a["behaviour"],
                    "reason": a["status"]["reason"],
                    "until": a["status"]["until"],
                }
                for a in self._shed()
            ]
        }


class _ShedderSensor(SensorEntity):
    """Follows the load shedder."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    key: str

    def __init__(self, shedder: LoadShedder) -> None:
        self._shedder = shedder
        self._attr_unique_id = f"{shedder.entry_id}_{self.key}"
        self._attr_device_info = device_info(shedder.entry_id)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, signal_update(self._shedder.entry_id), self.async_write_ha_state
            )
        )


class PowerHeadroomSensor(_ShedderSensor):
    """What is left before the soft limit (the hard one without it)."""

    key = "power_headroom"
    _attr_translation_key = "power_headroom"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT
    _attr_suggested_display_precision = 1

    @property
    def native_value(self) -> float | None:
        soft, hard = self._shedder.limits()
        limit = soft if soft is not None else hard
        power = self._shedder.power_kw
        if not self._shedder.power.enabled or power is None or limit is None:
            return None
        return round(limit - max(power, 0.0), 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        soft, hard = self._shedder.limits()
        power = self._shedder.power_kw
        return {
            "power": power,
            "soft_limit": soft,
            "hard_limit": hard,
            "hard_headroom": round(hard - max(power, 0.0), 2)
            if hard is not None and power is not None
            else None,
        }


class PowerLevelSensor(_ShedderSensor):
    """How hard the house sheds by power: none, soft or hard."""

    key = "power_level"
    _attr_translation_key = "power_level"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [str(level) for level in PowerLevel]

    @property
    def native_value(self) -> str | None:
        if not self._shedder.power.enabled:
            return None
        return str(self._shedder.level)


class _RteSensor(CoordinatorEntity[RteCoordinator], SensorEntity):
    """What RTE gave; it stays when RTE does not answer."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RteCoordinator, entry_id: str, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = device_info(entry_id)

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None


class RteColorSensor(_RteSensor):
    """The colour of the Tempo day in progress, or of the next one."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [str(c) for c in Color if c is not Color.UNKNOWN]

    def __init__(
        self, coordinator: RteCoordinator, entry_id: str, setting: str, offset: int
    ) -> None:
        key, translation_key = OWN_COLORS[setting]
        super().__init__(coordinator, entry_id, key)
        self._attr_translation_key = translation_key
        self._offset = timedelta(days=offset)

    def _day(self) -> date:
        return self.coordinator.today() + self._offset

    @property
    def native_value(self) -> str | None:
        color = self.coordinator.data.color(self._day())
        return None if color is Color.UNKNOWN else str(color)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # The Tempo day the colour is for, as Jour Tempo gives it (colors.py).
        return {"date": self._day().isoformat()}


class RteDaysLeftSensor(_RteSensor):
    """Red or white days left in the Tempo year, counted from RTE's colours."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: RteCoordinator, entry_id: str, color: Color) -> None:
        super().__init__(coordinator, entry_id, DAYS_LEFT_KEYS[color])
        self._attr_translation_key = f"{color}_days_left"
        self._color = color

    @property
    def native_value(self) -> int:
        return self.coordinator.data.days_left(self.coordinator.today())[self._color]
