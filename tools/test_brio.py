import csv
import io
import math
import unittest
from unittest.mock import patch, AsyncMock

import brio_sweep as app


def clip(rpm, seconds=2):
    output = []
    for i in range(int(seconds*app.FPS)):
        t = i/app.FPS
        image = bytearray([35])*app.SIZE
        for center in (70, 190):
            a = t*rpm*math.pi/30 + center
            x = round(center + 33*math.cos(a))
            y = round(100 + 32*math.sin(a))
            for row in range(y-3,y+4):
                p = row*app.W + x
                image[p-3:p+4] = b'\xe0'*7
        image[900:920] = b'\xff'*20
        output.append((t,bytes(image)))
    return output


class BrioTest(unittest.IsolatedAsyncioTestCase):
    def test_rotation(self):
        model = None
        for speed in (0, 30, 97, 387, -123, 0):
            observed, model = app.measure(clip(speed), model)
            self.assertAlmostEqual(observed, speed, delta=1)

    def test_bright_background_and_dim_marks(self):
        for brightness in (224, 125, 90):
            batch = []
            for t, frame in clip(90):
                image = bytearray(frame.replace(bytes([224]), bytes([brightness])))
                image[:app.W*48] = bytes([250])*(app.W*48)
                batch.append((t, bytes(image)))
            self.assertTrue(app.highlights(batch[0][1]))
            self.assertAlmostEqual(app.measure(batch)[0], 90, delta=1)

    def test_blank_scene(self):
        for brightness in (0, 125, 255):
            self.assertEqual(app.highlights(bytes([brightness])*app.SIZE), [])

    def test_bad_frames(self):
        batch = clip(120)
        self.assertIsNone(app.measure(batch, (10+10j,12))[0])
        self.assertAlmostEqual(app.measure(batch[::2])[0], 120, delta=1)
        with self.assertRaisesRegex(app.TimingError, "10.0 fps"):
            app.measure(batch[::3])
        with self.assertRaises(app.TimingError):
            app.measure(batch[:4]+batch[9:])

    async def test_frame_timestamps(self):
        proc = AsyncMock()
        proc.stdout.readexactly.return_value = bytes(app.SIZE)
        proc.stderr.readline.side_effect = [b'Input stream', b'[Parsed_showinfo_2] n: 5 pts_time:0.166667 fmt:gray']
        timestamp, _ = await app.read_frame(proc)
        self.assertEqual(timestamp, .166667)

    async def test_stall(self):
        train = AsyncMock()
        data = io.StringIO()
        async def read(proc, seconds):
            if seconds == 2:
                return next(clips)
        clips = iter([clip(75),clip(0),clip(0)])
        with patch.object(app,'frames',read), patch.object(app,'settle',AsyncMock()):
            result = await app.sweep(train,None,data,1,100)
        self.assertIn('retry',result)
        self.assertEqual([c.args[0] for c in train.command.await_args_list],
                         ['connect','set_speed','set_speed','emergency_stop','connect','set_speed'])
        self.assertEqual([r['throttle'] for r in csv.DictReader(io.StringIO(data.getvalue()))],['1','2','2'])


if __name__ == '__main__':
    unittest.main()
