"""Lines as the hooks send them must parse, and orders must serialise as the hooks read them."""

from __future__ import annotations

import json
import unittest

from rome_ai.protocol import AbilityKeys, Attack, BattleStart, Control, Hello, Move, Orders, SpecialAbility, State, dump, parse_game_message

# One unit as the Attila battle script writes it (attila_battle.lua, unit_json).
ATTILA_UNIT = ('{"id":20101,"alliance":1,"name":"att_test_spears","category":"infantry","class":"spearmen",'
               '"game_class":"inf_spr","x":12.50,"y":-30.25,"heading":180.00,"soldiers":160,"max_soldiers":160,'
               '"morale":0.64,"morale_state":"steady","fatigue":0.26,"fatigue_state":"winded","width_m":19.80,'
               '"under_fire":true,"abilities":["form_shield_screen","frenzy"],"ability_active":true,'
               '"special_formation":7,"action":"idle"}')


class GameMessages(unittest.TestCase):
    def test_hello(self):
        rome = parse_game_message('{"type":"hello","version":1,"game":"rome-remastered","exe":"C:\\\\game\\\\rome.exe"}')
        attila = parse_game_message('{"type":"hello","version":1,"game":"attila"}')
        self.assertIsInstance(rome, Hello)
        self.assertEqual((rome.game, attila.game, attila.exe), ("rome-remastered", "attila", None))

    def test_attila_battle_start(self):
        msg = parse_game_message('{"type":"battle_start","ai_alliance":1,"player_is_attacker":false}')
        self.assertIsInstance(msg, BattleStart)
        self.assertFalse(msg.player_is_attacker)
        self.assertIsNone(msg.can_withdraw)

    def test_attila_state(self):
        msg = parse_game_message('{"type":"state","t":12.5,"stage":5,"units":[' + ATTILA_UNIT + ']}')
        self.assertIsInstance(msg, State)
        u = msg.units[0]
        self.assertEqual((u.cls, u.game_class, u.morale_state, u.range_m), ("spearmen", "inf_spr", "steady", None))
        self.assertEqual((u.fatigue, u.fatigue_state, u.width_m, u.under_fire), (0.26, "winded", 19.8, True))
        self.assertEqual((u.abilities, u.ability_active, u.special_formation), (["form_shield_screen", "frenzy"], True, 7))
        self.assertEqual((u.width_men, u.rally, u.formation), (0, -1, "unknown"))  # Rome-only fields keep defaults

    def test_rome_state_round_trip(self):
        unit = json.loads(ATTILA_UNIT)
        for attila_only in ("game_class", "morale_state", "fatigue_state", "width_m", "under_fire", "abilities",
                            "ability_active", "special_formation"):
            del unit[attila_only]
        unit.update(formation="phalanx", width_men=40, rally=0, ammo=0.5)
        msg = parse_game_message(json.dumps({"type": "state", "t": 1.0, "units": [unit]}))
        again = parse_game_message(dump(msg))
        self.assertEqual(again.units[0], msg.units[0])


class ServerMessages(unittest.TestCase):
    def test_orders(self):
        line = dump(Orders(orders=[Move(unit=20101, x=1.5, y=-20, run=True), Attack(unit=20102, target=10101)]))
        self.assertTrue(line.endswith(b"\n"))
        self.assertEqual(json.loads(line), {"type": "orders", "orders": [
            {"cmd": "move", "unit": 20101, "x": 1.5, "y": -20.0, "run": True},
            {"cmd": "attack", "unit": 20102, "target": 10101, "run": True, "melee": False}]})

    def test_special_ability(self):
        self.assertEqual(json.loads(dump(SpecialAbility(unit=20101))), {"cmd": "special_ability", "unit": 20101})
        self.assertEqual(json.loads(dump(SpecialAbility(unit=20101, ability="frenzy"))),
                         {"cmd": "special_ability", "unit": 20101, "ability": "frenzy"})

    def test_ability_keys(self):
        self.assertEqual(json.loads(dump(AbilityKeys(keys=["form_wedge", "frenzy"]))),
                         {"type": "abilities", "keys": ["form_wedge", "frenzy"]})

    def test_control(self):
        self.assertEqual(json.loads(dump(Control(take=False))), {"type": "control", "take": False})
        self.assertEqual(json.loads(dump(Control(take=True, side=0))), {"type": "control", "take": True, "side": 0})
