"""What the server works out for Attila, whose script sends no speeds.

Rome reports them from the game, so its units are left as they come.
"""

from __future__ import annotations

import asyncio
import unittest

from rome_ai.executor import Executor
from rome_ai.general import RuleGeneral
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession

from .support import Writer


def unit(i: int, alliance: int, x: float, y: float, action: str = "idle", name: str = "spears") -> Unit:
    return Unit(id=i, alliance=alliance, name=name, category="infantry", cls="heavy", x=x, y=y, heading=0,
                soldiers=100, max_soldiers=100, morale=1, fatigue=0, action=action)


class AttilaFacts(unittest.TestCase):
    game = "attila"

    def setUp(self):
        self.session = BattleSession(RuleGeneral(), 8.0, Writer())
        self.session.game = self.game
        self.session.start = BattleStart(game=self.game)
        self.session.executor = Executor(self.session.start)

    def state(self, t: float, *units: Unit) -> State:
        msg = State(t=t, units=list(units))
        asyncio.run(self.session.on_state(msg))
        return msg

    def run_speed_seen(self) -> float:
        for t in range(10, 18):  # 6 m/s at a run, for 7 s
            msg = self.state(t, unit(20101, 1, 0, 6 * (t - 10), action="running", name="horse"),
                             unit(20102, 1, 50, 0, name="horse"), unit(10101, 0, 0, 900))
        return msg.units[1].run_speed

    def test_speed_of_a_type_from_what_it_did(self):
        self.assertAlmostEqual(self.run_speed_seen(), 6.0)


class RomeLeftAsReported(AttilaFacts):
    game = "rome-remastered"

    def test_speed_of_a_type_from_what_it_did(self):
        self.assertEqual(self.run_speed_seen(), 0.0)
