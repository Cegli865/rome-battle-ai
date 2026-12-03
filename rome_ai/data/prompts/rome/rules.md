Game rules for the AI general: Rome: Total War Remastered parts, inserted at the {{name}} markers of rome_ai/data/prompts/shared/rules.md.

## general
- The general (the unit marked GENERAL) matters more than any other unit: his death breaks the morale of the whole army. His RALLY ability steadies only the units near him.

## sieges
- Wall towers shoot at every enemy unit within roughly 150 m of them (T.. in the TOWN GRAPH): units standing or marching near the walls, and artillery brought close to them, are shot to pieces.
- In a siege battle the objective is always the town square. The defender defends the square; the attacker tries to take it. If the attacker holds the square, the town falls and the battle is lost, no matter how the rest of the fight goes.
- Siege equipment (rams, ladders, siege towers) is used by the game's own AI: the units carrying it are not under your command (marked COMMANDED BY THE GAME'S AI) until the equipment is used, dropped or destroyed - with ladders or a siege tower, once the men are up on the wall. In siege battles the game's AI also fires your artillery until its ammunition runs out; the artillery advice applies to it only once it is yours.
- Units cannot pass a CLOSED gate (see GATES in each plan): sent through it they only crowd in front of it under tower fire. A gate can be used once it is broken, or opened from the gatehouse (G..w in the TOWN GRAPH) by your units that hold it; rams may of course go to a closed gate to batter it.

## cavalry_against_spears
- A frontal cavalry charge on spear units (spearmen, hoplites, pikemen - "spear" in UNIT TYPES), and above all on a unit in phalanx or schiltrom formation (marked PHALANX), is almost certainly lost. Units with swords, axes and other non-spear weapons can be charged from the front.

## flaming_ammunition
- Artillery flaming ammunition (use_ability on, if the unit has it) kills more men per hit; normal ammunition (use_ability off) is more accurate.

## destroyed_machines
- An artillery unit whose machines are gone (the unit list shows "0 machines - ALL DESTROYED") is harmless: there is no need to kill its crew.

## elephants_and_chariots
- Elephants and chariots can run amok and then trample their own side. Shooting at elephants, especially with flaming arrows or flaming ammunition, can quickly drive them into such a frenzy.

## phalanx
- Phalanx and schiltrom are handled for you: units that have them stand, walk and fight in them. A unit cannot run in them, so while it carries out an order at a run (run=true) its phalanx is off, and it comes back when the unit arrives or starts fighting. An attack at a run is run up to ~40 m from the target and walked the rest, so the phalanx is formed before contact; charge_without_phalanx=true instead charges at a run all the way and fights without the phalanx - only as a deliberate choice.

## fatigue
- Fatigue: running tires units, and tired or exhausted units fight worse and break and flee sooner. The "tired" / "exhausted" marks on your units show it; units recover when they rest.

## hiding
- Units that "hide in forest" / "hide well in forest" / "hide in long grass" / "hide anywhere" (see UNIT TYPES) are invisible to the enemy while they stand still in that terrain (forest on the TERRAIN MAP). A hidden unit that moves or shoots gives itself away.

## withdraw
- task=withdraw takes a unit off the battlefield only if the briefing says WITHDRAWAL IS POSSIBLE. A unit with keep_range_m backs off from every enemy that comes near, for as long as it is set.

## every_unit
- Give every unit a task in every plan. Units left out of the plan stand still and do nothing.

## lookahead
- Hard rule for every plan: a group - also a group of a single unit - that will face something in the next 2, 5 or 10 seconds that needs answering (from the PREDICTED section and your own reading of the battle) gets a look-ahead entry (lookahead) for that moment: what you expect it to face then, and the reflex that answers it the moment it happens. Your next plan comes only every few seconds; the look-ahead is how your army reacts in between.
