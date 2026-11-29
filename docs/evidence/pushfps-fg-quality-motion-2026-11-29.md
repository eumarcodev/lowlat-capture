# PushFPS frame generation on AMD: picture quality with moving content, at 30 and 60 fps

Date: 29 November 2026, night (UTC-3). AMD Radeon RX 9070 XT, Samsung QN90F over HDMI at 3840×2160
165 Hz (Game Mode, VRR on, Windows' dynamic refresh rate off), reference card with FW4.5c,
`lowlat-probe gen --output 1 --windowed --motion PX` into the card (1080p60 YUY2). PushFPS: the local
MSVC build of eumarcodev/PushFPS `main` (351532f8) over the 4.5.9 install, the same bench as
[pushfps-fg-amd-4k-2026-11-29.md](pushfps-fg-amd-4k-2026-11-29.md).

## Why

The latency comparison of the three AMD methods ([pushfps-fg-amd-4k-2026-11-29.md](pushfps-fg-amd-4k-2026-11-29.md))
could not say which one makes the better picture: the generator's picture was a grey field with binary
stamps and digits that change every frame and nothing that moves, so every method scored below a plain
blend of the two real frames (~17 dB). Principle 11 asks for the real use case, GTA VI at 30 fps on a base
PS5, and for a comparison with a 60 fps game.

## The generator's moving picture (`lowlat-probe gen --motion PX`)

New, off unless asked for: without `--motion` the generator draws the grey picture exactly as before.
With it, under the same stamps, clock and frame number:

- a scene that pans PX pixels a second to the left, as a camera turning right: sky with clouds, a skyline
  of buildings with lit and dark windows, a road with a kerb, lane marks and asphalt grain. It tiles
  across its width, so the pan wraps without a seam (`tests/motion_test.cpp` checks the seam is no harder
  than a border between two buildings inside the picture);
- a disc of coloured rings and spokes (a fifth of the picture's height) moving against the pan, 1.25 times
  as fast, and up and down at 0.4 times, bouncing off the edges: something that moves on its own over a
  moving background, as a car or a character does.

Positions come from the content frame's time, not from the refresh: the same `--motion` moves the
picture as many pixels a second with `--content-fps 30` as with 60, so a 30 fps and a 60 fps game see the
same scene, and a 30 fps frame moves twice as far as a 60 fps one (checked in `motion_test`). The stamps,
the clock and `--content-fps` work as before.

## How

- Every run from a new empty data folder (= the installed defaults, [principle 2](../../README.md)); the
  QML cache removed before each series; the PC left alone during the runs.
- Settings changed in every run, through the app's own setters: frame generation on with the method under
  test at 2X; upscaling to 4K as "Upscale to my screen" sets it (FSR 4.1, 1080p → 4K); content detection
  automatic (60 fps) or the fixed "60→30" mode (30 fps); then the quick setup's real "Lowest latency"
  switch (full screen).
- PushFPS's own frame quality test (*Test frame quality*, `pushQualityBegin(12)`, 8 s after the settings):
  it withholds every second real frame from frame generation and compares the frame generated for that
  moment with the withheld original, as luma on a 320×180 grid after a straight-line fit of the real
  frames' tone. Reported: **PSNR** of the generated frames, **blend PSNR** (a plain 50/50 mix of the two
  neighbouring real frames, the baseline any interpolation has to beat), **gain over blend** (the
  difference), the **worst frame** and the **worst place** (the weakest of 16×9 tiles, averaged over the
  frames), and the share of pixels off by more than 10/255.
- **What the test looks like on screen:** while it runs (about 10 s, starting 8 s after the settings)
  PushFPS shows half the frames: at 30 fps of content 15 real + 15 generated = 30 fps instead of 60, and
  the delay on the PC rises from ~25 to ~44 ms (the log's stats lines, e.g. `realFps 15, submitFps 30,
  latencyMs 44.5`). Watching the screen, this is a hitch about 8–9 s into each run that then goes back to
  normal; the owner saw it and asked whether the generator caused it. It does not: the generator draws at
  60 Hz throughout and its positions depend only on the content frame number. The hitch is the same in
  every run and every method.
- Because the test withholds every second real frame, frame generation bridges **two** content frames
  during the test: at 30 fps a gap of 67 ms (the pan moves 64 px at 960 px/s and 192 px at 2880 px/s on
  the 1080p picture), at 60 fps 33 ms. That is harder than in play, the same for every method.
- Two speeds: 960 px/s (half the picture's width a second, a moderate camera turn) and 2880 px/s (one and a
  half widths a second, about the fast turn in the owner's GTA VI clip: ~190 px a frame at 4K, 30 fps).
- The stamps, clock and frame number change every content frame and cannot be predicted by any method:
  they cost every method the same, so the absolute PSNR stays low and the **gain over blend** is the number
  to compare. The worst place (5–6 dB) is most likely a tile of the stamps or the clock: no part of the
  scene is that far off in a plain blend; the tile's position is not reported, so this is an inference.
- The scene, the speeds and the generator are the same for every method; three runs per case, 36 in all.

## Results (3 runs per case)

Gain over blend in dB (each run, then the mean); PSNR, blend PSNR, worst frame and worst place as means;
"bad px" is the share of pixels off by more than 10/255. All 36 runs were independent flip throughout
(PresentMon), with every generated frame shown (`generatedShown` = `withheld` within 1–5) and on time
(98.3–100 %).

| Content | Pan | Method | Gain over blend (runs) | Mean gain | PSNR | Blend | Worst frame | Worst place | Bad px |
|---|---|---|---|---|---|---|---|---|---|
| 30 fps | 960 px/s | FSR 4 | +0.58 +0.69 +0.84 | +0.70 | 16.53 | 15.82 | 14.97 | 5.36 | 8.0 % |
| 30 fps | 960 px/s | FSR 3.1 | +1.24 +0.75 +0.80 | +0.93 | 16.73 | 15.80 | 15.34 | 5.91 | 8.4 % |
| 30 fps | 960 px/s | AMD FRC | +0.93 +0.23 +0.80 | +0.65 | 16.51 | 15.85 | 15.22 | 6.12 | 14.1 % |
| 30 fps | 2880 px/s | FSR 4 | −0.60 −0.58 −0.43 | −0.54 | 15.40 | 15.94 | 14.23 | 5.23 | 19.7 % |
| 30 fps | 2880 px/s | FSR 3.1 | −0.58 −0.74 −0.73 | −0.68 | 15.30 | 15.98 | 13.99 | 6.01 | 27.0 % |
| 30 fps | 2880 px/s | AMD FRC | −0.25 −0.23 −0.26 | −0.25 | 15.68 | 15.93 | 14.63 | 6.18 | 26.8 % |
| 60 fps | 960 px/s | FSR 4 | +0.44 +0.40 +0.17 | +0.34 | 16.86 | 16.53 | 15.28 | 5.19 | 5.2 % |
| 60 fps | 960 px/s | FSR 3.1 | +0.63 +1.03 +0.83 | +0.83 | 17.35 | 16.52 | 16.30 | 5.98 | 5.6 % |
| 60 fps | 960 px/s | AMD FRC | +0.83 +0.85 +0.94 | +0.87 | 17.42 | 16.54 | 16.40 | 5.91 | 6.2 % |
| 60 fps | 2880 px/s | FSR 4 | −0.01 +0.04 +0.37 | +0.13 | 16.02 | 15.88 | 14.57 | 4.98 | 10.0 % |
| 60 fps | 2880 px/s | FSR 3.1 | +0.96 +0.58 +0.82 | +0.79 | 16.81 | 16.03 | 15.02 | 5.91 | 10.4 % |
| 60 fps | 2880 px/s | AMD FRC | −0.02 −0.09 −0.08 | −0.06 | 15.82 | 15.88 | 14.97 | 6.37 | 21.6 % |

## Findings

- **The moving scene makes the test say something.** With the grey picture every method was 0.6–1.3 dB
  *below* a plain blend; with the scene at a moderate pan every method beats it, and the methods separate.
- **Which rows are like play.** The test withholds every second real frame, so a generated frame bridges
  two content frames. In the "60 fps" rows that is 33 ms and 32 / 96 px of pan: the same gap and the same
  motion per generated frame as a **30 fps game in play** (GTA VI on the PS5) at that speed. The "30 fps"
  rows (67 ms, 64 / 192 px) are a harder case than play.
- **At the gap of a 30 fps game in play (the "60 fps" rows):** FSR 3.1 is the best or level with the best
  at both speeds (+0.83, +0.79 dB); AMD FRC is level with it on the moderate pan (+0.87) and falls to the
  blend on the fast one (−0.06, and the most bad pixels, 21.6 %); FSR 4 is behind both (+0.34, +0.13).
- **At twice that gap (the "30 fps" rows):** the moderate pan keeps every method above the blend (FSR 3.1
  +0.93, FSR 4 +0.70, AMD FRC +0.65, the three within the spread between runs); on the fast pan every
  method is below the blend, AMD FRC the least (−0.25), and FSR 3.1 has the most bad pixels.
- **FSR 4's weakest place is weaker:** its worst tile is 4.98–5.36 dB against 5.91–6.37 for the other two
  in every case, while its share of bad pixels is the lowest or level. A guess, not measured: its errors
  gather on the sharp, changing stamps and digits, a kind of picture an ML model trained on games does
  not expect.
- The differences are small (under 1 dB) against a spread of up to 0.7 dB between runs of one case; the
  ones that hold in all three runs are FSR 3.1 over FSR 4 in both "60 fps" rows, AMD FRC as the least
  bad on the fast "30 fps" pan, and AMD FRC at the blend on the fast "60 fps" pan.
- **What this means for GTA VI:** on this synthetic scene FSR 4 does not make the best picture; FSR 3.1
  does as well or better at the same delay (24.7 ms, [pushfps-fg-amd-4k-2026-11-29.md](pushfps-fg-amd-4k-2026-11-29.md)).
  The scene is not a game: its HUD (stamps, clock) changes every frame and FSR 4's model may do better on
  real game pictures. The test with the game decides; it should compare **FSR 4 and FSR 3.1** frame
  generation, both with FSR 4 upscaling.

Not checked: 4X, a scene without the stamps and clock, real game footage, the phone test.

## Runs thrown away

The first series used a blue-sky version of the scene; the owner asked for sunset colours, so it was
stopped after two runs. Stopping it with the background-task tool ended only the outer shell, and its
loop went on beside the restarted series: two PushFPS on the same card, two PresentMon sessions (the
second refused). The owner saw two PushFPS windows; everything was closed, nothing from that stretch was
kept, and the series was run again from the start. The runner now closes any bench PushFPS still open
before each run and stops on a `STOP` file.

One run of the restarted series (30 fps, 2880 px/s, AMD FRC, first) came back without a result line:
PushFPS moved its 16 MB log aside (`pushfps-qml.old.log`) as that run started, and the runner read the
new log from the old file's offset. The run itself was complete; its lines were taken from the new log
by the run's data folder name.
