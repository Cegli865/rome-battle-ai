"""The Anthropic API backend's requests: a cached system prompt and a timeout in both games. Attila gets the game's own
schema; Rome gets the plan model it had before Attila's new bridge."""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from pydantic import TypeAdapter

from rome_ai.general import ClaudeGeneral
from rome_ai.plan import Plan
from rome_ai.protocol import BattleStart, State

from .support import check_expected

PLAN = {"intent": "hold", "note": "", "groups": []}


class FakeMessages:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def response(self, **kw) -> SimpleNamespace:
        usage = SimpleNamespace(input_tokens=1, output_tokens=1)
        return SimpleNamespace(stop_reason="end_turn", usage=usage, **kw)

    async def create(self, **kw) -> SimpleNamespace:
        self.calls.append(("create", kw))
        return self.response(content=[SimpleNamespace(type="text", text=json.dumps(PLAN))])

    async def parse(self, **kw) -> SimpleNamespace:
        self.calls.append(("parse", kw))
        return self.response(parsed_output=kw["output_format"].model_validate(PLAN))


class Requests(unittest.TestCase):
    def call(self, game: str) -> tuple[str, dict, tuple]:
        """The request's kind and arguments, and the timeout and retries of the client that sent it."""
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test"}):
            general = ClaudeGeneral()
        messages = FakeMessages()
        limits = general.client.timeout, general.client.max_retries
        general.client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
        plan = asyncio.run(general.plan(BattleStart(game=game), State(t=10, units=[]), None, "report"))
        self.assertIs(type(plan), Plan)
        self.assertEqual(plan.intent, "hold")
        (kind, request), = messages.calls
        return kind, request, limits

    def test_attila_gets_its_own_schema(self):
        kind, request, limits = self.call("attila")
        self.assertEqual(kind, "create")
        group = request["output_config"]["format"]["schema"]["$defs"]["GroupOrder"]["properties"]
        self.assertIn("ability", group)
        self.assertNotIn("skirmish", group)

    def test_rome_keeps_its_plan_model(self):
        kind, request, limits = self.call("rome-remastered")
        self.assertEqual(kind, "parse")
        check_expected(self, "rome-remastered_api_plan_schema.json",
                       json.dumps(TypeAdapter(request["output_format"]).json_schema(), indent=1) + "\n")

    def test_both_games_cache_the_system_prompt_and_end_a_stalled_call(self):
        for game in ("attila", "rome-remastered"):
            kind, request, limits = self.call(game)
            self.assertEqual(limits, (60.0, 0))
            self.assertEqual(request["system"][0]["cache_control"], {"type": "ephemeral"})
