"""Rebuilds, with the code as it is now, the report sent to the general for each plan of a battle log, and compares it
with the report that was sent: a change to the report shows its size on real battles, without a battle and without a
model call.

Only Attila battles replay: a Rome report also uses the terrain heights and the town data, which the log does not hold.
A battle logged before the server logged each plan's prompt_state has nothing to replay."""

from __future__ import annotations

import argparse
import difflib
import glob
import json
from dataclasses import dataclass

from rome_ai import units_attila
from rome_ai.general import _user_message
from rome_ai.plan import Plan
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.units_db import set_game


@dataclass
class Report:
    t: float
    sent: str
    rebuilt: str


def replay(path: str) -> tuple[str, list[Report]]:
    """The game of the battle, and for each plan the report that was sent and the report the code builds now."""
    with open(path, encoding="utf-8") as f:
        events = [json.loads(line) for line in f]
    begin = next(e for e in events if e["event"] == "battle_start")
    game = begin["game"]
    if game != "attila":
        return game, []
    set_game(game)
    units_attila.GAME_RANGES.clear()
    start = BattleStart.model_validate(begin["start"])
    start.game = game
    previous, reports = None, []
    for e in events:
        if e["event"] != "plan":
            continue
        if "prompt_state" in e:
            state = State.model_validate(e["prompt_state"])
            state.off_field = [Unit.model_validate(u) for u in state.off_field]
            for u in state.units + state.off_field:  # the server keeps the ranges the game reports in this table
                if u.range_m:
                    units_attila.GAME_RANGES[u.name] = u.range_m
            reports.append(Report(e["t"], e["prompt"], _user_message(start, state, previous)))
        previous = Plan.model_validate(e["plan"])
        if previous.note.strip():
            start.notes.append((e["t"], previous.note.strip()))
    return game, reports


def _change(old: int, new: int) -> str:
    return f"{(new - old) / old:+.1%}" if old else ""


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m tools.replay", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("logs", nargs="+", help="battle logs, or a pattern such as logs/battle-*.jsonl (PowerShell too)")
    p.add_argument("--diff", action="store_true", help="show the first rebuilt report that differs, as a diff")
    a = p.parse_args()
    for arg in a.logs:
        if not glob.glob(arg):
            print(f"{arg}: no such file")
    for path in [path for arg in a.logs for path in sorted(glob.glob(arg))]:
        game, reports = replay(path)
        if not reports:
            why = "only Attila battles replay" if game != "attila" else "the battle ran before the server logged prompt_state"
            print(f"{path}: nothing to replay ({why})")
            continue
        print(f"{path}: {len(reports)} plans\n{'t':>7} {'sent':>7} {'rebuilt':>7} {'change':>7}  same")
        for r in reports:
            print(f"{r.t:7.1f} {len(r.sent):7} {len(r.rebuilt):7} {_change(len(r.sent), len(r.rebuilt)):>7}  "
                  f"{'yes' if r.sent == r.rebuilt else 'no'}")
        sent, rebuilt = sum(len(r.sent) for r in reports), sum(len(r.rebuilt) for r in reports)
        same = sum(r.sent == r.rebuilt for r in reports)
        print(f"{'total':>7} {sent:7} {rebuilt:7} {_change(sent, rebuilt):>7}  {same} of {len(reports)} identical")
        first = next((r for r in reports if r.sent != r.rebuilt), None)
        if a.diff and first is not None:
            print("".join(difflib.unified_diff(first.sent.splitlines(True), first.rebuilt.splitlines(True),
                                               f"sent at t={first.t:.1f}", "rebuilt")))
