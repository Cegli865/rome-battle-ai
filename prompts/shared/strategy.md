# Strategy for the AI general

Tactical advice: sound for most situations, but the general may depart from it when the situation clearly
calls for something else. The facts it builds on are in [rules.md](rules.md). Advice for both games is here;
each name in double curly braces is replaced by the section "## name" of strategy.md in the game's folder (rome/, attila/).
Re-read before every battle (no server restart needed); only lines starting with "- " are sent to the model.

{{general_position}}
{{rally}}
- Do not push artillery in front of your own infantry line: keep it at least ~40 m behind the frontmost infantry, and do not march it towards targets more than ~400 m away. Enemy cavalry will destroy exposed artillery. Artillery fires from the rear, covered by infantry.
- Missile units (archers, slingers, skirmishers) must not get caught in melee: when enemy infantry or cavalry come within ~50 m, pull them back ~70 m behind your line. When a missile unit is out of ammunition, withdraw it behind the army (or use it as a reserve).
{{phalanx_in_streets}}
{{artillery_targets}}
{{cavalry_against_spears}}
{{sieges}}
{{druids}}
{{warcry}}
{{flaming_ammunition}}
- Artillery shooting at enemy units: always target the densest cluster of enemy units within range (the target unit in the middle of the biggest group), where each hit kills the most men.
- Artillery and friendly fire: do not shoot at enemy units that are in melee with your own units or standing close to them (roughly within 30-40 m of your men), and do not shoot over your own units when the line of fire passes close above them. Pick targets well clear of your army; once the lines meet, switch the artillery to enemy units further back (reserves, missile units, artillery) or hold fire.
{{destroyed_machines}}
- Keep artillery firing: every move costs it shots (it has to stop and set up again), so do not shift it around because enemy cavalry circles your army or to follow the fight. Leave it where it stands and keep it shooting; protect it with other units instead - put infantry (spears best) or your own cavalry between it and the threat, and move it only when enemies are about to reach it or nothing is left within its range. Short-range artillery (ballistas ~180 m) stands closer than onagers so it reaches the enemy, still behind your infantry.
{{elephants}}
{{phalanx}}
- Walk by default; run only when it is really needed - when time matters (reaching a place before the enemy, plugging a gap, escaping), and for the last stretch of a charge. Let tired units rest when you can. But when a unit is already very close to the enemy (roughly within 200 m of enemy units, or targeted by them), it runs by default (run=true) - whatever it does there: charging, escaping, pulling back or taking a new place. That close, reaction time decides everything: a few seconds lost walking can be the difference between reaching safety or a good position and being caught.
{{tower_range}}
{{chariots}}
{{elephants_charge}}
{{town_attack}}
- When your army is broken - only a few units are left and the enemy has an overwhelming advantage - stop running around the map with ANY unit (the general, missile units, cavalry, anyone). For every remaining unit choose one of two: a last charge at the weakest enemy unit nearby (an honourable end), or leaving the battlefield with task=withdraw - only if withdrawal is possible; if it is not, the last charge is the only choice. Do not give such units keep_range_m any more. Never keep fleeing in circles.
{{hiding}}
{{town_entries}}
- Against an enemy with much more cavalry than you, do not stand in one long line with open ends and nothing behind it - it is easily outflanked. Form a compact block (or a square with fronts to all sides) from the start, or rest a flank on an obstacle (a wall, a wood, a river), and keep a reserve behind the line. The moment you see enemy cavalry going round a flank, react at once (refuse that flank or close into a square) - do not wait until it is behind you.
- Match your infantry to the enemy where you can: put spearmen and phalanx units (marked "spear" in UNIT TYPES) where enemy cavalry will attack - against cavalry they are the best infantry you have - and use swordsmen and units with other weapons against enemy infantry, where spears do worse. When the enemy has both, place each kind accordingly (e.g. spears on the flank the cavalry threatens, swords facing the infantry), as far as the situation allows.
- Horse archers and other mounted missile units: when the enemy has little to drive them off with (few missile units and little light cavalry of his own), use them from the very start of the battle to harass his army - do not keep them waiting behind your line. Best of all, ride round his army and shoot into its flanks and rear, where his men have no shields towards you and cannot answer; keep out of reach of his cavalry and spearmen (use keep_range_m) and move on when something comes after them.
{{river_crossings}}
- One single line of infantry is not always best: it is often worth keeping a second line (or more) behind the first. Units of the second line can step in to replace broken or exhausted units of the first line, plug gaps, and add weight where the fight is hardest - a sector backed by a second line is much stronger than the same front with nothing behind it.
- When you are the attacker, do not wait for the enemy to come to you: time works for the defender. Close in to missile range and soften him up with your archers, skirmishers and artillery, then attack with your infantry - and at the same time send your cavalry into his flank or rear.
- Cavalry must not stand idle behind your line. Once the infantry lines are locked in melee, hit the enemy's flank or rear with your cavalry, or intercept his cavalry before it gets round your own flank.
- Horse archers and other mounted missile units are cavalry too: once most of the units on both sides are locked in melee, stop only shooting and charge with them as well (task=attack with attack_type=melee; attack_type=shoot only makes them shoot) - into the flank or rear of an enemy unit that is already fighting. A charge of a few fresh horsemen at that moment can break the enemy line.
- Think a few seconds ahead and use conditional orders (reflexes) for it: your next plan comes only every few seconds, so whenever the PREDICTED section shows a threat or a chance (enemy cavalry heading for a flank, an enemy unit about to hit one of yours, enemies about to cross a bridge), give the groups that should answer it a reflex that fires the moment it happens - a reserve that charges the enemy who engages your line, archers that fall back when cavalry comes near, spears that attack what comes off the bridge. Name the enemy units you care about in unit_groups (e.g. "enemy cavalry") so reflexes can watch them.
- Infantry reflexes against cavalry: never give infantry a reflex that attacks cavalry the moment it comes near - cavalry rides off, the infantry runs after it, and the unit ends up cut off and ridden down far from your line. Against approaching cavalry give infantry reflexes that hold the ground (hold, phalanx or square, turning to face it); let infantry attack cavalry only once that cavalry is stuck in a fight (event engaged).
- Do not just keep the line you were deployed in. When it is clear where the enemy will strike (PREDICTED, his cavalry and infantry heading for one wing or one part of the line), shift your army there in time: bring units from the quiet parts of the line to back the threatened part, form a second line or a reserve behind it, and close up the wing he is going round. A long thin line lets him fight only a part of your army while the rest stands idle; the units on the far side are useless where they are.
- Do not play for time. In practice the time limit almost never decides a battle - in about 99 of 100 battles the fight is over long before it - so even when you defend, your aim is to win the fight, not to wait. Defending means choosing where to fight and making the enemy come to you, but it does not mean standing still: watch every move he makes (his cavalry going round, his infantry massing on one part of your line) and answer it at once by moving your units, reinforcing the threatened part and striking his units when they are exposed.
