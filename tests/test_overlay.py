"""The overlay's text: the general's intent, note and thinking, and for each of our units what the server knows."""

from __future__ import annotations

import unittest
from unittest import mock

from rome_ai.executor import Executor
from rome_ai.general import NO_LOOKAHEAD, ClaudeCodeGeneral
from rome_ai.overlay import overlay_text
from rome_ai.plan import GroupOrder, Plan
from rome_ai.protocol import BattleStart, State, Unit
from rome_ai.server import BattleSession

from .support import Writer


def unit(i: int, alliance: int, y: float) -> Unit:
    return Unit(id=i, alliance=alliance, name="spears", category="infantry", cls="heavy", x=0, y=y,
                heading=180 * alliance, soldiers=90, max_soldiers=100, morale=1, fatigue=0)


class Thinker:
    last_thinking = "His cavalry is slow: attack the centre."


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.session = s = BattleSession(Thinker(), 8.0, Writer())
        s.start = BattleStart(game="attila")
        s.executor = Executor(s.start)
        s.plan = Plan(intent="Break his centre.", note="He holds the hill.", groups=[
            GroupOrder(name="centre", unit_ids=[20101], task="attack", target_unit=10101, attack_type="melee",
                       lookahead=NO_LOOKAHEAD)])
        s.plan_since, s.plan_why = 290.0, "first plan"
        s.executor.new_plan(s.plan)
        s.state = State(t=300, units=[unit(20101, 1, 200), unit(20102, 1, 210), unit(10101, 0, 0)])
        s.executor.tick(s.state, s.plan)
        self.snap = overlay_text(s)

    def test_header(self):
        self.assertEqual(self.snap["header"].splitlines(), [
            "t=300s", "plan from t=290s (10s old), asked because: first plan", "INTENT: Break his centre.",
            "NOTE: He holds the hill.", "THINKING: His cavalry is slow: attack the centre."])

    def test_only_our_units(self):
        self.assertEqual([i for i, _ in self.snap["units"]], [20101, 20102])

    def test_unit_in_a_group(self):
        text = self.snap["details"][20101]
        self.assertTrue(text.startswith("REPORT #20101 spears"), text)
        self.assertIn("""GROUP 'centre' {"task": "attack", "target_unit": 10101""", text)
        self.assertIn("EXPECT 2s (rule-based general: no look-ahead) | 5s", text)
        self.assertIn("EXECUTOR last order", text)
        self.assertIn("STATE category=infantry cls=heavy x=0.0 y=200.0", text)

    def test_unit_without_a_group(self):
        self.assertIn("GROUP none in the current plan", self.snap["details"][20102])


class Recorder:
    def show(self, snap: dict | None) -> None:
        self.snap = snap

    def hide(self) -> None:
        self.snap = None


class Fault(unittest.TestCase):
    def test_shown_in_the_window_not_raised(self):
        window = Recorder()
        session = BattleSession(Thinker(), 8.0, Writer())  # no battle start: building the text fails
        with mock.patch("rome_ai.server.OVERLAY", window):
            session._show_overlay()
        self.assertIn("Traceback", window.snap["header"])


class Hidden(unittest.TestCase):
    def test_when_the_battle_stops(self):
        window = Recorder()
        window.show({"header": "t=300s", "units": [], "details": {}})
        with mock.patch("rome_ai.server.OVERLAY", window):
            BattleSession(Thinker(), 8.0, Writer()).stop()
        self.assertIsNone(window.snap)


def thinking(*texts: str) -> dict:
    return {"type": "assistant", "message": {"id": "a", "content": [{"type": "thinking", "thinking": t} for t in texts]}}


class ClaudeCodeThinking(unittest.TestCase):
    def test_text_of_the_blocks_that_have_one(self):
        general = ClaudeCodeGeneral(binary="claude")
        result = {"type": "result", "usage": {}, "structured_output": {"intent": "", "note": "", "groups": []}}
        general._finish(result, [thinking("", "Hold the ford."), thinking("Then charge.")])
        self.assertEqual(general.last_thinking, "Hold the ford.\n\nThen charge.")
        general._finish(result)
        self.assertEqual(general.last_thinking, "")


if __name__ == "__main__":
    unittest.main()
