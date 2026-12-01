"""A short battle of the mock game against the rule general, through the real server over a local socket."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rome_ai import mock_game, server
from rome_ai.general import RuleGeneral


async def battle() -> None:
    srv = await asyncio.start_server(server.make_handler(RuleGeneral(), 8.0), "127.0.0.1", 0, limit=server.MAX_LINE)
    port = srv.sockets[0].getsockname()[1]
    async with srv:
        await mock_game.run("127.0.0.1", port, speed=10.0, limit=30.0, seed=1)
        await asyncio.sleep(0.5)  # let the server read the last lines


class MockBattle(unittest.TestCase):
    def test_battle(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as logs:
            with mock.patch.object(server, "LOG_DIR", Path(logs)), contextlib.redirect_stdout(io.StringIO()):
                asyncio.run(battle())
            files = list(Path(logs).glob("battle-*.jsonl"))
            self.assertEqual(len(files), 1)
            events = [json.loads(line)["event"] for line in files[0].read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[0], "battle_start")
        self.assertIn("state", events)
        self.assertIn("plan", events)
