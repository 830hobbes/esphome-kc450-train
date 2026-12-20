"""Reduce the dual wheel measurements from paired_survey to a reviewable CSV.

Use only after establishing the sign and the speed bound by varying the camera
frame rate. At one frame rate an aliased wheel has no unique physical speed.
"""
import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np


def estimate(record, forward_sign, maximum):
    """Fit both wheels using sample times, including frequencies above Nyquist.

    For each 800 ms window check the strongest component on each wheel separately.
    A lone peak or a rate that changes substantially during a run is inconclusive.
    """
    if 'skipped' in record:
        return 'skipped', [], None
    if record['before']['peak'] is not None or record['after']['peak'] is not None:
        return 'check rest', [], None
    run = record['run']
    t = np.asarray(run['times'])
    raw = np.asarray(run['phase'])
    phase = raw[:, :, 0] + 1j * raw[:, :, 1]
    sign = -forward_sign if record.get('reverse') else forward_sign
    rates = np.arange(1.5, maximum + .001, .05)
    matches = []
    last_match = 0.
    for center, *_ in run['windows']:
        active = abs(t - center) < .4
        times = t[active]
        values = phase[:, active]
        values -= values.mean(axis=1, keepdims=True)
        total = (abs(values)**2).sum(axis=1) * len(times)
        if min(total) <= 0:
            continue
        oscillators = np.exp(-2j * np.pi * sign * np.outer(rates, times))
        power = abs(oscillators @ values.T)**2 / total
        left, right = rates[power.argmax(axis=0)]
        best = power.prod(axis=1).argmax()
        # A peak at either edge of the search is not resolved.
        if best in (0, len(rates) - 1):
            continue
        if abs(left - right) <= .5 and min(power[best]) >= .13 and max(power[best]) >= .25:
            matches.append(float(rates[best]))
            last_match = center
    if len(matches) < 2:
        return 'no lock', matches, None
    if last_match < run['end'] - 1.6:
        return 'early only', matches, None
    middle = float(np.median(matches))
    consistent = [x for x in matches if abs(x - middle) <= .5]
    if len(consistent) < max(2, len(matches) - 1) or max(matches) - min(matches) > 1.5:
        return 'unstable', matches, None
    return 'tracked', matches, float(np.median(consistent))


def write_csv(files, output, forward_sign, maximum):
    writer = csv.writer(output, lineterminator='\n')
    writer.writerow(['batch', 'throttle', 'direction', 'expected_cmd', 'reissued', 'status',
                     'apparent_hz', 'estimated_turns_s', 'matched_windows_turns_s', 'tx_log'])
    for batch, path in enumerate(files, 1):
        with path.open() as stream:
            for line in stream:
                record = json.loads(line)
                status, matches, speed = estimate(record, forward_sign, maximum)
                apparent = record.get('run', {}).get('peak')
                direction = 'reverse' if record.get('reverse') else 'forward'
                if status == 'skipped' and 'reverse' not in record:
                    direction = ''
                tx = ' '.join(cmd for _, cmd in record.get('tx', []))
                writer.writerow([batch, record['target'], direction,
                                 record.get('command', ''), int(record.get('repeated', False)), status,
                                 '' if apparent is None else f'{apparent:.2f}',
                                 '' if speed is None else f'{speed:.2f}',
                                 ' '.join(f'{x:.2f}' for x in matches), tx])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--forward-sign', type=int, choices=(-1, 1), required=True,
                        help='clockwise is positive in the image')
    parser.add_argument('--maximum', type=float, required=True,
                        help='upper bound for the fitted wheel rotation rate, in turns/s')
    parser.add_argument('files', type=Path, nargs='+')
    args = parser.parse_args()
    if not 1.5 < args.maximum <= 100:
        parser.error('expected a maximum above 1.5 and at most 100 turns/s')
    write_csv(args.files, sys.stdout, args.forward_sign, args.maximum)
