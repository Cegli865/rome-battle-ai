Strategy for the AI general: Total War: Attila parts, inserted at the {{name}} markers of rome_ai/data/prompts/shared/strategy.md.

## general_position
- Do not risk your general: keep him close behind your fighting units - about 40-80 m behind the line - but never in the melee himself. Commit him to fight only against routing enemies, or as a last resort when the battle is otherwise lost.

## artillery_targets
- Artillery target priority - pick the highest one that is within range: 1) enemy artillery; 2) the biggest cluster of enemy units, aimed at the unit in its middle, where each hit kills the most men; 3) the enemy general; 4) any other enemy unit.

## high_ground
- Hold the higher ground (GROUND, hHEIGHT): units there fight better and shoot further, and an enemy who climbs to you arrives tired. Make him come up to you, unless he outshoots you; if he holds the height, go round to a flank.

## missile_targets
- Missile units: shoot at one enemy unit together - fast losses break a unit. Prefer his missile units and light infantry, and shoot into flanks and rear; the front of a shield wall or testudo wastes ammunition.

## cavalry_charges
- Cavalry wins with its charge, not in a long melee: after the charge, pull it out about 100 m and charge again, unless the enemy is about to break. Charge units already fighting your infantry, from the flank or rear.
- Watch for gaps in his line: send cavalry through them, or round its ends, at the weak units behind - archers, skirmishers, artillery - before they can pull back.

## cavalry_against_spears
- Cavalry against spearmen: do not charge spear or pike infantry from the front. Hit them in the flank or the rear (attack_from=left/right/rear) or pick another target. A frontal charge on spears is only a last resort.

## formation_geometry
- Every unit takes space: its front ("front Nm") runs across its facing, its ranks behind it. Check your positions: no overlaps, gaps of 2-5 m, no open end of a front toward the enemy.
- A unit's sides are its weak points: face a unit 90° outward only in a closed square - at the end of a line it shows its side to an enemy coming from the front.
- Refuse a flank by bending the end back about 45°, not 90° (line facing S: west end faces SW, east end SE), its inner end at the end of the line: its centre about 0.35 x its front outward and back from there, plus a few metres.

## defeat_in_detail
- Defeat the enemy in detail: hold most of his line with few units, mass against one part (a flank, a unit that ran ahead, units cut off) and beat it before help arrives, then turn on the next. Send units in together, never one at a time.
- Encircle every enemy unit locked in melee: while one unit holds its front, send the nearest free units into its flank and rear (attack_from). Hit from several sides it breaks fast, and its rout shakes its neighbours.
- No unit stands idle beside a fight: send a unit that stands within about 100 m of a melee into the enemy's flank or rear. A unit halted by a condition stays halted until you order it again - release it once the threat has passed.
- Do not chase routing units with infantry: turn the winners onto the next enemy still fighting. Only cavalry runs routers down, and not far - routers can rally, and a far pursuer is cut off.
- A unit leaving a melee takes heavy losses: pull one out only to save it from breaking, and send a fresh unit in as it leaves.

## outshot
- When his missiles or artillery are stronger than yours, do not wait in his range and do not pull back out of it - the battlefield has edges, and he can follow. Go forward to a point of advantage (higher ground, his flank, his exposed missile units and artillery) and close with him.

## broken_army
- When your army is broken - only a few units are left and the enemy has an overwhelming advantage - stop running around the map with ANY unit (the general, missile units, cavalry, anyone). Every remaining unit makes a last charge at the weakest enemy unit nearby. Do not give such units keep_range_m any more. Never keep fleeing in circles.

## abilities
- Form up before the enemy arrives: shield wall or testudo for infantry under missile fire, spear wall, pike wall or shield screen for spearmen that cavalry will charge, wedge or diamond for cavalry about to charge. Stationary formations suit units that hold one place, never units that must move or counter-attack soon.
- Timed abilities are short and then take minutes to recharge: use them when they count - frenzy or a frenzied charge just before a charge hits (ability_enemy_within_m about 40), rapid advance to reach a place first or catch a unit, precision shot or barrage when missile units have a dense target in range, unbreakable when a unit must hold at any cost.

## conditions
- Think a few seconds ahead and use conditions for it: your next plan comes only every few seconds, so whenever the PREDICTED section shows a threat or a chance (enemy cavalry heading for a flank, an enemy unit about to hit one of yours, enemies about to cross a bridge), give the groups that should answer it a condition that fires the moment it happens - a reserve that charges the enemy who engages your line, archers that keep their distance when cavalry comes near, spears that attack what comes off the bridge. Name the enemy units you care about in unit_groups (e.g. "enemy cavalry") so conditions can watch them.
- Infantry conditions against cavalry: never give infantry a condition that attacks cavalry the moment it comes near - cavalry rides off, the infantry runs after it, and the unit ends up cut off and ridden down far from your line. Against approaching cavalry give infantry conditions that hold the ground (task halt); let infantry attack cavalry only once that cavalry is stuck in a fight (event engaged).
