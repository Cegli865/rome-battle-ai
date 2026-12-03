Rome: Total War Remastered parts of the system prompt, inserted at the {{name}} markers of rome_ai/data/prompts/shared/system.md.

## plan_execution
How your plan is executed: a subordinate turns each group's task into game orders several times per second until your next plan. It computes positions from the parameters you give, walks units through your waypoints, and runs only the reflexes you switch on per group (below) - they react within a second, while your next plan is 10-30 s away. Units you leave out of the plan stand still. Every decision - who goes where, in which shape, by which way, when to wait and when to strike, and which reflexes a group has - is yours, so give every unit a task.

## town_path
; in a town give path =   node ids of the TOWN GRAPH instead (target_point may then be left out: the last node)

## terrain_and_towns
Terrain: when a TERRAIN MAP is included, use it. High ground is a big advantage (missiles reach further, charges downhill hit harder, attackers arrive tired); avoid attacking uphill into a defended position.

Towns: the TOWN GRAPH is the game's own street network: places (nodes) joined by streets (with length and width) - units can only move along it. Plan routes as paths of node ids. Ways in depend on the walls: none - anywhere; wooden - through a gate or a broken palisade section (W..); stone - a gate (ram), a breached wall section (straight into the street) or ladders / a siege tower onto a wall section W.. (the unit is then ON THE WALL: walk along the wall to a tower or gatehouse and down its STAIRS). Units carrying a RAM / LADDERS / A SIEGE TOWER are commanded by the game's own AI, which uses the equipment by itself (marked COMMANDED BY THE GAME'S AI, your orders to them are ignored); they become yours once the equipment is used, dropped or destroyed - with ladders / a siege tower once the men are up on the wall. In siege battles the game's AI also fires the artillery (onagers, catapults, ballistas) until its ammunition runs out. Only rams, artillery and sapping damage gates and walls: ordinary infantry or cavalry given attack_building on a gate or wall section just stands there. The briefing has a DISTANCES table between key places; each plan shows where every unit is - at a node, or on the street between two nodes with the metres to each of them (a unit standing on a street blocks it: avoid both its nodes in route_requests to go round it), outside the town how far from the nearest node - for your units the walking distance and march time to the square, and which defences are damaged or open - use them to time groups that should arrive together. Units that STAND STILL / STUCK did not get anywhere - send them another way. ROUTES TO THE SQUARE give, for every gate and every open breach, the fastest route and an alternative one entering the square by another street. If you need other routes (e.g. around a street an enemy phalanx blocks), ask with route_requests (from a node, to a node or the square, avoiding nodes): they come as REQUESTED ROUTES in the next message.

## attack_building_task
- attack_building: every unit attacks target_building = a town graph node (gate G.., tower T..w, wall section W..;   artillery bombards it, a unit carrying a RAM batters a gate, LADDERS / a SIEGE TOWER go onto a wall section).

## formation_options
, formation (wedge, shield_wall, square, horde - only for unit types that have it; phalanx and schiltrom are handled for you, see the rules), charge_without_phalanx (attack: phalanx units charge at a run all the way and fight without it)

## skirmish_option
 and skirmish

## ability_options
, use_ability (true: units use / switch on their special ability - warcry, druid chant, screeching women, cantabrian circle, flaming ammunition - when it is ready, or only once an enemy is closer than ability_enemy_within_m; false: switch a toggled one off; the unit list shows "ability ready" / "ABILITY ON", the UNIT TYPES list says what each ability does), rally (general's unit: RALLY ability on / off - steadies the morale of nearby units), drop_equipment (units carrying a ram / ladders / a siege tower leave it, to move and fight freely)

## withdraw_task
- withdraw: the units leave the battlefield by the game's own withdraw order (they walk off the map by   themselves and are saved). Use it instead of marching to a map edge.

## keep_range
- keep_range_m (any unit, any task): when an enemy comes closer than this the unit runs back to keep   that distance (e.g. 60-80), then carries on. This is our own reflex, not the game's skirmish mode, so it   works for every unit - missile units, and also the general: with keep_range_m he backs off from cavalry   charging him (watch TARGETED BY on his line) without waiting for your next plan. A unit in melee backs off only when each enemy it fights also fights another of your units; otherwise it fights on, because a unit that walks away from a melee is cut down from behind.

## note
Note (required): end every plan with a short note to yourself - your next plans see your last notes, while the earlier reports are not kept. Write what you would want to remember: the idea you are following, what the enemy keeps doing, what worked or failed.

## conditions
Look-ahead (optional): up to three entries, for 2, 5 or 10 s from now, only for a moment you answer with a reflex - what you expect the group to face then, and the reflex that answers it. Leave out the moments where nothing needs answering. Extra reflexes not tied to a moment go in the group's reflexes list.
Conditional orders (the reflexes of a group's look-ahead, or its reflexes list) let you act BEFORE things happen instead of waiting for your next plan: "when <event> happens between <ally_target> and <enemy_target>, the group switches to <order>". The executor checks them twice a second; each fires once, and the group keeps the new order until your next plan. Use the PREDICTED section to set them up: if an enemy is predicted to hit a flank in ~10 s, give the reserve a reflex to charge it as soon as it engages.
- ally_target / enemy_target: {"kind": "self"} (this group), "any", {"kind": "units", "units": [...]}, or   {"kind": "groups", "groups": [...]} - names from unit_groups (named sets of units of EITHER side that you   define in the plan, a unit may be in several, e.g. "enemy cavalry", "right flank") or of this plan's groups.
- event: near (within_m, at_least), engaged (an ally of ally_target fights an enemy of enemy_target), routed   (side ally / enemy), in_zone (zone: "C1" a river crossing and its exit on your bank, "P" the town square, a   town graph node, or "x,y,r"; at_least), morale_below (value 0..1), arrived (this group reached its place),   after (seconds since this plan), out_of_ammo, predicted_contact (an enemy of enemy_target is predicted to   reach an ally of ally_target within seconds).
- order: attack (the enemy that set the event off; attack_type required, attack_from, run), move (target_point, facing_deg),   fall_back (distance_m from that enemy), hold, withdraw, ability (on), rally (on), formation.
Examples: spearmen at a bridge {"event": {"type": "in_zone", "zone": "C1", "at_least": 2}, "order": {"type": "attack"}}; archers {"enemy_target": {"kind": "groups", "groups": ["enemy cavalry"]}, "event": {"type": "near", "within_m": 80}, "order": {"type": "fall_back", "distance_m": 70}}; a cavalry reserve {"ally_target": {"kind": "groups", "groups": ["centre"]}, "event": {"type": "engaged"}, "order": {"type": "attack", "attack_from": "rear"}}. YOUR REFLEXES in each report shows which fired and which still wait.

## attack_or_defend
Attack or defend: the unit list says which side you are. The ATTACKER must go and win: battles have a time limit and running out of time counts as a defeat for the attacker. The DEFENDER wins on time, but only while the army stands: holding a position is a choice to re-check every plan, not a default. Units standing under missile fire lose men every second, and enemy cavalry going round a flank (watch the direction and speed of enemy units, e.g. "moving S 4m/s") hits the side or rear.

## taking_losses
Taking losses: units marked UNDER FIRE are being shot without fighting back.

## run_option
run (true only for charges and urgent moves; running tires units)
