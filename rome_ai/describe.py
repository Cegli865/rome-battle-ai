"""Turn raw battle state into compact text an LLM can reason about.

LLMs are bad at raw coordinate geometry, so besides positions we give
relative facts: which side of our line an enemy is on, distances to the
nearest threat, and per-unit condition in words.
"""

from __future__ import annotations

import math

from . import units_attila
from .geometry import SURROUNDED_M, alive, bearing, can_rally, centroid, compass, dist, nearest, surrounded
from .protocol import BattleStart, State, Unit


UNDER_FIRE_NO_ENEMY_WITHIN = 40.0  # m; losses with no enemy this close = missiles or artillery
# BattleStart.battle_type is the game's conflict type: SuccessfulAmbush, FailedAmbush, Normal, Siege, SallyBesieger,
# Naval, Withdraw (in that order; seen in logs: 0 ambush, 2 field battle, 3 siege, 4 sally)
BATTLE_SUCCESSFUL_AMBUSH = 0
MOVING_MPS = 0.7  # slower than this counts as standing
LEVEL_M = 3.0  # armies whose mean heights differ by less stand about level
FLAT_SLOPE = 0.02  # a fitted rise below 2 m in 100 m is about flat
FAR_M = 300.0  # Attila: enemy units this far from all of ours that stand or move together share one line
TOGETHER_M = 60.0
SAME_COURSE_DEG = 30.0


_CAT = {"infantry": "inf", "cavalry": "cav", "missile": "msl", "siege": "art", "general": "GENERAL", "other": "oth"}
_CLS = {"heavy": "hvy", "light": "lgt", "missile": "msl", "spearmen": "spear", "skirmish": "skrm", "other": ""}


# the game's special ability types (UNIT 0x21fc1c0; names -> type in 0x1b3b580); 4 drop_engines is not sent
ABILITY_NAMES = {1: "testudo", 2: "phalanx", 3: "wedge", 5: "flaming ammo", 6: "warcry", 7: "druid chant",
                 8: "curse", 9: "berserk", 10: "rally", 11: "kill elephants", 12: "move and shoot",
                 13: "cantabrian circle", 14: "shield wall", 15: "stealth", 16: "feigned rout", 17: "schiltrom"}

def _cond(u: Unit, lost: int = 0, nearest_foe_m: float = 1e9, stuck: bool = False,
          goal: tuple[float, float] | None = None, velocity: tuple[float, float] | None = None) -> str:
    """Compact condition: '80/80 m90' + only what is notable."""
    from .units_db import machines

    parts = [f"{u.soldiers}/{u.max_soldiers} m{u.morale * 100:.0f}" + (f" {u.morale_state}" if u.morale_state else "")]
    if u.no_report_s is not None:
        parts.insert(0, f"NO REPORT for {u.no_report_s:.0f} s - as last seen:")
    if lost > 0:
        under_fire = u.action not in ("melee", "routing") and nearest_foe_m > UNDER_FIRE_NO_ENEMY_WITHIN
        parts.append(f"LOST {lost}" + (" UNDER FIRE" if under_fire or u.under_fire else ""))
    elif u.under_fire:
        parts.append("UNDER FIRE")
    if u.fatigue_state:
        if u.fatigue_state != "fresh":
            parts.append(u.fatigue_state)
    elif u.fatigue > 0.5:
        parts.append("tired" if u.fatigue < 0.8 else "exhausted")
    if u.ammo is not None and u.ammo < 0.995:
        parts.append(f"ammo {u.ammo:.0%}")
    if u.formation in ("phalanx", "schiltrom", "testudo", "shield_wall", "wedge") \
            and not (u.ability_on and ABILITY_NAMES.get(u.ability, "").replace(" ", "_") == u.formation):
        parts.append(u.formation.upper())
    from .units_db import frontage_m

    fr = frontage_m(u)
    if fr:
        parts.append(f"front {fr:.0f}m" + (f" ({u.width_men} men)" if u.width_men else ""))
    if u.rally == 1:
        parts.append("RALLY ON")
    elif u.rally == 0:
        parts.append("rally off")
    what = ABILITY_NAMES.get(u.ability, "ability")
    if u.ability == 10:  # the general's rally: shown above
        pass
    elif u.ability_on and u.ability in (7, 8):
        # druid chant / screeching women's curse: the order only toggles a mode (UNIT +0xf7a) and halts the unit;
        # the game makes it chant / curse only while it stands idle, so walking or fighting means no effect
        what_on, doing, effect = (("chant", "CHANTING", "CHANTING (nearby friendly units get the morale boost)")
                                  if u.ability == 7 else
                                  ("curse", "CURSING", "CURSING (nearby enemy units lose morale)"))
        if u.action in ("moving", "running"):
            parts.append(f"{what_on} switched on but NOT {doing} while moving - no effect until they stand still")
        elif u.action == "melee":
            parts.append(f"{what_on} switched on but NOT {doing} - fighting in the melee themselves")
        else:
            parts.append(effect)
    elif u.ability_on:
        # the game does not let a unit in phalanx / testudo / schiltrom run (UNIT vfunc 0x200)
        parts.append(f"{what.upper()} ON" + (" (cannot run)" if u.ability == 1 else ""))
    elif u.ability in (2, 17):
        parts.append(f"{what} off")  # phalanx / schiltrom: the executor switches it (off while running)
    elif u.ability_ready and u.ability != 1:  # testudo is switched off for now (executor.TESTUDO_ENABLED)
        parts.append(f"{what} ready")
    elif u.ability:
        parts.append(f"{what} not ready")
    if u.ability_active:
        key = units_attila.ability_on(u)
        if key is None:
            parts.append("ABILITY ON")
        else:
            parts.append(f"{key} ON" + (" (CANNOT MOVE)" if units_attila.stationary(u) else ""))
    n = machines(u)
    if u.category == "siege" and n is not None:  # artillery: how many of its machines are still there
        parts.append(f"{n} machine{'s' if n != 1 else ''}" + (" - ALL DESTROYED, harmless" if n == 0 else ""))
    if u.engines > 0 and u.category != "siege":  # artillery reports its own engine here, not carried equipment
        kind = {0: "A RAM", 1: "LADDERS", 2: "A SIEGE TOWER", 3: "A SAP POINT"}.get(u.engine_type, "SIEGE EQUIPMENT")
        parts.append(f"CARRIES {kind}")
    if u.game_ai and u.category == "siege":
        parts.append("COMMANDED BY THE GAME'S AI (siege battle: it aims and fires the artillery itself; your orders "
                     "are ignored until its ammunition runs out or its machines are gone - then the unit is yours)")
    elif u.game_ai:
        parts.append("COMMANDED BY THE GAME'S AI (it uses the siege equipment; your orders are ignored until the "
                     "equipment is used, dropped or destroyed - then the unit is yours)")
    if u.action != "idle":
        parts.append(u.action + (f">#{u.target}" if u.target is not None else ""))
    if velocity is not None and math.hypot(*velocity) >= MOVING_MPS:
        word = "" if u.action in ("moving", "running") else "going "  # "moving 173° 4m/s", "melee going 90° 3m/s"
        parts.append(f"{word}{bearing(*velocity)}° {math.hypot(*velocity):.0f}m/s")
    parts.append(f"facing {round(u.heading) % 360}°")
    if goal is not None:
        parts.append(f"going to ({goal[0]:.0f},{goal[1]:.0f}), {((goal[0] - u.x) ** 2 + (goal[1] - u.y) ** 2) ** 0.5:.0f}m left")
    if stuck:
        parts.append("STUCK (not carrying out its order: no progress for 12 s)")
    return " ".join(parts)


CHANT_REACH_M = 50.0  # rough reach of the druid chant / screeching women's curse (not read from the game)


def _chant_reach(u: Unit, enemies: list[Unit], friends: list[Unit]) -> str:
    """A chanting / cursing unit far from where it matters: say so, the effect then reaches nobody."""
    if not (u.ability_on and u.ability in (7, 8)) or u.action in ("moving", "running", "melee"):
        return ""
    if u.ability == 7:
        fighting = [f for f in friends if f.id != u.id and f.ability not in (7, 8) and f.category not in ("siege", "missile")
                    and (f.action == "melee" or any(dist(f, e) < 60 for e in enemies))]
        if not fighting:
            return ""
        f = nearest(u, fighting)
        if dist(u, f) <= CHANT_REACH_M:
            return ""
        return (f" - BUT TOO FAR: the nearest of your units in combat (#{f.id}) is {dist(u, f):.0f} m away, the chant "
                f"reaches only about {CHANT_REACH_M:.0f} m - move them to 20-40 m behind your fighting units")
    e = nearest(u, enemies)
    if e is None or dist(u, e) <= CHANT_REACH_M:
        return ""
    return (f" - BUT TOO FAR: the nearest enemy is {dist(u, e):.0f} m away, the curse reaches only about "
            f"{CHANT_REACH_M:.0f} m - move them closer to the enemy line (out of the melee)")


def _kind(u: Unit) -> str:
    return "/".join(k for k in (_CAT.get(u.category, u.category), _CLS.get(u.cls, u.cls)) if k)


def _line(u: Unit, enemies: list[Unit], lost: int = 0, stuck: bool = False,
          goal: tuple[float, float] | None = None, velocity: tuple[float, float] | None = None,
          friends: list[Unit] | None = None, rostered: bool = False) -> str:
    """rostered: the briefing lists the unit's name, kind and missile range, so the line leaves them out."""
    e = nearest(u, enemies)
    who = f"#{u.id}" if rostered else f"#{u.id} {u.name} {_kind(u)}"
    h = f" h{u.elevation:.0f}" if u.elevation is not None else ""
    s = f"{who} ({u.x:.0f},{u.y:.0f}){h} " + _cond(u, lost, dist(u, e) if e is not None else 1e9, stuck, goal, velocity)
    if friends is not None:
        s += _chant_reach(u, enemies, friends)
    if e is not None:
        s += f"; foe #{e.id} {dist(u, e):.0f}m {compass(e.x - u.x, e.y - u.y)}"
    from .units_db import machines, missile_range

    rng = missile_range(u.name)
    if rng and e is not None and (u.ammo is None or u.ammo > 0) and (u.category != "siege" or machines(u) != 0):
        n_in = sum(1 for f in enemies if dist(u, f) <= rng)
        if rostered:
            s += "; " + (f"{n_in} enem{'y' if n_in == 1 else 'ies'} in range" if n_in else "OUT OF RANGE")
        else:
            s += (f"; range {rng:.0f}m - " + (f"{n_in} enem{'y' if n_in == 1 else 'ies'} in range" if n_in
                                               else f"OUT OF RANGE (nearest foe {dist(u, e):.0f}m)"))
    if goal is None and u.dest is not None:
        d = math.hypot(u.dest[0] - u.x, u.dest[1] - u.y)
        if d > 10:
            s += (f"; ORDERED TO ({u.dest[0]:.0f},{u.dest[1]:.0f}) {d:.0f}m {compass(u.dest[0] - u.x, u.dest[1] - u.y)}"
                  f" at a {'RUN' if u.order_run else 'walk'}")
    if surrounded(u, enemies):
        s += f"; SURROUNDED (enemies on all sides within {SURROUNDED_M:.0f} m - no way out)"
    attackers = [f for f in enemies if f.target == u.id]
    if attackers:
        s += "; TARGETED BY " + ", ".join(
            f"#{f.id} {_CAT.get(f.category, f.category)} {dist(u, f):.0f}m {f.action}"
            + (" at a RUN" if f.order_run and f.action not in ("melee", "running") else "") for f in attackers)
    return s


def _rallying(u: Unit, mine: list[Unit]) -> str:
    s = f"#{u.id} ({u.x:.0f},{u.y:.0f}) {u.soldiers} men"
    e = nearest(u, mine)
    return s + (f", {dist(u, e):.0f}m from your #{e.id}" if e is not None else "")


SHOOTER_RANGE_M = 100.0  # below it, a melee unit's missiles are darts or javelins thrown just before contact


def _verdict(ours: float, theirs: float, fight: str) -> str:
    r = theirs / ours if ours > 0 else math.inf
    if r >= 2:
        return f"the enemy is much stronger - you lose {fight}"
    if r >= 4 / 3:
        return f"the enemy is stronger - you lose {fight}"
    if r > 3 / 4:
        return f"about even - {fight} is even"
    if r > 1 / 2:
        return f"you are stronger - you win {fight}"
    return f"you are much stronger - you win {fight}"


def _balance(mine: list[Unit], theirs: list[Unit]) -> list[str]:
    """Attila: the armies compared arm by arm, with the outcome named, so that the general builds the plan on where it
    is stronger and need not add up the unit lines itself. In men: the game gives the server no unit quality."""
    from .units_db import missile_range

    def arms(units: list[Unit]) -> dict:
        shooters = [u for u in units if u.category != "siege" and (r := missile_range(u.name))
                    and (u.game_class in ("inf_mis", "cav_mis") or r >= SHOOTER_RANGE_M)]
        return {
            "ranged": sum(u.soldiers * (1.0 if u.ammo is None else u.ammo) for u in shooters),
            "range": max((missile_range(u.name) for u in shooters), default=0),
            "artillery": [u for u in units if u.category == "siege" and (u.ammo is None or u.ammo > 0)],
            "cavalry": sum(u.soldiers for u in units if (u.game_class or "").startswith("cav")),
            "infantry": sum(u.soldiers for u in units if u.game_class in ("inf_mel", "inf_spr", "inf_pik")),
        }

    a, b = arms(mine), arms(theirs)
    out = ["\nARMY BALANCE (in men; unit quality is not counted):"]
    if a["ranged"] or b["ranged"]:
        out.append(f"  RANGED: {_verdict(a['ranged'], b['ranged'], 'a shootout')} ({a['ranged']:.0f} vs "
                   f"{b['ranged']:.0f} missile men, by ammunition left; longest range yours {a['range']:.0f} m, "
                   f"his {b['range']:.0f} m)")
    if a["artillery"] or b["artillery"]:
        reach = max(missile_range(u.name) or 0 for u in a["artillery"] + b["artillery"])
        who = ("only he has it" if not a["artillery"] else
               "only you have it" if not b["artillery"] else "both sides have it")
        out.append(f"  ARTILLERY with ammunition: yours {len(a['artillery'])}, his {len(b['artillery'])}, "
                   f"range up to {reach:.0f} m - {who}")
    if a["cavalry"] or b["cavalry"]:
        out.append(f"  CAVALRY: {_verdict(a['cavalry'], b['cavalry'], 'a cavalry fight')} "
                   f"({a['cavalry']} vs {b['cavalry']} men)")
    if a["infantry"] or b["infantry"]:
        out.append(f"  MELEE INFANTRY: {_verdict(a['infantry'], b['infantry'], 'a straight infantry fight')} "
                   f"({a['infantry']} vs {b['infantry']} men)")
    return out


def _ground(mine: list[Unit], theirs: list[Unit]) -> list[str]:
    """Attila: who stands higher and which way the ground rises, from the heights under the units, in words: a model
    read a bare height difference to the nearest foe as its own unit's advantage, and took low ground for high."""
    a, b = ([u for u in us if u.elevation is not None] for us in (mine, theirs))
    if not a or not b:
        return []
    ha, hb = (sum(u.elevation for u in us) / len(us) for us in (a, b))
    who = ("you stand about level" if abs(hb - ha) < LEVEL_M else
           f"HE STANDS {hb - ha:.0f} m HIGHER" if hb > ha else f"YOU STAND {ha - hb:.0f} m HIGHER")
    s = f"GROUND: your army stands at {ha:.0f} m on average, his at {hb:.0f} m - {who}."
    rise = _rise(a + b)
    if rise is not None:
        s += (" Where the units stand the ground is about flat." if math.hypot(*rise) < FLAT_SLOPE else
              f" Where the units stand the ground rises toward the {compass(*rise)}, about "
              f"{math.hypot(*rise) * 100:.0f} m in 100 m.")
    return [s]


def _rise(units: list[Unit]) -> tuple[float, float] | None:
    """Metres of height per metre east and north of the plane fitted to the units' heights; None when the units stand
    in one line, which gives no plane."""
    cx, cy = centroid(units)
    ch = sum(u.elevation for u in units) / len(units)
    sxx = sum((u.x - cx) ** 2 for u in units)
    syy = sum((u.y - cy) ** 2 for u in units)
    sxy = sum((u.x - cx) * (u.y - cy) for u in units)
    sxh = sum((u.x - cx) * (u.elevation - ch) for u in units)
    syh = sum((u.y - cy) * (u.elevation - ch) for u in units)
    det = sxx * syy - sxy ** 2
    if det <= 1e-3 * (sxx + syy) ** 2:
        return None
    return (sxh * syy - syh * sxy) / det, (syh * sxx - sxh * sxy) / det


def _off_field(state: State, ai: int, own: bool) -> list[str]:
    """Units that are not on the battlefield: reinforcements still to come, or units that have left it."""
    us = [u for u in state.off_field if (u.alliance == ai) == own]
    out = []
    coming = [u for u in us if u.id not in state.left_field]
    left = [u for u in us if u.id in state.left_field]
    if coming:
        out.append("  NOT ON THE BATTLEFIELD YET (reinforcements, they arrive later - cannot be ordered or attacked "
                   "until they appear): " + ", ".join(f"#{u.id} {u.name} {u.soldiers} men" for u in coming))
    if left:
        out.append("  LEFT THE BATTLEFIELD (withdrawn): " + ", ".join(f"#{u.id} {u.name} {u.soldiers} men" for u in left))
    return out


UNIT_LEGEND = (
    "Unit lines: #id name kind (x,y) men/max mMORALE% [LOST n = men lost in the last 15 s, UNDER FIRE = losses "
    "without an enemy within 40 m] [formation] [action>#target]; foe = nearest enemy, distance and direction; "
    "TARGETED BY = enemy units whose current order is to attack this unit (distance, what they are doing). "
    "SURROUNDED = enemies on all sides close by, there is no free side to get away through. "
    "range = the reach of the unit's missile weapon and how many enemies are within it (OUT OF RANGE = none). "
    "ORDERED TO = where the unit has been ordered to go (for enemy units: the enemy player's own order - where "
    "he is sending it, at a walk or a RUN), distance and direction from the unit. "
    "kind: inf/cav/msl(missile)/art(artillery)/GENERAL, spear/hvy/lgt/skrm. "
    "facing D° = where the unit's front faces; moving / running / going D° Nm/s = the direction it is actually "
    "moving in and its speed (it can differ from facing, e.g. a unit backing away). Degrees: 0 = north, 90 = east, "
    "180 = south, 270 = west, clockwise - the same as facing_deg in your plan."
)
ATTILA_UNIT_LEGEND = UNIT_LEGEND.replace("Unit lines: #id name kind (x,y)", "Unit lines: #id (x,y) hHEIGHT").replace(
    "range = the reach of the unit's missile weapon and how many enemies are within it (OUT OF RANGE = none). ",
    "N enemies in range = how many enemies are within the unit's missile range (OUT OF RANGE = none). ") + (
    " hHEIGHT = the height of the ground under the unit in metres: of two units, the one with the bigger number stands "
    "higher. The name, kind and missile range of each unit are in UNITS; a unit missing from UNITS has them in its line. Enemy units "
    f"more than {FAR_M:.0f} m from all of yours that stand or move together share one line: their ids, their centre and "
    "mean height, their men, how they move, and your unit nearest to their centre.")


def _far_together(start: BattleStart, theirs: list[Unit], mine: list[Unit], state: State) -> list[list[Unit]]:
    """Groups of two or more far enemy units within TOGETHER_M of each other on the same course. A unit with losses,
    under fire or with its facts missing from the briefing keeps its own line."""
    def course(u: Unit) -> float | None:
        v = state.velocity.get(u.id)
        return bearing(*v) if v is not None and math.hypot(*v) >= MOVING_MPS else None

    def same(a: Unit, b: Unit) -> bool:
        ca, cb = course(a), course(b)
        if (ca is None) != (cb is None):
            return False
        return ca is None or abs((ca - cb + 180) % 360 - 180) <= SAME_COURSE_DEG

    far = [u for u in theirs if u.id in start.roster and u.no_report_s is None and not u.under_fire
           and not state.recent_losses.get(u.id) and u.action in ("idle", "moving", "running")
           and all(dist(u, m) > FAR_M for m in mine)]
    groups: list[list[Unit]] = []
    for u in far:
        joined = [g for g in groups if any(dist(u, o) <= TOGETHER_M and same(u, o) for o in g)]
        merged = [u] + [o for g in joined for o in g]
        groups = [g for g in groups if g not in joined] + [merged]
    return [sorted(g, key=lambda u: u.id) for g in groups if len(g) > 1]


def _together_line(units: list[Unit], mine: list[Unit], state: State) -> str:
    cx, cy = centroid(units)
    vs = [state.velocity.get(u.id) or (0.0, 0.0) for u in units]
    vx, vy = sum(v[0] for v in vs) / len(vs), sum(v[1] for v in vs) / len(vs)
    motion = f"moving {bearing(vx, vy)}° {math.hypot(vx, vy):.0f}m/s" if math.hypot(vx, vy) >= MOVING_MPS else "standing"
    hs = [u.elevation for u in units if u.elevation is not None]
    h = f" h{sum(hs) / len(hs):.0f}" if hs else ""
    s = (f"{','.join(f'#{u.id}' for u in units)} together around ({cx:.0f},{cy:.0f}){h}: "
         f"{sum(u.soldiers for u in units)}/{sum(u.max_soldiers for u in units)} men, {motion}")
    if mine:
        m = min(mine, key=lambda m: dist_xy(m.x, m.y, cx, cy))
        s += f"; your nearest #{m.id} {dist_xy(m.x, m.y, cx, cy):.0f}m {compass(m.x - cx, m.y - cy)}"
    return s


def _roster(start: BattleStart, state: State) -> str:
    """Attila: the fixed facts of each unit, sent once in the briefing instead of in every unit line."""
    from .units_db import missile_range

    start.roster = {u.id for u in state.units}
    out = ["UNITS (fixed for the battle: name, kind, missile range):"]
    for title, ours in (("YOUR", True), ("ENEMY", False)):
        units = [u for u in state.units if (u.alliance == start.ai_alliance) == ours]
        out.append(f"  {title}: " + "; ".join(
            f"#{u.id} {u.name} {_kind(u)}" + (f" range {r:.0f}m" if (r := missile_range(u.name)) else "")
            for u in units))
    return "\n".join(out)


CROSSING_KINDS = {1: "BRIDGE", 4: "FORD"}  # BATTLE_MAP_AREA_LINK types the game's own AI treats as river crossings
BLOCK_M = 15.0  # a blocking unit stands this far beyond the end of a crossing, on its own bank


def river_crossings(links: list | None) -> list[dict]:
    return [c for c in links or [] if c.get("kind") in CROSSING_KINDS]


def _bank(c: dict, x: float, y: float) -> int:
    """Which bank of the river (as crossing c sees it) a point is on: +1 = the p2 side, -1 = the p1 side."""
    (x1, y1), (x2, y2) = c["p1"], c["p2"]
    return 1 if (x - (x1 + x2) / 2) * (x2 - x1) + (y - (y1 + y2) / 2) * (y2 - y1) >= 0 else -1


def crossing_ends(c: dict, ai_alliance: int, state: State, banks: dict | None = None,
                  key: int = 0) -> tuple[tuple, tuple, float, bool]:
    """(your-bank exit, enemy-bank exit, facing from your exit towards the crossing, armies on opposite banks).
    The banks are those the armies stood on when first asked (kept in `banks`): later the enemy may be across."""
    if banks is not None and key in banks:
        mb, eb = banks[key]
    else:
        mine = alive([u for u in state.units if u.alliance == ai_alliance])
        foes = alive([u for u in state.units if u.alliance != ai_alliance])
        mb = _bank(c, *centroid(mine)) if mine else 1
        eb = _bank(c, *centroid(foes)) if foes else -mb
        if banks is not None:
            banks[key] = (mb, eb)
    p1, p2 = tuple(c["p1"]), tuple(c["p2"])
    own, other = (p2, p1) if mb > 0 else (p1, p2)
    facing = math.degrees(math.atan2(other[0] - own[0], other[1] - own[1])) % 360
    return own, other, facing, mb != eb


def _block_point(own: tuple, other: tuple) -> tuple[float, float]:
    dx, dy = own[0] - other[0], own[1] - other[1]
    n = math.hypot(dx, dy) or 1.0
    return own[0] + dx / n * BLOCK_M, own[1] + dy / n * BLOCK_M


def describe_crossings(links: list, ai_alliance: int, state: State, banks: dict | None = None) -> str:
    """River crossings from the game's map areas: the only places where units can get over the river."""
    rows = river_crossings(links)
    if not rows:
        return ""
    out = [f"RIVER: a river crosses the battlefield. Units can get over it ONLY at these {len(rows)} crossing(s) "
           "(everywhere else the river is impassable). C1, C2... name them in every report:"]
    for i, c in enumerate(rows, 1):
        own, other, facing, split = crossing_ends(c, ai_alliance, state, banks, i)
        bx, by = _block_point(own, other)
        length = math.hypot(other[0] - own[0], other[1] - own[1])
        sides = ("exit on YOUR bank" if split else "end A") + f" ({own[0]:.0f},{own[1]:.0f}), " + \
                ("exit on the ENEMY bank" if split else "end B") + f" ({other[0]:.0f},{other[1]:.0f})"
        out.append(f"  C{i}: {CROSSING_KINDS[c['kind']]}, {length:.0f} m long, {c.get('width', 0):.0f} m wide; {sides}"
                   + (f"; to BLOCK it stand at ({bx:.0f},{by:.0f}) facing {facing:.0f} deg" if split else ""))
    if not any(crossing_ends(c, ai_alliance, state, banks, i)[3] for i, c in enumerate(rows, 1)):
        out.append("  Both armies start on the same bank: the river only limits where you can go.")
    out.append("A unit on a bridge or in a ford is in a narrow column and cannot form a line: whoever holds the exit "
               "on his own bank fights it a few men at a time. Each report says who can reach which exit first.")
    return "\n".join(out)


def _eta(u, x: float, y: float, can_run: bool = False) -> float:
    """Seconds for unit u to get to (x, y): at a run, or walking when it cannot run now (phalanx and the like)
    unless can_run (the formation switched off first)."""
    walk_only = u.ability_on and u.ability in (1, 2, 17) and not can_run
    v = (u.walk_speed if walk_only else u.run_speed) or u.walk_speed or 1.5
    return math.hypot(u.x - x, u.y - y) / v


def crossings_now(start: BattleStart, state: State) -> list[str]:
    """Per report: who gets to each crossing's exit on your bank first, and who is on the crossing now."""
    rows = river_crossings(start.crossings)
    if not rows:
        return []
    ai = start.ai_alliance
    mine = alive([u for u in state.units if u.alliance == ai])
    foes = alive([u for u in state.units if u.alliance != ai])
    out = ["\nRIVER CROSSINGS NOW:"]
    for i, c in enumerate(rows, 1):
        own, other, _, split = crossing_ends(c, ai, state, start.crossing_banks, i)
        if not split:
            continue
        (x1, y1), (x2, y2) = own, other
        seg = max(math.hypot(x2 - x1, y2 - y1), 1.0)
        on = [u for u in foes if _near_segment((u.x, u.y), own, other, c.get("width", 10) / 2 + 8)]
        crossed = [u for u in foes if _bank(c, u.x, u.y) == _bank(c, *own) and u not in on]
        parts = []
        inf = [u for u in mine if u.category == "infantry"]
        for who, us in (("yours", mine), ("your infantry", inf), ("enemy", [u for u in foes if u not in crossed])):
            if us:
                u = min(us, key=lambda u: _eta(u, *own))
                if who == "your infantry" and u is min(mine, key=lambda u: _eta(u, *own)):
                    continue
                t, t_run = _eta(u, *own), _eta(u, *own, can_run=True)
                parts.append(f"first of {who}: #{u.id} in ~{t:.0f} s"
                             + (f" (~{t_run:.0f} s with its formation off, at a run)" if t_run < t - 3 else ""))
        line = f"  C{i} exit on your bank ({x1:.0f},{y1:.0f}): " + ", ".join(parts)
        if on:
            line += "; ON THE CROSSING NOW: " + ", ".join(f"#{u.id}" for u in on)
        if crossed:
            line += f"; enemy units already over on your bank: {len(crossed)}"
        out.append(line)
    return out if len(out) > 1 else []


def _near_segment(p, a, b, r: float) -> bool:
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy) <= r


def describe_static(start: BattleStart, state: State) -> str:
    """The parts that don't change during a battle (terrain, town plan). Built once, sent in the cached
    system prompt instead of every request."""
    if start.map.playable:
        hx, hy = start.map.playable
        area = (f"Playable battlefield: x from {-hx:.0f} to {hx:.0f}, y from {-hy:.0f} to {hy:.0f} - units cannot "
                     "go beyond it.")
    else:
        area = ""
    if start.can_withdraw is True:
        area += " WITHDRAWAL IS POSSIBLE in this battle: task=withdraw takes units off the battlefield."
    elif start.can_withdraw is False:
        area += (" WITHDRAWAL IS NOT POSSIBLE in this battle (the game does not allow your army to leave): units "
                 "can only fight - do not use task=withdraw and do not try to march off the map.")
    lines = [
        f"Map {start.map.width:.0f}x{start.map.height:.0f} m, x = east, y = north. " + area + " "
        f"You are {'DEFENDING' if start.player_is_attacker else 'ATTACKING'}.",
        ATTILA_UNIT_LEGEND if start.game == "attila" else UNIT_LEGEND,
    ]
    if start.game == "attila":
        lines.append(_roster(start, state))
    from .units_db import describe_battle_units

    for side, title in ((start.ai_alliance, "YOUR"), (None, "ENEMY")):
        units = [u for u in state.units if (u.alliance == side if side is not None else u.alliance != start.ai_alliance)]
        armies: dict[int, list] = {}
        for u in units:
            armies.setdefault(u.id // 100 % 100, []).append(u)  # id = (alliance + 1) * 10000 + army * 100 + n
        if len(armies) > 1:
            parts = []
            for k, us in sorted(armies.items()):
                cx, cy = centroid(us)
                parts.append(f"army {k + 1}: {len(us)} units around ({cx:.0f},{cy:.0f}) - #" + ", #".join(str(u.id) for u in us))
            lines.append(f"{title} FORCES ARE {len(armies)} SEPARATE ARMIES (main army and reinforcements, starting in "
                         "different places): " + "; ".join(parts))

    types = describe_battle_units(state.units)
    if types:
        lines.append(types)
    if start.map.settlement:
        lines.append("This is a SETTLEMENT battle: fighting happens in streets, walls and gates.")
    if start.map.notes:
        lines.append(f"Terrain: {start.map.notes}")
    if start.terrain is not None:
        from .terrain import describe_terrain

        lines.append("\n" + describe_terrain(start.terrain, start.ai_alliance, state, start.masks, show_units=False))
    if start.crossings:
        river = describe_crossings(start.crossings, start.ai_alliance, state, start.crossing_banks)
        if river:
            lines.append("\n" + river)
    from . import town_graph

    g = town_graph.for_battle(start)
    if g is not None:
        lines.append("\n" + town_graph.describe(g))
    elif start.masks is not None:
        from .terrain import describe_town, town_bbox

        bbox = town_bbox(start.masks)
        near = bbox is not None and any(
            bbox[0] - 300 <= u.x <= bbox[2] + 300 and bbox[1] - 300 <= u.y <= bbox[3] + 300 for u in state.units
        )
        if start.map.settlement or near:
            lines.append("\n" + describe_town(
                start.masks, start.ai_alliance, state, out_chokepoints=start.chokepoints,
                plaza_xy=(start.map.plaza[0], start.map.plaza[1]) if start.map.plaza else None, show_units=False,
            ))
    if start.map.plaza:
        start.plaza = (start.map.plaza[0], start.map.plaza[1])
    return "\n".join(lines)


def describe(start: BattleStart, state: State, terrain=None, static: bool = True) -> str:
    """Current situation. With static=False the terrain/town maps are left out (they're in start.briefing)."""
    ai = start.ai_alliance
    mine = [u for u in state.units if u.alliance == ai]
    theirs = [u for u in state.units if u.alliance != ai]
    mine_alive, theirs_alive = alive(mine), alive(theirs)

    mx, my = centroid(mine_alive)
    ex, ey = centroid(theirs_alive)
    role = (
        "YOU ARE THE DEFENDER - but battles are almost never decided by the time limit: win the fight, and "
        "answer every move the enemy makes."
        if start.player_is_attacker
        else "YOU ARE THE ATTACKER: you have to beat his army - waiting gains you nothing."
    )
    if start.battle_type == BATTLE_SUCCESSFUL_AMBUSH:
        # the game's attacker flag names the army that marched on the campaign map, i.e. the one that got ambushed
        role = ("AMBUSH - YOU SET IT: the enemy army walked into your ambush while on the march. Strike now with "
                "everything, before it can form up - waiting throws the ambush away."
                if start.player_is_attacker else
                "AMBUSH - YOU WERE AMBUSHED on the march: form up fast and fight your way out, or break through.")
    lines = [
        f"Battle time {state.t:.0f}s. {role}",
        f"Your army centre ({mx:.0f},{my:.0f}); enemy centre ({ex:.0f},{ey:.0f}), "
        f"{dist_xy(mx, my, ex, ey):.0f}m to the {compass(ex - mx, ey - my)}.",
    ]
    if static:
        lines.insert(0, f"Map {start.map.width:.0f}x{start.map.height:.0f}m, x=east, y=north. "
                        f"You are {'defending' if start.player_is_attacker else 'attacking'}. {UNIT_LEGEND}")
    if static and start.map.settlement:
        lines.append("This is a SETTLEMENT battle: fighting happens in streets, walls and gates.")
    if static and start.map.notes:
        lines.append(f"Terrain: {start.map.notes}")
    if start.game == "attila":
        lines += _ground(mine_alive, theirs_alive)
        lines += _balance(mine_alive, theirs_alive)

    lines.append(f"\nYOUR UNITS ({len(mine_alive)} fighting):")
    lines += ["  " + _line(u, theirs_alive, state.recent_losses.get(u.id, 0), u.id in state.stuck,
                           state.goals.get(u.id), state.velocity.get(u.id), friends=mine_alive,
                           rostered=u.id in start.roster) for u in mine_alive]
    gone = [u for u in mine if u not in mine_alive]
    if gone:
        lines.append("  out of action: " + ", ".join(f"#{u.id} {u.name} ({u.action})" for u in gone))
    lines += _off_field(state, start.ai_alliance, True)

    lines.append(f"\nENEMY UNITS ({len(theirs_alive)} fighting):")
    together = _far_together(start, theirs_alive, mine_alive, state) if start.game == "attila" else []
    grouped = {u.id for g in together for u in g}
    lines += ["  " + _line(u, mine_alive, state.recent_losses.get(u.id, 0), velocity=state.velocity.get(u.id),
                           rostered=u.id in start.roster) for u in theirs_alive if u.id not in grouped]
    lines += ["  " + _together_line(g, mine_alive, state) for g in together]
    rallying = [u for u in theirs if can_rally(u)]
    if rallying:
        lines.append("  routing, can still rally (broken): " + ", ".join(_rallying(u, mine_alive) for u in rallying))
    gone = [u for u in theirs if u not in theirs_alive and u not in rallying]
    if gone:
        lines.append("  out of action: " + ", ".join(f"#{u.id} {u.name} ({u.action})" for u in gone))
    lines += _off_field(state, start.ai_alliance, False)
    lines += crossings_now(start, state)
    from .predict import predictions

    pred = predictions(start, state)
    lines += pred
    lines += state.reflex_status
    threat = any(w in line for line in pred for w in ("FLANK", "REAR", "BEHIND YOUR LINE"))
    if threat and not any("waiting for" in line for line in state.reflex_status):
        one, many = ("CONDITION", "conditions") if start.new_bridge else ("REFLEX", "reflexes")
        lines.append(f"NO {one} IS WAITING for the threats PREDICTED above: without one, your army answers them only "
                     f"in your next plan, seconds too late. Give the groups that should answer them {many} now "
                     "(e.g. a reserve that attacks the enemy who engages your line, units that turn or fall back "
                     "when enemy cavalry comes near).")
    from . import town_graph

    g = start.town_graph
    if g is not None:
        lines.append("ON THE TOWN GRAPH - yours: " + "; ".join(
            town_graph.unit_positions(g, mine_alive, start.buildings, True, attacker=not start.player_is_attacker,
                                     velocity=state.velocity)))
        lines.append("ON THE TOWN GRAPH - enemy: " + "; ".join(
            town_graph.unit_positions(g, theirs_alive, start.buildings, False, velocity=state.velocity)))
        lines.append(town_graph.status(g, start.buildings, start.ai_alliance))
        if not start.player_is_attacker:  # we attack the town
            routes = town_graph.entrance_routes(g, start.buildings, start.ai_alliance)
            if routes:
                lines.append(routes)
    if g is None and start.masks is not None and start.map.settlement and not start.player_is_attacker and start.map.plaza:
        from .terrain import exit_routes

        inf = [u for u in mine_alive if u.category in ("infantry", "general")] or mine_alive
        cx, cy = centroid(inf)
        if start.routes_from is None or dist_xy(cx, cy, *start.routes_from) > 120:  # recompute when the army moved
            goal = (start.map.plaza[0], start.map.plaza[1])
            found = exit_routes(start.masks, (cx, cy), goal)
            start.routes = [(f"E{i + 1}", p, stg) for i, (p, stg, _b, _l) in enumerate(found)]
            start.routes_from = (cx, cy)
        if start.routes:
            def side(sx, sy):
                return compass(sx - start.map.plaza[0], sy - start.map.plaza[1])

            lines.append("EXITS of the town square (streets leading onto it; route=E1.. walks a group along that street): "
                         + "; ".join(f"{lab} the {side(*stg)} street, gather at ({stg[0]:.0f},{stg[1]:.0f}), "
                                     f"{sum(dist_xy(*a, *b) for a, b in zip(p, p[1:])):.0f} m march" for lab, p, stg in start.routes))
    if start.map.settlement and start.map.plaza:
        px, py = start.map.plaza[0], start.map.plaza[1]
        ours = [u for u in mine_alive if dist_xy(u.x, u.y, px, py) < 40]
        theirs_on = [u for u in theirs_alive if dist_xy(u.x, u.y, px, py) < 60]
        if theirs_on and start.player_is_attacker:
            lines.append(f"!!! ENEMY ON THE TOWN SQUARE ({px:.0f},{py:.0f}): "
                         + ", ".join(f"#{u.id} {u.name}" for u in theirs_on)
                         + " - if they hold it the town falls. Retake it NOW with everything close.")
        elif start.player_is_attacker:
            lines.append(f"Town square ({px:.0f},{py:.0f}): " + (f"held by #{ours[0].id}" if ours else "EMPTY - put a unit on it"))
        else:
            lines.append(f"Town square ({px:.0f},{py:.0f}): " + ("enemy there" if theirs_on else "free")
                         + ("; you hold it" if ours else ""))
    if g is None and start.buildings and start.map.settlement and not start.player_is_attacker:
        from .siege import describe_buildings

        d = describe_buildings(start.buildings, (mx, my))
        if d:
            lines.append("\n" + d)
    if not static:
        return "\n".join(lines)
    if terrain is not None:
        from .terrain import describe_terrain

        lines.append("\n" + describe_terrain(terrain, start.ai_alliance, state, start.masks))
    if start.masks is not None:
        from .terrain import describe_town, town_bbox

        bbox = town_bbox(start.masks)
        near = bbox is not None and any(
            bbox[0] - 300 <= u.x <= bbox[2] + 300 and bbox[1] - 300 <= u.y <= bbox[3] + 300 for u in state.units
        )
        if start.map.settlement or near:
            lines.append("\n" + describe_town(
                start.masks, start.ai_alliance, state, out_chokepoints=start.chokepoints,
                plaza_xy=(start.map.plaza[0], start.map.plaza[1]) if start.map.plaza else None,
            ))
            if start.map.plaza:
                start.plaza = (start.map.plaza[0], start.map.plaza[1])
    return "\n".join(lines)


def dist_xy(ax: float, ay: float, bx: float, by: float) -> float:
    return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5
