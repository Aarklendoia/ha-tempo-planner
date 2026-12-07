"""The colours the Tempo integrations give, each with the Tempo day it is for."""

from __future__ import annotations

import contextlib
from datetime import date, timedelta
from typing import Any

from homeassistant.core import HomeAssistant

from .planner import Color, parse_color


def dated_color(value: str | None, day: Any, default: date) -> tuple[date, Color]:
    """A colour and the Tempo day it is for.

    Jour Tempo names that day in a `date` attribute, and it moves to the next
    day at midnight, not at 6:00; RTE Tempo names none and moves at 6:00, so its
    colour is for `default`.
    """
    when = default
    if isinstance(day, str):
        with contextlib.suppress(ValueError):
            when = date.fromisoformat(day)
    return when, parse_color(value)


def read_colors(
    hass: HomeAssistant, today_entity: str | None, tomorrow_entity: str | None, day: date
) -> dict[date, Color]:
    """The known colours of the colour entities, by Tempo day; `day` is the one in progress."""
    found: dict[date, Color] = {}
    for entity_id, default in ((today_entity, day), (tomorrow_entity, day + timedelta(days=1))):
        state = hass.states.get(entity_id) if entity_id else None
        if state is None:
            continue
        when, color = dated_color(state.state, state.attributes.get("date"), default)
        if color is not Color.UNKNOWN:
            found.setdefault(when, color)
    return found
