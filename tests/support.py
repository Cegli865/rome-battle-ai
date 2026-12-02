"""Shared test helpers: the made-up game data and the expected-output files.

Expected outputs pin what the server sends today, so a refactor that changes them fails. After an intended
change, regenerate them with UPDATE_EXPECTED=1 and review the diff before committing.
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from rome_ai import units_db, units_rome

HERE = Path(__file__).resolve().parent
ROME_DATA = HERE / "fixtures" / "rome_data"
EXPECTED = HERE / "expected"


def check_expected(test: unittest.TestCase, name: str, text: str) -> None:
    path = EXPECTED / name
    if os.environ.get("UPDATE_EXPECTED"):
        path.parent.mkdir(exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return
    if not path.is_file():
        test.fail(f"{path} is missing: run the tests once with UPDATE_EXPECTED=1")
    test.assertEqual(path.read_text(encoding="utf-8"), text, f"output differs from {path}")


class GameData(unittest.TestCase):
    """Runs each test with the made-up Rome data and the given game, and restores both afterwards."""

    game = "rome-remastered"

    def setUp(self) -> None:
        saved_data, saved_game = units_rome.GAME_DATA, units_db.GAME
        units_rome.GAME_DATA = ROME_DATA
        units_rome.database.cache_clear()
        units_db.set_game(self.game)

        def restore() -> None:
            units_rome.GAME_DATA = saved_data
            units_rome.database.cache_clear()
            units_db.set_game(saved_game)

        self.addCleanup(restore)


class Writer:
    """The game's end of the socket, for a BattleSession: takes the orders and drops them."""

    def write(self, data: bytes) -> None:
        pass

    async def drain(self) -> None:
        pass
