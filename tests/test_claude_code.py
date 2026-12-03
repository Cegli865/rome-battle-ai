"""The claude-code backend: the conversation length per bridge, the next process started early, and the fields that
the note swallowed."""

from __future__ import annotations

import asyncio
import json
import unittest

from rome_ai.general import ClaudeCodeGeneral
from rome_ai.plan import Plan
from rome_ai.protocol import BattleStart, State

ANSWER = {"type": "result", "structured_output": {"intent": "hold", "note": "", "groups": []}, "usage": {}}


class FakeClaude:
    """A claude process that answers every message with an empty plan."""

    def __init__(self) -> None:
        self.returncode: int | None = None
        self.pid = 1
        self.stdin = self.stdout = self
        self.out: list[bytes] = []
        self.answered = 0

    def write(self, data: bytes) -> None:
        self.answered += 1
        self.out.append(json.dumps(ANSWER).encode() + b"\n")

    async def drain(self) -> None:
        pass

    async def readline(self) -> bytes:
        return self.out.pop(0)

    def kill(self) -> None:
        self.returncode = -9

    async def wait(self) -> int | None:
        return self.returncode


class Processes(unittest.TestCase):
    def run_plans(self, game: str, plans: int, change_briefing_after: int | None = None) -> list[FakeClaude]:
        general = ClaudeCodeGeneral(binary="claude")
        started: list[FakeClaude] = []

        async def spawn(game: str, system: str) -> FakeClaude:
            started.append(FakeClaude())
            return started[-1]

        general._spawn = spawn

        async def battle() -> None:
            start = BattleStart(game=game, briefing="the armies")
            for i in range(plans):
                if i == change_briefing_after:
                    start.briefing = "the armies and a reinforcement"
                await general.plan(start, State(t=10.0 * i, units=[]), None, "report")
            await general.close()

        asyncio.run(battle())
        return started

    def test_attila_starts_each_plan_in_a_process_started_after_the_last_plan(self):
        started = self.run_plans("attila", 3)
        self.assertEqual([p.answered for p in started], [1, 1, 1, 0])

    def test_rome_keeps_a_conversation_of_three_plans(self):
        started = self.run_plans("rome-remastered", 4)
        self.assertEqual([p.answered for p in started], [3, 1])

    def test_rome_starts_no_process_before_a_plan_needs_it(self):
        self.assertEqual([p.answered for p in self.run_plans("rome-remastered", 3)], [3])

    def test_a_new_briefing_does_not_use_the_process_started_for_the_old_one(self):
        started = self.run_plans("attila", 2, change_briefing_after=1)
        self.assertEqual([p.answered for p in started], [1, 0, 1, 0])
        self.assertEqual(started[1].returncode, -9)

    def test_the_battle_end_ends_every_process(self):
        started = self.run_plans("attila", 1)
        self.assertTrue(all(p.returncode == -9 for p in started))


# as in an Attila battle: the note closed with its own name, and the CLI took the next field as part of it
NOTE = 'Hold the block.</note>\n<parameter name="unit_groups">[{"name":"lead spear","units":[10105]}]'


class SwallowedFields(unittest.TestCase):
    def finish(self, new_bridge: bool, note: str) -> Plan:
        res = {"type": "result", "structured_output": {"intent": "hold", "note": note, "groups": []}, "usage": {}}
        return ClaudeCodeGeneral(binary="claude")._finish(res, new_bridge=new_bridge)

    def test_attila_takes_a_swallowed_field_out_of_the_note(self):
        with self.assertLogs("rome_ai", "WARNING"):
            plan = self.finish(True, NOTE)
        self.assertEqual(plan.note, "Hold the block.")
        self.assertEqual((plan.unit_groups[0].name, plan.unit_groups[0].units), ("lead spear", [10105]))

    def test_every_swallowed_field_is_taken_out(self):
        with self.assertLogs("rome_ai", "WARNING"):
            plan = self.finish(True, NOTE + '</parameter>\n<parameter name="remove_groups">["marksmen"]')
        self.assertEqual((plan.note, plan.unit_groups[0].name, plan.remove_groups),
                         ("Hold the block.", "lead spear", ["marksmen"]))

    def test_rome_keeps_the_answer_as_it_came(self):
        self.assertEqual(self.finish(False, NOTE).note, NOTE)


class Effort(unittest.TestCase):
    def args(self, model: str) -> tuple[list[str], dict | None]:
        return ClaudeCodeGeneral(model=model, effort="high", binary="claude")._args("attila")

    def test_haiku_5_5_thinks_at_the_effort_given(self):
        args, env = self.args("claude-haiku-5-5")
        self.assertEqual(args[args.index("--effort") + 1], "high")
        self.assertIsNone(env)

    def test_haiku_4_5_runs_without_effort_and_thinking(self):
        args, env = self.args("claude-haiku-4-5")
        self.assertFalse("--effort" in args)
        self.assertEqual(env["MAX_THINKING_TOKENS"], "0")
