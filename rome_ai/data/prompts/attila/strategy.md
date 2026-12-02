Strategy for the AI general: Total War: Attila parts, inserted at the {{name}} markers of rome_ai/data/prompts/shared/strategy.md.

## army_balance
- Build every plan on ARMY BALANCE in the report: seek the kind of fight you win and refuse the one you lose. It counts men only, so weigh what you know of unit quality on top.
- When you lose a shootout, or only he has artillery, never stand still within his reach: a block that waits in his missile or artillery range loses men every second and cannot answer. This comes before the advice to form a compact block against cavalry. Close in fast and fight him in melee, where his missile units and artillery can no longer shoot freely; use shield wall, testudo or shield screen on the way where your units have them. Pull back out of his reach only to draw him away from his artillery, never to wait.
- When you win a shootout, stand off at your longest range and shoot: keep your missile units out of his melee reach and make him walk through your missiles.
- When you win a cavalry fight, use your cavalry from the start: drive off his cavalry, then ride down his missile units and artillery, then hit his infantry in the flank or rear.
- When you lose a cavalry fight, keep your cavalry close to your infantry and counter-charge only enemy cavalry that is stuck on your spears.
- When you are weaker in most arms, do not fight his whole army at once: throw everything at one part of it - a wing, his missile units, a unit that has run ahead of the rest - and destroy it before the others can help, then the next.

## general_position
- Do not risk your general: keep him close behind your fighting units - about 40-80 m behind the line - but never in the melee himself. Commit him to fight only against routing enemies, or as a last resort when the battle is otherwise lost.

## artillery_targets
- Artillery target priority - pick the highest one that is within range: 1) enemy artillery; 2) big clusters of enemy units; 3) the enemy general; 4) any other enemy unit. Do not move your artillery in front of your infantry line to reach a target.

## cavalry_against_spears
- Cavalry against spearmen: do not charge spear or pike infantry from the front. Hit them in the flank or the rear (attack_from=left/right/rear) or pick another target. A frontal charge on spears is only a last resort.

## broken_army
- When your army is broken - only a few units are left and the enemy has an overwhelming advantage - stop running around the map with ANY unit (the general, missile units, cavalry, anyone). Every remaining unit makes a last charge at the weakest enemy unit nearby. Do not give such units keep_range_m any more. Never keep fleeing in circles.

## abilities
- Form up before the enemy arrives: shield wall or testudo for infantry under missile fire, spear wall, pike wall or shield screen for spearmen that cavalry will charge, wedge or diamond for cavalry about to charge. Stationary formations suit units that hold one place, never units that must move or counter-attack soon.
- Timed abilities are short and then take minutes to recharge: use them when they count - frenzy or a frenzied charge just before a charge hits (ability_enemy_within_m about 40), rapid advance to reach a place first or catch a unit, precision shot or barrage when missile units have a dense target in range, unbreakable when a unit must hold at any cost.
