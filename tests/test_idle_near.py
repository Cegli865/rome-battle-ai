"""The report names our units that stand still beside the enemy: a unit there can join the fight or shoot."""

from __future__ import annotations

from rome_ai import units_attila
from rome_ai.predict import predictions
from rome_ai.protocol import BattleStart, State, Unit

from .support import GameData


def unit(uid: int, x: float, y: float, action: str = "idle", target: int | None = None, name: str = "spears",
         ammo: float | None = None) -> Unit:
    return Unit(id=uid, alliance=1 if uid > 20000 else 0, name=name, category="infantry", cls="spearmen", x=x, y=y,
                heading=0, soldiers=100, max_soldiers=100, morale=1, fatigue=0, action=action, target=target, ammo=ammo)


FIGHT = [unit(10102, 60, 60, "melee", 20101), unit(20101, 40, 50, "melee", 10102)]


class IdleNear(GameData):
    game = "attila"

    def setUp(self):
        super().setUp()
        units_attila.GAME_RANGES["bows"] = 150.0
        self.addCleanup(units_attila.GAME_RANGES.pop, "bows")

    def line(self, *units: Unit, ammo_rate: dict | None = None) -> str:
        state = State(t=100, units=[*units, *FIGHT], ammo_rate=ammo_rate or {})
        found = [s for s in predictions(BattleStart(game=self.game, ai_alliance=0), state) if "STANDING IDLE" in s]
        return found[0] if found else ""

    def test_a_unit_beside_a_fight_is_named(self):
        self.assertIn("#10101 (inf) 64 m from enemy #20101 (in melee)", self.line(unit(10101, 0, 0)))

    def test_a_unit_an_enemy_attacks_is_not_named(self):
        self.assertNotIn("#10101", self.line(unit(10101, 0, 0), unit(20102, 0, 60, "running", 10101)))

    def test_a_unit_far_from_the_enemy_is_not_named(self):
        self.assertNotIn("#10101", self.line(unit(10101, -200, -200)))

    def test_missile_units_that_shoot_are_not_named(self):
        archers = unit(10103, -60, -60, name="bows", ammo=0.8)
        self.assertNotIn("#10103", self.line(archers, ammo_rate={10103: 0.01}))
        self.assertIn("#10103 (inf, in range) 149 m from enemy #20101 (in melee)", self.line(archers))


class RomeIdleNear(GameData):
    def test_rome_names_none(self):
        state = State(t=100, units=[unit(10101, 0, 0), *FIGHT])
        self.assertFalse(any("STANDING IDLE" in s for s in predictions(BattleStart(ai_alliance=0), state)))
