"""Shared test setup: puts the project folder on the import path, and stands in a
minimal `websockets` module when the real package isn't installed, so the game
logic can be tested without it."""
import os
import sys
import types

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

try:
    import websockets  # noqa: F401
    REAL_WEBSOCKETS = True
except ImportError:
    REAL_WEBSOCKETS = False
    stub = types.ModuleType("websockets")

    class ConnectionClosed(Exception):
        pass

    def _unavailable(*_args, **_kwargs):
        raise OSError("websockets is not installed")

    stub.ConnectionClosed = ConnectionClosed
    stub.connect = _unavailable
    stub.serve = _unavailable
    sys.modules["websockets"] = stub

from player import Player  # noqa: E402


def make_player(player_id, name, character, location=None, cards=None):
    player = Player(player_id, name)
    player.character = character
    player.location = location
    player.cards = list(cards or [])
    return player
