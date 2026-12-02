"""The hook's first Attila state has no ability keys: the first plan waits for them, and the briefing is built again
when a unit type or its abilities first appear."""

from __future__ import annotations

import asyncio

from rome_ai.executor import Executor
from rome_ai.general import RuleGeneral, _user_message
from rome_ai.plan import Plan
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession
from rome_ai.units_db import describe_battle_units

from .support import GameData, Writer


def spears(**kw) -> Unit:
    return Unit(id=20101, alliance=1, name="masqal", category="infantry", cls="spearmen", x=0, y=300, heading=180,
                soldiers=100, max_soldiers=100, morale=1, fatigue=0, **kw)


FOE = Unit(id=10101, alliance=0, name="foe", category="infantry", cls="heavy", x=0, y=-300, heading=0,
           soldiers=100, max_soldiers=100, morale=1, fatigue=0)


class Session(GameData):
    game = "attila"

    def session(self) -> BattleSession:
        s = BattleSession(RuleGeneral(), 8.0, Writer())
        s.game = self.game
        s.start = BattleStart(game=self.game)
        s.executor = Executor(s.start)
        return s

    def state(self, s: BattleSession, t: float, **kw) -> None:
        asyncio.run(s.on_state(State(t=t, units=[spears(**kw), FOE.model_copy()])))

    def first_plan(self, *states: State) -> list[Plan | None]:
        """The plan after each state, with the plan loop running."""
        s = self.session()
        plans = []

        async def run() -> None:
            loop = asyncio.ensure_future(s._plan_loop())
            for state in states:
                await s.on_state(state)
                await asyncio.sleep(0.3)
                plans.append(s.plan)
            loop.cancel()

        asyncio.run(run())
        return plans


class Briefing(Session):
    def test_abilities_that_come_after_the_first_state(self):
        s = self.session()
        self.state(s, 0.5)
        _user_message(s.start, s.state, None)
        self.assertNotIn("frenzy", s.start.briefing)
        self.state(s, 1.0, abilities=["frenzy"])
        _user_message(s.start, s.state, None)
        self.assertIn("frenzy", s.start.briefing)
        briefing = s.start.briefing
        self.state(s, 1.5, abilities=["frenzy"])
        self.assertIs(s.start.briefing, briefing)

    def test_no_speeds_seen_so_far(self):
        self.assertNotIn("RUN", describe_battle_units([spears(walk_speed=0.0, run_speed=0.1)]))

    def test_first_plan_waits_for_the_keys(self):
        plans = self.first_plan(*(State(t=t, units=[spears(), FOE.model_copy()]) for t in (0.5, 1.5, 2.0)))
        self.assertEqual([p is not None for p in plans], [False, False, True])


class RomeBriefing(Session):
    game = "rome-remastered"

    def test_abilities_that_come_after_the_first_state(self):
        s = self.session()
        s.start.briefing = "fixed"
        self.state(s, 1.0, abilities=["frenzy"])
        self.assertEqual(s.start.briefing, "fixed")

    def test_first_plan_at_the_first_state(self):
        self.assertIsNotNone(self.first_plan(State(t=0.5, units=[spears(), FOE.model_copy()]))[0])
