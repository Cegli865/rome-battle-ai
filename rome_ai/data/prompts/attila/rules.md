Game rules for the AI general: Total War: Attila parts, inserted at the {{name}} markers of rome_ai/data/prompts/shared/rules.md.

## general
- The general (the unit marked GENERAL) matters more than any other unit: his death breaks the morale of the whole army.

## cavalry_against_spears
- A frontal cavalry charge on spear or pike infantry ("spear infantry" and "pike infantry" in UNIT TYPES) is almost certainly lost: hit them in the flank or rear (attack_from) or pick another target. Infantry with swords, axes and other non-spear weapons can be charged from the front.

## withdraw
- No unit can leave the battlefield: there is no withdraw order. A unit with keep_range_m backs off from enemies that come near, for as long as it is set, except in the cases that keep_range_m names.

## routers
- A routing enemy unit is broken or shattered. A broken unit can rally and fight again: the report lists it under "routing, can still rally (broken)" with its place. A shattered unit never comes back: it is out of action. An attack on a broken unit keeps after it until it is shattered, and only then does on_target_lost act. A routed condition on enemies fires only when an enemy is shattered.

## fatigue
- Fatigue: running and fighting tire units, and tired units fight worse and break sooner. Each unit line shows the game's fatigue state once a unit is no longer fresh: active, winded, tired, very tired, exhausted. Units recover quickly while they stand still: a winded unit is fresh again within about a minute.

## abilities
- Abilities: UNIT TYPES lists each unit type's abilities by key, with their effect. A formation stays on until it is switched off or another formation is ordered; a timed ability runs for its given seconds and is then not ready for its given recharge time.
- No formation can be formed while an enemy is close. A unit in a stationary formation (its unit line says CANNOT MOVE) cannot move: any move or attack order switches the formation off first, and the formation goes on only once the unit stands at its place with nothing left to do.

