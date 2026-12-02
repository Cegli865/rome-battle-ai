"""No model call while every unit of the AI routs; the plans start again when one rallies."""

from __future__ import annotations

import asyncio
import unittest

from rome_ai.executor import Executor
from rome_ai.plan import Plan
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession

from .support import Writer


class CountingGeneral:
    rules = strategy = ""

    def __init__(self) -> None:
        self.calls = 0

    async def plan(self, start: BattleStart, state: State, previous: Plan | None, message: str) -> Plan:
        self.calls += 1
        return Plan(intent="", note="", groups=[])


def unit(i: int, alliance: int, action: str) -> Unit:
    return Unit(id=i, alliance=alliance, name="spears", category="infantry", cls="heavy", x=0, y=300 * alliance,
                heading=0, soldiers=100, max_soldiers=100, morale=1, fatigue=0, action=action)


class AttilaRouted(unittest.TestCase):
    game = "attila"

    def plans(self, *actions: str) -> int:
        general = CountingGeneral()
        session = BattleSession(general, 8.0, Writer())
        session.start = BattleStart(game=self.game)
        session.executor = Executor(session.start)
        session.state = State(t=300, units=[unit(20101 + k, 1, a) for k, a in enumerate(actions)]
                              + [unit(10101, 0, "melee")])

        async def run() -> None:
            try:
                await asyncio.wait_for(session._plan_loop(), 0.2)
            except asyncio.TimeoutError:
                pass

        asyncio.run(run())
        return general.calls

    def test_all_routing(self):
        self.assertEqual(self.plans("routing", "routing"), 0)

    def test_one_still_fights(self):
        self.assertEqual(self.plans("routing", "melee"), 1)


class RomePlansOn(AttilaRouted):
    game = "rome-remastered"

    def test_all_routing(self):
        self.assertEqual(self.plans("routing", "routing"), 1)
