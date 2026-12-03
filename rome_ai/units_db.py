"""Unit types for the general, for the game of the battle: Rome's data file or what the Attila hook reads.

The game is set from the hook's hello (set_game). One server serves one game at a time.
"""

from __future__ import annotations

from . import units_attila, units_rome

GAME = "rome-remastered"


def set_game(game: str) -> None:
    global GAME
    GAME = game


def _attila() -> bool:
    return GAME == "attila"


DEFAULT_FILE_SPACING = {"infantry": 1.2, "missile": 1.6, "cavalry": 2.4, "general": 2.4, "siege": 6.0, "other": 1.2}


def file_spacing(name: str, category: str) -> float:
    """Metres per man across the front."""
    spacing = None if _attila() else units_rome.file_spacing(name)
    return spacing if spacing is not None else DEFAULT_FILE_SPACING.get(category, 1.2)


def machines(u) -> int | None:
    """The machines an artillery unit has left; None in Attila, whose script sends no count."""
    return None if _attila() else u.engines


def missile_range(name: str) -> float | None:
    """Range of the unit type's missile weapon in metres, None if it has none."""
    return units_attila.GAME_RANGES.get(name) if _attila() else units_rome.missile_range(name)


def frontage_m(u) -> float | None:
    """Width of the unit's front in metres, from the game's current formation width."""
    if getattr(u, "width_m", None):
        return u.width_m
    if not getattr(u, "width_men", 0):
        return None
    return u.width_men * file_spacing(u.name, u.category)


def line_gaps(units, facing_deg: float | None = None) -> list[str]:
    """Gaps between neighbouring units of a group standing side by side: along the front, edge to edge, and units
    standing out of line (in front of / behind their neighbours)."""
    import math

    us = [u for u in units if frontage_m(u)]
    if len(us) < 2:
        return []
    if facing_deg is None:  # mean heading of the units
        sx = sum(math.sin(math.radians(u.heading)) for u in us)
        sy = sum(math.cos(math.radians(u.heading)) for u in us)
        facing_deg = math.degrees(math.atan2(sx, sy))
    fx, fy = math.sin(math.radians(facing_deg)), math.cos(math.radians(facing_deg))
    rx, ry = fy, -fx
    us.sort(key=lambda u: u.x * rx + u.y * ry)
    out = []
    for a, b in zip(us, us[1:]):
        along = (b.x - a.x) * rx + (b.y - a.y) * ry
        gap = along - (frontage_m(a) + frontage_m(b)) / 2
        depth = (b.x - a.x) * fx + (b.y - a.y) * fy
        if gap > 5:
            out.append(f"#{a.id}-#{b.id} gap {gap:.0f}m")
        elif gap < -5 and abs(depth) < 10:
            out.append(f"#{a.id}-#{b.id} overlap {-gap:.0f}m")
        if abs(depth) > 15:
            out.append(f"#{b.id} {abs(depth):.0f}m {'ahead of' if depth > 0 else 'behind'} #{a.id}")
    return out


def describe_battle_units(units) -> str:
    """One line per unit type present in the battle (both sides)."""
    seen: dict[str, str] = {}
    speeds: dict[str, tuple[float, float, float]] = {}
    siege: set[str] = set()
    for u in units:
        if u.name not in seen:
            if _attila():
                seen[u.name] = units_attila.describe_type(getattr(u, "game_class", None)) or "no data"
                abilities = units_attila.describe_abilities(getattr(u, "abilities", None))
                if abilities:
                    seen[u.name] += f"; abilities: {abilities}"
            else:
                seen[u.name] = units_rome.describe_type(u.name) or "no data"
        if u.category == "siege":
            siege.add(u.name)
        if getattr(u, "run_speed", 0) > 0 and not _attila():  # Attila's are the fastest seen so far: too low at the start
            speeds.setdefault(u.name, (u.walk_speed, u.run_speed, getattr(u, "charge_speed", 0.0)))
    if not seen:
        return ""
    for name, (walk, run, charge) in speeds.items():
        sp = f"walk {walk:.1f} m/s, RUN {run:.1f} m/s (100 m in {100 / run:.0f} s running)" + (
            f", CHARGE {charge:.1f} m/s" if charge > 0 else "")
        if name in siege:  # the game's speeds are the crew's; the machines are pushed very slowly
            seen[name] += f"; speed: very slow while it moves with its machines (about 0.5 m/s, pushed by the " \
                           f"crew); only the crew on foot, once the machines are gone or left behind: {sp}"
        else:
            seen[name] += f"; speed {sp}"
    return "UNIT TYPES IN THIS BATTLE (from the game's data; speeds are top speeds on open flat ground - " \
           "use them to judge how soon enemy units can reach a point and who can catch whom; CHARGE is the speed " \
           "of the last dash into the enemy):\n" + "\n".join(
        f"  {name}: {d}" for name, d in sorted(seen.items()))
