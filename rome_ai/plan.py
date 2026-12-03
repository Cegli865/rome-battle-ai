"""The general's battle plan: what every group of units does until the next plan.

The general (LLM) takes every decision, including the geometry of formations and the
routes; the executor only turns these parameters into per-unit game orders.
"""

from __future__ import annotations

import logging
from typing import Literal

import copy

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, create_model, field_validator, model_validator

log = logging.getLogger(__name__)


def _require_attack_type(schema: dict) -> None:
    """attack_type is required in Rome's schema (null when not an attack), so the general always decides it; when
    parsing, a missing one only falls back (see _attack_type_given)."""
    schema.setdefault("required", []).append("attack_type")

Task = Literal[
    "move",  # go to target_point (via waypoints / a path of town graph nodes) and stand there in the given shape
    "attack",  # every unit of the group attacks target_unit
    "attack_building",  # every unit attacks target_building (gate, wall section, tower)
    "halt",  # stop where they are
    "withdraw",  # leave the battlefield (the game's own withdraw order: the unit walks off the map and is safe)
]


class Target(BaseModel):
    """Which units a reflex watches: the reflex's own group, any unit of that side, listed units, or named groups."""

    kind: Literal["self", "any", "units", "groups"] = Field(
        default="any", description="self = the units of this group (ally_target only); any = every unit of that "
                                   "side; units = the ids in units; groups = every unit of the named groups (from "
                                   "unit_groups, or names of groups of this plan)")
    units: list[int] | None = None
    groups: list[str] | None = None


ReflexEvent = Literal[
    "near",  # an enemy of enemy_target comes within within_m of an ally of ally_target (at_least enemies)
    "engaged",  # an ally of ally_target fights an enemy of enemy_target hand to hand
    "routed",  # side=ally: an ally of ally_target routs or dies; side=enemy: an enemy of enemy_target does
    "in_zone",  # at_least enemies of enemy_target are in zone
    "morale_below",  # an ally of ally_target has morale below value (0..1)
    "arrived",  # this group has reached the place of its task
    "after",  # seconds have passed since this plan
    "out_of_ammo",  # an ally of ally_target has run out of missiles
    "predicted_contact",  # an enemy of enemy_target is predicted to reach an ally of ally_target within seconds
]

ReflexOrderType = Literal[
    "attack",  # attack the enemy that set the event off (or the nearest of enemy_target)
    "move",  # go to target_point
    "fall_back",  # back away distance_m from the enemy that set the event off
    "hold",  # stop where they are
    "withdraw",  # leave the battlefield
    "ability",  # switch the special ability on (on=true) or off
    "rally",  # the general's RALLY on / off
    "formation",  # adopt formation
]


class Event(BaseModel):
    type: ReflexEvent
    within_m: float | None = Field(default=None, description="near")
    at_least: int | None = Field(default=None, description="near / in_zone: how many enemies (default 1)")
    zone: str | None = Field(default=None, description="in_zone: a river crossing 'C1' (on it or at its exit on "
                                                       "your bank), the town square 'P', a town graph node id, or "
                                                       "a circle 'x,y,r' in metres")
    side: Literal["ally", "enemy"] | None = Field(default=None, description="routed: whose unit")
    value: float | None = Field(default=None, description="morale_below: 0..1")
    seconds: float | None = Field(default=None, description="after / predicted_contact")


class ReflexOrder(BaseModel):
    model_config = ConfigDict(json_schema_extra=_require_attack_type)

    type: ReflexOrderType
    target_point: list[float] | None = Field(default=None, description="move: [x, y]")
    facing_deg: float | None = Field(default=None, description="move: front direction on arrival")
    distance_m: float | None = Field(default=None, description="fall_back (default 60)")
    attack_from: Literal["front", "left", "right", "rear"] | None = None
    run: bool = True
    attack_type: Literal["shoot", "melee"] | None = Field(default=None, description="attack (required): shoot = shoot at the target from a distance (missile units); melee = charge it and "
                                  "fight hand to hand (any unit - also archers, horse archers, elephants with archers on "
                                  "board). Independent of fire_at_will")
    charge_without_phalanx: bool = Field(default=False, description="attack, phalanx / schiltrom units: charge at a run all the way and fight without the phalanx (a deliberate choice; by default they walk the last metres and fight in it)")
    on: bool | None = Field(default=None, description="ability / rally")
    ability: str | None = Field(default=None, description="ability: the key of the ability (from UNIT TYPES)")
    formation: Literal["square", "horde", "wedge", "shield_wall"] | None = None

    @model_validator(mode="after")
    def _attack_type_given(self):
        if self.type == "attack" and self.attack_type is None:  # required, but a missing one must not lose the plan
            log.warning("reflex attack without attack_type: shooting if it can, else hand to hand")
            self.attack_type = "shoot"
        return self


class Reflex(BaseModel):
    """When the event happens, the group drops its task and carries out the order instead (until the next plan).
    Checked twice a second by the executor, without asking you; each reflex fires once."""

    ally_target: Target = Field(default_factory=lambda: Target(kind="self"))
    enemy_target: Target = Field(default_factory=Target)
    event: Event
    order: ReflexOrder


class Condition(BaseModel):
    """When the event happens, the group switches to the order in then and keeps it until you change the group's
    order. A condition stays armed over later plans until it fires; each fires once."""

    event: ReflexEvent
    within_m: float | None = Field(default=None, description="near: how close")
    at_least: int | None = Field(default=None, description="near / in_zone: how many enemies (default 1)")
    zone: str | None = Field(default=None, description="in_zone: a circle 'x,y,r' in metres")
    side: Literal["ally", "enemy"] | None = Field(default=None, description="routed: whose unit")
    value: float | None = Field(default=None, description="morale_below: 0..1")
    seconds: float | None = Field(default=None, description="after / predicted_contact")
    watch: list[str] | None = Field(default=None, description="Names of your groups or unit_groups whose units are "
                                                              "watched; omitted = this group")
    enemies: list[str] | None = Field(default=None, description="Names of unit_groups of the enemy units watched; "
                                                                "omitted = any enemy")
    then: ConditionOrder = Field(description="The order the group switches to: the fields of a group's order. An "
                                             "attack without target_unit goes for the enemy that set the event off")

    def parts(self) -> tuple[Target, Target, Event]:
        """The watched units of each side and the event, in the form of a reflex's."""
        ally = Target(kind="groups", groups=self.watch) if self.watch else Target(kind="self")
        enemy = Target(kind="groups", groups=self.enemies) if self.enemies else Target(kind="any")
        event = Event(type=self.event, within_m=self.within_m, at_least=self.at_least, zone=self.zone,
                      side=self.side, value=self.value, seconds=self.seconds)
        return ally, enemy, event


class Lookahead(BaseModel):
    """One step of a group's look ahead: what you expect by then, and the reflex that answers it (or none)."""

    in_s: Literal[2, 5, 10] = Field(description="seconds from now: one entry each for 2, 5 and 10")
    expect: str = Field(description="what you expect this group to face or do by then, in a few words "
                                    "(e.g. 'enemy cavalry #10007 reaches our right flank', 'nothing new')")
    reflex: Reflex | None = Field(default=None, description="the conditional order that answers it the moment it "
                                                            "happens; null when nothing needs answering")
    condition: Condition | None = Field(default=None, description="the condition that answers it the moment it "
                                                                  "happens; null when nothing needs answering")


class UnitGroup(BaseModel):
    name: str
    units: list[int] = Field(description="unit ids, yours or the enemy's; a unit can be in several groups")


class Place(BaseModel):
    """A place that follows units as they move: the executor works out the point from their current positions."""

    of: str = Field(description="Name of one of your groups, or of a unit set of either side")
    side: Literal["behind", "front", "left", "right", "toward"] = Field(
        description="behind / front = from its centre, as its units face; left / right = beyond that end of it; "
                    "toward = from its centre toward the centre of the set named in toward")
    distance_m: float = Field(description="How far from it, in metres")
    toward: str | None = Field(default=None, description="side=toward: the name of the other group or unit set")


class GroupOrder(BaseModel):
    model_config = ConfigDict(json_schema_extra=_require_attack_type)

    name: str = Field(description="Short label, e.g. 'left cavalry'")
    unit_ids: list[int] = Field(description="Units of the group. shape=line: west to east if the front faces "
                                            "north or south, north to south if it faces east or west (map "
                                            "directions, not the troops' left/right); shape=column: front to back")
    task: Task
    target_point: list[float] | None = Field(default=None, description="move: [x, y] in metres - centre of the line "
                                                                       "or head of the column; omitted with a path = "
                                                                       "its last node")
    shape: Literal["line", "column", "none"] = Field(
        default="none",
        description="move: line = side by side across the facing direction; column = one behind the other along the "
                    "way in; none = every unit goes to target_point itself",
    )
    spacing_m: float = Field(default=5.0, description="move: line = the GAP between the edges of neighbouring units' "
                                                      "fronts, NOT centre to centre (2-5 = a closed line, more leaves "
                                                      "holes); column = distance between unit centres. Metres")
    positions: list[list[float]] | None = Field(
        default=None, description="move: free formation - one [x, y] or [x, y, facing_deg] per unit, in the order of "
                                  "unit_ids: each unit goes to its own point (and turns its front that way). Any "
                                  "shape: a square facing all four sides, two lines, a wedge, a reserve behind the "
                                  "centre, a screen of skirmishers. Replaces shape/spacing_m/target_point; a "
                                  "point without facing uses facing_deg")
    facing_deg: float | None = Field(default=None, description="move: direction the front faces on arrival, degrees, "
                                                               "0 = north (+y), 90 = east; omitted = direction of march")
    ranks: int | None = Field(default=None, description="move: depth of each unit's formation in ranks (frontage = "
                                                        "men / ranks); omitted = the game's default")
    waypoints: list[list[float]] | None = Field(default=None, description="move: [[x, y], ...] points to pass on the "
                                                                          "way, in order, before target_point")
    path: list[str] | None = Field(default=None, description="move, in a town: node ids of the TOWN GRAPH to walk "
                                                             "through in order, e.g. ['G4', '85', '79', 'P'] or "
                                                             "['W27', 'T5w', '51', 'P']; used instead of waypoints")
    target_unit: int | None = Field(default=None, description="attack: enemy unit id")
    target_set: str | None = Field(
        default=None, description="attack, instead of target_unit: the name of a unit set (or group) of enemy units; "
                                  "each unit attacks the nearest of them, and the next nearest when that one is gone")
    place: Place | None = Field(
        default=None, description="move, instead of target_point: a place relative to units that move; the group "
                                  "follows it as they move (e.g. a reserve 80 m behind the centre)")
    attack_from: Literal["front", "left", "right", "rear"] = Field(
        default="front", description="attack: side of the target to hit (its own left/right/rear, from the way it "
                                     "faces); for left/right/rear the units first go round to that side, then charge")
    on_target_lost: Literal["nearest", "halt"] = Field(
        default="nearest", description="attack: when the target dies or routs, each unit attacks the nearest "
                                       "fighting enemy (nearest) or stops (halt)")
    engage_within_m: float | None = Field(
        default=None, description="move/halt: reflex - a unit attacks any enemy that comes closer than this to "
                                  "its place, and goes back to its place when no enemy is that close; omitted = "
                                  "never leaves its place on its own")
    keep_range_m: float | None = Field(
        default=None, description="Reflex for any unit (any task except a melee attack, where it is ignored) - our "
                                  "own, not the game's skirmish mode: when an "
                                  "enemy comes closer than this, the unit runs back to keep this distance, then "
                                  "carries on with its task. Useful for missile units, and for the general to keep "
                                  "away from charging cavalry")
    target_building: int | str | None = Field(default=None, description="attack_building: town graph node of a gate, "
                                                                         "tower or wall section (e.g. 'G1', 'T5w', "
                                                                         "'W27')")
    run: bool = False
    formation: Literal["square", "horde", "wedge", "shield_wall"] | None = Field(
        default=None, description="Game formation to adopt; only works if the unit type supports it (phalanx and "
                                  "schiltrom are not set here: the executor handles them)"
    )
    charge_without_phalanx: bool = Field(default=False, description="attack, phalanx / schiltrom units: charge at a run all the way and fight without the phalanx (a deliberate choice; by default they walk the last metres and fight in it)")
    attack_type: Literal["shoot", "melee"] | None = Field(default=None, description="attack (required): shoot = shoot at the target from a distance (missile units); melee = charge it and "
                                  "fight hand to hand (any unit - also archers, horse archers, elephants with archers on "
                                  "board). Independent of fire_at_will")
    fire_at_will: bool | None = Field(default=None, description="Missile units (also archers on elephants, horse "
                                                                "archers): shoot by themselves at enemies in range "
                                                                "(true) or only at an ordered target (false) - also "
                                                                "while the unit charges with attack_type=melee")
    skirmish: bool | None = Field(default=None, description="Missile units: skirmish mode (the game keeps them out of melee)")
    use_ability: bool | None = Field(
        default=None, description="true: units of the group switch on / use their special ability (warcry, druid "
                                  "chant, screeching women, cantabrian circle, flaming ammunition) as soon as it is "
                                  "ready; false: switch a toggled ability (e.g. flaming ammunition) off")
    ability: str | None = Field(default=None, description="With use_ability: the key of the ability (from UNIT "
                                                          "TYPES); units of the group without it ignore it")
    ability_enemy_within_m: float | None = Field(
        default=None, description="With use_ability=true: use it only once the nearest enemy is closer than this "
                                  "(e.g. 40 for a warcry just before the charge); omitted = as soon as it is ready")
    rally: bool | None = Field(
        default=None, description="General's unit only: switch its RALLY ability on (true) or off (false) - it "
                                  "steadies the morale of nearby units")
    drop_equipment: bool = Field(
        default=False, description="Units of the group carrying a ram, ladders or a siege tower leave it on the "
                                   "spot (they move and fight faster without it, but can no longer use it)")
    last_resort: bool = Field(
        default=False, description="Marks a group that breaks a GAME RULE because the battle is otherwise lost."
    )
    lookahead: list[Lookahead] = Field(
        description="REQUIRED for every group: exactly three entries, for 2, 5 and 10 s ahead - what you expect "
                    "this group to face by then and a reflex to answer it (null if nothing needs answering)",
        json_schema_extra={"maxItems": 3, "minItems": 3})
    reflexes: list[Reflex] | None = Field(
        default=None, description="Conditional orders: if the event happens before your next plan, the group "
                                  "switches to the order at once (e.g. charge the enemy that reaches the bridge "
                                  "exit, fall back when cavalry comes within 80 m)")
    conditions: list[Condition] | None = Field(
        default=None, description="Conditions not tied to a moment of the look-ahead: when the event happens, the "
                                  "group switches to the order in then (e.g. charge the enemy that engages the "
                                  "centre, pull back when cavalry comes within 80 m)")


    @model_validator(mode="before")
    @classmethod
    def _no_moments(cls, data, info: ValidationInfo):
        # Attila's schema lets a group leave its look-ahead out; Rome's schema keeps it required
        if info.context == ATTILA and isinstance(data, dict):
            return {"lookahead": [], **data}
        return data

    @field_validator("lookahead")
    @classmethod
    def _three_moments(cls, v: list[Lookahead], info: ValidationInfo) -> list[Lookahead]:
        """Rome's answer looks ahead 2, 5 and 10 s; Attila's (context ATTILA) gives only the moments it answers."""
        if len(v) != 3 and info.context != ATTILA:
            raise ValueError("the look-ahead needs exactly three entries, for 2, 5 and 10 s")
        return v

    @model_validator(mode="after")
    def _attack_type_given(self):
        if self.task == "attack" and self.attack_type is None:  # required, but a missing one must not lose the plan
            log.warning("group %r: attack without attack_type: shooting if it can, else hand to hand", self.name)
            self.attack_type = "shoot"
        return self

# A condition's order: what a group's order can say about the task, without the group itself. Not GroupOrder: structured
# outputs take no recursive schema.
CONDITION_ORDER_FIELDS = ("task", "target_point", "shape", "spacing_m", "positions", "facing_deg", "ranks", "waypoints",
                          "target_unit", "attack_from", "on_target_lost", "engage_within_m", "keep_range_m", "run",
                          "attack_type", "fire_at_will", "use_ability", "ability", "ability_enemy_within_m",
                          "target_set", "place")
ConditionOrder = create_model(
    "ConditionOrder", __config__=ConfigDict(json_schema_extra=_require_attack_type),
    **{n: (f.annotation, copy.copy(f)) for n, f in GroupOrder.model_fields.items() if n in CONDITION_ORDER_FIELDS})
Condition.model_rebuild()
Lookahead.model_rebuild()
GroupOrder.model_rebuild()


class RouteRequest(BaseModel):
    from_node: str = Field(description="TOWN GRAPH node to start from: a gate G.., a breach W.. or any street node")
    to_node: str | None = Field(default=None, description="node to reach; omitted = the town square P")
    avoid: list[str] = Field(default_factory=list, description="nodes the route must not pass through, e.g. where "
                                                               "an enemy phalanx blocks the street")


class Plan(BaseModel):
    intent: str = Field(description="One or two sentences: the overall idea of the plan")
    note: str = Field(description="A short note (1-2 sentences) to yourself for your next plans - your memory of "
                                  "this battle: what you are trying over the next minute, what the enemy keeps "
                                  "doing, what worked or failed (e.g. 'his cavalry went round our west end twice - "
                                  "keep the reserve there'; 'chasing over the bridge cost us 2 units - stay on our "
                                  "bank'). Your last notes are shown in every report")
    groups: list[GroupOrder]
    unit_groups: list[UnitGroup] | None = Field(
        default=None, description="Optional named sets of units of either side, for reflex targets (e.g. 'enemy "
                                  "cavalry', 'right flank'); a unit can be in several. Redefine them in every plan")
    route_requests: list[RouteRequest] | None = Field(
        default=None, description="Town battles only, optional: ask for more routes (e.g. around a blocked street); "
                                  "they are shown as REQUESTED ROUTES in the next message")
    remove_groups: list[str] | None = Field(
        default=None, description="Names of groups in force to drop; their units are left without an order")


def apply_patch(book: Plan | None, patch: Plan, keep: set[str] = frozenset()) -> Plan:
    """The orders in force after an answer that holds only the groups it changes (the new bridge): a group named in the
    patch replaces the group of that name, a unit put in another group leaves its old one, and the rest stand.
    Named unit sets are kept until redefined. Groups in keep stand as they are, with their units: a reflex of theirs
    fired after the report the answer was written from."""
    if book is None:
        return patch.model_copy(update={"remove_groups": None})
    held = {i for g in book.groups if g.name in keep for i in g.unit_ids}
    new = {g.name: _without(g, held) for g in patch.groups if g.name not in keep and set(g.unit_ids) - held}
    moved = {i for g in new.values() for i in g.unit_ids}
    dropped = set(patch.remove_groups or []) - keep
    groups = []
    for g in book.groups:
        if g.name in new:
            groups.append(new.pop(g.name))
        elif g.name not in dropped and not set(g.unit_ids) <= moved:
            groups.append(_without(g, moved))
    sets = {s.name: s for s in book.unit_groups or []} | {s.name: s for s in patch.unit_groups or []}
    return Plan(intent=patch.intent, note=patch.note, groups=groups + list(new.values()),
                unit_groups=list(sets.values()) or None)


def _without(g: GroupOrder, ids: set[int]) -> GroupOrder:
    if not ids & set(g.unit_ids):
        return g
    keep = [k for k, i in enumerate(g.unit_ids) if i not in ids]
    update: dict = {"unit_ids": [g.unit_ids[k] for k in keep]}
    if g.positions is not None:  # one per unit, in the order of unit_ids
        update["positions"] = [g.positions[k] for k in keep if k < len(g.positions)]
    return g.model_copy(update=update)


ATTILA = {"game": "attila"}  # validation context of an Attila answer: its groups may look ahead to fewer moments

# Plan options that only the Rome hooks carry out: the Attila schema leaves them out. Attila battles have no
# withdraw, as the game's own AI never withdraws.
ROME_ONLY_FIELDS = {
    "Plan": ["route_requests"],
    "GroupOrder": ["path", "target_building", "formation", "charge_without_phalanx", "skirmish", "rally",
                   "drop_equipment", "reflexes"],
    "Lookahead": ["reflex"],
}
ROME_ONLY_VALUES = {("GroupOrder", "task"): ["attack_building", "withdraw"],
                    ("ConditionOrder", "task"): ["attack_building", "withdraw"]}
ROME_ONLY_MODELS = ["RouteRequest", "Reflex", "ReflexOrder", "Target", "Event"]
# Attila names each ability by its key, as a unit can have several, answers with changes only (apply_patch), gives
# its conditional orders as conditions, and can name targets and places by the units they follow.
ATTILA_ONLY_FIELDS = {"Plan": ["remove_groups"],
                      "GroupOrder": ["ability", "conditions", "target_set", "place"], "ReflexOrder": ["ability"],
                      "Lookahead": ["condition"]}
ATTILA_ONLY_MODELS = ["Condition", "ConditionOrder", "Place"]
ATTILA_DESCRIPTIONS = {
    ("Plan", "note"): "A short note (1-3 sentences) to yourself - your whole memory of this battle, as the next report "
                      "shows only this note: what you are trying over the next minute, what the enemy keeps doing, "
                      "what worked or failed (e.g. 'his cavalry went round our west end twice - keep the reserve "
                      "there'). Carry forward what still matters from your last note",
    ("Plan", "groups"): "Only the groups whose orders you change or add. A group with the name of a group in force "
                        "replaces it; a unit you put in a group leaves its old group. Groups you leave out keep their "
                        "orders, conditions and progress",
    ("Plan", "unit_groups"): "Optional named sets of units of either side, for the watch and enemies of conditions "
                             "(e.g. 'enemy cavalry', 'right flank'); a unit can be in several. Kept until you give a "
                             "set of the same name",
    ("GroupOrder", "facing_deg"): "move: direction the front faces on arrival, degrees, 0 = north (+y), 90 = east; "
                                  "omitted = toward the enemy units nearest to the place",
    ("GroupOrder", "use_ability"): "true: units of the group switch on the ability named in ability, as soon as it is "
                                   "ready; false: switch a formation off (timed abilities run out by themselves)",
    ("GroupOrder", "ability_enemy_within_m"): "With use_ability=true: use it only once the nearest enemy is closer "
                                              "than this (e.g. 40 for frenzy just before the charge); omitted = as "
                                              "soon as it is ready",
}
ATTILA_DESCRIPTIONS |= {("ConditionOrder", f): t for (m, f), t in ATTILA_DESCRIPTIONS.items()
                        if m == "GroupOrder" and f in CONDITION_ORDER_FIELDS}
ATTILA_DESCRIPTIONS |= {
    ("GroupOrder", "lookahead"): "Optional: up to three entries, for 2, 5 or 10 s ahead, only for a moment you answer "
                                 "with a condition - what you expect this group to face then, and the condition",
    ("Lookahead", "expect"): "what you expect this group to face or do by then, in a few words (e.g. 'enemy cavalry "
                             "#10007 reaches our right flank')",
}


def _model_without(model: type[BaseModel], drop: set[str], **types) -> type[BaseModel]:
    """A copy of model without the fields in drop, under the same name so that the schema names it as before; types
    gives a field another type."""
    return create_model(model.__name__, __config__=model.model_config, __doc__=model.__doc__,
                        **{n: (types.get(n, f.annotation), copy.copy(f)) for n, f in model.model_fields.items()
                           if n not in drop})


# The Anthropic API and OpenAI backends give Rome a model, not plan_schema. This copy leaves out the fields of Attila's
# new bridge, so that Rome is offered what it was offered before them; its answer is then read as a Plan.
ROME_API_PLAN = _model_without(Plan, {"remove_groups"}, groups=list[_model_without(
    GroupOrder, {"conditions", "target_set", "place"}, lookahead=list[_model_without(Lookahead, {"condition"})])])


def _drop_fields(schema: dict, fields: dict[str, list[str]]) -> None:
    for model, names in fields.items():
        d = schema if model == "Plan" else schema["$defs"][model]
        for f in names:
            del d["properties"][f]


def plan_schema(game: str) -> dict:
    """The JSON schema of a plan for the game: the model is offered only the options the game's hook carries out."""
    schema = Plan.model_json_schema()
    if game != "attila":
        _drop_fields(schema, ATTILA_ONLY_FIELDS)
        for name in ATTILA_ONLY_MODELS:
            del schema["$defs"][name]
        return schema
    _drop_fields(schema, ROME_ONLY_FIELDS)
    for (model, field), text in ATTILA_DESCRIPTIONS.items():
        (schema if model == "Plan" else schema["$defs"][model])["properties"][field]["description"] = text
    for (model, field), values in ROME_ONLY_VALUES.items():
        prop = schema["$defs"][model]["properties"][field]
        prop["enum"] = [v for v in prop["enum"] if v not in values]
    for name in ROME_ONLY_MODELS:
        del schema["$defs"][name]
    # Claude Code rejects a whole answer in which a move leaves out attack_type, and the model then writes it all
    # again: a plan took twice as long. The model gives it on its attacks anyway.
    for name in ("GroupOrder", "ConditionOrder"):
        schema["$defs"][name]["required"].remove("attack_type")
    # a look-ahead moment orders nothing without its condition, and the "nothing new" ones cost a quarter of an answer
    schema["$defs"]["GroupOrder"]["required"].remove("lookahead")
    del schema["$defs"]["GroupOrder"]["properties"]["lookahead"]["minItems"]
    return schema
