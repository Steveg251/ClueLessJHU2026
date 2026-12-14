"""Tests for board_v2.py: the board is fed the same messages the server sends,
with the real Game deciding what is legal, and the shown actions are checked."""
import unittest
from unittest import mock

from tests.support import make_player
from game import Game

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    HAVE_DISPLAY = True
except Exception:  # no Tk or no display
    HAVE_DISPLAY = False

if HAVE_DISPLAY:
    import board_v2


class FakeClient:
    def __init__(self):
        self.sent = []

    def send(self, message_type, **data):
        self.sent.append((message_type, data))


@unittest.skipUnless(HAVE_DISPLAY, "needs Tk and a display")
class BoardActionTests(unittest.TestCase):
    """Ann (Scarlet, id 1), Bob (Mustard, id 2), Cat (White, id 3)."""

    def setUp(self):
        patcher = mock.patch.object(board_v2, "messagebox")
        self.messagebox = patcher.start()
        self.messagebox.askyesno.return_value = False
        self.addCleanup(patcher.stop)

        self.game = Game()
        for pid, name, ch in ((1, "Ann", "Miss Scarlet"), (2, "Bob", "Col. Mustard"),
                              (3, "Cat", "Mrs. White")):
            self.game.add_player(make_player(pid, name, ch))
        self.game.initialize()
        self.game.case_file = {"suspect": "Prof. Plum", "weapon": "Wrench", "room": "Study"}

        self.boards = {}
        for player in self.game.players:
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            self.boards[player.player_id] = board_v2.ClueGameGUI(
                root, FakeClient(), self.game.public_state(), player.player_id, player.cards)
        self.broadcast("TURN_STARTED", playerId=1, name="Ann")

    # --- helpers ---
    def broadcast(self, message_type, **data):
        for board in self.boards.values():
            board.handle_message({"type": message_type, "data": data})

    def shown(self, pid):
        board = self.boards[pid]
        buttons = {"suggest": board.suggestion_btn, "accuse": board.accusation_btn,
                   "end": board.end_btn}
        shown = {name for name, button in buttons.items() if button.winfo_manager()}
        if board.reachable:
            shown.add("move")
        return shown

    def move(self, pid, destination):
        player = self.game.get_player(pid)
        ok, error, old = self.game.move_player(player, destination)
        self.assertTrue(ok, error)
        self.broadcast("GAME_UPDATE", event="CHARACTER_MOVED", playerId=pid,
                       character=player.character, **{"from": old}, to=destination,
                       state=self.game.public_state())

    def suggest(self, pid, suspect, weapon):
        player = self.game.get_player(pid)
        ok, error = self.game.make_suggestion(player, suspect, weapon)
        self.assertTrue(ok, error)
        self.broadcast("GAME_UPDATE", event="SUGGESTION", playerId=pid, suspect=suspect,
                       weapon=weapon, room=player.location, state=self.game.public_state())

    def end_turn(self, pid):
        self.assertIsNone(self.game.end_turn_error(self.game.get_player(pid)))
        self.broadcast("TURN_ENDED", playerId=pid, name="x")
        nxt = self.game.next_turn()
        self.broadcast("TURN_STARTED", playerId=nxt.player_id, name=nxt.name)

    # --- tests ---
    def test_only_current_player_sees_actions(self):
        self.assertEqual(self.shown(1), {"move", "accuse"})
        self.assertEqual(self.shown(2), set())
        self.assertEqual(self.shown(3), set())
        self.assertIn("Waiting for Ann", self.boards[2].actions_status.cget("text"))

    def test_moves_highlight_only_legal_spaces(self):
        self.assertEqual(self.boards[1].reachable, {"Hall", "Lounge"})

    def test_after_moving_into_room(self):
        self.move(1, "Hall")
        self.assertEqual(self.shown(1), {"suggest", "accuse"})

    def test_actions_hidden_while_waiting_on_disproof(self):
        self.move(1, "Hall")
        self.game.get_player(3).cards = ["Rope"]
        self.game.get_player(2).cards = []
        self.suggest(1, "Mrs. White", "Rope")
        self.assertEqual(self.shown(1), set())
        self.assertIn("disproved", self.boards[1].actions_status.cget("text"))
        self.broadcast("SUGGESTION_DISPROVED", suggesterId=1, disproverId=3,
                       disproverName="Cat", suspect="Mrs. White", weapon="Rope", room="Hall")
        self.assertEqual(self.shown(1), {"accuse", "end"})

    def test_matches_server_rules_across_turns(self):
        self.move(1, "Hall")
        self.suggest(1, "Col. Mustard", "Rope")  # pulls Bob into the Hall
        self.broadcast("SUGGESTION_NOT_DISPROVED", suggesterId=1, suspect="Col. Mustard",
                       weapon="Rope", room="Hall")
        self.end_turn(1)
        self.assertEqual(self.shown(1), set())
        # Bob was pulled into a room: he may suggest, move or end
        self.assertEqual(self.shown(2), {"move", "suggest", "accuse", "end"})
        bob = self.game.get_player(2)
        self.assertIsNone(self.game.suggestion_error(bob, "Mrs. White", "Rope"))
        self.assertIsNone(self.game.end_turn_error(bob))

    def test_pulled_in_chance_expires(self):
        self.move(1, "Hall")
        self.suggest(1, "Mrs. White", "Rope")  # pulls Cat into the Hall
        self.broadcast("SUGGESTION_NOT_DISPROVED", suggesterId=1, suspect="Mrs. White",
                       weapon="Rope", room="Hall")
        self.end_turn(1)
        # Bob leaves his hallway, suggests and ends
        self.move(2, "Lounge")
        self.suggest(2, "Prof. Plum", "Rope")
        self.broadcast("SUGGESTION_NOT_DISPROVED", suggesterId=2, suspect="Prof. Plum",
                       weapon="Rope", room="Lounge")
        self.end_turn(2)
        # Cat may suggest on this turn, but ends without doing so
        self.assertIn("suggest", self.shown(3))
        self.end_turn(3)
        self.move(1, "Hallway 1")
        self.end_turn(1)
        self.end_turn(2)
        # back to Cat: the chance has gone, on the board and on the server
        self.assertNotIn("suggest", self.shown(3))
        self.assertIsNotNone(self.game.suggestion_error(self.game.get_player(3), "Mr. Green", "Rope"))

    def test_rejected_move_keeps_move_options(self):
        board = self.boards[1]
        board.on_space_click("Hall")
        self.assertEqual(board.client.sent, [("MOVE_REQUEST", {"destination": "Hall"})])
        board.handle_message({"type": "ERROR", "data": {"message": "nope"}})
        self.assertIn("move", self.shown(1))

    def test_clicks_when_not_your_turn_send_nothing(self):
        board = self.boards[2]
        board.on_space_click("Lounge")
        board.end_turn()
        board.action_make_accusation()
        self.assertEqual(board.client.sent, [])

    def test_suggestion_sends_picks(self):
        self.move(1, "Hall")
        board = self.boards[1]
        board.picks["Suspects"].set("Mrs. White")
        board.picks["Weapons"].set("Rope")
        board.action_make_suggestion()
        self.assertEqual(board.client.sent[-1],
                         ("SUGGESTION", {"room": "Hall", "suspect": "Mrs. White", "weapon": "Rope"}))

    def test_eliminated_player_sees_no_actions(self):
        self.game.get_player(1).eliminated = True
        self.broadcast("PLAYER_ELIMINATED", playerId=1, name="Ann")
        nxt = self.game.next_turn()
        self.broadcast("TURN_STARTED", playerId=nxt.player_id, name=nxt.name)
        self.assertEqual(self.shown(1), set())
        self.assertIn("eliminated", self.boards[1].actions_status.cget("text"))

    def test_game_over_hides_everything(self):
        self.broadcast("GAME_WON", playerId=1, name="Ann", reason="accusation",
                       caseFile=self.game.case_file)
        for pid in (1, 2, 3):
            self.assertEqual(self.shown(pid), set())

    def test_connection_lost_hides_actions(self):
        self.boards[1].connection_lost()
        self.assertEqual(self.shown(1), set())
        self.assertIn("Connection lost", self.boards[1].actions_status.cget("text"))
        self.messagebox.showwarning.assert_called_once()

    def test_connection_lost_after_game_over_is_quiet(self):
        self.broadcast("GAME_WON", playerId=1, name="Ann", reason="accusation",
                       caseFile=self.game.case_file)
        self.boards[1].connection_lost()
        self.messagebox.showwarning.assert_not_called()

    def test_clicking_selected_pick_unselects_it(self):
        board = self.boards[1]
        self.assertIsNone(board.toggle_pick("Suspects", "Mrs. White"))  # not selected: normal click
        board.picks["Suspects"].set("Mrs. White")
        self.assertEqual(board.toggle_pick("Suspects", "Mrs. White"), "break")
        self.assertEqual(board.picks["Suspects"].get(), "")

    def test_clicking_another_pick_leaves_it_to_the_radio_button(self):
        board = self.boards[1]
        board.picks["Weapons"].set("Rope")
        self.assertIsNone(board.toggle_pick("Weapons", "Knife"))
        self.assertEqual(board.picks["Weapons"].get(), "Rope")  # the radio button itself switches it

    def test_unselected_pick_blocks_suggestion(self):
        self.move(1, "Hall")
        board = self.boards[1]
        board.picks["Suspects"].set("Mrs. White")
        board.picks["Weapons"].set("Rope")
        board.toggle_pick("Weapons", "Rope")
        board.action_make_suggestion()
        self.assertEqual(board.client.sent, [])
        self.messagebox.showinfo.assert_called_once()

    def test_own_cards_are_ticked_in_notebook(self):
        board = self.boards[1]
        for card in self.game.get_player(1).cards:
            self.assertTrue(board.notepad_vars[card].get())


if __name__ == "__main__":
    unittest.main()
