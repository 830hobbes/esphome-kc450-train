"""Local, user-paced KC450 forward throttle survey."""
import argparse
import asyncio
import csv
from datetime import datetime, timezone
from http import HTTPStatus
import json
import socket
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

ROOT = Path(__file__).resolve().parents[1]
RATINGS = ("faster", "slower", "same", "off")


class Train:
    def __init__(self, args):
        self.args = args
        self.client = None
        self.services = {}

    async def open(self):
        if self.args.demo:
            return
        import yaml
        from aioesphomeapi import APIClient

        key = yaml.safe_load((ROOT / ".build/secrets.yaml").read_text())["api_encryption_key"]
        self.client = APIClient(self.args.host, 6053, noise_psk=key, expected_name=self.args.node)
        await self.client.connect(login=True)
        _, services = await self.client.list_entities_services()
        actions = {s.name: s for s in services}
        self.services = {k: actions["kc450_" + k] for k in ("connect", "set_speed", "emergency_stop")}

    async def command(self, name, **data):
        if self.args.demo:
            print("Demo", name, data)
            return
        await asyncio.wait_for(self.client.execute_service(
            self.services[name], {"train_id": self.args.train_id, **data}), 3)

    async def close(self):
        if self.client:
            await self.client.disconnect()


class Stopped(Exception):
    pass


async def receive(ws):
    message = await ws.recv()
    if message == "stop":
        raise Stopped
    return message


async def settle(ws, seconds):
    # Keep listening for emergency stop or browser exit during the delay.
    try:
        async with asyncio.timeout(seconds):
            while True:
                await receive(ws)
    except TimeoutError:
        pass


def valid_readings(values, wheel=False):
    limits = [(-100, 10), (0, 5100), (0, 100)]
    if wheel:
        limits.insert(0, (-3000, 3000))
    if not isinstance(values, list) or len(values) != len(limits):
        return False
    # The optional microphone contributes either both readings or neither.
    if values[-3:-1] == [None, None]:
        values = values[:-3] + values[-1:]
        limits = limits[:-3] + limits[-1:]
    return all(type(x) in (int, float) and lo <= x <= hi
               for x, (lo, hi) in zip(values, limits))


async def survey(ws, train, output, first, pairing=3.5, delay=1.0, idle=45):
    writer = csv.writer(output)
    writer.writerow(["utc", "previous_throttle", "throttle", "forward_command", "rating", "reconnects",
                     "level_dbfs", "peak_hz", "frame_change_pct"])
    output.flush()
    await ws.send(json.dumps({"status": "Pairing…"}))
    await train.command("connect")
    await settle(ws, pairing)
    if first > 1:
        await ws.send(json.dumps({"status": "Listen to the reference throttle", "current": first - 1}))
        await train.command("set_speed", speed=first - 1, reverse=False)
        await settle(ws, 1.5 + 2 * delay)
    n = first
    reconnects = 0
    while n <= 100:
        await train.command("set_speed", speed=n, reverse=False)
        await ws.send(json.dumps({"current": n, "status": "Let the wheels settle…"}))
        # Pairing resets the firmware ramp to zero (15 ms per throttle step).
        await settle(ws, delay + (0.015 * n if reconnects else 0))
        await ws.send(json.dumps({"current": n, "ready": True, "status": f"Compare with throttle {n-1}"}))
        async with asyncio.timeout(idle):
            while True:
                message = await receive(ws)
                if not isinstance(message, str):
                    continue
                step, _, body = message.partition(":")
                action, _, metrics = body.partition(":")
                reply = f"{step}:{action}"
                if reply in (f"{n}:{r}" for r in (*RATINGS, "reconnect")):
                    break
        rating = reply.split(":")[1]
        if rating == "reconnect":
            reconnects += 1
            await ws.send(json.dumps({"current": n, "status": f"Pairing again, then retrying throttle {n}…"}))
            await train.command("emergency_stop")
            await settle(ws, 0.25)
            await train.command("connect")
            await settle(ws, pairing)
            continue
        values = ["", "", ""]
        if metrics:
            try:
                data = json.loads(metrics)
                if valid_readings(data):
                    values = data
            except ValueError:
                pass
        writer.writerow([datetime.now(timezone.utc).isoformat(), n - 1, n, f"0x{2*n+1:02X}", rating, reconnects, *values])
        output.flush()
        print(f"{n:3}  {rating}", flush=True)
        n += 1
        reconnects = 0


async def automatic(ws, train, output, first, pairing=3.5, delay=1.0):
    writer = csv.writer(output)
    writer.writerow(["utc", "throttle", "forward_command", "retry", "rpm_clockwise",
                     "level_dbfs", "peak_hz", "frame_change_pct"])
    output.flush()
    direction = 0
    for n in range(first, 101):
        for retry in range(2):
            if n == first or retry:
                await ws.send(json.dumps({"status": "Retrying pairing…" if retry else "Pairing…", "current": n}))
                if retry:
                    await train.command("emergency_stop")
                    await settle(ws, .25)
                await train.command("connect")
                await settle(ws, pairing)
            await train.command("set_speed", speed=n, reverse=False)
            await ws.send(json.dumps({"current": n, "status": "Letting the wheel settle…"}))
            await settle(ws, delay + (.015*n if retry or n == first else 0))
            await ws.send(json.dumps({"current": n, "measure": True, "status": "Measuring wheel rotation…"}))
            message = await asyncio.wait_for(receive(ws), 3)
            step, _, raw = message.partition(":")
            values = json.loads(raw)
            if step != str(n) or not valid_readings(values, wheel=True):
                return "Invalid measurement"
            rpm = values[0]
            writer.writerow([datetime.now(timezone.utc).isoformat(), n, f"0x{2*n+1:02X}", retry, *values])
            output.flush()
            print(f"Throttle {n}, retry {retry}, estimated {rpm} RPM", flush=True)
            if rpm:
                if direction * rpm < 0:
                    return f"Direction changed or camera undersampled at {n}"
                direction = 1 if rpm > 0 else -1
                break
        else:
            return f"No rotation at {n} after pairing retry"
    return "Complete"


async def run(ws, args, auto=False):
    train = Train(args)
    prefix = "demo" if args.demo else "throttle"
    if auto:
        prefix += "-wheel"
    path = ROOT / ".build" / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}.csv"
    status = "Complete"
    armed = False
    try:
        path.parent.mkdir(exist_ok=True)
        with path.open("x", newline="") as output:
            await ws.send(json.dumps({"status": "Connecting…", "file": str(path.relative_to(ROOT))}))
            print("Saving", path, flush=True)
            await asyncio.wait_for(train.open(), 12)
            armed = True
            if auto:
                status = await automatic(ws, train, output, args.first)
            else:
                await survey(ws, train, output, args.first)
    except (Stopped, ConnectionClosed):
        status = "Ended early"
    except TimeoutError:
        status = "Timed out"
    except Exception as exc:
        status = f"Test failed ({type(exc).__name__})"
    finally:
        if armed:
            try:
                await train.command("emergency_stop")
                status += " · stop requested"
            except Exception:
                status += " · STOP FAILED — switch off the train now"
                print(status, flush=True)
        await train.close()
    await ws.send(json.dumps({"status": status, "done": True}))


async def main(args):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", args.port))
        await serve_test(args, listener)


async def serve_test(args, listener):
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    page = Path(__file__).with_suffix(".html").read_text()
    pages = {"/": page, **{"/" + name: Path(__file__).with_name(name).read_text()
                          for name in ("media.js", "wheel.js")}}
    lock = asyncio.Lock()

    def http(connection, request):
        if request.headers.get("Host") != origin[7:] or request.path not in (*pages, "/ws"):
            return connection.respond(HTTPStatus.NOT_FOUND, "Not found")
        if request.path != "/ws":
            script = request.path != "/"
            response = connection.respond(HTTPStatus.OK, pages[request.path])
            del response.headers["Content-Type"]
            response.headers["Content-Type"] = "text/javascript" if script else "text/html; charset=utf-8"
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
            return response

    async def handle(ws):
        try:
            await ws.send(json.dumps({"demo": args.demo, "first": args.first}))
            mode = await receive(ws)
            if mode not in ("start", "auto"):
                return
            if lock.locked():
                await ws.send(json.dumps({"done": True, "status": "Another test is running"}))
                return
            async with lock:
                await run(ws, args, mode == "auto")
        except (Stopped, ConnectionClosed):
            pass

    async with serve(handle, sock=listener, origins=[origin], process_request=http,
                     ping_interval=3, ping_timeout=4, max_size=128):
        print("Open", origin, "in a browser on this computer.", flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="simulate commands without connecting to ESPHome")
    parser.add_argument("--first", type=int, default=1, choices=range(1, 101), metavar="1-100")
    parser.add_argument("--host", default="clinic-hvac.local")
    parser.add_argument("--node", default="clinic-hvac")
    parser.add_argument("--train-id", default="BF:7D:35")
    parser.add_argument("--port", type=int, default=0, help="local port (default: choose a free port)")
    try:
        asyncio.run(main(parser.parse_args()))
    except KeyboardInterrupt:
        pass
