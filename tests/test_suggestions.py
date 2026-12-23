"""When driving what was only observed is proposed, and how."""

from custom_components.tempo_planner.house_model import HouseModel, Learnt
from custom_components.tempo_planner.suggestions import (
    Observed,
    Suggestion,
    compose,
    compose_done,
    ready,
)

LEARNT = HouseModel(
    cooling_k=Learnt(0.02, 6),
    rate=Learnt(1.5, 7),
    draw=Learnt(2.2, 6),
    evening={17: 0.5},
    evenings=6,
)


def observed(**changes) -> Observed:
    values = {
        "learning": True,
        "preheat_observed": True,
        "early_observed": True,
        "heating_early": True,
        **changes,
    }
    return Observed(**values)


def test_both_once_learnt() -> None:
    assert ready(observed(), LEARNT) == [Suggestion.PREHEAT, Suggestion.EARLY]


def test_nothing_without_learning_or_observation() -> None:
    assert ready(observed(learning=False), LEARNT) == []
    assert ready(observed(preheat_observed=False, early_observed=False), LEARNT) == []


def test_not_before_enough_samples() -> None:
    assert ready(observed(), HouseModel()) == []
    # How fast it warms not known yet: no preheat.
    few = HouseModel(cooling_k=Learnt(0.02, 6), rate=Learnt(1.5, 4), evenings=6)
    assert ready(observed(heating_early=False), few) == [Suggestion.EARLY]
    # The heating comes back early: its power must be learnt too.
    assert ready(observed(), few) == []


def test_texts_in_french() -> None:
    title, message = compose(Suggestion.PREHEAT, LEARNT, "fr")
    assert title == "🌡️ La préchauffe peut piloter"
    assert "6 mesures" in message
    assert "1,5 °C par heure" in message
    _, message = compose(Suggestion.EARLY, LEARNT, "fr-FR", draw_kw=2.25)
    assert "6 soirs" in message
    assert "environ 2,2 kW" in message
    assert compose_done(Suggestion.EARLY, "de")[0] == "🔋 Early return on"
