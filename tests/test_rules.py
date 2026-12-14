import random
import unittest

from tests import support  # noqa: F401  (sets up the import path)
import rules


class BoardTests(unittest.TestCase):
    def test_nine_rooms_and_twelve_hallways(self):
        self.assertEqual(len(rules.ROOMS), 9)
        self.assertEqual(len(rules.HALLWAYS), 12)
        self.assertFalse(rules.ROOMS & rules.HALLWAYS)

    def test_room_cards_match_board_rooms(self):
        self.assertEqual(set(rules.ROOM_CARDS), rules.ROOMS)

    def test_every_hallway_joins_exactly_two_rooms(self):
        for hallway in rules.HALLWAYS:
            neighbours = rules.ADJACENCY[hallway]
            self.assertEqual(len(neighbours), 2, hallway)
            self.assertTrue(all(n in rules.ROOMS for n in neighbours), hallway)

    def test_adjacency_is_symmetric(self):
        for space, neighbours in rules.ADJACENCY.items():
            for neighbour in neighbours:
                self.assertIn(space, rules.ADJACENCY[neighbour], f"{space} -> {neighbour}")

    def test_secret_passages_link_opposite_corners(self):
        self.assertIn("Kitchen", rules.ADJACENCY["Study"])
        self.assertIn("Study", rules.ADJACENCY["Kitchen"])
        self.assertIn("Conservatory", rules.ADJACENCY["Lounge"])
        self.assertIn("Lounge", rules.ADJACENCY["Conservatory"])
        self.assertNotIn("Kitchen", rules.ADJACENCY["Lounge"])

    def test_center_room_has_four_hallways(self):
        self.assertCountEqual(rules.ADJACENCY["Billiard Room"],
                              ["Hallway 4", "Hallway 6", "Hallway 7", "Hallway 9"])

    def test_every_character_starts_in_a_distinct_hallway(self):
        starts = rules.starting_positions()
        self.assertEqual(set(starts), set(rules.CHARACTERS))
        self.assertEqual(len(set(starts.values())), len(starts))
        self.assertTrue(set(starts.values()) <= rules.HALLWAYS)

    def test_starting_positions_returns_a_copy(self):
        starts = rules.starting_positions()
        starts["Miss Scarlet"] = "Study"
        self.assertEqual(rules.START["Miss Scarlet"], "Hallway 2")

    def test_twenty_one_cards(self):
        self.assertEqual(len(rules.ALL_CARDS), 21)
        self.assertEqual(len(set(rules.ALL_CARDS)), 21)


class MovementTests(unittest.TestCase):
    def test_legal_moves_from_room(self):
        self.assertEqual(rules.legal_moves("Study", set()),
                         {"Hallway 1", "Hallway 3", "Kitchen"})

    def test_occupied_hallway_is_not_legal(self):
        self.assertEqual(rules.legal_moves("Study", {"Hallway 1"}),
                         {"Hallway 3", "Kitchen"})

    def test_occupied_room_is_still_legal(self):
        self.assertIn("Hall", rules.legal_moves("Hallway 1", {"Hall"}))

    def test_boxed_in(self):
        self.assertTrue(rules.is_boxed_in("Hall", {"Hallway 1", "Hallway 2", "Hallway 4"}))
        self.assertFalse(rules.is_boxed_in("Hall", {"Hallway 1", "Hallway 2"}))
        # a hallway's neighbours are rooms, so it can never be boxed in
        self.assertFalse(rules.is_boxed_in("Hallway 1", {"Study", "Hall"}))

    def test_move_error(self):
        self.assertIsNone(rules.move_error("Study", "Hallway 1", set(), False))
        self.assertIsNone(rules.move_error("Study", "Kitchen", set(), False))
        self.assertEqual(rules.move_error("Study", "Hallway 1", set(), True),
                         "You have already moved this turn.")
        self.assertIn("is not next to", rules.move_error("Study", "Hall", set(), False))
        self.assertIn("occupied", rules.move_error("Study", "Hallway 1", {"Hallway 1"}, False))


class TurnRuleTests(unittest.TestCase):
    def test_end_turn_from_room_is_always_allowed(self):
        self.assertIsNone(rules.end_turn_error(False, False, False))

    def test_end_turn_from_hallway_needs_move_then_suggestion(self):
        self.assertIn("move", rules.end_turn_error(True, False, False))
        self.assertIn("suggestion", rules.end_turn_error(True, True, False))
        self.assertIsNone(rules.end_turn_error(True, True, True))

    def test_suggestion_error(self):
        ok = rules.suggestion_error("Hall", True, False, False, "Mrs. White", "Rope")
        self.assertIsNone(ok)
        self.assertIsNone(rules.suggestion_error("Hall", False, True, False, "Mrs. White", "Rope"))
        self.assertIn("in a room",
                      rules.suggestion_error("Hallway 1", True, False, False, "Mrs. White", "Rope"))
        self.assertIn("already",
                      rules.suggestion_error("Hall", True, False, True, "Mrs. White", "Rope"))
        self.assertIn("only suggest after moving",
                      rules.suggestion_error("Hall", False, False, False, "Mrs. White", "Rope"))
        self.assertIn("Unknown suspect",
                      rules.suggestion_error("Hall", True, False, False, "Nobody", "Rope"))
        self.assertIn("Unknown weapon",
                      rules.suggestion_error("Hall", True, False, False, "Mrs. White", "Spoon"))

    def test_accusation_error(self):
        self.assertIsNone(rules.accusation_error("Mrs. White", "Rope", "Hall"))
        self.assertIn("suspect", rules.accusation_error("X", "Rope", "Hall"))
        self.assertIn("weapon", rules.accusation_error("Mrs. White", "X", "Hall"))
        self.assertIn("room", rules.accusation_error("Mrs. White", "Rope", "Hallway 1"))

    def test_accusation_is_correct(self):
        case = {"suspect": "Mrs. White", "weapon": "Rope", "room": "Hall"}
        self.assertTrue(rules.accusation_is_correct(case, "Mrs. White", "Rope", "Hall"))
        self.assertFalse(rules.accusation_is_correct(case, "Mrs. White", "Rope", "Study"))
        self.assertFalse(rules.accusation_is_correct(case, "Prof. Plum", "Rope", "Hall"))
        self.assertFalse(rules.accusation_is_correct(case, "Mrs. White", "Knife", "Hall"))


class DealTests(unittest.TestCase):
    def test_deal_splits_every_card_exactly_once(self):
        for count in range(rules.MIN_PLAYERS, rules.MAX_PLAYERS + 1):
            ids = list(range(count))
            case_file, hands = rules.deal(ids, random.Random(count))
            self.assertIn(case_file["suspect"], rules.SUSPECTS)
            self.assertIn(case_file["weapon"], rules.WEAPONS)
            self.assertIn(case_file["room"], rules.ROOM_CARDS)
            dealt = [card for hand in hands.values() for card in hand]
            self.assertCountEqual(dealt + list(case_file.values()), rules.ALL_CARDS)
            sizes = [len(hand) for hand in hands.values()]
            self.assertLessEqual(max(sizes) - min(sizes), 1)

    def test_deal_rejects_bad_player_counts(self):
        with self.assertRaises(ValueError):
            rules.deal([1, 2])
        with self.assertRaises(ValueError):
            rules.deal(list(range(7)))

    def test_deal_is_repeatable_with_a_seed(self):
        self.assertEqual(rules.deal([1, 2, 3], random.Random(5)),
                         rules.deal([1, 2, 3], random.Random(5)))


class DisproofHelperTests(unittest.TestCase):
    def test_matching_cards(self):
        hand = ["Rope", "Hall", "Knife", "Mr. Green"]
        self.assertEqual(rules.matching_cards(hand, "Mr. Green", "Rope", "Study"),
                         ["Rope", "Mr. Green"])
        self.assertEqual(rules.matching_cards(hand, "Prof. Plum", "Wrench", "Study"), [])

    def test_disproof_order_starts_after_suggester_and_wraps(self):
        self.assertEqual(rules.disproof_order([1, 2, 3, 4], 3), [4, 1, 2])
        self.assertEqual(rules.disproof_order([1, 2, 3, 4], 1), [2, 3, 4])
        self.assertEqual(rules.disproof_order([1, 2, 3, 4], 4), [1, 2, 3])

    def test_next_turn_index_skips_inactive(self):
        order = [1, 2, 3, 4]
        self.assertEqual(rules.next_turn_index(order, 0, {1, 2, 3, 4}), 1)
        self.assertEqual(rules.next_turn_index(order, 0, {1, 4}), 3)
        self.assertEqual(rules.next_turn_index(order, 3, {1, 2, 3, 4}), 0)
        # only the current player is left: it comes back to them
        self.assertEqual(rules.next_turn_index(order, 2, {3}), 2)
        self.assertIsNone(rules.next_turn_index(order, 0, set()))


if __name__ == "__main__":
    unittest.main()
