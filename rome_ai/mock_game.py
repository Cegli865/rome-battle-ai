"""A toy battle simulator that speaks the same protocol as the in-game hook.

Lets the AI side be developed and tested before the real hook exists:

    python -m rome_ai.server --backend rule      # terminal 1
    python -m rome_ai.mock_game --speed 4        # terminal 2 (--game attila: an Attila army and hook)

Alliance 0 is a dumb scripted 'player' (everyone charges the nearest enemy),
alliance 1 is controlled by the AI server. The physics are deliberately crude.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
from dataclasses import dataclass, field

from . import units_attila
from .protocol import ATTILA_ORDERS, BattleEnd, BattleStart, Hello, MapInfo, State, Unit, dump

TEMPLATES = {
    # name: (category, class, soldiers, walk, run, melee, defence, missile, charge)
    "hastati": ("infantry", "heavy", 160, 2.0, 4.5, 7, 6, 0, 3),
    "triarii": ("infantry", "spearmen", 80, 2.0, 4.0, 7, 9, 0, 2),
    "town watch": ("infantry", "spearmen", 240, 2.0, 4.0, 3, 5, 0, 1),
    "warband": ("infantry", "light", 240, 2.4, 5.0, 8, 3, 0, 6),
    "archers": ("missile", "missile", 120, 2.0, 4.5, 2, 2, 6, 0),
    "skirmishers": ("missile", "skirmish", 120, 2.4, 5.0, 3, 2, 5, 0),
    "equites": ("cavalry", "light", 60, 4.0, 10.0, 6, 4, 0, 8),
    "heavy horse": ("cavalry", "heavy", 54, 3.5, 9.0, 8, 6, 0, 10),
    "general": ("general", "heavy", 30, 3.5, 9.0, 9, 8, 0, 9),
}

# Made-up Attila unit types: the stats as in TEMPLATES, the game's unit class and the unit's ability keys.
ATTILA_TEMPLATES = {
    "att_mock_general": (("general", "heavy", 80, 3.5, 9.0, 9, 8, 0, 9), "cav_shk", ["form_wedge"]),
    "att_mock_spears": (("infantry", "spearmen", 160, 2.0, 4.0, 7, 9, 0, 2), "inf_spr",
                        ["form_shield_screen", "frenzy"]),
    "att_mock_swords": (("infantry", "heavy", 160, 2.0, 4.5, 7, 6, 0, 3), "inf_mel",
                        ["form_shield_wall", "form_testudo"]),
    "att_mock_axes": (("infantry", "light", 160, 2.4, 5.0, 8, 3, 0, 6), "inf_mel", ["frenzy"]),
    "att_mock_archers": (("missile", "missile", 120, 2.0, 4.5, 2, 2, 6, 0), "inf_mis", ["precision_shot"]),
    "att_mock_horse_archers": (("cavalry", "light", 80, 4.0, 10.0, 4, 3, 5, 4), "cav_mis", ["rapid_advance"]),
    "att_mock_lancers": (("cavalry", "heavy", 80, 3.5, 9.0, 8, 6, 0, 10), "cav_shk", ["form_wedge", "frenzy"]),
}
MORALE_STATES = ("shattered", "broken", "shaken", "steady", "confident", "eager", "impetuous")
FATIGUE_STATES = ((0.85, "exhausted"), (0.7, "very tired"), (0.45, "tired"), (0.25, "winded"), (0.1, "active"))
FORMATION_CODES = {key: code for code, key in units_attila.FORMATION_CODES.items()}
UNKNOWN_FORMATION = 99
FORMATION_REFUSED_M = 40.0  # the game refuses every formation with an enemy this close


@dataclass
class SimUnit:
    id: int
    alliance: int
    name: str
    x: float
    y: float
    heading: float
    soldiers: float = 0
    max_soldiers: int = 0
    morale: float = 1.0
    fatigue: float = 0.0
    ammo: float | None = None
    action: str = "idle"
    target: int | None = None
    dest: tuple[float, float] | None = None
    running: bool = False
    stats: tuple = field(default=())
    game_class: str | None = None  # Attila only
    abilities: list[str] = field(default_factory=list)
    ability_on: str | None = None
    ability_ends: float = 0.0  # battle time a timed ability runs out

    def __post_init__(self) -> None:
        if self.name in ATTILA_TEMPLATES:
            self.stats, self.game_class, self.abilities = ATTILA_TEMPLATES[self.name]
        else:
            self.stats = TEMPLATES[self.name]
        self.soldiers = self.max_soldiers = self.stats[2]
        if self.stats[7]:
            self.ammo = 1.0

    @property
    def category(self) -> str:
        return self.stats[0]

    @property
    def fighting(self) -> bool:
        return self.action not in ("dead", "routing")

    @property
    def stationary(self) -> bool:
        return self.ability_on is not None and units_attila.ABILITIES[self.ability_on].kind == "stationary"

    def to_wire(self) -> Unit:
        unit = Unit(
            id=self.id, alliance=self.alliance, name=self.name, category=self.stats[0], cls=self.stats[1],
            x=self.x, y=self.y, heading=self.heading % 360, soldiers=int(self.soldiers), max_soldiers=self.max_soldiers,
            morale=max(0.0, self.morale), fatigue=self.fatigue, ammo=self.ammo, action=self.action, target=self.target,
        )
        if self.game_class is None:
            return unit
        formation = 0
        if self.ability_on and units_attila.ABILITIES[self.ability_on].kind != "timed":
            formation = FORMATION_CODES.get(self.ability_on, UNKNOWN_FORMATION)
        return unit.model_copy(update=dict(
            game_class=self.game_class,
            morale_state="shattered" if self.action == "routing" else MORALE_STATES[min(6, 2 + int(self.morale * 5))],
            fatigue_state=next((name for limit, name in FATIGUE_STATES if self.fatigue >= limit), "fresh"),
            width_m=self.soldiers / 4 * (2.4 if self.category in ("cavalry", "general") else 1.2),
            abilities=self.abilities or None, ability_active=self.ability_on is not None,
            special_formation=formation))


ARMY = ["general", "hastati", "hastati", "triarii", "warband", "archers", "skirmishers", "equites", "heavy horse"]
ATTILA_ARMY = ["att_mock_general", "att_mock_spears", "att_mock_spears", "att_mock_swords", "att_mock_axes",
               "att_mock_archers", "att_mock_horse_archers", "att_mock_lancers"]


def deploy(rng: random.Random, game: str = "rome-remastered") -> list[SimUnit]:
    units = []
    for alliance, y0, heading in ((0, -350.0, 0.0), (1, 350.0, 180.0)):
        uid = (alliance + 1) * 10000  # as the hook numbers them: (alliance + 1) * 10000 + army * 100 + n
        names = (ATTILA_ARMY if game == "attila" else ARMY)[:]
        rng.shuffle(names)
        foot = [n for n in names if _stats(n)[0] in ("infantry", "missile")]
        horse = [n for n in names if n not in foot]
        for i, n in enumerate(foot):
            units.append(SimUnit(uid, alliance, n, (i - (len(foot) - 1) / 2) * 45, y0, heading)); uid += 1
        for i, n in enumerate(horse):
            side = -1 if i % 2 == 0 else 1
            units.append(SimUnit(uid, alliance, n, side * (200 + 40 * (i // 2)), y0 - math.copysign(40, y0) * -1, heading)); uid += 1
    return units


def _stats(name: str) -> tuple:
    return ATTILA_TEMPLATES[name][0] if name in ATTILA_TEMPLATES else TEMPLATES[name]


class Sim:
    def __init__(self, units: list[SimUnit], game: str = "rome-remastered") -> None:
        self.units = {u.id: u for u in units}
        self.t = 0.0
        self.game = game
        self.orders = 0
        self.unsupported: dict[str, int] = {}  # orders the game's hook would not carry out, by cmd
        self.ability_keys: list[str] | None = None  # Attila: from the server's "abilities" message

    def order(self, o: dict) -> None:
        self.orders += 1
        cmd = o["cmd"]
        if self.game == "attila" and cmd not in ATTILA_ORDERS:
            self.unsupported[cmd] = self.unsupported.get(cmd, 0) + 1
            return
        u = self.units.get(o.get("unit"))
        if u is None or not u.fighting:
            return
        if cmd == "special_ability":
            self._ability(u, o.get("ability"))
        elif cmd == "move":
            u.dest, u.target, u.running = (o["x"], o["y"]), None, o.get("run", False)
        elif cmd == "attack" and o["target"] in self.units:
            u.target, u.dest, u.running = o["target"], None, o.get("run", True)
        elif cmd == "halt":
            u.dest = u.target = None

    def _ability(self, u: SimUnit, key: str | None) -> None:
        """As the game: each order switches the ability on, or off when it is on."""
        if key not in u.abilities:
            return
        if u.ability_on == key:
            u.ability_on = None
            return
        a = units_attila.ABILITIES[key]
        if a.kind != "timed" and any(f.alliance != u.alliance and f.fighting
                                     and math.dist((u.x, u.y), (f.x, f.y)) < FORMATION_REFUSED_M
                                     for f in self.units.values()):
            return
        u.ability_on = key
        u.ability_ends = self.t + (a.active_s or 0)

    def player_ai(self) -> None:
        for u in self.units.values():
            if u.alliance == 0 and u.fighting and (u.target is None or not self.units[u.target].fighting):
                foes = [f for f in self.units.values() if f.alliance != 0 and f.fighting]
                if foes:
                    u.target = min(foes, key=lambda f: math.dist((u.x, u.y), (f.x, f.y))).id
                    u.running = True

    def step(self, dt: float) -> None:
        self.t += dt
        losses: dict[int, float] = {}
        for u in self.units.values():
            if u.action == "dead":
                continue
            cat, _, _, walk, run, melee, _, missile, charge = u.stats
            if u.ability_on and units_attila.ABILITIES[u.ability_on].kind == "timed" and self.t >= u.ability_ends:
                u.ability_on = None
            if u.stationary:
                walk = run = 0.0
            if u.action == "routing":
                self._move_towards(u, u.x, 1200 if u.alliance == 1 else -1200, run, dt)
                if abs(u.y) > 1000:
                    u.action = "dead"
                continue
            tgt = self.units.get(u.target) if u.target is not None else None
            if tgt is not None and not tgt.fighting:
                u.target, tgt = None, None
            u.action = "idle"
            if tgt is not None:
                d = math.dist((u.x, u.y), (tgt.x, tgt.y))
                if missile and u.ammo and d <= 160:
                    u.action = "shooting"
                    u.heading = math.degrees(math.atan2(tgt.x - u.x, tgt.y - u.y))
                    hits = u.soldiers * missile * 0.0012 * dt
                    losses[tgt.id] = losses.get(tgt.id, 0) + hits
                    u.ammo = max(0.0, u.ammo - 0.012 * dt)
                elif d <= 12:
                    u.action = "melee"
                    flank = self._flank_factor(u, tgt)
                    dmg = u.soldiers ** 0.5 * melee * 0.05 * flank * (1.6 - u.fatigue) * dt
                    losses[tgt.id] = losses.get(tgt.id, 0) + dmg / max(1.0, tgt.stats[6] / 4)
                    if flank > 1.2:
                        tgt.morale -= 0.04 * dt
                else:
                    self._move_towards(u, tgt.x, tgt.y, run if u.running else walk, dt)
                    u.action = "running" if u.running else "moving"
            elif u.dest is not None:
                if math.dist((u.x, u.y), u.dest) < 3:
                    u.dest = None
                else:
                    self._move_towards(u, *u.dest, run if u.running else walk, dt)
                    u.action = "running" if u.running else "moving"
            if u.stationary and u.action in ("moving", "running"):
                u.action = "idle"
            u.fatigue = min(1.0, max(0.0, u.fatigue + dt * (0.006 if u.action in ("running", "melee") else -0.003)))

        for uid, dead in losses.items():
            v = self.units[uid]
            before = v.soldiers
            v.soldiers = max(0.0, v.soldiers - dead)
            v.morale -= (before - v.soldiers) / v.max_soldiers * 1.8
            if v.soldiers <= 0:
                v.action = "dead"
                if v.category == "general":
                    for o in self.units.values():
                        if o.alliance == v.alliance:
                            o.morale -= 0.25
            elif v.morale < 0.15 and v.action != "routing":
                v.action, v.target, v.dest = "routing", None, None
        for u in self.units.values():
            if u.fighting and u.action != "melee":
                u.morale = min(1.0, u.morale + 0.004 * dt)

    def _flank_factor(self, a: SimUnit, t: SimUnit) -> float:
        ang = math.degrees(math.atan2(a.x - t.x, a.y - t.y))
        off = abs((ang - t.heading + 180) % 360 - 180)  # 0 = attacked from the front
        return 1.0 if off < 60 else 1.6 if off < 120 else 2.2

    @staticmethod
    def _move_towards(u: SimUnit, x: float, y: float, speed: float, dt: float) -> None:
        dx, dy = x - u.x, y - u.y
        d = math.hypot(dx, dy)
        if d < 1e-6:
            return
        step = min(d, speed * dt)
        u.x += dx / d * step
        u.y += dy / d * step
        u.heading = math.degrees(math.atan2(dx, dy))

    def winner(self) -> int | None:
        left = {u.alliance for u in self.units.values() if u.fighting}
        return left.pop() if len(left) == 1 else (None if left else -1)

    def snapshot(self) -> State:
        return State(t=round(self.t, 2), units=[u.to_wire() for u in self.units.values()])


async def run(host: str, port: int, speed: float, limit: float, seed: int, game: str = "rome-remastered") -> Sim:
    rng = random.Random(seed)
    sim = Sim(deploy(rng, game), game)
    reader, writer = await asyncio.open_connection(host, port)
    writer.write(dump(Hello(game=game)))
    if game == "attila":  # the Attila hook sends no map
        writer.write(dump(BattleStart(ai_alliance=1, player_is_attacker=True)))
    else:
        writer.write(dump(BattleStart(ai_alliance=1, player_is_attacker=True,
                                      map=MapInfo(notes="open grassland, gentle slope"))))
    await writer.drain()

    async def read_orders() -> None:
        while line := await reader.readline():
            msg = json.loads(line)
            if msg.get("type") == "abilities":
                sim.ability_keys = msg["keys"]
            for o in msg.get("orders", []):
                sim.order(o)

    reader_task = asyncio.create_task(read_orders())
    dt, report_every, next_report = 0.1, 0.5, 0.0
    try:
        while sim.t < limit and sim.winner() is None:
            sim.player_ai()
            sim.step(dt)
            if sim.t >= next_report:
                next_report += report_every
                writer.write(dump(sim.snapshot()))
                await writer.drain()
            if int(sim.t / dt) % int(10 / dt) == 0:
                print(_summary(sim), f"| AI orders so far: {sim.orders}")
            await asyncio.sleep(dt / speed)
    finally:
        w = sim.winner()
        writer.write(dump(BattleEnd(winner_alliance=w if w not in (None, -1) else None)))
        await writer.drain()
        reader_task.cancel()
        writer.close()
    print("\nRESULT:", {None: "time limit", -1: "mutual destruction", 0: "player (scripted) won", 1: "AI won"}[sim.winner()])
    print(_summary(sim))
    if sim.unsupported:
        print("orders the game's hook would not carry out:", sim.unsupported)
    return sim


def _summary(sim: Sim) -> str:
    parts = []
    for a in (0, 1):
        us = [u for u in sim.units.values() if u.alliance == a]
        men = sum(u.soldiers for u in us if u.fighting)
        parts.append(f"{'player' if a == 0 else 'AI'}: {int(men)} men, {sum(u.fighting for u in us)}/{len(us)} units")
    return f"t={sim.t:5.0f}s  " + "  vs  ".join(parts)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=7777)
    p.add_argument("--speed", type=float, default=1.0, help="simulation speed multiplier")
    p.add_argument("--limit", type=float, default=900.0, help="battle time limit, seconds")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--game", choices=["rome-remastered", "attila"], default="rome-remastered")
    a = p.parse_args()
    asyncio.run(run(a.host, a.port, a.speed, a.limit, a.seed, a.game))


if __name__ == "__main__":
    main()
