"""A group whose order the next plan repeats keeps its executor state: flank progress, home, fired reflexes and the
start of its `after` timer.

Rome keeps the flank progress and the home too, but clears every reflex on every plan, as its prompt says.
"""

from __future__ import annotations

import unittest

from rome_ai.executor import Executor
from rome_ai.general import NO_LOOKAHEAD
from rome_ai.plan import Event, GroupOrder, Plan, Reflex, ReflexOrder
from rome_ai.protocol import BattleStart, State, Unit

FOE = Unit(id=10101, alliance=0, name="foe", category="infantry", cls="heavy", x=0, y=0, heading=0,
           soldiers=100, max_soldiers=100, morale=1, fatigue=0)


def ours(x: float, y: float) -> Unit:
    return Unit(id=20101, alliance=1, name="ours", category="cavalry", cls="heavy", x=x, y=y, heading=0,
                soldiers=60, max_soldiers=60, morale=1, fatigue=0)


def plan(**order) -> Plan:
    return Plan(intent="", note="", groups=[GroupOrder(name="g", unit_ids=[20101], lookahead=NO_LOOKAHEAD, **order)])


def repeated(p: Plan) -> Plan:
    """The model's next plan: the same orders, with a new forecast in the look-ahead."""
    groups = [g.model_copy(update={"lookahead": [la.model_copy(update={"expect": "the same again"})
                                                 for la in g.lookahead]}) for g in p.groups]
    return p.model_copy(update={"groups": groups})


class AttilaKeepsState(unittest.TestCase):
    game = "attila"
    kept_reflexes = True

    def setUp(self):
        self.executor = Executor(BattleStart(game=self.game))

    def start(self, p: Plan, unit: Unit, t: float = 10.0) -> None:
        self.executor.new_plan(p)
        self.executor.tick(State(t=t, units=[unit, FOE]), p)

    def test_flank_progress(self):
        p = plan(task="attack", target_unit=FOE.id, attack_from="rear", attack_type="melee")
        self.start(p, ours(0, -45))  # on the stand-off point behind the foe, which faces north
        self.assertIn(20101, self.executor.flanked)
        self.executor.new_plan(repeated(p))
        self.assertIn(20101, self.executor.flanked)

    def test_home_of_a_halt_group(self):
        p = plan(task="halt", engage_within_m=40)
        self.start(p, ours(0, 100))
        self.executor.tick(State(t=11, units=[ours(0, 30), FOE]), p)  # chased the foe
        self.executor.new_plan(repeated(p))
        self.executor.tick(State(t=12, units=[ours(0, 30), FOE]), repeated(p))
        self.assertEqual(self.executor.homes[20101], (0, 100))

    def test_fired_reflex(self):
        hold = Reflex(event=Event(type="after", seconds=1), order=ReflexOrder(type="hold"))
        p = plan(task="move", target_point=[0, 300], reflexes=[hold])
        self.start(p, ours(0, 100))
        self.executor.tick(State(t=11, units=[ours(0, 100), FOE]), p)
        self.assertIn("g", self.executor.reflexes.overrides)
        self.executor.new_plan(repeated(p))
        self.assertEqual("g" in self.executor.reflexes.overrides, self.kept_reflexes)
        self.assertEqual(bool(self.executor.reflexes.fired), self.kept_reflexes)

    def test_after_counts_from_the_plan_that_set_it(self):
        hold = Reflex(event=Event(type="after", seconds=5), order=ReflexOrder(type="hold"))
        p = plan(task="move", target_point=[0, 300], reflexes=[hold])
        self.start(p, ours(0, 100))  # t=10
        self.executor.new_plan(repeated(p))
        self.executor.tick(State(t=13, units=[ours(0, 100), FOE]), repeated(p))
        self.executor.tick(State(t=15.5, units=[ours(0, 100), FOE]), repeated(p))
        self.assertEqual(bool(self.executor.reflexes.fired), self.kept_reflexes)

    def test_changed_order_resets(self):
        p = plan(task="attack", target_unit=FOE.id, attack_from="rear", attack_type="melee")
        self.start(p, ours(0, -45))
        self.executor.new_plan(plan(task="attack", target_unit=FOE.id, attack_from="left", attack_type="melee"))
        self.assertNotIn(20101, self.executor.flanked)


class RomeKeepsState(AttilaKeepsState):
    game = "rome-remastered"
    kept_reflexes = False

    def test_a_group_a_reflex_switched_goes_back_to_its_order(self):
        aside = Reflex(event=Event(type="after", seconds=1), order=ReflexOrder(type="move", target_point=[100, 100]))
        p = plan(task="move", target_point=[0, 300], reflexes=[aside])
        self.start(p, ours(0, 100))
        self.executor.tick(State(t=11, units=[ours(0, 100), FOE]), p)  # laid out at the reflex's point
        self.executor.new_plan(repeated(p))
        orders = self.executor.tick(State(t=12, units=[ours(0, 100), FOE]), repeated(p))
        self.assertEqual([(o.cmd, o.x, o.y) for o in orders], [("move", 0, 300)])
