"""Short isolated trials synchronized to the Clinic HVAC beacon cycle.

Use only with the elevated test rig. Requires an active, separately authorized
camera_session, a visible status light and calibrated wheel coordinates.
"""
import argparse
import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import time

from aioesphomeapi import LogLevel
from camera_session import read_recent
from throttle_test import ROOT, Train


def led(frame, point):
    x,y = point
    return sum(sum(frame[i*320+x-3:i*320+x+3]) for i in range(y-3,y+3))/36


async def collect(batch, duration):
    end = time.monotonic()+duration
    while True:
        chunk = await asyncio.wait_for(asyncio.to_thread(read_recent), .7)
        if time.monotonic()-chunk[-1][0] > .35:
            raise RuntimeError('Stale camera frames')
        last = batch[-1][0] if batch else 0
        batch.extend(sample for sample in chunk if sample[0] > last)
        if time.monotonic() >= end:
            return
        await asyncio.sleep(.14)


def analyze(batch, start, end, args, target):
    samples = [(t-start,f) for t,f in batch if t >= start-1.8]
    params = dict(times=[t for t,_ in samples], wheels=[args.left,args.right],
                  intervals=[[-1.6,-.1,0],[max(.35,target*.015+.18),end-start,target],
                             [end-start+1.,samples[-1][0],0]])
    result = subprocess.run(['python3',str(Path(__file__).with_name('analyze_batch.py')),json.dumps(params)],
                            input=b''.join(f for _,f in samples),capture_output=True,
                            env={**os.environ, 'OPENBLAS_NUM_THREADS':'1'}, timeout=6)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace')[-500:])
    return json.loads(result.stdout)


async def trial(train, target, args, event, transmissions=None):
    reverse = getattr(args,'reverse',False)
    batch = []
    event.clear()
    await asyncio.wait_for(event.wait(),24)
    await asyncio.sleep(.3)
    await collect(batch,0)
    if max(led(f,args.led) for _,f in batch) < 170:
        raise RuntimeError('Cannot locate illuminated status LED')
    await train.command('connect')
    await collect(batch,5.10)
    recent = [led(f,args.led) for t,f in batch if t>batch[-1][0]-.65]
    if sum(x>155 for x in recent)/len(recent) > .45:
        return {'target':target,'reverse':reverse,'skipped':'LED did not change'}
    start = time.monotonic()
    try:
        async with asyncio.timeout(3.85):
            print('Reverse' if reverse else 'Forward',target,flush=True)
            await train.command('set_speed',speed=target,reverse=reverse)
            if getattr(args,'repeat',False):
                # Reissue after the transmitter's 15 ms/step ramp is complete.
                await collect(batch,.26 + target*.015)
                await train.command('set_speed',speed=target,reverse=reverse)
            await collect(batch,max(0.,3.35-(time.monotonic()-start)))
    finally:
        end = time.monotonic()
        try:
            await train.command('emergency_stop')
            print('Stop requested',flush=True)
        except Exception:
            print('STOP FAILED. Switch off train now.',flush=True)
            raise
    await collect(batch,3.3)
    before, run, after = analyze(batch,start,end,args,target)
    # Only keep command bytes and arrival times, never complete node logs.
    tx = [[round(t-start,3), cmd] for t, cmd in (transmissions or []) if t >= start]
    return dict(target=target,command=f'0x{2*target+int(not reverse):02X}',reverse=reverse,
                repeated=getattr(args,'repeat',False),before=before,run=run,after=after,tx=tx)


async def main(args):
    train = Train(args)
    event = asyncio.Event()
    transmissions = []
    def on_log(msg):
        if b'esp32_ble_beacon' in msg.message and b'Setting BLE TX power' in msg.message:
            event.set()
        if b'kc450_train' in msg.message and b'failed' in msg.message:
            print('Transmitter reported a BLE error',flush=True)
        if b'kc450_train' in msg.message:
            match = re.search(rb'TX CMD (0x[0-9A-F]{2})', msg.message)
            if match:
                transmissions.append((time.monotonic(), match[1].decode('ascii')))
    path = ROOT/'.build'/f'wheel-{datetime.now():%Y%m%d-%H%M%S-%f}.jsonl'
    print('Measurements',path,flush=True)
    await collect([],0)
    try:
        await asyncio.wait_for(train.open(),12)
        train.client.subscribe_logs(on_log,LogLevel.LOG_LEVEL_DEBUG,False)
        with path.open('x') as output:
            for target in args.live:
                transmissions.clear()
                record=await trial(train,target,args,event,transmissions)
                output.write(json.dumps(record)+'\n')
                output.flush()
                if 'skipped' in record:
                    print(target,record['skipped'],flush=True)
                    continue
                print(target,record['run']['fps'],'fps, apparent Hz',record['run']['peak'],flush=True)
                if record['tx'] and record['tx'][-1][1] != '0x00':
                    raise RuntimeError('No final zero in transmitter log. Verify power.')
                if len(record['after']['windows']) < 2:
                    raise RuntimeError('Insufficient frames after stop. Verify power.')
                if record['after']['peak'] is not None:
                    raise RuntimeError('Possible motion after stop. Verify power.')
    finally:
        await train.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',type=int,nargs='+',choices=range(1,101),metavar='THROTTLE',required=True)
    parser.add_argument('--reverse',action='store_true',help='use reverse for this batch')
    parser.add_argument('--repeat',action='store_true',help='reissue each target once after the ramp')
    parser.add_argument('--left',type=float,nargs=3,required=True,metavar=('X','Y','R'))
    parser.add_argument('--right',type=float,nargs=3,required=True,metavar=('X','Y','R'))
    parser.add_argument('--led',type=int,nargs=2,required=True,metavar=('X','Y'))
    parser.add_argument('--host',default='192.168.50.175')
    parser.add_argument('--node',default='clinic-hvac')
    parser.add_argument('--train-id',default='BF:7D:35')
    parser.set_defaults(demo=False)
    args=parser.parse_args()
    if not (3<=args.led[0]<317 and 3<=args.led[1]<237):
        parser.error('LED outside image')
    for x,y,r in [args.left,args.right]:
        if not 4<=r<=min(x,320-x,y,240-y)/1.13:
            parser.error('Wheel outside image')
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        print('Interrupted.')
