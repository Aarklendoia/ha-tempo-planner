"""The colours the Tempo integrations give, each with the Tempo day it is for."""

from __future__ import annotations

import contextlib
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant

from .planner import Color, Settings, parse_color

# The meter's tariff periods, (colour, off-peak), as the Teleinfo integration
# names them and as the meter itself writes them (PTEC).
_PERIODS = {
    name: (color, offpeak)
    for color, letter in ((Color.BLUE, "b"), (Color.WHITE, "w"), (Color.RED, "r"))
    for offpeak, period, code in ((True, "off_peak", "hc"), (False, "peak", "hp"))
    for name in (f"{period}_{color}_day", f"{code}j{letter}")
}


def dated_color(value: str | None, day: Any, default: date) -> tuple[date, Color]:
    """A colour and the Tempo day it is for.

    Jour Tempo names that day in a `date` attribute: it moves to the next day at
    6:00 since its 1.0.3, at midnight before. RTE Tempo names none and moves at
    6:00, so its colour is for `default`.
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


def meter_color(
    hass: HomeAssistant, period_entity: str | None, settings: Settings, now: datetime
) -> Color:
    """The colour the meter bills, for the Tempo day in progress.

    Its clock is not Home Assistant's: around the end of the off-peak hours, a
    period that does not match the time is another Tempo day's, and is ignored.
    """
    state = hass.states.get(period_entity) if period_entity else None
    color, offpeak = _PERIODS.get(state.state.strip().lower() if state else "", (None, False))
    if color is None:
        return Color.UNKNOWN
    clock = now.time()
    if offpeak and settings.offpeak_end <= clock < settings.offpeak_start:
        return Color.UNKNOWN
    if not offpeak and clock < settings.offpeak_end:
        return Color.UNKNOWN
    return color
