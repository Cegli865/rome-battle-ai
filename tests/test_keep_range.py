"""keep_range_m: a unit does not walk out of a melee it alone holds; in Attila, nor does it run from cavalry it cannot
outrun."""

from __future__ import annotations

from rome_ai.executor import Executor
from rome_ai.general import NO_LOOKAHEAD
from rome_ai.plan import GroupOrder, Plan
from rome_ai.protocol import BattleStart, Order, State, Unit

from .support import GameData

GENERAL_ON_FOOT = 3.8
HORSE = 15.3


def unit(uid: int, x: float, y: float, action: str = "idle", target: int | None = None,
         run_speed: float = GENERAL_ON_FOOT) -> Unit:
    return Unit(id=uid, alliance=1 if uid > 20000 else 0, name="test unit", category="infantry", cls="heavy", x=x,
                y=y, heading=0, soldiers=100, max_soldiers=100, morale=1, fatigue=0, action=action, target=target,
                run_speed=run_speed)


class KeepRange(GameData):
    game = "attila"

    def order(self, *units: Unit) -> Order:
        """The order the general gets from a group sent east with keep_range_m 35."""
        group = GroupOrder(name="general", unit_ids=[10101], task="move", target_point=[50, 0], keep_range_m=35,
                           lookahead=NO_LOOKAHEAD)
        out = Executor(BattleStart(game=self.game, ai_alliance=0)).tick(
            State(t=10, units=list(units)), Plan(intent="", note="", groups=[group]))
        return next(o for o in out if getattr(o, "unit", None) == 10101)

    def assertBacksOff(self, o: Order) -> None:
        self.assertEqual((o.cmd, o.x), ("move", 0))
        self.assertLess(o.y, 0)

    def test_a_unit_in_melee_fights_on(self):
        o = self.order(unit(10101, 0, 0, "melee", 20101), unit(20101, 0, 3, "melee", 10101, HORSE))
        self.assertEqual((o.cmd, o.target), ("attack", 20101))

    def test_a_unit_in_melee_backs_off_once_another_unit_holds_its_enemy(self):
        self.assertBacksOff(self.order(unit(10101, 0, 0, "melee", 20101), unit(20101, 0, 3, "melee", 10101, HORSE),
                                       unit(10102, 0, 8, "melee", 20101)))

    def test_a_unit_on_foot_does_not_run_from_cavalry(self):
        o = self.order(unit(10101, 0, 0), unit(20101, 0, 20, "running", 10101, HORSE))
        self.assertEqual((o.cmd, o.x, o.y), ("move", 50, 0))

    def test_a_unit_backs_off_from_an_enemy_no_faster_than_itself(self):
        self.assertBacksOff(self.order(unit(10101, 0, 0), unit(20101, 0, 20, "running", 10101, 4.0)))


class RomeKeepRange(GameData):
    order = KeepRange.order
    assertBacksOff = KeepRange.assertBacksOff

    game = "rome-remastered"

    def test_a_unit_in_melee_fights_on(self):
        o = self.order(unit(10101, 0, 0, "melee", 20101), unit(20101, 0, 3, "melee", 10101, HORSE))
        self.assertEqual((o.cmd, o.target), ("attack", 20101))

    def test_rome_backs_off_from_cavalry(self):
        self.assertBacksOff(self.order(unit(10101, 0, 0), unit(20101, 0, 20, "running", 10101, HORSE)))
