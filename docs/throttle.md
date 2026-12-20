# KC450 throttle measurements

The [14 throttle settings](../README.md#throttle) produced **10 distinct moving speeds** with the wheels raised. The camera tracked one mark on each of two wheels. Speed under load was not measured.

## Wheel speed by throttle setting

The table shows turns per second from two forward runs and one reverse run. Each trial started from rest. The first column of readings uses the first stable result for each setting. See the [trial log](throttle-trials.csv) for individual measurements. Match rows by `expected_cmd` and direction. The CSV’s `throttle` field is a bench tool index.

| Throttle setting | Forward | Reverse | Forward repeat |
| ---: | ---: | ---: | ---: |
| 1 | 17.40 | 17.13 | 16.78 |
| 3 | 22.63 | 22.25 | 22.05 |
| 5 | 25.23 | 24.78 | 24.55 |
| 7 | 26.58 | 26.28 | 26.05 |
| 9 | 27.53 | 27.10 | 26.95 |
| 11 | 27.95 | 27.58 | 27.63 |
| 13 | 28.65 | 28.60 | 28.43 |

## Effect of command bit `0x20`

Each pair below differs by one bit. The table shows matched forward readings in turns per second. Wheel speed drifted over the session, so comparisons use nearby trials.

| Throttle settings | Forward commands | Odd setting | Even setting |
| --- | --- | --- | --- |
| 1 and 2 | `0x09` and `0x29` | 17.40 | 18.40 |
| 3 and 4 | `0x05` and `0x25` | 21.88, 21.90 | 22.45, 22.45 |
| 5 and 6 | `0x0D` and `0x2D` | 24.55, 24.43, 24.53, 24.55 | 24.73, 24.68, 24.70, 24.70 |

The increase from 5 to 6 was small but persisted across all 11 alternating transitions in batch 9. The remaining pairs (7–8, 9–10, 11–12 and 13–14) showed no consistent difference with the wheels raised.

## Other command bits

Across 100 forward commands, bits `0x10`, `0x40` and `0x80` had no consistent effect on wheel speed. All 12 commands with the three speed bits clear (`(CMD & 0x0E) == 0`) produced no steady rotation, even with `0x20` set.

[Espruino's related controller](https://www.espruino.com/modules/mouldking.js)
packs two signed motor settings into one byte. The help screens of the train's
phone app also show separate motor controls A through D. This is evidence for a
possible second channel. The KC450 tests show a small effect from one additional
bit on the measured wheels. They cannot establish what another port does.

## Method

The test firmware used the [bench configuration](bench.md), standard polarity and a 1500 ms full
ramp. Each isolated trial paired again, checked the receiver light, requested a
target from zero, sent an immediate zero after about 3.35 seconds and checked the
wheels again. The test used the beacon log to align each pairing with the same
part of the advertising cycle on this dual-purpose node. Reissued trials also
requested the same target again after its nominal ramp. The transmitter receives
no confirmation from the train. The light is a pairing check, and a request in
the log cannot prove reception.

The camera followed one mark on each wheel. At 30 frames/s a wheel moving at
−22.7 turns/s can appear to turn at +7.3. At 40 frames/s the same wheel appears
to turn at +17.3. The earlier 30 fps observations and the faster session agreed
on this interpretation for settings 1–5 and 7. The nominal 60 fps camera mode
usually delivered about 40 fps with some variation.

The offline fit uses frame timestamps, the calibrated sign (forward negative
in this view), and a 1.5–32 turns/s search range. Each 0.8 second window
requires both wheels to agree to within 0.5 turns/s. Adjacent windows overlap
by 0.4 seconds. A result requires consistent windows, including one centered
within 1.6 seconds of the stop request. A short burst during the ramp is
insufficient. A missing result can mean stillness, an interrupted transmission,
a frequency outside the search range or poor tracking. Rates are estimates.
The number of decimal places in the CSV reflects fit resolution, not accuracy.

## Drive frame tests

To check whether the five zeroed payload bytes (`ID0 ID1 ID2 b3 b4 b5 b6 b7 b8
b9`, with `b9 = 0x40`) carry finer PWM resolution or whether the `0x20` lift was
a ramp artifact, a temporary diagnostic firmware sent seven-byte payloads directly
from rest without ramping. Results are recorded in
[raw-payload-trials.csv](raw-payload-trials.csv) (5 batches, 62 trials):

| Probe group | Tested payloads (`b3..b9`) | Result |
| --- | --- | --- |
| Direct no-ramp `0x20` check | `09` vs `29` (fwd); `08` vs `28` & `0C` vs `2C` (rev) | Same lift without ramping: +0.73 fwd (settings 1–2), +0.75–0.80 rev (settings 1–2), +0.15–0.20 rev (settings 5–6) |
| Reverse `0x10` check | `08` vs `18` | Matched (`16.90` vs `16.83` turns/s); no `0x10` effect in reverse |
| Direct no-ramp top tiers | `0B/2B`, `07/27`, `0F/2F` (A/B/B/A) | No separation (settings 9–10: 27.05 vs 27.05–27.08; settings 11–12 and 13–14 followed smooth drift) |
| Additional CMD values | `D9`, `E9`, `F9`, `F1` (`b4..b8 = 00`, `b9 = 40`) | Same rule: `D9` = 16.68 (`09` = 16.65); `E9` = 17.48, `F9` = 17.58; `F1` stopped |
| Bytes `b4..b8` with `b3 = 0x09` | Each of `b4..b8` set to `FF` (`0F`/`F0` on `b4`, `b5`) | No effect (all 17.00 → 16.70 along baseline drift, trailing `09` = 16.70) |
| Bytes `b4..b8` with `b3 = 0x00` | `b4 = FF`, `b5 = FF`, and `b4..b8 = FF FF FF FF FF` | No wheel motion (`no lock`) |
| Trailer/opcode byte `b9` | `00, 01, 10, 20, 41, 42, 44, 48, 50, 60, 80, C0, FF` | All 13 ignored (`no lock`); only `b9 = 0x40` drove the motor |

## Chip capability

[Panchip's PAN125 SDK listing](https://bbs.panchip.com/forum.php?mod=viewthread&tid=7520)
includes a product sheet and an HS16F3211 manual. The
[MCU selection table](https://www.china-chip.com/upload/2021/08/30/1630310442750384bsh.pdf#page=18)
lists three 8-bit and three 12-bit PWM channels for that part. A full-width
timer can therefore represent 256 or 4,096 duty codes, depending on the channel.
Practical resolution depends on timer setup, motor driver, friction, load and
the firmware's command decoder. The product family documentation does not
identify the specific PWM output used by this train or its phone app format.

## Reproducing the measurement

This procedure is specific to my Logitech Brio and the Bluetooth beacon on my HVAC proxy. Only run it if your node emits the same beacon log and your camera supports the capture settings. Substitute your own host, node name, train ID and wheel coordinates.

Use the [bench configuration and camera session](bench.md). The example tests forward commands `0x09` and `0x05` (settings 1 and 3). The paired runner depends on the beacon log
message from the tested configuration, the Python dependencies in the ESPHome
environment, and NumPy in the system Python. Check coordinates on your own
320×240 preview. Each wheel argument is center x, center y, radius in pixels.
The LED takes x and y. The coordinates below are specific to the test jig.
Use only on a secured train with the wheels clear, other outputs disconnected
and the power switch accessible. The live command moves the motor.

```sh
.venv-esphome/bin/python tools/paired_survey.py \
  --host train-proxy.local --node train-proxy --train-id BF:7D:35 \
  --left 139 191 13 --right 209 185 13 --led 170 141 --repeat --live 4 2
```

Add `--reverse` for reverse trials. The runner writes timing, signal projections
and command data under `.build/`. Ctrl+C during a drive requests an immediate
stop. If the receiver fails to respond, cut power. Use the calibrated direction
and frequency bound for your rig when reducing the numerical data. For this
test they were as follows.

```sh
OPENBLAS_NUM_THREADS=1 python3 tools/bench_results.py \
  --forward-sign -1 --maximum 32 .build/wheel-*.jsonl > .build/trials.csv
```

The expected command is computed from the request. The optional TX log column
records the node's reported command bytes in order, including ramp and stop.
It was enabled starting in batch 7. Earlier runs lack those logs. Skipped
trials have no motor command. Camera images, credentials and node identifiers
are excluded from the published table.
