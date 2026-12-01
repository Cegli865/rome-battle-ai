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


class LineLayout(unittest.TestCase):
    def test_attila_line_uses_the_real_front_width(self):
        def unit(i, x):
            return Unit(id=i, alliance=1, name="att_test_spears", category="infantry", cls="spearmen", x=x, y=0,
                        heading=0, soldiers=160, max_soldiers=160, morale=1, fatigue=0, width_m=20.0)

        foe = Unit(id=10101, alliance=0, name="test foe", category="infantry", cls="heavy", x=0, y=-500, heading=0,
                   soldiers=100, max_soldiers=100, morale=1, fatigue=0)
        group = GroupOrder(name="line", unit_ids=[20101, 20102, 20103], task="move", target_point=[0, 100],
                           shape="line", spacing_m=4, facing_deg=0, lookahead=NO_LOOKAHEAD)
        executor = Executor(BattleStart(game="attila"))
        state = State(t=10, units=[unit(20101, -40), unit(20102, 0), unit(20103, 40), foe])
        moves = sorted((o for o in executor.tick(state, Plan(intent="", note="", groups=[group])) if o.cmd == "move"),
                       key=lambda o: o.x)
        self.assertEqual(len(moves), 3)
        self.assertAlmostEqual(moves[1].x - moves[0].x, 24.0, delta=0.5)
        self.assertAlmostEqual(moves[2].x - moves[1].x, 24.0, delta=0.5)


def attila_spears(**kw) -> Unit:
    fields = dict(id=20101, alliance=1, name="att_test_spears", category="infantry", cls="spearmen", x=0, y=100,
                  heading=180, soldiers=160, max_soldiers=160, morale=1, fatigue=0, width_m=20.0,
                  abilities=["form_shield_screen", "frenzy"], ability_active=False, special_formation=0)
    return Unit(**(fields | kw))


ATTILA_FOE = Unit(id=10101, alliance=0, name="test foe", category="infantry", cls="heavy", x=0, y=-300, heading=0,
                  soldiers=100, max_soldiers=100, morale=1, fatigue=0)


class AttilaAbilities(unittest.TestCase):
    def setUp(self):
        self.executor = Executor(BattleStart(game="attila"))

    def tick(self, t: float, unit: Unit, **group) -> list:
        g = GroupOrder(name="spears", unit_ids=[unit.id], lookahead=NO_LOOKAHEAD, **({"task": "halt"} | group))
        return self.executor.tick(State(t=t, units=[unit, ATTILA_FOE]), Plan(intent="", note="", groups=[g]))

    def abilities(self, sent: list) -> list[str]:
        return [o.ability for o in sent if o.cmd == "special_ability"]

    def test_timed_ability_once_until_recharged(self):
        self.assertEqual(self.abilities(self.tick(10, attila_spears(), use_ability=True, ability="frenzy")), ["frenzy"])
        self.assertEqual(self.abilities(self.tick(11, attila_spears(ability_active=True), use_ability=True,
                                                  ability="frenzy")), [])
        self.assertEqual(self.abilities(self.tick(60, attila_spears(), use_ability=True, ability="frenzy")), [])
        self.assertEqual(self.abilities(self.tick(251, attila_spears(), use_ability=True, ability="frenzy")),
                         ["frenzy"])

    def test_timed_ability_waits_for_the_enemy(self):
        far = self.tick(10, attila_spears(), use_ability=True, ability="frenzy", ability_enemy_within_m=50)
        self.assertEqual(self.abilities(far), [])
        near = self.tick(11, attila_spears(y=-260), use_ability=True, ability="frenzy", ability_enemy_within_m=50)
        self.assertEqual(self.abilities(near), ["frenzy"])

    def test_ability_the_unit_lacks(self):
        self.assertEqual(self.abilities(self.tick(10, attila_spears(), use_ability=True, ability="form_wedge")), [])

    def test_stationary_formation_while_standing(self):
        self.assertEqual(self.abilities(self.tick(10, attila_spears(), use_ability=True,
                                                  ability="form_shield_screen")), ["form_shield_screen"])

    def test_stationary_formation_waits_until_arrived(self):
        sent = self.tick(10, attila_spears(), task="move", target_point=[0, 0], use_ability=True,
                         ability="form_shield_screen")
        self.assertEqual([o.cmd for o in sent], ["move"])
        arrived = self.tick(40, attila_spears(y=0), task="move", target_point=[0, 0], use_ability=True,
                            ability="form_shield_screen")
        self.assertEqual(self.abilities(arrived), ["form_shield_screen"])

    def test_no_move_in_a_stationary_formation(self):
        screen = attila_spears(ability_active=True, special_formation=7)
        sent = self.tick(10, screen, task="move", target_point=[0, 0])
        self.assertEqual([(o.cmd, getattr(o, "ability", None)) for o in sent],
                         [("special_ability", "form_shield_screen")])
        self.assertEqual([o.cmd for o in self.tick(10.5, screen, task="move", target_point=[0, 0])], [])
        self.assertEqual([o.cmd for o in self.tick(11, attila_spears(), task="move", target_point=[0, 0])], ["move"])

    def test_formation_off(self):
        screen = attila_spears(ability_active=True, special_formation=7)
        self.assertEqual(self.abilities(self.tick(10, screen, use_ability=False)), ["form_shield_screen"])
        self.assertEqual(self.abilities(self.tick(10, attila_spears(ability_active=True), use_ability=False)), [])
