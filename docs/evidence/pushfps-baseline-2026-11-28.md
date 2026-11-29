# PushFPS 4.5.9 baseline: where the PC-side delay goes, 2026-11-28

Before changing any code in the PushFPS fork ([eumarcodev/PushFPS](https://github.com/eumarcodev/PushFPS),
from [DosukaSOL/PushFPS](https://github.com/DosukaSOL/PushFPS) v4.5.9), this splits the ~25 ms that
PushFPS adds on the PC side ([phone test](phone-test-fw45c-2026-11-28.md): 46 ms HDMI in → photons,
against ~21 ms for the card alone and [25 ms with `lowlat-view`](viewer-2026-11-28.md)).

Setup: reference card with FW4.5c, `lowlat-probe gen --output 1 --windowed` (1080p60 YUY2), main
monitor Samsung QN90F 43" at 3840×2160 and 165 Hz, PushFPS 4.5.9 (installed build), frame
generation off. The card is opened by passing PushFPS its own `capture2:` URI on the command line.

Sources:
- [PresentMon](https://github.com/GameTechDev/PresentMon) 2.6.0, 20 s per case;
- PushFPS's own log (`logs/pushfps-qml.log`);
- a read of the source (file:line below, upstream v4.5.9).

## Presentation, by case

Settings were changed in `runtime_local/user-data-2.0.0/qml-preferences.v1.json` with PushFPS
closed. A backup of the original files was kept, and they were restored afterwards.

| Case | PresentMon mode | Sync / tearing | `Present` → screen p50 | p95 |
|---|---|---|---|---|
| "Lowest latency" as the owner uses it, window | `Composed: Flip` (DWM) | vsync 1, no tearing | 11.7 ms | 17.6 |
| Same, full screen | `Hardware Composed: Independent Flip` | vsync 1, no tearing | 4.0 ms | 6.8 |
| Tearing, no smooth pacing, window | `Composed: Flip` (DWM) | 0, tearing flag sent | 14.3 ms | 18.3 |
| **Tearing, no smooth pacing, full screen** | **`Hardware: Independent Flip`** | **0, tearing** | **0.85 ms** | 12.5* |
| `lowlat-view` (reference) | `Hardware: Independent Flip` | 0, tearing | 0.46 ms | 0.54 |

\* The p95 includes the presents made during the switch to full screen (216 of 898 were still
composed).

In every case PushFPS presents exactly every 16.67 ms (once per captured frame).

## What the code and the log show

- **"Lowest latency" turns vsync on.** On a screen that reports VRR (`vrrState >= 2`) it also turns
  on "smooth pacing": explicit vsync, an output cap at the refresh rate and a wait on the frame
  latency object before each source read (`qml/Veyra/PushQuickSetup.qml:29-35, 74`;
  `src/engine/VideoPresenter.cpp:876-880`). The log confirms `vsync=true tearing=false` and
  `vrrSync=false`, so VRR does not actually engage and only the vsync wait is left.
- **In a window the picture always goes through the DWM.** The video is a child HWND inside the
  Qt window (`apps/veyra-qml/main.cpp:1307-1314`). Sending the tearing flag does not change that
  (14.3 ms vs 11.7 ms, within the variation).
- **Inside PushFPS the frame is fast.** Its own `capture-timing` line reports
  `callbackToPresentReturnP95Ms=0.693` (CPU 0.18 ms, GPU colour pass 0.19 ms), against 0.37 ms
  p50 in `lowlat-view`. The processing is not where the delay is.
- **Capture is DirectShow, and the driver ignores the buffer request.** PushFPS asks for 2 buffers;
  the driver keeps 10 (`capture-buffer ... actual buffers=10 (driver ignored)`). The log's
  `capture-driver-age` (driver timestamp → callback) reads 37–45 ms. That figure depends on how
  the DirectShow driver stamps samples, so it is checked below against the loopback.

## Frame generation and upscaling, both on

This is how PushFPS is meant to be used. Setup:
- frame generation FSR 4 ML (RX 9000), target 120 FPS: 2× from the 60 fps source;
- "Upscaling para a minha tela" (FSR 3.1/4, automatic) to 3840×2160;
- "FPS do jogo" set to 60 to match the generator.

Settings were set in the app's own UI. The settings and the chain were restored afterwards.

| Case | PresentMon mode | Sync / tearing | Presents | `Present` → screen p50 | p95 |
|---|---|---|---|---|---|
| Owner's settings (smooth pacing, vsync), window | `Composed: Flip` | vsync 1 | 120/s | 16.7 ms | 20.1 |
| Same, full screen, control bar hidden | `Composed: Flip` | vsync 1 | 120/s | 16.2 ms | 20.1 |
| Tearing, no smooth pacing, full screen | `Composed: Flip` | 0, flag sent, **`AllowsTearing` 0** | 120/s | 16.4 ms | 20.0 |

From PushFPS's own log, per real frame (p95):
- GPU: upscaling 3.5–4.0 ms, optical flow 1.9–2.2 ms, frame generation 4.0–4.6 ms;
- capture callback → `Present` returned: 22–30 ms;
- scheduling wait: 13–16 ms.

The wait for the next real frame is inherent to interpolation (one source frame, 16.7 ms at
60 fps). Generated frames were made for 99.8 % of the real ones.

> **Corrected the same evening:** this paragraph does not hold from a clean install. Measured again
> with the settings at their installed defaults, frame generation with upscaling reaches independent
> flip in full screen (0.39 ms p50 with tearing, 3.7 ms with the default vsync). The composition
> measured here came from settings left on the PC, and FSR does not own the swap chain
> (`swapchainContexts=0`). See [pushfps-clean-install-2026-11-28.md](pushfps-clean-install-2026-11-28.md).
> The paragraph is kept as it was measured.

**With frame generation on, PushFPS never reaches independent flip, even in full screen and even
with tearing requested.** The swap chain reports `AllowsTearing 0`, so the tearing flag is dropped.
The DWM composes every frame, at ~16 ms from `Present` to the screen, against 0.85–4.0 ms in full
screen with frame generation off. Frame generation goes through another present path (the frame
generation provider can own the swap chain, `src/gfx/PresentSink.cpp:215-236`). That path is the
first suspect.

Pitfall met on the way: the computer-use tool hides the windows of apps that are not on its allow
list before each screenshot, and it hid the generator's window. The card then showed a still
desktop, and PushFPS's repeated-frame logic completed only 12 real frames per second. Those runs
were thrown away. With the generator on the allow list, the card showed the clock again.

## DirectShow against Media Foundation on this card

`lowlat-probe run --output 1 --format yuy2`, 120 s per run, alternated A/B/B/A on the same port and
settings (source display → app, both stamps):

| Run | API | Mean | p50 | p95 | Slips/min |
|---|---|---|---|---|---|
| 1 | Media Foundation | 21.14 ms | 20.82 | 22.51 | 0.5 |
| 2 | DirectShow | 21.59 ms | 20.61 | 31.67 | 2.0 |
| 3 | DirectShow | 21.20 ms | 20.64 | 24.04 | 1.0 |
| 4 | Media Foundation | 21.20 ms | 20.83 | 22.80 | 0.5 |

**The capture API is not where PushFPS loses time:** the means differ by 0.2 ms and the medians by
0.2 ms the other way. The 37–45 ms `capture-driver-age` in the PushFPS log is how the DirectShow
driver stamps its samples, not a real delay. DirectShow had more slips and a wider p95 in these two
runs. That is not proven by four runs, so it is a point to recheck with longer runs, not a reason to
change the backend.

## What is left

Card ~21 ms + PushFPS processing < 1 ms + `Present` → screen. The last part is the only one that
depends on PushFPS's settings: 11.7 ms in a window, 4.0 ms full screen with vsync, 0.85 ms full
screen with tearing. "Lowest latency" today picks vsync on a VRR screen, and its wait on the frame
latency object before each read is not visible to PresentMon. The phone has to measure that wait.
With a native counter window over a full-screen app, Windows composes the screen again, so that
test needs a clock drawn inside PushFPS's own frame, as `lowlat-view` does.

## Plan for the fork

In order. Each step is measured before and after, and goes upstream only with its numbers.
Frame generation with upscaling is the main use, so it comes first:

1. **Frame generation path reaches independent flip in full screen.** Find why its swap chain is
   composed and refuses tearing (`AllowsTearing 0`), and fix it: flip-model swap chain created
   with `ALLOW_TEARING`, covering the output, with no window on top. Expected: `Present` → screen
   ~16 ms → 1–4 ms with frame generation on. Measured with PresentMon and the phone.
   *Done the same evening without code changes: from a clean install the path already reaches
   independent flip. What is left is the composition while a notice covers the picture; see
   [pushfps-clean-install-2026-11-28.md](pushfps-clean-install-2026-11-28.md).*
2. **"Lowest latency" presents with tearing in full screen when frame generation is off** (`Present(0, ALLOW_TEARING)`, frame
   latency 1, no wait on the latency object before the source read), and keeps the VRR request.
   Microsoft documents VRR through the tearing flag, so a VRR screen still runs variable refresh
   in full screen. Smooth pacing stays as its own choice. Expected: `Present` → screen 4.0 → ~0.9 ms
   plus the removed vsync wait. Measured with PresentMon and the phone.
   *Done in eumarcodev/PushFPS (QML only, not pushed yet): 3.9 → 0.8 ms on a fixed refresh, 24–33 → under 1 ms
   with VRR and Windows' dynamic refresh rate on, equal with VRR running; see
   [pushfps-lowest-latency-2026-11-28.md](pushfps-lowest-latency-2026-11-28.md). The phone test is
   still to come, as the last step.*
3. **A measurement clock drawn into PushFPS's own frame** (off by default), so the phone test works
   in full screen without a window on top. It is needed to prove step 1, and is useful upstream for
   anyone who wants to check their own setup.
   *Built in eumarcodev/PushFPS (not pushed yet), off unless switched on; with it on, full screen stays in
   independent flip at 0.85 ms and the phone reader reads both clocks; see
   [pushfps-measure-clock-2026-11-29.md](pushfps-measure-clock-2026-11-29.md).*
4. **Say in the app that a window adds a refresh** (the desktop compositor): ~11 ms on this PC. A
   hint next to "Lowest latency", in Simplified Chinese through `qsTr` and the i18n catalog, as the
   upstream rules require.
   *Done in eumarcodev/PushFPS ([#4](https://github.com/eumarcodev/PushFPS/pull/4)): in a window the
   hint says each frame waits up to two more refreshes (12 ms at 165 Hz; measured 11.8–12.9 ms in a
   window against 0.85 ms full screen); see
   [pushfps-window-composition-2026-11-29.md](pushfps-window-composition-2026-11-29.md).*
5. **Capture backend:** no change now. Recheck the DirectShow p95 and slips with longer A/B/B/A runs.
6. **Frame Input API version 2 with YUY2/NV12** (from [PLAN](../PLAN.md)), after the steps above.

With frame generation on, tearing can break the even spacing of real and generated frames. Step
1 aims at independent flip first, with or without tearing, and is measured for both smoothness and
delay.

Tests and builds of these changes come from the fork, [eumarcodev/PushFPS](https://github.com/eumarcodev/PushFPS).
Each change goes upstream as a pull request with its numbers. This project says when one is merged.

Building PushFPS needs Qt 6.8.3 (msvc2022_64) and vcpkg with FFmpeg, as in upstream
`.github/workflows/build-windows.yml`. Neither is installed on the reference PC yet.
