# Tuning guide: playing through an MS2131-class USB capture card

Measured on the reference PC, see [evidence/tuning-matrix-2026-11-27.md](evidence/tuning-matrix-2026-11-27.md).
Each recommendation says what it was measured to do. Items marked *pending* are not measured yet.

## What the card costs, whatever you do

From the moment the console's frame starts on the HDMI cable to the moment a PC application has it:
**33–49 ms, ~41 ms on average** (about 2.5 frames at 60 Hz). The card buffers a frame and runs its
output on its own clock, so the delay drifts within that range and jumps when the card repeats or
drops a frame. No Windows setting, API or format changed this average.

## Source (console) settings

| Setting | Recommendation | Measured effect |
|---|---|---|
| Refresh rate | **60 Hz (60.000)** if the console offers a choice | 2.7 stutters/min vs 5.7–14.7 at 59.94 Hz. Same average delay. |
| Resolution | 4K or 1080p, either | 4K input: no extra delay (the card downscales for free). |
| HDR | Off | The card outputs SDR BT.709 only. *pending* |

## Windows and capture settings

| Setting | Recommendation | Measured effect |
|---|---|---|
| USB port | A rear port on the CPU-attached controller, no hub | Card runs at SuperSpeed; YUY2 1080p60 uses ~40 % of the link. |
| Format | YUY2 (uncompressed) or MJPEG | Equal delay at 1080p60. YUY2 avoids compression artefacts. |
| API (MF / DirectShow) | Whatever the app uses | Equal within noise. |
| Frame Server mode | Leave at default | No difference (41.8 vs 41.8 ms). |
| Overlay notifications | Turn off GPU/launcher toasts (AMD Software, Xbox Game Bar, Steam) | They draw over the game picture for seconds after every fullscreen switch. |

## After the capture: app and display

Measured with the phone test, see [evidence/phone-test-2026-11-27.md](evidence/phone-test-2026-11-27.md).
Total from HDMI input to photons, relative to drawing natively on the same 165 Hz monitor:

| Setup (PushFPS 4.5.8, "Lowest latency" on) | Median | p5–p95 |
|---|---|---|
| Windowed, frame generation off | **62 ms** | 49–76 |
| Fullscreen, frame generation off | 66 ms | 53–78 |
| Windowed, frame generation 2× (FSR 4 ML) | 72 ms | 60–92 |

| Setting | Recommendation | Measured effect |
|---|---|---|
| Frame generation | Off for fast games where every ms counts; on (2×) when smoothness matters more | +~10 ms |
| Fullscreen vs window | Either | No measurable difference (within the card's ±8 ms drift) |
| Monitor refresh | Highest the monitor supports (165 Hz here) | The wait for the next refresh averages ~3 ms at 165 Hz vs ~8 ms at 60 Hz. *Not compared directly.* |

Of the 62 ms, ~41 ms are the card, USB and driver (fixed, see above) and ~21 ms are PushFPS,
Windows composition and the wait for the monitor's next refresh.

Still pending: FreeSync/VRR on vs off and OBS.

## PS5 check

The PS5 (HDR off, 120 Hz output off, VRR off, RGB range automatic) arrives through the card at a
steady 59.95 fps. A button-to-photon video was not usable (the press is not visible from the front
and the click is not audible); the owner chose to skip it, because the capture chain is already
measured with the loopback and the PS5 is just another HDMI source to the card.
