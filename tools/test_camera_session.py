"""Exercise the camera session with generated frames, never a camera."""
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

import camera_session as camera

FAKE = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-re', '-f', 'lavfi',
        '-i', 'testsrc=size=320x240:rate=30', '-pix_fmt', 'gray', '-f', 'rawvideo', 'pipe:1']


class CameraTests(unittest.TestCase):
    def test_explicit_two_hour_session(self):
        self.assertEqual(camera.parse_args(['--share']).minutes, 10)
        args = camera.parse_args(['--share', '--fast', '--minutes', '120'])
        self.assertEqual(args.minutes * 60, 7200)
        for minutes in ('0', '121'):
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                camera.parse_args(['--share', '--minutes', minutes])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.other = self.base / 'keep.txt'
        self.other.write_text('untouched')

    def check_closed(self, session):
        self.assertIsNotNone(session.proc.poll())
        self.assertFalse(session.frames)
        self.assertFalse(session.path.exists())
        self.assertEqual(self.other.read_text(), 'untouched')
        with self.assertRaises(RuntimeError):
            camera.read_recent(self.base)

    def test_read_and_stop(self):
        def display(session):
            for _ in range(50):
                if len(session.recent()) >= 5:
                    break
                time.sleep(.05)
            self.assertEqual(session.path.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(session.path.stat().st_mode & 0o777, 0o600)
            batch = camera.read_recent(self.base)
            self.assertGreater(len(batch), 1)
            self.assertEqual(len(batch[-1][1]), camera.SIZE)
            self.assertNotEqual(batch[-1][1], batch[0][1])
            session.stop.set()
        session = camera.Session(self.base, 5)
        session.run(FAKE, display)
        self.check_closed(session)

    def test_expiry_stalled_camera_and_ui(self):
        def display(session):
            self.assertTrue(session.stop.wait(2))
            session.proc.wait(timeout=2)
        session = camera.Session(self.base, .25)
        session.run([sys.executable, '-c', 'import time; time.sleep(20)'], display)
        self.check_closed(session)

    def test_failure(self):
        session = camera.Session(self.base, 5)
        with self.assertRaisesRegex(RuntimeError, 'stream ended'):
            session.run([sys.executable,'-c','pass'], lambda s:s.stop.wait(2))
        self.check_closed(session)

    def test_preserve_unrelated_file(self):
        def display(s):
            (s.path.parent / 'untouched').write_text('test')
        session = camera.Session(self.base, 5)
        session.run([sys.executable, '-c', 'import time; time.sleep(2)'], display)
        self.check_closed(session)
        self.assertEqual((session.path.parent / 'untouched').read_text(), 'test')


if __name__ == '__main__':
    unittest.main()
