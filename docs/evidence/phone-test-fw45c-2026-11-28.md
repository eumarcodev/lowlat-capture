# Phone test with FW4.5c (glass to glass), 2026-11-28

This repeats scenario A of the [first phone test](phone-test-2026-11-27.md), with the card running
FW4.5c (single buffer + genlock, [evidence](fw4-5-single-buffer-2026-11-28.md)) instead of stock.

Setup:
- `lowlat-probe gen --output 1 --windowed` sends 1080p60 into the card.
- `lowlat-probe counter --output 0` draws the native clock on the main monitor (Samsung
  3840×2160 at 165 Hz).
- PushFPS 4.5.8 shows the card in the right half of the screen, with frame generation off and
  "Lowest latency" on.
- The phone (POCO X8 Pro Max, rear camera) films in slow motion at 1080p and 237.7 fps for 57 s.
- `tools/phone-reader/read_clocks.py` reads the video.

| Firmware | Frames read | Median | p5 | p95 | Spread of the 5 s medians |
|---|---|---|---|---|---|
| Stock (2026-11-27) | 12,349 | 62 ms | 49 | 76 | 57–72 (15 ms) |
| **FW4.5c** | **8,912 of 13,576** | **46 ms** | **35** | **57** | **43–51 (8 ms)** |

**HDMI in → photons improves by 16 ms (−26 %) with FW4.5c.** The run-to-run spread is also about
half of what it was, because the phase no longer drifts.

## Split of the delay

| Part | Stock | FW4.5c | Source |
|---|---|---|---|
| Card + USB + driver until the app has the frame | ~41 | ~21 | loopback |
| PushFPS + Windows composition + wait for the 165 Hz refresh | ~21 | ~25 | difference |
| **Total, HDMI in → photons, relative to native drawing** | **~62** | **~46** | phone |

The card part is down to ~21 ms. Most of what is left (~25 ms) is on the PC side: PushFPS, the
Windows composition and the wait for the monitor refresh. That is where the next gains are.

## Notes

- **The generator ran in a borderless window.** In exclusive fullscreen it lost its fullscreen
  mode when the focus moved to PushFPS (`could not re-enter fullscreen (0x887A0022)`). After that,
  every `Present` failed with `0x887A0001`, so the card got no new frames. This is a `lowlat-probe`
  bug, to be fixed. The stock test used exclusive fullscreen, so the comparison is between two
  slightly different generator setups. On a display that has no other window, the two should
  behave the same.
- **Reading the video:**
  - The reader locates the digits once, on a calibration frame. With the default frame it read only
    the first ~10 s, probably because the phone moved slightly after that.
  - Three more passes ran with `--calib-frame` 3000, 7000 and 11000, and the readings were merged
    by frame. 133 of the 8,912 frames gave readings that differ by more than 1 ms between passes.
  - min 0 and max 153 ms are misreads, so the table uses the median and p5/p95.
- **A frame checked by eye** at 30 s reads 2025594 − 2025548 = 46 ms.
