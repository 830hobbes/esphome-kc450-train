import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import math
import unittest

import paired_survey as survey


def synthetic(t, speed):
    frame = bytearray(320*240)
    for x,y,r in [(139,190,13),(210,184,13)]:
        u = round(x+r*math.cos(2*math.pi*speed*t))
        v = round(y+r*math.sin(2*math.pi*speed*t))
        for j in range(v-1,v+2):
            frame[320*j+u-1:320*j+u+2] = b'\xff'*3
    return bytes(frame)


class PairedTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args=SimpleNamespace(left=(139,190,13),right=(210,184,13),led=(171,140))

    def test_analyzer(self):
        for fps,expected in [(30,7.3),(60,-22.7)]:
            batch=[(i/fps,synthetic(i/fps,-22.7 if 0<i/fps<3.4 else 0)) for i in range(-2*fps,7*fps)]
            before,run,after=survey.analyze(batch,0,3.4,self.args,2)
            self.assertIsNone(before['peak'])
            self.assertIsNone(after['peak'])
            self.assertAlmostEqual(run['peak'],expected,delta=.1)

    async def trial(self, bright):
        train=AsyncMock()
        async def fake_capture(batch, duration):
            if duration == 0 or duration > 5:
                batch.append((duration,bytes([255 if duration == 0 or bright else 80])*76800))
            else:
                raise RuntimeError('Simulated camera failure')
        with patch.object(survey,'collect',fake_capture), patch.object(asyncio,'sleep',AsyncMock()):
            if bright:
                result=await survey.trial(train,4,self.args,AsyncMock(spec=asyncio.Event))
                self.assertIn('skipped',result)
            else:
                with self.assertRaisesRegex(RuntimeError,'camera failure'):
                    await survey.trial(train,4,self.args,AsyncMock(spec=asyncio.Event))
        return [call.args[0] for call in train.command.await_args_list]

    async def test_led(self):
        self.assertEqual(await self.trial(True),['connect'])

    async def test_camera_loss(self):
        self.assertEqual(await self.trial(False),['connect','set_speed','emergency_stop'])


if __name__=='__main__':
    unittest.main()
