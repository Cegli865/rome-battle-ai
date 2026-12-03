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
import textwrap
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

@dataclass(frozen=True)
class Setting:
    name: str
    option: str | None  # the server's option; None for log_file, which is the menu's own setting
    summary: str
    help: str
    values: tuple[tuple[str, str], ...] = ()  # (value, what it does); empty when any text goes


YES_NO = (("no", ""), ("yes", ""))
SERVER = (
    Setting("backend", "--backend", "who commands the army",
            "Who commands the computer's army. The stand-in general (rule) follows fixed rules and asks no model: "
            "use it to check that the hook and the server work. Every other backend asks a model for a new plan "
            "every few seconds, which costs tokens or counts toward the usage limits of your subscription.",
            (("rule", "the stand-in general: fixed rules, no model, no cost"),
             ("claude-code", "Claude through your Claude Code login, no API key"),
             ("claude", "Claude through the Anthropic API: needs ANTHROPIC_API_KEY"),
             ("openai", "OpenAI (OPENAI_API_KEY) or a local model at base_url; needs a model"),
             ("deepseek", "DeepSeek: needs DEEPSEEK_API_KEY"))),
    Setting("model", "--model", "the model the backend asks",
            "The name of the model, e.g. claude-opus-5-5 (stronger, slower) or gpt-5. Empty: the backend's "
            "default, which is claude-sonnet-5-5 for claude-code, claude-opus-5-5 for claude and deepseek-flash for "
            "deepseek. The openai backend has no default. The stand-in general uses no model."),
    Setting("effort", "--effort", "how long Claude thinks before a plan",
            "How long Claude thinks before it answers (claude and claude-code only). The battle goes on while the "
            "general thinks, so a plan that comes late fits a battle that has already moved on.",
            (("low", "the fastest plans, the fewest tokens"), ("medium", "thinks longer"),
             ("high", "slower"), ("xhigh", "slower still"), ("max", "the slowest plans, the most tokens"))),
    Setting("army", "--army", "the army the general commands",
            "The army the general commands. With player you watch the general fight your army against the game's "
            "own AI.",
            (("ai", "the computer's army, against you"),
             ("player", "your army, against the game's AI (Attila only)"))),
    Setting("plan_interval", "--plan-interval", "seconds between plans",
            "The seconds between two plans. Between plans the army carries out the last plan and its units react "
            "on their own. While the armies are in contact, the general plans more often. A shorter time reacts "
            "faster but costs more tokens. Empty: 8."),
    Setting("base_url", "--base-url", "openai only: another server",
            "The address of an OpenAI-compatible server for the openai backend, e.g. Ollama on this computer: "
            "http://localhost:11434/v1. Empty: OpenAI itself."),
    Setting("claude_bin", "--claude-bin", "claude-code only: the claude program",
            "The path of the claude program for the claude-code backend, when it is not on PATH."),
    Setting("fresh_process", "--fresh-process", "claude-code only: a new process each plan",
            "For the claude-code backend. no: one claude process answers a few plans in a row and sees the "
            "previous ones. yes: a new claude process for every plan, which is slower to start.",
            YES_NO),
    Setting("prompts", "--prompts", "your own prompt files",
            "A folder of your own prompt files (system prompt, rules, strategy), laid out as rome_ai/data/prompts. "
            "Empty: the built-in ones."),
    Setting("attila_abilities", "--attila-abilities", "abilities of a modded Attila",
            "A JSON file of unit abilities for a modded Attila, laid out as rome_ai/data/attila_abilities.json. "
            "Its entries add to or replace the built-in ones."),
    Setting("overlay", "--overlay", "debug windows over the game",
            "Two debug windows over the game: what the AI knows about each of its units, and the general's intent "
            "and thinking. The game must run in a window or borderless.",
            YES_NO),
    Setting("verbose", "-v", "debug messages",
            "More messages in the server's window, for debugging.",
            YES_NO),
    Setting("log_file", None, "a copy of the server's messages",
            "Also write the server's messages to this file. Empty: only on the screen. Every battle is also "
            "written to logs/battle-*.jsonl."),
)
DEFAULTS = {"backend": "rule", "effort": "low", "army": "ai", "plan_interval": "8", "fresh_process": "no",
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
    for st in SERVER:
        value = cfg["server"].get(st.name, "")
        if st.option and value and (st.values != YES_NO or value == "yes"):
            cmd += [st.option] if st.values == YES_NO else [st.option, value]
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


COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ
BOLD, DIM, RED, GREEN, YELLOW, CYAN = "1", "2", "31", "32", "33", "36"


def paint(text: str, *codes: str) -> str:
    return f"\033[{';'.join(codes)}m{text}\033[0m" if COLOR else text


PROMPT = paint("  > ", BOLD, CYAN)


def say(text: str, *codes: str) -> None:
    print(paint(textwrap.indent(text, "  "), *codes))


def wrap(text: str) -> str:
    width = min(shutil.get_terminal_size().columns, 100) - 2
    return textwrap.fill(text, width, initial_indent="  ", subsequent_indent="  ")


def heading(title: str) -> None:
    print(f"\n  {paint(title, BOLD, CYAN)}\n  {paint(('─' if COLOR else '-') * len(title), DIM)}")


def ask(question: str) -> bool:
    return input(f"  {question} [Y/n] ").strip().lower() in ("", "y", "yes")


def choose(title: str, options: list[str], back: str = "Back", text: str = "") -> int | None:
    heading(title)
    if text:
        print(text)
    print()
    for i, option in enumerate(options, 1):
        print(f"  {paint(f'{i:>2}', BOLD, CYAN)}  {option}")
    print(f"  {paint(' 0', BOLD, CYAN)}  {back}")
    while True:
        answer = input(PROMPT).strip()
        if answer == "0":
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer) - 1
        say(f"Type a number from 0 to {len(options)}.", DIM)


def build(game: Game) -> bool:
    lost = missing(game)
    if not lost:
        return True
    say("Not built yet: " + ", ".join(str(p.relative_to(ROOT)) for p in lost), YELLOW)
    if shutil.which("make") and ask(f"Build it now with make -C {game.hook_dir}?"):
        subprocess.run(["make", "-C", str(ROOT / game.hook_dir)])
        return not missing(game)
    say(f"Download it from the Releases page into {game.hook_dir}, or build it on Linux: make -C {game.hook_dir}")
    return False


def install_menu(cfg: configparser.ConfigParser) -> None:
    heading("Install the hook into a game")
    print(wrap("Paste the path of the game's exe or of its folder (in Steam: the game > Manage > Browse local "
               "files). Games with a hook: " + ", ".join(g.name for g in GAMES) + "."))
    found = find_game(input(PROMPT))
    if found is None:
        say("No game with a hook there.", RED)
        return
    game, exe = found
    if not build(game):
        return
    try:
        steam = install_hook(game, exe)
    except InstallError as e:
        say(f"Not installed: {e}", RED)
        return
    except OSError as e:
        say(f"Not installed: {e}\nClose the game and try again.", RED)
        return
    cfg["games"][game.exe] = str(exe)
    save(cfg)
    say(f"Installed the hook for {game.name}. It stays idle until the AI server runs.", GREEN)
    if steam:
        say(steam, YELLOW)


def remove_menu(cfg: configparser.ConfigParser) -> None:
    known = [(game, Path(path)) for key, path in cfg["games"].items() for game in GAMES if game.exe.lower() == key]
    pick = choose("Remove the hook from a game",
                  [f"{g.name}  {paint(str(exe), DIM)}" for g, exe in known] + ["Another game folder"])
    if pick is None:
        return
    if pick == len(known):
        say("Paste the path of the game's exe or of its folder.")
        found = find_game(input(PROMPT))
        if found is None:
            say("No game with a hook there.", RED)
            return
        known.append(found)
    game, exe = known[pick]
    try:
        steam = remove_hook(game, exe)
    except OSError as e:
        say(f"Not removed: {e}\nClose the game and try again.", RED)
        return
    cfg["games"].pop(game.exe, None)
    save(cfg)
    say(f"Removed the hook from {game.name}.", GREEN)
    if steam:
        say(steam, YELLOW)


def shown(value: str) -> str:
    return value if len(value) <= 16 else "..." + value[-13:]


def settings_menu(cfg: configparser.ConfigParser) -> None:
    s = cfg["server"]
    while True:
        rows = []
        for st in SERVER:
            value = shown(s.get(st.name, ""))
            rows.append(st.name.ljust(18) + (paint(value.ljust(18), BOLD) if value else paint("-".ljust(18), DIM))
                        + paint(st.summary, DIM))
        pick = choose("Server settings", rows, text=wrap("Pick a setting to read what it does and to change it."))
        if pick is None:
            return
        st = SERVER[pick]
        value = s.get(st.name, "")
        if st.values:
            i = choose(st.name, [f"{v:<13}{paint(text, DIM)}{paint('  (current)', GREEN) if v == value else ''}"
                                 for v, text in st.values], text=wrap(st.help))
            if i is None:
                continue
            s[st.name] = st.values[i][0]
        else:
            heading(st.name)
            print(wrap(st.help))
            say(f"\nNow: {value or '-'}")
            new = input("  New value (Enter keeps it, - empties it) > ").strip().strip("\"'")
            if not new:
                continue
            if new == "-":
                new = ""
            if st.name == "plan_interval" and new and not re.fullmatch(r"\d+(\.\d+)?", new):
                say("Give a number of seconds.", RED)
                continue
            s[st.name] = new
        save(cfg)


def keys_menu(cfg: configparser.ConfigParser) -> None:
    k = cfg["keys"]
    while True:
        rows = [var.ljust(20) + (paint("set".ljust(6), GREEN) if k.get(key) else paint("-".ljust(6), DIM))
                + f"for --backend {b}" for key, var, b in KEYS]
        pick = choose("API keys", rows, text=wrap(f"Only the claude, openai and deepseek backends need a key: "
                                                  f"claude-code and rule need none. The keys stay in {INI.name}."))
        if pick is None:
            return
        k[KEYS[pick][0]] = getpass.getpass("  Paste the key (it does not show; empty removes it): ").strip()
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
            say("The setup failed: see the messages above.", RED)
            return
    cmd, env = server_command(cfg)
    if cfg["server"]["backend"] == "rule":
        print(paint(wrap("The stand-in general commands the army: it follows fixed rules and asks no model. "
                         "To play against a model, pick a backend in Server settings."), YELLOW))
    say(f"\n{shlex.join(cmd)}", DIM)
    say("Start the game once the server listens. Ctrl+C stops the server.\n", BOLD)
    run_server(cmd, env, cfg["server"].get("log_file", ""))


def summary(cfg: configparser.ConfigParser) -> str:
    known = [(game, path) for key, path in cfg["games"].items() for game in GAMES if game.exe.lower() == key]
    width = max(len(name) for name in ["AI server", *(g.name for g, _ in known)]) + 3
    lines = []
    for game, path in known:
        st = state(game, Path(path))
        lines.append("  " + game.name.ljust(width) + paint(st, GREEN if st in ("installed", "set up") else YELLOW))
        lines.append("    " + paint(path, DIM))
    if not known:
        lines.append(paint("  No game has the hook yet: pick Install the hook into a game.", YELLOW))
    s = cfg["server"]
    if s["backend"] == "rule":
        server = "the stand-in general (rule)"
    else:
        server = f"{s['backend']}, model {s.get('model') or 'default'}, effort {s['effort']}"
    lines.append("  " + "AI server".ljust(width) + paint(f"{server}, army {s['army']}", BOLD))
    return "\n".join(lines)


def main() -> None:
    if COLOR and os.name == "nt":
        os.system("")  # the Windows console shows colour codes only once a cmd has run in it, which leaves them on
    cfg = load()
    menus = (start_server, settings_menu, keys_menu, install_menu, remove_menu)
    names = ["Start the AI server", "Server settings", "API keys", "Install the hook into a game",
             "Remove the hook from a game"]
    while True:
        pick = choose("Rome Battle AI", names, back="Quit", text=summary(cfg))
        if pick is None:
            return
        menus[pick](cfg)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
