"""Check local Linux camera visibility and read one Brio frame without saving it."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return '?'


def diagnose(root=Path('/')):
    kernel = os.uname().release
    modules = root / 'usr/lib/modules' / kernel
    usb = root / 'sys/bus/usb/devices'
    video = root / 'sys/class/video4linux'
    yield f'Running kernel {kernel}'
    yield f'Matching kernel module directory present: {modules.is_dir()}'
    yield f'uvcvideo active: {(root / "sys/module/uvcvideo").exists()}'
    yield f'Video entries in sysfs: {sorted(p.name for p in video.glob("video*"))}'
    yield f'Video devices in /dev: {sorted(p.name for p in (root / "dev").glob("video[0-9]*"))}'
    if not any(usb.glob('*/idVendor')):
        yield 'USB inventory unavailable or empty in this environment.'
        return
    found = False
    for vendor in sorted(usb.glob('*/idVendor')):
        device = vendor.parent
        name = read(device / 'product')
        interfaces = [p for p in device.glob('*:*/bInterfaceClass') if read(p) == '0e']
        if read(vendor) != '046d' and 'brio' not in name.lower() and not interfaces:
            continue
        found = True
        yield f'USB {read(vendor)}:{read(device / "idProduct")} {name}'
        yield f'  Authorized: {read(device / "authorized")}, video interfaces: {len(interfaces)}'
        for interface in interfaces:
            driver = interface.parent / 'driver'
            yield f'  {interface.parent.name} driver: {driver.resolve().name if driver.is_symlink() else "unbound"}'
    if not found:
        yield 'No Logitech device or USB video interface found.'


def main():
    report = list(diagnose())
    def log(message):
        report.append(message)
        print(message, flush=True)

    print(*report, sep='\n', flush=True)
    try:
        check_frames(log)
    except SystemExit as error:
        report.append(str(error))
        raise
    finally:
        path = Path(__file__).resolve().parents[1] / '.build/brio-check.txt'
        try:
            path.parent.mkdir(exist_ok=True)
            path.write_text('\n'.join(report) + '\n')
        except OSError as error:
            print(f'Could not save diagnostic report: {error}')


def check_frames(log):
    devices = sorted(Path('/dev').glob('video[0-9]*'))
    if not devices:
        sys.exit('No /dev/video devices visible to this Python process.')
    found = False
    for device in devices:
        entry = Path('/sys/class/video4linux') / device.name / 'name'
        name = entry.read_text().strip() if entry.is_file() else 'Unknown'
        log(f'{device}  {name}')
        if 'brio' not in name.lower():
            continue
        found = True
        if not os.access(device, os.R_OK | os.W_OK):
            log('No read/write access to this camera node.')
            continue
        if not shutil.which('ffmpeg'):
            sys.exit('Brio detected. FFmpeg is missing, so frame capture is untested.')
        try:
            result = subprocess.run([
                'ffmpeg', '-nostdin', '-loglevel', 'error', '-f', 'v4l2',
                '-i', str(device), '-frames:v', '1', '-f', 'rawvideo',
                '-pix_fmt', 'gray', 'pipe:1'
            ], capture_output=True, timeout=8)
        except subprocess.TimeoutExpired:
            log('No frame within eight seconds.')
            continue
        if result.returncode == 0 and result.stdout:
            log(f'Brio frame received from {device}. No image saved.')
            return
        log(result.stderr.decode(errors='replace').strip() or 'No frame received.')
    sys.exit('Brio detected but capture failed.' if found else 'No camera identified itself as a Brio.')


if __name__ == '__main__':
    main()
