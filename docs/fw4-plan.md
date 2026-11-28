# FW4 plan: firmware genlock for the MS2131 (flash write)

Status: **FW4.0 done (2026-11-28), nothing written to flash.** Each step below has a gate; the owner
approves every step that writes to the flash. FW4.0 results:
[fw4-0-prep-2026-11-28.md](evidence/fw4-0-prep-2026-11-28.md).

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
| Patched image whose main loop hangs (genlock bug) | HID is still answered: the vendor HID dispatcher runs inside the INT0 interrupt, not in the main loop (FW4.0). Write the backup over HID | High for a hang at main-loop level with interrupts on (static analysis, not tested live) |
| Valid image that hangs before USB comes up, or crashes the INT0/USB path | No HID. Only an SPI programmer (CH341A + SOIC-8 clip) on the flash chip | **No programmer: accepted risk (owner decision, 2026-11-28)** |

**Owner decision (2026-11-28): proceed without an SPI programmer.** The risk of a card that only an
SPI programmer can recover is accepted. The design keeps that risk small:

- nothing changes before USB is up: the hook sits in the main loop (`0x5110`), which starts after
  init; boot, USB enumeration and the INT0 USB/HID path are byte-identical to stock;
- the HID dispatcher (`0x2083`) is reached from the INT0 ISR (`0xD595`), and `F7` read, `F8` write
  and `FE` erase all run there, so a main-loop hang still leaves the recovery path working
  (evidence below). `FF` (deferred erase) and the `FC`/`0x7F02` request need the main loop: the
  recovery tool must use `FE`, not `FF`;
- the routine has no calls, one bounded loop (the 128-byte state init), never writes IRAM or
  R0–R7, never touches `EA`/`IE`, and leaves by a tail jump to the stock `0xb525`, so the stock code
  runs at its stock stack depth;
- FW4.1 first proves the write path with a code-identical image (timestamp only), FW4.2 ships the
  routine disabled by default (stock behaviour unless a volatile HID write enables it).

Rules:
- No SPI programmer (owner decision above). If one becomes available later, read the chip once and
  compare it with the HID backup before the next write.
- Every image is built from the verified backup by a script, never edited by hand; header and code
  checksums recomputed and checked; code length at most `0xfba0` (largest vendor build).
- Writes use erase → program → read back and compare, retry, and restore the backup on failure
  (`ms2131_flash.py` behaviour). Never unplug during a write.
- The vendor firmware is never committed or published. Only the patch script is published; it
  applies to the user's own backup after a SHA-256 check (danilobreda's model).

## Steps

### FW4.0 Preparation (no writes)

- ~~Owner: buy a CH341A programmer + SOIC-8 clip~~: dropped, owner accepts the risk (above).
- **Done:** HID path when the main loop hangs: dispatcher runs in INT0, recovery commands still
  answered (static analysis).
- **Done:** XDATA `0x5C00–0x5C7F` is RAM (pattern written with `B6`, read back, unchanged after
  30 s, no capture running); no code reference to `0x5C00–0x5CFF`. Power-on content is random.
  Not yet checked: that nothing overwrites it during a capture (do it in FW4.3, before tuning).
- **Done:** `tools/fw-probe/patch_genlock.py` (image builder with a small 8051 assembler),
  `tools/fw-probe/sim8051.py` (8051 simulator) and `tools/fw-probe/test_genlock.py` (closed-loop
  tests: locked, drifting 59.94/60.06 Hz, frozen and sparse input edges, stream stop, jitter, fuzz).

Gate: RAM area confirmed; simulator tests pass. **Passed** (no programmer read, see decision).

### FW4.1 Write-path test (first flash write)

Image = backup with only the build timestamp bytes `0x0C–0x0F` changed (`19 04 09 10` →
`1a 0b 1c 01`): `python -I tools/fw-probe/patch_genlock.py timestamp` →
`fw-backup/ms2131_fw41_timestamp.bin`, SHA-256
`6d0eeab4c923c56d5b55746d897239ac89ba57f420afe7384b03ce180089f24a`. Those bytes are outside both
checksums, so the code is identical. Proves erase/program/verify and that the card boots our writes.

Gate: card boots, `B5` read of the header shows the new timestamp, loopback run unchanged
(mean within noise of a stock run), PS5 picture OK. Owner approval before writing.

### FW4.2 Genlock routine, disabled by default

Patch (all in the free area after `0xf4c7`):

1. Hook: at `0x5110` replace `lcall 0xb525` with `lcall <genlock>` (`0xf4c7`); `<genlock>` runs
   the body, then tail-jumps (`ljmp`) to `0xb525`, so the stock routine runs at its stock stack
   depth. Same length, every main-loop pass.
2. State in XDATA `0x5C00–0x5C7F`: enable (`0x5C00` = `0xA5`), signature `GL` + version, target,
   dead band, half period, period, max gap (passes), step; counters and a ring of the last 32 phase
   readings at `0x5C40`. Power-on RAM is random, so the routine clears the block and writes inert
   defaults (disabled, dead band `0xFFFF`) whenever the signature is missing. Settable over HID for
   tuning (rare writes). Layout: top of `patch_genlock.py`.
3. Body, only when enabled **and** input 1920x1080 ~60 Hz (`0x22B3` record), output 1920x1080 at
   60 fps (IRAM `0x32` = 60), YUY2 (IRAM `0x30` = 2), stream running:
   - count main-loop passes since the last `0xE160` bit 0 toggle (input frame);
   - at each `0xF1AC` change (output frame), phase = passes since the input edge; error = phase −
     target;
   - steer htotal around its base (`0x1BC1`): base − step / base / base + step (step masked to
     0–7), with a dead band, written only when it differs from the live `0xF622/23` register
     (htotal is the knob that worked both ways in FW3); leaving control (disabled, mode change,
     stream stopped) puts the base back once;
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
  Simulator: step 1 (0.042 %) cannot hold 59.94 Hz, step 3 (0.127 %) can.
- Routine cost: ~96 instructions on a pass without edges, up to ~325 at an output edge (672 once, at
  init). Our pass rate and instruction time are unknown, so FW4.3 must measure the pass rate with
  the genlock enabled.
