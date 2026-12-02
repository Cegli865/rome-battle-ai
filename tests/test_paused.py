"""When the plan loop asks for no plan: while no state comes in (Attila's battle script sends none while the game is paused,
and sends no pause), and, in Attila, while only our own units march."""

from __future__ import annotations

import asyncio
import time

from rome_ai.executor import Executor
from rome_ai.general import RuleGeneral
from rome_ai.plan import Plan
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import QUIET_MAX_GAP, BattleSession

from .support import GameData, Writer

UNITS = [Unit(id=20101, alliance=1, name="spears", category="infantry", cls="spearmen", x=0, y=300, heading=180,
              soldiers=100, max_soldiers=100, morale=1, fatigue=0),
         Unit(id=10101, alliance=0, name="spears", category="infantry", cls="spearmen", x=0, y=-300, heading=0,
              soldiers=100, max_soldiers=100, morale=1, fatigue=0)]


class Paused(GameData):
    game = "attila"

    def test_no_periodic_plan_without_a_new_state(self):
        s = BattleSession(RuleGeneral(), 8.0, Writer())
        s.game = self.game
        s.start = BattleStart(game=self.game)
        s.executor = Executor(s.start)
        asyncio.run(s.on_state(State(t=91.5, units=[u.model_copy() for u in UNITS])))
        s.planned_state, s.plan = s.state, Plan(intent="hold", note="", groups=[])
        s.last_plan_at = time.monotonic() - QUIET_MAX_GAP
        self.assertIsNone(s._changed_since_plan())
        asyncio.run(s.on_state(State(t=92.0, units=[u.model_copy() for u in UNITS])))
        self.assertEqual(s._changed_since_plan(), "periodic")


class OwnMarches(GameData):
    """Attila: a march of our own units is the general's own order, so only its end asks for a plan."""

    game = "attila"

    def session(self, start: BattleStart) -> BattleSession:
        s = BattleSession(RuleGeneral(), 8.0, Writer())
        s.game, s.start = self.game, start
        s.executor = Executor(start)
        asyncio.run(s.on_state(State(t=10.0, units=[u.model_copy(update={"action": "moving"}) for u in UNITS])))
        s.planned_state, s.plan = s.state, Plan(intent="advance", note="", groups=[])
        s.last_plan_at = time.monotonic()
        return s

    def moved(self, s: BattleSession, unit: int, action: str = "moving") -> str | None:
        units = [u.model_copy(update={"action": "moving"}) for u in UNITS]
        for u in units:
            if u.id == unit:
                u.y -= 100
                u.action = action
        asyncio.run(s.on_state(State(t=20.0, units=units)))
        return s._changed_since_plan()

    def test_our_march_asks_for_no_plan(self):
        self.assertIsNone(self.moved(self.session(BattleStart(game=self.game, ai_alliance=1)), 20101))

    def test_the_end_of_our_march_asks_for_a_plan(self):
        self.assertEqual(self.moved(self.session(BattleStart(game=self.game, ai_alliance=1)), 20101, "idle"),
                         "#20101 arrived")

    def test_an_enemy_march_asks_for_a_plan(self):
        self.assertEqual(self.moved(self.session(BattleStart(game=self.game, ai_alliance=1)), 10101), "#10101 moved")

    def test_rome_counts_our_march(self):
        start = BattleStart(game="rome-remastered", ai_alliance=1)
        self.assertEqual(self.moved(self.session(start), 20101), "#20101 moved")
