"""WebSocket commands to read and change the sheddable appliances."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
import voluptuous as vol

from . import const
from .announcements import AnnouncementSettings, Channel
from .config_flow import config_errors, config_schema, config_values, keep_secret
from .coordinator import TempoPlannerCoordinator, entry_config
from .dishwasher import DishwasherSettings
from .energy_history import async_device_families, async_devices, async_energy_history
from .heating import HeatingSettings
from .load_shedding import LoadShedder, signal_update
from .planner import Color, Plan
from .power_history import async_power_history
from .setup_wizard import async_suggestions, configured
from .shedding import Appliance, Behaviour, Hours, problems
from .suggestions import Suggestion
from .usages import Family, to_keep

_APPLIANCE = vol.Schema(
    {
        vol.Optional("id"): cv.string,
        vol.Required("name"): vol.All(cv.string, vol.Length(min=1)),
        vol.Required("entity_id"): cv.entity_id,
        vol.Optional("behaviour", default=str(Behaviour.OFF)): vol.In([str(b) for b in Behaviour]),
        vol.Optional("reduced_option"): vol.Any(None, cv.string),
        vol.Optional("running_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("running_above", default=50.0): vol.Coerce(float),
        vol.Optional("running_states", default=["on"]): [cv.string],
        vol.Optional("colors", default=[str(Color.RED)]): [
            vol.In([str(Color.BLUE), str(Color.WHITE), str(Color.RED)])
        ],
        vol.Optional("hours", default=str(Hours.PEAK)): vol.In([str(h) for h in Hours]),
        vol.Optional("notify"): vol.Any(None, cv.string),
        vol.Optional("priority", default=0): vol.Coerce(int),
        vol.Optional("power_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("power_kw"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0))),
        vol.Optional("backup_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("enabled", default=True): cv.boolean,
        vol.Optional("schedule_blue"): vol.Any(None, cv.entity_id),
        vol.Optional("schedule_white"): vol.Any(None, cv.entity_id),
        vol.Optional("schedule_red"): vol.Any(None, cv.entity_id),
        vol.Optional("normal_option"): vol.Any(None, cv.string),
        vol.Optional("hard_only", default=False): cv.boolean,
        vol.Optional("keep_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("keep_at"): vol.Any(None, vol.Coerce(float)),
        vol.Optional("early_return", default=False): cv.boolean,
        vol.Optional("early_kw"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0))),
    }
)


_KW = vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0, max=100)))
_DELAY = vol.All(vol.Coerce(int), vol.Range(min=0, max=3600))

_POWER = vol.Schema(
    {
        vol.Optional("enabled", default=False): cv.boolean,
        vol.Optional("power_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("house_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("chart_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("soft_limit_kw"): _KW,
        vol.Optional("hard_limit_kw"): _KW,
        vol.Optional("soft_limits", default={}): {
            vol.In([f"{c}_{p}" for c in ("blue", "white", "red") for p in ("peak", "offpeak")]): _KW
        },
        vol.Optional("restore_margin_kw", default=0.5): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=20)
        ),
        vol.Optional("soft_delay_s", default=120): _DELAY,
        vol.Optional("hard_delay_s", default=5): _DELAY,
        vol.Optional("restore_delay_s", default=300): _DELAY,
        vol.Optional("early_enabled", default=False): cv.boolean,
        vol.Optional("early_act", default=False): cv.boolean,
        vol.Optional("early_from", default="17:00"): vol.All(
            cv.time, lambda t: t.strftime("%H:%M")
        ),
        vol.Optional("early_margin_kwh", default=1.0): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=50)
        ),
        vol.Optional("early_grid_kw", default=0.5): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=100)
        ),
        vol.Optional("early_grid_delay_s", default=300): _DELAY,
        vol.Optional("early_confirm_s", default=600): _DELAY,
    }
)


_CELSIUS = vol.All(vol.Coerce(float), vol.Range(min=5, max=30))

_HEATING = vol.Schema(
    {
        vol.Optional("enabled", default=False): cv.boolean,
        vol.Optional("indoor_entities", default=[]): [
            vol.All(cv.entity_id, cv.entity_domain("sensor"))
        ],
        vol.Optional("outdoor_entity"): vol.Any(
            None, vol.All(cv.entity_id, cv.entity_domain("sensor"))
        ),
        vol.Optional("appliance_id"): vol.Any(None, cv.string),
        vol.Optional("floor_c", default=19.0): _CELSIUS,
        vol.Optional("preheat_enabled", default=False): cv.boolean,
        vol.Optional("preheat_act", default=False): cv.boolean,
        vol.Optional("preheat_entities", default=[]): [
            vol.All(cv.entity_id, cv.entity_domain("climate"))
        ],
        vol.Optional("preheat_max_c", default=22.0): _CELSIUS,
        vol.Optional("preheat_not_before"): vol.Any(
            None, vol.All(cv.time, lambda t: t.strftime("%H:%M"))
        ),
    }
)


# The test of the end-of-day notification, besides the announcement channels.
SUMMARY = "summary"

_COLOR_LIST = [vol.In([str(Color.BLUE), str(Color.WHITE), str(Color.RED)])]

_ANNOUNCEMENTS = vol.Schema(
    {
        vol.Optional("notify_enabled", default=False): cv.boolean,
        vol.Optional("notify_colors", default=[str(Color.WHITE), str(Color.RED)]): _COLOR_LIST,
        vol.Optional("notify_targets", default=[]): [cv.string],
        vol.Optional("voice_enabled", default=False): cv.boolean,
        vol.Optional("voice_colors", default=[str(Color.WHITE), str(Color.RED)]): _COLOR_LIST,
        vol.Optional("voice_time", default="19:00:00"): vol.All(cv.time, vol.Coerce(str)),
        vol.Optional("tts_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("media_players", default=[]): [cv.entity_id],
        vol.Optional("voice_only_home", default=True): cv.boolean,
        vol.Optional("voice_volume"): vol.Any(
            None, vol.All(vol.Coerce(float), vol.Range(min=0, max=100))
        ),
        vol.Optional("summary_enabled", default=False): cv.boolean,
        vol.Optional("summary_colors", default=[str(Color.WHITE), str(Color.RED)]): _COLOR_LIST,
        vol.Optional("car_reminder_pct", default=80): vol.Any(
            None, vol.All(vol.Coerce(float), vol.Range(min=0, max=100))
        ),
    }
)


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_list)
    websocket_api.async_register_command(hass, ws_save)
    websocket_api.async_register_command(hass, ws_delete)
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_power_save)
    websocket_api.async_register_command(hass, ws_power_history)
    websocket_api.async_register_command(hass, ws_energy_history)
    websocket_api.async_register_command(hass, ws_announcements_save)
    websocket_api.async_register_command(hass, ws_announcements_test)
    websocket_api.async_register_command(hass, ws_dishwasher_save)
    websocket_api.async_register_command(hass, ws_heating_save)
    websocket_api.async_register_command(hass, ws_heating_suggestion)
    websocket_api.async_register_command(hass, ws_settings_get)
    websocket_api.async_register_command(hass, ws_settings_save)
    websocket_api.async_register_command(hass, ws_families_get)
    websocket_api.async_register_command(hass, ws_families_save)
    websocket_api.async_register_command(hass, ws_setup_get)
    websocket_api.async_register_command(hass, ws_setup_finish)


def _coordinator(hass: HomeAssistant) -> TempoPlannerCoordinator | None:
    for entry in hass.config_entries.async_loaded_entries(const.DOMAIN):
        return entry.runtime_data
    return None


def _shedder(hass: HomeAssistant) -> LoadShedder | None:
    coordinator = _coordinator(hass)
    return coordinator.shedder if coordinator else None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def reliability(plan: Plan | None) -> dict[str, Any]:
    """The reviews at a glance, for the panel: each part only when it applies."""
    if plan is None:
        return {}
    found: dict[str, Any] = {}
    if (accuracy := plan.color_accuracy) is not None and (accuracy.days or accuracy.only_blue):
        found["colors"] = {
            "right_pct": accuracy.right_pct,
            "days": accuracy.days,
            "right": accuracy.right,
            "minimum": accuracy.minimum,
            "only_blue": accuracy.only_blue,
            "by_color": {
                str(color): {"days": days, "right": right}
                for color, (days, right) in accuracy.by_color.items()
            },
            "misses": [
                {"day": day.isoformat(), "forecast": str(forecast), "color": str(color)}
                for day, forecast, color in accuracy.misses
            ],
        }
    review, night, summary = plan.review, plan.night_review, plan.summary
    if review is not None and review.actual_kwh is not None:
        found["peak"] = {
            "day": review.day.isoformat(),
            "color": str(review.color),
            "forecast": review.forecast_kwh,
            "actual": review.actual_kwh,
            "error": review.error_kwh,
            "mean_abs_error": summary.mean_abs_error_kwh if summary else None,
            "days": summary.error_days if summary else 0,
        }
    if night is not None and (outcome := night.battery_outcome) is not None:
        found["battery"] = {
            "day": night.day.isoformat(),
            "outcome": str(outcome),
            "agreement": summary.agreement_pct if summary else None,
            "nights": summary.nights if summary else 0,
        }
    if night is not None and night.car is not None:
        found["car"] = {
            "day": night.day.isoformat(),
            "kwh": night.car.grid_kwh,
            "planned_kwh": night.car_planned_kwh,
            "start": _iso(night.car.start),
            "planned_start": _iso(night.car_planned_start),
            "start_offset": night.car_start_offset_min,
        }
    return found


def snapshot(coordinator: TempoPlannerCoordinator, admin: bool = True) -> dict[str, Any]:
    """Where the house stands, for the panel; without the settings only an admin edits."""
    settings = coordinator.settings
    clock = dt_util.now().time()
    plan = coordinator.data
    soft, hard = coordinator.shedder.limits()
    return {
        "today": str(coordinator.shedder.color()),
        "tomorrow": str(plan.tomorrow) if plan else None,
        # Red when RTE signals the day after tomorrow as a PP day.
        "day_after": str(plan.day_after) if plan else None,
        # RTE's PP signals, by ISO day: a PP day is red, any other one not.
        "pp": coordinator.pp_signals(),
        # The probable colour of the days to come, from the weather forecast.
        "probable": coordinator.probable(),
        "probable_sources": coordinator.probable_sources(),
        # What was forecast for each day, one entry per change, for the calendar.
        "probable_history": coordinator.probable_history(),
        # The past days' colours, for the calendar.
        "colors": coordinator.colors(),
        "offpeak": not (settings.offpeak_end <= clock < settings.offpeak_start),
        "offpeak_start": settings.offpeak_start.strftime("%H:%M"),
        "offpeak_end": settings.offpeak_end.strftime("%H:%M"),
        "today_color_entity": coordinator.config.get(const.CONF_TODAY_COLOR)
        or coordinator.config.get(const.CONF_TARIFF_PERIOD),
        "appliances": coordinator.shedder.as_list(),
        "power": {
            **coordinator.shedder.power.to_dict(),
            "power_kw": coordinator.shedder.power_kw,
            "level": str(coordinator.shedder.level),
            "soft_limit_now": soft,
            "hard_limit_now": hard,
            "early": coordinator.shedder.early,
        },
        **({"announcements": coordinator.announcer.settings.to_dict()} if admin else {}),
        "house": coordinator.house(),
        "dishwasher": coordinator.dishwasher.to_dict(),
        # What the house taught, and tonight's preheat.
        "heating": coordinator.heating.to_dict(),
        # How the plan did: the colours forecast, the peak hours, the last night.
        "reliability": reliability(plan),
        # The wizard opens by itself on a house left to set up.
        **({"setup_pending": setup_pending(coordinator)} if admin else {}),
    }


def setup_pending(coordinator: TempoPlannerCoordinator) -> bool:
    return coordinator.setup.pending(
        lambda: configured(
            entry_config(coordinator.config_entry),
            len(coordinator.shedder.appliances),
            coordinator.shedder.power.power_entity,
        )
    )


def _not_loaded(connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    connection.send_error(msg["id"], "not_loaded", "Tempo Planner is not loaded")


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): "tempo_planner/appliances/list"})
@callback
def ws_list(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (shedder := _shedder(hass)) is None:
        _not_loaded(connection, msg)
        return
    connection.send_result(msg["id"], {"appliances": shedder.as_list()})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): "tempo_planner/appliances/save", vol.Required("appliance"): dict}
)
@websocket_api.async_response
async def ws_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (shedder := _shedder(hass)) is None:
        _not_loaded(connection, msg)
        return
    try:
        data = _APPLIANCE(msg["appliance"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    if data.get("id") and data["id"] not in shedder.appliances:
        connection.send_error(msg["id"], "not_found", f"No appliance {data['id']}")
        return
    if found := problems(Appliance.from_dict({**data, "id": data.get("id") or "new"})):
        connection.send_error(msg["id"], "invalid_appliance", ", ".join(found))
        return
    appliance = await shedder.async_save_appliance(data)
    connection.send_result(msg["id"], {"appliance": appliance.to_dict()})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): "tempo_planner/appliances/delete",
        vol.Required("appliance_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_delete(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (shedder := _shedder(hass)) is None:
        _not_loaded(connection, msg)
        return
    try:
        await shedder.async_delete_appliance(msg["appliance_id"])
    except KeyError:
        connection.send_error(msg["id"], "not_found", f"No appliance {msg['appliance_id']}")
        return
    connection.send_result(msg["id"])


# Read-only: every user, for the panel's read-only view.
@websocket_api.websocket_command({vol.Required("type"): "tempo_planner/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The snapshot now, then again whenever the plan or the shedding changes.

    The integration may reload meanwhile (its settings saved): each snapshot
    comes from the coordinator loaded then.
    """
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return

    @callback
    def _send() -> None:
        if (current := _coordinator(hass)) is not None:
            connection.send_message(
                websocket_api.event_message(
                    msg["id"], snapshot(current, admin=connection.user.is_admin)
                )
            )

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, signal_update(coordinator.config_entry.entry_id), _send
    )
    connection.send_result(msg["id"])
    _send()


def _serialize(schema: vol.Schema) -> list[dict[str, Any]]:
    """A schema as forms read it, the way Home Assistant serializes its flows."""
    try:
        # Home Assistant 2026.10 and later validate with probatio.
        import probatio

        return probatio.to_field_list(schema, custom_serializer=cv.custom_serializer)
    except ImportError:
        import voluptuous_serialize

        return voluptuous_serialize.convert(schema, custom_serializer=cv.custom_serializer)


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): "tempo_planner/settings/get"})
@callback
def ws_settings_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The entities and the house's settings: their form, and their values."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    connection.send_result(
        msg["id"],
        {
            "schema": _serialize(config_schema()),
            "values": config_values(entry_config(coordinator.config_entry)),
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): "tempo_planner/settings/save", vol.Required("settings"): dict}
)
@websocket_api.async_response
async def ws_settings_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Some settings changed: the others kept, the integration reloaded."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    entry = coordinator.config_entry
    values = keep_secret(
        {
            key: value
            for key, value in {**config_values(entry_config(entry)), **msg["settings"]}.items()
            if value is not None and value != ""
        },
        entry_config(entry),
    )
    try:
        values = config_schema()(values)
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    if errors := config_errors(values):
        connection.send_error(msg["id"], "invalid_settings", ", ".join(errors.values()))
        return
    # Saved apart, with the devices.
    if families := entry_config(entry).get(const.CONF_FAMILIES):
        values[const.CONF_FAMILIES] = families
    # All in the options: an entity cleared there must not come back from the data.
    hass.config_entries.async_update_entry(entry, data={}, options=values)
    await hass.config_entries.async_reload(entry.entry_id)
    connection.send_result(msg["id"], {"values": config_values(entry_config(entry))})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): "tempo_planner/power/save", vol.Required("power"): dict}
)
@websocket_api.async_response
async def ws_power_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (shedder := _shedder(hass)) is None:
        _not_loaded(connection, msg)
        return
    try:
        data = _POWER(msg["power"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    soft, hard = data.get("soft_limit_kw"), data.get("hard_limit_kw")
    if soft is not None and hard is not None and soft >= hard:
        connection.send_error(msg["id"], "invalid_limits", "Soft limit not under the hard limit")
        return
    if data["enabled"] and not data.get("power_entity"):
        connection.send_error(msg["id"], "no_power_entity", "A power sensor is needed")
        return
    settings = await shedder.async_save_power(data)
    connection.send_result(msg["id"], {"power": settings.to_dict()})


# Read-only: every user, for the panel's read-only view.
@websocket_api.websocket_command(
    {
        vol.Required("type"): "tempo_planner/power/history",
        vol.Optional("hours", default=24): vol.All(vol.Coerce(int), vol.Range(min=1, max=48)),
    }
)
@websocket_api.async_response
async def ws_power_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    connection.send_result(msg["id"], await async_power_history(hass, coordinator, msg["hours"]))


# Read-only: every user, for the panel's read-only view.
@websocket_api.websocket_command(
    {
        vol.Required("type"): "tempo_planner/energy/history",
        vol.Optional("first"): cv.date,
        vol.Optional("last"): cv.date,
        vol.Optional("hourly", default=False): cv.boolean,
        vol.Optional("devices", default=False): cv.boolean,
        vol.Optional("calendar", default=False): cv.boolean,
    }
)
@websocket_api.async_response
async def ws_energy_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The prices, and the energy of each Tempo day of a period (the Tempo year so far)."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    first, last = msg.get("first"), msg.get("last")
    if first and last and first > last:
        connection.send_error(msg["id"], "invalid_period", "The first day is after the last")
        return
    connection.send_result(
        msg["id"],
        await async_energy_history(
            hass, coordinator, first, last, msg["hourly"], msg["devices"], msg["calendar"]
        ),
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): "tempo_planner/announcements/save", vol.Required("announcements"): dict}
)
@websocket_api.async_response
async def ws_announcements_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    try:
        data = _ANNOUNCEMENTS(msg["announcements"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    if found := AnnouncementSettings.from_dict(data).problems():
        connection.send_error(msg["id"], "invalid_announcements", ", ".join(found))
        return
    settings = await coordinator.announcer.async_save(data)
    connection.send_result(msg["id"], {"announcements": settings.to_dict()})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): "tempo_planner/announcements/test",
        # "summary": the end-of-day notification, for the day so far.
        vol.Required("channel"): vol.In([*(str(c) for c in Channel), SUMMARY]),
    }
)
@websocket_api.async_response
async def ws_announcements_test(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Announce tomorrow now on a channel, to hear or read what it says."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    if msg["channel"] == SUMMARY:
        await coordinator.announcer.async_test_summary()
    else:
        await coordinator.announcer.async_test(Channel(msg["channel"]))
    connection.send_result(msg["id"])


_DISHWASHER = vol.Schema(
    {
        vol.Optional("enabled", default=False): cv.boolean,
        vol.Optional("trigger_entity"): vol.Any(None, cv.entity_id),
        vol.Optional("delay_entity"): vol.Any(
            None, vol.All(cv.entity_id, cv.entity_domain(["number", "input_number"]))
        ),
    }
)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): "tempo_planner/dishwasher/save", vol.Required("dishwasher"): dict}
)
@websocket_api.async_response
async def ws_dishwasher_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The dishwasher's delayed start: when it is prepared, set to the planned time."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    try:
        data = _DISHWASHER(msg["dishwasher"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    if found := DishwasherSettings.from_dict(data).problems():
        connection.send_error(msg["id"], "invalid_dishwasher", ", ".join(found))
        return
    settings = await coordinator.dishwasher.async_save(data)
    connection.send_result(msg["id"], {"dishwasher": settings.to_dict()})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): "tempo_planner/heating/save", vol.Required("heating"): dict}
)
@websocket_api.async_response
async def ws_heating_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """What the house is learnt from, and the preheat before a shed day."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    try:
        data = _HEATING(msg["heating"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    found = HeatingSettings.from_dict(data).problems()
    if (appliance := data.get("appliance_id")) and appliance not in coordinator.shedder.appliances:
        found.append("unknown_appliance")
    if found:
        connection.send_error(msg["id"], "invalid_heating", ", ".join(found))
        return
    settings = await coordinator.heating.async_save(data)
    connection.send_result(msg["id"], {"heating": settings.to_dict()})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): "tempo_planner/heating/suggestion",
        vol.Required("suggestion"): vol.In([str(s) for s in Suggestion]),
        vol.Required("accept"): cv.boolean,
    }
)
@websocket_api.async_response
async def ws_heating_suggestion(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Drive what was only observed, as proposed, or never propose it again."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    drives = await coordinator.heating.async_answer(Suggestion(msg["suggestion"]), msg["accept"])
    connection.send_result(msg["id"], {"drives": drives})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): "tempo_planner/families/get"})
@websocket_api.async_response
async def ws_families_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The families of uses, and the one of each of the Energy dashboard's devices."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    connection.send_result(
        msg["id"],
        {
            "families": [str(f) for f in Family],
            "devices": await async_device_families(hass, coordinator),
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): "tempo_planner/families/save",
        vol.Required("families"): {cv.string: vol.In([str(f) for f in Family])},
    }
)
@websocket_api.async_response
async def ws_families_save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The families of some devices chosen; nothing to reload, they are read on demand."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    entry = coordinator.config_entry
    devices = await async_devices(hass)
    kept = to_keep(devices, msg["families"], entry_config(entry).get(const.CONF_FAMILIES) or {})
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, const.CONF_FAMILIES: kept}
    )
    connection.send_result(msg["id"], {"devices": await async_device_families(hass, coordinator)})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): "tempo_planner/setup/get"})
@websocket_api.async_response
async def ws_setup_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Whether the wizard is still to do, and the entities it recognises."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    connection.send_result(
        msg["id"],
        {
            "pending": setup_pending(coordinator),
            "done": coordinator.setup.done,
            "suggestions": await async_suggestions(hass),
            # The settings left to their default: a suggestion may fill them.
            "unset": [
                str(key)
                for key in config_schema().schema
                if entry_config(coordinator.config_entry).get(str(key)) in (None, "")
            ],
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): "tempo_planner/setup/finish"})
@websocket_api.async_response
async def ws_setup_finish(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The wizard gone through, or put aside: it opens only on demand from now on."""
    if (coordinator := _coordinator(hass)) is None:
        _not_loaded(connection, msg)
        return
    await coordinator.setup.async_finish()
    connection.send_result(msg["id"], {"done": True})
