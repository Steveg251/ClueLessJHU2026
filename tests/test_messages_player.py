import json
import unittest

from tests import support  # noqa: F401
import rules
from messages import make_message, parse_message
from player import Player


class MessageTests(unittest.TestCase):
    def test_make_message_format(self):
        raw = make_message("MOVE_REQUEST", destination="Hall")
        self.assertEqual(json.loads(raw), {"type": "MOVE_REQUEST", "data": {"destination": "Hall"}})

    def test_round_trip(self):
        raw = make_message("SUGGESTION", suspect="Mrs. White", weapon="Rope")
        self.assertEqual(parse_message(raw),
                         {"type": "SUGGESTION", "data": {"suspect": "Mrs. White", "weapon": "Rope"}})

    def test_missing_or_null_data_becomes_empty(self):
        self.assertEqual(parse_message('{"type": "END_TURN"}'), {"type": "END_TURN", "data": {}})
        self.assertEqual(parse_message('{"type": "END_TURN", "data": null}')["data"], {})

    def test_invalid_messages_raise(self):
        for raw in ('[1, 2]', '{"data": {}}', '{"type": 5}', '{"type": "X", "data": [1]}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_message(raw)

    def test_bad_json_raises(self):
        with self.assertRaises(json.JSONDecodeError):
            parse_message("not json")


class PlayerTests(unittest.TestCase):
    def test_new_player_defaults(self):
        player = Player(7, "Ann")
        self.assertIsNone(player.character)
        self.assertFalse(player.eliminated)
        self.assertEqual(player.cards, [])

    def test_reset_turn(self):
        player = Player(1, "Ann")
        player.location = "Hallway 1"
        player.has_moved = player.has_suggested = True
        player.reset_turn(rules.HALLWAYS)
        self.assertTrue(player.started_in_hallway)
        self.assertFalse(player.has_moved)
        self.assertFalse(player.has_suggested)

        player.location = "Hall"
        player.reset_turn(rules.HALLWAYS)
        self.assertFalse(player.started_in_hallway)

    def test_reset_turn_keeps_moved_by_suggestion(self):
        player = Player(1, "Ann")
        player.location = "Hall"
        player.moved_by_suggestion = True
        player.reset_turn(rules.HALLWAYS)
        self.assertTrue(player.moved_by_suggestion)

    def test_public_data_hides_cards(self):
        player = Player(1, "Ann")
        player.character = "Mr. Green"
        player.location = "Hall"
        player.cards = ["Rope"]
        self.assertEqual(player.public_data(), {
            "playerId": 1, "name": "Ann", "character": "Mr. Green",
            "location": "Hall", "eliminated": False, "connected": True,
        })


if __name__ == "__main__":
    unittest.main()
