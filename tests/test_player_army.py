"""--army player: in Attila the general commands the player's army against the game's own AI; Rome keeps the AI's."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rome_ai import server
from rome_ai.protocol import parse_game_message
from tests.test_mock_battle import battle


def logged(game: str) -> list[dict]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as logs:
        with mock.patch.object(server, "LOG_DIR", Path(logs)), mock.patch.object(server, "ARMY", "player"), \
                contextlib.redirect_stdout(io.StringIO()):
            asyncio.run(battle(game))
        (path,) = Path(logs).glob("battle-*.jsonl")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def ordered_alliances(events: list[dict]) -> set[int]:
    return {o["unit"] // 10000 - 1 for e in events if e["event"] == "orders" for o in e["orders"]}


class PlayerArmy(unittest.TestCase):
    def test_attila_general_commands_the_players_army(self):
        events = logged("attila")
        self.assertEqual(events[0]["start"]["ai_alliance"], 0)
        self.assertFalse(events[0]["start"]["player_is_attacker"])  # the mock's player attacks: the general defends
        self.assertEqual(ordered_alliances(events), {0})

    def test_rome_keeps_the_ai_army(self):
        with self.assertLogs("rome_ai", "WARNING"):
            events = logged("rome-remastered")
        self.assertEqual(ordered_alliances(events), {1})

    def test_an_unknown_attacker_stays_unknown(self):
        msg = parse_game_message('{"type":"battle_start","ai_alliance":1}')
        server.command_player_army(msg)
        self.assertTrue(msg.player_is_attacker)
