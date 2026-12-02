Total War: Attila parts of the system prompt, inserted at the {{name}} markers of rome_ai/data/prompts/shared/system.md. Attila sends no terrain and no town graph.

## plan_execution
How your plan is executed: a subordinate turns each group's task into game orders several times per second. It computes positions from the parameters you give, walks units through your waypoints, and runs only the reflexes you switch on per group (below) - they react within a second, while your next plan comes 4 s later at the soonest, and only when something has changed (at least every 30 s). Your orders stand until you change them: each answer gives only the groups whose orders you change or add - a group with the name of a group in force replaces it - and remove_groups names groups to drop. A group you leave out keeps its order, its reflexes and its progress; a unit you put in another group leaves its old one. Every decision - who goes where, in which shape, by which way, when to wait and when to strike, and which reflexes a group has - is yours, so leave no unit without an order: the report lists units that have none.

## ability_options
, use_ability with ability (true: units of the group switch on the ability with that key - from UNIT TYPES - when it is ready, or only once an enemy is closer than ability_enemy_within_m; false: switch a formation off; the unit list shows the ability that is ON)

## reflex_order_options
, ability (ability key, on)
