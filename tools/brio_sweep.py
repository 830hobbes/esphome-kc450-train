"""Local Brio wheel survey. No web page, saved images or audio required."""
import argparse
import asyncio
import csv
from datetime import datetime
import math
import random
import re
import statistics
import subprocess
import sys
import time
import zipfile

from throttle_test import ROOT, Train

W, H = 320, 240
FPS = 30
SIZE = W * H
# Look for contrast over the wheel's dark surface at several exposure levels.
LEVELS = [(bytes(int(i >= threshold) for i in range(256)),
           bytes(int(i < threshold-40) for i in range(256)))
          for threshold in (155, 115, 195, 235, 85)]


def mask(frame, table):
    return int.from_bytes(frame.translate(table), 'little')


def spots(bits, *, stationary=False):
    """Find small connected highlights in a mask of moving bright pixels."""
    if not stationary and bits.bit_count() > SIZE // 8:
        return []
    data = bits.to_bytes(SIZE, 'little')
    pixels = set()
    i = data.find(b'\x01')
    while i >= 0:
        pixels.add(i)
        i = data.find(b'\x01', i + 1)
    candidates = []
    while pixels:
        group = [pixels.pop()]
        for p in group:
            for q in (p-1, p+1, p-W, p+W):
                if abs(q-p) == 1 and q//W != p//W:
                    continue
                if q in pixels:
                    pixels.remove(q)
                    group.append(q)
        n = len(group)
        if 4 <= n <= 2000:
            x = sum(p % W for p in group) / n
            y = sum(p // W for p in group) / n
            candidates.append((n, complex(x,y)))
    return [point for _, point in sorted(candidates, key=lambda item: -item[0])[:8]]


def highlights(frame):
    # Require a compact bright area bracketed by darker pixels. Static walls
    # and tables may cover most of the image, unlike a moving marker.
    for bright, dark in LEVELS:
        candidates = spots(mask(frame, bright), stationary=True)
        selected = []
        for point in candidates:
            x, y = round(point.real), round(point.imag)
            # Require a dark wheel-sized neighborhood, not just four dark
            # pixels around an isolated detail in the background.
            if not (14 <= x < W-14 and 14 <= y < H-14):
                continue
            if not bright[frame[y*W+x]]:
                continue
            surround = [frame[(y+j)*W+x+i] for j in range(-14,15,2)
                        for i in range(-14,15,2) if 64 <= i*i+j*j <= 196]
            if sum(v <= frame[y*W+x]-50 for v in surround) < .8 * len(surround):
                continue
            for r in (4, 8, 16, 25):
                if not (r <= x < W-r and r <= y < H-r):
                    continue
                p = y*W+x
                if sum(dark[frame[p+d]] for d in (-r, r, -r*W, r*W)) >= 3:
                    selected.append(point)
                    break
        if selected:
            return selected
    return []


def snapshot(frame):
    path = ROOT / '.build' / 'brio-preview.png'
    path.parent.mkdir(exist_ok=True)
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo',
                    '-pix_fmt', 'gray', '-s', f'{W}x{H}', '-i', 'pipe:0',
                    '-frames:v', '1', str(path)], input=frame, check=True, timeout=5)
    print('Saved one grayscale camera frame to', path, flush=True)


def circle(a, b, c):
    u, v = b-a, c-a
    det = 2 * (u.real*v.imag - u.imag*v.real)
    if abs(det) < 30:
        return None
    center = a + 1j * (u*abs(v)**2 - v*abs(u)**2) / det
    radius = abs(a-center)
    if 8 <= radius <= 110 and radius <= center.real <= W-radius and radius <= center.imag <= H-radius:
        return center, radius


def estimate(points, times, center, radius):
    angles = []
    for t, frame in zip(times, points):
        if not frame:
            continue
        z = min(frame, key=lambda p: abs(abs(p-center)-radius)) - center
        if abs(abs(z)-radius) <= max(2.5, .15*radius):
            angles.append((t, math.atan2(z.imag, z.real)))
    if len(angles) < len(points)*.8:
        return None
    deltas = [math.remainder(b-a, 2*math.pi) for (_,a), (_,b) in zip(angles, angles[1:])]
    if max(map(abs, deltas)) > 2.6 or abs(sum(deltas)) < max(math.pi, .85*sum(map(abs,deltas))):
        return None
    timespan = angles[-1][0] - angles[0][0]
    if timespan < 1 or max(b-a for (a,_),(b,_) in zip(angles, angles[1:])) > .12:
        return None
    # Reject highlights that jump between distinct objects instead of rotating.
    velocity = sum(deltas)/timespan
    phase = angles[0][1]
    errors = []
    for (t,_), delta in zip(angles[1:], deltas):
        phase += delta
        errors.append(abs(phase - angles[0][1] - velocity*(t-angles[0][0])))
    if statistics.median(errors) > .35 or max(errors) > 1:
        return None
    return len(angles) - statistics.median(errors), round(velocity*30/math.pi, 1)


class TimingError(ValueError):
    pass


def frame_rate(batch):
    duration = batch[-1][0] - batch[0][0]
    return (len(batch)-1)/duration if duration > 0 else 0


def measure(batch, previous=None):
    times, frames = zip(*batch)
    fps = frame_rate(batch)
    if not 14 <= fps <= 36 or any(b <= a or b-a > .12 for a,b in zip(times,times[1:])):
        raise TimingError(f'Camera delivered {fps:.1f} fps. Tracking requires 14–36 fps with no gaps over 120 ms or duplicate timestamps.')
    masks = [0] * len(frames)
    for bright, low in LEVELS:
        dark = 0
        for frame in frames:
            dark |= mask(frame, low)
        for i, frame in enumerate(frames):
            masks[i] |= mask(frame, bright) & dark
    if max(m.bit_count() for m in masks) < 4:
        return 0, previous
    points = [spots(m) for m in masks]
    if previous:
        result = estimate(points, times, *previous)
        if result:
            return result[1], previous
        return None, previous
    # Sample three different frames and score candidate orbits against the entire clip.
    rng = random.Random(1)
    best = None
    for _ in range(600):
        triple = rng.sample(points, 3)
        if not all(triple):
            continue
        model = circle(*(rng.choice(group) for group in triple))
        if model:
            result = estimate(points, times, *model)
            if result and (not best or result[0] > best[0]):
                best = result[0], result[1], model
    return (best[1], best[2]) if best else (None, None)


async def read_frame(proc):
    # Match each raw frame to its FFmpeg presentation timestamp. Reading the
    # pipe in bursts can otherwise make a steady camera look too fast or slow.
    frame = await proc.stdout.readexactly(SIZE)
    while line := await proc.stderr.readline():
        if b'showinfo' in line:
            match = re.search(rb'pts_time:\s*([0-9.eE+-]+)', line)
            if match:
                return float(match[1]), frame
    raise TimingError('FFmpeg did not supply frame timestamps.')


async def frames(proc, seconds):
    data = []
    async with asyncio.timeout(seconds+2):
        while len(data) < 3 or data[-1][0]-data[0][0] < seconds-1/FPS:
            data.append(await asyncio.wait_for(read_frame(proc), .65))
            if len(data) > 2*seconds*FPS:
                raise TimingError('Camera timestamps are not advancing normally.')
    return data


async def settle(proc, seconds):
    # Drain queued video, but never let buffered frames shorten pairing or ramp time.
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        await asyncio.wait_for(read_frame(proc), .65)


async def sweep(train, proc, output, first, last):
    writer = csv.writer(output)
    writer.writerow(['local_time','throttle','forward_command','retry','rpm_clockwise','result'])
    output.flush()
    model = direction = None
    for n in range(first,last+1):
        for retry in (0,1):
            if n == first or retry:
                if retry:
                    await train.command('emergency_stop')
                    await settle(proc,.4)
                print('Pairing…', flush=True)
                await train.command('connect')
                await settle(proc,3.6)
            print(f'Throttle {n} · Ctrl+C to stop', flush=True)
            await train.command('set_speed', speed=n, reverse=False)
            await settle(proc, 1 + (.015*n if n == first or retry else 0))
            batch = await frames(proc, 2)
            rpm, model = await asyncio.to_thread(measure, batch, model)
            result = 'uncertain' if rpm is None else 'no motion detected' if not rpm else 'tracked'
            writer.writerow([datetime.now().isoformat(),n,f'0x{2*n+1:02X}',retry,rpm,result])
            output.flush()
            print(f'{result} · {rpm} RPM' if rpm else result, flush=True)
            if rpm is None:
                return 'Unable to track the mark reliably. Check lighting and framing.'
            if rpm:
                if direction and direction*rpm < 0:
                    return 'Apparent direction change or camera undersampling.'
                direction = rpm
                break
        else:
            return 'No movement confirmed after one pairing retry.'
    return 'Sweep complete.'


async def diagnostic(train, proc):
    print('Pairing for a single throttle 1 test…', flush=True)
    before = await frames(proc, 1)
    await train.command('connect')
    # Keep the status LED transition and preserve real pairing time even
    # when the camera pipe contains buffered frames.
    pairing = []
    until = time.monotonic() + 3.6
    while time.monotonic() < until:
        pairing.append(await asyncio.wait_for(read_frame(proc), .65))
    still = await frames(proc, .5)
    print('Throttle 1 for three seconds · Ctrl+C to stop', flush=True)
    await train.command('set_speed', speed=1, reverse=False)
    drive = await asyncio.wait_for(frames(proc, 3), 3.6)
    return {'before': before, 'pairing': pairing, 'still': still, 'throttle1': drive}


def save_diagnostic(path, clips, events):
    # Keep the original timestamps so the same samples can be reprocessed offline.
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        archive.writestr('transmitter.log', '\n'.join(events))
        for name, batch in clips.items():
            archive.writestr(name + '.gray', b''.join(frame for _, frame in batch))
            archive.writestr(name + '.txt', '\n'.join(str(t) for t, _ in batch))
    print('Diagnostic saved to', path, flush=True)


async def main(args):
    if not 1 <= args.first <= args.last <= 100:
        sys.exit('Require 1 <= first <= last <= 100.')
    proc = await asyncio.create_subprocess_exec(
        'ffmpeg','-nostdin','-nostats','-loglevel','info','-f','v4l2','-framerate',str(FPS),
        '-video_size','640x480','-i',args.camera,'-vf',f'scale={W}:{H},format=gray,showinfo=checksum=0',
        '-fps_mode','passthrough','-f','rawvideo','pipe:1',stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE)
    train = Train(args)
    try:
        print('Checking stationary wheel. Keep the camera still.',flush=True)
        await asyncio.wait_for(read_frame(proc), 8)
        await settle(proc,1.5)
        if getattr(args, 'snapshot', False):
            _, frame = await asyncio.wait_for(read_frame(proc), 2)
            await asyncio.to_thread(snapshot, frame)
            print(f'Brightness range {min(frame)}–{max(frame)} of 255. Candidate marks: {len(highlights(frame))}.')
            return
        baseline = await frames(proc,1.5)
        frame = baseline[-1][1]
        marks = highlights(frame)
        print(f'Camera {frame_rate(baseline):.1f} fps. Candidate marks: {len(marks)}.', flush=True)
        if measure(baseline)[0] != 0:
            sys.exit('Motion or exposure changes at rest. Hold the camera steady and retry.')
        if not marks:
            sys.exit('No compact bright mark against a dark wheel. Use --snapshot to inspect the view.')
        diagnose = getattr(args, 'diagnose', False)
        if not args.live and not diagnose:
            print('Camera check passed. No motor commands sent.')
            return
        path = ROOT / '.build' / f'throttle-brio-{datetime.now():%Y%m%d-%H%M%S-%f}.csv'
        path.parent.mkdir(exist_ok=True)
        await asyncio.wait_for(train.open(),12)
        events = []
        if diagnose and train.client:
            from aioesphomeapi import LogLevel
            def on_log(msg):
                line = msg.message.decode(errors='replace')
                if '[kc450_train:' in line or '[esp32_ble_beacon:' in line:
                    clean = re.sub(r'\x1b\[[0-9;]*m', '', line)
                    events.append(f'{time.monotonic():.3f} {clean}')
                    print(clean, flush=True)
            train.client.subscribe_logs(on_log, LogLevel.LOG_LEVEL_DEBUG, False)
        try:
            print('Motor starts after countdown and pairing. Keep wheels raised. Ctrl+C to stop.',flush=True)
            await settle(proc,3)
            if diagnose:
                clips = await diagnostic(train, proc)
            else:
                print('Saving',path,flush=True)
                with path.open('x',newline='') as output:
                    print(await sweep(train,proc,output,args.first,args.last))
        finally:
            try:
                await train.command('emergency_stop')
                print('Stop requested. Verify the wheel stopped.',flush=True)
            except Exception:
                print('STOP FAILED. Switch off the train now!',flush=True)
                raise
        if diagnose:
            await asyncio.sleep(.3)
            save_diagnostic(path.with_suffix('.zip'), clips, events)
    finally:
        if proc.returncode is None:
            try:
                proc.terminate()
            except ProcessLookupError:
                pass
        await proc.communicate()
        await train.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--snapshot', action='store_true', help='save one local camera preview without driving the train')
    mode.add_argument('--live', action='store_true',help='pair and run the motor')
    mode.add_argument('--diagnose', action='store_true',
                      help='run throttle 1 only and save pairing and drive video locally')
    parser.add_argument('--camera',default='/dev/video0')
    parser.add_argument('--first',type=int,default=1)
    parser.add_argument('--last',type=int,default=100)
    parser.add_argument('--host',default='192.168.50.175')
    parser.add_argument('--node',default='clinic-hvac')
    parser.add_argument('--train-id',default='BF:7D:35')
    parser.set_defaults(demo=False)
    try:
        asyncio.run(main(parser.parse_args()))
    except TimingError as error:
        sys.exit(str(error))
    except (TimeoutError,asyncio.IncompleteReadError):
        sys.exit('Camera or API stalled. Check the USB connection and transmitter.')
    except KeyboardInterrupt:
        print('Interrupted.')
