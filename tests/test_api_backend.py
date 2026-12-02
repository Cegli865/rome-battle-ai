"""The Anthropic API backend's requests: a cached system prompt, a timeout, and the game's own schema for Attila."""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from rome_ai.general import ClaudeGeneral
from rome_ai.plan import Plan
from rome_ai.protocol import BattleStart, State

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
        return self.response(parsed_output=Plan.model_validate(PLAN))


class Requests(unittest.TestCase):
    def call(self, game: str) -> tuple[ClaudeGeneral, str, dict]:
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test"}):
            general = ClaudeGeneral()
        messages = FakeMessages()
        timeout, retries = general.client.timeout, general.client.max_retries
        general.client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
        plan = asyncio.run(general.plan(BattleStart(game=game), State(t=10, units=[]), None, "report"))
        self.assertEqual(plan.intent, "hold")
        self.assertEqual((timeout, retries), (60.0, 0))
        (kind, request), = messages.calls
        self.assertEqual(request["system"][0]["cache_control"], {"type": "ephemeral"})
        return general, kind, request

    def test_attila_gets_its_own_schema(self):
        _, kind, request = self.call("attila")
        self.assertEqual(kind, "create")
        group = request["output_config"]["format"]["schema"]["$defs"]["GroupOrder"]["properties"]
        self.assertIn("ability", group)
        self.assertNotIn("skirmish", group)

    def test_rome_keeps_the_plan_model(self):
        _, kind, request = self.call("rome-remastered")
        self.assertEqual(kind, "parse")
        self.assertIs(request["output_format"], Plan)
