"""No plan while no state comes in: Attila's battle script sends none while the game is paused, and sends no pause."""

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
