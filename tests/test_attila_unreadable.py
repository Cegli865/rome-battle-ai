"""A unit the Attila battle script fails to read keeps its last report; a destroyed unit, which also leaves the list,
does not."""

from __future__ import annotations

import asyncio

from rome_ai.describe import _line
from rome_ai.executor import Executor
from rome_ai.general import RuleGeneral
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession

from .support import GameData, Writer


def unit(i: int, alliance: int, y: float) -> Unit:
    return Unit(id=i, alliance=alliance, name="spears", category="infantry", cls="spearmen", x=0, y=y,
                heading=180 * alliance, soldiers=100, max_soldiers=100, morale=1, fatigue=0)


OURS, FOE = unit(20101, 1, 300), unit(10101, 0, -300)


class Unreadable(GameData):
    game = "attila"

    def states(self, *states: State) -> State:
        s = BattleSession(RuleGeneral(), 8.0, Writer())
        s.game = self.game
        s.start = BattleStart(game=self.game)
        s.executor = Executor(s.start)

        async def run() -> None:
            for state in states:
                await s.on_state(state)

        asyncio.run(run())
        return s.state

    def test_keeps_the_last_report(self):
        state = self.states(State(t=1.0, units=[OURS.model_copy(), FOE.model_copy()]),
                            State(t=1.5, units=[FOE.model_copy()], unreadable=[20101]),
                            State(t=2.5, units=[FOE.model_copy()], unreadable=[20101]))
        kept = next(u for u in state.units if u.id == 20101)
        self.assertEqual((kept.no_report_s, kept.y), (1.5, 300))
        self.assertIn("NO REPORT for 2 s - as last seen: 100/100", _line(kept, [FOE]))

    def test_read_again(self):
        state = self.states(State(t=1.0, units=[OURS.model_copy(), FOE.model_copy()]),
                            State(t=1.5, units=[FOE.model_copy()], unreadable=[20101]),
                            State(t=2.0, units=[OURS.model_copy(), FOE.model_copy()]))
        self.assertNotIn("NO REPORT", _line(next(u for u in state.units if u.id == 20101), [FOE]))

    def test_destroyed_unit_leaves(self):
        state = self.states(State(t=1.0, units=[OURS.model_copy(), FOE.model_copy()]),
                            State(t=1.5, units=[FOE.model_copy()]))
        self.assertEqual([u.id for u in state.units], [10101])
