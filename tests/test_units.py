from __future__ import annotations

from types import SimpleNamespace

from rome_ai import units_attila, units_db, units_rome

from .support import GameData, check_expected


def unit(i, name, category, x, y, heading=0.0, width=0, game_class=None, run=0.0):
    return SimpleNamespace(id=i, name=name, category=category, x=x, y=y, heading=heading, width_men=width,
                           game_class=game_class, walk_speed=run / 2, run_speed=run, charge_speed=run * 1.2)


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
        units = [unit(1, "att_test_archers", "missile", 0, 0, game_class="inf_mis"),
                 unit(2, "att_test_swords", "infantry", 40, 0, game_class="inf_mel"),
                 unit(3, "att_test_new_class", "other", 80, 0, game_class="new_class")]
        check_expected(self, "units_attila.txt", report(units))

    def test_never_reads_rome_data(self):
        units = [unit(1, "hastati", "infantry", 0, 0, width=40, game_class="inf_mel")]
        report(units)
        self.assertEqual(units_rome.database.cache_info().misses, 0)
