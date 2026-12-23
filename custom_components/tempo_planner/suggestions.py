"""Proposals to drive what was only observed, once the house is learnt enough.

The preheat and the early return start in observation: they tell what they
would do. Once learning has taught what each one stands on, Tempo Planner
proposes, once, to let it drive; a notification with a button does it at once.

Pure Python, no Home Assistant import: everything here can be tested on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .house_model import MIN_SAMPLES, HouseModel


class Suggestion(StrEnum):
    """What may now drive."""

    PREHEAT = "preheat"
    EARLY = "early"


@dataclass(frozen=True)
class Observed:
    """What is enabled, and only observed."""

    # Learning on: without it, nothing is learnt to stand on.
    learning: bool
    # The preheat on, in observation, with thermostats to drive.
    preheat_observed: bool
    # The early return on, in observation, with appliances to bring back.
    early_observed: bool
    # The heating is among the appliances brought back early: its power then counts.
    heating_early: bool


def ready(observed: Observed, model: HouseModel) -> list[Suggestion]:
    """What has learnt enough to drive, and only observes."""
    if not observed.learning:
        return []
    found = []
    # The preheat stands on how fast the house cools and how fast it warms.
    if (
        observed.preheat_observed
        and model.cooling_k.usable is not None
        and model.rate.usable is not None
    ):
        found.append(Suggestion.PREHEAT)
    # The early return on the evening's base load, and the heating's own power.
    if (
        observed.early_observed
        and model.evenings >= MIN_SAMPLES
        and (not observed.heating_early or model.draw.usable is not None)
    ):
        found.append(Suggestion.EARLY)
    return found


_TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "title_preheat": "🌡️ The preheat can drive",
        "preheat": "Tempo Planner has learnt how the house cools ({cooling} samples) and"
        " warms up ({rate} °C an hour). The preheat can now set the thermostats itself"
        " the night before a shed day, instead of only telling what it would do.",
        "title_early": "🔋 The early return can drive",
        "early": "Tempo Planner has learnt the evening's base load ({evenings} evenings).",
        "early_draw": " The heating draws about {kw} kW once relaunched.",
        "early_end": " The early return can now bring the appliances back on the battery"
        " itself, instead of only telling what it would do.",
        "panel": " Turn it on in the Tempo Planner panel.",
        "accept": "Turn on",
        "decline": "No thanks",
        "title_done_preheat": "🌡️ Preheat on",
        "done_preheat": "The preheat will set the thermostats from the night before the next"
        " shed day. Back to observation in the panel's settings.",
        "title_done_early": "🔋 Early return on",
        "done_early": "The early return will bring the appliances back on the battery from the"
        " next shed evening. Back to observation in the panel's settings.",
    },
    "fr": {
        "title_preheat": "🌡️ La préchauffe peut piloter",
        "preheat": "Tempo Planner a appris comment la maison refroidit ({cooling} mesures) et"
        " se réchauffe ({rate} °C par heure). La préchauffe peut maintenant régler les"
        " thermostats elle-même la veille d'un jour délesté, au lieu de dire seulement ce"
        " qu'elle ferait.",
        "title_early": "🔋 La reprise anticipée peut piloter",
        "early": "Tempo Planner a appris la consommation de fond du soir ({evenings} soirs).",
        "early_draw": " Le chauffage relancé tire environ {kw} kW.",
        "early_end": " La reprise anticipée peut maintenant rallumer elle-même les appareils"
        " sur la batterie, au lieu de dire seulement ce qu'elle ferait.",
        "panel": " À activer dans le panneau Tempo Planner.",
        "accept": "Activer",
        "decline": "Non merci",
        "title_done_preheat": "🌡️ Préchauffe activée",
        "done_preheat": "La préchauffe réglera les thermostats dès la veille du prochain jour"
        " délesté. Retour à l'observation dans les réglages du panneau.",
        "title_done_early": "🔋 Reprise anticipée activée",
        "done_early": "La reprise anticipée rallumera les appareils sur la batterie dès la"
        " prochaine soirée délestée. Retour à l'observation dans les réglages du panneau.",
    },
}


def _language(language: str) -> str:
    lang = language.split("-")[0]
    return lang if lang in _TEXTS else "en"


def texts(language: str) -> dict[str, str]:
    return _TEXTS[_language(language)]


def compose(
    suggestion: Suggestion, model: HouseModel, language: str, draw_kw: float | None = None
) -> tuple[str, str]:
    """The title and the message proposing to drive."""
    lang = _language(language)
    words = _TEXTS[lang]

    def number(value: float) -> str:
        text = f"{value:.1f}"
        return text.replace(".", ",") if lang == "fr" else text

    if suggestion is Suggestion.PREHEAT:
        rate = model.rate.usable or 0.0
        message = words["preheat"].format(cooling=model.cooling_k.samples, rate=number(rate))
    else:
        message = words["early"].format(evenings=model.evenings)
        if draw_kw is not None:
            message += words["early_draw"].format(kw=number(draw_kw))
        message += words["early_end"]
    return words[f"title_{suggestion}"], message


def compose_done(suggestion: Suggestion, language: str) -> tuple[str, str]:
    """The title and the message once it drives."""
    words = texts(language)
    return words[f"title_done_{suggestion}"], words[f"done_{suggestion}"]
