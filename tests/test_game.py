import unittest

from tests.support import make_player
import rules
from game import Game


def started_game(characters=("Miss Scarlet", "Col. Mustard", "Mrs. White")):
    """A started game with one player per character (ids 1, 2, 3, ...), dealt for real,
    then given fixed hands and case file so tests don't depend on the shuffle."""
    game = Game()
    for i, character in enumerate(characters, start=1):
        game.add_player(make_player(i, f"P{i}", character))
    game.initialize()
    game.case_file = {"suspect": "Prof. Plum", "weapon": "Wrench", "room": "Study"}
    return game


class SetupTests(unittest.TestCase):
    def test_add_player_limit(self):
        game = Game()
        for i in range(rules.MAX_PLAYERS):
            self.assertTrue(game.add_player(make_player(i, "x", None)))
        self.assertFalse(game.add_player(make_player(99, "x", None)))
        self.assertEqual(len(game.players), rules.MAX_PLAYERS)

    def test_get_player_and_current(self):
        game = Game()
        self.assertIsNone(game.get_current_player())
        game.add_player(make_player(1, "A", "Miss Scarlet"))
        self.assertEqual(game.get_player(1).name, "A")
        self.assertIsNone(game.get_player(2))
        self.assertEqual(game.get_current_player().player_id, 1)

    def test_character_taken(self):
        game = Game()
        game.add_player(make_player(1, "A", "Miss Scarlet"))
        self.assertTrue(game.character_taken("Miss Scarlet"))
        self.assertFalse(game.character_taken("Mr. Green"))

    def test_initialize(self):
        game = started_game()
        self.assertTrue(game.started)
        self.assertEqual(game.current_player_index, 0)
        for player in game.players:
            self.assertEqual(player.location, rules.START[player.character])
            self.assertEqual(len(player.cards), 6)
        # unplayed characters keep their starting spots
        self.assertEqual(set(game.unplayed_locations),
                         {"Mr. Green", "Mrs. Peacock", "Prof. Plum"})
        self.assertEqual(game.character_locations(), rules.START)
        # everyone starts in a hallway
        self.assertTrue(game.get_current_player().started_in_hallway)

    def test_public_state(self):
        game = started_game()
        state = game.public_state()
        self.assertTrue(state["started"])
        self.assertEqual(state["currentPlayerId"], 1)
        self.assertEqual(len(state["players"]), 3)
        self.assertNotIn("cards", state["players"][0])
        characters = {c["character"]: c for c in state["characters"]}
        self.assertEqual(characters["Miss Scarlet"]["playerId"], 1)
        self.assertIsNone(characters["Prof. Plum"]["playerId"])
        self.assertEqual(characters["Prof. Plum"]["location"], "Hallway 3")


class MoveTests(unittest.TestCase):
    def setUp(self):
        self.game = started_game()
        self.scarlet = self.game.get_player(1)  # Hallway 2: between Hall and Lounge

    def test_valid_move(self):
        ok, error, old = self.game.move_player(self.scarlet, "Hall")
        self.assertTrue(ok)
        self.assertEqual((error, old), ("", "Hallway 2"))
        self.assertEqual(self.scarlet.location, "Hall")
        self.assertTrue(self.scarlet.has_moved)

    def test_only_one_move_per_turn(self):
        self.game.move_player(self.scarlet, "Hall")
        ok, error, _ = self.game.move_player(self.scarlet, "Hallway 1")
        self.assertFalse(ok)
        self.assertIn("already moved", error)

    def test_missing_or_bad_destination(self):
        self.assertEqual(self.game.move_player(self.scarlet, None)[:2],
                         (False, "Destination required."))
        ok, error, _ = self.game.move_player(self.scarlet, "Study")
        self.assertFalse(ok)
        self.assertIn("not next to", error)

    def test_hallway_blocked_by_other_player(self):
        self.scarlet.location = "Lounge"
        mustard = self.game.get_player(2)  # Hallway 5 is next to the Lounge
        self.assertEqual(mustard.location, "Hallway 5")
        ok, error, _ = self.game.move_player(self.scarlet, "Hallway 5")
        self.assertFalse(ok)
        self.assertIn("occupied", error)

    def test_unplayed_character_does_not_block(self):
        # Prof. Plum (unplayed) waits in Hallway 3, next to the Study
        self.scarlet.location = "Study"
        ok, _, _ = self.game.move_player(self.scarlet, "Hallway 3")
        self.assertTrue(ok)

    def test_occupied_hallways_excludes_self(self):
        self.assertNotIn("Hallway 2", self.game.occupied_hallways(exclude_player=self.scarlet))
        self.assertIn("Hallway 2", self.game.occupied_hallways())

    def test_move_clears_moved_by_suggestion(self):
        self.scarlet.moved_by_suggestion = True
        self.game.move_player(self.scarlet, "Hall")
        self.assertFalse(self.scarlet.moved_by_suggestion)


class SuggestionTests(unittest.TestCase):
    def setUp(self):
        self.game = started_game()
        self.scarlet, self.mustard, self.white = (self.game.get_player(i) for i in (1, 2, 3))
        self.game.move_player(self.scarlet, "Hall")

    def test_suggestion_moves_played_suspect(self):
        ok, error = self.game.make_suggestion(self.scarlet, "Col. Mustard", "Rope")
        self.assertTrue(ok, error)
        self.assertTrue(self.scarlet.has_suggested)
        self.assertEqual(self.mustard.location, "Hall")
        self.assertTrue(self.mustard.moved_by_suggestion)

    def test_suggestion_moves_unplayed_suspect(self):
        self.game.make_suggestion(self.scarlet, "Prof. Plum", "Rope")
        self.assertEqual(self.game.unplayed_locations["Prof. Plum"], "Hall")
        self.assertEqual(self.game.character_locations()["Prof. Plum"], "Hall")

    def test_suggesting_yourself_grants_no_extra_suggestion(self):
        self.game.make_suggestion(self.scarlet, "Miss Scarlet", "Rope")
        self.assertFalse(self.scarlet.moved_by_suggestion)

    def test_cannot_suggest_twice(self):
        self.game.make_suggestion(self.scarlet, "Mrs. White", "Rope")
        ok, error = self.game.make_suggestion(self.scarlet, "Mrs. White", "Knife")
        self.assertFalse(ok)
        self.assertIn("already", error)

    def test_cannot_suggest_from_hallway(self):
        ok, error = self.game.make_suggestion(self.mustard, "Mrs. White", "Rope")
        self.assertFalse(ok)
        self.assertIn("room", error)

    def test_pulled_player_may_suggest_without_moving(self):
        self.game.make_suggestion(self.scarlet, "Col. Mustard", "Rope")
        self.mustard.reset_turn(rules.HALLWAYS)
        self.assertIsNone(self.game.suggestion_error(self.mustard, "Mrs. White", "Rope"))


class DisproofTests(unittest.TestCase):
    def setUp(self):
        self.game = started_game()
        self.p1, self.p2, self.p3 = (self.game.get_player(i) for i in (1, 2, 3))
        self.p1.cards = ["Knife"]
        self.p2.cards = ["Candlestick"]
        self.p3.cards = ["Rope", "Hall"]

    def test_first_player_with_a_match_disproves(self):
        disprover, cards = self.game.start_disproof(self.p1, "Mrs. White", "Rope", "Hall")
        self.assertIs(disprover, self.p3)
        self.assertEqual(cards, ["Rope", "Hall"])
        self.assertEqual(self.game.pending_disproof["disprover_id"], 3)
        self.assertIn("P3", self.game.waiting_on_disproof_error())

    def test_order_wraps_around(self):
        disprover, _ = self.game.start_disproof(self.p2, "Mrs. White", "Knife", "Study")
        self.assertIs(disprover, self.p1)

    def test_suggester_never_disproves_own_suggestion(self):
        disprover, cards = self.game.start_disproof(self.p1, "Mrs. White", "Knife", "Study")
        self.assertEqual((disprover, cards), (None, []))
        self.assertIsNone(self.game.pending_disproof)
        self.assertIsNone(self.game.waiting_on_disproof_error())

    def test_eliminated_players_still_disprove(self):
        self.p2.eliminated = True
        disprover, _ = self.game.start_disproof(self.p1, "Mrs. White", "Candlestick", "Study")
        self.assertIs(disprover, self.p2)

    def test_disprove_error(self):
        self.assertIn("no suggestion", self.game.disprove_error(self.p3, "Rope"))
        self.game.start_disproof(self.p1, "Mrs. White", "Rope", "Hall")
        self.assertIn("not your turn", self.game.disprove_error(self.p2, "Rope"))
        self.assertIn("matches", self.game.disprove_error(self.p3, "Knife"))
        self.assertIsNone(self.game.disprove_error(self.p3, "Hall"))


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.game = started_game(("Miss Scarlet", "Col. Mustard", "Mrs. White", "Mr. Green"))
        self.players = self.game.players

    def test_end_turn_error_from_hallway(self):
        scarlet = self.players[0]
        self.assertIn("hallway", self.game.end_turn_error(scarlet))
        self.game.move_player(scarlet, "Hall")
        self.assertIn("suggestion", self.game.end_turn_error(scarlet))
        self.game.make_suggestion(scarlet, "Mr. Green", "Rope")
        self.assertIsNone(self.game.end_turn_error(scarlet))

    def test_next_turn_rotates_and_resets(self):
        scarlet = self.players[0]
        scarlet.has_moved = True
        nxt = self.game.next_turn()
        self.assertIs(nxt, self.players[1])
        self.assertTrue(nxt.started_in_hallway)
        self.assertFalse(nxt.has_moved)

    def test_next_turn_skips_eliminated_and_disconnected(self):
        self.players[1].eliminated = True
        self.players[2].connected = False
        self.assertIs(self.game.next_turn(), self.players[3])
        self.assertIs(self.game.next_turn(), self.players[0])

    def test_next_turn_none_when_nobody_can_play(self):
        for player in self.players:
            player.eliminated = True
        self.assertIsNone(self.game.next_turn())

    def test_moved_by_suggestion_expires_after_that_turn(self):
        green = self.players[3]
        green.moved_by_suggestion = True
        self.game.current_player_index = 3
        self.game.next_turn()
        self.assertFalse(green.moved_by_suggestion)

    def test_remaining_players_excludes_eliminated_and_disconnected(self):
        self.players[0].eliminated = True
        self.players[1].connected = False
        self.assertEqual(self.game.remaining_players(), self.players[2:])

    def test_disconnect_player_leaves_hallway(self):
        mustard = self.players[1]  # starts in Hallway 5, between the Lounge and Dining Room
        old, new = self.game.disconnect_player(mustard)
        self.assertEqual((old, new), ("Hallway 5", "Lounge"))
        self.assertFalse(mustard.connected)
        self.assertNotIn("Hallway 5", self.game.occupied_hallways())

    def test_disconnect_player_in_room_stays_put(self):
        mustard = self.players[1]
        mustard.location = "Kitchen"
        self.assertEqual(self.game.disconnect_player(mustard), ("Kitchen", "Kitchen"))

    def test_active_players(self):
        self.players[0].eliminated = True
        self.assertEqual(self.game.active_players(), self.players[1:])


if __name__ == "__main__":
    unittest.main()
