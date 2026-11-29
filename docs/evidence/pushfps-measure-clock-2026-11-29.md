# PushFPS plan step 3: a measurement clock drawn into PushFPS's own frame

Date: 29 November 2026, night (UTC-3). Same PC and generator as
[pushfps-lowest-latency-2026-11-28.md](pushfps-lowest-latency-2026-11-28.md): AMD Radeon RX 9070 XT,
Samsung QN90F over HDMI at 3840×2160 165 Hz (VRR on, Windows' dynamic refresh rate off),
`lowlat-probe gen --output 1 --windowed` (60 fps) into the card.

## Why

The phone test ([measurement.md, section 4](../measurement.md#4-phone-test-what-reaches-the-eye)) needs a native
clock next to the captured one. `lowlat-probe counter` is its own window, and a window over a full-screen
app makes the desktop compose the screen again: it adds the delay being measured. `lowlat-view` avoids this
by drawing its own clock into its frame. Step 3 gives PushFPS the same.

## The change

In PushFPS at [eumarcodev/PushFPS](https://github.com/eumarcodev/PushFPS), branch `feat/measure-clock`, commit
`e5afe8a8` (on top of step 2; not pushed yet):

- off unless switched on: preference `pushMeasureClock`, Settings → playback, "Measurement clock";
- PushFPS draws the native clock in the format `tools/phone-reader/read_clocks.py` reads: a black 10:3 panel,
  7 seven-segment digits of QPC milliseconds, digit width = picture width / 64, left of the generator's clock
  and on its rows, as `lowlat-view` does;
- the value is the predicted time the panel's row reaches the screen, from the output's raster position
  (`D3DKMTGetScanLine`): with tearing when the raster next passes the row, otherwise after the next vertical
  blank. The same model as `lowlat-view`'s own clock;
- drawn with cleared rectangles of the render target (no shader), after the picture, before `Present`.

## Build

First local build of PushFPS on this PC: MSVC 14.44, Qt 6.8.3, the FFmpeg 9.0.1 and SDK trees already under
`E:\projects\pessoal\deps` and `build\veyra-ffmpeg`, with Remote Play, Moonlight and Xbox off (not needed for a
capture card). That configuration did not compile at first: PushFPS's Discord status members stood inside the
Remote Play `#ifdef`. Fixed in its own pull requests,
[eumarcodev/PushFPS#1](https://github.com/eumarcodev/PushFPS/pull/1) and
[DosukaSOL/PushFPS#41](https://github.com/DosukaSOL/PushFPS/pull/41). The locally built `PushFPS.exe` ran from a
copy of the 4.5.9 install (same Qt 6.8.3 and FFmpeg DLL names).

## Checked

| Check | Result |
|---|---|
| `veyra_push_measure_clock_tests` (MSVC): digits read back with the phone reader's seven-segment rule at 1280×720 to 3840×2160, placement left of the captured clock and on its rows, raster prediction | 0 failures |
| PushFPS QML tests, 27 `tst_push_*` files (local runner, software renderer) | 383 passed, 0 failed |
| Clean data dir, "Lowest latency" on, clock on, PresentMon 20 s | Hardware: Independent Flip 100 %, `Present` → screen 0.85 / 0.91 ms p50/p95 (same as without the clock) |
| `read_clocks.py` on a desktop screenshot of that run (`--calib-frame 0`) | both panels found, both clocks read cleanly |

The delay the screenshot gives (22 ms) is not a measurement: a desktop screenshot is not taken at scan-out.

## What is not known

- Whether the predicted scan-out time matches what a phone films. Check it once with a 240 fps video before
  trusting the clock, as for `lowlat-view`.
- The end-to-end delay of PushFPS in full screen: that is the phone test, the last step of the plan.
