"""Rome's executor, pinned: a fixed battle of the mock game under fixed plans, and every order the executor sent.

Rome cannot be tested in the game, so changes to the bridge for other games must leave this output byte-identical.
The plan is sent again every few seconds, unchanged, as the model does; one group changes its target halfway.
"""

from __future__ import annotations

import json
import random

from rome_ai import mock_game
from rome_ai.executor import Executor
from rome_ai.general import NO_LOOKAHEAD
from rome_ai.plan import Event, GroupOrder, Plan, Reflex, ReflexOrder
from rome_ai.protocol import BattleStart, State

from .support import GameData, check_expected

STEP_S = 0.1
STATE_EVERY = 5  # steps: the hook sends the state every 0.5 s
PLAN_EVERY_S = 8.0
CHANGE_AT_S = 40.0
END_S = 90.0


def plan(state: State, t: float) -> Plan:
    ours = [u for u in state.units if u.alliance == 1]
    foes = sorted((u for u in state.units if u.alliance == 0 and u.category == "infantry"), key=lambda u: u.x)
    ids = lambda *cats: [u.id for u in sorted(ours, key=lambda u: u.x) if u.category in cats]
    charge = Reflex(event=Event(type="near", within_m=80), order=ReflexOrder(type="attack", attack_type="melee"))
    return Plan(intent="hold the line, cavalry into the rear", note="", groups=[
        GroupOrder(name="line", unit_ids=ids("infantry"), task="move", target_point=[0, 250], shape="line",
                   facing_deg=180, lookahead=NO_LOOKAHEAD, reflexes=[charge]),
        GroupOrder(name="archers", unit_ids=ids("missile"), task="halt", engage_within_m=150, lookahead=NO_LOOKAHEAD),
        GroupOrder(name="horse", unit_ids=ids("cavalry"), task="attack", attack_type="melee", run=True,
                   attack_from="rear", target_unit=(foes[0] if t < CHANGE_AT_S else foes[-1]).id,
                   lookahead=NO_LOOKAHEAD),
        GroupOrder(name="general", unit_ids=ids("general"), task="halt", lookahead=NO_LOOKAHEAD),
    ])


def battle(game: str) -> str:
    sim = mock_game.Sim(mock_game.deploy(random.Random(1), game), game)
    executor = Executor(BattleStart(ai_alliance=1, player_is_attacker=True, game=game))
    first = sim.snapshot()
    current, next_plan, lines = None, 0.0, []
    for step in range(int(END_S / STEP_S)):
        sim.player_ai()
        sim.step(STEP_S)
        if step % STATE_EVERY:
            continue
        state = sim.snapshot()
        if state.t >= next_plan:
            current = plan(first, state.t)
            executor.new_plan(current)
            next_plan += PLAN_EVERY_S
        for o in executor.tick(state, current):
            order = o.model_dump(by_alias=True, exclude_none=True)
            lines.append(f"{state.t:.1f} {json.dumps(order, sort_keys=True)}")
            sim.order(order)
    return "\n".join(lines) + "\n"


class RomeExecutor(GameData):
    def test_orders(self):
        check_expected(self, f"{self.game}_executor_orders.txt", battle(self.game))
