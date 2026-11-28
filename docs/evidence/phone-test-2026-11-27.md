# Phone test (glass to glass), 2026-11-27

What the eye sees: the delay from the moment the GPU sends a frame into the capture card until
that frame is on the main monitor through the app under test, compared with a native clock drawn
directly on the same monitor (the monitor's own delay cancels out).

Setup: `lowlat-probe gen --output 1` (1080p60 into the MS2131-class card),
`lowlat-probe counter --output 0` on the main monitor (Samsung 3840×2160 at 165 Hz), PushFPS 4.5.8
showing the card with frame generation off and "Lowest latency" on. Phone: POCO X8 Pro Max, rear
camera, slow motion 1080p at 240 fps (native; the 960 fps mode is interpolated and blends digits).
Videos read automatically with `tools/phone-reader/read_clocks.py`.

| Scenario | Video | Frames read | median | p5 | p95 |
|---|---|---|---|---|---|
| A: PushFPS windowed (right half), counter top-left | 60 s | 12,349 of 14,560 | **62 ms** | 49 | 76 |
| B: PushFPS fullscreen, small counter (30 %) bottom-left on top of it | 51 s | 10,333 of 12,192 | **66 ms** | 53 | 78 |
| C: as A, frame generation 2x on (FSR 4 ML, RX 9000; 60 -> 120 fps) | 40 s | 5,293 of 9,712 | **72 ms** | 60 | 92 |

The 5-second means move by up to ~16 ms within each video (A 57-72, B 55-79, C 67-83): the capture
card's phase drift (up to one frame, see [baseline](baseline-2026-11-27.md)) is as large as the
differences between scenarios. So:

- **Fullscreen showed no gain** (66 vs 62 ms, within the drift). B may be slightly pessimistic: the
  counter window on top of the fullscreen app can stop Windows from using its direct fullscreen path.
- **Frame generation 2x costs about 10 ms** (72 vs 62 ms median): interpolation has to wait for the
  next real frame before it can show the one in between.
- For C the generator ran as a borderless window instead of exclusive fullscreen (exclusive
  fullscreen is dropped whenever another window takes the focus). It is the only window on that
  display, so Windows should flip it directly; to be confirmed with a loopback run.

## Split of the delay (scenario A)

| Part | ms | Source |
|---|---|---|
| Card + USB + driver until the app has the frame | ~41 | loopback, [tuning matrix](tuning-matrix-2026-11-27.md) |
| PushFPS + Windows composition + wait for the 165 Hz refresh | ~21 | 62 − 41 |
| **Total, HDMI in → photons, relative to native drawing** | **~62** | this test |

## Notes on reading the videos

- First attempt at B was unreadable: the counter window covered part of the captured clock, which
  PushFPS scales to the whole screen. `counter --bottom` now uses a small window in the bottom-left
  corner.
- The reader locates every digit cell from the union of lit pixels over 60 frames (perspective
  safe). A digit that stays "1" lights only its right segments and is anchored on its right edge.
- The units digit is often caught mid-change by the 240 fps camera; the reader takes the nearest
  pattern for that digit only (worth 1 ms). Other digits must match exactly.
- Digit height comes from the dark panel measured at its two outer margins (linear in between), so
  a panel tilted by the phone's perspective still reads; digits blurred into one run (frame
  generation) are split by the typical digit width.
