"""Total War: Attila unit types, from what the hook reads in the game: no data file is read."""

from __future__ import annotations

# Missile ranges the hook reads from the game, by unit type.
GAME_RANGES: dict[str, float] = {}

ATTILA_CLASSES = {
    "inf_mel": "melee infantry", "inf_spr": "spear infantry", "inf_pik": "pike infantry",
    "inf_mis": "missile infantry", "cav_mel": "melee cavalry", "cav_shk": "shock cavalry",
    "cav_mis": "missile cavalry", "art_fld": "field artillery", "art_fix": "fixed artillery",
    "art_siege": "siege artillery",
}


def describe_type(game_class: str | None) -> str | None:
    return ATTILA_CLASSES.get(game_class, game_class)
