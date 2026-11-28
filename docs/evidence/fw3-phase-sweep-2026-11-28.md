# FW3: volatile phase sweep (2026-11-28)

Owner-approved volatile writes only (`0xF620`, `0xF624/25`, `0x1C42`, `0x1C45`); nothing was written
to flash. Tool: [`tools/fw-probe/fw3_phase.py`](../../tools/fw-probe/fw3_phase.py). Loopback: RX 9070 XT
output 1, 1920x1080@60.000 exclusive → card, `lowlat-probe run` (Media Foundation, YUY2). Card
re-plugged before the clean runs. CSVs in `results/2026-11-28_00-2*-run-fw3-*`.

## Method

Output vtotal 1125 → 1126 makes the card's output slightly slower than the input, so the output
phase walks through every position relative to the input frame. The latency of each frame then
shows the latency at each phase. The Timer 1 htotal trim streak counters are held at 0 during the
sweep so the stock rate loop cannot interfere. vtotal is restored at the end.

## Results

Clean sweep (`fw3-sweep-clean`, htotal stayed 2370, 105 s at vtotal 1126):

| Part | Latency mean | p5 | p50 | p95 |
|---|---|---|---|---|
| Before (stock, 12 s) | 41.5 | 40.5 | 41.6 | 42.1 |
| Sweep | 41.6 | 33.8 | 41.5 | 49.0 |
| After (stock) | 43.0 | 35.4 | 43.0 | 45.0 |

Per-second medians during the sweep form a sawtooth with a period of ~5 s: they rise from
**34–35 ms** to **48–49 ms**, then drop by one frame (a skipped frame) and start again. Minimum of
the per-second medians 34.1 ms, 10th percentile 34.9 ms, mean 41.2 ms.

Control after a re-plug, no HID access during the capture (`fw3-control-fresh`, 90 s): htotal 2370,
5.3 slips/min, mean 46.1 ms (the phase sat at a bad spot for the whole run).

## Conclusion

- The latency is set by the output phase: ~14 ms between the best and the worst phase, linear in
  between.
- A genlock holding the output near the best phase, with a margin from the slip point, would give
  **~35–36 ms instead of ~41 ms on average: ~5–6 ms gain**, larger than the run-to-run noise
  (~2.6 ms), and no repeated or skipped frames. This is an estimate from the sweep; holding the phase
  was not tested yet.
- **Go for the next step** (holding the phase), per the PLAN go/no-go rule.

## Gotcha: HID polling triggers the stock rate loop

In the first run (`fw3-sweep-v1126`) the `status` command read ~25 registers per second during the
capture. Within 15 s the Timer 1 trim lowered htotal 2370 → 2320 → 2270 → 2220 (its floor, base − 150
after the last step), which raised the output to **~63.4 fps** against a 60 Hz input: ~250–285
slips/min. htotal stayed at 2220 until the card was re-plugged. After a re-plug, a run with no HID
access kept htotal at 2370 (5.3 slips/min).

*Inference:* the HID feature requests are served by the 8051 and delay the output frame counting, so
the once-per-second check sees fewer than 60 frames and shortens htotal. Keep HID access during a
capture to a minimum, or hold `0x1C42`/`0x1C45` at 0 while polling.

## Next

Holding the phase needs a control loop. Options, both volatile first:

1. PC-side: adjust vtotal from the latency `lowlat-probe` measures (loopback only; proves the gain).
2. Firmware: a main-loop routine like danilobreda's genlock, using `0xE160`/`0xF1AC` (needs FW4,
   a flash write, with the backup and a SPI programmer as fallback).
