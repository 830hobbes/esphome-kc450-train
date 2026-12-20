"""Exercise the real loopback server with a simulated train."""
import asyncio
import csv
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.request

from websockets.asyncio.client import connect
import throttle_test as app


class SurveyTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.origin = f"http://127.0.0.1:{port}"
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(app, "ROOT", self.folder))
        self.commands = []
        async def command(train, name, **data):
            self.commands.append((name, data))
        self.enterContext(patch.object(app.Train, "command", command))
        survey = app.survey
        async def fast(*args):
            await survey(*args, pairing=.005, delay=.005, idle=.5)
        self.enterContext(patch.object(app, "survey", fast))
        args = SimpleNamespace(demo=True, first=1, port=port)
        self.server = asyncio.create_task(app.main(args))
        self.addAsyncCleanup(self.shutdown)
        for _ in range(50):
            try:
                self.ws = await self.enterAsyncContext(connect(
                    f"ws://127.0.0.1:{port}/ws", origin=self.origin))
                break
            except ConnectionRefusedError:
                await asyncio.sleep(.01)
        self.assertTrue(json.loads(await self.ws.recv())["demo"])
        self.assertFalse(self.commands)
        await self.ws.send("start")

    async def shutdown(self):
        self.server.cancel()
        await asyncio.gather(self.server, return_exceptions=True)

    async def test_all(self):
        def page():
            with urllib.request.urlopen(self.origin) as response:
                return response.read()
        self.assertIn(b"Emergency stop", await asyncio.to_thread(page))
        async for raw in self.ws:
            msg = json.loads(raw)
            if msg.get("ready"):
                n = msg["current"]
                await self.ws.send(f"{n}:{app.RATINGS[n%4]}")
                await self.ws.send(f"{n}:off")
            if msg.get("done"):
                self.assertIn("Complete", msg["status"])
        self.assertEqual(self.commands, [("connect", {})] + [
            ("set_speed", dict(speed=i, reverse=False)) for i in range(1, 101)
        ] + [("emergency_stop", {})])
        with next(self.folder.rglob("*.csv")).open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["rating"] for r in rows], [app.RATINGS[i%4] for i in range(1,101)])
        self.assertEqual(rows[-1]["forward_command"], "0xC9")

    async def test_stop(self):
        await self.ws.send("stop")
        await self.ws.wait_closed()
        self.assertEqual(self.commands, [("connect", {}), ("emergency_stop", {})])

    async def next_ready(self):
        async for raw in self.ws:
            msg = json.loads(raw)
            if msg.get("ready"):
                return msg["current"]
        self.fail("Survey ended before next rating")

    async def test_retry_two(self):
        self.assertEqual(await self.next_ready(), 1)
        await self.ws.send("1:faster")
        self.assertEqual(await self.next_ready(), 2)
        await self.ws.send("2:reconnect")
        await self.ws.send("2:off")
        self.assertEqual(await self.next_ready(), 2)
        self.assertEqual(self.commands[-3:], [
            ("emergency_stop", {}), ("connect", {}), ("set_speed", dict(speed=2, reverse=False))])
        await self.ws.send("2:slower")
        self.assertEqual(await self.next_ready(), 3)
        await self.ws.send("stop")
        await self.ws.wait_closed()
        with next(self.folder.rglob("*.csv")).open() as f:
            self.assertEqual([(r["throttle"], r["rating"], r["reconnects"]) for r in csv.DictReader(f)],
                             [("1", "faster", "0"), ("2", "slower", "1")])

    async def test_stop_during_retry(self):
        self.assertEqual(await self.next_ready(), 1)
        await self.ws.send("1:reconnect")
        await self.ws.send("stop")
        await self.ws.wait_closed()
        self.assertEqual([name for name, _ in self.commands],
                         ["connect", "set_speed", "emergency_stop", "emergency_stop"])

    async def test_timeout(self):
        await asyncio.wait_for(self.ws.wait_closed(), 3)
        self.assertEqual(self.commands[-1][0], "emergency_stop")

    async def test_browser_exit(self):
        while not json.loads(await self.ws.recv()).get("ready"):
            pass
        await self.ws.close()
        await asyncio.sleep(.05)
        self.assertEqual(self.commands[-1][0], "emergency_stop")


if __name__ == "__main__":
    unittest.main(buffer=True)
