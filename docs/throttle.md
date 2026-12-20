# KC450 throttle measurements

The numbers on the original controller are input labels. This experiment ranks
them by wheel motion. Only the two wheel marks of the raised train were measured.
The phone slider, motor shaft, other outputs, battery voltage and loaded train speed
were outside the measurement.

## How the original seven work

In the original ESPHome source, forward uses twice the label plus one, and reverse
uses twice the label. The transmitter then reverses each byte before whitening.
Consequently, the three magnitude bits occur in the opposite order in the packet.
For example, forward 4 is command 0x09. Reversing the bits gives 0x90. Forward 2
is 0x05, which becomes 0xA0. The high four bits at that stage are consistent with
one direction bit and a magnitude of 1 or 2 respectively. This predicts the full
ascending sequence 4, 2, 6, 1, 5, 3, 7. The camera can check this prediction
independently of the order used to capture the original commands.

[Espruino's related controller](https://www.espruino.com/modules/mouldking.js)
packs two signed motor settings into one byte. The help screens of the train's
phone app also show separate motor controls A through D. This is evidence for a
possible second channel. The KC450 tests show a small effect from one additional
bit on the measured wheels. They cannot establish what another port does.

## Method

The test firmware used the raw mapping, standard polarity and a 1500 ms full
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
on this interpretation for 1, 2, 4, 6, 18 and 20. The nominal 60 fps camera mode
usually delivered about 40 fps with some variation.

The offline fit uses frame timestamps, the calibrated sign (forward negative
in this view), and a 1.5–32 turns/s search range. Each 0.8 second window
requires both wheels to agree to within 0.5 turns/s. Adjacent windows overlap
by 0.4 seconds. A result requires consistent windows, including one centered
within 1.6 seconds of the stop request. A short burst during the ramp is
insufficient. A missing result can mean stillness, an interrupted transmission,
a frequency outside the search range or poor tracking. Rates are estimates.
The number of decimal places in the CSV reflects fit resolution, not accuracy.

## Original outputs in both directions

These are individual matched runs in turns per second. The second forward test
used the shuffled sequence 7, 4, 1, 6, 3, 2, 5. Each target began from rest.
The first forward column uses the first tracked result for each setting. The
first attempt at 4 changed speed within the run and was excluded. See the
[numerical trial log](throttle-trials.csv) for the full series in test order.

| Raw setting | First forward | Reverse | Shuffled forward |
| ---: | ---: | ---: | ---: |
| 4 | 17.40 | 17.13 | 16.78 |
| 2 | 22.63 | 22.25 | 22.05 |
| 6 | 25.23 | 24.78 | 24.55 |
| 1 | 26.58 | 26.28 | 26.05 |
| 5 | 27.53 | 27.10 | 26.95 |
| 3 | 27.95 | 27.58 | 27.63 |
| 7 | 28.65 | 28.60 | 28.43 |

All three columns have the same rank order. Speeds drift between runs.
A difference between two isolated measurements is insufficient to demonstrate
a new setting. For example, raw 100 gave 16.38 and the following 4 gave
16.40. Command bit 0x20, equivalent to adding 16 to a raw setting with that
bit clear, deserves a separate check. In batch 2, 4 and 20 gave 17.40 and
18.40. In batch 6, 20 and the following 4 gave 17.38 and 16.38. That
comparison held in both test orders.

### Effects smaller than a full original step

Batch 7 alternated paired trials and included both orders. The debug log
confirmed each intended final command and the following zero. For each pair,
setting the same 0x20 bit consistently increased the fitted rotation rate.

| Input | Command | Fitted turns/s in trial order |
| ---: | ---: | --- |
| 2 | 0x05 | 21.88, 21.90 |
| 18 | 0x25 | 22.45, 22.45 |
| 6 | 0x0D | 24.55, 24.43, 24.53, 24.55 |
| 22 | 0x2D | 24.73, 24.68, 24.70, 24.70 |

The 6/22 differences are small compared with drift over the full session.
They persisted across four paired trials in batch 7 and across all 11
alternating transitions in batch 9 (`throttle % 8 == 6`, inputs 14–94).

### Full 1–100 forward survey and upper-bit checks

Batches 8–15 completed all remaining forward inputs from 1 through 100, grouped
by `throttle % 8` with interleaved `0x20`-on and `0x20`-off trials:

- **Multiples of 8 (`8`–`96`):** All 12 produced no steady wheel motion (`no
  lock`), including `16, 24, 48, 56, 80, 88` where bit `0x20` is set, while
  bracketing `4` anchors tracked at 17.43 and 17.55 turns/s.
- **Bit `0x20` (`+16`) across all seven tiers:** Reproducible increases held
  across all inputs on the bottom three tiers (`throttle % 8` of `4`, `2`, and
  `6`, roughly +0.7–1.0, +0.4–0.5, and +0.20–0.25 turns/s respectively). On the
  top four tiers (`1`, `5`, `3`, `7`), both the grouped sweeps and direct
  paired A/B/B/A checks (`1/17`, `5/21`, `3/19`, `7/23`) showed no clear
  separation on the unloaded rig. Because an unloaded DC motor flattens out near
  full duty cycle, small duty-cycle differences at the top four tiers could still
  separate under the weight of the full train on track.
- **Other byte-3 bits (`0x10`, `0x40`, `0x80`):** None produced a consistent
  speed change at any tier, including at `throttle % 8 == 4` where unloaded
  sensitivity is highest (~5.3 turns/s per full tier). One batch-8 trial of `42`
  (`0x55`) stayed at 28.10 turns/s after dropping the final packet from ramp
  step `0x4F`; retesting `42` in batch 9 settled at 21.70 next to `2` at 21.65.

### Raw 10-byte payload probe (bytes 4–9 and high byte-3)

To check whether the five zeroed payload bytes (`ID0 ID1 ID2 b3 b4 b5 b6 b7 b8
b9`, with `b9 = 0x40`) carry finer PWM resolution or whether the `0x20` lift was
a ramp artifact, a temporary diagnostic firmware sent raw 7-byte tails directly
from rest without ramping. Results are recorded in
[raw-payload-trials.csv](raw-payload-trials.csv) (5 batches, 62 trials):

| Probe group | Tested payloads (`b3..b9`) | Result |
| --- | --- | --- |
| Direct no-ramp `0x20` check | `09` vs `29` (fwd); `08` vs `28` & `0C` vs `2C` (rev) | Same lift without ramping: +0.73 fwd (`4/20`), +0.75–0.80 rev (`4/20`), +0.15–0.20 rev (`6/22`) |
| Reverse `0x10` check | `08` vs `18` (`4` vs `12` rev) | Matched (`16.90` vs `16.83` turns/s); no `0x10` effect in reverse |
| Direct no-ramp top tiers | `0B/2B`, `07/27`, `0F/2F` (A/B/B/A) | No separation (`5/21`: 27.05 vs 27.05–27.08; `3/19` & `7/23` followed smooth drift) |
| Untested byte-3 > 100 | `D9`, `E9`, `F9`, `F1` (`b4..b8 = 00`, `b9 = 40`) | Same rule: `D9` = 16.68 (`09` = 16.65); `E9` = 17.48, `F9` = 17.58; `F1` stopped |
| Bytes `b4..b8` with `b3 = 0x09` | Each of `b4..b8` set to `FF` (`0F`/`F0` on `b4`, `b5`) | No effect (all 17.00 → 16.70 along baseline drift, trailing `09` = 16.70) |
| Bytes `b4..b8` with `b3 = 0x00` | `b4 = FF`, `b5 = FF`, and `b4..b8 = FF FF FF FF FF` | No wheel motion (`no lock`) |
| Trailer/opcode byte `b9` | `00, 01, 10, 20, 41, 42, 44, 48, 50, 60, 80, C0, FF` | All 13 ignored (`no lock`); only `b9 = 0x40` drove the motor |

Together, these bench measurements establish **10 reproducible moving speeds**
on the unloaded rig (the 7 original tiers plus 3 smaller `0x20` steps on the
bottom three tiers), rule out bytes 4–8 and the other upper bits of byte 3 as
fine-speed controls in the `0x40` drive frame, and leave open whether bit `0x20`
also separates the top four tiers under track load (up to 14 speeds) or whether
the phone app uses a different frame format altogether. As of v1.2.0, the
default firmware and Home Assistant integration expose a 0–14 numeric box
mapping 1:1 to all seven primary tiers paired with their `0x20` steps (assuming
the `0x20` step applies across all seven tiers under load), while raw 0–100
mode remains available via `ordered_throttle: false`.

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

Use the raw firmware and the separately authorized camera session described
in the [README](../README.md). The paired runner depends on the beacon log
message from the tested configuration, the Python dependencies in the ESPHome
environment, and NumPy in the system Python. Check coordinates on your own
320×240 preview. Each wheel argument is center x, center y, radius in pixels.
The LED takes x and y. The coordinates below are specific to the test jig.
Use only on a secured train with the wheels clear, other outputs disconnected
and the power switch accessible. The live command moves the motor.

```sh
.venv-esphome/bin/python tools/paired_survey.py \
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
trials have no motor command. Raw images, credentials and node identifiers
are excluded from the published table.
