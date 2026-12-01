from __future__ import annotations

import unittest
from types import SimpleNamespace

from rome_ai import units_attila, units_db, units_rome

from .support import GameData, check_expected


def unit(i, name, category, x, y, heading=0.0, width=0, game_class=None, run=0.0, abilities=None):
    return SimpleNamespace(id=i, name=name, category=category, x=x, y=y, heading=heading, width_men=width,
                           game_class=game_class, walk_speed=run / 2, run_speed=run, charge_speed=run * 1.2,
                           abilities=abilities)


def report(units) -> str:
    lines = [units_db.describe_battle_units(units)]
    for u in units:
        lines.append(f"{u.name}: range {units_db.missile_range(u.name)}, spacing "
                     f"{units_db.file_spacing(u.name, u.category)}, frontage {units_db.frontage_m(u)}")
    lines.append(f"gaps: {units_db.line_gaps(units)}")
    lines.append(f"gaps facing north: {units_db.line_gaps(units, 0.0)}")
    return "\n".join(lines) + "\n"


class RomeUnits(GameData):
    def test_unit_data(self):
        units = [unit(1, "hastati", "infantry", 0, 0, width=40, run=4.5),
                 unit(2, "triarii", "infantry", 60, 3, width=20, run=4.0),
                 unit(3, "archers", "missile", 100, -20, width=30, run=4.5),
                 unit(4, "onager", "siege", 200, 0, run=3.0),
                 unit(5, "equites", "cavalry", 300, 0, heading=90, width=15, run=10.0),
                 unit(6, "unknown type", "other", 400, 0, width=10)]
        check_expected(self, "units_rome.txt", report(units))


class AttilaUnits(GameData):
    game = "attila"

    def setUp(self):
        super().setUp()
        saved = dict(units_attila.GAME_RANGES)
        units_attila.GAME_RANGES["att_test_archers"] = 150.0
        self.addCleanup(lambda: (units_attila.GAME_RANGES.clear(), units_attila.GAME_RANGES.update(saved)))

    def test_unit_data(self):
        units = [unit(1, "att_test_archers", "missile", 0, 0, game_class="inf_mis", abilities=["precision_shot"]),
                 unit(2, "att_test_swords", "infantry", 40, 0, game_class="inf_mel",
                      abilities=["form_shield_wall", "form_testudo", "frenzy", "att_test_unknown_ability"]),
                 unit(3, "att_test_new_class", "other", 80, 0, game_class="new_class")]
        check_expected(self, "units_attila.txt", report(units))

    def test_never_reads_rome_data(self):
        units = [unit(1, "hastati", "infantry", 0, 0, width=40, game_class="inf_mel")]
        report(units)
        self.assertEqual(units_rome.database.cache_info().misses, 0)


def attila_unit(abilities, active=False, formation=0):
    return SimpleNamespace(abilities=abilities, ability_active=active, special_formation=formation)


class AttilaAbilities(unittest.TestCase):
    def test_nothing_on(self):
        self.assertIsNone(units_attila.ability_on(attila_unit(["form_shield_screen", "frenzy"])))

    def test_formation_by_its_code(self):
        u = attila_unit(["form_shield_wall", "form_wedge"], active=True, formation=10)
        self.assertEqual(units_attila.ability_on(u), "form_wedge")

    def test_only_formation_with_an_unknown_code(self):
        u = attila_unit(["form_pike_square", "frenzy"], active=True, formation=99)
        self.assertEqual(units_attila.ability_on(u), "form_pike_square")
        self.assertTrue(units_attila.stationary(u))

    def test_two_formations_with_an_unknown_code(self):
        u = attila_unit(["form_shield_wall", "form_testudo"], active=True, formation=99)
        self.assertIsNone(units_attila.ability_on(u))
        self.assertEqual(units_attila.ability_on(u, "form_testudo"), "form_testudo")

    def test_timed_ability(self):
        u = attila_unit(["form_shield_screen", "frenzy"], active=True)
        self.assertEqual(units_attila.ability_on(u), "frenzy")
        self.assertFalse(units_attila.stationary(u))
        two = attila_unit(["precision_shot", "quick_reload"], active=True)
        self.assertIsNone(units_attila.ability_on(two))
        self.assertEqual(units_attila.ability_on(two, "quick_reload"), "quick_reload")

    def test_every_ability_is_described(self):
        for key, a in units_attila.ABILITIES.items():
            self.assertTrue(a.name and a.effect, key)
            self.assertEqual(a.kind in ("formation", "stationary"), a.active_s is None, key)
