import unittest
import numpy as np
from wheel_signal import summarize


class TestSignal(unittest.TestCase):
    def simulate(self, fps, frequencies):
        t = np.arange(fps*3)/fps
        frames = np.full((len(t),64,128),30,dtype=np.uint8)
        wheels = [(32,32,15), (96,32,15)]
        for (x,y,r), f in zip(wheels, frequencies):
            for index, angle in enumerate(t * 2*np.pi*f):
                u, v = round(x+r*np.cos(angle)),round(y+r*np.sin(angle))
                frames[index,v-1:v+2,u-1:u+2]=220
        return summarize(t, frames, wheels, .2, 2.9)[2]

    def test_alias(self):
        self.assertAlmostEqual(self.simulate(30,[-22.7]*2), 7.3, delta=.1)
        self.assertAlmostEqual(self.simulate(60,[-22.7]*2), -22.7, delta=.1)

    def test_static(self):
        self.assertIsNone(self.simulate(30,[0,0]))

    def test_disagree(self):
        self.assertIsNone(self.simulate(60,[7,12]))


if __name__ == '__main__':
    unittest.main()
