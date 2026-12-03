"""The 'general': produces a Plan from the battle state every few seconds.

Backends:
  claude  - Anthropic API (official SDK, structured output)
  openai  - any OpenAI-compatible endpoint: ChatGPT, or a local model via
            Ollama / llama.cpp / vLLM (set --base-url)
  claude-code - Claude Code CLI in headless mode (`claude -p`), runs on your
            Claude subscription login instead of an API key
  rule    - no LLM; a simple heuristic general for offline testing
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
from typing import Protocol

from .describe import describe
from .geometry import alive, centroid, dist, nearest
from .plan import ATTILA, ROME_API_PLAN, ROME_ONLY_FIELDS, GroupOrder, Lookahead, Plan, plan_schema

# the rule-based general does not look ahead: the required look-ahead entries say so
NO_LOOKAHEAD = [Lookahead(in_s=t, expect="(rule-based general: no look-ahead)") for t in (2, 5, 10)]
from .protocol import BattleStart, State

log = logging.getLogger(__name__)


class General(Protocol):
    # loaded from data/prompts/ for the battle's game before each battle
    system: str  # instructions: the plan format, tasks and reflexes
    rules: str  # game rules
    strategy: str  # tactical advice

    async def plan(self, start: BattleStart, state: State, previous: Plan | None, message: str) -> Plan:
        """message: the report built from start, state and previous (see _user_message)."""
        ...


def rule_lines(text: str) -> str:
    """Only the bullet points of the rules and strategy go to the model; headings and notes are for humans."""
    return "\n".join(line.strip() for line in text.splitlines() if line.strip().startswith(("- ", "* ")))


def system_prompt(system: str, rules: str, briefing: str | None = None, strategy: str = "") -> str:
    """Everything that stays the same for a whole battle: instructions, game rules, strategy, maps.
    Kept byte-identical between plans so the CLI/API prompt cache can reuse it."""
    out = system
    rules, strategy = rule_lines(rules), rule_lines(strategy)
    if rules:
        out += (
            "\n\nGAME RULES: facts about the game and hard rules of your command. They are always true - plan "
            "with them, and break one only when the battle is otherwise lost (then set last_resort=true on the "
            "group that breaks it):\n" + rules.strip()
        )
    if strategy:
        out += (
            "\n\nSTRATEGY: advice from your commander, sound in most situations. Weigh it, but depart from it "
            "when the situation clearly calls for something else:\n" + strategy.strip()
        )
    if briefing:
        out += "\n\nBATTLEFIELD (fixed for this battle):\n" + briefing
    return out


def _near_segment(p, a, b, r: float) -> bool:
    """Is point p within r metres of the segment a-b?"""
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy or 1)))
    return ((p[0] - ax - t * dx) ** 2 + (p[1] - ay - t * dy) ** 2) ** 0.5 <= r


def _ensure_briefing(start: BattleStart, state: State) -> None:
    # Attila sends no terrain, but its briefing still carries the unit types and the armies
    if start.briefing is None and (start.terrain is not None or start.masks is not None or start.game == "attila"):
        from .describe import describe_static

        start.briefing = describe_static(start, state)


# The look-ahead and the conditions are left out: the conditions are listed, with their state, in YOUR CONDITIONS.
HIDDEN_ORDER_FIELDS = {"name", "unit_ids", "task", "target_unit", "target_point", "lookahead", "reflexes", "conditions",
                       *ROME_ONLY_FIELDS["GroupOrder"]}


def _orders_in_force(plan: Plan) -> str:
    """One line for each group, in place of the plan's JSON, which repeats every key and the look-ahead texts."""
    lines = [f"  intent: {plan.intent}"]
    for g in plan.groups:
        head = g.task + (f" #{g.target_unit}" if g.target_unit is not None else "") + (
            f" to {_short(g.target_point)}" if g.target_point else "")
        rest = g.model_dump(exclude_defaults=True, exclude=HIDDEN_ORDER_FIELDS)
        lines.append(f"  '{g.name}' {','.join(f'#{i}' for i in g.unit_ids)}: {head}"
                     + "".join(f" {k}={_short(v)}" for k, v in rest.items()))
    for s in plan.unit_groups or []:
        lines.append(f"  unit set '{s.name}': {','.join(f'#{i}' for i in s.units)}")
    return "\n".join(lines)


def _short(v) -> str:
    if isinstance(v, bool):
        return json.dumps(v)
    if isinstance(v, float):
        return f"{v:.1f}".rstrip("0").rstrip(".")
    if isinstance(v, list):
        return "[" + ",".join(_short(n) for n in v) + "]"
    if isinstance(v, dict):
        return "{" + " ".join(f"{k}={_short(n)}" for k, n in v.items()) + "}"
    return str(v)


def _user_message(start: BattleStart, state: State, previous: Plan | None) -> str:
    _ensure_briefing(start, state)
    msg =describe(start, state, start.terrain, static=start.briefing is None)
    if start.notes and start.new_bridge:
        t, n = start.notes[-1]
        msg += f"\n\nYOUR LAST NOTE TO YOURSELF ({t:.0f}s): {n}"
    elif start.notes:
        msg += "\n\nYOUR NOTES TO YOURSELF (from your last plans, oldest first):\n" + "\n".join(
            f"  {t:.0f}s: {n}" for t, n in start.notes[-NOTES_SHOWN:])
    if previous is not None:
        age = f" (in force for {state.t - state.plan_since:.0f} s" + (
            " - units may not have moved on it yet; that is not a sign it failed)" if state.t - state.plan_since < 6 else ")"
        ) if state.plan_since is not None and state.t >= state.plan_since else ""
        if start.new_bridge:
            msg += f"\n\nYOUR ORDERS IN FORCE{age}:\n" + _orders_in_force(previous)
        else:
            msg += f"\n\nYOUR CURRENT PLAN{age}:\n" + previous.model_dump_json(indent=None, exclude_defaults=True,
                                                                              exclude={"note"})
        if start.new_bridge:
            ordered = {i for g in previous.groups for i in g.unit_ids}
            idle = [u.id for u in state.units if u.alliance == start.ai_alliance and u.id not in ordered
                    and u.soldiers > 0 and u.action not in ("dead", "routing")]
            if idle:
                msg += "\nUNITS WITHOUT AN ORDER (they stand still): " + ", ".join(f"#{i}" for i in idle)
        if start.town_graph is not None and not start.player_is_attacker:
            from .town_graph import approach_summary

            kind = {0: "ram", 1: "ladders", 2: "siege tower"}
            units = {u.id: u for u in state.units if u.alliance == start.ai_alliance}
            for grp in previous.groups:
                targets = [grp.target_building] if grp.task == "attack_building" and grp.target_building else (grp.path or [])
                nodes = [str(t) for t in targets
                         if (n := start.town_graph.nodes.get(str(t))) is not None and n.kind in ("gate", "wall")]
                for uid in grp.unit_ids:
                    u = units.get(uid)
                    if u is not None and u.engines > 0 and u.engine_type in kind and nodes:
                        start.siege_targets[nodes[0]] = f"{kind[u.engine_type]} #{uid}"
            # equipment the game's AI is using: the gate / wall section it stands at
            for u in units.values():
                if u.game_ai and u.engines > 0 and u.engine_type in kind:
                    near = [n for n in start.town_graph.nodes.values() if n.kind in ("gate", "wall")
                            and (n.x - u.x) ** 2 + (n.y - u.y) ** 2 < 40 ** 2]
                    if near:
                        n = min(near, key=lambda n: (n.x - u.x) ** 2 + (n.y - u.y) ** 2)
                        start.siege_targets[n.id] = f"{kind[u.engine_type]} #{u.id}"
            if start.siege_targets:
                msg += ("\nYOUR SIEGE EQUIPMENT GOES TO / STANDS AT: " + "; ".join(
                    f"{n} ({w})" for n, w in sorted(start.siege_targets.items()))
                    + " - do NOT bombard these with your artillery, you would destroy your own equipment")
                from .town_graph import to_gatehouse

                g = start.town_graph
                # units whose ladders / tower were placed: up on the wall - the way to the nearest gatehouse
                up = []
                for node, what in start.siege_targets.items():
                    if "ram" in what:
                        continue
                    uid = int(what.split("#")[1])
                    u = units.get(uid)
                    n = g.nodes.get(node)
                    if u is None or u.engines > 0 or n is None or ((u.x - n.x) ** 2 + (u.y - n.y) ** 2) ** 0.5 > 25:
                        continue
                    r = to_gatehouse(g, node)
                    if r:
                        up.append(f"#{uid} at {node} -> gatehouse {r[0][-1]} along the wall: path {r[0]} ({r[1]:.0f}m)")
                if up:
                    msg += ("\nUNITS UP ON THE WALL (their ladders / tower are placed): " + "; ".join(up)
                            + " - send them to that gatehouse to take the gate and open it for the army, do not let "
                              "them go down to fight outside")
                # artillery shots at a target behind one of those wall sections hit the section on the way
                warn = []
                for grp in previous.groups:
                    if grp.task != "attack" or grp.target_unit is None:
                        continue
                    t = next((x for x in state.units if x.id == grp.target_unit), None)
                    for uid in grp.unit_ids:
                        a = units.get(uid)
                        if a is None or a.category != "siege" or t is None:
                            continue
                        for node in start.siege_targets:
                            n = g.nodes.get(node)
                            if n is not None and _near_segment((n.x, n.y), (a.x, a.y), (t.x, t.y), 30):
                                warn.append(f"#{uid} shooting at #{t.id} fires over {node}")
                if warn:
                    msg += ("\nWARNING - YOUR ARTILLERY HITS YOUR OWN SIEGE EQUIPMENT: " + "; ".join(warn)
                            + " - shots aimed past that wall section hit it; pick a target elsewhere")

            mine = [u for u in state.units if u.alliance == start.ai_alliance]
            a = approach_summary(start.town_graph, previous, mine)
            if a:
                msg += "\n" + a
        msg += _line_gaps(start, state, previous)
        ids = {u.id: u for u in state.units}
        away = {u.id for u in state.off_field}
        bad = [f"{grp.name!r} -> #{grp.target_unit} ("
               + ("not on the battlefield" if grp.target_unit in away else
                  "your own unit" if grp.target_unit in ids else "no such unit") + ")"
               for grp in previous.groups if grp.task == "attack" and grp.target_unit is not None
               and (grp.target_unit not in ids or ids[grp.target_unit].alliance == start.ai_alliance)]
        if bad:
            msg += ("\nWRONG TARGETS in your last plan (the units attack the nearest enemy instead): " + "; ".join(bad)
                    + " - target_unit must be an ENEMY unit id")
    if previous is not None and previous.route_requests and start.town_graph is not None:
        from .town_graph import requested_routes

        rr = requested_routes(start.town_graph, start.buildings, previous.route_requests)
        if rr:
            msg += "\n" + rr
    msg += _artillery_reminder(start, state, previous)
    ask = ("Give the changes to your orders (only the groups that change)." if start.new_bridge and previous is not None
           else "Give the updated plan.")
    one, field = ("condition", "conditions") if start.new_bridge else ("reflex", "reflexes")
    msg += (f"\n\n{ask} Every group that will face a threat PREDICTED above must get at least "
            f"one {one} (the {field} field of the group) to answer it the moment it happens."
            if "IS WAITING for the threats PREDICTED" in msg else f"\n\n{ask}")
    return msg


def _line_gaps(start: BattleStart, state: State, previous: Plan) -> str:
    """Holes and misalignments in the lines the general ordered (edge to edge, from each unit's real front width)."""
    from .units_db import line_gaps

    units = {u.id: u for u in state.units if u.alliance == start.ai_alliance and u.soldiers > 0}
    out = []
    for i, grp in enumerate(previous.groups):
        if grp.task not in ("move", "halt") or grp.shape != "line":
            continue
        gaps = line_gaps([units[x] for x in grp.unit_ids if x in units], grp.facing_deg)
        if gaps:
            out.append(f"group {i + 1} {[x for x in grp.unit_ids if x in units]}: " + ", ".join(gaps))
    if not out:
        return ""
    return ("\nLINE GAPS (edge to edge, as they stand now; spacing_m is this edge-to-edge gap): "
            + "; ".join(out))


def _artillery_reminder(start: BattleStart, state: State, previous: Plan | None) -> str:
    """Attacking stone walls with artillery that still has ammunition: say plainly what the strategy wants
    and what the artillery is doing now (the general tends to forget those orders among the many others)."""
    g = start.town_graph
    if g is None or start.player_is_attacker or g.walls != "stone":
        return ""
    arty = [u for u in state.units if u.alliance == start.ai_alliance and u.category == "siege" and u.engines > 0
            and (u.ammo is None or u.ammo > 0.05)]
    if not arty:
        return ""
    doing = []
    for u in arty:
        grp = next((x for x in (previous.groups if previous else []) if u.id in x.unit_ids), None)
        if grp is None:
            doing.append(f"#{u.id} has no task")
        elif grp.task == "attack_building":
            doing.append(f"#{u.id} bombards {grp.target_building}")
        elif grp.task == "attack":
            doing.append(f"#{u.id} shoots at enemy unit #{grp.target_unit}")
        else:
            doing.append(f"#{u.id} {grp.task}")
    ammo = ", ".join(f"#{u.id} {'?' if u.ammo is None else f'{u.ammo:.0%}'}" for u in arty)
    return ("\nARTILLERY vs STONE WALLS (strategy): first shoot off the artillery's ammunition at the town "
            "defences - towers that shoot your men, or wall sections away from your own siege equipment "
            "(task=attack_building, target_building=T..w / W..) - and start the assault with rams, towers and "
            f"ladders only after that. Ammunition left: {ammo}. Now: {'; '.join(doing)}.")


class ClaudeGeneral:
    system = ""
    rules = ""
    strategy = ""
    last_usage: dict | None = None

    def __init__(self, model: str = "claude-opus-5-5", effort: str = "low") -> None:
        import anthropic

        self.client = anthropic.AsyncAnthropic()
        # Attila: a stalled call must end, so that the fallback to the game's AI can start: the SDK would wait 10 minutes
        # and try twice more. A plan older than a minute is out of date, and the plan loop asks again on its next cycle.
        self.new_bridge_client = self.client.with_options(timeout=60.0, max_retries=0)
        self.model = model
        # Battles run in real time: low effort keeps latency down. Raise it
        # (or pause the game while thinking) if the plans are too naive.
        self.effort = effort

    async def plan(self, start: BattleStart, state: State, previous: Plan | None, message: str) -> Plan:
        system = system_prompt(self.system, self.rules, start.briefing, self.strategy)
        request = dict(
            model=self.model,
            max_tokens=16000,
            messages=[{"role": "user", "content": message}],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if start.new_bridge:  # the game's own schema: Plan would offer Rome's options
            import anthropic

            schema = anthropic.transform_schema(plan_schema(start.game))
            response = await self.new_bridge_client.beta.messages.create(
                **request, output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
                # the same for the whole battle, and plans come less than the cache's 5 minutes apart
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}])
            text = next((b.text for b in response.content if b.type == "text"), None)
            plan = (Plan.model_validate_json(text, context=ATTILA)
                    if text is not None and response.stop_reason != "refusal" else None)
        else:
            response = await self.client.beta.messages.parse(**request, system=system, output_format=ROME_API_PLAN,
                                                             output_config={"effort": self.effort})
            parsed = response.parsed_output if response.stop_reason != "refusal" else None
            plan = Plan.model_validate(parsed.model_dump()) if parsed is not None else None
        if plan is None:
            raise RuntimeError(f"no plan (stop_reason={response.stop_reason})")
        u = response.usage
        self.last_usage = {"input": u.input_tokens, "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                           "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
                           "output": u.output_tokens}
        return plan


def _find_claude_cli() -> str:
    import glob
    import shutil

    found = shutil.which("claude")
    if found:
        return found
    # the copy bundled with the Claude desktop app (path changes with each update)
    bundled = sorted(glob.glob(os.path.expanduser("~/.config/Claude/claude-code/*/*/claude")), key=os.path.getmtime)
    if bundled:
        return bundled[-1]
    raise SystemExit("claude CLI not found; install Claude Code or pass --claude-bin")


# Claude Code keeps one conversation per process: every plan re-reads all the earlier reports and plans. Each
# report is self-contained (the whole battle state and the current plan), so after this many plans the
# conversation starts afresh; the fixed system prompt is the same, so it still comes from the prompt cache.
CONVERSATION_PLANS = 3  # each plan sees at most the 2 previous exchanges
# The new bridge's report carries the current orders, so an earlier exchange only adds cache writes: Claude Code writes
# every message to the 1-hour cache, at twice the input price. The next process is started in the background.
NEW_BRIDGE_CONVERSATION_PLANS = 1
NOTES_SHOWN = 5  # the general's notes to himself kept in every report: memory beyond the short conversation


class ClaudeCodeGeneral:
    system = ""
    rules = ""
    strategy = ""
    """Uses `claude -p` (headless Claude Code) with structured output. No tools, no session state."""

    def __init__(self, model: str = "claude-sonnet-5-5", effort: str = "low", binary: str | None = None,
                 fresh_process: bool = False) -> None:
        self.bin = binary or _find_claude_cli()
        self.plans = 0
        self.tokens_in = self.tokens_out = 0
        self.cost_usd = 0.0  # what the same calls would cost on the API; on a subscription they count toward plan limits
        self.model = model
        self.effort = effort
        # one `claude` process per conversation of CONVERSATION_PLANS plans (stream-json in/out), unless fresh_process
        self.fresh_process = fresh_process
        self.proc: asyncio.subprocess.Process | None = None
        self.proc_system: tuple | None = None  # (battle, system prompt) the running process was started for
        self.pending = 0  # messages sent to the process whose answer has not been read yet
        self.proc_plans = 0  # plans answered by the running process (its conversation length)
        # the next conversation's process, started after a plan so that its start (~0.7 s) does not delay the next one
        self.spare: tuple[tuple, asyncio.Task] | None = None  # (key of its system prompt, the task that starts it)
        self.proc_cost = 0.0  # the CLI reports total_cost_usd as a running total of its process, not per answer
        self.last_usage: dict | None = None  # tokens of the last plan, for the battle log
        self.last_stream: list[dict] | None = None  # messages of the last answer, kept when it took several turns
        self.last_thinking = ""  # of the last answer: Claude Code gives the text of only some thinking blocks
        self.rate_limit: dict | None = None  # last rate_limit_event info: subscription 5-hour / 7-day usage

    def describe(self) -> dict:
        return {"backend": "claude-code", "model": self.model, "effort": self.effort,
                "process": "fresh per plan" if self.fresh_process else "one per battle"}

    def _args(self, game: str) -> tuple[list[str], dict | None]:
        haiku_4 = "haiku-4" in self.model
        # Haiku 4.5 has no effort levels, and with Claude Code's default thinking budget a plan took ~65 s;
        # MAX_THINKING_TOKENS=0 brings it to ~10 s.
        env = dict(os.environ, MAX_THINKING_TOKENS="0") if haiku_4 else None
        effort = [] if haiku_4 else ["--effort", self.effort]
        args = ["--model", self.model, *effort, "--json-schema", json.dumps(plan_schema(game)), "--tools", "",
                "--no-session-persistence", "--strict-mcp-config", "--setting-sources", ""]
        return args, env

    def _system_prompt_file(self, system: str) -> str:
        """Windows limits a command line to 32767 characters, and the system prompt alone can pass that."""
        path = os.path.join(tempfile.gettempdir(), f"rome_ai_system_{os.getpid()}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(system)
        return path

    async def close(self) -> None:
        """End the battle's claude processes (a new battle starts a new one)."""
        await self._end_conversation()
        spare, self.spare = self.spare, None
        if spare is not None:
            await _end(await spare[1])

    async def _end_conversation(self) -> None:
        proc, self.proc, self.proc_system, self.pending, self.proc_plans = self.proc, None, None, 0, 0
        self.proc_cost = 0.0
        await _end(proc)

    async def _spawn(self, game: str, system: str) -> asyncio.subprocess.Process:
        args, env = self._args(game)
        proc = await asyncio.create_subprocess_exec(
            self.bin, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--system-prompt-file", self._system_prompt_file(system), *args,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            cwd=os.path.expanduser("~"), env=env, limit=64 * 1024 * 1024,
        )
        log.info("claude process started (pid %d)", proc.pid)
        return proc

    async def _take_spare(self, key: tuple) -> asyncio.subprocess.Process | None:
        spare, self.spare = self.spare, None
        if spare is None:
            return None
        proc = await spare[1]
        if spare[0] == key and proc.returncode is None:
            return proc
        await _end(proc)  # started for another battle or another briefing
        return None

    async def plan(self, start: BattleStart, state: State, previous: Plan | None, message: str) -> Plan:
        self.last_stream = None
        if self.fresh_process:
            return await self._plan_fresh(start, message)
        _ensure_briefing(start, state)  # before the system prompt, which carries it
        system = system_prompt(self.system, self.rules, start.briefing, self.strategy)
        key = (id(start), system)  # a new battle or a changed briefing (e.g. the town graph arrived)
        limit = NEW_BRIDGE_CONVERSATION_PLANS if start.new_bridge else CONVERSATION_PLANS
        if self.proc is not None and self.proc_plans >= limit:
            log.debug("conversation reached %d plans - starting a fresh one", self.proc_plans)
            await self._end_conversation()
        if self.proc is None or self.proc.returncode is not None or self.proc_system != key:
            # a new battle, or the briefing changed (e.g. the town graph arrived): a new conversation
            await self._end_conversation()
            self.proc = await self._take_spare(key) or await self._spawn(start.game, system)
            self.proc_system = key
        msg = {"type": "user", "message": {"role": "user", "content": message}}
        self.proc.stdin.write((json.dumps(msg) + "\n").encode())
        await self.proc.stdin.drain()
        self.pending += 1
        try:
            # answers come in order; a plan cancelled on pause leaves its answer in the stream - skip those
            while True:
                res, messages = await asyncio.wait_for(self._read_result(), timeout=120)
                self.pending -= 1
                if self.pending <= 0:
                    self.pending = 0
                    break
                log.info("skipped a stale answer (from a plan interrupted by a pause)")
        except (asyncio.TimeoutError, RuntimeError):
            await self.close()  # don't reuse a process in an unknown state
            raise
        self.proc_plans += 1
        if start.new_bridge and self.proc_plans >= limit and self.spare is None:
            self.spare = (key, asyncio.create_task(self._spawn(start.game, system)))
        return self._finish(res, messages, start.new_bridge)

    async def _read_result(self) -> tuple[dict, list[dict]]:
        """The next result, and the assistant and user messages before it: a rejected answer and its error."""
        messages: list[dict] = []
        while True:
            line = await self.proc.stdout.readline()
            if not line:
                raise RuntimeError("claude process ended")
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "rate_limit_event":
                self.rate_limit = ev.get("rate_limit_info")
            if ev.get("type") in ("assistant", "user"):
                messages.append(ev)
            if ev.get("type") == "result":
                return ev, messages

    def _finish(self, res: dict, messages: list[dict] | None = None, new_bridge: bool = False) -> Plan:
        total = res.get("total_cost_usd") or 0.0
        cost, self.proc_cost = total - self.proc_cost, total
        self.cost_usd += cost
        # one answer can come as several events that share its message id
        turns = None if messages is None else len({m["message"].get("id") for m in messages if m.get("type") == "assistant"})
        if turns is not None and turns > 1:
            self.last_stream = messages
        self.last_thinking = "\n\n".join(b["thinking"] for m in messages or [] if m.get("type") == "assistant"
                                         for b in m["message"].get("content", []) if b.get("type") == "thinking" and b.get("thinking"))
        if res.get("is_error"):
            raise RuntimeError(f"claude: {res.get('result')}")
        u = res.get("usage") or {}
        tin = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
        self.last_usage = {"input": u.get("input_tokens", 0), "cache_read": u.get("cache_read_input_tokens", 0),
                           "cache_write": u.get("cache_creation_input_tokens", 0), "output": u.get("output_tokens", 0),
                           "conversation_plans": self.proc_plans, "turns": turns, "cost_usd": round(cost, 6)}
        self.plans += 1
        self.tokens_in += tin
        self.tokens_out += u.get("output_tokens", 0)
        log.info(
            "usage: %.1fs, %d in / %d out tokens (~$%.3f API-equivalent) | since server start: %d plans, %d in / %d out, ~$%.2f",
            (res.get("duration_ms") or 0) / 1000, tin, u.get("output_tokens", 0), cost,
            self.plans, self.tokens_in, self.tokens_out, self.cost_usd,
        )
        data = res.get("structured_output")
        if data is None:  # fall back to JSON in the text result
            text = res.get("result", "")
            data = json.loads(text[text.find("{") : text.rfind("}") + 1])
        if new_bridge:
            return Plan.model_validate(_with_swallowed_fields(data), context=ATTILA)
        return Plan.model_validate(data)

    async def _plan_fresh(self, start: BattleStart, message: str) -> Plan:
        """The old way: a new `claude -p` for every plan."""
        args, env = self._args(start.game)
        proc = await asyncio.create_subprocess_exec(
            self.bin, "-p",
            "--output-format", "json",
            "--system-prompt-file", self._system_prompt_file(system_prompt(self.system, self.rules, start.briefing, self.strategy)),
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=os.path.expanduser("~"),
            env=env,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(message.encode()), timeout=120)
        except asyncio.TimeoutError:
            proc.kill()
            raise RuntimeError("claude -p timed out")
        try:
            res = json.loads(out)
        except json.JSONDecodeError:
            raise RuntimeError(f"claude -p: unexpected output {out[:300]!r} {err[:300]!r}")
        self.proc_cost = 0.0
        return self._finish(res, new_bridge=start.new_bridge)


# The CLI reads the answer from the model's own tool-call markup. When the model closes a text field with the field's
# name (</note>) instead of </parameter>, the CLI takes the rest of the call as that text, and the fields after it are
# lost: unit sets that conditions name, groups to remove.
_SWALLOWED = re.compile(r'</\w+>\s*<parameter name="(\w+)">')


def _with_swallowed_fields(data: dict) -> dict:
    """data with the fields that a text field swallowed taken out of the text and given their own keys."""
    for key, value in list(data.items()):
        parts = _SWALLOWED.split(value) if isinstance(value, str) else [value]
        if len(parts) == 1:
            continue
        data[key] = parts[0]
        for name, raw in zip(parts[1::2], parts[2::2]):
            try:
                data[name] = json.loads(raw)
            except json.JSONDecodeError:
                data[name] = raw.strip()
        log.warning("the answer's %s held the fields %s: taken out", key, parts[1::2])
    return data


async def _end(proc: asyncio.subprocess.Process | None) -> None:
    if proc is not None and proc.returncode is None:
        proc.kill()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            pass


class OpenAIGeneral:
    system = ""
    rules = ""
    strategy = ""
    """ChatGPT, DeepSeek, or a local model behind an OpenAI-compatible server (Ollama: --base-url http://localhost:11434/v1).

    json_schema=False is for servers that only have JSON mode (response_format json_object), e.g. DeepSeek:
    the Plan schema then goes into the system prompt and the reply is validated here.
    """

    def __init__(self, model: str, base_url: str | None = None, api_key: str | None = None, json_schema: bool = True) -> None:
        import openai

        if api_key is None and base_url is not None:
            api_key = os.environ.get("OPENAI_API_KEY", "local")  # local servers accept anything
        self.client = openai.AsyncOpenAI(base_url=base_url, api_key=api_key)
        self.model = model
        self.json_schema = json_schema

    async def plan(self, start: BattleStart, state: State, previous: Plan | None, message: str) -> Plan:
        if not self.json_schema:
            return await self._plan_json_mode(start, message)
        response = await self.client.chat.completions.parse(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt(self.system, self.rules, start.briefing, self.strategy)},
                {"role": "user", "content": message},
            ],
            response_format=Plan if start.new_bridge else ROME_API_PLAN,
        )
        parsed = response.choices[0].message.parsed
        if parsed is None:
            raise RuntimeError("no plan from model")
        return Plan.model_validate(parsed.model_dump())

    async def _plan_json_mode(self, start: BattleStart, message: str) -> Plan:
        from pydantic import ValidationError

        system = (
            system_prompt(self.system, self.rules, start.briefing, self.strategy)
            + "\n\nAnswer with a single json object that matches this JSON Schema (no other text):\n"
            + json.dumps(plan_schema(start.game), separators=(",", ":"))
            + '\nExample: {"intent":"Hold the hill, cavalry on the left flank.","groups":[{"name":"line","unit_ids":[65537,65538],'
            '"task":"move","target_point":[120,-300],"shape":"line","spacing_m":4,"facing_deg":180},'
            '{"name":"horse","unit_ids":[65540],"task":"move","target_point":[60,-420],"waypoints":[[40,-350]],"run":true}]}'
        )
        last_error = ""
        for _ in range(2):  # JSON mode can return empty or invalid content now and then
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": message},
                ],
                response_format={"type": "json_object"},
                max_tokens=4000,
            )
            text = response.choices[0].message.content or ""
            u = response.usage
            if u is not None:
                log.info("usage: %d in (%s cached) / %d out tokens", u.prompt_tokens,
                         getattr(u, "prompt_cache_hit_tokens", "?"), u.completion_tokens)
            try:
                return Plan.model_validate_json(text)
            except ValidationError as e:
                last_error = f"invalid plan JSON: {str(e)[:300]} | {text[:200]!r}"
        raise RuntimeError(last_error)


class RuleGeneral:
    system = ""
    rules = ""  # ignored
    strategy = ""
    """Heuristic general for offline tests: infantry and general attack the nearest main enemy, cavalry
    goes round a flank (waypoint) onto missile troops, missile units shoot from where they are."""

    async def plan(self, start: BattleStart, state: State, previous: Plan | None, message: str = "") -> Plan:
        ai = start.ai_alliance
        mine = alive(u for u in state.units if u.alliance == ai)
        foes = alive(u for u in state.units if u.alliance != ai)
        if not mine or not foes:
            return Plan(intent="nothing to do", note="", groups=[])
        foe_missiles = [f for f in foes if f.category == "missile"]
        foe_main = [f for f in foes if f.category in ("infantry", "general")] or foes
        groups: list[GroupOrder] = []
        inf = [u for u in mine if u.category in ("infantry", "general")]
        if inf:
            tgt = nearest(_proxy(centroid(inf), inf[0]), foe_main)
            groups.append(GroupOrder(lookahead=NO_LOOKAHEAD, name="infantry", unit_ids=[u.id for u in inf], task="attack", target_unit=tgt.id, attack_type="melee"))
        cav = [u for u in mine if u.category == "cavalry"]
        if cav:
            prey = min(foe_missiles or foe_main, key=lambda f: min(dist(c, f) for c in cav))
            cx, cy = centroid(cav)
            side = 1 if cx >= prey.x else -1  # go round on the side the cavalry already is
            groups.append(GroupOrder(lookahead=NO_LOOKAHEAD, name="horse", unit_ids=[c.id for c in cav], task="move", run=True, attack_type=None,
                                     waypoints=[[prey.x + side * 200, prey.y]], target_point=[prey.x, prey.y]))
            if min(dist(c, prey) for c in cav) < 120:
                groups[-1] = GroupOrder(lookahead=NO_LOOKAHEAD, name="horse", unit_ids=[c.id for c in cav], task="attack", target_unit=prey.id,
                                        run=True, attack_from="rear", attack_type="melee")
        miss = [u for u in mine if u.category == "missile"]
        if miss:
            tgt = nearest(_proxy(centroid(miss), miss[0]), foes)
            groups.append(GroupOrder(lookahead=NO_LOOKAHEAD, name="archers", unit_ids=[u.id for u in miss], task="attack", target_unit=tgt.id,
                                     attack_type="shoot", fire_at_will=True, skirmish=True, keep_range_m=60))
        rest = [u for u in mine if u.category in ("siege", "other")]
        if rest:
            groups.append(GroupOrder(lookahead=NO_LOOKAHEAD, name="rest", unit_ids=[u.id for u in rest], task="halt", attack_type=None))
        return Plan(intent="pin them with the infantry, cavalry round the flank", note="", groups=groups)


def _proxy(xy: tuple[float, float], like):
    return like.model_copy(update={"x": xy[0], "y": xy[1]})


def make_general(backend: str, model: str | None, base_url: str | None, effort: str, claude_bin: str | None = None,
                 fresh_process: bool = False) -> General:
    if backend == "claude":
        return ClaudeGeneral(model or "claude-opus-5-5", effort)
    if backend == "claude-code":
        return ClaudeCodeGeneral(model or "claude-sonnet-5-5", effort, claude_bin, fresh_process)
    if backend == "openai":
        if not model:
            raise SystemExit("--model is required for the openai backend (e.g. gpt-5 or qwen3:14b)")
        return OpenAIGeneral(model, base_url)
    if backend == "deepseek":
        key = os.environ.get("DEEPSEEK_API_KEY")
        if not key:
            raise SystemExit("set DEEPSEEK_API_KEY (platform.deepseek.com) for the deepseek backend")
        return OpenAIGeneral(model or "deepseek-flash", base_url or "https://api.deepseek.com", key, json_schema=False)
    if backend == "rule":
        return RuleGeneral()
    raise SystemExit(f"unknown backend {backend!r}")
