"""Attila's references: a front toward the enemy by default, places that follow units, and targets in a named set."""

from __future__ import annotations

import unittest

from rome_ai.executor import Executor
from rome_ai.general import NO_LOOKAHEAD
from rome_ai.plan import GroupOrder, Place, Plan, UnitGroup
from rome_ai.protocol import BattleStart, State, Unit


def unit(i: int, x: float, y: float, heading: float = 0.0, alliance: int = 1) -> Unit:
    return Unit(id=i, alliance=alliance, name="spears", category="infantry", cls="spearmen", x=x, y=y,
                heading=heading, soldiers=100, max_soldiers=100, morale=1, fatigue=0)


CENTRE = [unit(20101, -20, 0), unit(20102, 20, 0)]  # a line facing north
RESERVE = unit(20103, 0, -200)
FOES = [unit(10101, 300, 300, alliance=0), unit(10102, 320, 300, alliance=0), unit(10103, 300, 320, alliance=0),
        unit(10104, -300, 600, alliance=0)]


def orders(game: str, reserve: GroupOrder) -> tuple[dict, Executor, Plan]:
    """The reserve's orders on the first tick, by unit, with the executor and the plan for later ticks."""
    executor = Executor(BattleStart(game=game))
    p = Plan(intent="", note="", groups=[GroupOrder(name="centre", unit_ids=[20101, 20102], task="halt",
                                                    lookahead=NO_LOOKAHEAD), reserve],
             unit_groups=[UnitGroup(name="enemy east", units=[10101, 10102, 10103])])
    executor.new_plan(p)
    out = executor.tick(State(t=10, units=CENTRE + [RESERVE] + FOES), p)
    return {o.unit: o for o in out if o.unit == RESERVE.id}, executor, p


def reserve(**order) -> GroupOrder:
    return GroupOrder(name="reserve", unit_ids=[RESERVE.id], lookahead=NO_LOOKAHEAD, **order)


class References(unittest.TestCase):
    def test_attila_faces_the_nearest_enemies_by_default(self):
        o = orders("attila", reserve(task="move", target_point=[0, -100]))[0][RESERVE.id]
        self.assertEqual(o.facing, 37.0)  # toward the centre of the three enemies to the north-east

    def test_rome_leaves_the_facing_to_the_march(self):
        self.assertIsNone(orders("rome-remastered", reserve(task="move", target_point=[0, -100]))[0][RESERVE.id].facing)

    def test_a_place_behind_a_group(self):
        o = orders("attila", reserve(task="move", place=Place(of="centre", side="behind", distance_m=80),
                                     facing_deg=0))[0][RESERVE.id]
        self.assertEqual((o.x, o.y), (0, -80))

    def test_a_place_beyond_the_right_end(self):
        o = orders("attila", reserve(task="move", place=Place(of="centre", side="right", distance_m=30)))[0][RESERVE.id]
        self.assertEqual((o.x, o.y), (50, 0))

    def test_a_place_toward_a_set(self):
        o = orders("attila", reserve(task="move", place=Place(of="centre", side="toward", toward="enemy east",
                                                              distance_m=100)))[0][RESERVE.id]
        self.assertEqual((round(o.x), round(o.y)), (71, 71))

    def test_the_group_follows_its_place(self):
        _, executor, p = orders("attila", reserve(task="move", place=Place(of="centre", side="behind", distance_m=80)))
        moved = [u.model_copy(update={"y": u.y + 50}) for u in CENTRE]
        out = executor.tick(State(t=11, units=moved + [RESERVE] + FOES), p)
        o = next(o for o in out if o.unit == RESERVE.id)
        self.assertEqual((o.x, o.y), (0, -30))

    def test_a_target_set_takes_its_nearest_unit_then_the_next(self):
        by_unit, executor, p = orders("attila", reserve(task="attack", target_set="enemy east", attack_type="melee"))
        self.assertEqual(by_unit[RESERVE.id].target, 10101)
        dead = [f.model_copy(update={"action": "dead", "soldiers": 0}) if f.id == 10101 else f for f in FOES]
        out = executor.tick(State(t=11, units=CENTRE + [RESERVE] + dead), p)
        self.assertEqual(next(o for o in out if o.unit == RESERVE.id).target, 10102)
