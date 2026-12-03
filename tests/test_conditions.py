"""Attila's conditions: the flat form of a reflex, whose order is a whole group order. The schema and the look-ahead
that both games share, and an enemy rout that fires a Rome reflex too."""

from __future__ import annotations

import unittest

from rome_ai.plan import (Condition, ConditionOrder, Event, GroupOrder, Lookahead, Plan, Reflex, ReflexOrder, UnitGroup,
                          plan_schema)
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.reflexes import ReflexEngine

FOE = Unit(id=10101, alliance=0, name="horse", category="cavalry", cls="heavy", x=0, y=0, heading=0,
           soldiers=60, max_soldiers=60, morale=1, fatigue=0)
OURS = Unit(id=20101, alliance=1, name="archers", category="missile", cls="missile", x=0, y=100, heading=180,
            soldiers=100, max_soldiers=100, morale=1, fatigue=0)
SHOOT_AND_KEEP_AWAY = ConditionOrder(task="attack", attack_type="shoot", keep_range_m=80, run=True)


def plan(conditions: list[Condition] | None = None, lookahead_condition: Condition | None = None) -> Plan:
    lookahead = [Lookahead(in_s=t, expect="", condition=lookahead_condition if t == 5 else None) for t in (2, 5, 10)]
    group = GroupOrder(name="archers", unit_ids=[OURS.id], task="move", target_point=[0, 150], engage_within_m=30,
                       lookahead=lookahead, conditions=conditions)
    return Plan(intent="", note="", groups=[group], unit_groups=[UnitGroup(name="enemy cavalry", units=[FOE.id])])


class Conditions(unittest.TestCase):
    def setUp(self):
        self.engine = ReflexEngine(BattleStart(game="attila"))

    def run_tick(self, p: Plan, t: float = 10.0) -> GroupOrder:
        self.engine.new_plan(p)
        groups, _ = self.engine.effective(State(t=t, units=[OURS, FOE]), p, {})
        return groups[0]

    def test_the_whole_order_replaces_the_group_order(self):
        near = Condition(event="near", within_m=120, enemies=["enemy cavalry"], then=SHOOT_AND_KEEP_AWAY)
        g = self.run_tick(plan([near]))
        self.assertEqual((g.task, g.target_unit, g.attack_type, g.keep_range_m), ("attack", FOE.id, "shoot", 80))
        self.assertIsNone(g.engage_within_m)  # left out of then: the default, not the old value
        self.assertIsNone(g.target_point)

    def test_a_condition_that_does_not_happen_waits(self):
        far = Condition(event="near", within_m=50, then=SHOOT_AND_KEEP_AWAY)
        self.assertEqual(self.run_tick(plan([far])).task, "move")
        self.assertEqual(self.engine.status(self.engine.plan, State(t=10, units=[OURS, FOE])),
                         ["\nYOUR CONDITIONS (of the orders in force):",
                          "  'archers' condition #1: waiting for near within_m=50.0 -> attack"])

    def test_watch_names_other_units(self):
        other = Condition(event="near", within_m=120, watch=["enemy cavalry"], then=ConditionOrder(task="halt"))
        self.assertEqual(self.run_tick(plan([other])).task, "move")  # the enemy set watches no unit of ours

    def test_an_enemy_rout_fires(self):
        routed = Condition(event="routed", side="enemy", enemies=["enemy cavalry"], then=ConditionOrder(task="halt"))
        self.engine.new_plan(p := plan([routed]))
        self.assertEqual(self.engine.effective(State(t=10, units=[OURS, FOE]), p, {})[0][0].task, "move")
        fled = FOE.model_copy(update={"action": "routing"})
        self.assertEqual(self.engine.effective(State(t=11, units=[OURS, fled]), p, {})[0][0].task, "halt")

    def test_a_look_ahead_condition_fires_with_its_label(self):
        after = Condition(event="after", seconds=0, then=ConditionOrder(task="halt"))
        self.assertEqual(self.run_tick(plan(lookahead_condition=after)).task, "halt")
        self.assertIn(("archers", "5s"), self.engine.fired)


class Schema(unittest.TestCase):
    def test_attila_offers_conditions_only(self):
        defs = plan_schema("attila")["$defs"]
        self.assertNotIn("Reflex", defs)
        self.assertNotIn("reflexes", defs["GroupOrder"]["properties"])
        self.assertIn("conditions", defs["GroupOrder"]["properties"])

    def test_rome_offers_reflexes_only(self):
        defs = plan_schema("rome-remastered")["$defs"]
        self.assertNotIn("Condition", defs)
        self.assertNotIn("conditions", defs["GroupOrder"]["properties"])

    def test_no_game_requires_attack_type_of_a_move(self):
        attila, rome = plan_schema("attila")["$defs"], plan_schema("rome-remastered")["$defs"]
        self.assertNotIn("attack_type", attila["GroupOrder"]["required"] + attila["ConditionOrder"]["required"])
        self.assertNotIn("attack_type", rome["GroupOrder"]["required"] + rome["ReflexOrder"]["required"])

    def test_a_group_looks_ahead_only_to_the_moments_it_answers(self):
        for game in ("attila", "rome-remastered"):
            group = plan_schema(game)["$defs"]["GroupOrder"]
            self.assertNotIn("lookahead", group["required"])
            self.assertNotIn("minItems", group["properties"]["lookahead"])


class LookaheadCount(unittest.TestCase):
    group = {"name": "archers", "unit_ids": [10101], "task": "halt",
             "lookahead": [{"in_s": 5, "expect": "cavalry comes", "condition": None}]}

    def test_an_answer_may_give_fewer_moments(self):
        self.assertEqual(len(GroupOrder.model_validate(self.group).lookahead), 1)
        self.assertEqual(GroupOrder.model_validate({k: v for k, v in self.group.items() if k != "lookahead"}).lookahead,
                         [])


class RomeReflex(unittest.TestCase):
    def test_an_enemy_rout_fires(self):
        engine = ReflexEngine(BattleStart(game="rome-remastered"))
        hold = Reflex(event=Event(type="routed", side="enemy"), order=ReflexOrder(type="hold"))
        p = Plan(intent="", note="", groups=[GroupOrder(name="archers", unit_ids=[OURS.id], task="move",
                                                        target_point=[0, 150], reflexes=[hold])])
        engine.new_plan(p)
        self.assertEqual(engine.effective(State(t=10, units=[OURS, FOE]), p, {})[0][0].task, "move")
        fled = FOE.model_copy(update={"action": "routing"})
        self.assertEqual(engine.effective(State(t=11, units=[OURS, fled]), p, {})[0][0].task, "halt")
