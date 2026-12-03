"""Attila's script sends no machine count: its artillery counts as armed while it has ammunition. Rome's reports it."""

from __future__ import annotations

from rome_ai import units_attila
from rome_ai.describe import _cond, _line
from rome_ai.predict import simulate
from rome_ai.protocol import State, Unit

from .support import GameData


def onager(**kw) -> Unit:
    return Unit(id=10119, alliance=0, name="onager", category="siege", cls="missile", x=0, y=0, heading=0,
                soldiers=40, max_soldiers=40, morale=1, fatigue=0, ammo=0.5, **kw)


OURS = Unit(id=20101, alliance=1, name="spears", category="infantry", cls="heavy", x=0, y=200, heading=180,
            soldiers=100, max_soldiers=100, morale=1, fatigue=0)


class AttilaOnager(GameData):
    game = "attila"

    def setUp(self):
        super().setUp()
        units_attila.GAME_RANGES["onager"] = 300.0
        self.addCleanup(units_attila.GAME_RANGES.pop, "onager")

    def test_not_reported_destroyed(self):
        line = _line(onager(), [OURS])
        self.assertNotIn("machine", line)
        self.assertIn("range 300m - 1 enemy in range", line)

    def test_shoots_from_range(self):
        attacking = onager(action="moving", target=20101)
        near = OURS.model_copy(update={"y": 20.0})
        self.assertNotIn(10119, simulate(State(t=10, units=[attacking, near]))[1])


class RomeOnager(GameData):
    def test_reported_destroyed(self):
        self.assertIn("0 machines - ALL DESTROYED, harmless", _cond(onager()))
