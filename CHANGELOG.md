# Changelog

All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
versions: [SemVer](https://semver.org/).

## [Unreleased]

### Added

- `lowlat-probe gen --hitch-every S [--hitch-pair-ms MS]`: game hitches on demand (one picture a refresh longer,
  the next a refresh shorter, odd bursts late and even ones early), unit test `hitch_test`.
- `docs/evidence/pushfps-hitch-pair-phase-2026-11-29.md` and README rows: the second group of real frames on the
  PS5 (34–36 ms) was game hitches lifting PushFPS's learned pair phase for a second; fixed in eumarcodev/PushFPS
  4.5.9.3 and measured with the generator hitching (p95 32.5 → 25.7 ms) and on the PS5.
- `docs/evidence/pushfps-target-60-vs-120-2026-11-29.md` and README rows: why a target of 60 FPS cost more
  than 120 with FSR 2X and a 30 fps game. A cap equal to the output held each frame to the session's first
  present (real frames 24.9–30.6 ms against 24.8 ms), and PushFPS's per-second capture → Present p95 kept
  40 s of history (33.7–42.6 ms for frames that took 25–31). Fixed in eumarcodev/PushFPS (both targets
  24.3–24.6 ms after), and the GTA VI preset now reaches the kept setting in one click. Also: the card was
  read back on FW4.5c (the latest). Measured again on the released build eumarcodev/PushFPS 4.5.9.2 from a
  clean install: both targets 24.3–24.7 ms p50 (PresentMon: Independent Flip, 60 fps); the GTA VI preset
  25.3 ms p50; its 3 HUD areas, measured on their own in alternated pairs, cost about 0.5 ms. On the PS5 with GTA VI the released build gives the same for both targets (25.5–28.4 ms
  p50, p95 about 35 ms in both) and the HUD areas cost about 0.5 to 1 ms. The FW4.2 / FW4.4 checks on the PS5 were closed
  as not needed (evidence only, no firmware change).
- `docs/evidence/pushfps-ps5-gta6-2026-11-29.md` and a README table: PushFPS with GTA VI on the PS5 (FSR 4
  frame generation 2X, FSR 4.1 upscaling to 4K, "60→30", full screen). Game fps 30, target 120 and "Lowest
  latency" measured 25.7 ms capture → Present (against 33.3 and 35.3 ms for the two other settings
  played) and was kept; the recommendation now names FSR 4 frame generation. FSR 3.1 was not played.
- `lowlat-probe gen --motion PX`: a moving scene under the stamps and clock (a sunset city panning PX
  pixels a second with an object moving over it, the same speed at any `--content-fps`); without it the
  picture is the grey one as before. `tests/motion_test.cpp`.
- `docs/evidence/pushfps-fg-quality-motion-2026-11-29.md` and a README table: PushFPS's frame quality
  test with that scene, FSR 4, FSR 3.1 and AMD FRC at 30 and 60 fps of content and two pan speeds, 36 runs
  from a clean install. At the gap of a 30 fps game in play FSR 3.1 gains 0.79–0.83 dB over a plain blend,
  AMD FRC 0.87 to −0.06, FSR 4 0.13–0.34. The recommendation now names FSR 3.1 or FSR 4 frame generation.
- README: a trademarks section (the project is independent; GTA belongs to Take-Two / Rockstar Games,
  PlayStation to Sony), and a new entry in the AI's mistakes (two test series running at once).
- `docs/evidence/pushfps-fg-amd-4k-2026-11-29.md` and a README section: PushFPS frame generation on
  AMD at 4K 2X with FSR 4.1 upscaling, by method, for 60 fps content and for a simulated 30 fps game
  (GTA VI on a base PS5). At 30 fps FSR 4 and FSR 3.1 take 24.7 ms on the PC and AMD FRC 25.5 ms, all
  at an even 60 fps; at 60 fps FSR 4 is the steadiest (16.6 ms). Picture quality not compared yet.
- README: engineering principle 11, test the real use case (GTA VI at 30 fps on a base PS5), and that
  goal in the Portuguese README's reasons for the project.
- `lowlat-probe gen --content-fps N`: each content frame is held for `gen-hz / N` refreshes, as a
  game at 30 fps in a 60 Hz signal (GTA VI on the PS5); the clock shows when the content first
  reached the screen.
- `docs/evidence/pushfps-window-composition-2026-11-29.md`: step 4 of the PushFPS plan (changed in
  eumarcodev/PushFPS, #4). While a picture plays in a window, PushFPS's "Lowest latency" hint says the
  desktop compositor adds up to two refreshes (12 ms at 165 Hz; measured 11.8–12.9 ms composed in a
  window, 0.85 ms independent flip in full screen, the same before and after the change).
- `docs/evidence/pushfps-measure-clock-2026-11-29.md`: step 3 of the PushFPS plan (changed in
  eumarcodev/PushFPS). PushFPS draws the phone test's native clock into its own frame, off unless
  switched on; full screen stays in independent flip (0.85 ms) and `read_clocks.py` reads both clocks.
  First local build of PushFPS on the reference PC.
- `docs/evidence/pushfps-lowest-latency-2026-11-28.md`: step 2 of the PushFPS plan (changed in
  eumarcodev/PushFPS). "Lowest latency" with frame
  generation off presents with tearing: `Present` to screen 3.9 → 0.8 ms on a fixed 165 Hz, 24–33 →
  under 1 ms with VRR and Windows' dynamic refresh rate on (which holds the desktop at 60 Hz), equal
  with VRR running. The TV needs Game Mode for VRR.
- README: engineering principle 2, every test starts from a clean install (the app back to its
  installed defaults, only the settings under test changed). PushFPS was removed from the
  measuring PC for this.
- `docs/evidence/pushfps-clean-install-2026-11-28.md`: PushFPS 4.5.9 measured again from a clean
  install. Frame generation with upscaling reaches independent flip in full screen (0.39 ms p50
  `Present` to screen with tearing, 3.7 ms with the default vsync); a notice over the picture forces
  composition for about 3 s. The baseline's "never reaches independent flip" is corrected there.
- `tools/fw-probe/genlock_ctl.py`: controls the FW4.2 genlock routine over HID (volatile; writes
  only its XDATA state block).
- FW4.1b, FW4.2 and FW4.3 results on the reference card: both images written and verified, both
  boot. With the genlock tuned over HID (target 17 passes, step 3), the loopback mean is 35.98 ms
  with 0 slips in 3 minutes (stock: 41.6 ms, 6.3 slips/min).
- FW4.4 image (`patch_genlock.py genlock-on`): the genlock turns itself on at power-up with the
  FW4.3 parameters, with no HID write. On the reference card, a 2 h loopback soak at 60 Hz gave
  mean 36.45 ms, p95 40.90 and 1.0 slip/min, with 0 restarts. Against stock: mean −12.4 %, p95
  −17.1 %, slips −84 %. 59.94 Hz and 4K input are held as well; the PS5 test is still open.
- README: firmware evolution table (stock → FW4.4) with the gains.
- `tools/fw-probe/frsb_ctl.py`: volatile fast-readout and single-buffer experiments over HID
  (output geometry, pixel clock divider, frame-memory window W1).
- Single buffer (W1 = W0) with the genlock at target 30, volatile on the reference card: mean
  20.84 ms, p95 22.16, 0.7 slips/min in 3 minutes (stock 41.6 ms; −50 %). A 240 MHz pixel clock
  corrupts the image.
- FW4.5c image (`patch_genlock.py genlock-sb`): the single buffer and genlock target 30 in flash.
  On the reference card, a 20-minute loopback soak at 60 Hz gave mean 21.08 ms, p95 22.20 and 0.8
  slips/min, with 0 restarts (stock: −49 % on the mean). The superseded FW4.5 and FW4.5b builds
  toggled the single buffer on the hardware. `genlock_ctl.py` shows the single-buffer state and
  gains `sbmode 0|1`.
- Phone test with FW4.5c: HDMI in → photons with PushFPS is 46 ms (median, p5 35, p95 57) against
  62 ms with stock.
- `lowlat-view` (`src/viewer/`): own low-latency viewer. It does Media Foundation YUY2 capture, a
  D3D11 YUY2 → RGB shader and a borderless flip-model swap chain with tearing, presenting on the
  capture thread as soon as each frame arrives. It measures itself: it reads the generator's clock
  from each captured frame and draws its own predicted scan-out clock next to it. With FW4.5c: 24.3
  ms from the source's display to the screen row (p50, p5 21.6, p95 26.9) and 0.37 ms from arrival
  to `Present`. PresentMon shows `Hardware: Independent Flip`
  ([evidence](docs/evidence/viewer-2026-11-28.md)).
- Phone test of `lowlat-view` with FW4.5c: HDMI in → photons 25 ms (median, p5 21, p95 35, 14,775
  frames), against 46 ms with PushFPS and 62 ms with stock. The self-measurement agrees with the
  phone within 1 ms on 14,622 matched frames.
- README (en, pt-BR): reference PC and USB port (CPU-attached xHCI, SuperSpeed); ai-memory credited;
  the engineering principles section moved before the reference card.
- `stamp::readDigits` and `stamp::clockBox`: read the generator's seven-segment clock back from a
  picture (unit tested).

### Fixed

- `lowlat-probe`: exclusive fullscreen failed with `DXGI_ERROR_NOT_CURRENTLY_AVAILABLE` on every
  run after the first in a script (the Windows foreground lock), so the generator silently fell
  back to a borderless window at the desktop rate. It now takes the focus through the foreground
  thread's input queue and retries.
- `tools/fw-probe/flash_write.py`: a write cut off mid-page left the firmware's page-write byte
  counter shifted (the setup report does not clear it), so every later write, the restore
  included, programmed shifted pages. The writer now realigns the counter on the erased flash
  before each attempt.

### Changed

- `tools/phone-reader/read_clocks.py`: the native clock is the panel left of the captured clock and
  on its rows when there is one (the small `lowlat-view` clock, which blur and perspective squeeze
  below the strict 10:3 test); otherwise the two largest 10:3 panels, as before. Rereading the
  FW4.5c PushFPS video gives the same 46 ms median.
- `lowlat-view`: the own clock panel is smaller and ends one digit width before the captured
  clock's panel. Touching panels made one dark area that the phone reader could not split.
- The capture backends are now the `lowlat_capture` library, shared by `lowlat-probe` and
  `lowlat-view`. With `CaptureOptions::deliverPixels`, the Media Foundation backend hands the
  locked frame buffer to the sink.
- `flash_write.py` writes the header page last and programs the `3C C3` signature only after a full
  read-back of everything else, so an interrupted write leaves no valid signature.

## [0.4.0] - 2026-11-27

### Added

- Phone (glass-to-glass) test: `tools/phone-reader/read_clocks.py` reads both millisecond clocks
  from a 240 fps slow-motion video. `counter --bottom` places a small counter for fullscreen apps.
- Results with PushFPS 4.5.8: 62 ms windowed, 66 ms fullscreen, 72 ms with FSR 4 ML frame
  generation 2x, from HDMI input to photons ([evidence](docs/evidence/phone-test-2026-11-27.md)).
  `docs/tuning.md` updated.

### Fixed

- The exclusive-fullscreen generator was dropped whenever another window took the focus: the
  counter no longer takes the focus, and the generator re-enters fullscreen and retries failed
  presents.

## [0.3.0] - 2026-11-27

### Added

- `--gen-hz` accepts fractional rates (59.94 maps to 60000/1001).
- `docs/tuning.md` and `docs/evidence/tuning-matrix-2026-11-27.md`: API, format, 59.94 vs 60 Hz,
  2160p input and Frame Server mode measured. None changes the ~41 ms average; 60.000 Hz input
  gives the fewest stutters.
- README: what 60 Hz vs 59.94 Hz means for capture.

### Fixed

- The top stamp moved below GPU/launcher overlay toasts, which hid it for ~5 s after each fullscreen
  switch. Stamps now use a 24-bit counter with CRC-16 (no more false matches), impossible latencies
  are rejected, and unreadable captures are no longer counted as skipped frames.

## [0.2.0] - 2026-11-27

### Added

- `lowlat-probe` (C++20, D3D11, Media Foundation, DirectShow):
  - `run`: loopback latency test. Draws CRC-checked frame stamps at the top and bottom of every
    frame on a spare GPU output cabled to the card, reads them back from the capture and reports
    display -> app latency (p50/p95/p99), repeated, skipped and torn frames, as CSV and JSON.
  - `capture`: capture-only frame rate and interval jitter for any source.
  - `gen` and `counter`: generator-only output and a native millisecond clock for the phone test.
  - `list`: display outputs and capture formats.
- `docs/measurement.md`: how to run the measurements.
- `docs/evidence/baseline-2026-11-27.md`: first baseline. Display -> app is 33-49 ms on the
  MS2131-class card, set by the phase of its unlocked output clock; API paths are equal within noise.

## [0.1.0] - 2026-11-27

### Added

- Project plan (`docs/PLAN.md`) and device evidence for the MS2131-class `USB3 Video` card.
- `tools/usb-probe`: read-only USB/UVC descriptor dump (`uvcdump.ps1`) and decoder (`uvcparse.py`).
- Repository setup: MIT licence, gitflow, contribution guide, CI build, issue and PR templates.
