# Architecture

[Back to the README](../README.md)

The mod gives the computer's side of a Total War battle to a language model (Claude by default). It supports two games: *Total War: ROME REMASTERED* (the native Linux version and the Windows version) and *Total War: Attila* (Windows). The project is a small **agent harness** around the model: a hook in the game, an observation builder, a plan schema that the model answers with, a planning loop, and an executor that turns plans into game orders.

![Architecture](img/architecture.svg)

The diagrams show Rome. Attila follows the same path, but its hook does the work in the game through a battle script (see [The Attila hook](#the-attila-hook)).

## Design rules

- The hook takes no tactical decisions. It reads the battle and carries out orders. Tactics belong in the Python server.
- The model sets the intent, and the executor reacts locally. A reflex or a conditional order is better than one more model call.
- Without a running server, the game plays as if the mod were not installed. When the model stops answering, the army goes back to the game's own AI.
- No file of the game is changed on disk, and no file of the game is in the repository.
- Rome keeps the behaviour that it had before Attila was added: what the model is told, what it may answer, and how its units act. Bug fixes and performance gains go to both games. See [One server, two games](#one-server-two-games).

## Repository layout

| Path | Content |
|---|---|
| `hook/rome/linux/` | The Rome hook for the native Linux game: `librome_ai.so`, loaded with `LD_PRELOAD` |
| `hook/rome/windows/` | The Rome hook for the Windows game: `dinput8.dll` |
| `hook/attila/windows/` | The Attila hook: `dinput8.dll` (32-bit) and the battle script `attila_battle.lua` |
| [`rome_ai/`](../rome_ai/) | The Python server: the connection, the battle report, the commander and the executor |
| [`rome_ai/data/prompts/`](../rome_ai/data/prompts/) | The system prompt, the game rules and the tactical advice, in `shared/`, `rome/` and `attila/` |
| `rome_ai/data/attila_abilities.json` | The Attila abilities that the general can order |
| `launcher.py`, `launch.cmd`, `launch.sh` | The menu that installs a hook, keeps the server's settings and starts the server. With arguments, `launch.sh` is the Steam launch option of native Linux Rome. |
| `tests/` | The unit tests, and the expected outputs in `tests/expected/` |
| `tools/replay/` | The replay tool for battle logs |
| `docs/` | The shared docs, the diagram sources (`diagrams/`) and the images (`img/`) |

Git ignores the files that the mod writes when it runs: the battle logs in `logs/`, the launcher's settings and API keys in `rome_ai.ini`, and the builds and logs of the hooks.

## The connection

The hook connects to the server on `127.0.0.1:7777` (`ROME_AI_PORT` in the hook, `--port` in the server) and connects again when the connection drops. Each message is one line of JSON. [`rome_ai/protocol.py`](../rome_ai/protocol.py) defines the messages, the unit fields and the orders, in three groups: shared, Rome only and Attila only.

| Direction | Messages |
|---|---|
| Game to server, both games | `hello` (names the game: `rome-remastered` or `attila`), `battle_start`, `state` every 0.5 s, `battle_end`, `log` |
| Game to server, Rome only | The battlefield (`terrain`, `terrain_masks`, `crossings`), the town (`streets`, `walls_raw`, `platforms_raw`, `buildings`, `building_status`), `pause`, `resume`, `retaken`, `raw_state` |
| Server to game | `orders`; `control`, which takes the army from the game's AI or gives it back; for Attila, `abilities`, the ability keys to read for each unit |

Each order is one of the game's own order functions. Both hooks carry out `move`, `attack`, `halt` and `fire_at_will` (`SHARED_ORDERS`). The Rome hooks also carry out formations, skirmish mode, special abilities, the general's rally, withdraw, turn, building attacks and dropping siege equipment. The Attila hook also switches abilities on and off by key (`ATTILA_ORDERS`). The executor sends a game only the orders that its hook carries out.

## The hooks

### The Rome hook (C, `hook/rome/linux/` and `hook/rome/windows/`)

- Linux: loaded into the game process with `LD_PRELOAD` by `launch.sh`, only while the server listens. Windows: the game loads it as `dinput8.dll` from its own folder - a proxy that passes DirectInput on to the system's real DLL. The two builds share the same logic; `hook/rome/windows/` has the Windows addresses and structure layouts (the Windows game is built with another compiler, so many of them differ). A logic change in one build needs the matching change in the other.
- It replaces one pointer in memory: the game's per-tick battle update. From then on the game calls the hook on every tick, on the game's own main thread, and the hook calls the original function first.
- Every 0.5 s it reads the battle from memory (units, positions, men, morale, fatigue, ammunition, formations, abilities, current orders and targets of **both** sides, walls, gates, the town street network, bridges and fords) and sends it to the server.
- It executes the orders it gets back by calling the **game's own order functions** (move, attack, formation, special ability, rally, withdraw...), the same way the game's battle scripts do. Before anything else it checks the game binary and switches itself off on an unknown version.

### The Attila hook

- `attila_hook_win.c` is a `dinput8.dll` proxy: `empire.retail.dll`, which holds Attila's game code, imports `DINPUT8.dll`. At load, the hook checks the link stamp of `empire.retail.dll` and the bytes of every patch site. On any mismatch it logs the mismatch and patches nothing.
- Attila runs battle scripts in Lua 5.1, but custom and campaign battles have no script, so the engine builds no script environment for them. While the server is connected, the hook makes every battle build one, registers its bridge functions in it, and runs `attila_battle.lua` from the hook's folder.
- `attila_battle.lua` does the battle work through Attila's own battle Lua API. It puts each AI unit in a unit controller of its own, sends `state` every 500 ms, and carries out the orders through the controllers. The bridge functions of the C hook read what the Lua API does not give: morale, fatigue, melee contacts, the current order of each unit, the active ability, the battle type and the strength left to each alliance.
- The script commands land battles only: custom, campaign and historical. In sieges, settlements and naval battles it stands aside, and the game's AI commands.
- A historical battle's own script also orders the AI army. The battle script wraps the methods of the unit controllers and AI planners before the battle's libraries load, and from the end of deployment it drops every call that the battle's script makes for the AI side. Calls for the player's side pass, so cutscenes, objectives and victory conditions still work.
- Lua runs only on the game thread. The socket thread only fills and empties two queues of lines.
- The script's timer runs in battle time. A paused game therefore sends no state, and the Attila hook has no `pause` message.

## The server (`rome_ai/`)

| Module | Role |
|---|---|
| `server.py` | Accepts the hook's connection, keeps a `BattleSession` for each battle, runs the planning loop and writes the battle log |
| `protocol.py` | The messages between the hook and the server |
| `describe.py` | The battle report: the text that the model reads |
| `predict.py` | The predictions in the report |
| `general.py` | The commander: the system prompt, the report message, and one class for each model backend |
| `plan.py` | The plan schema (pydantic), the schema for each game (`plan_schema`), and the merge of a partial answer (`apply_patch`) |
| `executor.py` | Turns the plan into unit orders and runs the reflexes |
| `reflexes.py` | The conditional orders: events, and the order that each event switches a group to |
| `prompts.py` | Builds the prompt text from `data/prompts/` for the game of the battle |
| `units_db.py`, `units_rome.py`, `units_attila.py` | The unit types: shared entry points, Rome's data file, Attila's data from the hook and the ability table |
| `terrain.py`, `town_graph.py`, `siege.py` | Rome only: the height map, the town graph, and the walls, gates and towers |
| `geometry.py` | Distances, centres and directions |
| `overlay.py` | The debug windows over the game |
| `mock_game.py` | A toy battle that speaks the protocol of either hook |
| `manual.py` | A console that sends orders to the Rome hook by hand |

### The commander and the executor

![Planning loop](img/planning_loop.svg)

- **The commander** (`general.py`) is the LLM. About every 8 seconds (every 4 seconds once the armies are within 200 m of each other), when the battle has changed, it gets a compact battle report (`describe.py`) and answers with a **plan** in a fixed JSON schema (`plan.py`): groups of units, each with a task (move, attack, halt; in Rome also attack a building and withdraw), a route, a formation (a line, a column, or any shape it likes, e.g. a square facing all sides), and **reflex settings**. The system prompt, the game rules and the tactical advice are in [`rome_ai/data/prompts/`](../rome_ai/data/prompts/) (see [Prompts](#prompts)).
- **The executor** (`executor.py`) runs every 0.5 s without calling the model. It turns the plan into unit orders (formation slots, waypoints, facing) and runs the **reflexes** the commander switched on:
  - `keep_range_m`: back off from enemies that come too close (missile units, the general);
  - `engage_within_m`: attack any enemy that comes near, then return to position;
  - `on_target_lost`: pick the nearest enemy when the target dies or routs;
  - `attack_from`: go round to the target's flank or rear before charging;
  - `attack_type`: every attack is either `shoot` (from a distance) or `melee` (charge and fight hand to hand), chosen by the commander for any unit - archers, horse archers and elephants with archers on board too. Missile units charging hand to hand get their skirmish mode switched off for the charge and back on afterwards; `fire_at_will` is set separately, so e.g. an elephant's archers can keep shooting while it charges;
  - abilities at the right moment (e.g. a warcry only when the enemy is within 40 m);
  - safety guards (artillery never fires over its own siege equipment, attacks on own or absent units are redirected);
  - **conditional orders** the commander sets in the plan: "when *event* happens between *these of my units* and *those enemy units*, switch the group to *order*" - e.g. spearmen charge what comes off the bridge, archers fall back when enemy cavalry comes within 80 m, a reserve hits the rear of whoever engages the centre. The commander can name groups of units of either side for them ("enemy cavalry", "right flank").

### Predictions: acting before things happen

The enemy's current orders are read from the game too (where each unit is going, whom it attacks, at a walk or a run); an enemy unit with no order left (it stopped or got where it was sent) is assumed to keep its course of the last 10 s, the recent seconds counting most. So every report has a **PREDICTED** section: if every unit keeps its order, who reaches whom in the next seconds and into which side (front, flank, rear), who comes into missile range, which enemy units head beside or behind the line, where the moving enemy units will be in 2, 5 and 10 s, who of ours can get to a threatened spot first, who runs out of ammunition or tires, and who is losing men fast or at risk of breaking. In towns the movement follows the streets. The commander uses it to set conditional orders in advance. Fights and morale are not predicted. The server checks every prediction 5 and 10 s later and logs how well it came true (`prediction_check` in the battle log).

### Reflexes save tokens

The model does not micro-manage. It sets the *intent* ("hold this line, attack anything within 50 m, keep the archers 60 m from the enemy") and the executor reacts locally, twice a second, for free. The long briefing is a fixed system prompt, so it comes from the prompt cache on every plan.

The planning loop (`BattleSession._plan_loop` in `server.py`) asks the model again only when something changes:

- Men lost, a unit that starts or ends a melee or a rout, a new unit, an enemy unit that moves 60 m, or a unit of ours that ends its march. A march of our own units asks for no plan, because the general ordered it.
- While any unit is within 200 m of an enemy unit, a plan every 4 s.
- With no change, a plan at least every 30 s.

During deployment, and while every unit of ours routs, the loop asks for no plan, because no order reaches a routing unit. After two failed plans in a row (for example a usage limit or a network error), the server gives the army back to the game's AI, tries again every minute, and takes the army back when the model answers.

### From coordinates to graphs: field battles vs. sieges (Rome)

In a **field battle** the general works with metres: unit positions, distances, directions, a coarse terrain map, and orders like "move to (120, -300), facing south, in a line". When a **river** crosses the field, it gets every bridge and ford as two points, the exit on its own bank and the exit on the enemy's bank, plus a point where a unit can block it, and in every report who will reach each exit first and who is on the crossing now. It does not get the course of the river itself, only that it cannot be crossed anywhere else.

![Bridge and ford](img/river_bridge_ford.png)

*A river battle 80 s in: the AI holds a line just behind the bridge exit on its bank, and the player's infantry comes off the bridge in a column straight onto it, while the player's cavalry has crossed at the ford.*

In a **settlement** that breaks down: units can only move along streets, and walls, gates and towers decide where you can get in. So in sieges the general gets the town as a **graph**, built from the game's own street network: street nodes, the square **P** (the objective), gates **G**, wall sections **W**, towers **T** with stairs, breaches as they open. Routes are paths of node ids. For every gate and every open breach it gets the fastest route to the square and an alternative one that enters the square by another street, and it can ask for more routes (e.g. around a street an enemy phalanx is blocking).

| A palisade town, two breaches open | A Roman city, the AI entering at G3 |
|---|---|
| ![Palisade town](img/town_palisade_breaches.png) | ![Roman city](img/town_roman_city.png) |

![Stone walls](img/town_stone_walls.png)

*Red / blue squares: the AI's and the player's units at that moment. Red line: the fastest route to the square, orange: the alternative.*

Siege equipment (rams, ladders, siege towers) and, in sieges, the artillery are left to the game's own scripts, which know how to use them. The general takes those units over once their job is done.

The Attila hook sends no terrain, town or river data, and it stands aside in sieges, so an Attila general works with coordinates and unit heights only.

## One server, two games

The hook's `hello` names the game. The server keeps it on the session (`BattleSession.game`), copies it into `BattleStart.game` at the battle start, and selects the unit data with `units_db.set_game`. One server serves one game at a time. For each battle, the model gets only the facts, advice and plan options that are true for the game.

| Part | How it is split |
|---|---|
| Protocol | `protocol.py` groups unit fields, messages and orders as shared, Rome only and Attila only. |
| Prompts | Shared files, plus a folder for each game (see [Prompts](#prompts)). |
| Plan schema | `plan.plan_schema(game)` removes `ROME_ONLY_FIELDS` and `ROME_ONLY_VALUES` for Attila, and `ATTILA_ONLY_FIELDS` for Rome. |
| Orders | The executor sends Attila only `ATTILA_ORDERS`. Attila abilities have their own rules (`Executor._attila_ability`): a formation that stops a unit is switched off before a move, and a timed ability is not sent again before it has run out and recharged. |
| Unit data | `units_db.py` calls `units_rome.py` (the game's `export_descr_unit.txt`) or `units_attila.py` (what the hook sends, and the ability table). |

### Attila's bridge to the model

Attila talks to the model through a second path, switched on by `BattleStart.new_bridge` (`NEW_BRIDGE_GAMES` in `protocol.py`). The switch marks behaviour only: what the model is told, what it may answer, and how the units act. Rome keeps its old path until the new one is tested in Rome battles, and `tests/expected/` pins Rome's system prompt, battle report, plan schemas and executor orders byte for byte.

| Part | Attila | Rome |
|---|---|---|
| The model's answer | Only the groups that change, and `remove_groups`. `plan.apply_patch` merges the answer into the orders in force. | The whole plan, every time |
| Conditional orders | Flat conditions (`GroupOrder.conditions`) whose order is a whole group order. A condition stays armed for as long as its group's order stands, over later plans. | Reflexes with one of eight order types, cleared by every plan |
| Targets and places | A named set of enemy units to attack (`target_set`), and a point relative to named units (`place`), worked out again on every tick | A unit id and a point |
| Unit lines | The briefing lists each unit's fixed facts once; far enemy units that move together share one line; each line gives the height of the ground. | Every line carries every fact. |
| Orders and notes in the report | The orders in force, one line for each group, and only the last note, which the model carries forward | The plan's JSON and the last five notes |
| Army balance | The report compares the two armies arm by arm (ranged, artillery, cavalry, melee infantry) and names the outcome. | None |

With `--army player`, the general commands the player's army in Attila, and the game's own AI commands the other army. At the battle start the server makes the player's alliance the general's (`server.command_player_army`), so the rest of the server works unchanged. The Rome hooks command only the AI alliance, so Rome ignores the option.

### Prompts

[`rome_ai/data/prompts/`](../rome_ai/data/prompts/) holds `system.md`, `rules.md` and `strategy.md` in `shared/`, and the same three files in each game's folder. `prompts.load(kind, game)` builds the text for a battle:

- In a shared file, `{game}` becomes the game's name, and `{{name}}` becomes the section `## name` of the same file in the game's folder. A marker whose section the game does not have inserts nothing.
- A game section with no marker in the shared file stops the server with a `ValueError`, so a misspelt name cannot drop text silently.
- Only the bullet lines (`- ` or `* `) of the rules and the strategy reach the model (`general.rule_lines`). Headings and other lines are notes for people.
- The files are read again before every battle. `--prompts DIR` reads another folder with the same layout.

### Model backends

| `--backend` | The general |
|---|---|
| `rule` (default) | A heuristic general that asks no model: for a check that the hook and the server work |
| `claude-code` | The `claude` CLI in headless mode, on the user's Claude subscription. Each plan gets a new `claude` process, and the next process starts in the background, so its start does not delay a plan. |
| `claude` | The Anthropic API with structured outputs (`ANTHROPIC_API_KEY`). The system prompt is marked for the prompt cache, and a call ends after 60 s so that a stalled call cannot keep the fallback to the game's AI from starting. |
| `openai` | Any OpenAI-compatible API: OpenAI, OpenRouter, or a local model in Ollama or LM Studio (`--base-url`) |
| `deepseek` | DeepSeek, through the OpenAI-compatible client (`DEEPSEEK_API_KEY`) |

`claude-code` and `claude` use Claude Sonnet 5.5 when `--model` is not given. `--effort` sets the effort of a Claude model.

## The launcher

`launch.cmd` on Windows, and `launch.sh` without arguments on Linux, open the menu of `launcher.py`. The menu uses only the Python standard library, so it runs before `.venv` exists.

- It creates `.venv`, installs a hook, and starts the server with the saved settings. `launcher.GAMES` has one row for each game: its executable and the hook's files.
- On Windows, installing copies the hook's files next to the game's executable. The menu does not replace or remove a `dinput8.dll` of another mod.
- For native Linux Rome, the menu builds `librome_ai.so` and shows the Steam launch option for `launch.sh`. Nothing goes into the game folder.
- The settings and the API keys are in `rome_ai.ini`. The keys reach the server as environment variables, not as arguments, because other users of the computer can read the arguments of a process but not its environment.

## Tools for development

| Tool | Use |
|---|---|
| Battle log | Each battle writes `logs/battle-*.jsonl`, one JSON event on each line: the battle start, the state every 10 s, each plan with the report sent and the token usage, failed plans, orders, fired reflexes and prediction checks. |
| Overlay | `--overlay` opens two windows over the game: our units with the report line, the group order, the last order and the predictions for the unit picked, and the general's intent, note and thinking. The game must run in a window or borderless. |
| Replay | `python -m tools.replay logs/battle-*.jsonl` builds each logged report again with the current code and compares it with the report that was sent, so a change to the report shows its size on real battles without a model call. Only Attila battles replay: a Rome report also uses terrain and town data that the log does not hold. |
| Mock game | `python -m rome_ai.mock_game --speed 4` (`--game attila` for an Attila army and hook) plays a toy battle against a running server. |
| Manual console | `python -m rome_ai.manual` takes the Rome hook's connection and sends orders typed by hand. |

Run the tests from the repository root:

```bash
python -m unittest discover -s tests -t .
python -m unittest discover -s tools -t .
```

The expected outputs in `tests/expected/` pin the system prompt, the battle report and the plan schema of one made-up battle for each game, Rome's executor orders, and the unit data. After an intended change, run the tests with `UPDATE_EXPECTED=1` and review the diff. A Rome file must never change by accident. `tests/test_mock_battle.py` runs a 30 s mock battle of each game through the real server.
