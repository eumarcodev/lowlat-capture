# FR and SB: fast readout and single buffer (2026-11-28)

These are volatile tests over HID with `tools/fw-probe/frsb_ctl.py`: the writes live in RAM and a
re-plug undoes everything. The card is the reference card running FW4.4 (genlock on). All runs are
loopbacks with MF YUY2 1080p60, a 60.000 Hz source and exclusive fullscreen. The owner was present
and approved E0, E2, E3 and E4.

## Background from a static analysis of the stock code

The register addresses are listed in the "Registers" section at the end.

- **Output timing:** the 1080p60 output record (`0x22D9`) holds:
  - htotal 2370 and vtotal 1125;
  - active area 1920 × 1080, starting at pixel 96 and line 20 (it ends at pixel 2016 and line 1100);
  - hsync 44 and vsync 5;
  - a pixel-clock field of 148.5 MHz.
- **Pixel clock:** the clock is 480 MHz / d. The stock firmware tries d from 0xF0 down and stops at
  d = 3, which is 160 MHz. So htotal 2370 × vtotal 1125 × 60 Hz = 160 MHz, and the 1080 active
  lines take 16.0 ms of the 16.7 ms frame.
- **Clock limit:** the same routine clamps a companion clock setting at 340 (2 × 170 MHz). A
  240 MHz clock would sit beyond that clamp.
- **htotal limit:** the firmware only accepts htotal > hactive + 2 × hstart = 2112.
- **Frame memory:** there are two windows of one frame each, W0 at `0x000000` and W1 at
  `0x100000`, plus a third, W2, whose role is unknown. No register in the code selects the active
  buffer; the hardware swaps them.

## E0: read-only map

The registers were read while a capture ran. The values match the analysis above.

While a capture ran, each address was polled about 150 times per second. Only the input frame flag
`0xE160` and the output frame counter `0xF1AC` (top two bits) changed. No readable register shows
which buffer is active.

## E2: shorter line at the same clock

E2 used htotal 2120 × vtotal 1258 (59.99 Hz). With it, the 1080 active lines take 14.31 ms instead
of 16.00 ms.

The genlock only accepts an htotal from 2304 to 2559, so it was off for both settings. The phase
therefore ran free. Each setting ran twice, 3 minutes each, in the order A, B, A, B. With a free
phase the mean is noisy, so the edges of the distribution are the better measure.

| Setting | p1 (ms) | p99 (ms) | Mean (ms) |
|---|---|---|---|
| A1, stock 2370 × 1125 | 33.05 | 49.47 | 40.83 |
| B1, 2120 × 1258 | 32.13 | 47.18 | 40.81 |
| A2, stock | 32.95 | 49.46 | 40.70 |
| B2, 2120 × 1258 | 31.33 | 47.71 | 39.50 |

Both edges moved down by about 1.7 ms (p1 −1.3 ms, p99 −2.0 ms), which is the predicted
16.00 − 14.31 ms. **The USB readout follows the output timing generator.** There were no restarts
and no torn frames.

## E3: single buffer (W1 = W0)

E3 points W1 at the same memory as W0, so the reader trails the writer inside one frame. The
genlock was on with the stock geometry.

| Run | Mean | p50 | p95 | p99 | Slips/min | Torn |
|---|---|---|---|---|---|---|
| FW4.4 reference, 1 min | 36.05 | 35.77 | 39.63 | 41.50 | 3.0 | 0 |
| SB, target 17, 1 min | 21.83 | 19.42 | 32.03 | 33.35 | 5.0 | 4 |
| FW4.4 after restoring W1, 1 min | 36.21 | 35.65 | 40.30 | 41.08 | 1.0 | 0 |
| SB, target 17, 3 min | 19.73 | 18.97 | 28.99 | 32.57 | 0.3 | 1 |
| **SB, target 30, 3 min** | **20.84** | **20.71** | **22.16** | **23.64** | 0.7 | 1 |

All values are in ms.

- **Target 17** (the output starts 2.1 ms after the input) is too tight. In the 1-minute run,
  84 % of the frames came out at ~19 ms. The rest came out in two stretches of a few seconds at
  the old ~35 ms, because the reader got ahead of the writer and read the previous frame.
- **Target 30** (3.75 ms) holds: p95 22.16 ms, p99 23.64 ms.
- **Visual check by the owner:** with SB on at target 30, the owner watched moving video in a
  capture app. The picture was perfect, with no tearing, bands, mixed frames or garbage.
- Restoring W1 brings the card back to FW4.4 behavior at once, with 0 restarts.

**Against stock** (41.60 / 49.34 / 6.3 slips/min), SB at target 30 gives a mean of 20.84 ms,
**−50 %**, a p95 of 22.16, −55 %, and 0.7 slips/min, −89 %.

## E4: 240 MHz pixel clock

E4 set the clock divider `0xF006` to 1 (240 MHz) with vtotal 1688, for 59.99 Hz. The 1080 lines would
then take 10.68 ms.

- The first attempt failed for every run, the 160 MHz reference included. OBS was still holding the
  card after the visual check, so those runs measured nothing.
- In the repeat, the clock was switched 10 s into a capture. Frames kept arriving at 60 fps, but
  after the switch none carried a readable stamp: only 429 of 4499 frames were readable, all from
  before the switch. **The image is corrupted at 240 MHz.**
- Back at 160 MHz the card was normal at once: p50 35.34 ms, 0 slips, 0 restarts.

160 MHz is the highest usable clock. The divider is an integer, so there is no value between 160 and
240 MHz. A shorter line at 160 MHz (E2) gives at most ~2 ms. With a single buffer, a faster readout
can only shave the trailing margin, because the reader cannot finish before the writer does.

## Conclusion and next step

The single buffer is the big win: the card's delay goes from ~36 ms (FW4.4) to ~21 ms. This is
measured volatile, over 3 minutes.

Next is **FW4.5**: bake W1 = W0 and target 30 into the image. Still open before that:
- the stock code sets the frame-memory windows at every mode change, so the routine has to apply
  W1 = W0 while the genlock is active and give W1 back otherwise;
- the single buffer is untested with MJPEG, 4K input, 59.94 Hz and long runs.

## Registers

| Address | What |
|---|---|
| `0xF622/23`, `0xF624/25` | htotal, vtotal (little-endian) |
| `0xF62E`–`0xF651` | active area and its copies |
| `0xF006` | pixel-clock divider, written as d − 1 by `0xBD87` |
| `0xF591`/`0xF584` | W0 start and end (3 bytes each, 4-byte words) |
| `0xF594`/`0xF587` | W1 start and end |
| `0xF5A5`/`0xF5A8` | W2 start and end (`0x180000`–`0x1FFFFF`) |
