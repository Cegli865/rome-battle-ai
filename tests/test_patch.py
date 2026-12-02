"""The new bridge's answers hold only the groups that change; apply_patch merges them into the orders in force."""

from __future__ import annotations

import asyncio
import unittest

from rome_ai.executor import Executor
from rome_ai.plan import GroupOrder, Lookahead, Plan, UnitGroup, apply_patch
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession

from .support import Writer

LOOKAHEAD = [Lookahead(in_s=t, expect="") for t in (2, 5, 10)]


def group(name: str, ids: list[int], **kw) -> GroupOrder:
    return GroupOrder(name=name, unit_ids=ids, task=kw.pop("task", "halt"), lookahead=LOOKAHEAD, **kw)


def plan(*groups: GroupOrder, **kw) -> Plan:
    return Plan(intent="", note="", groups=list(groups), **kw)


BOOK = plan(group("left", [1, 2], task="move", target_point=[0, 0], positions=[[0, 0], [10, 0]]),
            group("right", [3]), unit_groups=[UnitGroup(name="enemy horse", units=[101])])


class Patch(unittest.TestCase):
    def test_the_first_answer_is_the_book(self):
        self.assertEqual(apply_patch(None, plan(group("left", [1]), remove_groups=["x"])).remove_groups, None)

    def test_groups_left_out_stand(self):
        book = apply_patch(BOOK, plan(group("reserve", [4])))
        self.assertEqual([g.name for g in book.groups], ["left", "right", "reserve"])
        self.assertIs(book.groups[0], BOOK.groups[0])

    def test_a_named_group_is_replaced_in_place(self):
        book = apply_patch(BOOK, plan(group("left", [1, 2], task="halt")))
        self.assertEqual([(g.name, g.task) for g in book.groups], [("left", "halt"), ("right", "halt")])

    def test_a_unit_put_in_another_group_leaves_its_old_one_with_its_position(self):
        book = apply_patch(BOOK, plan(group("right", [3, 1])))
        left = book.groups[0]
        self.assertEqual((left.unit_ids, left.positions), ([2], [[10, 0]]))

    def test_a_group_that_loses_every_unit_goes(self):
        book = apply_patch(BOOK, plan(group("all", [1, 2, 3])))
        self.assertEqual([g.name for g in book.groups], ["all"])

    def test_removed_groups_go(self):
        self.assertEqual([g.name for g in apply_patch(BOOK, plan(remove_groups=["right"])).groups], ["left"])

    def test_unit_sets_stand_until_redefined(self):
        kept = apply_patch(BOOK, plan(unit_groups=[UnitGroup(name="enemy foot", units=[102])]))
        self.assertEqual({s.name for s in kept.unit_groups}, {"enemy horse", "enemy foot"})
        redone = apply_patch(BOOK, plan(unit_groups=[UnitGroup(name="enemy horse", units=[103])]))
        self.assertEqual([s.units for s in redone.unit_groups], [[103]])

    def test_a_group_whose_reflex_fired_meanwhile_stands_with_its_units(self):
        book = apply_patch(BOOK, plan(group("left", [1], task="halt"), group("right", [3, 2]),
                                      remove_groups=["left"]), keep={"left"})
        self.assertEqual([(g.name, g.task, g.unit_ids) for g in book.groups],
                         [("left", "move", [1, 2]), ("right", "halt", [3])])


class PatchingGeneral:
    rules = strategy = ""

    async def plan(self, start: BattleStart, state: State, previous: Plan | None, message: str) -> Plan:
        return plan(group("right", [20103], task="move", target_point=[0, 0]))


def unit(i: int, alliance: int) -> Unit:
    return Unit(id=i, alliance=alliance, name="spears", category="infantry", cls="heavy", x=0, y=300 * alliance,
                heading=0, soldiers=100, max_soldiers=100, morale=1, fatigue=0)


class PlanLoop(unittest.TestCase):
    def run_loop(self, game: str) -> BattleSession:
        session = BattleSession(PatchingGeneral(), 8.0, Writer())
        session.game = game
        session.start = BattleStart(game=game)
        session.executor = Executor(session.start)
        session.state = State(t=60, units=[unit(i, 1) for i in (20101, 20102, 20103)] + [unit(10101, 0)])
        session.plan = plan(group("left", [20101, 20102]), group("right", [20103]))

        async def run() -> None:
            try:
                await asyncio.wait_for(session._plan_loop(), 0.2)
            except asyncio.TimeoutError:
                pass

        asyncio.run(run())
        return session

    def test_attila_merges_the_answer_into_the_orders_in_force(self):
        self.assertEqual([(g.name, g.task) for g in self.run_loop("attila").plan.groups],
                         [("left", "halt"), ("right", "move")])

    def test_rome_takes_the_answer_as_the_whole_plan(self):
        self.assertEqual([g.name for g in self.run_loop("rome-remastered").plan.groups], ["right"])
