# KC450 bench tools

These optional tools document my wheel-speed tests. I used a Logitech Brio on Linux and an ESP32 that also controls my HVAC unit. Skip this guide for normal train operation.

**Before a live test**, replace the example host, ESPHome node name and train ID with your own. The scripts default to my HVAC proxy. The camera sharing helper opens `/dev/video0` directly, so check which camera it points to before sharing. Skip the Brio sections if your setup differs. The browser tester lets you select your own camera.

These tools probe command bits. Use a dedicated test node with
`kc450_ordered_throttle: "false"` in package substitutions or
`ordered_throttle: false` under `kc450_train:` on a standalone node.
Use normal polarity and a 1500 ms ramp. Restore the default configuration
before running the train on track.

The tools loop over probes 1–100. For probe i the forward command is
`(i << 1) | 1` and the reverse command is `i << 1`. Increasing the probe
index can slow or stop the motor. On a standard node the tools' predicted
commands will be incorrect. See the [wheel measurements](throttle.md)
for the paired survey and results.

Run commands from the repository root.

### Share the Brio for one session

Run this from a desktop terminal in the project folder. Running it grants
camera access immediately for 10 minutes by default. Close any other camera
previews first.

```sh
python3 tools/camera_session.py --share
```

For a new session you can specify `--minutes 120` (range 1–120) or add
`--fast` to request 60 fps MJPEG from the camera. Actual frame rate depends
on the camera and lighting. These options cannot extend a running session.

Use **Stop sharing** or close the preview to end early. If Tk is unavailable,
the terminal displays a countdown and Enter stops sharing. Ctrl+C works in
the launching terminal. Each new session requires a fresh launch. The helper
uses Linux, Python 3 and FFmpeg with the Brio at `/dev/video0`. It does not
operate the train or request microphone access.

The helper keeps up to four seconds or 120 frames of 320×240 grayscale video in RAM.
It exposes those frames through a local Unix socket in a private temporary
directory under `.build/`. Other processes running as your account can
read them while active, including an assistant with workspace socket access.
It accepts no instructions, opens no network port and saves no images.
Frames a reader has already received can be retained or sent to the model.
Stopping sharing prevents future reads and cannot recall earlier ones.
Only share a scene you are comfortable showing.

To check a session use `python3 tools/camera_session.py --status`. The
`--snapshot` reader sends a PNG to a binary pipe. Camera sharing is
independent of the other tools. Stop sharing before a direct camera sweep.

### Brio terminal runner on Linux

From the project folder on the computer with the camera, close any camera
preview and keep other train controllers idle. Secure the locomotive with the
wheels raised. Aim the Brio squarely at a dark wheel with a single bright
white mark away from the axle. Keep the whole wheel visible and well lit.
Use the ESPHome environment and FFmpeg. A camera-only check runs with
`.venv-esphome/bin/python tools/brio_sweep.py`. Add `--snapshot` to save a
single grayscale preview in `.build/brio-preview.png` for troubleshooting.
This option skips motion and frame-rate checks and cannot be combined with
`--live`. Omit both options to check the frame rate without moving the train.

For a **live motor run**, stay near the power switch and run

```sh
.venv-esphome/bin/python tools/brio_sweep.py --live \
  --host train-proxy.local --node train-proxy --train-id BF:7D:35 --camera /dev/video0
```

Defaults are `/dev/video0`, `192.168.50.175` and probe indices 1–100. Use
`--first` and `--last` to limit the sweep. Ctrl+C requests an
immediate stop. Cut power if the motor fails to stop. The runner checks the
stationary scene, pairs, then fits a circle to moving highlights and tracks
rotation in two-second samples. A stationary sample triggers one pairing
retry. Poor tracking or a change in apparent direction ends the run. Video
timing comes from FFmpeg frame timestamps. The runner requests 30 fps and
accepts 14–36 fps with gaps up to 120 ms. Fast rotations can appear slower
or reversed, especially at lower frame rates. RPM is an estimate, positive
clockwise. Only measurements are saved in `.build/throttle-brio-*.csv`.

If the first measurement is uncertain, use
`.venv-esphome/bin/python tools/brio_sweep.py --diagnose` with the same host, node, train ID and camera arguments as the live run. This runs the motor at probe index 1 for about three seconds and
requests an immediate stop. It saves grayscale frames before and during pairing, a stationary reference,
the three-second run, frame timestamps and filtered train and beacon logs in a local
`.build/throttle-brio-*.zip` for offline analysis. There is no audio.

### Browser tester

Run the survey on the computer with the ESPHome environment. Open the URL
printed in the terminal on that computer. The tester chooses a free local
port each time unless you specify one with `--port`.
Use Python 3.11+ with websockets 14+, aioesphomeapi and PyYAML.

```sh
.venv-esphome/bin/python tools/throttle_test.py \
  --host train-proxy.local --node train-proxy --train-id BF:7D:35
```

For a camera and microphone check, run
`.venv-esphome/bin/python tools/throttle_test.py --demo`. Open the printed URL
and click **Enable camera**. Select your camera from the list.
Wheel tracking works with video alone. For sound, click **Enable microphone
(optional)** and select the desired input. Wave in view and hum near the mic. The preview,
frame change and sound meter should respond. Leave **Start manual test** alone for
this check. **Turn off camera & microphone** releases both devices.

The browser processes audio and video locally. When enabled, a rating saves
median sound level (dBFS), strongest frequency between 40 Hz and 5 kHz
(zero when quiet), and whole-frame brightness change (%) over roughly the last
second. Missing samples leave blank fields. Ambient sound, camera shake and
lighting changes also affect these readings. They cannot confirm pairing or
measure RPM on their own. Audio and video stay in the browser.

### Automatic wheel survey

For live measurement, omit `--demo`. Secure the train with the wheels clear,
keep the power switch in reach, and close other controllers. Enable your camera
and point it squarely at a dark wheel with one bright white mark away from
the axle. Fill the frame with the wheel, leaving a margin. Click its center
then the mark. When the stationary check passes, use **Start automatic sweep**
below the preview. Keep this tab visible throughout. Escape requests a stop.

The sweep starts at 1 (or `--first`) and advances through 100. It retries
pairing once for a stationary reading. Persistent stillness, unexpected
direction changes or lost tracking end the run. Cut power if the motor
doesn't respond. The sweep saves numeric readings for each attempt to
`.build/throttle-wheel-*.csv`. Positive RPM means clockwise in the preview.
Estimates use angular displacement between video frames. Multiple marks,
reflections, blur or rotations approaching half a turn per frame can produce
incorrect speeds or direction. Check the results before interpreting command bits.

### Manual survey

Use `--demo` to practice without contacting the transmitter. Live mode reads
`api_encryption_key` from `.build/secrets.yaml` and defaults to
`clinic-hvac.local`, node `clinic-hvac`, train `BF:7D:35`. Override these with
`--host`, `--node` and `--train-id`. Leave other train controls idle.

Secure the train with wheels clear and power switch accessible. Start pairs
and then requests forward command `0x03` (probe index 1). Compare each settled wheel speed with
the preceding one, starting at rest. Choose **Faster**, **Slower**, **Same**
(both moving), or **Off** (currently stationary). Each rating saves a row to
`.build/throttle-*.csv` and advances one step. The command column is the
expected forward byte. The script cannot measure motor RPM or confirm reception.

If the train goes quiet, **Reconnect & retry** requests a stop, repeats pairing,
and retries the current probe without advancing. Compare with the previous
probe, ignoring the pairing pause. The CSV records the number of
reconnects alongside the eventual rating.

**Emergency stop** or Escape ends the run. The script also requests an immediate
zero after 100, after 45 seconds waiting for a rating, or on detecting browser
disconnect. Switch off manually if needed, especially if connectivity fails.
To resume, restart with e.g. `--first 16` and reload the page. The tool sends probe 15 for comparison before probe 16, and results go into a new file.
