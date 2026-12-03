#!/usr/bin/env python3
"""A menu in the terminal that installs the hook into a game, keeps the server's settings and API keys, and starts the
server, on Windows and Linux; launch.cmd and launch.sh (without arguments) open it. It uses only the standard
library, so it runs before .venv exists.

Windows games load the hook as dinput8.dll from the game folder, so installing copies the hook's files next to the
game's exe; the hook stays idle until the server runs. Native Linux Rome keeps launch.sh as its Steam launch option:
launch.sh preloads the hook only while the server listens, and nothing goes into the game folder.

The settings and the API keys live in rome_ai.ini, which git ignores. The keys reach the server as environment
variables, because other users of the computer can read the arguments of a process but not its environment."""

from __future__ import annotations

import configparser
import filecmp
import getpass
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INI = ROOT / "rome_ai.ini"
HOOK_MARK = b"rome_ai_hook.log"  # in every Windows hook of this project: a dinput8.dll without it is another mod's
HOOK_LOG = "rome_ai_hook.log"


@dataclass(frozen=True)
class Game:
    name: str
    exe: str  # the game binary's path in the game folder
    hook_dir: str
    files: tuple[str, ...]  # the hook's files: a Windows game gets copies of them next to its exe
    native_linux: bool = False


GAMES = (
    Game("Total War: ATTILA", "Attila.exe", "hook/attila/windows", ("dinput8.dll", "attila_battle.lua")),
    Game("ROME REMASTERED", "Total War ROME REMASTERED.exe", "hook/rome/windows", ("dinput8.dll",)),
    Game("ROME REMASTERED (native Linux)", "bin/Rome", "hook/rome/linux", ("librome_ai.so",), native_linux=True),
)

YES_NO = ("no", "yes")
# (setting, server option, the values allowed or None for any text, help); log_file is the menu's own setting
SERVER = (
    ("backend", "--backend", ("claude-code", "claude", "openai", "deepseek", "rule"),
     "claude-code: your Claude Code login, no key. claude, openai, deepseek: an API key. rule: no model."),
    ("model", "--model", None, "Empty: the backend's default (claude-sonnet-5-5 for claude-code). openai needs one."),
    ("effort", "--effort", ("low", "medium", "high", "xhigh", "max"), "How long Claude thinks: higher is slower."),
    ("army", "--army", ("ai", "player"), "ai: the AI's army, against you. player: your army (Attila only)."),
    ("plan_interval", "--plan-interval", None, "Seconds between plans. Empty: 8."),
    ("base_url", "--base-url", None, "openai only: an OpenAI-compatible server, e.g. http://localhost:11434/v1"),
    ("claude_bin", "--claude-bin", None, "claude-code only: the claude CLI, when it is not on PATH."),
    ("fresh_process", "--fresh-process", YES_NO, "claude-code only: a new claude process for every plan."),
    ("prompts", "--prompts", None, "A folder of your own prompt files. Empty: the built-in ones."),
    ("attila_abilities", "--attila-abilities", None, "A JSON file of abilities for a modded Attila."),
    ("overlay", "--overlay", YES_NO, "Debug windows over the game (the game in a window or borderless)."),
    ("verbose", "-v", YES_NO, "Debug messages."),
    ("log_file", None, None, "Also write the server's messages to this file. Empty: only on the screen."),
)
DEFAULTS = {"backend": "claude-code", "effort": "low", "army": "ai", "plan_interval": "8", "fresh_process": "no",
            "overlay": "no", "verbose": "no"}
KEYS = (  # (setting, environment variable, backend)
    ("anthropic_api_key", "ANTHROPIC_API_KEY", "claude"),
    ("openai_api_key", "OPENAI_API_KEY", "openai"),
    ("deepseek_api_key", "DEEPSEEK_API_KEY", "deepseek"),
)


class InstallError(Exception):
    pass


def load() -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)  # an API key or a path may hold "%"
    cfg.read_dict({"server": DEFAULTS, "keys": {}, "games": {}})
    cfg.read(INI, encoding="utf-8")
    return cfg


def save(cfg: configparser.ConfigParser) -> None:
    # only the user may read the file: it holds the API keys
    with open(os.open(INI, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        cfg.write(f)


def to_local(text: str) -> Path:
    """A Windows path pasted into WSL names the same file under /mnt."""
    m = re.match(r"([A-Za-z]):[\\/](.*)", text)
    if m and os.name != "nt":
        return Path("/mnt", m[1].lower(), m[2].replace("\\", "/"))
    return Path(text).expanduser()


def find_game(text: str) -> tuple[Game, Path] | None:
    """The game whose binary the pasted path names, or whose folder it is, and the binary."""
    path = to_local(text.strip().strip("\"'"))
    for game in GAMES:
        exe = path / game.exe if path.is_dir() else path
        if exe.as_posix().lower().endswith("/" + game.exe.lower()) and exe.is_file():
            return game, exe
    return None


def missing(game: Game) -> list[Path]:
    return [p for f in game.files if not (p := ROOT / game.hook_dir / f).is_file()]


def under_proton() -> bool:
    """A Windows game on Linux runs under Proton; in WSL it is the Windows game of the Windows Steam."""
    return os.name != "nt" and "microsoft" not in platform.release().lower()


def install_hook(game: Game, exe: Path) -> str:
    """Puts the hook in place; returns what the user still has to do in Steam."""
    if game.native_linux:
        launch = shlex.quote(str(ROOT / "launch.sh"))
        return f"In Steam, set ROME REMASTERED > Properties > Launch options to:\n  {launch} %command%"
    for f in game.files:
        dst = exe.parent / f
        if f.endswith(".dll") and dst.is_file() and HOOK_MARK not in dst.read_bytes():
            raise InstallError(f"{dst} belongs to another mod. The game loads only one {f}: remove that mod first.")
    for f in game.files:
        shutil.copyfile(ROOT / game.hook_dir / f, exe.parent / f)
    if under_proton():
        return 'Under Proton, set the game\'s launch options in Steam to:\n  WINEDLLOVERRIDES="dinput8=n,b" %command%'
    return ""


def remove_hook(game: Game, exe: Path) -> str:
    """Removes the hook's files and its log; returns what the user still has to do in Steam."""
    if game.native_linux:
        return "In Steam, clear ROME REMASTERED's launch options (the text that ends in launch.sh %command%)."
    for f in (*game.files, HOOK_LOG):
        p = exe.parent / f
        if p.is_file() and not (f.endswith(".dll") and HOOK_MARK not in p.read_bytes()):
            p.unlink()
    return "Under Proton, also clear the game's launch options in Steam." if under_proton() else ""


def state(game: Game, exe: Path) -> str:
    if game.native_linux:
        return "hook not built" if missing(game) else "set up"
    copies = [(ROOT / game.hook_dir / f, exe.parent / f) for f in game.files]
    if not all(dst.is_file() for _, dst in copies):
        return "not installed"
    if all(not src.is_file() or filecmp.cmp(src, dst, shallow=False) for src, dst in copies):
        return "installed"
    return "out of date: install it again"


def venv_python() -> Path:
    return ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def server_command(cfg: configparser.ConfigParser) -> tuple[list[str], dict[str, str]]:
    cmd = [str(venv_python()), "-m", "rome_ai.server"]
    for name, option, values, _ in SERVER:
        value = cfg["server"].get(name, "")
        if option and value and (values != YES_NO or value == "yes"):
            cmd += [option] if values == YES_NO else [option, value]
    # the menu reads the server's output as UTF-8 when it copies it to the log; Windows would send its ANSI code page
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    env.update({var: cfg["keys"][key] for key, var, _ in KEYS if cfg["keys"].get(key)})
    return cmd, env


def run_server(cmd: list[str], env: dict[str, str], log_file: str) -> None:
    out = open(log_file, "a", encoding="utf-8") if log_file else None
    pipe = subprocess.PIPE if out else None
    with subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=pipe, stderr=subprocess.STDOUT if out else None, text=True,
                          encoding="utf-8", errors="replace") as p:
        while True:
            try:
                for line in p.stdout or ():
                    print(line, end="", flush=True)
                    out.write(line)
                p.wait()
                break
            except KeyboardInterrupt:
                pass  # the console sends Ctrl+C to the server too: it closes its claude processes, then stops
    if out:
        out.close()


def ask(question: str) -> bool:
    return input(f"{question} [Y/n] ").strip().lower() in ("", "y", "yes")


def choose(title: str, options: list[str], back: str = "Back") -> int | None:
    print(f"\n{title}")
    for i, option in enumerate(options, 1):
        print(f"  {i}  {option}")
    print(f"  0  {back}")
    while True:
        answer = input("> ").strip()
        if answer == "0":
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer) - 1


def build(game: Game) -> bool:
    lost = missing(game)
    if not lost:
        return True
    print("Not built yet: " + ", ".join(str(p.relative_to(ROOT)) for p in lost))
    if shutil.which("make") and ask(f"Build it now with make -C {game.hook_dir}?"):
        subprocess.run(["make", "-C", str(ROOT / game.hook_dir)])
        return not missing(game)
    print(f"Download it from the Releases page into {game.hook_dir}, or build it on Linux: make -C {game.hook_dir}")
    return False


def install_menu(cfg: configparser.ConfigParser) -> None:
    print("\nPaste the path of the game's exe or of its folder (in Steam: the game > Manage > Browse local files).")
    print("Games with a hook: " + ", ".join(g.name for g in GAMES))
    found = find_game(input("> "))
    if found is None:
        print("No game with a hook there.")
        return
    game, exe = found
    if not build(game):
        return
    try:
        steam = install_hook(game, exe)
    except InstallError as e:
        print(f"Not installed: {e}")
        return
    except OSError as e:
        print(f"Not installed: {e}\nClose the game and try again.")
        return
    cfg["games"][game.exe] = str(exe)
    save(cfg)
    print(f"Installed the hook for {game.name}. It stays idle until the AI server runs.")
    if steam:
        print(steam)


def remove_menu(cfg: configparser.ConfigParser) -> None:
    known = [(game, Path(path)) for key, path in cfg["games"].items() for game in GAMES if game.exe.lower() == key]
    pick = choose("Remove the hook from", [f"{g.name}  {exe}" for g, exe in known] + ["Another game folder"])
    if pick is None:
        return
    if pick == len(known):
        found = find_game(input("Paste the path of the game's exe or of its folder\n> "))
        if found is None:
            print("No game with a hook there.")
            return
        known.append(found)
    game, exe = known[pick]
    try:
        steam = remove_hook(game, exe)
    except OSError as e:
        print(f"Not removed: {e}\nClose the game and try again.")
        return
    cfg["games"].pop(game.exe, None)
    save(cfg)
    print(f"Removed the hook from {game.name}.")
    if steam:
        print(steam)


def settings_menu(cfg: configparser.ConfigParser) -> None:
    s = cfg["server"]
    while True:
        pick = choose("Server settings", [f"{name:<18}{s.get(name) or '-'}" for name, *_ in SERVER])
        if pick is None:
            return
        name, _, values, help_text = SERVER[pick]
        print(help_text)
        if values:
            i = choose(name, list(values))
            if i is not None:
                s[name] = values[i]
        else:
            value = input(f"{name} (empty: none) > ").strip().strip("\"'")
            if name == "plan_interval" and value and not re.fullmatch(r"\d+(\.\d+)?", value):
                print("Give a number of seconds.")
                continue
            s[name] = value
        save(cfg)


def keys_menu(cfg: configparser.ConfigParser) -> None:
    k = cfg["keys"]
    while True:
        pick = choose(f"API keys, kept in {INI.name} (claude-code and rule need none)",
                      [f"{var:<20}{'set' if k.get(key) else '-':<6}for --backend {b}" for key, var, b in KEYS])
        if pick is None:
            return
        k[KEYS[pick][0]] = getpass.getpass("Paste the key (it does not show; empty removes it): ").strip()
        save(cfg)


def start_server(cfg: configparser.ConfigParser) -> None:
    if not venv_python().is_file():
        if not ask("The server needs its Python packages. Create .venv and install requirements.txt now?"):
            return
        try:
            subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], check=True)
            subprocess.run([str(venv_python()), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")],
                           check=True)
        except subprocess.CalledProcessError:
            print("The setup failed: see the messages above.")
            return
    cmd, env = server_command(cfg)
    print(f"\n{shlex.join(cmd)}\nStart the game once the server listens. Ctrl+C stops the server.\n")
    run_server(cmd, env, cfg["server"].get("log_file", ""))


def summary(cfg: configparser.ConfigParser) -> str:
    lines = [f"  {game.name}: {state(game, Path(path))}  ({path})"
             for key, path in cfg["games"].items() for game in GAMES if game.exe.lower() == key]
    s = cfg["server"]
    lines.append(f"  Server: {s['backend']}, model {s.get('model') or 'default'}, effort {s['effort']}, "
                 f"army {s['army']}")
    return "\n".join(lines)


def main() -> None:
    cfg = load()
    menus = (start_server, settings_menu, keys_menu, install_menu, remove_menu)
    names = ["Start the AI server", "Server settings", "API keys", "Install the hook into a game",
             "Remove the hook from a game"]
    while True:
        pick = choose(f"Rome Battle AI\n{summary(cfg)}\n", names, back="Quit")
        if pick is None:
            return
        menus[pick](cfg)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
