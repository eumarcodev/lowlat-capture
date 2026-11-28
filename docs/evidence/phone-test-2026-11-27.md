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
| A: PushFPS windowed (right half), counter top-left | 60 s | 12,718 of 14,560 | **62 ms** | 49 | 77 |
| B: PushFPS fullscreen, small counter (30 %) bottom-left on top of it | 51 s | 2,944 of 12,192 | **69 ms** | 52 | 81 |

The 5-second means move between ~55 and ~79 ms in both videos: the capture card's phase drift
(up to one frame, see [baseline](baseline-2026-11-27.md)) is larger than the difference between A
and B. Fullscreen showed no gain. B may be slightly pessimistic: the counter window on top of the
fullscreen app can stop Windows from using its direct fullscreen path.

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
