"""Announcements of tomorrow's colour: settings and texts."""

from datetime import date, time

from custom_components.tempo_planner.announcements import (
    AnnouncementSettings,
    Channel,
    DaySummary,
    Tomorrow,
    car_to_plug,
    compose,
    compose_summary,
)
from custom_components.tempo_planner.planner import Color

HOURS = {"offpeak_start": time(22, 0), "offpeak_end": time(6, 0)}


def test_red_notification_in_french() -> None:
    tomorrow = Tomorrow(
        Color.RED, shed=["Sapin", "Sèche-serviette", "Chauffe-eau"], car_pct=62, **HOURS
    )
    title, message = compose(tomorrow, "fr", Channel.NOTIFY)
    assert title == "🔴 Jour rouge demain"
    assert message == (
        "Heures pleines de 6 h à 22 h : évite les gros consommateurs."
        " Délestés : Sapin, Sèche-serviette et Chauffe-eau."
        " Voiture à 62 % : pense à la brancher cette nuit."
    )


def test_the_battery_will_not_last() -> None:
    tomorrow = Tomorrow(Color.RED, shortfall_kwh=3.5, shortfall_eur=2.55, **HOURS)
    _, message = compose(tomorrow, "fr", Channel.NOTIFY)
    assert message.endswith(
        " La batterie ne tiendra pas la journée : environ 3,5 kWh du réseau (2,55 €)."
    )
    _, message = compose(tomorrow, "en", Channel.VOICE)
    assert message.endswith(
        " The home battery will not last the whole day:"
        " about 4 kilowatt hours will come from the grid."
    )
    # A blue day: nothing worth saying.
    _, message = compose(Tomorrow(Color.BLUE, shortfall_kwh=3.5, **HOURS), "fr", Channel.NOTIFY)
    assert "batterie" not in message


def test_red_voice_in_french() -> None:
    tomorrow = Tomorrow(Color.RED, shed=["Sapin"], **HOURS)
    _, message = compose(tomorrow, "fr-FR", Channel.VOICE)
    assert message == (
        "Attention, demain est un jour rouge. Évitez les gros consommateurs"
        " entre 6 heures et 22 heures. Seront délestés : Sapin."
    )


def test_white_in_english_with_minutes() -> None:
    tomorrow = Tomorrow(Color.WHITE, offpeak_start=time(22, 30), offpeak_end=time(6, 30))
    title, message = compose(tomorrow, "en", Channel.NOTIFY)
    assert title == "⚪ White day tomorrow"
    assert message == "Middle price: move what you can to the off-peak hours (22:30 to 06:30)."
    _, message = compose(tomorrow, "fr", Channel.NOTIFY)
    assert "(de 22 h 30 à 6 h 30)" in message
    _, message = compose(tomorrow, "fr", Channel.VOICE)
    assert message.startswith("Pour information, demain est un jour blanc.")


def test_unknown_language_is_english() -> None:
    title, _ = compose(Tomorrow(Color.BLUE, **HOURS), "de", Channel.NOTIFY)
    assert title == "🔵 Blue day tomorrow"


def test_car_reminder_on_red_days_under_the_threshold() -> None:
    assert car_to_plug(Color.RED, 62, 80) == 62
    assert car_to_plug(Color.RED, 85, 80) is None
    assert car_to_plug(Color.WHITE, 62, 80) is None
    assert car_to_plug(Color.RED, None, 80) is None
    assert car_to_plug(Color.RED, 62, None) is None


def test_settings_round_trip_and_defaults() -> None:
    default = AnnouncementSettings()
    assert default.notify_colors == [Color.WHITE, Color.RED]
    assert default.voice_time == time(19, 0)
    assert not default.enabled(Channel.NOTIFY)
    assert AnnouncementSettings.from_dict({}) == default

    settings = AnnouncementSettings(
        notify_enabled=True,
        notify_colors=[Color.RED],
        notify_targets=["notify.famille"],
        voice_enabled=True,
        voice_time=time(19, 30),
        tts_entity="tts.google",
        media_players=["media_player.kitchen"],
        car_reminder_pct=None,
        voice_volume=70,
        summary_enabled=True,
        summary_colors=[Color.RED],
    )
    assert AnnouncementSettings.from_dict(settings.to_dict()) == settings
    assert settings.enabled(Channel.NOTIFY) and settings.enabled(Channel.VOICE)
    assert settings.colors(Channel.NOTIFY) == [Color.RED]
    assert settings.summary_due(Color.RED) and not settings.summary_due(Color.WHITE)
    assert not AnnouncementSettings(summary_enabled=True).summary_due(Color.RED)


def test_settings_problems() -> None:
    assert AnnouncementSettings().problems() == []
    settings = AnnouncementSettings(
        notify_enabled=True, voice_enabled=True, tts_entity="media_player.kitchen"
    )
    assert settings.problems() == ["no_notify_target", "tts_not_a_tts_entity", "no_voice_target"]
    assert AnnouncementSettings(notify_targets=["famille"]).problems() == [
        "notify_not_a_notify_service"
    ]

    # The summary goes to the notify targets.
    assert AnnouncementSettings(summary_enabled=True).problems() == ["no_notify_target"]


DAY = {
    "day": "2026-12-07",
    "color": "red",
    "peak_kwh": 14.23,
    "peak_eur": 10.38,
    "offpeak_battery_eur": 0.0,
    "peak_battery_eur": 4.13,
    "peak_solar_eur": 0.19,
    "peak_shed_eur": 0.5,
    "devices": [
        {
            "id": "sensor.fridge",
            "name": "Fridge",
            "parent": None,
            "peak_kwh": 0.5,
            "peak_eur": 0.36,
        },
        {
            "id": "sensor.pump",
            "name": "Heat pump",
            "parent": None,
            "peak_kwh": 10.1,
            "peak_eur": 7.37,
        },
        {
            "id": "sensor.backup",
            "name": "Backup",
            "parent": "sensor.pump",
            "peak_kwh": 2.0,
            "peak_eur": 1.46,
        },
        {"id": "sensor.car", "name": "Car", "parent": None, "peak_kwh": 0.6, "peak_eur": 0.44},
        {"id": "sensor.rack", "name": "Rack", "parent": None, "peak_kwh": 0.05, "peak_eur": 0.04},
        {
            "id": "unidentified",
            "name": "unidentified",
            "parent": None,
            "peak_kwh": 3.0,
            "peak_eur": 2.19,
        },
    ],
}


def test_day_summary_from_the_energy_history() -> None:
    summary = DaySummary.from_day(DAY)
    assert (summary.day, summary.color) == (date(2026, 12, 7), Color.RED)
    assert summary.saved_eur == 4.82
    # The most expensive top devices in the peak hours: no part, no rest, no trace.
    assert summary.top == [("Heat pump", 10.1, 7.37), ("Car", 0.6, 0.44), ("Fridge", 0.5, 0.36)]


def test_summary_in_french_and_english() -> None:
    summary = DaySummary.from_day(DAY, most=2)
    title, message = compose_summary(summary, "fr")
    assert title == "🔴 Jour rouge : 10,38 € en heures pleines"
    assert message == (
        "14,2 kWh du réseau en heures pleines (10,38 €). Économisé : 4,82 €."
        " Plus gros consommateurs (au tarif rouge) : Heat pump 10,1 kWh (7,37 €),"
        " Car 0,6 kWh (0,44 €)."
    )
    quiet = DaySummary(date(2026, 12, 8), Color.WHITE, 3.0, 0.58, 0.0)
    title, message = compose_summary(quiet, "en-GB")
    assert title == "⚪ White day: 0.58 € in peak hours"
    assert message == "3.0 kWh from the grid in peak hours (0.58 €)."
