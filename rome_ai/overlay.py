"""Two windows over the game for debugging. One lists our units, and for the unit picked in the list it shows the line
the general reads about the unit, the order of its group, the executor's last order, its reflexes, the predictions
about it and its raw state. The other shows the general's intent, note and thinking.

Tk runs in its own thread, because the event loop of the server holds the main thread. The event loop builds the text
and hands over finished strings, so the windows never read the battle objects while the loop changes them.

The text comes from _line and predictions, not from describe(): in a town battle describe() changes start.routes, which
the next report to the general shows."""

from __future__ import annotations

import re
import threading

from .describe import _line
from .geometry import alive
from .predict import predictions

REFRESH_MS = 250
UNITS_WIDTH, UNITS_HEIGHT = 460, 640
GENERAL_WIDTH, GENERAL_HEIGHT = 760, 150
LOOK = {"bg": "#000000", "fg": "#ff3b3b", "font": ("Consolas", 8), "bd": 0, "highlightthickness": 0}


def overlay_text(session) -> dict:
    """{"header": text, "units": [(id, label)], "details": {id: text}} for the session's last state."""
    start, state, plan, ex = session.start, session.state, session.plan, session.executor
    ai = start.ai_alliance
    mine = [u for u in state.units if u.alliance == ai and u.soldiers > 0]
    mine_alive, theirs_alive = alive(mine), alive(u for u in state.units if u.alliance != ai)
    pred = predictions(start, state)

    head = [f"t={state.t:.0f}s"]
    if session.fallback:
        head.append(f"THE GAME'S AI IS IN CHARGE: {session.failures} plans failed in a row")
    if plan is None:
        head.append("no plan yet")
    else:
        head += [f"plan from t={session.plan_since:.0f}s ({state.t - session.plan_since:.0f}s old), "
                 f"asked because: {session.plan_why}", f"INTENT: {plan.intent}", f"NOTE: {plan.note}"]
    thinking = getattr(session.general, "last_thinking", "")
    if thinking:
        head.append(f"THINKING: {thinking}")

    details = {}
    for u in mine:
        parts = ["REPORT, as the general reads it\n" + _line(
            u, theirs_alive, state.recent_losses.get(u.id, 0), u.id in state.stuck, state.goals.get(u.id),
            state.velocity.get(u.id), friends=mine_alive)]
        group = next((g for g in plan.groups if u.id in g.unit_ids), None) if plan else None
        parts += _group(group, state.reflex_status) if group else ["GROUP none in the current plan"]
        executor = []
        if u.id in ex.last:
            key, sent = ex.last[u.id]
            executor.append(f"LAST ORDER at t={sent:.0f}s: {_sent(key)}")
        if ex.paths.get(u.id):
            executor.append("WAYPOINTS " + _value(ex.paths[u.id]))
        if executor:
            parts.append("\n".join(executor))
        mention = re.compile(rf"#{u.id}\b")
        named = [line.strip() for line in pred if mention.search(line)]
        if named:
            parts.append("PREDICTED\n" + "\n".join("  " + line for line in named))
        rest = u.model_dump(exclude_defaults=True, exclude={"id", "alliance", "name", "x", "y", "heading", "action",
                                                            "soldiers", "max_soldiers", "morale", "fatigue"})
        parts.append("\n".join(["STATE", f"  ({u.x:.0f},{u.y:.0f}) heading {u.heading:.0f}°, {u.action}",
                                f"  {u.soldiers}/{u.max_soldiers} men, morale {u.morale:.0%}, fatigue {u.fatigue:.0%}",
                                *_table(rest)]))
        details[u.id] = "\n\n".join(parts)
    units = [(u.id, f"#{u.id} {u.name}  {u.action}  {u.soldiers}/{u.max_soldiers}") for u in mine]
    return {"header": "\n".join(head), "units": units, "details": details}


def _group(group, reflex_status: list[str]) -> list[str]:
    fields = group.model_dump(exclude_defaults=True, exclude={"name", "unit_ids", "lookahead", "reflexes", "conditions"})
    task = fields.pop("task")
    for key, word in (("target_point", " to "), ("target_unit", " #"), ("target_building", " ")):
        if key in fields:
            task += word + _value(fields.pop(key))
    head = _order(task, fields.pop("run", False), fields.pop("facing_deg", None))
    parts = ["\n".join([f"GROUP '{group.name}': {head}", *_table(fields)])]
    if group.lookahead:
        parts.append("EXPECTS\n" + "\n".join(f"  {a.in_s:>2} s  {a.expect}" for a in group.lookahead))
    prefixes = [f"  '{group.name}' {kind} " for kind in ("reflex", "condition")]
    reflexes = [line[len(p):] for line in reflex_status for p in prefixes if line.startswith(p)]
    if reflexes:
        parts.append("REFLEXES\n" + "\n".join("  " + line for line in reflexes))
    return parts


def _sent(key: tuple) -> str:
    if key[0] == "move":
        _, x, y, run, facing, width = key  # the de-dup key holds the point to the nearest 10 m
        return _order(f"move to about ({x * 10},{y * 10})", run, facing) + (f", {width} men wide" if width else "")
    if key[0] == "attack":
        _, target, run, melee = key
        return _order(f"attack #{target}" + (" hand to hand" if melee else ""), run, None)
    if key[0] == "attack_building":
        _, building, run = key
        return _order(f"attack building {building}", run, None)
    return " ".join(_value(v) for v in key)


def _table(fields: dict) -> list[str]:
    width = max(map(len, fields), default=0)
    return [f"  {k:<{width}}  {_value(v)}" for k, v in fields.items()]


def _order(what: str, run: bool, facing: float | None) -> str:
    return what + (" at a run" if run else "") + ("" if facing is None else f", face {facing:.0f}°")


def _value(v) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{round(v, 2):g}"
    if isinstance(v, (list, tuple)):
        if v and all(isinstance(n, (int, float)) for n in v):
            return "(" + ",".join(f"{n:.0f}" for n in v) + ")"
        return ", ".join(_value(n) for n in v)
    return str(v)


class Overlay:
    def __init__(self) -> None:
        import tkinter  # in the main thread: a Python without Tk fails when the server starts

        self._snap: dict | None = None
        threading.Thread(target=self._run, args=(tkinter,), daemon=True, name="overlay").start()

    def show(self, snap: dict) -> None:
        self._snap = snap

    def hide(self) -> None:
        self._snap = None

    def _run(self, tk) -> None:
        def place(win, width: int, height: int, x: int, y: int) -> None:
            win.overrideredirect(True)  # no title bar: the window keeps its place over the game
            win.attributes("-topmost", True)
            win.attributes("-alpha", 0.85)
            win.configure(bg=LOOK["bg"])
            win.geometry(f"{width}x{height}+{x}+{y}")

        root = tk.Tk()
        place(root, UNITS_WIDTH, UNITS_HEIGHT, 0, (root.winfo_screenheight() - UNITS_HEIGHT) // 2)
        general = tk.Toplevel(root)
        place(general, GENERAL_WIDTH, GENERAL_HEIGHT, (root.winfo_screenwidth() - GENERAL_WIDTH) // 2, 0)
        for win in (root, general):  # shown from the first state of a battle: no game, no windows
            win.withdraw()
        header = tk.Text(general, wrap="word", **LOOK)
        header.pack(fill="both", expand=True, padx=4, pady=4)
        units = tk.Listbox(root, height=0, exportselection=False, activestyle="none", selectbackground="#5a1010",
                           selectforeground="#ffffff", **LOOK)
        detail = tk.Text(root, wrap="word", **LOOK)
        units.pack(fill="x", padx=4, pady=(4, 0))
        tk.Frame(root, height=1, bg="#5a1010").pack(fill="x", padx=4, pady=3)
        detail.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        picked, shown = None, None

        def put(widget, text: str) -> None:
            if widget.get("1.0", "end-1c") == text:  # an unchanged text keeps the reader's selection
                return
            scroll = widget.yview()[0]
            widget.delete("1.0", "end")
            widget.insert("1.0", text)
            widget.yview_moveto(scroll)

        def show_detail() -> None:
            put(detail, shown["details"].get(picked, "Pick one of our units in the list."))

        def pick(_event) -> None:
            nonlocal picked
            sel = units.curselection()
            if sel and shown is not None:
                picked = shown["units"][sel[0]][0]
                show_detail()

        def refresh() -> None:
            nonlocal shown
            snap = self._snap
            if snap is None and shown is not None:
                shown = None
                for win in (root, general):
                    win.withdraw()
            elif snap is not None and snap is not shown:
                if shown is None:
                    for win in (root, general):
                        win.deiconify()
                shown = snap
                put(header, snap["header"])
                scroll = units.yview()[0]
                units.delete(0, "end")
                for i, (uid, label) in enumerate(snap["units"]):
                    units.insert("end", label)
                    if uid == picked:
                        units.selection_set(i)
                units.yview_moveto(scroll)
                show_detail()
            root.after(REFRESH_MS, refresh)

        units.bind("<<ListboxSelect>>", pick)
        refresh()
        root.mainloop()
