"""The text the model reads, from data/prompts/: the shared files joined with the battle's game files.

In a shared file, {game} is the game's name and {{name}} is the section "## name" of the same file in the game's
folder; a game file is a preamble for people, then only such sections. A marker whose section the game lacks
inserts nothing, and when the marker fills its whole line, the line goes too.
"""

from __future__ import annotations

import re
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent / "data" / "prompts"
GAMES = {"rome-remastered": ("rome", "Rome: Total War"), "attila": ("attila", "Total War: Attila")}
MARKER = re.compile(r"\{\{([a-z_]+)\}\}")
LINE_MARKER = re.compile(r"^\{\{([a-z_]+)\}\}\n", re.MULTILINE)


def sections(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    name = None
    for line in text.splitlines():
        if line.startswith("## "):
            name = line[3:].strip()
            out[name] = ""
        elif name is not None:
            out[name] += line + "\n"
    return {k: v.strip("\n") for k, v in out.items()}


def load(kind: str, game: str, root: Path = PROMPTS) -> str:
    """kind: "system", "rules" or "strategy"."""
    folder, name = GAMES.get(game, GAMES["rome-remastered"])
    shared = (root / "shared" / f"{kind}.md").read_text(encoding="utf-8")
    own = sections((root / folder / f"{kind}.md").read_text(encoding="utf-8"))
    unused = set(own) - set(MARKER.findall(shared))
    if unused:  # a misspelt section name would silently drop text from the prompt
        raise ValueError(f"{root / folder / kind}.md: no marker in the shared file for {sorted(unused)}")
    text = shared.replace("{game}", name)
    text = LINE_MARKER.sub(lambda m: own[m.group(1)] + "\n" if own.get(m.group(1)) else "", text)
    text = MARKER.sub(lambda m: own.get(m.group(1), ""), text)
    return re.sub(r"\n{3,}", "\n\n", text)  # an empty section leaves its blank lines behind
