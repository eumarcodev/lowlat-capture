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

## Phase hold, PC-side (loopback only)

`lowlat-probe run --live FILE` writes the median latency every 0.5 s;
[`tools/fw-probe/phase_hold.py`](../../tools/fw-probe/phase_hold.py) reads it and steers the card.
htotal `0xF622/23` was added to the approved list by the owner for this step.

What did not work, and why:

| Attempt | Result |
|---|---|
| vtotal 1124/1126 as the knob | Both values make the latency **rise** ~3–4 ms/s (output ~59.3–59.4 fps). vtotal cannot speed the output up. |
| Response test: writing the same htotal 2370 (strobe only) while zeroing the trim counters every 0.3 s | Latency still rose ~3 ms/s, output 59.4 fps: the **HID traffic itself** slows the output, not the value. |

*Inference:* the firmware strobes every output frame from its main loop (danilobreda's notes: `0xF620`
is consumed once per output frame), and each HID request delays that loop. This also explains the
htotal walk in the first run: fewer counted frames per second, so the stock trim shortened htotal.

So the loop must write rarely, never read the card, and not hold the trim counters. With the GPU at
60.000 Hz: htotal 2369 ≈ 60.038 fps (phase falls ~0.6 ms/s), 2370 ≈ 60.013 (falls ~0.2 ms/s, as
observed), 2371 ≈ 59.987 (rises ~0.2 ms/s); writes only when the chosen value changes.

| 3-min run | Mean | p5 | p50 | p95 | Slips/min | Writes |
|---|---|---|---|---|---|---|
| Stock after re-plug, no HID (90 s) | 46.1 | 43.6 | 46.4 | 49.0 | 5.3 | 0 |
| Hold, vtotal knob, target 37 | 41.4 | 33.6 | 41.4 | 49.0 | 65.3 | many |
| Hold, htotal 2369/2370/2371, target 36 ±1 | 39.8 | 36.7 | 39.1 | 47.3 | **1.7** | 27 |
| Same + wrap above 44 ms (htotal 2373), target 35.5 ±0.75 | **38.8** | 36.2 | **38.2** | **44.0** | 2.7 | 41 |

Observations:

- Holding works: the latency stays mostly at 36.5–40 ms and the slip rate is the lowest measured.
- Approached from above (output faster), the latency does not go below ~36.5 ms: it steps up by
  ~2.5 ms instead, and then falls again. Approached from below (the sweep), 33–35 ms showed only
  right after a wrap. The stable floor is therefore ~36.5–37 ms, not 34–35.
- Gain against free-running runs: ~3 ms against the F2 mean (41.8) and ~2–7 ms against single
  free runs (41–46), which sit at a random phase. That is about the run-to-run noise (~2.6 ms) in
  mean, but the spread shrinks a lot (p95 44 instead of 48–49) and the stutters stay low.

## Next

The PC-side hold needs the loopback's latency stamps, so it cannot help a console source (PS5): there
the PC does not know the input timing. A real genlock has to run in the firmware, which sees the input
frame toggle `0xE160` (FW4: flash write, with the verified backup and a SPI programmer as fallback),
as danilobreda did on his build.
