"""Tests for network_client.py: queueing and polling without a server, then a real
round trip against a local websockets server (when websockets is installed)."""
import asyncio
import json
import time
import unittest
from concurrent.futures import Future

from tests import support
from network_client import NetworkClient


class Recorder:
    def __init__(self):
        self.messages = []
        self.statuses = []

    def client(self, uri="ws://localhost:1"):
        return NetworkClient(uri, "Ann", self.messages.append, self.statuses.append)


class OfflineTests(unittest.TestCase):
    def test_send_before_connecting_raises(self):
        client = Recorder().client()
        with self.assertRaises(RuntimeError):
            client.send("END_TURN")

    def test_close_before_connecting_does_nothing(self):
        Recorder().client().close()

    def test_poll_routes_messages_and_statuses_in_order(self):
        rec = Recorder()
        client = rec.client()
        client._events.put(("status", "Connected"))
        client._events.put(("message", {"type": "WELCOME", "data": {}}))
        client._events.put(("status", "Disconnected"))
        client.poll()
        self.assertEqual(rec.messages, [{"type": "WELCOME", "data": {}}])
        self.assertEqual(rec.statuses, ["Connected", "Disconnected"])
        client.poll()  # queue is empty now
        self.assertEqual(len(rec.messages), 1)

    def test_default_status_handler(self):
        client = NetworkClient("ws://x", "Ann", lambda m: None)
        client._events.put(("status", "ignored"))
        client.poll()  # must not raise

    def test_report_send_error(self):
        rec = Recorder()
        client = rec.client()
        failed = Future()
        failed.set_exception(RuntimeError("boom"))
        client._report_send_error(failed)
        ok = Future()
        ok.set_result(None)
        client._report_send_error(ok)
        cancelled = Future()
        cancelled.cancel()
        client._report_send_error(cancelled)
        client.poll()
        self.assertEqual(rec.statuses, ["Failed to send message: boom"])

    def test_cannot_start_twice(self):
        client = Recorder().client()

        class AliveThread:
            def is_alive(self):
                return True

        client._thread = AliveThread()
        with self.assertRaises(RuntimeError):
            client.start()


@unittest.skipUnless(support.REAL_WEBSOCKETS, "needs the websockets package")
class LiveServerTests(unittest.IsolatedAsyncioTestCase):
    """A tiny echo-style server: records what it receives, replies to PING with PONG,
    and sends one malformed message on connect."""

    async def asyncSetUp(self):
        import websockets
        self.received = []

        async def handler(websocket):
            await websocket.send("not json")
            async for raw in websocket:
                message = json.loads(raw)
                self.received.append(message)
                if message["type"] == "PING":
                    await websocket.send(json.dumps({"type": "PONG", "data": {"n": 1}}))
                elif message["type"] == "BYE":
                    await websocket.close()

        self.server = await websockets.serve(handler, "localhost", 0)
        port = self.server.sockets[0].getsockname()[1]
        self.rec = Recorder()
        self.client = self.rec.client(f"ws://localhost:{port}")

    async def asyncTearDown(self):
        self.client.close()
        self.server.close()
        await self.server.wait_closed()

    async def wait_for(self, condition, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.client.poll()
            if condition():
                return
            await asyncio.sleep(0.02)
        self.fail("timed out waiting for the client")

    async def test_connects_says_hello_and_exchanges_messages(self):
        self.client.start()
        await self.wait_for(lambda: self.received)
        self.assertEqual(self.received[0], {"type": "HELLO", "data": {"name": "Ann"}})
        self.assertTrue(self.rec.statuses[0].startswith("Connected to ws://localhost:"))
        # the malformed message becomes a status, not a crash
        await self.wait_for(lambda: any("invalid server message" in s for s in self.rec.statuses))

        self.client.send("PING", x=1)
        await self.wait_for(lambda: self.rec.messages)
        self.assertEqual(self.received[-1], {"type": "PING", "data": {"x": 1}})
        self.assertEqual(self.rec.messages, [{"type": "PONG", "data": {"n": 1}}])

    async def test_reports_disconnect_when_server_closes(self):
        self.client.start()
        await self.wait_for(lambda: self.received)
        self.client.send("BYE")
        await self.wait_for(lambda: "Disconnected from the game server." in self.rec.statuses)
        with self.assertRaises(RuntimeError):
            self.client.send("PING")

    async def test_unreachable_server_reports_status(self):
        client = self.rec.client("ws://localhost:1")
        client.start()
        deadline = time.monotonic() + 5
        while "Disconnected from the game server." not in self.rec.statuses:
            self.assertLess(time.monotonic(), deadline, "no disconnect status")
            client.poll()
            await asyncio.sleep(0.02)
        self.assertTrue(any(s.startswith("Connection closed") for s in self.rec.statuses))


if __name__ == "__main__":
    unittest.main()
