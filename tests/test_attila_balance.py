"""The Attila report compares the armies arm by arm and names the fight each side wins."""

from __future__ import annotations

from rome_ai import units_attila
from rome_ai.describe import _balance
from rome_ai.protocol import Unit

from .support import GameData


def unit(i: int, alliance: int, name: str, game_class: str, category: str = "infantry", men: int = 160,
         ammo: float | None = None) -> Unit:
    return Unit(id=i, alliance=alliance, name=name, category=category, cls="missile", game_class=game_class, x=0, y=0,
                heading=0, soldiers=men, max_soldiers=men, morale=1, fatigue=0, ammo=ammo)


class Balance(GameData):
    game = "attila"

    def setUp(self):
        super().setUp()
        for name, m in (("archers", 150.0), ("onager", 500.0), ("darts", 50.0), ("bows", 150.0)):
            units_attila.GAME_RANGES[name] = m
            self.addCleanup(units_attila.GAME_RANGES.pop, name)

    def test_outshot(self):
        ours = [unit(20101, 1, "archers", "inf_mis", "missile", ammo=1.0)]
        his = [unit(10100 + k, 0, "archers", "inf_mis", "missile", ammo=1.0) for k in range(3)]
        self.assertIn("RANGED: the enemy is much stronger - you lose a shootout (160 vs 480", "\n".join(_balance(ours, his)))

    def test_shooters_without_ammunition(self):
        ours = [unit(20101, 1, "archers", "inf_mis", "missile", ammo=0.5)]
        his = [unit(10101, 0, "archers", "inf_mis", "missile", ammo=0.0)]
        self.assertIn("you are much stronger - you win a shootout (80 vs 0", "\n".join(_balance(ours, his)))

    def test_melee_units_count_only_with_bows(self):
        ours = [unit(20101, 1, "archers", "inf_mis", "missile", ammo=1.0)]
        his = [unit(10101, 0, "darts", "inf_mel", ammo=1.0), unit(10102, 0, "bows", "inf_mel", ammo=1.0)]
        self.assertIn("(160 vs 160 missile men", "\n".join(_balance(ours, his)))

    def test_only_he_has_artillery(self):
        his = [unit(10101, 0, "onager", "art_fld", "siege", men=40, ammo=0.5)]
        self.assertIn("yours 0, his 1, range up to 500 m - only he has it", "\n".join(_balance([], his)))

    def test_arms_without_units_left_out(self):
        lines = _balance([unit(20101, 1, "horse", "cav_shk", "cavalry", men=80)],
                         [unit(10101, 0, "horse", "cav_mel", "cavalry", men=200)])
        self.assertEqual(lines[1:], ["  CAVALRY: the enemy is much stronger - you lose a cavalry fight (80 vs 200 men)"])
