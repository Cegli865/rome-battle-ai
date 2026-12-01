"""The battle log: what each plan cost, how many turns it took, the orders sent and each reflex that fired."""

from __future__ import annotations

import asyncio
import io
import json
import unittest

from rome_ai.executor import Executor
from rome_ai.general import NO_LOOKAHEAD, ClaudeCodeGeneral, RuleGeneral
from rome_ai.plan import Event, GroupOrder, Plan, Reflex, ReflexOrder
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession

PLAN = {"intent": "hold", "note": "", "groups": []}


def result(total_cost: float) -> dict:
    return {"type": "result", "total_cost_usd": total_cost, "usage": {"output_tokens": 100}, "structured_output": PLAN}


def answer(message_id: str) -> dict:
    return {"type": "assistant", "message": {"id": message_id, "content": []}}


class ClaudeCodeAccounting(unittest.TestCase):
    def setUp(self):
        self.general = ClaudeCodeGeneral(binary="claude")

    def cost(self, total_cost: float) -> float:
        self.general._finish(result(total_cost), [answer("a")])
        return self.general.last_usage["cost_usd"]

    def test_cost_of_each_plan_from_the_running_total(self):
        self.assertEqual([self.cost(t) for t in (0.10, 0.14, 0.18)], [0.10, 0.04, 0.04])
        self.assertAlmostEqual(self.general.cost_usd, 0.18)

    def test_a_new_process_starts_its_total_again(self):
        self.cost(0.10)
        asyncio.run(self.general.close())
        self.assertEqual(self.cost(0.05), 0.05)
        self.assertAlmostEqual(self.general.cost_usd, 0.15)

    def test_turns_count_answers_not_events(self):
        self.general._finish(result(0.1), [answer("a"), answer("a")])
        self.assertEqual(self.general.last_usage["turns"], 1)
        self.assertIsNone(self.general.last_stream)

    def test_messages_kept_when_an_answer_was_rejected(self):
        messages = [answer("a"), {"type": "user", "message": {"content": "invalid"}}, answer("b")]
        self.general._finish(result(0.1), messages)
        self.assertEqual(self.general.last_usage["turns"], 2)
        self.assertEqual(self.general.last_stream, messages)


class Writer:
    def write(self, data: bytes) -> None:
        pass

    async def drain(self) -> None:
        pass


class SessionLog(unittest.TestCase):
    def test_orders_and_each_reflex_once(self):
        ours = Unit(id=20101, alliance=1, name="ours", category="infantry", cls="heavy", x=0, y=300, heading=180,
                    soldiers=100, max_soldiers=100, morale=1, fatigue=0)
        foe = Unit(id=10101, alliance=0, name="foe", category="infantry", cls="heavy", x=0, y=-300, heading=0,
                   soldiers=100, max_soldiers=100, morale=1, fatigue=0)
        hold = Reflex(event=Event(type="after", seconds=1), order=ReflexOrder(type="hold"))
        group = GroupOrder(name="line", unit_ids=[20101], task="move", target_point=[0, 200], lookahead=NO_LOOKAHEAD,
                           reflexes=[hold])
        session = BattleSession(RuleGeneral(), 8.0, Writer())
        session.start = BattleStart()
        session.executor = Executor(session.start)
        session.plan = Plan(intent="", note="", groups=[group])
        session.executor.new_plan(session.plan)
        session.battle_log = io.StringIO()
        for t in (10.0, 11.0, 11.5):
            asyncio.run(session.on_state(State(t=t, units=[ours.model_copy(), foe.model_copy()])))
        events = [json.loads(line) for line in session.battle_log.getvalue().splitlines()]
        reflexes = [e for e in events if e["event"] == "reflex"]
        self.assertEqual([(e["group"], e["reflex"], e["t"]) for e in reflexes], [("line", "#1", 11.0)])
        self.assertEqual([e["t"] for e in events if e["event"] == "orders"][:1], [10.0])

    def test_stop_closes_the_log(self):
        session = BattleSession(RuleGeneral(), 8.0, Writer())
        log = session.battle_log = io.StringIO()
        session.stop()
        self.assertTrue(log.closed)
        self.assertIsNone(session.battle_log)
