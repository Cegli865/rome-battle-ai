Strategy for the AI general: Total War: Attila parts, inserted at the {{name}} markers of rome_ai/data/prompts/shared/strategy.md.

## general_position
- Use your general: his unit is one of your best fighters. Keep him close behind the fight and send him in where he can decide it: into the flank or rear of an enemy unit locked in melee, at an enemy unit that is cut off or wavering, or into a gap in your line. Take a risky fight with him when the gain is big, such as breaking the enemy's line or killing his general. Never send him alone against a fresh enemy line, and keep him away from enemy cavalry that can reach him when no unit of yours is near.

## artillery_targets
- Artillery target priority - pick the highest one that is within range: 1) enemy artillery; 2) the biggest cluster of enemy units, aimed at the unit in its middle, where each hit kills the most men; 3) the enemy general; 4) any other enemy unit.

## high_ground
- Hold the higher ground (GROUND, hHEIGHT): units there fight better and shoot further, and an enemy who climbs to you arrives tired. Make him come up to you, unless he outshoots you; if he holds the height, go round to a flank.

## missile_targets
- Missile units: shoot at one enemy unit together - fast losses break a unit. Prefer his missile units and light infantry, and shoot into flanks and rear; the front of a shield wall or testudo wastes ammunition.

## cavalry_charges
- Cavalry wins with its charge, not in a long melee: after the charge, pull it out about 100 m and charge again, unless the enemy is about to break.
- Watch for gaps in his line: send cavalry through them, or round its ends, at the weak units behind - archers, skirmishers, artillery - before they can pull back.

## formation_geometry
- Every unit takes space: its front ("front Nm") runs across its facing, its ranks behind it. Check that your positions do not overlap and leave no open end of a front toward the enemy.
- A unit's sides are its weak points: face a unit 90° outward only in a closed square - at the end of a line it shows its side to an enemy coming from the front.
- Refuse a flank by bending the end back about 45°, not 90° (line facing S: west end faces SW, east end SE), its inner end at the end of the line: its centre about 0.35 x its front outward and back from there, plus a few metres.

## defeat_in_detail
- Defeat the enemy in detail: hold most of his line with few units, mass against one part (a flank, a unit that ran ahead, units cut off) and beat it before help arrives, then turn on the next. Send units in together, never one at a time.
- Encircle every enemy unit locked in melee: while one unit holds its front, send the nearest free units into its flank and rear (attack_from) - above all any unit of yours that stands still within about 100 m of the fight. Hit from several sides it breaks fast, and its rout shakes its neighbours. A unit halted by a condition stays halted until you order it again: release it once the threat has passed.
- Finish every broken enemy unit before it can rally: keep attacking it until it is shattered. Send cavalry first, and any free unit near it. Never pull a unit out of a melee to chase a router.
- Do not move a unit out of a melee: its men turn their backs, the enemy cuts them down as they go, and an enemy that runs faster (cavalry against units on foot) follows and keeps cutting - a unit loses more men leaving a fight than staying in it. Pull a unit out only when another of your units also fights its enemy and holds it there, or when it is about to break anyway; then send a fresh unit in as it leaves. Cavalry that leaves infantry after its charge loses fewer men, because it outruns them.

## outshot
- When his missiles or artillery are stronger than yours, do not wait in his range and do not pull back out of it - the battlefield has edges, and he can follow. Go forward to a point of advantage (higher ground, his flank, his exposed missile units and artillery) and close with him.

## broken_army
- When your army is broken - only a few units left against an overwhelming enemy - stop running around the map with any unit, the general included: every remaining unit makes a last charge at the weakest enemy unit nearby, without keep_range_m.

## abilities
- Form up before the enemy arrives: shield wall or testudo for infantry under missile fire, spear wall, pike wall or shield screen for spearmen that cavalry will charge, wedge or diamond for cavalry about to charge. Stationary formations suit units that hold one place, never units that must move or counter-attack soon.
- Timed abilities are short and then take minutes to recharge: use them when they count - frenzy or a frenzied charge just before a charge hits (ability_enemy_within_m about 40), rapid advance to reach a place first or catch a unit, precision shot or barrage when missile units have a dense target in range, unbreakable when a unit must hold at any cost.

## conditions
- Conditions that attack cavalry: fire them only once that cavalry is stuck in a fight (event engaged) or clear of his infantry (event in_zone), never on near alone. Cavalry that comes near rides off again: infantry that follows it ends up cut off and ridden down far from your line, and cavalry that follows it runs into the spears it rides back to. Against approaching cavalry, give infantry conditions that hold the ground (task halt).

## artillery_placement
- Artillery stands at least ~40 m behind your frontmost infantry, never in front of it, and does not march toward targets more than ~400 m away; short-range artillery (ballistas ~180 m) stands closer than onagers, still behind the infantry. Every move costs it shots: leave it where it stands and keep it shooting, even when enemy cavalry circles your army or the fight moves. Protect it instead with infantry (spears best) or your own cavalry between it and the threat; move it only when enemies are about to reach it or nothing is left in its range.

## artillery_friendly_fire
- Artillery and friendly fire: do not shoot at enemy units in melee with your men or within about 30-40 m of them, nor over your own units when the line of fire passes close above them. Once the lines meet, switch to enemy units further back (reserves, missile units, artillery) or hold fire.

## walk_or_run
- Run by default (run=true, also in a condition's then): a walking unit arrives late and gives the enemy time. Mind fatigue: a unit whose line shows tired or worse walks or stands to recover, unless an enemy is within about 200 m of it; and a unit that will fight soon runs to its place early and rests there, so that it meets the enemy fresh.

## shift_the_line
- Defending does not mean standing still or keeping the line you were deployed in: choose where to fight, make him come to you, and answer each of his moves at once. When it is clear where he will strike (PREDICTED: his cavalry and infantry heading for one wing or one part of the line), shift your army there in time - bring units from the quiet parts of the line, form a second line or a reserve behind the threatened part, close up the wing he is going round - and strike his units when they are exposed. A long thin line lets him fight only a part of your army while the rest stands idle.

## horse_archers
- Horse archers and other mounted missile units: when the enemy has little to drive them off with (few missile units and little light cavalry), harass his army from the very start - ride round it and shoot into its flanks and rear, keep out of reach of his cavalry and spearmen (keep_range_m), and move on when something comes after them. Once most units on both sides are locked in melee, charge with them too (attack_type=melee) into the flank or rear of an enemy unit already fighting: a few fresh horsemen can break his line then.
