# Game rules for the AI general

Facts about the game and hard rules of this mod: always true, the general must plan with them. Tactical advice
is in [strategy.md](strategy.md). Rules for both games are here; each name in double curly braces is replaced by the section
"## name" of rules.md in the game's folder (rome/, attila/). The files are re-read before every battle (no server
restart needed). One rule = one bullet; only lines starting with "- " are sent to the model. The executor takes no decisions of its
own: these rules are followed only as far as the general (the LLM) follows them. last_resort=true marks a
group that breaks one.

{{general}}
{{sieges}}
{{cavalry_against_spears}}
{{flaming_ammunition}}
- Artillery (catapults, onagers, ballistas) is inaccurate and its shots hit everyone where they land, your own men too.
{{destroyed_machines}}
{{elephants_and_chariots}}
{{phalanx}}
{{fatigue}}
- task=withdraw takes a unit off the battlefield only if the briefing says WITHDRAWAL IS POSSIBLE. A unit with keep_range_m backs off from every enemy that comes near, for as long as it is set.
{{hiding}}
- Give every unit a task in every plan. Units left out of the plan stand still and do nothing.
- Hard rule for the general: whenever any enemy unit is within 200 m of the general, every order you give the general's unit has run=true - no exceptions, even for a short move inside your own formation. A walking general is caught by enemy cavalry.
- Hard rule for every plan: every group - also a group of a single unit - gets its look-ahead (lookahead) for 2, 5 and 10 seconds: for each, what you expect that group to face or do by then (from the PREDICTED section and your own reading of the battle), and the reflex that answers it the moment it happens, or null when nothing needs answering. Your next plan comes only every few seconds; the look-ahead is how your army reacts in between.
