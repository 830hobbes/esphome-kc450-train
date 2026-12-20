import unittest
import numpy as np

from bench_results import estimate


def record(fps, left, right, reverse=False):
    times = np.arange(-fps, 5*fps)/fps
    z = np.exp(2j*np.pi*np.outer([left, right], times))
    return dict(before={'peak': None}, after={'peak': None}, reverse=reverse,
                run=dict(times=times, phase=np.stack((z.real, z.imag), axis=-1), end=3.35,
                         windows=[[c] for c in (.75, 1.15, 1.55, 1.95, 2.35, 2.75)]))


class TestFit(unittest.TestCase):
    def test_alias_both_directions(self):
        for fps in (30, 40, 60):
            for hz in (-22.7, 22.7, -17.4, 17.4):
                trial = record(fps, hz, hz, hz > 0)
                status, matches, speed = estimate(trial, -1, 32)
                self.assertEqual(status, 'tracked')
                self.assertEqual(len(matches), 6)
                self.assertAlmostEqual(speed, abs(hz), delta=.05)

    def test_no_level(self):
        for trial in (record(40, 0, 0), record(40, -17.4, -22.7),
                      record(40, -17.4, 0), {'skipped': 'LED did not change'}):
            self.assertIsNone(estimate(trial, -1, 32)[2])

    def test_motion_after_stop(self):
        trial = record(40, -22, -22)
        trial['after']['peak'] = 15
        self.assertEqual(estimate(trial, -1, 32)[0], 'check rest')

    def test_short_burst_during_ramp(self):
        trial = record(40, -22, -22)
        trial['run']['phase'][:, trial['run']['times'] > 1.4] = 0
        self.assertEqual(estimate(trial, -1, 32)[0], 'early only')


if __name__ == '__main__':
    unittest.main()
