"""Disconnects during a game (server.py): a disconnected player is greyed out and
no longer plays, their cards still disprove suggestions, and the game ends once
only one connected player is left."""
import unittest

from tests.test_server import ServerTestCase
import server


class DisconnectTests(ServerTestCase):
    async def asyncSetUp(self):
        """Ann (Scarlet), Bob (Mustard), Cat (White), Dan (Green); turn order 1-4."""
        self.ann = await self.join("Ann")
        self.bob = await self.join("Bob")
        self.cat = await self.join("Cat")
        self.dan = await self.join("Dan")
        await self.send(self.bob, "SELECT_CHARACTER", character="Col. Mustard")
        await self.send(self.cat, "SELECT_CHARACTER", character="Mrs. White")
        await self.send(self.dan, "SELECT_CHARACTER", character="Mr. Green")
        await self.send(self.ann, "START_GAME")
        self.game = server.game
        self.game.case_file = {"suspect": "Prof. Plum", "weapon": "Wrench", "room": "Study"}
        hands = (["Knife"], ["Candlestick"], ["Rope", "Hall"], ["Lead Pipe"])
        for player, hand in zip(self.game.players, hands):
            player.cards = hand
        self.everyone = (self.ann, self.bob, self.cat, self.dan)
        for ws in self.everyone:
            ws.clear()

    async def drop(self, ws):
        """The client goes away: handle_client sees the closed connection."""
        await server.handle_client(ws)

    def player(self, pid):
        return self.game.get_player(pid)

    async def test_disconnect_is_announced_with_state(self):
        await self.drop(self.bob)
        self.assertNotIn(self.bob, server.connections)
        for ws in (self.ann, self.cat, self.dan):
            data = ws.last("PLAYER_DISCONNECTED")
            self.assertEqual((data["playerId"], data["name"]), (2, "Bob"))
            bob = [p for p in data["state"]["players"] if p["playerId"] == 2][0]
            self.assertFalse(bob["connected"])
        self.assertFalse(self.game.over)

    async def test_disconnected_pawn_leaves_its_hallway(self):
        await self.drop(self.bob)  # Bob waits in Hallway 5
        data = self.ann.last("PLAYER_DISCONNECTED")
        self.assertEqual((data["from"], data["to"]), ("Hallway 5", "Lounge"))
        self.assertNotIn("Hallway 5", self.game.occupied_hallways())

    async def test_disconnected_player_is_skipped(self):
        await self.drop(self.bob)
        self.player(1).started_in_hallway = False
        await self.send(self.ann, "END_TURN")
        self.assertEqual(self.ann.last("TURN_STARTED")["playerId"], 3)

    async def test_current_player_disconnecting_passes_turn(self):
        await self.drop(self.ann)
        self.assertEqual(self.bob.last("TURN_ENDED")["playerId"], 1)
        self.assertEqual(self.bob.last("TURN_STARTED")["playerId"], 2)

    async def test_disconnected_player_still_disproves(self):
        await self.drop(self.bob)
        await self.send(self.ann, "MOVE_REQUEST", destination="Hall")
        await self.send(self.ann, "SUGGESTION", suspect="Mr. Green", weapon="Candlestick")
        # Bob is next in line and holds the Candlestick: the server shows it for him
        self.assertEqual(self.ann.last("CARD_SHOWN"),
                         {"card": "Candlestick", "disproverId": 2, "disproverName": "Bob"})
        self.assertEqual(self.cat.last("SUGGESTION_DISPROVED")["disproverId"], 2)
        self.assertIsNone(self.game.pending_disproof)
        # and Ann can carry on with her turn
        await self.send(self.ann, "END_TURN")
        self.assertEqual(self.cat.last("TURN_STARTED")["playerId"], 3)

    async def test_disprover_disconnecting_mid_request_shows_a_card(self):
        await self.send(self.ann, "MOVE_REQUEST", destination="Hall")
        await self.send(self.ann, "SUGGESTION", suspect="Mrs. White", weapon="Rope")
        self.assertEqual(self.cat.last("DISPROVE_REQUEST")["cards"], ["Rope", "Hall"])
        await self.drop(self.cat)
        self.assertEqual(self.ann.last("CARD_SHOWN")["card"], "Rope")
        self.assertIsNone(self.game.pending_disproof)
        self.assertIsNone(self.ann.last("TURN_STARTED"))  # still Ann's turn

    async def test_suggester_disconnecting_waits_for_the_card(self):
        await self.send(self.ann, "MOVE_REQUEST", destination="Hall")
        await self.send(self.ann, "SUGGESTION", suspect="Mrs. White", weapon="Rope")
        await self.drop(self.ann)
        # the turn doesn't move on while Cat still has the card dialog open
        self.assertIsNone(self.bob.last("TURN_STARTED"))
        await self.send(self.cat, "DISPROVE_RESPONSE", card="Hall")
        self.assertIsNone(self.error(self.cat))
        self.assertEqual(self.bob.last("TURN_STARTED")["playerId"], 2)

    async def test_game_continues_while_two_remain(self):
        await self.drop(self.bob)
        await self.drop(self.cat)
        self.assertFalse(self.game.over)
        self.assertIsNone(self.ann.last("GAME_WON"))

    async def test_last_connected_player_wins(self):
        await self.drop(self.bob)
        await self.drop(self.cat)
        await self.drop(self.dan)
        won = self.ann.last("GAME_WON")
        self.assertEqual((won["playerId"], won["reason"]), (1, "last_player"))
        self.assertEqual(won["caseFile"]["suspect"], "Prof. Plum")
        self.assertTrue(self.game.over)
        await self.send(self.ann, "END_TURN")
        self.assertEqual(self.error(self.ann), "The game is over.")

    async def test_eliminated_and_disconnected_both_count_as_out(self):
        await self.send(self.ann, "ACCUSATION", suspect="Mr. Green", weapon="Rope", room="Hall")
        await self.drop(self.cat)
        self.assertFalse(self.game.over)
        await self.drop(self.dan)
        won = self.bob.last("GAME_WON")
        self.assertEqual((won["playerId"], won["reason"]), (2, "last_player"))

    async def test_wrong_accusation_leaving_one_connected_player_ends_game(self):
        await self.drop(self.cat)
        await self.drop(self.dan)
        await self.send(self.ann, "ACCUSATION", suspect="Mr. Green", weapon="Rope", room="Hall")
        won = self.bob.last("GAME_WON")
        self.assertEqual((won["playerId"], won["reason"]), (2, "last_player"))
        self.assertIsNone(self.bob.last("TURN_STARTED"))

    async def test_disconnect_after_game_over_changes_nothing(self):
        await self.send(self.ann, "ACCUSATION", suspect="Prof. Plum", weapon="Wrench", room="Study")
        await self.drop(self.bob)
        self.assertEqual(self.ann.types().count("GAME_WON"), 1)
        self.assertEqual(self.ann.last("PLAYER_DISCONNECTED")["playerId"], 2)

    async def test_everyone_leaving_ends_game(self):
        for ws in self.everyone:
            await self.drop(ws)
        self.assertTrue(self.game.over)

    async def test_disconnected_player_cannot_be_messaged_privately(self):
        await self.drop(self.bob)
        await self.send(self.ann, "CHAT_MESSAGE", recipientId=2, text="hi")
        self.assertEqual(self.error(self.ann), "Recipient is disconnected.")


if __name__ == "__main__":
    unittest.main()
