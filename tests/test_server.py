"""Tests for server_v2.py, driven through process_message with fake websocket connections."""
import json
import unittest

from tests import support  # noqa: F401
import server as server
from game import Game
from messages import make_message


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    def types(self):
        return [m["type"] for m in self.sent]

    def last(self, message_type):
        for message in reversed(self.sent):
            if message["type"] == message_type:
                return message["data"]
        return None

    def clear(self):
        self.sent.clear()

    def __aiter__(self):
        # the client sends nothing more: handle_client sees the connection close
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class ServerTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        server.game = Game()
        server.connections.clear()
        server.next_player_id = 1

    async def send(self, ws, message_type, **data):
        await server.process_message(ws, make_message(message_type, **data))

    async def join(self, name):
        ws = FakeWebSocket()
        await self.send(ws, "HELLO", name=name)
        return ws

    async def start_three_player_game(self):
        """Ann (Scarlet, host), Bob (Mustard), Cat (White); turn order 1, 2, 3."""
        self.ann = await self.join("Ann")
        self.bob = await self.join("Bob")
        self.cat = await self.join("Cat")
        await self.send(self.bob, "SELECT_CHARACTER", character="Col. Mustard")
        await self.send(self.cat, "SELECT_CHARACTER", character="Mrs. White")
        await self.send(self.ann, "START_GAME")
        game = server.game
        game.case_file = {"suspect": "Prof. Plum", "weapon": "Wrench", "room": "Study"}
        game.players[0].cards = ["Knife"]
        game.players[1].cards = ["Candlestick"]
        game.players[2].cards = ["Rope", "Hall"]
        for ws in (self.ann, self.bob, self.cat):
            ws.clear()

    def error(self, ws):
        data = ws.last("ERROR")
        return data and data["message"]


class LobbyTests(ServerTestCase):
    async def test_first_player_is_host_and_scarlet(self):
        ann = await self.join("Ann")
        welcome = ann.last("WELCOME")
        self.assertEqual(welcome, {"playerId": 1, "name": "Ann",
                                   "character": "Miss Scarlet", "host": True})
        self.assertEqual(ann.last("LOBBY_UPDATE")["players"][0]["character"], "Miss Scarlet")

    async def test_second_player_is_not_host(self):
        await self.join("Ann")
        bob = await self.join("Bob")
        self.assertFalse(bob.last("WELCOME")["host"])
        self.assertIsNone(bob.last("WELCOME")["character"])

    async def test_join_requires_name(self):
        ws = FakeWebSocket()
        await self.send(ws, "HELLO")
        self.assertEqual(self.error(ws), "Player name required.")
        self.assertEqual(server.connections, {})

    async def test_game_full(self):
        for i in range(6):
            await self.join(f"P{i}")
        late = await self.join("Late")
        self.assertEqual(self.error(late), "Game is full.")

    async def test_cannot_join_started_game(self):
        await self.start_three_player_game()
        late = await self.join("Late")
        self.assertEqual(self.error(late), "Game already started.")

    async def test_must_join_first(self):
        ws = FakeWebSocket()
        await self.send(ws, "START_GAME")
        self.assertEqual(self.error(ws), "Join the game first.")

    async def test_invalid_message(self):
        ws = FakeWebSocket()
        await server.process_message(ws, "not json")
        self.assertIn("Invalid message", self.error(ws))

    async def test_unknown_message(self):
        ann = await self.join("Ann")
        await self.send(ann, "DANCE")
        self.assertEqual(self.error(ann), "Unknown message: DANCE")

    async def test_select_character(self):
        await self.join("Ann")
        bob = await self.join("Bob")
        await self.send(bob, "SELECT_CHARACTER", character="Mr. Green")
        self.assertEqual(server.game.get_player(2).character, "Mr. Green")

    async def test_select_character_errors(self):
        ann = await self.join("Ann")
        bob = await self.join("Bob")
        cat = await self.join("Cat")
        await self.send(ann, "SELECT_CHARACTER", character="Mr. Green")
        self.assertEqual(self.error(ann), "The host is Miss Scarlet.")
        await self.send(bob, "SELECT_CHARACTER", character="Batman")
        self.assertEqual(self.error(bob), "Invalid character.")
        await self.send(bob, "SELECT_CHARACTER", character="Miss Scarlet")
        self.assertEqual(self.error(bob), "Miss Scarlet belongs to the host.")
        await self.send(bob, "SELECT_CHARACTER", character="Mr. Green")
        await self.send(cat, "SELECT_CHARACTER", character="Mr. Green")
        self.assertEqual(self.error(cat), "Character already selected.")

    async def test_start_game_checks(self):
        ann = await self.join("Ann")
        bob = await self.join("Bob")
        await self.send(ann, "START_GAME")
        self.assertIn("At least 3", self.error(ann))
        cat = await self.join("Cat")
        await self.send(bob, "START_GAME")
        self.assertEqual(self.error(bob), "Only the host can start the game.")
        await self.send(ann, "START_GAME")
        self.assertEqual(self.error(ann), "Bob has not selected a character.")
        self.assertFalse(server.game.started)
        del cat

    async def test_start_game_sends_hands_and_first_turn(self):
        ann = await self.join("Ann")
        bob = await self.join("Bob")
        cat = await self.join("Cat")
        await self.send(bob, "SELECT_CHARACTER", character="Col. Mustard")
        await self.send(cat, "SELECT_CHARACTER", character="Mrs. White")
        await self.send(ann, "START_GAME")
        self.assertTrue(server.game.started)
        for ws, player in zip((ann, bob, cat), server.game.players):
            self.assertEqual(ws.last("HAND")["cards"], player.cards)
            self.assertEqual(ws.last("GAME_STARTED")["currentPlayerId"], 1)
            self.assertEqual(ws.last("TURN_STARTED")["playerId"], 1)
        # each player only receives their own hand
        self.assertEqual(ann.types().count("HAND"), 1)

    async def test_host_leaving_lobby_passes_host_on(self):
        ann = await self.join("Ann")
        bob = await self.join("Bob")
        await self.send(bob, "SELECT_CHARACTER", character="Mr. Green")
        server.connections.pop(ann)
        await server.leave_lobby(server.game.get_player(1))
        self.assertEqual([p.name for p in server.game.players], ["Bob"])
        self.assertEqual(bob.last("WELCOME")["host"], True)
        self.assertEqual(server.game.players[0].character, "Miss Scarlet")


class TurnActionTests(ServerTestCase):
    async def asyncSetUp(self):
        await self.start_three_player_game()

    async def test_turn_actions_before_game_start(self):
        server.game = Game()
        await self.send(self.ann, "END_TURN")
        self.assertEqual(self.error(self.ann), "The game has not started.")

    async def test_not_your_turn(self):
        for message_type, data in (("MOVE_REQUEST", {"destination": "Lounge"}),
                                   ("SUGGESTION", {"suspect": "Mrs. White", "weapon": "Rope"}),
                                   ("ACCUSATION", {"suspect": "Prof. Plum", "weapon": "Wrench",
                                                   "room": "Study"}),
                                   ("END_TURN", {})):
            self.bob.clear()
            await self.send(self.bob, message_type, **data)
            self.assertEqual(self.error(self.bob), "It is not your turn.", message_type)

    async def test_move_is_broadcast(self):
        await self.send(self.ann, "MOVE_REQUEST", destination="Hall")
        for ws in (self.ann, self.bob, self.cat):
            update = ws.last("GAME_UPDATE")
            self.assertEqual((update["event"], update["from"], update["to"]),
                             ("CHARACTER_MOVED", "Hallway 2", "Hall"))

    async def test_illegal_move(self):
        await self.send(self.ann, "MOVE_REQUEST", destination="Study")
        self.assertIn("not next to", self.error(self.ann))
        self.assertIsNone(self.bob.last("GAME_UPDATE"))

    async def test_must_leave_hallway_and_suggest_before_ending(self):
        await self.send(self.ann, "END_TURN")
        self.assertIn("hallway", self.error(self.ann))
        await self.send(self.ann, "MOVE_REQUEST", destination="Hall")
        await self.send(self.ann, "END_TURN")
        self.assertIn("suggestion", self.error(self.ann))

    async def test_suggestion_disproved_flow(self):
        await self.send(self.ann, "MOVE_REQUEST", destination="Hall")
        await self.send(self.ann, "SUGGESTION", suspect="Mrs. White", weapon="Rope")

        self.assertEqual(self.bob.last("GAME_UPDATE")["event"], "SUGGESTION")
        # Bob has no match, so Cat is asked, and only Cat
        self.assertIsNone(self.bob.last("DISPROVE_REQUEST"))
        request = self.cat.last("DISPROVE_REQUEST")
        self.assertEqual(request["cards"], ["Rope", "Hall"])

        # nothing else happens until Cat answers
        await self.send(self.ann, "END_TURN")
        self.assertEqual(self.error(self.ann), "Waiting for Cat to disprove the suggestion.")

        await self.send(self.bob, "DISPROVE_RESPONSE", card="Rope")
        self.assertEqual(self.error(self.bob), "It is not your turn to disprove.")
        await self.send(self.cat, "DISPROVE_RESPONSE", card="Knife")
        self.assertIn("matches", self.error(self.cat))

        await self.send(self.cat, "DISPROVE_RESPONSE", card="Hall")
        self.assertEqual(self.ann.last("CARD_SHOWN")["card"], "Hall")
        self.assertIsNone(self.bob.last("CARD_SHOWN"))  # the card stays private
        self.assertEqual(self.bob.last("SUGGESTION_DISPROVED")["disproverId"], 3)

        self.ann.clear()
        await self.send(self.ann, "END_TURN")
        self.assertIsNone(self.error(self.ann))
        self.assertEqual(self.bob.last("TURN_STARTED")["playerId"], 2)

    async def test_suggestion_nobody_disproves(self):
        await self.send(self.ann, "MOVE_REQUEST", destination="Lounge")
        await self.send(self.ann, "SUGGESTION", suspect="Prof. Plum", weapon="Wrench")
        result = self.bob.last("SUGGESTION_NOT_DISPROVED")
        self.assertEqual((result["suggesterId"], result["room"]), (1, "Lounge"))
        self.assertIsNone(server.game.pending_disproof)

    async def test_suggestion_moves_suspect(self):
        await self.send(self.ann, "MOVE_REQUEST", destination="Hall")
        await self.send(self.ann, "SUGGESTION", suspect="Col. Mustard", weapon="Wrench")
        state = self.bob.last("GAME_UPDATE")["state"]
        locations = {p["character"]: p["location"] for p in state["players"]}
        self.assertEqual(locations["Col. Mustard"], "Hall")

    async def test_correct_accusation_wins(self):
        await self.send(self.ann, "ACCUSATION", suspect="Prof. Plum", weapon="Wrench", room="Study")
        won = self.bob.last("GAME_WON")
        self.assertEqual((won["playerId"], won["reason"]), (1, "accusation"))
        self.assertEqual(won["caseFile"]["room"], "Study")
        self.assertTrue(server.game.over)
        await self.send(self.ann, "END_TURN")
        self.assertEqual(self.error(self.ann), "The game is over.")

    async def test_invalid_accusation(self):
        await self.send(self.ann, "ACCUSATION", suspect="Prof. Plum", weapon="Spoon", room="Study")
        self.assertIn("Unknown weapon", self.error(self.ann))
        self.assertFalse(server.game.get_player(1).eliminated)

    async def test_wrong_accusation_eliminates_and_passes_turn(self):
        await self.send(self.ann, "ACCUSATION", suspect="Mr. Green", weapon="Wrench", room="Study")
        self.assertTrue(server.game.get_player(1).eliminated)
        self.assertEqual(self.bob.last("PLAYER_ELIMINATED")["playerId"], 1)
        # only the eliminated player is shown the case file
        self.assertEqual(self.ann.last("CASE_FILE")["caseFile"]["suspect"], "Prof. Plum")
        self.assertIsNone(self.bob.last("CASE_FILE"))
        self.assertEqual(self.bob.last("TURN_STARTED")["playerId"], 2)

        await self.send(self.ann, "END_TURN")
        self.assertIn("eliminated", self.error(self.ann))

    async def test_last_player_standing_wins(self):
        await self.send(self.ann, "ACCUSATION", suspect="Mr. Green", weapon="Wrench", room="Study")
        await self.send(self.bob, "ACCUSATION", suspect="Mr. Green", weapon="Wrench", room="Study")
        won = self.cat.last("GAME_WON")
        self.assertEqual((won["playerId"], won["reason"]), (3, "last_player"))

    async def test_eliminated_player_skipped_in_turn_order(self):
        server.game.get_player(2).eliminated = True
        server.game.get_player(1).started_in_hallway = False
        await self.send(self.ann, "END_TURN")
        self.assertEqual(self.ann.last("TURN_STARTED")["playerId"], 3)

    async def test_get_game_state(self):
        await self.send(self.bob, "GET_GAME_STATE")
        self.assertEqual(self.bob.last("GAME_STATE")["currentPlayerId"], 1)


if __name__ == "__main__":
    unittest.main()
