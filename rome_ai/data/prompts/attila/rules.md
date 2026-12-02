Game rules for the AI general: Total War: Attila parts, inserted at the {{name}} markers of rome_ai/data/prompts/shared/rules.md.

## general
- The general (the unit marked GENERAL) matters more than any other unit: his death breaks the morale of the whole army.

## cavalry_against_spears
- A frontal cavalry charge on spear or pike infantry ("spear infantry" and "pike infantry" in UNIT TYPES) is almost certainly lost. Infantry with swords, axes and other non-spear weapons can be charged from the front.

## withdraw
- No unit can leave the battlefield: there is no withdraw order. A unit with keep_range_m backs off from every enemy that comes near, for as long as it is set.

## fatigue
- Fatigue: running and fighting tire units, and tired units fight worse and break sooner. Each unit line shows the game's fatigue state once a unit is no longer fresh: active, winded, tired, very tired, exhausted. Units recover quickly while they stand still: a winded unit is fresh again within about a minute.

## abilities
- Abilities: UNIT TYPES lists each unit type's abilities by key, with their effect. Switch one on with use_ability=true and ability=<key>. A formation stays on until it is switched off (use_ability=false) or another formation is ordered; a timed ability runs for its given seconds and is then not ready for its given recharge time. Each unit line shows the ability that is on.
- No formation can be formed while an enemy is close: form up before contact. A unit in a stationary formation (its unit line says CANNOT MOVE) cannot move: any move or attack order switches the formation off first, and the formation goes on only once the unit stands at its place with nothing left to do.

## every_unit
- Leave no unit without an order. A unit in no group stands still and does nothing; the report lists such units.

## lookahead
- Hard rule for every plan: every group - also a group of a single unit - gets its look-ahead (lookahead) for 2, 5 and 10 seconds: for each, what you expect that group to face or do by then (from the PREDICTED section and your own reading of the battle), and the condition that answers it the moment it happens, or null when nothing needs answering. Your next plan comes only every few seconds; the look-ahead is how your army reacts in between.
