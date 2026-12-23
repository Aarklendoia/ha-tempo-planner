"""Tempo Planner: plan the night's loads for the EDF Tempo tariff."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import issues, panel, websocket
from .announcer import Announcer
from .battery_charge import BatteryCharge
from .conso import REFUSED, ConsoReader
from .const import (
    CONF_BATTERY_CHARGE,
    CONF_BATTERY_POWER,
    CONF_CONSO_TOKEN,
    CONF_RTE_CLIENT_ID,
    CONF_RTE_CLIENT_SECRET,
    CONF_TOMORROW_COLOR,
    DOMAIN,
    STORES,
    store_key,
)
from .coordinator import (
    TempoPlannerConfigEntry,
    TempoPlannerCoordinator,
    entry_config,
    settings_from,
)
from .dishwasher import DishwasherStart
from .energy_history import async_day_summary
from .heating import Heating
from .load_shedding import LoadShedder, signal_update
from .planner import Color
from .pp import PpCoordinator
from .rte import RteCoordinator, own_color_entities, remove_own_sensors
from .rte_forecast import RteForecastCoordinator
from .setup_wizard import SetupWizard

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    websocket.async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: TempoPlannerConfigEntry) -> bool:
    config = entry_config(entry)
    rte: RteCoordinator | None = None
    if not config.get(CONF_TOMORROW_COLOR):
        # No colour entity chosen: the colours are read from RTE.
        rte = RteCoordinator(hass, entry, settings_from(config))
        await rte.async_load()
        await rte.async_config_entry_first_refresh()
        rte.async_start()
        config = {**config, **own_color_entities(hass, entry)}
    else:
        remove_own_sensors(hass, entry)
        # Read from an entity now: an RTE outage no longer tells.
        issues.resolve(hass, issues.RTE_COLORS)
    # RTE's PP signals: a red day known two days ahead. Set up without them
    # when RTE does not answer.
    pp = PpCoordinator(hass, entry)
    await pp.async_refresh()
    coordinator = TempoPlannerCoordinator(hass, entry, config, rte, pp)
    await coordinator.async_config_entry_first_refresh()
    coordinator.async_start_tracking()
    coordinator.shedder = LoadShedder(
        hass, entry.entry_id, coordinator.settings, config, coordinator.pp_color
    )
    await coordinator.shedder.async_load()
    coordinator.announcer = Announcer(
        hass,
        entry.entry_id,
        coordinator.settings,
        config,
        coordinator.shedder,
        lambda: coordinator.data,
        coordinator.pp_color,
        lambda day: async_day_summary(hass, coordinator, day),
    )
    await coordinator.announcer.async_load()
    coordinator.dishwasher = DishwasherStart(
        hass, entry.entry_id, coordinator.settings, lambda: coordinator.data
    )
    await coordinator.dishwasher.async_load()
    coordinator.heating = Heating(
        hass,
        entry.entry_id,
        coordinator.settings,
        coordinator.shedder,
        coordinator.forecast_temperature,
        lambda: coordinator.announcer.settings.notify_targets,
    )
    await coordinator.heating.async_load()
    coordinator.setup = SetupWizard(hass, entry.entry_id)
    await coordinator.setup.async_load()
    coordinator.battery_charge = BatteryCharge(
        hass,
        coordinator.settings,
        config.get(CONF_BATTERY_CHARGE),
        config.get(CONF_BATTERY_POWER),
        lambda: coordinator.data,
    )
    if token := config.get(CONF_CONSO_TOKEN):
        # The Linky's index from Enedis, once a day.
        coordinator.conso = ConsoReader(
            hass, entry, token, coordinator.color_of, coordinator.settings
        )
        await coordinator.conso.async_load()
    else:
        issues.resolve(hass, REFUSED)
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.async_flush)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # After the platforms: the appliances' entities follow from the start.
    await coordinator.shedder.async_start()
    entry.async_on_unload(coordinator.shedder.async_stop)
    await coordinator.announcer.async_start()
    entry.async_on_unload(coordinator.announcer.async_stop)

    def _new_signals() -> None:
        # The plan and the panel follow; a new red day is notified.
        hass.async_create_task(coordinator.async_request_refresh())
        hass.async_create_task(coordinator.announcer.async_announce_pp())

    entry.async_on_unload(pp.async_add_listener(_new_signals))
    if config.get(CONF_RTE_CLIENT_ID) and config.get(CONF_RTE_CLIENT_SECRET):
        # RTE's forecasts of the net consumption: in the background, the
        # probable colours follow when they come.
        forecast = RteForecastCoordinator(
            hass, entry, config[CONF_RTE_CLIENT_ID], config[CONF_RTE_CLIENT_SECRET]
        )
        coordinator.rte_forecast = forecast
        entry.async_on_unload(
            forecast.async_add_listener(
                lambda: hass.async_create_task(coordinator.async_request_refresh())
            )
        )
        entry.async_create_background_task(
            hass, forecast.async_refresh(), f"{DOMAIN} RTE forecasts"
        )
    else:
        issues.resolve(hass, issues.RTE_FORECAST)
    await coordinator.dishwasher.async_start()
    entry.async_on_unload(coordinator.dishwasher.async_stop)
    # The house learnt each night; the heating preheated before a shed day.
    await coordinator.heating.async_start()
    entry.async_on_unload(coordinator.heating.async_stop)
    # The battery's grid charge, driven when an entity is set for it.
    coordinator.battery_charge.async_start()
    entry.async_on_unload(coordinator.battery_charge.async_stop)
    entry.async_on_unload(
        coordinator.async_add_listener(coordinator.battery_charge.async_plan_changed)
    )
    if coordinator.conso is not None:
        coordinator.conso.async_start()
    # An entity or a service of the settings gone: said in Repairs.
    issues.SettingsCheck(
        hass,
        entry,
        lambda: issues.references(
            config, coordinator.shedder, coordinator.dishwasher, coordinator.announcer
        ),
        signal_update(entry.entry_id),
    ).async_start()
    # Tomorrow's colour still unknown in the off-peak hours: the night is planned blind.
    tomorrow = issues.TomorrowColorCheck(
        hass,
        entry,
        coordinator.settings,
        lambda: coordinator.data.tomorrow if coordinator.data else Color.UNKNOWN,
        "RTE" if rte is not None else config[CONF_TOMORROW_COLOR],
    )
    tomorrow.async_start()
    entry.async_on_unload(coordinator.async_add_listener(tomorrow.async_check))
    # The panel follows the plan; after a reload too, its snapshot then comes from here.
    entry.async_on_unload(
        coordinator.async_add_listener(
            lambda: async_dispatcher_send(hass, signal_update(entry.entry_id))
        )
    )
    integration = await async_get_integration(hass, DOMAIN)
    await panel.async_register_panel(hass, str(integration.version))
    async_dispatcher_send(hass, signal_update(entry.entry_id))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TempoPlannerConfigEntry) -> bool:
    if entry.disabled_by is not None:
        # Disabled: nothing takes the appliances and the battery over until it
        # is enabled again, so they are handed back. A restart or a reload
        # leaves them as they are, for the next start.
        coordinator = entry.runtime_data
        await coordinator.shedder.async_stop(release=True)
        await coordinator.battery_charge.async_release()
    # The panel stays: a reload must not close it under the user.
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: TempoPlannerConfigEntry) -> None:
    # Unloaded already, as for a reload: what is still shed or charging is
    # handed back from the stored state.
    config = entry_config(entry)
    settings = settings_from(config)
    shedder = LoadShedder(hass, entry.entry_id, settings, config)
    await shedder.async_load()
    await shedder.async_release_all()
    await shedder.async_remove_store()
    await BatteryCharge(
        hass,
        settings,
        config.get(CONF_BATTERY_CHARGE),
        config.get(CONF_BATTERY_POWER),
        lambda: None,
    ).async_release()
    # Nothing of the entry is kept: unloaded, nothing of it writes any more.
    for part in STORES:
        # The version matters not to a removal.
        await Store(hass, 1, store_key(entry.entry_id, part)).async_remove()
    panel.async_remove_panel(hass)
    issues.resolve_all(hass)
