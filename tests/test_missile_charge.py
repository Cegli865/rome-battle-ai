"""A missile unit sent to attack stops where it can shoot, unless its order is a melee attack."""

from __future__ import annotations

from rome_ai import units_attila
from rome_ai.predict import simulate
from rome_ai.protocol import State, Unit

from .support import GameData


def archers(**order) -> Unit:
    return Unit(id=10101, alliance=0, name="bows", category="infantry", cls="missile", x=0, y=0, heading=0,
                soldiers=100, max_soldiers=100, morale=1, fatigue=0, action="running", target=20101, **order)


OURS = Unit(id=20101, alliance=1, name="spears", category="infantry", cls="heavy", x=0, y=40, heading=180,
            soldiers=100, max_soldiers=100, morale=1, fatigue=0)


class MissileCharge(GameData):
    game = "attila"

    def setUp(self):
        super().setUp()
        units_attila.GAME_RANGES["bows"] = 80.0
        self.addCleanup(units_attila.GAME_RANGES.pop, "bows")

    def contact(self, u: Unit) -> bool:
        return u.id in simulate(State(t=10, units=[u, OURS]))[1]

    def test_ranged_attack_stops_to_shoot(self):
        self.assertFalse(self.contact(archers()))

    def test_melee_attack_charges_in(self):
        self.assertTrue(self.contact(archers(order_melee=True)))
