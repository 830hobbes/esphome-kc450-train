"""A user-started, time-limited Linux Brio session for this shared project."""
import argparse
from collections import deque
import os
from pathlib import Path
import select
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.build'
WIDTH, HEIGHT = 320, 240
SIZE = WIDTH * HEIGHT
DURATION = 600
MAX_MINUTES = 120
MAX_FRAMES = 120
HEADER = struct.Struct('!d')
CAMERA = '/dev/video0'


class Session:
    def __init__(self, base=BASE, duration=DURATION):
        self.base = base
        self.duration = duration
        self.stop = threading.Event()
        self.frames = deque(maxlen=MAX_FRAMES)
        self.lock = threading.Lock()
        self.error = None

    def remaining(self):
        return max(0, self.deadline - time.monotonic())

    def active(self):
        return not self.stop.is_set() and self.remaining() > 0

    def capture(self):
        try:
            while self.active():
                frame = self.proc.stdout.read(SIZE)
                if len(frame) != SIZE:
                    raise RuntimeError('Camera stream ended.')
                with self.lock:
                    self.frames.append((time.monotonic(), frame))
        except (OSError, RuntimeError) as exc:
            if self.active():
                self.error = str(exc)
        finally:
            self.stop.set()

    def recent(self):
        now = time.monotonic()
        with self.lock:
            if not self.frames or now - self.frames[-1][0] > .75:
                return []
            return [(t, f) for t, f in self.frames if now-t < 4]

    def serve(self):
        # One-way only. There is no command parser or file-serving interface.
        while self.active():
            try:
                conn, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(.2)
                try:
                    for stamp, frame in self.recent():
                        if not self.active():
                            break
                        conn.sendall(HEADER.pack(stamp) + frame)
                except OSError:
                    pass

    def watchdog(self):
        # Enforce expiration independently of the preview window and camera.
        self.stop.wait(self.remaining())
        self.stop.set()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def run(self, command, display):
        self.base.mkdir(exist_ok=True)
        if self.base.is_symlink():
            raise RuntimeError('Expected a regular .build directory.')
        directory = Path(tempfile.mkdtemp(prefix='brio-', dir=self.base))
        self.path = directory / 'frames.sock'
        bound = None
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as self.listener:
                self.listener.bind(str(self.path))
                bound = self.path.lstat()
                self.path.chmod(0o600)
                self.listener.listen(2)
                self.listener.settimeout(.15)
                self.deadline = time.monotonic() + self.duration
                with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as self.proc:
                    workers = [threading.Thread(target=fn, daemon=True)
                               for fn in (self.watchdog, self.capture, self.serve)]
                    for thread in workers:
                        thread.start()
                    try:
                        display(self)
                    finally:
                        self.stop.set()
                        self.listener.close()
                        for thread in workers:
                            thread.join(2)
                        with self.lock:
                            self.frames.clear()
        finally:
            # Remove only our socket and empty session directory. Never recurse.
            try:
                if bound and self.path.exists() and os.path.samestat(bound, self.path.lstat()):
                    self.path.unlink()
                directory.rmdir()
            except OSError:
                pass
        if self.error:
            raise RuntimeError(self.error)


def read_recent(base=BASE):
    """Return a short batch in the same format as brio_sweep.measure()."""
    for path in sorted(base.glob('brio-*/frames.sock'), key=lambda p: p.parent.name):
        try:
            if not stat.S_ISSOCK(path.lstat().st_mode):
                continue
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(1)
                conn.connect(str(path))
                with conn.makefile('rb') as stream:
                    batch = []
                    for _ in range(MAX_FRAMES):
                        head = stream.read(HEADER.size)
                        if not head:
                            break
                        if len(head) != HEADER.size:
                            raise OSError('Incomplete timestamp')
                        frame = stream.read(SIZE)
                        if len(frame) != SIZE:
                            raise OSError('Incomplete frame')
                        batch.append((HEADER.unpack(head)[0], frame))
                    if batch:
                        return batch
        except (ConnectionRefusedError, FileNotFoundError):
            continue
    raise RuntimeError('No active session with fresh frames in this workspace.')


def terminal(session):
    print('BRIO SHARING · Press Enter or Ctrl+C to STOP SHARING', flush=True)
    while session.active():
        remaining = int(session.remaining())
        print(f'\r{remaining//60:02}:{remaining%60:02} remaining · '
              f'{len(session.recent()):3} recent frames · Enter to stop ', end='', flush=True)
        if select.select([sys.stdin], [], [], .2)[0]:
            sys.stdin.readline()
            break
    print()


def window(session):
    try:
        import tkinter as tk
    except ImportError:
        return terminal(session)
    try:
        root = tk.Tk()
    except tk.TclError:
        return terminal(session)
    root.title('Brio · Camera sharing')
    root.resizable(False, False)
    status = tk.Label(root, font=('Sans', 15, 'bold'), padx=16, pady=10)
    status.pack()
    preview = tk.Label(root, text='Starting camera…')
    preview.pack()
    tk.Label(root, text='Local project · 4 seconds in memory · No audio', pady=8).pack()
    def end(*_):
        session.stop.set()
        root.destroy()
    tk.Button(root, text='Stop sharing', command=end, bg='#b42333', fg='white',
              font=('Sans', 14, 'bold'), padx=25, pady=8).pack(fill='x', padx=10, pady=10)
    root.protocol('WM_DELETE_WINDOW', end)
    root.bind('<Escape>', end)
    def tick():
        if not session.active():
            end()
            return
        remaining = int(session.remaining())
        status.config(text=f'Camera sharing · {remaining//60:02}:{remaining%60:02}')
        frames = session.recent()
        if frames:
            preview.image = tk.PhotoImage(data=b'P5\n320 240\n255\n'+frames[-1][1], format='PPM')
            preview.config(image=preview.image)
        root.after(125, tick)
    tick()
    root.mainloop()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--share', action='store_true', help='approve one timed Brio session')
    parser.add_argument('--minutes', type=int, choices=range(1, MAX_MINUTES+1),
                        metavar=f'1-{MAX_MINUTES}', default=DURATION//60,
                        help='session length in minutes (default 10)')
    parser.add_argument('--fast', action='store_true', help='request 60 fps using MJPEG')
    action.add_argument('--status', action='store_true', help='check for fresh frames')
    action.add_argument('--snapshot', action='store_true', help='emit one PNG to standard output')
    return parser.parse_args(argv)


def main():
    args = parse_args()
    if args.share:
        if not sys.stdin.isatty():
            sys.exit('Start sharing from an interactive desktop terminal.')
        print(f'Sharing /dev/video0 for up to {args.minutes} minutes with local processes using this account.\n'
              'The assistant can inspect requested frames. No microphone. Ctrl+C stops sharing.', flush=True)
        mode = ['-input_format','mjpeg','-framerate','60'] if args.fast else ['-framerate','30']
        Session(duration=args.minutes*60).run(['ffmpeg','-nostdin','-nostats','-loglevel','error','-f','v4l2',
                       *mode,'-video_size','640x480','-i',CAMERA,
                       '-vf','scale=320:240,format=gray','-fps_mode','passthrough',
                       '-f','rawvideo','pipe:1'], window)
        print('Camera sharing ended.')
    else:
        batch = read_recent()
        if args.status:
            print(f'{len(batch)} frames over {batch[-1][0]-batch[0][0]:.2f}s')
        else:
            if sys.stdout.isatty():
                sys.exit('Snapshot output requires a binary pipe.')
            subprocess.run(['ffmpeg','-loglevel','error','-f','rawvideo','-pix_fmt','gray',
                            '-s','320x240','-i','pipe:0','-frames:v','1','-c:v','png',
                            '-f','image2pipe','pipe:1'], input=batch[-1][1], check=True)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit('Sharing interrupted.')
    except (RuntimeError, OSError) as err:
        sys.exit(str(err))
