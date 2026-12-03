"""The replay rebuilds every report of a battle log exactly, from the state the server logged with each plan."""

from __future__ import annotations

import asyncio
import io
import json
import os
import tempfile

from rome_ai import units_attila
from rome_ai.executor import Executor
from rome_ai.general import RuleGeneral
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession
from tests.support import GameData, Writer

from .replay import replay


def unit(i: int, alliance: int, y: float, soldiers: int) -> Unit:
    return Unit(id=i, alliance=alliance, name="spears", category="infantry", cls="heavy", x=0, y=y,
                heading=180 * alliance, soldiers=soldiers, max_soldiers=100, morale=1, fatigue=0,
                action="moving" if alliance == 0 else "idle")


def battle_log() -> str:
    """The log of a short Attila battle: the enemy marches on our two units and they lose men, with two plans."""
    session = BattleSession(RuleGeneral(), 8.0, Writer())
    session.game = "attila"
    session.start = BattleStart(game="attila")
    session.executor = Executor(session.start)
    session.battle_log = io.StringIO()

    async def run(t0: float) -> None:
        for k in range(20):
            t = t0 + k / 2
            await session.on_state(State(t=t, units=[unit(20101, 1, 300, 100 - k), unit(20102, 1, 310, 100),
                                                     unit(10101, 0, 4 * t, 100)]))
        try:
            await asyncio.wait_for(session._plan_loop(), 0.2)
        except asyncio.TimeoutError:
            pass

    async def both() -> None:  # one event loop: the session's replan event belongs to it
        await run(10.0)
        await run(20.0)

    asyncio.run(both())
    begin = {"event": "battle_start", "game": "attila", "start": session.start.model_dump()}
    return json.dumps(begin) + "\n" + session.battle_log.getvalue()


class Replay(GameData):
    game = "attila"

    def setUp(self):
        super().setUp()
        ranges = dict(units_attila.GAME_RANGES)
        self.addCleanup(lambda: (units_attila.GAME_RANGES.clear(), units_attila.GAME_RANGES.update(ranges)))

    def replay(self, text: str) -> tuple[str, list]:
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write(text)
        self.addCleanup(os.remove, f.name)
        return replay(f.name)

    def test_every_report_identical(self):
        game, reports = self.replay(battle_log())
        self.assertEqual(len(reports), 2)
        for r in reports:
            self.assertEqual(r.rebuilt, r.sent)

    def test_nothing_from_an_older_log(self):
        events = [json.loads(line) for line in battle_log().splitlines()]
        for e in events:
            e.pop("prompt_state", None)
        self.assertEqual(self.replay("\n".join(json.dumps(e) for e in events))[1], [])

    def test_nothing_from_rome(self):
        text = battle_log().replace('"game": "attila"', '"game": "rome-remastered"', 1)
        self.assertEqual(self.replay(text), ("rome-remastered", []))
