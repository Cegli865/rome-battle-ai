"""Total War: Attila unit types, from what the hook reads in the game, and the abilities the general can order."""

from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple

# Missile ranges the hook reads from the game, by unit type.
GAME_RANGES: dict[str, float] = {}

ATTILA_CLASSES = {
    "inf_mel": "melee infantry", "inf_spr": "spear infantry", "inf_pik": "pike infantry",
    "inf_mis": "missile infantry", "cav_mel": "melee cavalry", "cav_shk": "shock cavalry",
    "cav_mis": "missile cavalry", "art_fld": "field artillery", "art_fix": "fixed artillery",
    "art_siege": "siege artillery",
}


class Ability(NamedTuple):
    name: str  # as the unit card names it
    kind: str  # "formation": on until switched off, the unit moves in it; "stationary": a formation the unit cannot
    # move in; "timed": on for active_s, then ready again recharge_s after it ends
    effect: str
    active_s: float | None = None
    recharge_s: float | None = None


KINDS = ("formation", "stationary", "timed")
ABILITY_FILE = Path(__file__).resolve().parent / "data" / "attila_abilities.json"


def _read_abilities(path: Path) -> dict[str, Ability]:
    out = {}
    for key, entry in json.loads(path.read_text(encoding="utf-8")).items():
        a = Ability(**entry)
        if a.kind not in KINDS or (a.kind == "timed") != (a.active_s is not None) \
                or (a.active_s is None) != (a.recharge_s is None):
            raise ValueError(f"{path}: {key}: a timed ability needs active_s and recharge_s, a formation neither, "
                             f"and kind is one of {KINDS}")
        out[key] = a
    return out


# The land unit abilities the general can order, from the game's unit_special_abilities and
# special_ability_phase_stat_effects tables. The server sends their keys to the battle script, which asks each unit
# for exactly these. Every formation is refused while an enemy is close.
ABILITIES = _read_abilities(ABILITY_FILE)


def add_abilities(path: Path) -> None:
    """A modded game's abilities: the file's entries add to or replace the default ones."""
    ABILITIES.update(_read_abilities(path))


# The engine's code for the formation in use (the hook's special_formation), where known.
FORMATION_CODES = {2: "form_diamond", 6: "form_hoplite_phalanx", 7: "form_shield_screen", 10: "form_wedge"}


def describe_type(game_class: str | None) -> str | None:
    return ATTILA_CLASSES.get(game_class, game_class)


def describe_abilities(keys) -> str:
    out = []
    for k in keys or ():
        a = ABILITIES.get(k)
        if a is None:
            continue
        if a.kind == "timed":
            when = f"lasts {a.active_s:.0f} s, ready again {a.recharge_s:.0f} s after it ends"
        else:
            when = "formation, moves in it" if a.kind == "formation" else "formation, CANNOT MOVE in it"
        out.append(f"{k} ({a.name}: {a.effect}; {when})")
    return "; ".join(out)


def _formations(u) -> list[str]:
    return [k for k in u.abilities or () if k in ABILITIES and ABILITIES[k].kind != "timed"]


def ability_on(u, last_ordered: str | None = None) -> str | None:
    """The key of the unit's active ability. The game shows only that one is active and which formation is in use,
    so when the unit has two candidates, the one the server last ordered is taken; None when it stays unclear."""
    if not u.ability_active:
        return None
    if u.special_formation:
        candidates = _formations(u)
        known = FORMATION_CODES.get(u.special_formation)
        if known in candidates:
            return known
    else:
        candidates = [k for k in u.abilities or () if k in ABILITIES and ABILITIES[k].kind == "timed"]
    if len(candidates) == 1:
        return candidates[0]
    return last_ordered if last_ordered in candidates else None


def stationary(u, last_ordered: str | None = None) -> bool:
    """Whether the unit stands in a formation it cannot move in."""
    key = ability_on(u, last_ordered)
    return key is not None and ABILITIES[key].kind == "stationary"
