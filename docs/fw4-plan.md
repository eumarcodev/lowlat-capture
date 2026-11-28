# FW4 plan: firmware genlock for the MS2131 (flash write)

Status: **plan, nothing written to flash.** Each step below has a gate; the owner approves every
step that writes to the flash.

Why: FW3 showed the latency is set by the output phase (~14 ms between best and worst) and that
holding the phase works (loopback, PC-side: mean 38.8 ms, p95 44 ms, few stutters). The PC-side loop
needs the loopback's frame stamps, so it cannot help a console. Only the firmware sees the HDMI
input frame timing (`0xE160`), so a genlock that helps a PS5 has to run in the firmware.

Target build: our stock image, `Apr 09 2025`, code length `0xf4c7`, SHA-256
`22c054b0cd8635267b654287e861d0f5abee19e323b51ef964b28170545eba9b`. The patch tool refuses any other
image. Evidence: [FW1](evidence/fw1-research-2026-11-28.md), [FW2](evidence/fw2-analysis-2026-11-28.md),
[FW3](evidence/fw3-phase-sweep-2026-11-28.md).

## Risk and recovery

| Failure | Recovery | Confidence |
|---|---|---|
| Patched firmware runs but misbehaves; USB/HID still up | Write the backup over HID (`ms213x_flash` protocol, as for the patch) | High (same path as the write) |
| Write interrupted, or image with a bad checksum | Chip falls back to its mask ROM (USB `534D:2130`), which still accepts flash writes over HID | Medium: documented by ms-tools and danilobreda, **not tested on our card** |
| Valid image that hangs before USB comes up | No HID. Program the SPI flash chip directly with a CH341A programmer and a SOIC-8 clip | High, if the programmer is at hand **before** the first write |

Rules:
- Before the first write: identify the flash chip (open the card, photo of the chip marking), and have
  the CH341A + SOIC-8 clip at hand and tested by **reading** the chip once, compared with the HID
  backup.
- Every image is built from the verified backup by a script, never edited by hand; header and code
  checksums recomputed and checked; code length at most `0xfba0` (largest vendor build).
- Writes use erase → program → read back and compare, retry, and restore the backup on failure
  (`ms2131_flash.py` behaviour). Never unplug during a write.
- The vendor firmware is never committed or published. Only the patch script is published; it
  applies to the user's own backup after a SHA-256 check (danilobreda's model).

## Steps

### FW4.0 Preparation (no writes)

- Owner: buy a CH341A programmer + SOIC-8 clip; open the card and photograph the flash chip.
- Read the flash chip with the programmer; it must equal the HID backup byte for byte.
- Volatile checks over HID, rarely (HID traffic slows the output): write and read back a test
  pattern at XDATA `0x5C00–0x5C7F` to confirm it is RAM and nothing overwrites it during a capture.
- Write `tools/fw-probe/patch_genlock.py` (image builder) and an 8051 test harness that runs the new
  routine's bytes against simulated inputs (input/output edges, frozen edges, jitter), as danilobreda
  did with his emulator and closed-loop simulation.

Gate: programmer read == backup; RAM area confirmed; simulator tests pass.

### FW4.1 Write-path test (first flash write)

Image = backup with only the build timestamp bytes `0x0C–0x0F` changed. Those bytes are outside both
checksums, so the code is identical. Proves erase/program/verify and that the card boots our writes.

Gate: card boots, `B5` read of the header shows the new timestamp, loopback run unchanged
(mean within noise of a stock run), PS5 picture OK. Owner approval before writing.

### FW4.2 Genlock routine, disabled by default

Patch (all in the free area after `0xf4c7`):

1. Hook: at `0x5110` replace `lcall 0xb525` with `lcall <genlock>`; `<genlock>` calls `0xb525`
   first, then runs the genlock body and returns. Same length, every main-loop pass.
2. State in XDATA `0x5C00…` (reset at boot): enable flag, target, dead band, step, passes per input
   frame, last error, a log of the last 64 phase readings. Settable over HID for tuning (rare writes).
3. Body, only when enabled **and** input 1920x1080 ~60 Hz (`0x22B3` record), output 1920x1080 at
   60 fps (IRAM `0x32` = 60), YUY2 (IRAM `0x30` = 2), stream running:
   - count main-loop passes since the last `0xE160` bit 0 toggle (input frame);
   - at each `0xF1AC` change (output frame), phase = passes since the input edge; error = phase −
     target;
   - steer htotal around its base (`0x1BC1`): base − step / base / base + step, with a dead band,
     written only when the value changes (htotal is the knob that worked both ways in FW3);
   - ignore a reading when no input edge was seen in the last 1.5 input frames (danilobreda's fix for
     sparse `0xE160` toggles);
   - while active, zero the Timer 1 trim streak counters `0x1C42`/`0x1C45` so the stock loop does not
     fight the genlock.
4. Disabled (flag 0) the routine only calls `0xb525`: stock behaviour.

Gate: boots with genlock disabled, loopback and PS5 behave like stock (FW4.1 numbers). Owner approval
before writing.

### FW4.3 Tuning (volatile, over HID)

Enable the genlock with a HID write, then sweep the target in the loopback, a few HID writes per
step, reading the log only between runs. Pick the target with the lowest stable latency and margin
from the slip point (FW3 floor: ~36.5 ms). Measure the main-loop pass rate from the log (needed to
turn milliseconds into passes).

Gate: a 3-minute loopback run with mean ≤ 37.5 ms (≥ 3 ms below the F2 mean 41.8, above the noise),
≤ 1 slip per minute, no restarts (IRAM `0x48`).

### FW4.4 Genlock enabled by default

Bake the chosen target and the enable flag into the image. Test:
- loopback: three 3-minute runs (mean, p95, slips), 60.000 Hz and 59.94 Hz generator;
- PS5 (59.94 Hz): `lowlat-probe capture` frame intervals and slips, and a phone test;
- 1 hour soak with the PS5 (no freezes, no watchdog restarts);
- other modes untouched: 720p, 4K input, MJPEG, 30 fps capture.

Gate: all pass. Then publish the patch script with the measured results.

## Open questions

- Our main-loop pass rate (danilobreda: ~8,000/s on his build). Below ~2,000/s the phase resolution
  (~0.5 ms) gets coarse.
- Whether `0xE160` toggles reliably at 1080p60 when the genlock holds the phase (danilobreda saw it
  toggle only now and then away from the lock point).
- Whether vtotal works as a knob from the firmware: in FW3 every vtotal write came with HID traffic,
  which by itself slows the output. htotal is the safe first choice.
- A 59.94 Hz source needs the output at 59.94 too; the htotal steps must cover ±0.1 % around the base.
