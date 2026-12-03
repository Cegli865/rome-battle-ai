# Rome Battle AI

**English** | [Polski](README.pl.md)

Rome: Total War has always struggled with its battle AI: units idling under the walls, rams left alone at the
gate, generals charging into the front line, armies that never react when you go round their flank. This mod
hands the AI side of a battle to an LLM (Claude by default). The model reads the battle, makes a plan every few
seconds, and the mod carries that plan out through the game's own orders.

> **Unofficial fan project.** Not affiliated with or endorsed by SEGA, Creative Assembly, Feral Interactive or
> Anthropic. *Total War* and *Rome: Total War* are trademarks of SEGA; *Claude* is a trademark of Anthropic.
> No game files are included in this repository.

---

## FAQ: the most common questions from the video comments

From about 380 comment threads under the video, the topics that came up most often (most frequent first):

1. **Other Total War games** (~45 comments): Medieval 2 (also with M2EX), Rome 2 (with DEI), Attila, Shogun 2,
   Napoleon, Empire, Warhammer 3, Three Kingdoms.
   *We will run a poll.*
2. **Cost and local models** (~25): how much a battle costs in tokens / API, who pays, can a free or local model
   be used (Ollama, Qwen, 7-14B on the same GPU).
   *It all depends on the length of the battles. With a $20 Claude subscription and its 5-hour session limit you can
   realistically play about 6-7 battles - that is the real figure, not a cautious one. Long battles and Opus use
   the limit up faster.*
3. **Campaign map and diplomacy** (~18): does the AI also play on the strategic map - economy, alliances, army
   movement.
   *This will be in the poll too.*
4. **General personality and learning** (~15): should traits, command stars and rank (coward, madman, Alexander)
   change the behaviour; should the general learn from mistakes and remember earlier battles ("Nemesis system").
   *Yes. Here I am counting on the community's help in preparing good descriptions for the general's initial
   prompt.*
5. **How it works technically** (~12): what data goes to the model and how often, does the session not bloat,
   how text turns into orders, a mod or a hook into the game files, is it MCP.
   *Everything is described in [Architecture](docs/architecture.md).*
6. **Reaction speed** (~10): can a thinking model keep up in real time, the delays, ideas such as Haiku or "two
   brains" (a fast one for reactions, a slow one for strategy).
   *It all depends on the model (Sonnet needs 2.5 to 6 s per answer). The executor has its own reflexes, and how
   often the AI is asked changes during the battle. Everything is described in [Architecture](docs/architecture.md).*
7. **The original Rome and mods** (~12): does it work on the 2004 Rome (with REX) or only on Remastered, on big
   mods (Europa Barbarorum, Imperium Romanum, Platinum).
   *The original (base) version will go into the poll as well.*
8. **When and how to get it** (~10): where is it (someone looked in the Steam Workshop), how to install it, will it
   be open source, can I contribute.
   *This README explains how to set up the Python server; the hook binary can be downloaded directly from GitHub,
   or you can compile the hook yourself.*
9. **AI vs AI, and AI on the player's side** (~7): two models fighting each other, handing your own army (or part
   of it) to the AI, auto-resolving battles.
   *Not tested, and quite possibly it will not work at the moment. It can certainly be added.*
10. **Sceptics and unclear points** (~10): "an LLM is not AI", "only slightly better than the original", "the
    battles were odd or unbalanced", "which side is the AI?", "is the graphics a mod?", "will it slow my PC
    down?", "do I need internet and an API key?".
    *It depends.*

---

## 1. Playing with the mod

### Before you start: what to expect

This is **work in progress**. It changes from day to day, and plenty of things are still rough:

- **Sieges work, but clumsily.** Assaults on walled towns, siege equipment and street fighting are the least
  polished part.
- **Rivers: early support, still needs work.** The general sees every bridge and ford, which bank is his and
  who reaches each crossing first, and has held a bridge exit well in tests. But he does **not know where the
  river itself runs** (only the crossings), so for example he cannot line his troops up along the bank, and only
  a few river battles have been played.
- **Not yet tested:** battles at **forts**. They may work, they may not.
- **Linux and Windows.** Linux (the native Linux version of the game) is the main, best tested platform. The
  **Windows** version is new: so far it has only been tested with the Windows version of the game running under
  Proton on Linux, not yet on a real Windows PC - reports are very welcome.
- **One exact game version.** See below. On any other version the mod switches itself off and the game runs
  normally with its own AI.
- The AI is only as good as the model behind it, and each plan takes a few seconds. Sometimes it will make odd
  decisions. That is part of the fun, and battle logs of such moments are very welcome (see *Contributing*).
- **Please don't buy API tokens or a Claude Code subscription just for this mod.** At this stage you would
  most likely be disappointed.

### Requirements

| | |
|---|---|
| **Game** | *Total War: ROME REMASTERED* **2.0.5** (Steam public branch, build 8081527): the **native Linux version**, or the **Windows version** (`Total War ROME REMASTERED.exe`, SHA-256 `09ef4354...e70a`). Other versions are not supported: the hook checks the game binary and disables itself if it does not match. |
| **System** | Linux or Windows, Python **3.12+**. Only to build the hook from source: `gcc` and `make` (Linux), MinGW-w64 (the Windows DLL, cross-compiled on Linux) |
| **A model** | one of: a **Claude** subscription with [Claude Code](https://claude.com/claude-code) installed (default, the best tested); an **Anthropic API** key; any **OpenAI-compatible** API (OpenAI, OpenRouter, a local model in Ollama / LM Studio...); **DeepSeek**. Only Claude has been tested in real battles so far; the others are experimental. |

### Install on Linux

**Step 1 - get the mod.** Pick one:

- **Option A - ready zip (easiest).** On this repository's GitHub page open **Releases** and download the latest
  `rome-battle-ai-*.zip`. It already contains the built hook. Unpack it somewhere in your home folder, e.g.
  `~/rome-battle-ai`.
- **Option B - git clone** (if you use git):

  ```bash
  git clone https://github.com/Cegli865/rome-battle-ai.git ~/rome-battle-ai
  ```

  A clone has no built hook: download `librome_ai.so` from **Releases** into `~/rome-battle-ai/hook/rome/linux/`, or compile
  it yourself (needs `gcc` and `make`): `make -C ~/rome-battle-ai/hook/rome/linux`.

**Step 2 - install the Python part** (once). Open a terminal and run:

```bash
cd ~/rome-battle-ai
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**Step 3 - tell Steam to load the mod.** In Steam: **ROME REMASTERED → Properties → General → Launch options**,
paste the full path to `launch.sh` followed by `%command%`, e.g.:

```
/home/YOUR_USER_NAME/rome-battle-ai/launch.sh %command%
```

`launch.sh` loads the mod **only when the AI server is running** (see *Play* below). Without it, the game starts
exactly as usual. No game file is ever modified.

### Install on Windows

The Windows version of the hook is a `dinput8.dll` that the game loads from its own folder.

**Step 1 - get the mod.** Download or clone the repository as above (into e.g. `C:\rome-battle-ai`) and get
`dinput8.dll` from **Releases**, or build it yourself on Linux with MinGW-w64: `make -C hook/rome/windows`.

**Step 2 - install the Python part** (once), in PowerShell or the command prompt:

```powershell
cd C:\rome-battle-ai
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

**Step 3 - put the hook next to the game.** In Steam: **ROME REMASTERED → Manage → Browse local files**, and copy
`dinput8.dll` into that folder, next to `Total War ROME REMASTERED.exe`. No launch options are needed. The hook
takes the AI's army only while the AI server is running; without it the game plays as usual.

**The Windows version under Proton on Linux** works too: in Steam, **Properties → Compatibility**, force a Proton
version; put `dinput8.dll` into the game folder; set the launch options to `WINEDLLOVERRIDES="dinput8=n,b" %command%`
(otherwise Proton uses its own `dinput8`); and run the Linux server as described below. Some Proton versions
load town battles very slowly or not at all - that happens without the mod too; another Proton version helps.

### Play

1. Start the AI server **before** the battle, in a terminal (leave it open while you play). On Windows use
   `.venv\Scripts\python` instead of `.venv/bin/python` in the commands below:

   ```bash
   cd ~/rome-battle-ai
   .venv/bin/python -m rome_ai.server --backend claude-code --effort medium
   ```

   Other models:

   ```bash
   .venv/bin/python -m rome_ai.server --backend claude-code --model claude-opus-5-5   # stronger, slower
   .venv/bin/python -m rome_ai.server --backend claude-code --model claude-haiku-4-5  # NOT recommended: fast but too weak to command, for testing only
   .venv/bin/python -m rome_ai.server --backend claude --model claude-sonnet-5-5      # Anthropic API (ANTHROPIC_API_KEY)
   .venv/bin/python -m rome_ai.server --backend openai --model gpt-5                  # OPENAI_API_KEY
   .venv/bin/python -m rome_ai.server --backend openai --base-url http://localhost:11434/v1 --model qwen3:14b    # Ollama
   ```

   > **Important - using an API directly (`--backend claude` or `--backend openai`) needs an API key.**
   > Set it in the **same terminal, before** starting the server:
   >
   > ```bash
   > export ANTHROPIC_API_KEY=sk-ant-...    # for --backend claude
   > export OPENAI_API_KEY=sk-...           # for --backend openai
   > ```
   >
   > Without the key the model never answers and the computer's army is left to the game's own AI.
   > Not needed for `--backend claude-code` (uses your Claude Code login) or for Ollama.

   For a local model in Ollama, start Ollama with a large context window (the battle report is long), e.g.
   `OLLAMA_CONTEXT_LENGTH=32768 ollama serve`. Small local models give clearly weaker and slower generals.

2. Start the game from Steam. **Sign that everything works:** a few seconds after the game starts (already
   in the main menu) the server console prints

   ```
   INFO hello: rome-remastered v1, game at ...
   ```

   followed by `game data: ...` (the folder the unit types are read from). No `hello` line? The mod is not
   loaded - on Linux check the Steam launch options and that the server was running first, on Windows that
   `dinput8.dll` is next to the game's exe. If the server cannot find the game's data, it says so: set
   `ROME_DATA` to the folder that holds `data/export_descr_unit.txt`.

   Now fight a battle (custom battle or campaign). The **computer's side** is commanded by the model. If the
   server stops or the model stops answering, the army goes back to the game's own AI.

3. Every battle is logged to `logs/battle-*.jsonl`: what the general saw and what it decided. The mod's own log
   (connection, taking control, orders carried out) is usually `~/.local/share/rome-ai/hook.log` on Linux - Steam
   runs the game in a container that cannot write into the mod folder (otherwise it is `hook/rome/linux/hook.log`) - and
   `rome_ai_hook.log` next to `dinput8.dll` on Windows (or `%LOCALAPPDATA%\rome-ai\`).

4. When you are done, stop the server with **Ctrl+C**. The next time you start the game without the server,
   it runs exactly as usual.

**To uninstall:** on Linux remove the text from the Steam launch options, on Windows delete `dinput8.dll` (and
`rome_ai_hook.log`) from the game folder; then delete the `rome-battle-ai` folder (and `~/.local/share/rome-ai`).
Nothing else on your system or in the game was changed.

You can teach the general your own tactics without touching code, in plain English, one point per line:

- [`rome_ai/data/prompts/shared/strategy.md`](rome_ai/data/prompts/shared/strategy.md) - tactical advice (where to keep the general, how to use artillery, what to do
  at a river...). The general weighs it and may depart from it when the situation calls for something else.
  This is the file to edit for your own tactics.
- [`rome_ai/data/prompts/shared/rules.md`](rome_ai/data/prompts/shared/rules.md) - facts about the game and hard rules (the general's death breaks the army's morale,
  a phalanx cannot run, units cannot pass a closed gate...). The general always plans with them.

Both are re-read before every battle. Advice and rules for one game only are in that game's folder, e.g.
[`rome_ai/data/prompts/rome/`](rome_ai/data/prompts/rome/).

---

## 2. How it works

The project is a small **agent harness** around a language model. A hook in the game reads the battle every
0.5 s and sends it to a Python server. The model reads a battle report and answers with a plan every few seconds,
and an executor turns the plan into the game's own orders and reacts on its own twice a second.

The hooks, the server, the predictions, the reflexes and the town graphs for sieges are described in
[Architecture](docs/architecture.md).

---

## 3. Contributing

This is meant to be a **community project**: one person does not have the time to take it much further alone.
There is a lot to improve. The harness still does not work as well as it should - something keeps breaking, and
it is quite possible that the whole harness will need to be rewritten - and the rules and the strategy can
certainly be written better. Step by step it can all be polished.

**Work on it with an AI coding agent** (Claude Code, Codex or whatever you use). The whole project was built
that way: point your agent at the repository and the battle logs and let it do the digging. Nobody is going to
go through the code by hand.

Everyone is welcome:

- **Pull requests** are welcome: fixes, new reflexes, better battle reports, support for more models. Testing
  on a real Windows PC is especially welcome.
- **Ideas and bugs:** open an **issue**. For a strange decision in battle, attach the battle log from `logs/`
  (it records what the general saw and what it decided) and, if you can, the moment in the battle.
- **Better tactics:** improvements to [`rome_ai/data/prompts/shared/strategy.md`](rome_ai/data/prompts/shared/strategy.md) (and fixes to [`rome_ai/data/prompts/shared/rules.md`](rome_ai/data/prompts/shared/rules.md)) are
  contributions too.
- **Please never commit files from the game itself.**

## Related projects

Other projects with a similar idea - an LLM commanding the computer's army in another game - are listed in
[Related projects](docs/related-projects.md).

## License

[MIT](LICENSE)
