# PushFPS frame generation on AMD at 4K 2X: latency by method, and a GTA VI simulation

Date: 29 November 2026, night (UTC-3). AMD Radeon RX 9070 XT, Samsung QN90F over HDMI at 3840×2160
165 Hz (Game Mode, VRR on, Windows' dynamic refresh rate off, 12 bpc), reference card with FW4.5c,
`lowlat-probe gen --output 1 --windowed` into the card (1080p60 YUY2). PushFPS: the local MSVC build of
eumarcodev/PushFPS `main` (351532f8) over the 4.5.9 install.

## Goal

The owner's goal: the configuration with the lowest delay for 4K output with 2X frame generation,
preferably with AMD's methods (FSR 4 upscaling, AMD frame generation), to play GTA VI on a base
PlayStation 5 (the original "fat" model, with the disc drive), which runs the game at 30 fps.

## How

- Every run from a new empty data folder (= the installed defaults, [principle 2](../../README.md)); the
  QML cache removed before each series; the same bench harness as
  [pushfps-clean-install-2026-11-28.md](pushfps-clean-install-2026-11-28.md), which calls the app's own
  setters. Changed settings in every run: frame generation on with the method under test at 2X;
  upscaling to 4K as "Upscale to my screen" sets it (FSR: the log shows `fsr-sr provider=4.1.2`, so FSR
  4.1 upscaling, render 1920×1080, output 3840×2160); content detection automatic (60 fps content) or the
  fixed "60→30" mode (30 fps content); then the quick setup's real "Lowest latency" switch, which with
  frame generation on keeps smooth pacing with VRR, turns on the one-frame queue and goes full screen.
- Two numbers, both on the PC: **capture → Present** is PushFPS's own measurement for the real frames
  only (from the capture callback to the return of the Present that showed it; with frame generation the
  real frame waits for the generated one, so that wait is in it), the mean over the last 10 s; **Present →
  screen** is PresentMon 2.6.0 `MsUntilDisplayed` over 30 s minus the first quarter. The card itself
  (~21 ms with FW4.5c, 41.6 ms stock) and the TV come on top and are the same for every method.
- 30 fps content: `lowlat-probe gen --content-fps 30` (new in this change) holds every content frame for
  two refreshes of the 60 Hz signal, as a 30 fps game does.

Methods tested: FSR 4 (ML), FSR 3.1 and AMD FRC, and PushFlow as a reference (NVIDIA VFG is NVIDIA only).
PushFlow was refused by the app in this setup (the log of those runs shows `backend=fsr4`: they are FSR 4
runs and are left out); the owner prefers AMD's methods, so it was not pursued.

## 60 fps content (4 runs per method)

| Method | Capture → Present (mean per run) | Present → screen p50 | Shown |
|---|---|---|---|
| FSR 4 | 16.8 · 16.6 · 16.6 ms (one run left out, below) | 0.43–0.45 ms | 120 fps in every run |
| FSR 3.1 | 18.1 · 16.0 · 16.7 · 16.6 ms | 0.42–0.47 ms | 103 fps in one run (23 generated a second), 120 in the others |
| AMD FRC | 14.8 · 18.6 · 19.7 ms (one run left out) | 0.38–4.08 ms | 106 fps in one run (22 generated a second) |

Two runs (FSR 4 and AMD FRC of the second round) were composed by the desktop for most of their 30 s
(Present → screen 14.6 ms): they coincided with the owner using the PC, and other windows over the full
screen make Windows compose it. They are left out of the table. The third and fourth rounds, with the PC
left alone, were independent flip in every run.

## 30 fps content: the GTA VI simulation (2 runs per method)

| Method | Capture → Present | Present → screen p50 / p95 | Shown | Display interval p95 | GPU |
|---|---|---|---|---|---|
| **FSR 4** | 24.7 · 24.7 ms | 0.51–0.53 / 0.88–0.92 ms | 60 fps | 17.1–17.2 ms | 22 % |
| FSR 3.1 | 24.7 · 24.6 ms | 0.51 / 0.86–0.88 ms | 60 fps | 17.1 ms | 22 % |
| AMD FRC | 25.3 · 25.6 ms | 0.52–0.53 / 0.91–0.94 ms | 60 fps | 17.2 ms | 13 % |

All six runs were independent flip throughout, with 30 real and 30 generated frames a second and evenly
spaced (display interval p50 16.67 ms).

## Findings

- At 30 fps the three methods are within 1 ms of each other, and none drops generated frames. FSR 4 and
  FSR 3.1 tie at 24.7 ms; AMD FRC is 0.6–0.9 ms slower and uses about half the GPU.
- At 60 fps FSR 4 is the steadiest. FSR 3.1 and AMD FRC each had a run where most generated frames were
  missing, and AMD FRC's delay varied from 14.8 to 19.7 ms between runs.
- A 30 fps game costs about 8 ms more on the PC than a 60 fps one (24.7 against 16.6 ms with FSR 4): the
  real frame waits longer for the frame generated before it.
- PushFPS upscales first and generates frames after (`pipeline-order SR -> NR -> residual -> FG`), so with
  upscaling to 4K frame generation works at 4K.
- Any window over the full-screen picture (the app used on the same PC, a notification, the control bar
  brought up by the mouse) drops it to desktop composition: 0.4 → 14.6 ms Present → screen.
- **Picture quality was not measured.** PushFPS's frame quality test (it holds back every second real
  frame and compares what the method makes with it) gave all three methods ~17 dB, below a plain blend of
  the two frames (−0.6 to −1.3 dB): the generator's picture is grey with binary stamps and digits that
  change every frame, with nothing that moves, so every method garbles it (the owner saw the glitches on
  the stamp bars and on the clock's digits). Comparing quality needs a generator with moving content.

## Recommendation (to be confirmed by playing)

For GTA VI on the PS5 at 30 fps: **FSR 4 frame generation at 2X with FSR 4 upscaling to 4K**, capture at
1080p60 with the "60→30" mode, "Lowest latency" on, full screen with nothing on top. On the PC that is
about 25 ms from the capture to the screen. The owner checks the picture by playing.

Not checked: picture quality with moving content, 4X (only FSR 4 and PushFlow offer it), upscaling to
1440p or none (frame generation at a smaller size), the phone test.

**Update (same night):** picture quality with moving content is in
[pushfps-fg-quality-motion-2026-11-29.md](pushfps-fg-quality-motion-2026-11-29.md): on that synthetic
scene FSR 3.1 makes a better picture than FSR 4 at the same delay, so the game test compares both.
