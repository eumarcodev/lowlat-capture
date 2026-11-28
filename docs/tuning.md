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

## After the capture: app and display (*pending*)

This part is measured with the phone test ([measurement.md](measurement.md#4-phone-test-what-reaches-the-eye))
and is where the remaining gains are expected:

- app in fullscreen, FreeSync/VRR on, monitor at its highest refresh rate (165 Hz on the reference
  PC: the wait for the next refresh averages ~3 ms instead of ~8 ms at 60 Hz);
- OBS: "Video Capture Device" → buffering off; PushFPS: "Lowest latency";
- compare against the native counter (`lowlat-probe counter`).
