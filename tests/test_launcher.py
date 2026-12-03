"""launcher.py finds the game from a pasted path, installs and removes only the hook's own files, gives the server
its API keys in the environment, not on the command line, and keeps a setting when the player only presses Enter."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import launcher

ATTILA = launcher.GAMES[0]


class Hook(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        hook = tmp / "repo" / ATTILA.hook_dir
        hook.mkdir(parents=True)
        (hook / "dinput8.dll").write_bytes(b"MZ rome_ai_hook.log")
        (hook / "attila_battle.lua").write_text("-- battle script")
        self.enterContext(mock.patch.object(launcher, "ROOT", tmp / "repo"))
        self.folder = tmp / "Total War ATTILA"
        self.folder.mkdir()
        self.exe = self.folder / "Attila.exe"
        self.exe.write_bytes(b"MZ")

    def test_finds_the_game_from_its_quoted_exe_or_its_folder(self):
        self.assertEqual(launcher.find_game(f'"{self.exe}"'), (ATTILA, self.exe))
        self.assertEqual(launcher.find_game(f"{self.folder}  "), (ATTILA, self.exe))
        self.assertIsNone(launcher.find_game(str(self.folder.parent)))

    @unittest.skipIf(os.name == "nt", "WSL only")
    def test_a_windows_path_pasted_into_wsl_names_the_file_under_mnt(self):
        self.assertEqual(launcher.to_local(r"C:\Games\Attila\Attila.exe"), Path("/mnt/c/Games/Attila/Attila.exe"))

    def test_install_then_remove_leaves_the_game_folder_as_it_was(self):
        launcher.install_hook(ATTILA, self.exe)
        self.assertEqual(launcher.state(ATTILA, self.exe), "installed")
        (self.folder / "rome_ai_hook.log").write_text("log")
        launcher.remove_hook(ATTILA, self.exe)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["Attila.exe"])

    def test_a_changed_hook_shows_out_of_date(self):
        launcher.install_hook(ATTILA, self.exe)
        (launcher.ROOT / ATTILA.hook_dir / "attila_battle.lua").write_text("-- newer battle script")
        self.assertEqual(launcher.state(ATTILA, self.exe), "out of date: install it again")

    def test_another_mods_dinput8_is_left_alone(self):
        other = self.folder / "dinput8.dll"
        other.write_bytes(b"MZ another mod")
        with self.assertRaises(launcher.InstallError):
            launcher.install_hook(ATTILA, self.exe)
        launcher.remove_hook(ATTILA, self.exe)
        self.assertEqual(other.read_bytes(), b"MZ another mod")
        self.assertFalse((self.folder / "attila_battle.lua").exists())


class ServerCommand(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(launcher, "INI", tmp / "rome_ai.ini"))

    def test_keys_go_into_the_environment_and_empty_settings_are_left_out(self):
        cfg = launcher.load()
        cfg["server"].update(backend="claude", overlay="yes")
        cfg["keys"]["anthropic_api_key"] = "sk-ant-secret"
        launcher.save(cfg)
        cmd, env = launcher.server_command(launcher.load())
        self.assertEqual(cmd[1:], ["-m", "rome_ai.server", "--backend", "claude", "--effort", "low", "--army", "ai",
                                   "--plan-interval", "8", "--overlay"])
        self.assertEqual(env["ANTHROPIC_API_KEY"], "sk-ant-secret")
        self.assertNotIn("sk-ant-secret", " ".join(cmd))

    def test_enter_keeps_a_setting_and_a_dash_empties_it(self):
        cfg = launcher.load()
        model = str(1 + [st.name for st in launcher.SERVER].index("model"))
        for answers, expected in (([model, "claude-opus-5-5", "0"], "claude-opus-5-5"),
                                  ([model, "", "0"], "claude-opus-5-5"),
                                  ([model, "-", "0"], "")):
            with mock.patch("builtins.input", side_effect=answers), mock.patch("builtins.print"):
                launcher.settings_menu(cfg)
            self.assertEqual(launcher.load()["server"]["model"], expected)
