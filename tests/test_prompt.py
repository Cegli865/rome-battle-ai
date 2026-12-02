"""The text the model gets: system prompt, battle report and plan schema, for one made-up battle per game.

The Rome files must stay byte-identical through the game split; the Attila files show every change to what an
Attila general reads.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from rome_ai import prompts, units_attila
from rome_ai.general import RuleGeneral, _user_message, system_prompt
from rome_ai.plan import plan_schema
from rome_ai.protocol import BattleStart, MapInfo, State, Unit

from .support import GameData, check_expected


def rome_units() -> list[Unit]:
    def u(i, alliance, name, category, cls, x, y, heading, men, **kw):
        return Unit(id=i, alliance=alliance, name=name, category=category, cls=cls, x=x, y=y, heading=heading,
                    soldiers=men, max_soldiers=men, morale=0.8, fatigue=0.1, width_men=max(4, men // 4),
                    walk_speed=2.0, run_speed=4.5, **kw)

    return [
        u(20101, 1, "equites", "general", "heavy", 0, 340, 180, 30, rally=0),
        u(20102, 1, "hastati", "infantry", "heavy", -60, 300, 180, 160),
        u(20103, 1, "triarii", "infantry", "spearmen", 0, 300, 180, 80, formation="phalanx"),
        u(20104, 1, "archers", "missile", "missile", 60, 320, 180, 120, ammo=0.9),
        u(20105, 1, "onager", "siege", "other", 0, 400, 180, 20),
        u(10101, 0, "hastati", "infantry", "heavy", -40, -100, 0, 160, action="moving"),
        u(10102, 0, "equites", "cavalry", "light", 200, -80, 315, 60, action="running"),
    ]


def attila_units() -> list[Unit]:
    def u(i, alliance, name, category, cls, game_class, x, y, heading, men, state="steady", fatigue=0.0, **kw):
        return Unit(id=i, alliance=alliance, name=name, category=category, cls=cls, x=x, y=y, heading=heading,
                    soldiers=men, max_soldiers=men, morale=0.9, fatigue=fatigue, game_class=game_class,
                    morale_state=state, **kw)

    return [
        u(20101, 1, "att_test_bodyguard", "general", "heavy", "cav_shk", 0, 340, 180, 80, width_m=27.9,
          fatigue=0.26, fatigue_state="winded", abilities=["form_wedge"]),
        u(20102, 1, "att_test_spears", "infantry", "spearmen", "inf_spr", -60, 300, 180, 160, width_m=19.8,
          fatigue_state="fresh", abilities=["form_shield_screen", "frenzy"], ability_active=True, special_formation=7,
          elevation=12.0),
        u(20103, 1, "att_test_archers", "missile", "missile", "inf_mis", 60, 320, 180, 120, range_m=150.0, width_m=30.0,
          ammo=0.4, under_fire=True, abilities=["precision_shot"], ability_active=True),
        u(10101, 0, "att_test_swords", "infantry", "heavy", "inf_mel", -40, -100, 0, 160, "eager", action="moving",
          abilities=["form_shield_wall", "form_testudo"], elevation=2.0),
        u(10102, 0, "att_test_horse_archers", "cavalry", "light", "cav_mis", 200, -80, 315, 80, "shaken",
          range_m=120.0, action="running"),
    ]


class Prompt(GameData):
    units = staticmethod(rome_units)

    def battle(self) -> tuple[BattleStart, State]:
        start = BattleStart(ai_alliance=1, player_is_attacker=True, map=MapInfo(notes="open grassland"), game=self.game)
        return start, State(t=42.0, stage=5, units=self.units())

    def test_system_prompt(self):
        system, rules, strategy = (prompts.load(kind, self.game) for kind in ("system", "rules", "strategy"))
        start, state = self.battle()
        _user_message(start, state, None)  # builds the briefing the system prompt carries, if any
        check_expected(self, f"{self.game}_system_prompt.txt", system_prompt(system, rules, start.briefing, strategy))

    def test_battle_report(self):
        start, state = self.battle()
        first = _user_message(start, state, None)
        plan = asyncio.run(RuleGeneral().plan(start, state, None))
        state.plan_since = 40.0
        check_expected(self, f"{self.game}_battle_report.txt",
                       first + "\n\n=== with a plan in force ===\n\n" + _user_message(start, state, plan))

    def test_notes(self):
        start, state = self.battle()
        start.notes = [(10.0 * i, f"note {i}") for i in range(7)]
        report = _user_message(start, state, None)
        last = ["note 6"] if self.game == "attila" else [f"note {i}" for i in range(2, 7)]
        self.assertEqual([f"note {i}" for i in range(7) if f"note {i}" in report], last)

    def test_plan_schema(self):
        check_expected(self, f"{self.game}_plan_schema.json",
                       json.dumps(plan_schema(self.game), indent=1, sort_keys=True) + "\n")


class AttilaPrompt(Prompt):
    game = "attila"
    units = staticmethod(attila_units)

    def test_roster(self):
        start, state = self.battle()
        units_attila.GAME_RANGES["att_test_archers"] = 150.0
        self.addCleanup(units_attila.GAME_RANGES.pop, "att_test_archers")
        _user_message(start, state, None)  # builds the briefing
        self.assertIn("#20103 att_test_archers msl/msl range 150m", start.briefing)
        state.units.append(state.units[0].model_copy(update={"id": 20104, "y": 500}))  # came after the briefing
        lines = {line.split()[0]: line for line in _user_message(start, state, None).split("\n") if line.startswith("  #")}
        self.assertTrue(lines["#20103"].startswith("  #20103 (60,320) "))
        self.assertIn("; OUT OF RANGE", lines["#20103"])
        self.assertNotIn("150m", lines["#20103"])
        self.assertTrue(lines["#20104"].startswith("  #20104 att_test_bodyguard GENERAL/hvy (0,500) "))

    def test_far_enemies_on_one_course_share_a_line(self):
        start, state = self.battle()
        swords = next(u for u in state.units if u.id == 10101)
        state.units += [swords.model_copy(update={"id": i, "x": x, "y": -400.0, "soldiers": 100})
                        for i, x in ((10103, 0.0), (10104, 40.0), (10105, 80.0), (10106, 120.0))]
        state.velocity = {10103: (0.0, 2.0), 10104: (0.3, 2.0), 10105: (0.0, 2.1), 10106: (2.0, 0.0)}
        report = _user_message(start, state, None)
        self.assertIn("  #10103,#10104,#10105 together around (40,-400) h2: 300/480 men, moving 3° 2m/s; "
                      "your nearest #20102 ", report)
        self.assertIn("  #10106 (120,-400) ", report)  # another course
        self.assertIn("  #10101 (-40,-100) ", report)

    def test_ground_says_who_stands_higher_and_where_it_rises(self):
        start, state = self.battle()
        state.units = [u.model_copy(update={"elevation": 100 + u.x / 10}) for u in state.units]
        self.assertIn("\nGROUND: your army stands at 100 m on average, his at 108 m - HE STANDS 8 m HIGHER. Where the "
                      "units stand the ground rises toward the E, about 10 m in 100 m.\n", _user_message(start, state, None))


class PromptFiles(unittest.TestCase):
    def files(self, shared: str, rome: str) -> Path:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for folder, text in (("shared", shared), ("rome", rome)):
            (root / folder).mkdir()
            (root / folder / "rules.md").write_text(text, encoding="utf-8")
        return root

    def test_markers(self):
        root = self.files("A {game}.\n\n{{one}}\n\n{{missing}}\n\nB", "people only\n## one\n- first\n- second\n")
        self.assertEqual(prompts.load("rules", "rome-remastered", root), "A Rome: Total War.\n\n- first\n- second\n\nB")

    def test_marker_inside_a_line(self):
        root = self.files("units{{extra}} for missile units\n{{gone}}\nend", "## extra\n, skirmish\n")
        self.assertEqual(prompts.load("rules", "rome-remastered", root), "units, skirmish for missile units\nend")

    def test_section_without_marker(self):
        root = self.files("A", "## spelt_wrong\n- line\n")
        with self.assertRaises(ValueError):
            prompts.load("rules", "rome-remastered", root)
