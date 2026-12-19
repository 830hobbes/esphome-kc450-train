# KC450 train controller · v1.1.1

Control a KC450RX-V11 (PAN125CBV) train receiver from an ESP32 running ESPHome. This project started with a motorized LEGO Hogwarts Express (76423). It works with the stock receiver through one-way Bluetooth advertisements.

**Experimental throttle mapping.** The 0–100 control produces a wide range of motor speeds, but increasing the throttle can slow the motor down. A ramp to zero can therefore pass through faster settings. Keep the wheels off the track during testing and use **Emergency Stop** to request zero directly. The receiver provides no speed feedback.

## First run

1. Secure the locomotive with its wheels clear of the track. Disconnect any other motors from the receiver and keep its power switch accessible. Start with a single transmitter and close the phone app.
2. Power on the receiver. Press **Connect** and allow three seconds for pairing. Select **Forward**.
3. Start at 1 and test **Emergency Stop**. If it works, increase slowly through **7 → 8 → 9**. Pause at each value and compare wheel speed. If the response continues smoothly, test **15 → 16**.
4. If speed drops, reverses, jumps unexpectedly or another output activates, press **Emergency Stop** and end the test. Cut receiver power if the train doesn't respond. Normal **Stop** ramps through intermediate values.
5. If the boundaries work, start from zero and repeat in **Reverse**. Compare nearby values with the same battery charge and load before testing on the track.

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
| Throttle | Integer from 0 to 100. Zero requests a controlled stop. |
| Direction | Forward or Reverse. While moving, reversals ramp down, pause at zero and accelerate in the new direction. |
| Connect | Resets the requested throttle and sends the pairing frame for three seconds. |
| Stop | Ramps to zero while retaining the selected direction. |
| Emergency Stop | Immediately requests zero and advertises it for three seconds. |
| Invert Polarity | Swaps the physical direction to compensate for motor wiring. |

Upgrade all transmitter nodes first, then update the Home Assistant integration. If upgrading from the original signed −7 to +7 control, select the new 0–100 Throttle and Direction entities. Version 1.1.1 changes the 1.1.0 Speed label to Throttle and preserves the Home Assistant unique ID and API names. In Home Assistant automations the direction option IDs are `forward` and `reverse` for the custom integration. The standalone ESPHome select uses `Forward` and `Reverse`.

The new API action is `esphome.<node>_kc450_set_speed`. For example, this requests forward throttle 8 on the sample proxy.

```yaml
action: esphome.train_proxy_kc450_set_speed
data:
  speed: 8
  reverse: false
  train_id: "BF:7D:35"
```

- `kc450_set_throttle` remains available for signed requests from −7 to +7. The limits still clamp to ±7. A legacy request of 7 sends the same command as forward speed 7. All commands now use the 100-unit ramp scale.
- `kc450_connect`, `kc450_emergency_stop` and both speed actions accept an optional `train_id`. Omitting it selects the configured default.
- `kc450_stop_broadcast` releases the radio without sending a stop frame. Use **Stop** or **Emergency Stop** to stop the train.

The ESP32 interpolates throttle from elapsed time. Full-scale travel takes `ramp_time` (default 1500 ms), so a change of 10 units takes about 150 ms. Intermediate advertisements are updated at most every 40 ms during a ramp. The target is sent when reached. A reversal holds zero for at least `deadband_time` (default 250 ms). After five seconds without an ESPHome API client the ESP32 ramps to zero. Ordinary zero-speed advertising ends after `idle_timeout` (default 60 seconds).

The custom integration tracks the last request it sent. Direct API calls and a local disconnect stop can leave its display stale. Press **Stop** after reconnecting before changing direction or polarity.

## Experimental encoding

For throttle `s`, the isolated `throttle_to_cmd` function in [the transmitter](components/kc450_train/kc450_train.cpp) generates zero for stop, `(s << 1) | 1` for forward and `s << 1` for reverse. These are command bytes before the frame is encoded.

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

## Verification

The two main examples were built for the ESP32-S3 with ESPHome 2026.12.1. The tests use Home Assistant 2026.12.2, Python 3.14 and a C++17 compiler. Use separate Python environments for ESPHome and Home Assistant.

```sh
# In the ESPHome environment, after configuring examples/secrets.yaml
esphome compile examples/standalone-broadcaster.yaml examples/bluetooth-proxy.yaml

# In the Home Assistant environment, from the repository root
python -m unittest discover -s tests -v
```

Tests exercise the firmware with a simulated clock, API connection and BLE radio. They check every requested speed in both directions, original packet bytes, reversal timing, stop behavior and disconnect protection. Home Assistant tests use its service registry with simulated transmitter actions. These tests check transmitted commands. Physical speed ordering requires measurements on the train.
