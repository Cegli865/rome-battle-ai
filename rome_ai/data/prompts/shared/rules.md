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
{{abilities}}
{{withdraw}}
{{routers}}
{{hiding}}
{{every_unit}}
- Hard rule for the general: whenever any enemy unit is within 200 m of the general, every order you give the general's unit has run=true - no exceptions, even for a short move inside your own formation. A walking general is caught by enemy cavalry.
{{lookahead}}
