"""Announce tomorrow's colour: a notification once it is known, a voice in the evening."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import contextlib
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import const, issues
from .announcements import (
    AnnouncementSettings,
    Channel,
    DaySummary,
    Tomorrow,
    car_to_plug,
    compose,
    compose_pp,
    compose_summary,
)
from .energy import is_offpeak
from .load_shedding import LoadShedder, signal_update
from .planner import Color, Plan, Settings, tempo_day
from .shedding import Behaviour

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1

# The speakers get their volume back when they stop playing, or after this.
RESTORE_AFTER = 60


class Announcer:
    """Announces the next Tempo day, at most once per channel, day and colour."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        settings: Settings,
        config: dict,
        shedder: LoadShedder,
        plan: Callable[[], Plan | None] = lambda: None,
        pp: Callable[[date], Color] = lambda _: Color.UNKNOWN,
        summary: Callable[[date], Awaitable[DaySummary | None]] | None = None,
    ):
        self.hass = hass
        self.entry_id = entry_id
        self._settings = settings
        self._tomorrow_entity: str | None = config.get(const.CONF_TOMORROW_COLOR)
        self._car_entity: str | None = config.get(const.CONF_CAR_SOC)
        self._shedder = shedder
        self._plan = plan
        # The colour RTE's PP signals tell of a day.
        self._pp = pp
        # What a day used, for the end-of-day notification.
        self._summary = summary
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, const.store_key(entry_id, const.STORE_ANNOUNCEMENTS)
        )
        self.settings = AnnouncementSettings()
        # What each channel announced last: the day and its colour.
        self._sent: dict[Channel, tuple[date, Color]] = {}
        # The last red day notified from RTE's PP signals.
        self._sent_pp: date | None = None
        # The last day summed up.
        self._sent_summary: date | None = None
        self._unsubs: list[Callable[[], None]] = []

    # --- Life cycle -------------------------------------------------------

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        try:
            self.settings = AnnouncementSettings.from_dict(stored.get("settings") or {})
        except (TypeError, ValueError):
            _LOGGER.warning("Ignoring stored announcement settings that cannot be read")
            issues.report(
                self.hass,
                issues.UNREADABLE_ANNOUNCEMENTS,
                "unreadable_announcements",
                persistent=True,
            )
        for channel, (day, color) in (stored.get("sent") or {}).items():
            try:
                self._sent[Channel(channel)] = (date.fromisoformat(day), Color(color))
            except ValueError:
                continue
        if isinstance(day := stored.get("sent_pp"), str):
            with contextlib.suppress(ValueError):
                self._sent_pp = date.fromisoformat(day)
        if isinstance(day := stored.get("sent_summary"), str):
            with contextlib.suppress(ValueError):
                self._sent_summary = date.fromisoformat(day)

    async def async_start(self) -> None:
        if self._tomorrow_entity:
            self._unsubs.append(
                async_track_state_change_event(self.hass, self._tomorrow_entity, self._on_tomorrow)
            )
        at = self.settings.voice_time
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._on_voice_time, hour=at.hour, minute=at.minute, second=at.second
            )
        )
        end = self._settings.offpeak_start
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._on_peak_end, hour=end.hour, minute=end.minute, second=end.second
            )
        )
        # Known while Home Assistant was down: announced now, if not yet.
        await self.async_announce(Channel.NOTIFY)
        await self.async_announce_pp()
        # The peak hours over while it was down: summed up now, in the night.
        if is_offpeak(dt_util.now(), self._settings):
            self.hass.async_create_task(self.async_summarize())

    async def async_stop(self) -> None:
        await self._store.async_save(self._data())
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    async def async_save(self, data: dict[str, Any]) -> AnnouncementSettings:
        """New settings; the voice follows its new time."""
        self.settings = AnnouncementSettings.from_dict(data)
        self._save()
        issues.resolve(self.hass, issues.UNREADABLE_ANNOUNCEMENTS)
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self.async_start()
        async_dispatcher_send(self.hass, signal_update(self.entry_id))
        return self.settings

    # --- Announcing -------------------------------------------------------

    @callback
    def _on_tomorrow(self, _: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(self.async_announce(Channel.NOTIFY))

    @callback
    def _on_voice_time(self, _: datetime) -> None:
        self.hass.async_create_task(self.async_announce(Channel.VOICE))

    @callback
    def _on_peak_end(self, _: datetime) -> None:
        self.hass.async_create_task(self.async_summarize())

    def tomorrow(self, color: Color | None = None) -> Tomorrow:
        """The next Tempo day as it stands now, or as if it were of `color`."""
        if color is None:
            color = self._shedder.next_color()
        day_after = tempo_day(dt_util.now(), self._settings) + timedelta(days=2)
        return Tomorrow(
            color=color,
            offpeak_start=self._settings.offpeak_start,
            offpeak_end=self._settings.offpeak_end,
            shed=[
                a.name
                for a in sorted(
                    self._shedder.appliances.values(), key=lambda a: (a.priority, a.name)
                )
                if a.enabled and a.behaviour is not Behaviour.ALERT and color in a.colors
            ],
            car_pct=car_to_plug(color, self._car_pct(), self.settings.car_reminder_pct),
            # The plan's own estimate, for the colour it was made for.
            **(
                {
                    "shortfall_kwh": plan.battery_shortfall_kwh,
                    "shortfall_eur": plan.battery_shortfall_eur,
                }
                if (plan := self._plan()) is not None and plan.tomorrow is color
                else {}
            ),
            day_after_red=self._pp(day_after) is Color.RED,
        )

    async def async_announce(self, channel: Channel) -> bool:
        """Announce tomorrow on a channel if it is due; whether it was."""
        tomorrow = self.tomorrow()
        colors = self.settings.colors(channel)
        # A red day after a day not announced: announced all the same.
        due = tomorrow.color in colors or (tomorrow.day_after_red and Color.RED in colors)
        if not self.settings.enabled(channel) or not due:
            return False
        day = tempo_day(dt_util.now(), self._settings) + timedelta(days=1)
        if self._sent.get(channel) == (day, tomorrow.color):
            return False
        if channel is Channel.VOICE and self.settings.voice_only_home and not self._home():
            return False
        self._sent[channel] = (day, tomorrow.color)
        self._save()
        await self._send(channel, tomorrow)
        return True

    async def async_announce_pp(self) -> bool:
        """Notify a red day as soon as RTE signals it, two days ahead; whether it was."""
        day = tempo_day(dt_util.now(), self._settings) + timedelta(days=2)
        if (
            not self.settings.enabled(Channel.NOTIFY)
            or Color.RED not in self.settings.notify_colors
            or self._pp(day) is not Color.RED
            or self._sent_pp == day
        ):
            return False
        self._sent_pp = day
        self._save()
        title, message = compose_pp(
            day, self._settings.offpeak_start, self._settings.offpeak_end, self.hass.config.language
        )
        for target in self.settings.notify_targets:
            domain, service = target.split(".", 1)
            await self._call(domain, service, {"title": title, "message": message})
        return True

    async def async_summarize(self) -> bool:
        """Notify what the Tempo day used once its peak hours are over; whether it was."""
        day = tempo_day(dt_util.now(), self._settings)
        if self._summary is None or self._sent_summary == day or not self.settings.notify_targets:
            return False
        if not self.settings.summary_due(self._shedder.color()):
            return False
        if (summary := await self._summary(day)) is None:
            return False
        self._sent_summary = day
        self._save()
        await self._send_summary(summary)
        return True

    async def async_test_summary(self) -> None:
        """Notify the summary of the day so far, whatever the settings say."""
        if self._summary is None:
            return
        day = tempo_day(dt_util.now(), self._settings)
        if (summary := await self._summary(day)) is not None:
            await self._send_summary(summary)

    async def _send_summary(self, summary: DaySummary) -> None:
        title, message = compose_summary(summary, self.hass.config.language)
        for target in self.settings.notify_targets:
            domain, service = target.split(".", 1)
            await self._call(domain, service, {"title": title, "message": message})

    async def async_test(self, channel: Channel) -> None:
        """Announce now, whatever the settings say: tomorrow, or a red day when unknown."""
        tomorrow = self.tomorrow()
        if tomorrow.color is Color.UNKNOWN:
            tomorrow = self.tomorrow(Color.RED)
        await self._send(channel, tomorrow)

    async def _send(self, channel: Channel, tomorrow: Tomorrow) -> None:
        language = self.hass.config.language
        title, message = compose(tomorrow, language, channel)
        if channel is Channel.NOTIFY:
            for target in self.settings.notify_targets:
                domain, service = target.split(".", 1)
                await self._call(domain, service, {"title": title, "message": message})
            return
        data = {
            "entity_id": self.settings.tts_entity,
            "media_player_entity_id": self.settings.media_players,
            "message": message,
        }
        saved = await self._set_volume()
        # The engine may not know the bare language: then its own default.
        if not await self._call("tts", "speak", {**data, "language": language}, quiet=True):
            await self._call("tts", "speak", data)
        if saved:
            self._restore_volume(saved)

    async def _set_volume(self) -> dict[str, float]:
        """Set the announcement volume; the volumes to put back."""
        if self.settings.voice_volume is None:
            return {}
        saved = {}
        for player in self.settings.media_players:
            state = self.hass.states.get(player)
            level = state.attributes.get("volume_level") if state else None
            if level is not None:
                saved[player] = level
        await self._call(
            "media_player",
            "volume_set",
            {
                "entity_id": self.settings.media_players,
                "volume_level": round(self.settings.voice_volume / 100, 2),
            },
        )
        return saved

    @callback
    def _restore_volume(self, saved: dict[str, float]) -> None:
        """Put the volumes back once every speaker has stopped playing."""
        playing = set(saved)
        unsubs: list[Callable[[], None]] = []

        @callback
        def restore(*_: Any) -> None:
            if not unsubs:
                return
            for unsub in unsubs:
                unsub()
            unsubs.clear()
            for player, level in saved.items():
                self.hass.async_create_task(
                    self._call(
                        "media_player", "volume_set", {"entity_id": player, "volume_level": level}
                    )
                )

        @callback
        def changed(event: Event[EventStateChangedData]) -> None:
            old, new = event.data["old_state"], event.data["new_state"]
            if (
                old is not None
                and old.state == "playing"
                and (new is None or new.state != "playing")
            ):
                playing.discard(event.data["entity_id"])
                if not playing:
                    restore()

        unsubs.append(async_track_state_change_event(self.hass, list(saved), changed))
        unsubs.append(async_call_later(self.hass, RESTORE_AFTER, restore))

    async def _call(
        self, domain: str, service: str, data: dict[str, Any], quiet: bool = False
    ) -> bool:
        name = f"{domain}.{service}"
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except HomeAssistantError as err:
            if not quiet:
                _LOGGER.warning("Announcement: %s failed: %s", name, err)
                issues.report_service_failed(self.hass, name, err)
            return False
        issues.resolve_service_failed(self.hass, name)
        return True

    def _home(self) -> bool:
        """Whether someone is at home; true when it can't be told."""
        state = self.hass.states.get("zone.home")
        try:
            return int(state.state) > 0 if state else True
        except ValueError:
            return True

    def _car_pct(self) -> float | None:
        state = self.hass.states.get(self._car_entity) if self._car_entity else None
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        try:
            return float(state.state)
        except ValueError:
            return None

    # --- Storage ----------------------------------------------------------

    def _save(self) -> None:
        self._store.async_delay_save(self._data, 1)

    def _data(self) -> dict[str, Any]:
        return {
            "settings": self.settings.to_dict(),
            "sent": {str(c): [d.isoformat(), str(col)] for c, (d, col) in self._sent.items()},
            "sent_pp": self._sent_pp.isoformat() if self._sent_pp else None,
            "sent_summary": self._sent_summary.isoformat() if self._sent_summary else None,
        }
