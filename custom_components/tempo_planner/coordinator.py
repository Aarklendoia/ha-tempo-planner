"""Recompute the plan when an input changes, and every 15 minutes."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import date, datetime, time, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CoreState, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import const
from .colors import meter_color, read_colors
from .energy import QUOTAS, days_left
from .forecast import Probable, daily_means, probable_days
from .planner import (
    Color,
    Inputs,
    PeakLoad,
    Plan,
    Settings,
    make_plan,
    parse_color,
    peak_load_from_history,
    peak_totals,
    subtract_hours,
    tempo_day,
)
from .review import (
    DayReview,
    Forecast,
    ProbableEntry,
    car_daily_use,
    car_night,
    color_accuracy,
    night_before,
    note_probable,
    review_day,
    soc_during,
    summarize,
)
from .solar import hourly_profile

# The days left of the Tempo integrations, by the end of their unique id; each
# integration by its domain, with the source the panel is told.
DAYS_LEFT_SENSORS: dict[str, tuple[str, dict[Color, str]]] = {
    # RTE Tempo, https://github.com/hekmon/rtetempo
    "rtetempo": ("rte", {Color.RED: "_days_left_red", Color.WHITE: "_days_left_white"}),
    # The planner's own, read from RTE (rte.py).
    const.DOMAIN: ("rte", {Color.RED: "_rte_red_days_left", Color.WHITE: "_rte_white_days_left"}),
    # Jour Tempo, https://github.com/jourtempo/ha-jourtempo
    "jourtempo": (
        "jourtempo",
        {Color.RED: "_jours_restants_rouge", Color.WHITE: "_jours_restants_blanc"},
    ),
}

if TYPE_CHECKING:
    from .announcer import Announcer
    from .battery_charge import BatteryCharge
    from .conso import ConsoReader
    from .dishwasher import DishwasherStart
    from .heating import Heating
    from .load_shedding import LoadShedder
    from .pp import PpCoordinator
    from .rte import RteCoordinator
    from .rte_forecast import RteForecastCoordinator
    from .setup_wizard import SetupWizard

_LOGGER = logging.getLogger(__name__)

# Statistics read to learn the peak-hour consumption: long enough for a
# winter's red days.
HISTORY_WINDOW = timedelta(days=120)
# Colours of past Tempo days and reviews kept in the store.
COLORS_KEPT = timedelta(days=400)
# History read before a night, so that its first change is a change.
HISTORY_LEAD = timedelta(hours=1)
# Forecasts waiting for their review.
FORECASTS_KEPT = timedelta(days=30)
# The night reviewed this long after the off-peak hours end: its last levels recorded.
NIGHT_REVIEW_DELAY = timedelta(minutes=5)
# The weather forecast is read again after this, not at every refresh.
WEATHER_KEPT = timedelta(minutes=30)
# After a failure, sooner: at startup the weather entity often comes after us.
WEATHER_RETRY = timedelta(minutes=5)
# How long the forecast may take: the plan waits for it.
WEATHER_TIMEOUT = 10
STORAGE_VERSION = 1

type TempoPlannerConfigEntry = ConfigEntry[TempoPlannerCoordinator]


def entry_config(entry: ConfigEntry) -> dict:
    """Entities from the setup, overridden by the options."""
    return {**entry.data, **entry.options}


def settings_from(config: dict) -> Settings:
    """Settings from the options; anything missing keeps its default."""
    default = Settings()

    def num(key: str, fallback: float) -> float:
        value = config.get(key)
        return fallback if value is None else float(value)

    def clock[T: time | None](key: str, fallback: T) -> time | T:
        value = config.get(key)
        return fallback if not value else time.fromisoformat(value)

    return Settings(
        offpeak_start=clock(const.CONF_OFFPEAK_START, default.offpeak_start),
        offpeak_end=clock(const.CONF_OFFPEAK_END, default.offpeak_end),
        max_power_kw=num(const.CONF_MAX_POWER, default.max_power_kw),
        battery_capacity_kwh=num(const.CONF_BATTERY_CAPACITY, default.battery_capacity_kwh),
        battery_reserve_pct=num(const.CONF_BATTERY_RESERVE, default.battery_reserve_pct),
        battery_charge_kw=num(const.CONF_BATTERY_CHARGE_KW, default.battery_charge_kw),
        battery_power_adjustable=bool(
            config.get(const.CONF_BATTERY_CHARGE) and config.get(const.CONF_BATTERY_POWER)
        ),
        battery_min_gain_eur_kwh=num(
            const.CONF_BATTERY_MIN_GAIN, default.battery_min_gain_eur_kwh * 100
        )
        / 100,
        peak_load_kwh=num(const.CONF_PEAK_LOAD, default.peak_load_kwh),
        peak_load_days=int(num(const.CONF_PEAK_LOAD_DAYS, default.peak_load_days)),
        car_capacity_kwh=num(const.CONF_CAR_CAPACITY, default.car_capacity_kwh),
        car_charge_kw=num(const.CONF_CAR_CHARGE_KW, default.car_charge_kw),
        car_target_pct=num(const.CONF_CAR_TARGET_PCT, default.car_target_pct),
        car_min_kwh=num(const.CONF_CAR_MIN, default.car_min_kwh),
        inverter_kw=num(const.CONF_INVERTER_KW, default.inverter_kw),
        resale_eur_kwh=num(const.CONF_RESALE, default.resale_eur_kwh * 100) / 100,
        car_reserve_pct=num(const.CONF_CAR_RESERVE, default.car_reserve_pct),
        car_daily_kwh=num(const.CONF_CAR_DAILY, default.car_daily_kwh),
        car_starts_at_offpeak=bool(
            config.get(const.CONF_CAR_STARTS_AT_OFFPEAK, default.car_starts_at_offpeak)
        ),
        car_start=clock(const.CONF_CAR_START, default.car_start),
        dishwasher_duration=timedelta(
            minutes=num(
                const.CONF_DISHWASHER_MINUTES,
                default.dishwasher_duration.total_seconds() / 60,
            )
        ),
        dishwasher_solar_kwh=num(const.CONF_DISHWASHER_SOLAR, default.dishwasher_solar_kwh),
        forecast_offset_c=num(const.CONF_FORECAST_OFFSET, default.forecast_offset_c),
    )


class TempoPlannerCoordinator(DataUpdateCoordinator[Plan]):
    """Holds the current plan."""

    config_entry: TempoPlannerConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: TempoPlannerConfigEntry,
        config: dict[str, Any] | None = None,
        rte: RteCoordinator | None = None,
        pp: PpCoordinator | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=const.DOMAIN,
            update_interval=timedelta(minutes=15),
        )
        # The entry's, with the planner's own colour sensors when none is chosen.
        self._config = config if config is not None else entry_config(entry)
        # Reads the colours from RTE when no colour entity is chosen.
        self.rte = rte
        # RTE's PP signals: a red day known a day before its colour.
        self.pp = pp
        # RTE's forecasts of the net consumption, with an RTE application set.
        self.rte_forecast: RteForecastCoordinator | None = None
        self._settings = settings_from(self._config)
        # Set up right after the coordinator, see async_setup_entry.
        self.shedder: LoadShedder
        self.announcer: Announcer
        self.dishwasher: DishwasherStart
        self.heating: Heating
        self.setup: SetupWizard
        self.battery_charge: BatteryCharge
        # The Linky's index from Enedis, with a Conso API token.
        self.conso: ConsoReader | None = None
        # Hourly house consumption, reloaded once a day.
        self._hours: list[tuple[datetime, float]] = []
        self._hours_day: date | None = None
        # Kept across restarts: the colour of each past Tempo day, the frozen
        # forecasts and the reviews.
        self._store: Store[dict[str, dict[str, Any]]] = Store(
            hass, STORAGE_VERSION, const.store_key(entry.entry_id)
        )
        self._colors: dict[date, Color] | None = None
        self._forecasts: dict[date, Forecast] = {}
        self._reviews: dict[date, DayReview] = {}
        self._reviewed_on: date | None = None
        self._night_reviewed_on: date | None = None
        # The weather forecast's mean temperature by day, and when it was read.
        self._temperatures: dict[date, float] = {}
        self._weather_read: datetime | None = None
        self._weather_kept = WEATHER_KEPT
        # Whether the last reading failed: a failure is logged once, until it works again.
        self._weather_failed = False
        # The probable colour of the days to come whose colour is not known.
        self._probable: dict[date, Probable] = {}
        # The days ahead from the Tempo day of the last refresh: the probable
        # colours, and tomorrow's once RTE gave it.
        self._ahead: dict[date, Probable] = {}
        self._ahead_from: date | None = None
        # Each Tempo day's probable colours, one entry per change, kept in the store.
        self._probable_history: dict[date, list[ProbableEntry]] = {}

    def color_of(self, day: date) -> Color:
        """The remembered colour of a past Tempo day; unknown when not remembered."""
        return (self._colors or {}).get(day, Color.UNKNOWN)

    def colors(self) -> dict[str, str]:
        """The remembered colour of each Tempo day, by ISO day, in day order."""
        return {d.isoformat(): str(c) for d, c in sorted((self._colors or {}).items())}

    def probable(self) -> dict[str, str]:
        """The probable colour of the days to come, by ISO day."""
        return {d.isoformat(): str(p.color) for d, p in sorted(self._probable.items())}

    def probable_sources(self) -> dict[str, str]:
        """What each probable colour comes from: "rte", "weather" or "pp" (forecast.Probable)."""
        return {d.isoformat(): p.source for d, p in sorted(self._probable.items())}

    def ahead(self, days: int) -> tuple[date, Probable | None] | None:
        """The day `days` after the Tempo day of the last refresh, and its probable colour."""
        if self._ahead_from is None:
            return None
        day = self._ahead_from + timedelta(days=days)
        return day, self._ahead.get(day)

    def probable_history(self) -> dict[str, list[dict[str, Any]]]:
        """The probable colours forecast for each Tempo day, by ISO day, oldest first."""
        return {
            d.isoformat(): [e.to_dict() for e in entries]
            for d, entries in sorted(self._probable_history.items())
        }

    def _net(self) -> dict[date, float]:
        """RTE's forecast of the net consumption, in GW, by day."""
        return (self.rte_forecast.data or {}) if self.rte_forecast is not None else {}

    def pp_color(self, day: date) -> Color:
        """Red when RTE signals `day` as a PP day; unknown otherwise."""
        return self.pp.color(day) if self.pp is not None else Color.UNKNOWN

    def pp_signals(self) -> dict[str, bool]:
        """RTE's PP signals, by ISO day."""
        return self.pp.signals() if self.pp is not None else {}

    def _meter_color(self, now: datetime) -> Color:
        """The colour the meter bills for the Tempo day in progress."""
        return meter_color(
            self.hass, self._config.get(const.CONF_TARIFF_PERIOD), self._settings, now
        )

    def next_red_day(self) -> tuple[date, str] | None:
        """The next red Tempo day known, today included, and what tells it.

        "tempo" when its colour is known, "pp" when RTE only signals a PP day.
        """
        day = tempo_day(dt_util.now(), self._settings)
        tempo = read_colors(
            self.hass,
            self._config.get(const.CONF_TODAY_COLOR),
            self._config.get(const.CONF_TOMORROW_COLOR),
            day,
        )
        billed = self._meter_color(dt_util.now())
        if billed is not Color.UNKNOWN:
            tempo[day] = billed
        tempo.setdefault(day, self.color_of(day))
        signals = (self.pp.data or {}) if self.pp is not None else {}
        for when in sorted({d for d in (*tempo, *signals) if d >= day}):
            color = tempo.get(when, Color.UNKNOWN)
            if color is Color.RED:
                return when, "tempo"
            if color is Color.UNKNOWN and signals.get(when):
                return when, "pp"
        return None

    def house(self) -> dict[str, Any]:
        """The battery, the car, the dishwasher and the days left, for the panel."""
        inputs = self.read_inputs()
        plan = self.data
        charging = self._state(const.CONF_CAR_CHARGING)
        return {
            "battery_soc": inputs.battery_soc,
            "battery_target_pct": plan.battery_target_pct if plan else None,
            "battery_charges": bool(plan and plan.battery),
            # The slot, and its power: spread over the night when it is set.
            "battery_start": plan.battery.start.isoformat() if plan and plan.battery else None,
            "battery_end": plan.battery.end.isoformat() if plan and plan.battery else None,
            "battery_power_kw": plan.battery.power_kw if plan and plan.battery else None,
            "battery_control": self.battery_charge.to_dict(),
            "car_soc": inputs.car_soc,
            "car_plugged": inputs.car_plugged,
            "car_charging": None
            if charging is None
            else self._charging([(dt_util.now(), charging)])[0][1],
            "car_plug_tonight": plan.car_plug_tonight if plan else None,
            # The charge planned tonight, and what the car charges to.
            "car_start": plan.car.start.isoformat() if plan and plan.car else None,
            "car_target_pct": inputs.car_target_pct or self._settings.car_target_pct,
            "dishwasher_start": plan.dishwasher.start.isoformat()
            if plan and plan.dishwasher
            else None,
            "dishwasher_mode": plan.dishwasher_mode if plan else None,
            **self._days_left(inputs),
        }

    def _days_left(self, inputs: Inputs) -> dict[str, Any]:
        """From the Tempo integration's sensors (RTE Tempo, Jour Tempo), else counted."""
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(self.hass)
        color_entity = self._config.get(const.CONF_TODAY_COLOR)
        entry = registry.async_get(color_entity) if color_entity else None
        source, suffixes = DAYS_LEFT_SENSORS.get(entry.platform if entry else "", ("", {}))
        found: dict[Color, int] = {}
        if entry is not None and entry.config_entry_id and suffixes:
            for other in er.async_entries_for_config_entry(registry, entry.config_entry_id):
                for color, suffix in suffixes.items():
                    state = self.hass.states.get(other.entity_id)
                    if other.unique_id.endswith(suffix) and state is not None:
                        try:
                            found[color] = int(float(state.state))
                        except (ValueError, OverflowError):
                            # Not a number, or not a finite one ("inf").
                            continue
        if not suffixes or len(found) != len(suffixes):
            source = "count"
            today = tempo_day(inputs.now, self._settings)
            found = days_left({**(self._colors or {}), today: inputs.today}, today, inputs.tomorrow)
        return {
            "red_left": found[Color.RED],
            "white_left": found[Color.WHITE],
            "days_left_source": source,
            "red_quota": QUOTAS[Color.RED],
            "white_quota": QUOTAS[Color.WHITE],
        }

    @property
    def config(self) -> dict[str, Any]:
        """The entities read, the planner's own colour sensors included."""
        return self._config

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def watched(self) -> list[str]:
        # The energy meters move all the time; their history is read daily.
        # The weather forecast is read on each refresh, cached for a while.
        return [
            e
            for k in const.ENTITY_KEYS
            if k not in const.HISTORY_KEYS
            and k not in const.UNWATCHED_KEYS
            and (e := self._config.get(k))
        ]

    @callback
    def async_start_tracking(self) -> None:
        """Recompute as soon as an input changes."""

        @callback
        def _changed(event: Event[EventStateChangedData]) -> None:
            self.hass.async_create_task(self.async_request_refresh())

        self.config_entry.async_on_unload(
            async_track_state_change_event(self.hass, self.watched, _changed)
        )

    def _state(self, key: str) -> str | None:
        entity_id = self._config.get(key)
        if not entity_id or (state := self.hass.states.get(entity_id)) is None:
            return None
        if state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        return state.state

    def _number(self, key: str) -> float | None:
        try:
            return float(self._state(key))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None

    def _instant(self, key: str) -> datetime | None:
        value = self._state(key)
        return dt_util.parse_datetime(value) if value else None

    def _plugged(self) -> bool | None:
        value = self._state(const.CONF_CAR_PLUGGED)
        if value is None:
            return None
        # A binary sensor, or the Renault plug status ("plugged" / "unplugged").
        return value in (STATE_ON, "plugged")

    def _recorder_ready(self) -> bool:
        return "recorder" in self.hass.config.components

    async def _async_load_hours(self) -> None:
        """Hourly house consumption from the recorder's statistics, once a day.

        With a car meter, the car's charging is taken out of it.
        """
        entity_id = self._config.get(const.CONF_HOUSE_ENERGY)
        car_id = self._config.get(const.CONF_CAR_ENERGY)
        if not entity_id or not self._recorder_ready():
            return
        today = dt_util.now().date()
        if self._hours_day == today:
            return

        # Imported here: the recorder is only an after-dependency.
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import statistics_during_period

        end = dt_util.start_of_local_day()
        try:
            stats = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period,
                self.hass,
                end - HISTORY_WINDOW,
                end,
                {entity_id, car_id} - {None},
                "hour",
                {"energy": "kWh"},
                {"change"},
            )
        except Exception:  # noqa: BLE001 - the setting is a good enough fallback
            _LOGGER.exception("Cannot read the history of %s", entity_id)
            return

        def hours(statistic_id: str | None) -> list[tuple[datetime, float]]:
            return [
                (dt_util.as_local(dt_util.utc_from_timestamp(row["start"])), row["change"])
                for row in stats.get(statistic_id, [])
                if row.get("change") is not None
            ]

        self._hours = subtract_hours(hours(entity_id), hours(car_id))
        self._hours_day = today

    async def _async_load_store(self) -> dict[date, Color]:
        """Read the store once; past colours are completed by the recorder."""
        if self._colors is not None:
            return self._colors
        stored = await self._store.async_load() or {}
        self._forecasts = {
            day: Forecast.from_dict(day, data)
            for key, data in stored.get("forecasts", {}).items()
            if (day := date.fromisoformat(key))
        }
        self._reviews = {
            day: DayReview.from_dict(day, data)
            for key, data in stored.get("reviews", {}).items()
            if (day := date.fromisoformat(key))
        }
        self._probable_history = {
            day: [ProbableEntry.from_dict(e) for e in entries]
            for key, entries in stored.get("probable", {}).items()
            if (day := date.fromisoformat(key))
        }
        colors = {
            date.fromisoformat(day): color
            for day, value in stored.get("colors", {}).items()
            if (color := parse_color(value)) is not Color.UNKNOWN
        }
        # Read at noon, the recorder is right whatever the integration; it repairs
        # what was stored from Jour Tempo's colour between midnight and 06:00
        # (before its 1.0.3, it moved to the next day at midnight).
        colors.update(await self._async_recorded_colors())
        # RTE's colours of the season, when read from RTE: right from the start.
        if self.rte is not None and self.rte.data is not None:
            today = tempo_day(dt_util.now(), self._settings)
            colors.update({d: c for d, c in self.rte.data.colors.items() if d < today})
        self._colors = colors
        return colors

    async def _async_recorded_colors(self) -> dict[date, Color]:
        """Colour of each day the recorder still has, read at noon."""
        entity_id = self._config.get(const.CONF_TODAY_COLOR)
        if not entity_id or not self._recorder_ready():
            return {}

        from homeassistant.components.recorder import get_instance, history

        now = dt_util.now()
        start = dt_util.start_of_local_day() - HISTORY_WINDOW
        try:
            found = await get_instance(self.hass).async_add_executor_job(
                history.get_significant_states,
                self.hass,
                start,
                now,
                [entity_id],
                None,
                True,  # include_start_time_state
                False,  # significant_changes_only
                False,  # minimal_response
                True,  # no_attributes
            )
        except Exception:  # noqa: BLE001 - the store fills up day after day anyway
            _LOGGER.exception("Cannot read the history of %s", entity_id)
            return {}
        states = sorted(found.get(entity_id, []), key=lambda st: st.last_changed)
        colors: dict[date, Color] = {}
        day = start.date()
        while day < tempo_day(now, self._settings):
            noon = datetime.combine(day, time(12), now.tzinfo)
            before = [st for st in states if st.last_changed <= noon]
            if before and (color := parse_color(before[-1].state)) is not Color.UNKNOWN:
                colors[day] = color
            day += timedelta(days=1)
        return colors

    def _remember_today(self, inputs: Inputs) -> None:
        """Store the colour of the Tempo day in progress."""
        if self._colors is None or inputs.today is Color.UNKNOWN:
            return
        day = tempo_day(inputs.now, self._settings)
        if self._colors.get(day) is inputs.today:
            return
        self._colors[day] = inputs.today
        oldest = day - COLORS_KEPT
        self._colors = {d: c for d, c in self._colors.items() if d >= oldest}
        self._save()

    def _remember_forecast(self, inputs: Inputs, plan: Plan) -> None:
        """Freeze the forecast for the next Tempo day until its night starts."""
        if inputs.now >= plan.night_start:
            return
        forecast = Forecast.from_plan(plan)
        if self._forecasts.get(forecast.day) == forecast:
            return
        self._forecasts[forecast.day] = forecast
        oldest = forecast.day - FORECASTS_KEPT
        self._forecasts = {d: f for d, f in self._forecasts.items() if d >= oldest}
        self._save()

    def _remember_ahead(self, inputs: Inputs) -> None:
        """The days ahead, tomorrow's colour once given; each change kept for the reviews."""
        today = tempo_day(inputs.now, self._settings)
        tomorrow = today + timedelta(days=1)
        ahead = dict(self._probable)
        official = read_colors(
            self.hass, None, self._config.get(const.CONF_TOMORROW_COLOR), today
        ).get(tomorrow, Color.UNKNOWN)
        if official is not Color.UNKNOWN:
            ahead[tomorrow] = Probable(official, "rte_published")
        elif inputs.tomorrow is not Color.UNKNOWN:
            # Red from RTE's PP signal alone.
            ahead[tomorrow] = Probable(inputs.tomorrow, "pp")
        self._ahead, self._ahead_from = ahead, today
        found = {
            day: ProbableEntry(inputs.now, p.color, p.source, p.value) for day, p in ahead.items()
        }
        if note_probable(self._probable_history, found, today - FORECASTS_KEPT):
            self._save()

    def _save(self) -> None:
        self._store.async_delay_save(self._store_data, 10)

    async def async_flush(self) -> None:
        """Unloaded: written now, not 10 s later, when the entry may be gone with its file."""
        if self._colors is not None:
            await self._store.async_save(self._store_data())

    def _store_data(self) -> dict[str, dict[str, Any]]:
        def by_day(items: dict[date, Any], value: Any) -> dict[str, Any]:
            return {d.isoformat(): value(v) for d, v in sorted(items.items())}

        return {
            "colors": by_day(self._colors or {}, str),
            "forecasts": by_day(self._forecasts, lambda f: f.to_dict()),
            "reviews": by_day(self._reviews, lambda r: r.to_dict()),
            "probable": by_day(self._probable_history, lambda es: [e.to_dict() for e in es]),
        }

    async def _async_review(self) -> None:
        """Review yesterday once a day, and the night just over each morning.

        A day's review needs its peak hours, over at midnight; its night's part
        only the night, over in the morning: done then, and the day's review
        made after midnight replaces it.
        """
        now = dt_util.now()
        today = now.date()
        changed = False
        if self._reviewed_on != today:
            yesterday = today - timedelta(days=1)
            # Missed while stopped, or only their night reviewed.
            days = {yesterday} | {
                d
                for d in self._forecasts
                if d < yesterday and (d not in self._reviews or self._reviews[d].actual_kwh is None)
            }
            totals = peak_totals(self._hours, self._settings)
            for day in sorted(days):
                await self._async_review_day(day, totals.get(day), now)
            oldest = yesterday - COLORS_KEPT
            self._reviews = {d: r for d, r in self._reviews.items() if d >= oldest}
            self._reviewed_on = today
            changed = True
        _, night_end = night_before(today, self._settings, now.tzinfo)
        if self._night_reviewed_on != today and now >= night_end + NIGHT_REVIEW_DELAY:
            await self._async_review_day(today, None, now)
            self._night_reviewed_on = today
            changed = True
        if changed:
            self._save()

    async def _async_review_day(self, day: date, actual_kwh: float | None, now: datetime) -> None:
        start, end = night_before(day, self._settings, now.tzinfo)
        # From an hour before: a change right at the start (the car's program
        # starts at 22:00 sharp) would otherwise be read as the start state.
        since = start - HISTORY_LEAD
        car = car_night(
            self._charging(await self._async_history(const.CONF_CAR_CHARGING, since, end)),
            self._levels(await self._async_history(const.CONF_CAR_SOC, since, end)),
            start,
            end,
            self._settings,
        )
        review = review_day(
            day,
            self._forecasts.get(day),
            actual_kwh,
            soc_during(
                self._levels(await self._async_history(const.CONF_BATTERY_SOC, since, end)),
                start,
                end,
            ),
            (self._colors or {}).get(day),
            car,
        )
        if review is not None:
            self._reviews[day] = review

    async def _async_history(
        self, key: str, start: datetime, end: datetime
    ) -> list[tuple[datetime, str]]:
        """States of an input recorded during a night, the one before it included."""
        entity_id = self._config.get(key)
        if not entity_id or not self._recorder_ready():
            return []

        from homeassistant.components.recorder import get_instance, history

        try:
            found = await get_instance(self.hass).async_add_executor_job(
                history.get_significant_states,
                self.hass,
                start,
                end,
                [entity_id],
                None,
                True,  # include_start_time_state
                False,  # significant_changes_only
                False,  # minimal_response
                True,  # no_attributes
            )
        except Exception:  # noqa: BLE001 - a partial review is still useful
            _LOGGER.exception("Cannot read the history of %s", entity_id)
            return []
        return sorted(
            (dt_util.as_local(state.last_changed), state.state)
            for state in found.get(entity_id, [])
            if state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
        )

    @staticmethod
    def _levels(states: list[tuple[datetime, str]]) -> list[tuple[datetime, float]]:
        levels = []
        for at, value in states:
            try:
                levels.append((at, float(value)))
            except ValueError:
                continue
        return levels

    @staticmethod
    def _charging(states: list[tuple[datetime, str]]) -> list[tuple[datetime, bool]]:
        # A binary sensor, or a Renault charge state ("charge_in_progress").
        return [(at, value in (STATE_ON, "charge_in_progress")) for at, value in states]

    async def _async_trip(self) -> date | None:
        """Day of the next trip in the calendar, within the next few days."""
        entity_id = self._config.get(const.CONF_TRIP_CALENDAR)
        if not entity_id:
            return None
        keyword = (
            self._config.get(const.CONF_TRIP_KEYWORD) or const.DEFAULT_TRIP_KEYWORD
        ).casefold()
        now = dt_util.now()
        try:
            response = await self.hass.services.async_call(
                "calendar",
                "get_events",
                {
                    "entity_id": entity_id,
                    "start_date_time": now,
                    "duration": {"days": const.TRIP_LOOKAHEAD_DAYS},
                },
                blocking=True,
                return_response=True,
            )
        except Exception:  # noqa: BLE001 - no trip is a safe default
            _LOGGER.warning("Cannot read the trips in %s", entity_id, exc_info=True)
            return None
        departures = []
        for event in (response or {}).get(entity_id, {}).get("events", []):
            if keyword not in str(event.get("summary", "")).casefold():
                continue
            start = str(event.get("start", ""))
            when = dt_util.parse_datetime(start)
            day = dt_util.as_local(when).date() if when else dt_util.parse_date(start)
            if day is not None and day > now.date():
                departures.append(day)
        return min(departures, default=None)

    async def _async_solar_hours(self) -> dict[datetime, float]:
        """Hourly solar forecast, from the energy platform of the forecast's integration."""
        entity_id = self._config.get(const.CONF_SOLAR_TOMORROW)
        if not entity_id:
            return {}
        from homeassistant.helpers import entity_registry as er
        from homeassistant.loader import async_get_integration

        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None or entry.config_entry_id is None:
            return {}
        try:
            integration = await async_get_integration(self.hass, entry.platform)
            platform = await integration.async_get_platform("energy")
            forecast = await platform.async_get_solar_forecast(self.hass, entry.config_entry_id)
        except Exception:  # noqa: BLE001 - no hourly forecast, no solar window
            _LOGGER.debug("No hourly solar forecast from %s", entry.platform, exc_info=True)
            return {}
        hours: dict[datetime, float] = {}
        for start, wh in ((forecast or {}).get("wh_hours") or {}).items():
            if (when := dt_util.parse_datetime(start)) is not None:
                hours[dt_util.as_local(when)] = wh / 1000
        return hours

    def forecast_temperature(self, day: date) -> float | None:
        """The mean temperature the weather entity forecast for a day, if read."""
        return self._temperatures.get(day)

    async def _async_temperatures(self) -> dict[date, float]:
        """The daily mean temperatures of the weather entity's forecast."""
        entity_id = self._config.get(const.CONF_WEATHER)
        if not entity_id:
            return {}
        now = dt_util.now()
        if self._weather_read is not None and now - self._weather_read < self._weather_kept:
            return self._temperatures
        self._weather_read = now
        try:
            async with asyncio.timeout(WEATHER_TIMEOUT):
                response = await self.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {"entity_id": entity_id, "type": "daily"},
                    blocking=True,
                    return_response=True,
                )
        except Exception as err:  # noqa: BLE001 - no probable colours is a safe default
            self._weather_kept = WEATHER_RETRY
            # Once per outage, and not while Home Assistant starts: the weather
            # integration may not be loaded yet.
            starting = self.hass.state is not CoreState.running
            level = logging.DEBUG if self._weather_failed or starting else logging.WARNING
            self._weather_failed = not starting
            _LOGGER.log(level, "Cannot read the daily forecast of %s: %r", entity_id, err)
            _LOGGER.debug("Daily forecast of %s", entity_id, exc_info=True)
            return self._temperatures
        if self._weather_failed:
            _LOGGER.info("The daily forecast of %s is back", entity_id)
        self._weather_kept = WEATHER_KEPT
        self._weather_failed = False
        entries = []
        for entry in (response or {}).get(entity_id, {}).get("forecast", []):
            when = dt_util.parse_datetime(str(entry.get("datetime", "")))
            if when is not None:
                # Its local day: a forecast given at 23:00 UTC is for the next day in Paris.
                entries.append({**entry, "datetime": dt_util.as_local(when).date().isoformat()})
        self._temperatures = daily_means(entries)
        return self._temperatures

    async def _async_probable(self, inputs: Inputs) -> dict[date, Probable]:
        """The probable colours of the days ahead whose colour is not known."""
        temperatures = await self._async_temperatures()
        net = self._net()
        if not temperatures and not net:
            return {}
        today = tempo_day(inputs.now, self._settings)
        left = self._days_left(inputs)
        reds_left = left["red_left"]
        tomorrow = today + timedelta(days=1)
        if left["days_left_source"] != "count" and inputs.tomorrow is Color.RED:
            # A Tempo integration counts only RTE's colours: not a tomorrow red
            # from the PP signal alone.
            official = read_colors(
                self.hass, None, self._config.get(const.CONF_TOMORROW_COLOR), today
            )
            if official.get(tomorrow, Color.UNKNOWN) is not Color.RED:
                reds_left = max(0, reds_left - 1)
        return probable_days(
            temperatures,
            {today: inputs.today, tomorrow: inputs.tomorrow},
            (self.pp.data or {}) if self.pp is not None else {},
            today,
            reds_left,
            left["white_left"],
            self._settings.forecast_offset_c,
            net=net,
        )

    def read_inputs(self) -> Inputs:
        now = dt_util.now()
        day = tempo_day(now, self._settings)
        colors = read_colors(
            self.hass,
            self._config.get(const.CONF_TODAY_COLOR),
            self._config.get(const.CONF_TOMORROW_COLOR),
            day,
        )
        # Jour Tempo before 1.0.3 gives the next day's colour from midnight: the
        # day in progress keeps the colour it had.
        today = colors.get(day, (self._colors or {}).get(day, self.pp_color(day)))
        # What the meter bills wins over what is announced.
        billed = self._meter_color(now)
        if billed is not Color.UNKNOWN:
            today = billed
        # Until the Tempo colour comes, a PP day is red.
        tomorrow = day + timedelta(days=1)
        return Inputs(
            now=now,
            tomorrow=colors.get(tomorrow, self.pp_color(tomorrow)),
            today=today,
            day_after=self.pp_color(day + timedelta(days=2)),
            prices={
                key: price
                for key, conf in const.CONF_PRICES.items()
                if (price := self._number(conf)) is not None
            },
            solar_tomorrow_kwh=self._number(const.CONF_SOLAR_TOMORROW),
            solar_peak_tomorrow=self._instant(const.CONF_SOLAR_PEAK),
            battery_soc=self._number(const.CONF_BATTERY_SOC),
            car_soc=self._number(const.CONF_CAR_SOC),
            car_plugged=self._plugged(),
            car_target_pct=self._number(const.CONF_CAR_TARGET),
        )

    async def _async_update_data(self) -> Plan:
        colors = await self._async_load_store()
        await self._async_load_hours()
        await self._async_review()
        inputs = replace(
            self.read_inputs(),
            car_daily_kwh=car_daily_use(
                list(self._reviews.values()), self._settings.car_capacity_kwh
            ),
            trip_departure=await self._async_trip(),
            solar_hours=await self._async_solar_hours(),
            load_profile=hourly_profile(self._hours, self._settings.peak_load_days),
        )
        self._remember_today(inputs)
        self._probable = await self._async_probable(inputs)
        self._remember_ahead(inputs)
        peak_load: PeakLoad | None = None
        if self._hours:
            peak_load = peak_load_from_history(self._hours, self._settings, colors, inputs.tomorrow)
        plan = make_plan(replace(inputs, peak_load=peak_load), self._settings)
        self._remember_forecast(inputs, plan)
        if self._reviews:
            today = dt_util.now().date()
            if days := [d for d in self._reviews if d < today]:
                plan.review = self._reviews[max(days)]
            plan.night_review = self._reviews[max(self._reviews)]
            plan.summary = summarize(list(self._reviews.values()))
        # Today's colour is in, once given.
        plan.color_accuracy = color_accuracy(
            self._probable_history,
            self._colors or {},
            tempo_day(inputs.now, self._settings),
            self._settings,
            dt_util.get_default_time_zone(),
        )
        return plan
