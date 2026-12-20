# KC450 train controller · v1.2.0

Control a KC450RX-V11 (PAN125CBV) train receiver from an ESP32 running ESPHome. This project started with a motorized LEGO Hogwarts Express (76423). It works with the stock receiver through one-way Bluetooth advertisements.

## Throttle

Set **Throttle** to **0** to stop or choose a speed from **1** (lowest) to **14** (highest). Select **Forward** or **Reverse** separately. The train ramps through consecutive settings when you change speed.

The transmitter sends the command byte below for each setting and direction with **Invert Polarity** off. The ESPHome log shows this byte as `CMD`.

| Throttle setting | Forward CMD | Reverse CMD |
| ---: | ---: | ---: |
| 0 | `0x00` | `0x00` |
| 1 | `0x09` | `0x08` |
| 2 | `0x29` | `0x28` |
| 3 | `0x05` | `0x04` |
| 4 | `0x25` | `0x24` |
| 5 | `0x0D` | `0x0C` |
| 6 | `0x2D` | `0x2C` |
| 7 | `0x03` | `0x02` |
| 8 | `0x23` | `0x22` |
| 9 | `0x0B` | `0x0A` |
| 10 | `0x2B` | `0x2A` |
| 11 | `0x07` | `0x06` |
| 12 | `0x27` | `0x26` |
| 13 | `0x0F` | `0x0E` |
| 14 | `0x2F` | `0x2E` |

Each even setting adds bit `0x20` to the preceding odd setting’s command. [Wheel measurements](docs/throttle.md) confirmed 10 distinct moving speeds with the wheels raised. Whether settings 8, 10, 12 and 14 each add speed under load remains unverified.

## First run

1. Secure the locomotive with its wheels clear of the track. Disconnect any other motors from the receiver and keep its power switch accessible. Start with a single transmitter and close the phone app.
2. Power on the receiver. Press **Connect** and allow three seconds for pairing. Select **Forward**.
3. Set **Throttle** to 1 and test **Emergency Stop**. Start again at 1 and increase the throttle one step at a time.
4. If speed drops, reverses, jumps unexpectedly or another output activates, press **Emergency Stop** and end the test. Cut receiver power if the train doesn't respond. Normal **Stop** ramps through intermediate values.
5. Once the motor has stopped, repeat in **Reverse**. Compare nearby values with the same battery charge and load before testing on the track.

For a useful test report, record requested throttle, direction, the target CMD from the ESPHome log and what the wheels did. A short slow-motion video of a marked wheel can help compare adjacent settings.

## Installation

Use the [Bluetooth proxy](examples/bluetooth-proxy.yaml) or [standalone transmitter](examples/standalone-broadcaster.yaml) example. Neither setup needs HVAC hardware or a camera.

> **My setup** — My ESP32 also controls a Mitsubishi HVAC unit over CN105. Only use the [combined example](examples/hvac-combined.yaml) if your proxy also controls a CN105 unit and the wiring matches. I used a Logitech Brio to measure wheel speed on the bench. You can skip the camera tools entirely for normal train operation.

Both examples target a Seeed XIAO ESP32-S3 using ESP-IDF. Adjust the board configuration for other hardware. For the supplied examples, copy [the secrets template](examples/secrets.example.yaml) to `examples/secrets.yaml` and enter your own values. Keep the repository layout intact when compiling the examples.

### Existing ESPHome Bluetooth proxy with the Home Assistant integration

1. Add the train package to the node's YAML, keeping any existing packages and unrelated external components.

   ```yaml
   packages:
     kc450_train_tx: github://830hobbes/esphome-kc450-train/kc450_train_tx.yaml@main
   ```

   The package fetches the component from GitHub explicitly. If upgrading from a local installation, remove any separate local source for `kc450_train` from your device YAML. If the compiler reports a missing `set_speed`, refresh the cached package and clean the node's build files before rebuilding.

   For local development, copy `components/kc450_train/` and [kc450_train_tx.yaml](kc450_train_tx.yaml) into your configuration directory. Use `kc450_train_tx: !include kc450_train_tx.yaml` under `packages` and set `kc450_component_source: ./components` under `substitutions`. The examples point to `../components` because they live one directory below the package.

2. Compile and install the node. The package adds API actions without adding train entities to the proxy.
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
| Throttle | Enter a whole number from 0 to 14. Zero requests a controlled stop. |
| Direction | Forward or Reverse. While moving, reversals ramp down, pause at zero and accelerate in the new direction. |
| Connect | Resets the requested throttle and sends the pairing frame for three seconds. |
| Stop | Ramps to zero while retaining the selected direction. |
| Emergency Stop | Immediately requests zero and advertises it for three seconds. |
| Invert Polarity | Swaps the physical direction to compensate for motor wiring. |

Upgrade all transmitter nodes first, then update the Home Assistant integration. Version 1.2.0 makes the 14-step throttle the default in both ESPHome and Home Assistant and switches the **Throttle** control to a numeric input box (`mode: box`). In Home Assistant automations the direction option IDs are `forward` and `reverse` for the custom integration. The standalone ESPHome select uses `Forward` and `Reverse`.

The API action is `esphome.<node>_kc450_set_speed`. For example, this requests forward step 6 (`0x2D`) on the sample proxy.

```yaml
action: esphome.train_proxy_kc450_set_speed
data:
  speed: 6
  reverse: false
  train_id: "BF:7D:35"
```

- `kc450_connect`, `kc450_emergency_stop` and both speed actions accept an optional `train_id`. Omitting it selects the configured default.
- `kc450_stop_broadcast` releases the radio without sending a stop frame. Use **Stop** or **Emergency Stop** to stop the train.

The ESP32 interpolates throttle from elapsed time. The ramp from 0 to 14 takes `ramp_time` (default 1500 ms), or about 107 ms per step. Intermediate advertisements are updated at most every 40 ms during a ramp. The target is sent when reached. A reversal holds zero for at least `deadband_time` (default 250 ms). After five seconds without an ESPHome API client the ESP32 ramps to zero. Ordinary zero-speed advertising ends after `idle_timeout` (default 60 seconds).

The custom integration tracks the last request it sent. Direct API calls and a local disconnect stop can leave its display stale. Press **Stop** after reconnecting before changing direction or polarity.

## Encoding

The [transmitter](components/kc450_train/kc450_train.cpp) puts the command byte from the [throttle table](#throttle) in the drive frame before radio encoding. For moving commands, bit `0x01` selects forward when set and reverse when clear. Bits `0x08`, `0x04` and `0x02` encode the seven speed levels from least to most significant. Bit `0x20` selects the even setting in each pair. Stop always sends `0x00`.

Pairing uses `BD ID1 ID2 01 01 01 00 42`. Drive packets use `ID0 ID1 ID2 CMD 00 00 00 00 00 40`. The transmitter retains the address `C5 C4 C3 C2 C1`, CRC-16 (polynomial 0x1021, initial and final XOR 0xFFFF), bit reversal, XN297 scrambling and channel-37 whitening. Nonconnectable advertisements use a nominal 20 ms interval on channel 37.

For test procedures and camera setup, see the [bench tools guide](docs/bench.md).

## Verification

The two main examples were built for the ESP32-S3 with ESPHome 2026.12.1. The tests use Home Assistant 2026.12.2, Python 3.14 and a C++17 compiler. Use separate Python environments for ESPHome and Home Assistant.

```sh
# In the ESPHome environment, after configuring examples/secrets.yaml
esphome compile examples/standalone-broadcaster.yaml examples/bluetooth-proxy.yaml

# In the Home Assistant environment, from the repository root
python -m unittest discover -s tests -v
```

Tests exercise the firmware with a simulated clock, API connection and BLE radio. They check every requested speed in both directions, packet bytes, reversal timing, stop behavior and disconnect protection. Home Assistant tests use its service registry with simulated transmitter actions. These tests check transmitted commands. Physical speed ordering requires measurements on the train.
