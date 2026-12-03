"""The OpenAI-compatible backend's usage record: cached tokens under OpenAI's and DeepSeek's names, and the amount
that OpenRouter charged. Also the time limit of a call."""

from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest import mock

from openai.types import CompletionUsage

from rome_ai.general import OpenAIGeneral
from rome_ai.protocol import BattleStart, State


def usage(**extra) -> CompletionUsage:
    return CompletionUsage.model_validate({"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120, **extra})


class Usage(unittest.TestCase):
    def setUp(self):
        self.general = OpenAIGeneral("model", api_key="key")

    def test_openai_cached_tokens(self):
        self.general._record_usage(usage(prompt_tokens_details={"cached_tokens": 60}))
        self.assertEqual(self.general.last_usage, {"input": 40, "cache_read": 60, "output": 20})

    def test_deepseek_cached_tokens(self):
        self.general._record_usage(usage(prompt_cache_hit_tokens=60))
        self.assertEqual(self.general.last_usage, {"input": 40, "cache_read": 60, "output": 20})

    def test_openrouter_cost(self):
        self.general._record_usage(usage(cost=0.0012))
        self.assertEqual(self.general.last_usage, {"input": 100, "cache_read": 0, "output": 20, "cost_usd": 0.0012})


class Deadline(unittest.TestCase):
    def test_stalled_call_ends(self):
        async def stall(**_):
            await asyncio.sleep(10)

        general = OpenAIGeneral("model", api_key="key")
        general.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=stall)))
        with mock.patch("rome_ai.general.OPENAI_TIMEOUT_S", 0.01), self.assertRaisesRegex(RuntimeError, "no answer"):
            asyncio.run(general.plan(BattleStart(game="attila"), State(t=10, units=[]), None, "report"))
