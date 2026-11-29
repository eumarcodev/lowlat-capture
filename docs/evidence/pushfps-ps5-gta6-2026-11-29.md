# PushFPS with GTA VI on a PS5: the settings kept after playing

Date: 29 November 2026, night (UTC-3). Base PS5 ("fat", with disc drive) running GTA VI at 30 fps, into the
reference card at 1080p60 YUY2 (`USB3 Video`, 1920×1080 @ 60.000 fps); AMD Radeon RX 9070 XT, Samsung
QN90F over HDMI at 3840×2160 165 Hz (Game Mode, VRR on, Windows' dynamic refresh rate off). PushFPS: the
local MSVC build of eumarcodev/PushFPS `main` (351532f8, version `4.5.9-fork.351532f8`), capture only
(no PS5 Remote Play, Moonlight or Xbox), installed in place of the official 4.5.9 the same night from a
clean install.

## Why

The simulated GTA VI tests ([pushfps-fg-amd-4k-2026-11-29.md](pushfps-fg-amd-4k-2026-11-29.md),
[pushfps-fg-quality-motion-2026-11-29.md](pushfps-fg-quality-motion-2026-11-29.md)) left two candidates,
FSR 4 and FSR 3.1 frame generation, both with FSR 4 upscaling, to be decided by playing the real game
(principle 11).

## What was played

Every setting below was changed in PushFPS's own interface; everything else is the installed default.

- Capture 1080p60 YUY2, content mode "60→30" (log: `capture-rate requested60To30=true active=true`).
- Frame generation **FSR 4** 2X (log: provider `4.0.2`, `multiplier=2`; FSR stops at 2X).
- Upscaling to the screen: **FSR 4.1.2**, 1920×1080 → 3840×2160.
- Full screen, smooth frame pacing on (the default).
- Three settings in turn, about 15, 3½ and 11 minutes of play:
  1. game fps 60, target 120 FPS, "Lowest latency" off (what the owner had set first);
  2. game fps 30, target 60 FPS, "Lowest latency" on (it also turns on the low-latency queue);
  3. game fps 30, target **120 FPS**, "Lowest latency" on.

## Numbers (from PushFPS's log, only the seconds with frame generation running)

| Setting | Capture → Present (per-second p95, median; p10–p90) | Present → screen p50 / p95 | Frames shown a second (median, lowest) | Played |
|---|---|---|---|---|
| 1. Game 60, target 120, Lowest latency off | 33.3 ms (25.6–41.9) | 1.22 / 6.17 ms | 60, 29 | 641 s |
| 2. Game 30, target 60, Lowest latency on | 35.3 ms (26.2–36.4) | 0.51 / 0.86 ms | 60, 53 | 208 s |
| **3. Game 30, target 120, Lowest latency on** | **25.7 ms (25.4–35.3)** | **0.49 / 0.85 ms** | **60, 54** | 673 s |

- Capture → Present is PushFPS's `callbackToPresentReturnP95Ms` (from the card's frame arriving to the
  Present call returning), one p95 a second; the card, the TV and the console come on top.
- Present → screen is DXGI's frame statistics (`presentToScanoutP50Ms` / `P95Ms`).
- Setting 3 is the lowest and steadiest of the three: about 8 ms earlier than setting 1 at the median, no
  drops to 29 frames a second, and Present → screen under 1 ms. Its median matches the simulated 30 fps
  game (24.7 ms).
- Setting 2 was felt worse by the owner while playing, and measured worse than 3. Why a target of exactly
  60 costs more than 120 when both give 60 frames a second was not measured.

## What the owner said

- With FSR 4 and setting 3: "acho que ficou melhor" (better), and "gostei dessa qualidade" (he likes this
  picture). He chose to keep FSR 4 and **not** to play the FSR 3.1 round.
- His reason: the AMD driver would apply FSR 4 to FSR 3.1 anyway. **Not checked**, and probably not the
  case in PushFPS: PushFPS asks AMD's loader for a frame generation provider by version family itself
  (`FsrFgPresenter.cpp`: "4.0." for FSR 4, "3.1." for FSR 3.1), and this install offers 4.0.2, 4.0.1 and
  3.1.6 (log `fsr-fg inventory`). The driver's FSR 4 upgrade works on games AMD lists; whether it touches
  PushFPS was not looked at.

## Mistakes made while measuring

- A first comparison kept the seconds when frame generation was not running (their p95 is 0.0) and
  reported 27.4 → 35.4 ms; without them setting 1 is 33.3 ms. It also read the `[pacing] requested=` field
  as the output cap: it is the low-latency queue flag.

## Not done

- The FSR 3.1 round with the game (owner's choice).
- The end-to-end delay with a phone camera (the last test of the plan).
- A clean-install run of each setting (the three were played one after another in one install).

Related: [pushfps-fg-amd-4k-2026-11-29.md](pushfps-fg-amd-4k-2026-11-29.md),
[pushfps-fg-quality-motion-2026-11-29.md](pushfps-fg-quality-motion-2026-11-29.md).
