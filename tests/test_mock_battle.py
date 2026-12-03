"""A short battle of the mock game against the rule general, through the real server over a local socket."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rome_ai import mock_game, server
from rome_ai.general import RuleGeneral


async def battle(game: str) -> mock_game.Sim:
    srv = await asyncio.start_server(server.make_handler(RuleGeneral(), 8.0), "127.0.0.1", 0, limit=server.MAX_LINE)
    port = srv.sockets[0].getsockname()[1]
    async with srv:
        sim = await mock_game.run("127.0.0.1", port, speed=10.0, limit=30.0, seed=1, game=game)
        await asyncio.sleep(0.5)  # let the server read the last lines
    return sim


class MockBattle(unittest.TestCase):
    game = "rome-remastered"

    def run_battle(self) -> tuple[mock_game.Sim, list[str]]:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as logs:
            with mock.patch.object(server, "LOG_DIR", Path(logs)), contextlib.redirect_stdout(io.StringIO()):
                sim = asyncio.run(battle(self.game))
            files = list(Path(logs).glob("battle-*.jsonl"))
            self.assertEqual(len(files), 1)
            events = [json.loads(line)["event"] for line in files[0].read_text(encoding="utf-8").splitlines()]
        return sim, events

    def test_battle(self):
        _, events = self.run_battle()
        self.assertEqual(events[0], "battle_start")
        self.assertIn("state", events)
        self.assertIn("plan", events)


class AttilaMockBattle(MockBattle):
    game = "attila"

    def test_only_attila_orders(self):
        sim, _ = self.run_battle()
        self.assertGreater(sim.orders, 0)
        self.assertEqual(sim.unsupported, {})
        self.assertIsNotNone(sim.ability_keys)


class AttilaAbilities(unittest.TestCase):
    """The mock game's abilities behave as the game's: toggled by key, and no move in a stationary formation."""

    def setUp(self):
        self.sim = mock_game.Sim(mock_game.deploy(random.Random(1), "attila"))
        self.spears = next(u for u in self.sim.units.values() if u.alliance == 1 and "form_shield_screen" in u.abilities)

    def order(self, **o):
        self.sim.order({"unit": self.spears.id, **o})

    def test_stationary_formation_stops_moves(self):
        self.order(cmd="special_ability", ability="form_shield_screen")
        self.assertEqual(self.spears.to_wire().special_formation, 7)
        x, y = self.spears.x, self.spears.y
        self.order(cmd="move", x=x + 100, y=y)
        self.sim.step(1.0)
        self.assertEqual((self.spears.x, self.spears.y), (x, y))
        self.order(cmd="special_ability", ability="form_shield_screen")
        self.order(cmd="move", x=x + 100, y=y)
        self.sim.step(1.0)
        self.assertGreater(self.spears.x, x)

    def test_timed_ability_runs_out(self):
        self.order(cmd="special_ability", ability="frenzy")
        self.assertTrue(self.spears.to_wire().ability_active)
        self.sim.step(31.0)
        self.assertFalse(self.spears.to_wire().ability_active)

    def test_ability_the_unit_lacks(self):
        self.order(cmd="special_ability", ability="form_wedge")
        self.assertFalse(self.spears.to_wire().ability_active)
