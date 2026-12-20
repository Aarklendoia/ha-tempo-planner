"""The families of uses the Energy dashboard's devices are sorted into.

Guessed from a device's name, in French or English; corrected in the panel.
"""

from __future__ import annotations

from enum import StrEnum
import re
from typing import Any
import unicodedata

from .energy import Device


class Family(StrEnum):
    """What a device is used for, in the order the panel shows and colours them."""

    KITCHEN = "kitchen"
    HEATING = "heating"
    LAUNDRY = "laundry"
    LEISURE = "leisure"
    OFFICE = "office"
    VEHICLE = "vehicle"
    OTHER = "other"


# Starts of words, without accents nor punctuation; "=" for a whole word. The
# first family that matches wins, so the narrow names come before the broad ones.
_WORDS: tuple[tuple[Family, tuple[str, ...]], ...] = (
    (
        Family.KITCHEN,
        (
            "lave vaisselle",
            "dishwasher",
            "plaque",
            "=four",
            "micro onde",
            "microwave",
            "refrigerateur",
            "frigo",
            "fridge",
            "congelateur",
            "freezer",
            "hotte",
            "bouilloire",
            "kettle",
            "cafetiere",
            "machine a cafe",
            "coffee",
            "grille pain",
            "toaster",
            "induction",
            "oven",
            "=hob",
            "cooktop",
            "cuisiniere",
            "cave a vin",
        ),
    ),
    (
        Family.LAUNDRY,
        (
            "lave linge",
            "seche linge",
            "machine a laver",
            "washing",
            "washer",
            "dryer",
            "tumble",
            "fer a repasser",
        ),
    ),
    (
        Family.VEHICLE,
        (
            "voiture",
            "vehicule",
            "borne",
            "wallbox",
            "=car",
            "=ev",
            "ev charger",
            "velo electrique",
            "trottinette",
        ),
    ),
    (
        Family.HEATING,
        (
            "chauff",
            "radiateur",
            "seche serviette",
            "clim",
            "pompe a chaleur",
            "=pac",
            "t one",
            "ballon",
            "eau chaude",
            "cumulus",
            "thermodynamique",
            "poele",
            "heat",
            "hot water",
            "water heater",
            "boiler",
            "radiator",
            "towel",
            "hvac",
            "air condition",
        ),
    ),
    (
        Family.LEISURE,
        (
            "televis",
            "=tele",
            "=tv",
            "barre de son",
            "soundbar",
            "caisson",
            "subwoofer",
            "enceinte",
            "speaker",
            "nintendo",
            "xbox",
            "playstation",
            "=ps4",
            "=ps5",
            "console",
            "home cinema",
            "hi fi",
            "=hifi",
            "videoprojecteur",
            "projector",
        ),
    ),
    (
        Family.OFFICE,
        (
            "ordinateur",
            "computer",
            "laptop",
            "=pc",
            "ecran",
            "monitor",
            "imprimante",
            "printer",
            "reseau",
            "network",
            "routeur",
            "router",
            "switch",
            "=nas",
            "serveur",
            "server",
            "=box",
            "freebox",
            "livebox",
            "bureau",
        ),
    ),
)


def _plain(name: str) -> str:
    """The name's words, lower case, without accents nor punctuation."""
    letters = unicodedata.normalize("NFKD", name.lower())
    return " ".join(
        re.findall(r"[a-z0-9]+", "".join(c for c in letters if not unicodedata.combining(c)))
    )


def guess(name: str) -> Family:
    """The family a device's name tells."""
    words = f" {_plain(name)} "
    for family, starts in _WORDS:
        for start in starts:
            if (f" {start[1:]} " if start.startswith("=") else f" {start}") in words:
                return family
    return Family.OTHER


def described(devices: list[Device], chosen: dict[str, Any]) -> list[dict[str, Any]]:
    """The devices that count by themselves, each with its family: as chosen, else guessed.

    Not those within another device, already counted with it.
    """
    known = {d.id for d in devices}
    families = set(Family)
    return [
        {
            "id": d.id,
            "name": d.name,
            "family": str(found if (found := chosen.get(d.id)) in families else guess(d.name)),
        }
        for d in devices
        if d.parent not in known
    ]


def to_keep(
    devices: list[Device], chosen: dict[str, str], before: dict[str, Any]
) -> dict[str, str]:
    """The choices worth keeping: those that differ from the guess.

    The choices made for devices no longer there are kept, should they come back.
    """
    names = {d.id: d.name for d in devices}
    merged = {**before, **chosen}
    return {
        device: str(family)
        for device, family in merged.items()
        if device not in names or family != guess(names[device])
    }
