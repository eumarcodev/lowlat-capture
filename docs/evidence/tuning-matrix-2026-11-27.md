# F2 tuning matrix, 2026-11-27

Same loopback as the [baseline](baseline-2026-11-27.md): RX 9070 XT DisplayPort → passive DP-to-HDMI
cable → `USB3 Video` (MS2131 class), card on the CPU-attached xHCI port, Windows 26320.10022.
Every row is two 3-minute runs (≈ 21,600 matched frames) with the stamp fix of this release
(top band below overlay toasts, CRC-16, real slip counting). Latency = display → app.

| Setup | mean r1 / r2 | mean (avg) | p5 (avg) | p95 (avg) | slips per minute r1 / r2 |
|---|---|---|---|---|---|
| MF, YUY2, source 1080p 60.000 Hz (reference) | 42.91 / 40.59 | **41.8** | 34.2 | 48.6 | 2.7 / 2.7 |
| DirectShow, YUY2 | 43.65 / 40.90 | **42.3** | 33.5 | 48.4 | 6.0 / 4.3 |
| MF, MJPEG decoded to YUY2 | 39.78 / 42.25 | **41.0** | 34.1 | 48.3 | 8.3 / 2.3 |
| MF, YUY2, source **59.94 Hz** | 40.26 / 40.60 | **40.4** | 33.5 | 48.9 | 14.7 / 5.7 |
| MF, YUY2, source **2160p60** (card downscales) | 41.41 / 39.85 | **40.6** | 33.9 | 48.1 | 5.7 / 5.7 |
| MF, YUY2, **Frame Server off** (`EnableFrameServerMode=0`) | 41.95 / 41.60 | **41.8** | 33.8 | 48.0 | 4.3 / 7.7 |
| DirectShow, YUY2, **Frame Server off** | 41.21 / 42.89 | **42.1** | 33.3 | 48.1 | 6.3 / 7.7 |

All values in ms except slips. Two runs of the same setup differ by up to 2.6 ms in mean, so
differences below ~2 ms between rows are noise.

## Findings

1. **No setting changes the capture latency.** All setups average 40–42 ms, inside the run-to-run
   noise. The floor (p5) is ~33–34 ms and the ceiling (p95) ~48–49 ms everywhere: the card's frame
   buffer and its unlocked output clock set the number, not Windows or the API.
2. **Frame Server mode makes no difference** on this build for either API (41.8 vs 41.8 ms for MF,
   42.1 vs 42.3 ms for DirectShow). Leave it at the Windows default.
3. **60.000 Hz input gives the fewest slips** (2.7 per minute) against 5.7–14.7 at 59.94 Hz. Each slip
   is a visible stutter and a latency jump. If the source can output 60.000 Hz, use it.
4. **4K input costs nothing.** The card's 2160p → 1080p downscale adds no measurable delay.
5. **MJPEG is as fast as YUY2** at 1080p60 on this PC; Media Foundation's decode is not visible.
6. **Overlay toasts matter for measurement.** The "AMD Software: press Alt+R" notification covered the
   top stamp for ~5 s after each fullscreen switch (fixed by moving the stamp and by turning the
   notification off in AMD Software). The same toast also appears over a game.

Consequence: the controllable part of the delay is after the app receives the frame (app queues,
composition, refresh). That is what the phone test measures next.
