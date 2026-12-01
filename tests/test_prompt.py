"""The text the model gets: system prompt, battle report and plan schema, for one made-up battle per game.

The Rome files must stay byte-identical through the game split; the Attila files show every change to what an
Attila general reads.
"""

from __future__ import annotations

import asyncio
import json

from rome_ai.general import RuleGeneral, _user_message, system_prompt
from rome_ai.plan import Plan
from rome_ai.protocol import BattleStart, MapInfo, State, Unit
from rome_ai.server import RULES_FILE, STRATEGY_FILE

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
    def u(i, alliance, name, category, cls, game_class, x, y, heading, men, state="steady", **kw):
        return Unit(id=i, alliance=alliance, name=name, category=category, cls=cls, x=x, y=y, heading=heading,
                    soldiers=men, max_soldiers=men, morale=0.9, fatigue=0, game_class=game_class, morale_state=state,
                    **kw)

    return [
        u(20101, 1, "att_test_bodyguard", "general", "heavy", "cav_shk", 0, 340, 180, 80),
        u(20102, 1, "att_test_spears", "infantry", "spearmen", "inf_spr", -60, 300, 180, 160),
        u(20103, 1, "att_test_archers", "missile", "missile", "inf_mis", 60, 320, 180, 120, range_m=150.0),
        u(10101, 0, "att_test_swords", "infantry", "heavy", "inf_mel", -40, -100, 0, 160, "eager", action="moving"),
        u(10102, 0, "att_test_horse_archers", "cavalry", "light", "cav_mis", 200, -80, 315, 80, "shaken",
          range_m=120.0, action="running"),
    ]


class Prompt(GameData):
    units = staticmethod(rome_units)

    def battle(self) -> tuple[BattleStart, State]:
        start = BattleStart(ai_alliance=1, player_is_attacker=True, map=MapInfo(notes="open grassland"))
        return start, State(t=42.0, stage=5, units=self.units())

    def test_system_prompt(self):
        rules = RULES_FILE.read_text(encoding="utf-8")
        strategy = STRATEGY_FILE.read_text(encoding="utf-8")
        start, state = self.battle()
        _user_message(start, state, None)  # builds the briefing the system prompt carries, if any
        check_expected(self, f"{self.game}_system_prompt.txt", system_prompt(rules, start.briefing, strategy))

    def test_battle_report(self):
        start, state = self.battle()
        first = _user_message(start, state, None)
        plan = asyncio.run(RuleGeneral().plan(start, state, None))
        state.plan_since = 40.0
        check_expected(self, f"{self.game}_battle_report.txt",
                       first + "\n\n=== with a plan in force ===\n\n" + _user_message(start, state, plan))

    def test_plan_schema(self):
        check_expected(self, f"{self.game}_plan_schema.json",
                       json.dumps(Plan.model_json_schema(), indent=1, sort_keys=True) + "\n")


class AttilaPrompt(Prompt):
    game = "attila"
    units = staticmethod(attila_units)
