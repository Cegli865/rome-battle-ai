"""The OpenAI-compatible backend's usage record: cached tokens under OpenAI's and DeepSeek's names, and the amount
that OpenRouter charged. Also its client's time limit."""

from __future__ import annotations

import unittest

from openai.types import CompletionUsage

from rome_ai.general import OpenAIGeneral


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


class Client(unittest.TestCase):
    def test_stalled_call_ends(self):
        client = OpenAIGeneral("model", api_key="key").client
        self.assertEqual((client.timeout, client.max_retries), (60.0, 0))
