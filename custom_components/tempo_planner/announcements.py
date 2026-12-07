"""Announcements of tomorrow's colour: their settings and their texts.

Pure Python, no Home Assistant import: everything here can be tested on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from enum import StrEnum
from typing import Any

from .energy import UNIDENTIFIED
from .planner import Color


class Channel(StrEnum):
    """How an announcement reaches the house."""

    NOTIFY = "notify"
    VOICE = "voice"


def _colors(values: Any, default: list[Color]) -> list[Color]:
    if values is None:
        return list(default)
    return [Color(c) for c in values if c != Color.UNKNOWN]


@dataclass
class AnnouncementSettings:
    """What is announced, when and to whom."""

    notify_enabled: bool = False
    notify_colors: list[Color] = field(default_factory=lambda: [Color.WHITE, Color.RED])
    # notify.* services.
    notify_targets: list[str] = field(default_factory=list)
    voice_enabled: bool = False
    voice_colors: list[Color] = field(default_factory=lambda: [Color.WHITE, Color.RED])
    voice_time: time = time(19, 0)
    tts_entity: str | None = None
    media_players: list[str] = field(default_factory=list)
    # Spoken only when someone is at home (zone.home counts the people in it).
    voice_only_home: bool = True
    # The speakers' volume (%) for the announcement; None: as they are.
    voice_volume: float | None = None
    # On the eve of a red day, the car under this charge (%) is to be plugged in.
    car_reminder_pct: float | None = 80.0
    # At the end of the peak hours, what the day used, to the notify targets.
    summary_enabled: bool = False
    summary_colors: list[Color] = field(default_factory=lambda: [Color.WHITE, Color.RED])

    def colors(self, channel: Channel) -> list[Color]:
        return self.notify_colors if channel is Channel.NOTIFY else self.voice_colors

    def summary_due(self, color: Color) -> bool:
        """Whether a day of `color` is summed up."""
        return self.summary_enabled and bool(self.notify_targets) and color in self.summary_colors

    def enabled(self, channel: Channel) -> bool:
        if channel is Channel.NOTIFY:
            return self.notify_enabled and bool(self.notify_targets)
        return self.voice_enabled and bool(self.tts_entity) and bool(self.media_players)

    def to_dict(self) -> dict[str, Any]:
        return {
            "notify_enabled": self.notify_enabled,
            "notify_colors": [str(c) for c in self.notify_colors],
            "notify_targets": list(self.notify_targets),
            "voice_enabled": self.voice_enabled,
            "voice_colors": [str(c) for c in self.voice_colors],
            "voice_time": self.voice_time.strftime("%H:%M:%S"),
            "tts_entity": self.tts_entity,
            "media_players": list(self.media_players),
            "voice_only_home": self.voice_only_home,
            "voice_volume": self.voice_volume,
            "car_reminder_pct": self.car_reminder_pct,
            "summary_enabled": self.summary_enabled,
            "summary_colors": [str(c) for c in self.summary_colors],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AnnouncementSettings:
        default = cls()
        at = data.get("voice_time")
        return cls(
            notify_enabled=bool(data.get("notify_enabled", default.notify_enabled)),
            notify_colors=_colors(data.get("notify_colors"), default.notify_colors),
            notify_targets=list(data.get("notify_targets") or []),
            voice_enabled=bool(data.get("voice_enabled", default.voice_enabled)),
            voice_colors=_colors(data.get("voice_colors"), default.voice_colors),
            voice_time=time.fromisoformat(at) if at else default.voice_time,
            tts_entity=data.get("tts_entity"),
            media_players=list(data.get("media_players") or []),
            voice_only_home=bool(data.get("voice_only_home", default.voice_only_home)),
            voice_volume=data.get("voice_volume"),
            car_reminder_pct=data.get("car_reminder_pct", default.car_reminder_pct),
            summary_enabled=bool(data.get("summary_enabled", default.summary_enabled)),
            summary_colors=_colors(data.get("summary_colors"), default.summary_colors),
        )

    def problems(self) -> list[str]:
        """What prevents the announcements from working, as translation keys."""
        found = []
        if any(not t.startswith("notify.") for t in self.notify_targets):
            found.append("notify_not_a_notify_service")
        if (self.notify_enabled or self.summary_enabled) and not self.notify_targets:
            found.append("no_notify_target")
        if self.tts_entity and not self.tts_entity.startswith("tts."):
            found.append("tts_not_a_tts_entity")
        if self.voice_enabled and not (self.tts_entity and self.media_players):
            found.append("no_voice_target")
        return found


@dataclass(frozen=True)
class Tomorrow:
    """What an announcement says about the next Tempo day."""

    color: Color
    offpeak_start: time
    offpeak_end: time
    # The appliances shed tomorrow, by name.
    shed: list[str] = field(default_factory=list)
    # The car's charge (%), when it is to be plugged in tonight.
    car_pct: float | None = None
    # Peak hours the full home battery will not cover (kWh), and their price.
    shortfall_kwh: float = 0.0
    shortfall_eur: float = 0.0
    # RTE signals the day after as a PP day: red too.
    day_after_red: bool = False


@dataclass(frozen=True)
class DaySummary:
    """What a Tempo day used in its peak hours, and what was saved."""

    day: date
    color: Color
    # Drawn from the grid in the peak hours, and its price.
    peak_kwh: float
    peak_eur: float
    # What solar, the battery and the shedding saved over the day.
    saved_eur: float
    # The devices that used the most in the peak hours: name, kWh, value.
    top: list[tuple[str, float, float]] = field(default_factory=list)

    @classmethod
    def from_day(cls, data: dict[str, Any], most: int = 3) -> DaySummary:
        """From a day of the energy history, with its devices."""
        devices = [
            d
            for d in data.get("devices", [])
            if d.get("parent") is None and d.get("id") != UNIDENTIFIED and d["peak_kwh"] >= 0.1
        ]
        devices.sort(key=lambda d: (-d["peak_eur"], -d["peak_kwh"]))
        return cls(
            day=date.fromisoformat(data["day"]),
            color=Color(data["color"]),
            peak_kwh=data["peak_kwh"],
            peak_eur=data["peak_eur"],
            saved_eur=sum(
                data.get(f"{period}_{name}_eur", 0.0)
                for period in ("offpeak", "peak")
                for name in ("solar", "battery", "shed")
            ),
            top=[(d["name"], d["peak_kwh"], d["peak_eur"]) for d in devices[:most]],
        )


def car_to_plug(color: Color, car_pct: float | None, threshold: float | None) -> float | None:
    """The car's charge when it must be reminded, None otherwise."""
    if color is not Color.RED or car_pct is None or threshold is None:
        return None
    return car_pct if car_pct < threshold else None


_TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "title_blue": "🔵 Blue day tomorrow",
        "title_white": "⚪ White day tomorrow",
        "title_red": "🔴 Red day tomorrow",
        "notify_blue": "Low price all day.",
        "notify_white": "Middle price: move what you can to the off-peak hours ({start} to {end}).",
        "notify_red": "Peak hours from {end} to {start}: avoid the big loads.",
        "notify_shed": " Shed: {names}.",
        "notify_car": " Car at {pct} %: plug it in tonight.",
        "voice_blue": "Tomorrow is a blue day.",
        "voice_white": "For your information, tomorrow is a white day."
        " Move what you can to the off-peak hours.",
        "voice_red": "Warning, tomorrow is a red day."
        " Avoid the big loads between {end} and {start}.",
        "voice_shed": " Shed tomorrow: {names}.",
        "voice_car": " The car is at {pct} percent, plug it in tonight.",
        "notify_shortfall": " The battery will not last the day: about {kwh} kWh from the grid"
        " ({eur}).",
        "voice_shortfall": " The home battery will not last the whole day:"
        " about {kwh} kilowatt hours will come from the grid.",
        "notify_day_after": " The day after: a red day, signalled by RTE.",
        "voice_day_after": " The day after tomorrow will be a red day.",
        "title_pp": "🔴 Red day on {day}",
        "notify_pp": "RTE signals a peak day: peak hours from {end} to {start} at the red price.",
        "title_summary": "{dot} {color} day: {eur} in peak hours",
        "summary": "{kwh} kWh from the grid in peak hours ({eur}).",
        "summary_saved": " Saved: {eur}.",
        "summary_top": " Used the most (at the {color} price): {devices}.",
        "summary_device": "{name} {kwh} kWh ({eur})",
        "blue": "blue",
        "white": "white",
        "red": "red",
        "and": "and",
    },
    "fr": {
        "title_blue": "🔵 Jour bleu demain",
        "title_white": "⚪ Jour blanc demain",
        "title_red": "🔴 Jour rouge demain",
        "notify_blue": "Tarif bas toute la journée.",
        "notify_white": "Tarif intermédiaire : décale ce qui peut l'être en heures creuses"
        " (de {start} à {end}).",
        "notify_red": "Heures pleines de {end} à {start} : évite les gros consommateurs.",
        "notify_shed": " Délestés : {names}.",
        "notify_car": " Voiture à {pct} % : pense à la brancher cette nuit.",
        "voice_blue": "Demain est un jour bleu.",
        "voice_white": "Pour information, demain est un jour blanc."
        " Décalez ce qui peut l'être en heures creuses.",
        "voice_red": "Attention, demain est un jour rouge."
        " Évitez les gros consommateurs entre {end} et {start}.",
        "voice_shed": " Seront délestés : {names}.",
        "voice_car": " La voiture est à {pct} pour cent, pensez à la brancher cette nuit.",
        "notify_shortfall": " La batterie ne tiendra pas la journée : environ {kwh} kWh"
        " du réseau ({eur}).",
        "voice_shortfall": " La batterie ne tiendra pas toute la journée :"
        " environ {kwh} kilowattheures viendront du réseau.",
        "notify_day_after": " Après-demain : jour rouge, signalé par RTE.",
        "voice_day_after": " Après-demain sera un jour rouge.",
        "title_pp": "🔴 Jour rouge {day}",
        "notify_pp": "RTE signale un jour de pointe : heures pleines de {end} à {start}"
        " au tarif rouge.",
        "title_summary": "{dot} Jour {color} : {eur} en heures pleines",
        "summary": "{kwh} kWh du réseau en heures pleines ({eur}).",
        "summary_saved": " Économisé : {eur}.",
        "summary_top": " Plus gros consommateurs (au tarif {color}) : {devices}.",
        "summary_device": "{name} {kwh} kWh ({eur})",
        "blue": "bleu",
        "white": "blanc",
        "red": "rouge",
        "and": "et",
    },
}


_WEEKDAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
}


def _language(language: str) -> str:
    lang = language.split("-")[0]
    return lang if lang in _TEXTS else "en"


def _clock(at: time, language: str, voice: bool) -> str:
    if language == "fr":
        if voice:
            return f"{at.hour} heures {at.minute}" if at.minute else f"{at.hour} heures"
        return f"{at.hour} h {at.minute:02d}" if at.minute else f"{at.hour} h"
    return at.strftime("%H:%M")


def _names(names: list[str], word: str) -> str:
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} {word} {names[-1]}"


def compose(tomorrow: Tomorrow, language: str, channel: Channel) -> tuple[str, str]:
    """The title and the message announcing tomorrow, in the house's language."""
    lang = _language(language)
    texts = _TEXTS[lang]
    color = tomorrow.color if tomorrow.color is not Color.UNKNOWN else Color.WHITE
    voice = channel is Channel.VOICE
    prefix = "voice" if voice else "notify"
    hours = {
        "start": _clock(tomorrow.offpeak_start, lang, voice),
        "end": _clock(tomorrow.offpeak_end, lang, voice),
    }
    message = texts[f"{prefix}_{color}"].format(**hours)
    if tomorrow.shed:
        message += texts[f"{prefix}_shed"].format(names=_names(tomorrow.shed, texts["and"]))
    if tomorrow.car_pct is not None:
        message += texts[f"{prefix}_car"].format(pct=round(tomorrow.car_pct))
    if tomorrow.shortfall_kwh > 0 and color is not Color.BLUE:
        kwh = f"{round(tomorrow.shortfall_kwh):d}" if voice else f"{tomorrow.shortfall_kwh:.1f}"
        eur = f"{tomorrow.shortfall_eur:.2f} €"
        if lang == "fr":
            kwh, eur = kwh.replace(".", ","), eur.replace(".", ",")
        message += texts[f"{prefix}_shortfall"].format(kwh=kwh, eur=eur)
    if tomorrow.day_after_red:
        message += texts[f"{prefix}_day_after"]
    return texts[f"title_{color}"], message


def compose_pp(day: date, offpeak_start: time, offpeak_end: time, language: str) -> tuple[str, str]:
    """The title and the notification of a red day RTE signals two days ahead."""
    lang = _language(language)
    texts = _TEXTS[lang]
    title = texts["title_pp"].format(day=_WEEKDAYS[lang][day.weekday()])
    message = texts["notify_pp"].format(
        start=_clock(offpeak_start, lang, False), end=_clock(offpeak_end, lang, False)
    )
    return title, message


_DOTS = {Color.BLUE: "🔵", Color.WHITE: "⚪", Color.RED: "🔴"}


def compose_summary(summary: DaySummary, language: str) -> tuple[str, str]:
    """The title and the notification summing up a day's peak hours."""
    lang = _language(language)
    texts = _TEXTS[lang]

    def number(value: float, digits: int) -> str:
        text = f"{value:.{digits}f}"
        return text.replace(".", ",") if lang == "fr" else text

    def eur(value: float) -> str:
        return f"{number(value, 2)} €"

    color = summary.color if summary.color is not Color.UNKNOWN else Color.WHITE
    name = texts[str(color)]
    title = texts["title_summary"].format(
        dot=_DOTS[color],
        color=name if lang == "fr" else name.capitalize(),
        eur=eur(summary.peak_eur),
    )
    message = texts["summary"].format(kwh=number(summary.peak_kwh, 1), eur=eur(summary.peak_eur))
    if summary.saved_eur >= 0.005:
        message += texts["summary_saved"].format(eur=eur(summary.saved_eur))
    if summary.top:
        devices = [
            texts["summary_device"].format(name=n, kwh=number(kwh, 1), eur=eur(value))
            for n, kwh, value in summary.top
        ]
        message += texts["summary_top"].format(color=name, devices=", ".join(devices))
    return title, message
