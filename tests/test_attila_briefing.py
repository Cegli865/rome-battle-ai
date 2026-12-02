"""The Attila briefing is built again when a unit type or its abilities first appear: the hook's first state has none."""

from __future__ import annotations

import asyncio

from rome_ai.executor import Executor
from rome_ai.general import RuleGeneral, _user_message
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession

from .support import GameData, Writer


def spears(**kw) -> Unit:
    return Unit(id=20101, alliance=1, name="masqal", category="infantry", cls="spearmen", x=0, y=300, heading=180,
                soldiers=100, max_soldiers=100, morale=1, fatigue=0, **kw)


FOE = Unit(id=10101, alliance=0, name="foe", category="infantry", cls="heavy", x=0, y=-300, heading=0,
           soldiers=100, max_soldiers=100, morale=1, fatigue=0)


class Briefing(GameData):
    game = "attila"

    def session(self) -> BattleSession:
        s = BattleSession(RuleGeneral(), 8.0, Writer())
        s.game = self.game
        s.start = BattleStart(game=self.game)
        s.executor = Executor(s.start)
        return s

    def state(self, s: BattleSession, t: float, **kw) -> None:
        asyncio.run(s.on_state(State(t=t, units=[spears(**kw), FOE.model_copy()])))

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


class RomeBriefing(Briefing):
    game = "rome-remastered"

    def test_abilities_that_come_after_the_first_state(self):
        s = self.session()
        s.start.briefing = "fixed"
        self.state(s, 1.0, abilities=["frenzy"])
        self.assertEqual(s.start.briefing, "fixed")
