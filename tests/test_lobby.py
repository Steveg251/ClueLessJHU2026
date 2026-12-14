"""Tests for lobby.py. The module builds its window and starts the Tk main loop when
imported, so it is imported once with mainloop switched off and a fake network client."""
import sys
import unittest
from unittest import mock

from tests import support  # noqa: F401

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    HAVE_DISPLAY = True
except Exception:
    HAVE_DISPLAY = False

lobby = None


class FakeClient:
    instances = []

    def __init__(self, uri, name, on_message, on_status=None):
        self.uri, self.name = uri, name
        self.on_message, self.on_status = on_message, on_status
        self.sent = []
        self.started = self.closed = False
        self.polls = 0
        FakeClient.instances.append(self)

    def start(self):
        self.started = True

    def send(self, message_type, **data):
        self.sent.append((message_type, data))

    def close(self):
        self.closed = True

    def poll(self):
        self.polls += 1


def setUpModule():
    global lobby
    if not HAVE_DISPLAY:
        return
    with mock.patch.object(tk.Tk, "mainloop"), \
            mock.patch.object(sys, "argv", ["lobby.py", "Ann", "100.64.1.5"]):
        import lobby as lobby_module
    lobby = lobby_module
    lobby.NetworkClient = FakeClient


def tearDownModule():
    if lobby is not None:
        lobby.root.destroy()


def lobby_update(*players):
    return {"type": "LOBBY_UPDATE", "data": {"players": [
        {"playerId": pid, "name": name, "character": character}
        for pid, name, character in players]}}


@unittest.skipUnless(HAVE_DISPLAY, "needs Tk and a display")
class LobbyTests(unittest.TestCase):
    def setUp(self):
        FakeClient.instances.clear()
        lobby.game = None
        lobby.my_cards.clear()
        lobby.root.deiconify()
        lobby.enter_lobby()
        self.client = lobby.client

    def tearDown(self):
        if lobby.game is not None:
            lobby.game.root.destroy()
            lobby.game = None
        lobby.leave_lobby()

    def receive(self, message_type, **data):
        lobby.handle_server_message({"type": message_type, "data": data})

    def slot_texts(self):
        return [label.cget("text") for label in lobby.slot_labels]

    def test_command_line_arguments(self):
        self.assertEqual(lobby.PLAYER_NAME, "Ann")
        self.assertEqual(lobby.SERVER_URI, "ws://100.64.1.5:8765")

    def test_enter_lobby_connects(self):
        self.assertTrue(self.client.started)
        self.assertEqual((self.client.uri, self.client.name), ("ws://100.64.1.5:8765", "Ann"))
        self.assertEqual(lobby.status_label.cget("text"), "Connecting...")
        self.assertTrue(lobby.lobby_frame.winfo_manager())
        self.assertFalse(lobby.menu_frame.winfo_manager())

    def test_leave_lobby_disconnects(self):
        lobby.leave_lobby()
        self.assertTrue(self.client.closed)
        self.assertIsNone(lobby.client)
        self.assertEqual(lobby.players, [])
        self.assertTrue(lobby.menu_frame.winfo_manager())

    def test_poll_network_polls_client(self):
        lobby.poll_network()
        self.assertGreaterEqual(self.client.polls, 1)

    def test_welcome_and_lobby_update_as_host(self):
        self.receive("WELCOME", playerId=1, name="Ann", character="Miss Scarlet", host=True)
        self.assertEqual(lobby.my_id, 1)
        self.assertEqual(lobby.status_label.cget("text"), "Joined as Ann (Host)")
        lobby.handle_server_message(lobby_update((1, "Ann", "Miss Scarlet"), (2, "Bob", None)))
        slots = self.slot_texts()
        self.assertEqual(slots[0], "Ann (Host) (You) - Miss Scarlet")
        self.assertEqual(slots[1], "Bob - choosing...")
        self.assertEqual(slots[2], "Waiting for player...")
        self.assertEqual(lobby.count_label.cget("text"), "Players: 2/6")
        # the host can't pick a different character
        self.assertEqual(lobby.character_picker.get(), "Miss Scarlet")
        self.assertIn("disabled", lobby.character_picker.state())

    def test_picker_offers_only_free_characters(self):
        self.receive("WELCOME", playerId=2, name="Bob", character=None, host=False)
        lobby.handle_server_message(lobby_update(
            (1, "Ann", "Miss Scarlet"), (2, "Bob", None), (3, "Cat", "Mr. Green")))
        values = list(lobby.character_picker.cget("values"))
        self.assertEqual(values, ["Col. Mustard", "Mrs. White", "Mrs. Peacock", "Prof. Plum"])
        self.assertIn("Pick a character", lobby.picker_hint.cget("text"))

    def test_choose_character_sends_selection(self):
        self.receive("WELCOME", playerId=2, name="Bob", character=None, host=False)
        lobby.handle_server_message(lobby_update((1, "Ann", "Miss Scarlet"), (2, "Bob", None)))
        lobby.character_picker.set("Prof. Plum")
        lobby.choose_character()
        self.assertEqual(self.client.sent, [("SELECT_CHARACTER", {"character": "Prof. Plum"})])
        self.assertEqual(lobby.status_label.cget("text"), "Choosing Prof. Plum...")

        # picking the character you already have sends nothing
        lobby.handle_server_message(lobby_update((1, "Ann", "Miss Scarlet"), (2, "Bob", "Prof. Plum")))
        self.assertEqual(lobby.status_label.cget("text"), "You are Prof. Plum")
        lobby.choose_character()
        self.assertEqual(len(self.client.sent), 1)

    def test_error_resets_picker(self):
        self.receive("WELCOME", playerId=2, name="Bob", character=None, host=False)
        lobby.handle_server_message(lobby_update((1, "Ann", "Miss Scarlet"), (2, "Bob", None)))
        lobby.character_picker.set("Mr. Green")
        self.receive("ERROR", message="Character already selected.")
        self.assertEqual(lobby.status_label.cget("text"), "Server error: Character already selected.")
        self.assertEqual(lobby.character_picker.get(), "")

    def test_game_start_opens_board_and_forwards_messages(self):
        from game import Game
        game = Game()
        for pid, name, character in ((1, "Ann", "Miss Scarlet"), (2, "Bob", "Col. Mustard"),
                                     (3, "Cat", "Mrs. White")):
            game.add_player(support.make_player(pid, name, character))
        game.initialize()

        self.receive("WELCOME", playerId=1, name="Ann", character="Miss Scarlet", host=True)
        self.receive("HAND", cards=["Rope", "Hall"])
        self.assertEqual(lobby.my_cards, ["Rope", "Hall"])
        self.receive("GAME_STARTED", **game.public_state())

        board = lobby.game
        self.assertIsNotNone(board)
        self.assertEqual(board.my_cards, ["Rope", "Hall"])
        self.assertEqual(lobby.root.state(), "withdrawn")

        # later messages go to the board
        self.receive("TURN_STARTED", playerId=1, name="Ann")
        self.assertEqual(board.reachable, {"Hall", "Lounge"})

    def test_disconnect_during_game_disables_board(self):
        board = mock.Mock()
        lobby.game = board
        lobby.handle_network_status("Disconnected from the game server.")
        board.connection_lost.assert_called_once()
        lobby.game = None

    def test_status_before_game_is_only_printed(self):
        lobby.handle_network_status("Disconnected from the game server.")  # must not raise

    def test_start_button_sends_start_game(self):
        start_button = [w for w in lobby.button_row.winfo_children()
                        if w.cget("text") == "Start Game"][0]
        start_button.invoke()
        self.assertEqual(self.client.sent, [("START_GAME", {})])


@unittest.skipUnless(HAVE_DISPLAY, "needs Tk and a display")
class LobbyBoardIntegrationTests(unittest.TestCase):
    """The lobby calls connection_lost() on whichever board class it imports."""

    def test_board_class_has_connection_lost(self):
        self.assertTrue(hasattr(lobby.ClueGameGUI, "connection_lost"),
                        f"{lobby.ClueGameGUI.__module__}.ClueGameGUI has no connection_lost(), "
                        "which lobby.handle_network_status calls when the server drops")


if __name__ == "__main__":
    unittest.main()
