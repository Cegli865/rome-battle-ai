"""The executor sends each game's hook only the orders that hook carries out."""

from __future__ import annotations

import unittest

from rome_ai.executor import Executor
from rome_ai.general import NO_LOOKAHEAD
from rome_ai.plan import GroupOrder, Plan
from rome_ai.protocol import SHARED_ORDERS, BattleStart, State, Unit


def orders(game: str) -> set[str]:
    general = Unit(id=20101, alliance=1, name="test general", category="general", cls="heavy", x=0, y=300,
                   heading=180, soldiers=30, max_soldiers=30, morale=0.5, fatigue=0, rally=0)
    foe = Unit(id=10101, alliance=0, name="test foe", category="infantry", cls="heavy", x=0, y=-300, heading=0,
               soldiers=100, max_soldiers=100, morale=1, fatigue=0)
    group = GroupOrder(name="general", unit_ids=[20101], task="move", target_point=[0, 250], rally=True,
                       formation="wedge", lookahead=NO_LOOKAHEAD)
    executor = Executor(BattleStart(game=game))
    return {o.cmd for o in executor.tick(State(t=10, units=[general, foe]), Plan(intent="", note="", groups=[group]))}


class GameOrders(unittest.TestCase):
    def test_rome_gets_its_own_orders(self):
        self.assertIn("rally", orders("rome-remastered"))

    def test_attila_gets_only_shared_orders(self):
        sent = orders("attila")
        self.assertIn("move", sent)
        self.assertLessEqual(sent, SHARED_ORDERS)
