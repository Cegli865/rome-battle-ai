"""Attila: an enemy unit that routs while broken can rally and fight again, so it stays a target until it is
shattered."""

from __future__ import annotations

from rome_ai.describe import describe
from rome_ai.executor import Executor
from rome_ai.plan import Condition, ConditionOrder, GroupOrder, Plan, UnitGroup
from rome_ai.protocol import BattleStart, Order, State, Unit
from rome_ai.reflexes import ReflexEngine

from .support import GameData


def unit(uid: int, x: float, y: float, action: str = "idle", morale_state: str | None = None) -> Unit:
    return Unit(id=uid, alliance=1 if uid > 20000 else 0, name="test unit", category="cavalry", cls="heavy", x=x, y=y,
                heading=0, soldiers=60, max_soldiers=100, morale=1, fatigue=0, action=action,
                morale_state=morale_state)


OURS = unit(10101, 0, 0)
BROKEN = unit(20101, 0, 100, "routing", "broken")
SHATTERED = unit(20101, 0, 100, "routing", "shattered")
FIGHTING = unit(20102, 50, 50)
START = BattleStart(game="attila", ai_alliance=0)


class BrokenRouters(GameData):
    game = "attila"

    def attack(self, target: Unit) -> Order:
        group = GroupOrder(name="cav", unit_ids=[OURS.id], task="attack", target_unit=target.id)
        out = Executor(START).tick(State(t=10, units=[OURS, target, FIGHTING]),
                                   Plan(intent="", note="", groups=[group]))
        return next(o for o in out if getattr(o, "unit", None) == OURS.id)

    def test_an_attack_keeps_after_a_broken_unit(self):
        o = self.attack(BROKEN)
        self.assertEqual((o.cmd, o.target), ("attack", BROKEN.id))

    def test_an_attack_turns_from_a_shattered_unit(self):
        o = self.attack(SHATTERED)
        self.assertEqual((o.cmd, o.target), ("attack", FIGHTING.id))

    def test_a_set_attack_keeps_after_its_target_once_it_breaks(self):
        group = GroupOrder(name="cav", unit_ids=[OURS.id], task="attack", target_set="foes")
        p = Plan(intent="", note="", groups=[group], unit_groups=[UnitGroup(name="foes", units=[20101, FIGHTING.id])])
        executor = Executor(START)
        executor.new_plan(p)
        near = unit(20101, 0, 30)
        first = executor.tick(State(t=10, units=[OURS, near, FIGHTING]), p)
        self.assertIn(("attack", near.id), [(o.cmd, getattr(o, "target", None)) for o in first])
        broken = near.model_copy(update={"action": "routing", "morale_state": "broken"})
        later = executor.tick(State(t=11, units=[OURS, broken, FIGHTING]), p)
        self.assertNotIn(FIGHTING.id, [getattr(o, "target", None) for o in later])

    def test_an_enemy_rout_condition_waits_until_the_enemy_is_shattered(self):
        routed = Condition(event="routed", side="enemy", then=ConditionOrder(task="halt"))
        group = GroupOrder(name="cav", unit_ids=[OURS.id], task="move", target_point=[0, -100], conditions=[routed])
        p = Plan(intent="", note="", groups=[group])
        engine = ReflexEngine(START)
        engine.new_plan(p)
        self.assertEqual(engine.effective(State(t=10, units=[OURS, BROKEN, FIGHTING]), p, {})[0][0].task, "move")
        self.assertEqual(engine.effective(State(t=11, units=[OURS, SHATTERED, FIGHTING]), p, {})[0][0].task, "halt")

    def test_the_report_places_a_broken_unit(self):
        report = describe(START, State(t=10, units=[OURS, BROKEN, FIGHTING]), static=False)
        self.assertIn("routing, can still rally (broken): #20101 (0,100) 60 men", report)
        self.assertNotIn("out of action", report)

    def test_the_report_puts_a_shattered_unit_out_of_action(self):
        report = describe(START, State(t=10, units=[OURS, SHATTERED, FIGHTING]), static=False)
        self.assertIn("out of action: #20101", report)
        self.assertNotIn("can still rally", report)
