Strategy for the AI general: Total War: Attila parts, inserted at the {{name}} markers of rome_ai/data/prompts/shared/strategy.md.

## general_position
- Do not risk your general: keep him close behind your fighting units - about 40-80 m behind the line - but never in the melee himself. Commit him to fight only against routing enemies, or as a last resort when the battle is otherwise lost.

## artillery_targets
- Artillery target priority - pick the highest one that is within range: 1) enemy artillery; 2) big clusters of enemy units; 3) the enemy general; 4) any other enemy unit. Do not move your artillery in front of your infantry line to reach a target.

## cavalry_against_spears
- Cavalry against spearmen: do not charge spear or pike infantry from the front. Hit them in the flank or the rear (attack_from=left/right/rear) or pick another target. A frontal charge on spears is only a last resort.

## formation_geometry
- Every unit takes up space: its front ("front Nm" on its line) runs across the way it faces, and its ranks stand behind that front. Before you give positions, draw each unit's front on the map as a segment and check it: neighbours do not overlap, the gaps between them stay 2-5 m, and no end of a front is left open toward where the enemy can come from.
- A unit's sides are its weak points. Turn a unit 90° away from the line (facing straight outward) only in a closed square, where the units at the corners cover each other's sides: at the end of a line that faces the enemy, a unit facing outward shows its side to an enemy who comes from the front and round the end.
- Refuse a flank by bending it back about 45°, not 90°: with the line facing S (180°), the west end unit faces SW (225°) and the east end unit faces SE (135°). The inner end of its front touches the outer end of the line's front, so the bend leaves no gap: its centre stands about 0.35 x its own front outward and 0.35 x its own front back from that end of the line, and a few metres further out so that the ranks of the two units do not overlap.

## broken_army
- When your army is broken - only a few units are left and the enemy has an overwhelming advantage - stop running around the map with ANY unit (the general, missile units, cavalry, anyone). Every remaining unit makes a last charge at the weakest enemy unit nearby. Do not give such units keep_range_m any more. Never keep fleeing in circles.

## abilities
- Form up before the enemy arrives: shield wall or testudo for infantry under missile fire, spear wall, pike wall or shield screen for spearmen that cavalry will charge, wedge or diamond for cavalry about to charge. Stationary formations suit units that hold one place, never units that must move or counter-attack soon.
- Timed abilities are short and then take minutes to recharge: use them when they count - frenzy or a frenzied charge just before a charge hits (ability_enemy_within_m about 40), rapid advance to reach a place first or catch a unit, precision shot or barrage when missile units have a dense target in range, unbreakable when a unit must hold at any cost.

## conditions
- Think a few seconds ahead and use conditions for it: your next plan comes only every few seconds, so whenever the PREDICTED section shows a threat or a chance (enemy cavalry heading for a flank, an enemy unit about to hit one of yours, enemies about to cross a bridge), give the groups that should answer it a condition that fires the moment it happens - a reserve that charges the enemy who engages your line, archers that keep their distance when cavalry comes near, spears that attack what comes off the bridge. Name the enemy units you care about in unit_groups (e.g. "enemy cavalry") so conditions can watch them.
- Infantry conditions against cavalry: never give infantry a condition that attacks cavalry the moment it comes near - cavalry rides off, the infantry runs after it, and the unit ends up cut off and ridden down far from your line. Against approaching cavalry give infantry conditions that hold the ground (task halt); let infantry attack cavalry only once that cavalry is stuck in a fight (event engaged).
