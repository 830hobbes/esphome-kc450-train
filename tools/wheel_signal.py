"""Estimate signed apparent wheel frequency from a timed grayscale camera batch.

Positive is clockwise in the image. Sampling can alias a fast wheel into
the opposite direction. This module does not assign physical RPM.
"""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Peak:
    hz: float
    fraction: float
    amplitude: float


def wheel_signal(frames, x, y, radius):
    """Project brightness on a narrow ring onto its first angular harmonic."""
    h, w = frames.shape[1:]
    yy, xx = np.ogrid[:h, :w]
    z = (xx - x) + 1j * (yy - y)
    ring = (abs(z) > radius * .69) & (abs(z) < radius * 1.13)
    if ring.sum() < 25 or min(x, y, w-x, h-y) < radius*1.13:
        raise ValueError("Wheel outside frame or too small")
    return frames[:, ring] @ (z[ring] / abs(z[ring]))


def peak(t, values, fps):
    """Fit rotating signals using actual frame times within the sampling band."""
    t = t - t[0]
    signal = values - values.mean()
    hz = np.arange(-fps/2, fps/2, .05)
    power = abs(np.exp(-2j*np.pi*np.outer(hz, t)) @ signal)**2
    i = int(power.argmax())
    total = len(t) * np.sum(abs(signal)**2)
    return Peak(float(hz[i]) if total else 0., float(power[i]/total) if total else 0.,
                float(np.mean(abs(signal))))


def paired_windows(t, left, right, start, end, fps):
    """Keep both peaks and agreement flags so weak signals remain auditable."""
    for center in np.arange(start+.4, end-.39, .4):
        active = (t >= center-.4) & (t < center+.4)
        times = t[active]
        if len(times) < .65*fps or np.max(np.diff(times)) > 2.8/fps:
            continue
        a, b = (peak(times, signal[active], fps) for signal in (left, right))
        agree = (abs(a.hz-b.hz) <= .5 and min(a.fraction,b.fraction) >= .16
                 and max(a.fraction,b.fraction) >= .35 and abs(a.hz) > 1.4)
        yield center, a, b, agree


def summarize(t, frames, wheels, start, end):
    fps = (len(t)-1)/(t[-1]-t[0])
    if not 14 < fps < 100 or np.min(np.diff(t)) <= 0:
        raise ValueError("Invalid frame timing")
    signals = [wheel_signal(frames, *wheel) for wheel in wheels]
    windows = list(paired_windows(t, *signals, start, end, fps))
    readings = [(a.hz+b.hz)/2 for _,a,b,agree in windows if agree]
    result = None
    if len(readings) >= 2:
        middle = float(np.median(readings))
        if np.count_nonzero(np.abs(np.array(readings)-middle) <= .5) >= max(2,len(windows)//2):
            result = middle
    return fps, windows, result
