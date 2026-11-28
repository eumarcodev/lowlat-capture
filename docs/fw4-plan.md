# FW4 plan: firmware genlock for the MS2131 (flash write)

Status: **FW4.0 done (2026-11-28, revised after review), nothing written to flash.** Each step below has a gate; the owner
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
- the routine has no calls and no loops (no backward branch), so it cannot hang by itself; it never
  writes IRAM or R0–R7, never touches `EA`, only masks `ET1` for the two htotal byte writes, and
  leaves by a tail jump to the stock `0xb525`, so the stock code runs at its stock stack depth. A
  wild jump (corrupted code or a wrong encoding) is not covered by the INT0 argument;
- without the host-written 8-byte magic at `0x5C30` the routine writes nothing (power-on RAM is
  random); the block is initialized by the host over HID, never by the firmware;
- the sequence isolates the risks: FW4.1 proves the write path with a code-identical image
  (timestamp only), FW4.1b adds the routine and the new code length but never calls it (loader and
  checksums only), FW4.2 installs the hook with the routine disabled.

Rules:
- No SPI programmer (owner decision above). If one becomes available later, read the chip once and
  compare it with the HID backup before the next write.
- Every image is built from the verified backup by a script, never edited by hand; header and code
  checksums recomputed and checked; code length at most `0xfba0` (largest vendor build).
- Writes use `tools/fw-probe/flash_write.py`: refuses unless the current flash SHA-256 equals
  `--expect-current`, erase with `FE` (never the deferred `FF`), program, full `F7` read-back
  compare, 3 attempts, then automatic restore of the content read at the start (3 attempts). A HID
  error during an attempt (also a stalled `FE`, which erases inside the request) is a failed
  attempt: the handle is re-opened and the tool goes on; any other exception or Ctrl+C after the
  first erase ends with the DO-NOT-UNPLUG text, the current flash SHA-256 and exit 3. Only known
  images are accepted (stock backup, FW4.1, FW4.1b, FW4.2 v2) unless `--allow-unknown-image`;
  `--restore-backup` writes the verified backup whatever the flash holds (the way out of exit 3).
  Tested offline only (mock HID with injected errors, `test_flash_write.py`).
- The mask-ROM device `534D:2130` is **untested guesswork**: the path match (`MI_04` or no
  interface) and whether the ROM answers `B5`/`C5`/`C6` (used by the SPI pin mux) come from the
  reference tools, not from our card. If the card ever comes up as `534D:2130`, check those first
  with reads only.
- **Never unplug or re-plug the card during a write, or after a failed one, until a read-back
  equals a known-good image byte for byte.** While powered the card runs its old firmware from RAM
  and keeps answering HID; a re-plug boots whatever the flash holds.
- The vendor firmware is never committed or published. Only the patch script is published; it
  applies to the user's own backup after a SHA-256 check (danilobreda's model).

## Steps

### FW4.0 Preparation (no writes)

- ~~Owner: buy a CH341A programmer + SOIC-8 clip~~: dropped, owner accepts the risk (above).
- **Done:** HID path when the main loop hangs: dispatcher runs in INT0, recovery commands still
  answered (static analysis).
- **Done:** XDATA `0x5C00–0x5C7F` is RAM: pattern written with `B6`, read back, unchanged after
  30 s; not aliased (`0x0C00`, `0x1C00`, `0x3C00`, `0x7C00`, `0xDC00` + `0x7F` did not follow the
  pattern); unchanged after captures YUY2, MJPEG, NV12 1080p60, YUY2 720p60 and two 3-minute runs,
  with stream stop/start in between; no code reference to `0x5C00–0x5CFF`. Power-on content is
  random. Not checked: a USB re-enumeration (a re-plug clears the RAM anyway).
- **Done:** `tools/fw-probe/patch_genlock.py` (image builder with a small 8051 assembler),
  `tools/fw-probe/sim8051.py` (8051 simulator), `tools/fw-probe/test_genlock.py` (closed-loop
  tests: locked, drifting 59.94/60.06 Hz, frozen and sparse input edges, stream stop, jitter, fuzz,
  random RAM, strobe handling), `tools/fw-probe/flash_write.py` + `test_flash_write.py`.

Gate: RAM area confirmed; simulator and writer tests pass. **Passed** (no programmer read, see
decision).

### FW4.1 Write-path test (first flash write)

Image = backup with only the build timestamp bytes `0x0C–0x0F` changed (`19 04 09 10` →
`1a 0b 1c 01`): `python -I tools/fw-probe/patch_genlock.py timestamp` →
`fw-backup/ms2131_fw41_timestamp.bin`, SHA-256
`6d0eeab4c923c56d5b55746d897239ac89ba57f420afe7384b03ce180089f24a`. Those bytes are outside both
checksums, so the code is identical. Proves erase/program/verify and that the card boots our writes.

Write: `python -I tools/fw-probe/flash_write.py fw-backup/ms2131_fw41_timestamp.bin
--expect-current 22c054b0cd8635267b654287e861d0f5abee19e323b51ef964b28170545eba9b --yes-write-flash`.

Gate: the writer prints VERIFIED; after a re-plug the card enumerates as `345F:2131`; a full `F7`
flash read (`flash_backup.py`; the header is not in XDATA, so `B5` cannot show it) equals the image
(SHA-256 above, new timestamp at `0x0C`); loopback run unchanged (mean within noise of a stock run);
PS5 picture OK. Owner approval before writing.

### FW4.1b Code length test (routine present, never called)

Image = stock code + the genlock routine appended at `0xf4c7`, code length `0xf85a`, checksums
recomputed at the new end, timestamp unchanged, **hook not installed**, so only stock code runs:
`patch_genlock.py length` → `fw-backup/ms2131_fw41b_length_v2.bin`, SHA-256
`c298e58efeeb3a090150bbefe3892adc42bfa4c979315025e4c57c62e5cade77`. A boot failure here can only be
the loader or the checksums (longer code), not the routine.

Gate: as FW4.1 (VERIFIED, boots, `F7` read equals the image, loopback within noise). Owner approval
before writing.

**Passed 2026-11-28** ([evidence](evidence/fw4-1b-write-test-2026-11-28.md)): verified on attempt 1,
boots as `345F:2131`, read-back identical, loopback mean 41.45 ms.

### FW4.2 Genlock routine, disabled by default

Patch (all in the free area after `0xf4c7`):

Image: `patch_genlock.py genlock` → `fw-backup/ms2131_fw42_genlock_v2.bin`, SHA-256
`8ed74fc3c0dddc84d37cc575cd5b20526733a5e720ef5a6b1c3a24f08b5d9ca5` (= FW4.1b + the 2-byte hook).

1. Hook: at `0x5110` replace `lcall 0xb525` with `lcall <genlock>` (`0xf4c7`); `<genlock>` runs
   the body, then tail-jumps (`ljmp`) to `0xb525`, so the stock routine runs at its stock stack
   depth. Same length, every main-loop pass.
2. State in XDATA `0x5C00–0x5C7F`, written by the host over HID (`patch_genlock.host_block()`:
   break the magic, write parameters and zeroed state, write the magic last): magic `G L K 02` +
   complements at `0x5C30–0x5C37`, enable `0x5C00` = `0xA5`, target, dead band, half period,
   period, max gap (passes), step, strobe mode; counters and a ring of the last 32 phase readings
   at `0x5C40`. Without the magic the routine reads 8 bytes and leaves (10 instructions, no
   writes). Layout: top of `patch_genlock.py`.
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
     fight the genlock; the Timer 1 trim also writes `0xF622/23` (`0x62C2`, `0x6303`), so `ET1` is
     masked for our LO/HI pair (saved in PSW.F0, restored);
   - strobe: mode 1 writes `0xF620` = 1 only when bit 0 is clear (otherwise on a later pass); mode
     0 writes no strobe and relies on the stock watchdog `0x993B`, which re-strobes periodically, as
     the stock trim does. The base `0x1BC1` is written only by the mode setup (`0x429E`); the
     Timer 1 ISR only reads it (`0xE2F1`), so steering cannot move the base.
4. Magic present and enable ≠ `0xA5`: restores the base once if it had steered, then nothing.
   No magic: stock behaviour, no writes.
5. A soft reset keeps XDATA (startup clears only IRAM): the magic and enable survive it, so the
   host clears the enable before any reset request; a re-plug clears the block.

Gate: boots with genlock disabled, loopback and PS5 behave like stock (FW4.1 numbers). Owner approval
before writing.

**Written 2026-11-28** ([evidence](evidence/fw4-2-write-test-2026-11-28.md)): verified on attempt 1,
boots, read-back identical, loopback mean 42.25 ms, 1.3 slips/min. PS5 check still open.

### FW4.3 Tuning (volatile, over HID)

Enable the genlock with a HID write, then sweep the target in the loopback, a few HID writes per
step, reading the log only between runs. Pick the target with the lowest stable latency and margin
from the slip point (FW3 floor: ~36.5 ms). Measure the main-loop pass rate from the log (needed to
turn milliseconds into passes).

Watch the watchdog: a strobe written right before `0xb525` can still be pending when `0x993B`
strobes on the same pass; it then polls `0xF041` and may call the pipeline restart `0xE132`
(counted in IRAM `0x48`). So FW4.3 **starts with strobe mode 0** (no strobe from the routine; the
default of `host_block()`), and tries mode 1 only if mode 0 reacts too slowly. Read IRAM `0x48`
before and after every run. Also check that nothing overwrites `0x5C00–0x5C7F` while the genlock runs.

Gate: a 3-minute loopback run with mean ≤ 37.5 ms (≥ 3 ms below the F2 mean 41.8, above the noise),
≤ 1 slip per minute, no restarts (IRAM `0x48` unchanged).

**Passed 2026-11-28** ([evidence](evidence/fw4-3-genlock-tuning-2026-11-28.md)): 133 passes per input
frame (0.125 ms/pass); target 17, dead 4, half 66, period 133, maxgap 140, step 3, strobe mode 0:
mean 35.98 ms, p95 37.67, 0 slips, 0 restarts. Step 2 recovered too slowly from one disturbance.

### FW4.4 Genlock enabled by default

Bake the chosen target and the enable flag into the image. Test:
- loopback: three 3-minute runs (mean, p95, slips), 60.000 Hz and 59.94 Hz generator;
- PS5 (59.94 Hz): `lowlat-probe capture` frame intervals and slips, and a phone test;
- 1 hour soak with the PS5 (no freezes, no watchdog restarts);
- other modes untouched: 720p, 4K input, MJPEG, 30 fps capture.

Gate: all pass. Then publish the patch script with the measured results.

**Partly done 2026-11-28** ([evidence](evidence/fw4-4-genlock-on-2026-11-28.md)): the image auto-inits
the FW4.3 parameters at power-up and was written and read back byte-identical. At 60 Hz, three
3-minute runs gave a mean of 36.6–37.4 ms. A 2 h soak gave mean 36.45, p95 40.90, 1.0 slip/min and
0 restarts. MJPEG and 30 fps capture are untouched. Still open:
- the 59.94 Hz loopback and the 720p and 4K input runs (exclusive fullscreen failed while the PC
  was unattended);
- the PS5 checks.

## Open questions

- Our main-loop pass rate (danilobreda: ~8,000/s on his build). Below ~2,000/s the phase resolution
  (~0.5 ms) gets coarse.
- Whether `0xE160` toggles reliably at 1080p60 when the genlock holds the phase (danilobreda saw it
  toggle only now and then away from the lock point).
- Whether vtotal works as a knob from the firmware: in FW3 every vtotal write came with HID traffic,
  which by itself slows the output. htotal is the safe first choice.
- A 59.94 Hz source needs the output at 59.94 too; the htotal steps must cover ±0.1 % around the base.
  Simulator: step 1 (0.042 %) cannot hold 59.94 Hz, step 3 (0.127 %) can.
- Routine cost: 10 instructions without the magic, 42 with the magic and disabled, 114 on an
  enabled pass without edges, up to 355 at an output edge. Our pass rate and instruction time are
  unknown, so FW4.3 must measure the pass rate with the genlock enabled.
