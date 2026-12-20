# KC450 train controller · v1.2.0

Control a KC450RX-V11 (PAN125CBV) train receiver from an ESP32 running ESPHome. This project started with a motorized LEGO Hogwarts Express (76423). It works with the stock receiver through one-way Bluetooth advertisements.

### Ordered 14-step throttle (default)

By default, **Throttle** is a **0–14 numeric input box** (`mode: box`) mapping 1:1 to 14 ascending command levels (0 = stop). Each of the seven primary 3-bit tiers is paired with its command-bit `0x20` (`+16` raw) intermediate step. Bench measurements on the unloaded train confirmed the seven primary tiers and the `0x20` steps on the bottom three tiers (`1/2`, `3/4`, `5/6`), and assumed the same `0x20` half-step pattern extends across the top four tiers under track load. See the [wheel measurements and protocol notes](docs/throttle.md) for the full 1–100 and raw-payload bench evidence.

| Throttle | Raw setting | Forward | Reverse | Notes |
| ---: | ---: | ---: | ---: | --- |
| 0 | 0 | `0x00` | `0x00` | Stop |
| 1 | 4 | `0x09` | `0x08` | Tier 1 base |
| 2 | 20 | `0x29` | `0x28` | Tier 1 + `0x20` (confirmed unloaded) |
| 3 | 2 | `0x05` | `0x04` | Tier 2 base |
| 4 | 18 | `0x25` | `0x24` | Tier 2 + `0x20` (confirmed unloaded) |
| 5 | 6 | `0x0D` | `0x0C` | Tier 3 base |
| 6 | 22 | `0x2D` | `0x2C` | Tier 3 + `0x20` (confirmed unloaded) |
| 7 | 1 | `0x03` | `0x02` | Tier 4 base |
| 8 | 17 | `0x23` | `0x22` | Tier 4 + `0x20` |
| 9 | 5 | `0x0B` | `0x0A` | Tier 5 base |
| 10 | 21 | `0x2B` | `0x2A` | Tier 5 + `0x20` |
| 11 | 3 | `0x07` | `0x06` | Tier 6 base |
| 12 | 19 | `0x27` | `0x26` | Tier 6 + `0x20` |
| 13 | 7 | `0x0F` | `0x0E` | Tier 7 base |
| 14 | 23 | `0x2F` | `0x2E` | Tier 7 + `0x20` |

Both the final command and the ramp follow this ascending sequence. The legacy signed `kc450_set_throttle` (`-7..+7`) API still sends the exact same original bytes as before.

To opt back into experimental raw `0–100` mode for bench testing, override `kc450_ordered_throttle: "false"` in your ESPHome package `substitutions` (or `ordered_throttle: false` under `kc450_train:` on a standalone node). In raw mode, increasing the number can slow the motor and multiples of 8 stop it completely.

## First run

1. Secure the locomotive with its wheels clear of the track. Disconnect any other motors from the receiver and keep its power switch accessible. Start with a single transmitter and close the phone app.
2. Power on the receiver. Press **Connect** and allow three seconds for pairing. Select **Forward**.
3. Start at 1 in ordered mode or 4 in raw mode and test **Emergency Stop**. In ordered mode, work up through the table one band at a time. In raw mode, use isolated trials with a direct stop between them.
4. If speed drops, reverses, jumps unexpectedly or another output activates, press **Emergency Stop** and end the test. Cut receiver power if the train doesn't respond. Normal **Stop** ramps through intermediate values.
5. Once the motor has stopped, repeat in **Reverse**. Compare nearby values with the same battery charge and load before testing on the track.

For a useful test report, record requested throttle, direction, the target CMD from the ESPHome log and what the wheels did. A short slow-motion video of a marked wheel can help compare adjacent settings. If 8 wraps to zero and 9 behaves like 1, the receiver may use just the low four bits for this motor. Save those observations before collecting more radio data.

## Installation

Choose one of the following setups. Both examples target a Seeed XIAO ESP32-S3 using ESP-IDF. Adjust the board configuration for other hardware. For the supplied examples, copy [the secrets template](examples/secrets.example.yaml) to `examples/secrets.yaml` and enter your own values. Keep the repository layout intact when compiling the examples.

### Existing ESPHome Bluetooth proxy with the Home Assistant integration

1. Add the train package to the node's YAML, keeping any existing packages and unrelated external components.

   ```yaml
   packages:
     kc450_train_tx: github://830hobbes/esphome-kc450-train/kc450_train_tx.yaml@main
   ```

   The package fetches the component from GitHub explicitly. If upgrading from a local installation, remove any separate local source for `kc450_train` from your device YAML. If the compiler reports a missing `set_speed`, refresh the cached package and clean the node's build files before rebuilding.

   For local development, copy `components/kc450_train/` and [kc450_train_tx.yaml](kc450_train_tx.yaml) into your configuration directory. Use `kc450_train_tx: !include kc450_train_tx.yaml` under `packages` and set `kc450_component_source: ./components` under `substitutions`. The examples point to `../components` because they live one directory below the package.

2. Compile and install the node. The package adds API actions without adding train entities to the proxy. See [the proxy example](examples/bluetooth-proxy.yaml) or [the optional CN105 HVAC example](examples/hvac-combined.yaml).
3. In **HACS → ⋮ → Custom repositories**, add `https://github.com/830hobbes/esphome-kc450-train` as an **Integration**. Find **KC450 BLE Train Controller** in HACS, select **Download** and restart Home Assistant. For a manual installation, copy `custom_components/kc450_train/` to the Home Assistant configuration directory under `custom_components/` and restart.
4. In **Settings → Devices & services**, open **KC450 BLE Train Controller**. If you already configured the train, keep the existing entry. Otherwise add the integration, select the transmitter marked **Ready** and enter the three-byte train ID. The default is `BF:7D:35`.

HACS manages only the Home Assistant integration. When switching from a manual install, back up the existing integration folder outside `custom_components/` before downloading. Updating through HACS does not flash the ESP32.

### Standalone ESPHome transmitter

Build [standalone-broadcaster.yaml](examples/standalone-broadcaster.yaml) and add the device to Home Assistant using its ESPHome integration. The transmitter exposes the controls directly. It does not require the custom integration.

```sh
esphome run examples/standalone-broadcaster.yaml
```

The separate [hardware transplant sketch](examples/transplant-ble-gatt.yaml) is an unfinished reference for replacing the receiver. It is unrelated to the stock receiver setup.

## Controls and upgrading

| Control | Behavior |
| --- | --- |
| Throttle | Integer numeric box from 0 to 14 (1:1 ordered steps). Zero requests a controlled stop. |
| Direction | Forward or Reverse. While moving, reversals ramp down, pause at zero and accelerate in the new direction. |
| Connect | Resets the requested throttle and sends the pairing frame for three seconds. |
| Stop | Ramps to zero while retaining the selected direction. |
| Emergency Stop | Immediately requests zero and advertises it for three seconds. |
| Invert Polarity | Swaps the physical direction to compensate for motor wiring. |

Upgrade all transmitter nodes first, then update the Home Assistant integration. Version 1.2.0 makes the 14-step ordered throttle (0–14) the default in both ESPHome and Home Assistant and switches the **Throttle** control to a numeric input box (`mode: box`). In Home Assistant automations the direction option IDs are `forward` and `reverse` for the custom integration. The standalone ESPHome select uses `Forward` and `Reverse`.

The API action is `esphome.<node>_kc450_set_speed`. For example, this requests forward step 6 (`0x2D`) on the sample proxy.

```yaml
action: esphome.train_proxy_kc450_set_speed
data:
  speed: 6
  reverse: false
  train_id: "BF:7D:35"
```

- `kc450_set_throttle` remains available for signed requests from −7 to +7. The limits still clamp to ±7. A legacy request of 7 sends the same command as raw forward setting 7 (ordered step 13).
- `kc450_connect`, `kc450_emergency_stop` and both speed actions accept an optional `train_id`. Omitting it selects the configured default.
- `kc450_stop_broadcast` releases the radio without sending a stop frame. Use **Stop** or **Emergency Stop** to stop the train.

The ESP32 interpolates throttle from elapsed time. Full-scale travel (0–14 in ordered mode, or 0–100 in raw mode) takes `ramp_time` (default 1500 ms), so each ordered step takes about 107 ms. Intermediate advertisements are updated at most every 40 ms during a ramp. The target is sent when reached. A reversal holds zero for at least `deadband_time` (default 250 ms). After five seconds without an ESPHome API client the ESP32 ramps to zero. Ordinary zero-speed advertising ends after `idle_timeout` (default 60 seconds).

The custom integration tracks the last request it sent. Direct API calls and a local disconnect stop can leave its display stale. Press **Stop** after reconnecting before changing direction or polarity.

## Encoding

In default ordered mode (`ordered_throttle: true`), steps `0–14` index into the 14-step ascending table (`0, 4, 20, 2, 18, 6, 22, 1, 17, 5, 21, 3, 19, 7, 23`). In opt-out raw mode (`ordered_throttle: false`), `throttle_to_cmd` in [the transmitter](components/kc450_train/kc450_train.cpp) generates zero for stop, `(s << 1) | 1` for forward and `s << 1` for reverse directly from `s` in `0–100`. These are command bytes before the frame is encoded.

| Throttle | Forward | Reverse |
| ---: | ---: | ---: |
| 0 | 0x00 | 0x00 |
| 7 | 0x0F | 0x0E |
| 8 | 0x11 | 0x10 |
| 9 | 0x13 | 0x12 |
| 15 | 0x1F | 0x1E |
| 16 | 0x21 | 0x20 |
| 100 | 0xC9 | 0xC8 |

The existing radio format is unchanged. Pairing uses `BD ID1 ID2 01 01 01 00 42`. Drive packets use `ID0 ID1 ID2 CMD 00 00 00 00 00 40`. The transmitter retains the address `C5 C4 C3 C2 C1`, CRC-16 (polynomial 0x1021, initial and final XOR 0xFFFF), bit reversal, XN297 scrambling and channel-37 whitening. Nonconnectable advertisements use a nominal 20 ms interval on channel 37.

## Measure throttle response

The survey tools expect raw mode (`ordered_throttle: false` / `kc450_ordered_throttle: "false"`), normal polarity and the 1500 ms ramp. Do not interpret their command column as the transmitted bytes on an ordered node. The [paired survey](docs/throttle.md) is the tool used for the two marked wheels on the train.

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
.venv-esphome/bin/python tools/brio_sweep.py --live
```

Defaults are `/dev/video0`, `192.168.50.175` and throttles 1–100. Use
`--camera`, `--host`, `--first` or `--last` to override them. Ctrl+C requests an
immediate stop. Cut power if the motor fails to stop. The runner checks the
stationary scene, pairs, then fits a circle to moving highlights and tracks
rotation in two-second samples. A stationary sample triggers one pairing
retry. Poor tracking or a change in apparent direction ends the run. Video
timing comes from FFmpeg frame timestamps. The runner requests 30 fps and
accepts 14–36 fps with gaps up to 120 ms. Fast rotations can appear slower
or reversed, especially at lower frame rates. RPM is an estimate, positive
clockwise. Only measurements are saved in `.build/throttle-brio-*.csv`.

If the first measurement is uncertain, use
`.venv-esphome/bin/python tools/brio_sweep.py --diagnose` with the same
precautions. This runs the motor at throttle 1 for about three seconds and
requests an immediate stop. It saves grayscale frames before and during pairing, a stationary reference,
the three-second run, frame timestamps and filtered train and beacon logs in a local
`.build/throttle-brio-*.zip` for offline analysis. There is no audio.

### Browser tester

Run the survey on the computer with the ESPHome environment. Open the URL
printed in the terminal on that computer. The tester chooses a free local
port each time unless you specify one with `--port`.
Use Python 3.11+ with websockets 14+, aioesphomeapi and PyYAML.

```sh
.venv-esphome/bin/python tools/throttle_test.py
```

For a camera and microphone check, run
`.venv-esphome/bin/python tools/throttle_test.py --demo`. Open the printed URL
and click **Enable camera**. Select the Brio in the camera list if needed.
Wheel tracking works with video alone. For sound, click **Enable microphone
(optional)** and select the desired input. Wave in view and hum near the mic. The preview,
frame change and sound meter should respond. Leave **Start manual test** alone for
this check. **Turn off camera & microphone** releases both devices.

The browser processes audio and video locally. When enabled, a rating saves
median sound level (dBFS), strongest frequency between 40 Hz and 5 kHz
(zero when quiet), and whole-frame brightness change (%) over roughly the last
second. Missing samples leave blank fields. Ambient sound, camera shake and
lighting changes also affect these readings. They cannot confirm pairing or
measure RPM on their own. No raw media goes to the server.

### Automatic wheel survey

For live measurement, omit `--demo`. Secure the train with the wheels clear,
keep the power switch in reach, and close other controllers. Enable the Brio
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
incorrect speeds or direction. Check the results before mapping throttle.

### Manual survey

Use `--demo` to practice without contacting the transmitter. Live mode reads
`api_encryption_key` from `.build/secrets.yaml` and defaults to
`clinic-hvac.local`, node `clinic-hvac`, train `BF:7D:35`. Override these with
`--host`, `--node` and `--train-id`. Leave other train controls idle.

Secure the train with wheels clear and power switch accessible. Start pairs
and then requests forward throttle 1. Compare each settled wheel speed with
the preceding one, starting at rest. Choose **Faster**, **Slower**, **Same**
(both moving), or **Off** (currently stationary). Each rating saves a row to
`.build/throttle-*.csv` and advances one step. The command column is the
expected forward byte. The script cannot measure motor RPM or confirm reception.

If the train goes quiet, **Reconnect & retry** requests a stop, repeats pairing,
and retries the current throttle without advancing. Compare with the previous
numbered setting, ignoring the pairing pause. The CSV records the number of
reconnects alongside the eventual rating.

**Emergency stop** or Escape ends the run. The script also requests an immediate
zero after 100, after 45 seconds waiting for a rating, or on detecting browser
disconnect. Switch off manually if needed, especially if connectivity fails.
To resume, restart with e.g. `--first 16` and reload the page. The motor ramps
to 15 for comparison before 16, and results go into a new file.

## Verification

The two main examples were built for the ESP32-S3 with ESPHome 2026.12.1. The tests use Home Assistant 2026.12.2, Python 3.14 and a C++17 compiler. Use separate Python environments for ESPHome and Home Assistant.

```sh
# In the ESPHome environment, after configuring examples/secrets.yaml
esphome compile examples/standalone-broadcaster.yaml examples/bluetooth-proxy.yaml

# In the Home Assistant environment, from the repository root
python -m unittest discover -s tests -v
```

Tests exercise the firmware with a simulated clock, API connection and BLE radio. They check every requested speed in both directions, original packet bytes, reversal timing, stop behavior and disconnect protection. Home Assistant tests use its service registry with simulated transmitter actions. These tests check transmitted commands. Physical speed ordering requires measurements on the train.
