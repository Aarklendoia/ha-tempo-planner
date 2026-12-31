"""Repairs issues: what the planner can no longer do, said where it shows.

The planner keeps entity ids and notify services in its settings, and drives
appliances through services. An entity recreated under a new id, a service
gone or a call refused would otherwise only be written to the log, while the
planner quietly stops doing its job. Each such problem raises an issue,
deleted as soon as it is gone.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import EVENT_SERVICE_REGISTERED, EVENT_SERVICE_REMOVED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import const
from .energy import is_offpeak
from .planner import Color, Settings

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .announcer import Announcer
    from .dishwasher import DishwasherStart
    from .load_shedding import LoadShedder

# The issues of the settings check: one per setting and entity, raised and
# deleted by the check alone.
MISSING = "missing_"
# A service call that failed, by service: announcements and shedding notifications.
SERVICE_FAILED = "service_failed_"
# An appliance that could not be driven, by appliance.
APPLIANCE_FAILED = "appliance_failed_"
DISHWASHER = "dishwasher_delay"
BATTERY_CHARGE = "battery_charge"
UNREADABLE_APPLIANCE = "unreadable_appliance_"
UNREADABLE_POWER = "unreadable_power"
UNREADABLE_ANNOUNCEMENTS = "unreadable_announcements"
TOMORROW_UNKNOWN = "tomorrow_color_unknown"
# An RTE source that no longer answers, by source.
RTE_COLORS = "rte_colors"
RTE_PP = "rte_pp"
RTE_FORECAST = "rte_forecast"
# A source failing this long is said; a single missed poll is not.
OUTAGE = timedelta(hours=1)


def report(
    hass: HomeAssistant,
    issue_id: str,
    translation_key: str,
    *,
    persistent: bool = False,
    **placeholders: Any,
) -> None:
    """Raise an issue, or update the one already raised."""
    ir.async_create_issue(
        hass,
        const.DOMAIN,
        issue_id,
        is_fixable=False,
        is_persistent=persistent,
        severity=ir.IssueSeverity.WARNING,
        translation_key=translation_key,
        translation_placeholders={k: str(v) for k, v in placeholders.items()},
    )


def resolve(hass: HomeAssistant, issue_id: str) -> None:
    ir.async_delete_issue(hass, const.DOMAIN, issue_id)


def raised(hass: HomeAssistant, prefix: str = "") -> set[str]:
    """The planner's issues raised, whose id starts with `prefix`."""
    return {
        issue_id
        for domain, issue_id in ir.async_get(hass).issues
        if domain == const.DOMAIN and issue_id.startswith(prefix)
    }


def resolve_all(hass: HomeAssistant, prefix: str = "") -> None:
    for issue_id in raised(hass, prefix):
        resolve(hass, issue_id)


class Outage:
    """A source that fails: said in Repairs once it lasts, gone at its next answer.

    A refusal (the client id and secret, say) is said at once: asking again
    will not mend it.
    """

    def __init__(self, hass: HomeAssistant, issue_id: str) -> None:
        self.hass = hass
        self.issue_id = issue_id
        # When the source last stopped answering; None while it answers.
        self.since: datetime | None = None

    @property
    def failing(self) -> bool:
        return self.since is not None

    def failed(self, err: Exception, *, refused: bool = False) -> None:
        now = dt_util.now()
        if self.since is None:
            self.since = now
        if refused:
            report(self.hass, self.issue_id, f"{self.issue_id}_refused", error=error_text(err))
        elif now - self.since >= OUTAGE:
            report(
                self.hass,
                self.issue_id,
                f"{self.issue_id}_unreachable",
                error=error_text(err),
                since=dt_util.as_local(self.since).strftime("%d/%m %H:%M"),
            )

    def answered(self) -> None:
        self.since = None
        resolve(self.hass, self.issue_id)


def error_text(err: Exception) -> str:
    return str(err) or type(err).__name__


def report_service_failed(hass: HomeAssistant, service: str, err: Exception) -> None:
    report(hass, SERVICE_FAILED + service, "service_failed", service=service, error=error_text(err))


def resolve_service_failed(hass: HomeAssistant, service: str) -> None:
    resolve(hass, SERVICE_FAILED + service)


# --- The settings check ---------------------------------------------------


@dataclass(frozen=True)
class Reference:
    """An entity, or a service, a setting names."""

    # Where it is set: settings, appliance or announcements.
    place: str
    # The setting, for the issue id.
    setting: str
    # An entity id, or a service for a notify target.
    target: str
    service: bool = False
    placeholders: dict[str, str] = field(default_factory=dict)

    @property
    def issue_id(self) -> str:
        return f"{MISSING}{self.place}_{self.setting}_{self.target}"

    @property
    def translation_key(self) -> str:
        return f"missing_{'service' if self.service else 'entity'}_{self.place}"


def references(
    config: dict[str, Any],
    shedder: LoadShedder,
    dishwasher: DishwasherStart,
    announcer: Announcer,
) -> list[Reference]:
    """Every entity and notify service the planner's settings name."""
    found = [
        Reference("settings", key, entity_id)
        for key in const.ENTITY_KEYS
        if (entity_id := config.get(key))
    ]
    # A billed meter imported by an integration ("linky:…") is a statistic, not an entity.
    found += [
        Reference("settings", key, meter)
        for key in const.CONF_BILLED.values()
        if (meter := config.get(key)) and ":" not in meter
    ]
    power = shedder.power
    if power.enabled:
        found += [
            Reference("settings", key, entity_id)
            for key, entity_id in (
                ("power_entity", power.power_entity),
                ("house_entity", power.house_entity),
                ("chart_entity", power.chart_entity),
            )
            if entity_id
        ]
    washer = dishwasher.settings
    if washer.enabled:
        found += [
            Reference("settings", f"dishwasher_{key}", entity_id)
            for key, entity_id in (
                ("trigger_entity", washer.trigger_entity),
                ("delay_entity", washer.delay_entity),
            )
            if entity_id
        ]
    for appliance in shedder.appliances.values():
        if not appliance.enabled:
            continue
        named = {"name": appliance.name}
        entities = (
            ("entity_id", appliance.entity_id),
            ("running_entity", appliance.running_entity),
            ("power_entity", appliance.power_entity),
            ("backup_entity", appliance.backup_entity),
            ("schedule_blue", appliance.schedule_blue),
            ("schedule_white", appliance.schedule_white),
            ("schedule_red", appliance.schedule_red),
        )
        found += [
            Reference("appliance", f"{appliance.id}_{key}", entity_id, placeholders=named)
            for key, entity_id in entities
            if entity_id
        ]
        if appliance.notify:
            found.append(
                Reference(
                    "appliance",
                    f"{appliance.id}_notify",
                    appliance.notify,
                    service=True,
                    placeholders=named,
                )
            )
    settings = announcer.settings
    if settings.notify_enabled:
        found += [
            Reference("announcements", "notify", target, service=True)
            for target in settings.notify_targets
        ]
    if settings.voice_enabled:
        if settings.tts_entity:
            found.append(Reference("announcements", "tts", settings.tts_entity))
        found += [
            Reference("announcements", "media_player", player) for player in settings.media_players
        ]
    return found


def exists(hass: HomeAssistant, reference: Reference) -> bool:
    if reference.service:
        domain, _, service = reference.target.partition(".")
        return hass.services.has_service(domain, service)
    # Registered, or with a state: an entity without a unique id has no registry entry.
    return (
        er.async_get(hass).async_get(reference.target) is not None
        or hass.states.get(reference.target) is not None
    )


class SettingsCheck:
    """Raises an issue for each entity or service a setting names that no longer exists.

    Checked once Home Assistant has started, so that integrations slow to load
    are not taken for gone; then whenever an entity is removed, a service comes
    or goes, or a setting is saved.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        references: Callable[[], Iterable[Reference]],
        saved_signal: str,
    ) -> None:
        self.hass = hass
        self._entry = entry
        self._references = references
        self._saved_signal = saved_signal
        self._started = False

    @callback
    def async_start(self) -> None:
        entry = self._entry
        entry.async_on_unload(async_at_started(self.hass, self._on_started))
        for event in (
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            EVENT_SERVICE_REGISTERED,
            EVENT_SERVICE_REMOVED,
        ):
            entry.async_on_unload(self.hass.bus.async_listen(event, self._on_change))
        entry.async_on_unload(
            async_dispatcher_connect(self.hass, self._saved_signal, self.async_check)
        )

    @callback
    def _on_started(self, _: HomeAssistant) -> None:
        self._started = True
        self.async_check()

    @callback
    def _on_change(self, _: Event) -> None:
        self.async_check()

    @callback
    def async_check(self, *_: Any) -> None:
        if not self._started:
            return
        wanted: set[str] = set()
        for reference in self._references():
            if exists(self.hass, reference):
                continue
            wanted.add(reference.issue_id)
            report(
                self.hass,
                reference.issue_id,
                reference.translation_key,
                target=reference.target,
                **reference.placeholders,
            )
        for issue_id in raised(self.hass, MISSING) - wanted:
            resolve(self.hass, issue_id)


# --- Tomorrow's colour ----------------------------------------------------


class TomorrowColorCheck:
    """Tomorrow's colour still unknown in the off-peak hours: said in Repairs.

    The night is then planned as a white day. Raised from the start of the
    off-peak hours, once Home Assistant has started; gone as soon as the colour
    comes, and at the end of the off-peak hours.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        settings: Settings,
        tomorrow: Callable[[], Color],
        source: str,
    ) -> None:
        self.hass = hass
        self._entry = entry
        self._settings = settings
        self._tomorrow = tomorrow
        # Where the colour comes from: RTE, or the entity chosen.
        self._source = source
        self._started = False

    @callback
    def async_start(self) -> None:
        entry = self._entry
        entry.async_on_unload(async_at_started(self.hass, self._on_started))
        for at in (self._settings.offpeak_start, self._settings.offpeak_end):
            entry.async_on_unload(
                async_track_time_change(
                    self.hass,
                    self.async_check,
                    hour=at.hour,
                    minute=at.minute,
                    second=at.second,
                )
            )

    @callback
    def _on_started(self, _: HomeAssistant) -> None:
        self._started = True
        self.async_check()

    @callback
    def async_check(self, *_: Any) -> None:
        if not self._started:
            return
        if is_offpeak(dt_util.now(), self._settings) and self._tomorrow() is Color.UNKNOWN:
            report(self.hass, TOMORROW_UNKNOWN, TOMORROW_UNKNOWN, source=self._source)
        else:
            resolve(self.hass, TOMORROW_UNKNOWN)
