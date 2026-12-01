"""Total War: Attila unit types, from what the hook reads in the game: no data file is read."""

from __future__ import annotations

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


# The land unit abilities the general can order, from the game's unit_special_abilities and
# special_ability_phase_stat_effects tables. The battle script asks each unit for exactly these keys. Every formation
# is refused while an enemy is close.
ABILITIES = {
    "form_shield_wall": Ability("Shield Wall", "formation", "missile block +25, shield +15"),
    "form_hoplite_phalanx": Ability("Spear Wall", "formation", "bracing x3, +15 against cavalry"),
    "form_pike_wall": Ability("Pike Wall", "formation", "bracing x3, +15 against cavalry"),
    "form_testudo": Ability("Mobile Testudo", "formation", "missile block +55"),
    "form_wedge": Ability("Wedge", "formation", "speed x0.75, charge x1.15, melee attack +10"),
    "form_flying_wedge": Ability("Flying Wedge", "formation", "a wedge-shaped attack formation"),
    "form_diamond": Ability("Diamond", "formation", "speed x0.9, shield +15"),
    "form_shield_screen": Ability("Shield Screen", "stationary", "missile block +35, bracing x4, +15 against cavalry"),
    "form_testudo_defensive": Ability("Stationary Testudo", "stationary", "missile block +55"),
    "form_pike_square": Ability("Square", "stationary", "a close square, fronts to all sides"),
    "rapid_advance": Ability("Rapid Advance", "timed", "speed x1.5", 30, 210),
    "steady_retreat": Ability("Steady", "timed", "speed x0.75, morale +3, better defence", 30, 210),
    "frenzy": Ability("Frenzy", "timed", "melee attack +10", 30, 210),
    "frenzied_charge": Ability("Frenzied Charge", "timed", "stronger charge", 30, 210),
    "frenzied_charge_inf": Ability("Frenzied Charge", "timed", "stronger charge", 30, 210),
    "killing_spree": Ability("Killing Spree", "timed", "more weapon damage", 60, 150),
    "cavalry_counter_tactics": Ability("Cavalry Counter-Tactics", "timed", "more damage against cavalry", 30, 150),
    "headhunt": Ability("Unbreakable", "timed", "morale cannot break", 30, 210),
    "use_the_whip": Ability("Use the Whip", "timed", "better defence and fatigue resistance, then more fatigue",
                            15, 210),
    "precision_shot": Ability("Precision Shot", "timed", "missile damage x1.5", 30, 210),
    "quick_reload": Ability("Barrage", "timed", "shoots more often", 30, 210),
}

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
