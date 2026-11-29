# Measuring capture latency with lowlat-probe

Method and rationale: [PLAN.md, section 2](PLAN.md#2-how-to-measure-latency).

## 1. Cable the loopback

1. Connect a spare GPU output to the capture card's HDMI **input**: HDMI, or DisplayPort through a
   DP→HDMI cable/adapter. A passive DP++ cable adds no delay (the GPU outputs HDMI itself). An
   active converter adds a small constant delay; note which one you used.
2. Windows Settings → Display: **Extend** the desktop to the new display (not Duplicate), set
   1920×1080 at 60 Hz, HDR off.
3. Unplug the console from the card for the test.
4. Close every app that may be using the card (OBS, PushFPS, Camera).

```powershell
lowlat-probe list
```

Note the index of the display that goes into the card (not the one marked `PRIMARY`).

## 2. Loopback runs

```powershell
lowlat-probe run --output 1 --backend mf --format yuy2
lowlat-probe run --output 1 --backend dshow --format yuy2
lowlat-probe run --output 1 --backend mf --format mjpeg
```

Each run switches that display to exclusive fullscreen 1920×1080@60, draws numbered frames, measures
for 3 minutes after a 2 s warm-up and writes `results/<time>-run-<label>.csv` and `.json`.

Fields in the summary:

| Line | Meaning |
|---|---|
| `display -> app (top)` | From the vblank where the GPU started sending frame N to the moment the application received the captured frame N. **The main number.** |
| `display -> app (bottom)` | The same using the stamp near the bottom of the picture. Equal to the top when the card delivers whole frames. |
| `display -> driver`, `driver -> app` | Split at the driver's timestamp, when the API provides one (often `n/a`). |
| `repeated` / `skipped` | Frames delivered twice / never delivered. |
| `torn` | Captured pictures whose top and bottom come from different source frames. |

Baseline is valid when two runs of the same setup give p50 values within 1 ms of each other.

Why 3 minutes: cheap cards such as the MS2131 class do not lock their output clock to the HDMI
input. Latency then sits on plateaus that jump by up to one frame (16.7 ms) every time the card
repeats or drops a frame (`slips` in the summary). A 30-second run sees only a few plateaus and its
median can move by 9 ms between runs; 3-minute runs agree within 0.3 ms
([baseline](evidence/baseline-2026-11-27.md)). Compare setups by mean and p50, never by one short run.

Other options: `--gen-size 3840x2160` (does the card's downscaler add delay?), `--seconds`,
`--label`, `--windowed` (borderless window, less exact timing).

## 3. Capture only (any source, e.g. the PS5)

```powershell
lowlat-probe capture --backend mf --format yuy2 --seconds 20
```

Reports the real frame rate and frame interval jitter. It cannot measure latency (no stamps).

## 4. Phone test (what reaches the eye)

The loopback numbers stop when the application has the frame. To include what the app and Windows
add before the picture is on screen:

1. Start the generator alone on the display that feeds the card: `lowlat-probe gen --output 1`.
   It does not open the card. Every frame carries a millisecond clock (the predicted time the
   frame is shown) in the middle.
2. Open the app under test (OBS preview, PushFPS, Veyra) on the main monitor, in the right half of
   the screen, showing the capture card. The generator's clock is now visible *through* the card.
3. Start `lowlat-probe counter --output 0`: a native clock in the top-left quarter of the main
   monitor, drawn directly with no capture in between.
4. Film both clocks with the phone at 240 fps or more. In each video frame where both clocks are
   readable: delay = native clock − captured clock. Take at least 20 readings and use the median.
   One phone frame is 4.2 ms at 240 fps.
5. Esc in each lowlat-probe window closes it (click the window first).

Both clocks are on the same monitor, so the monitor's own delay cancels out. The result is capture
+ app + composition, which the loopback `run` numbers cannot see.

To test a game that runs slower than the signal (for example a 30 fps game in a 60 Hz signal, as
GTA VI on the PS5), add `--content-fps 30` to the generator: each content frame (stamp, clock and
frame number) is held for `gen-hz / content-fps` refreshes, and the clock shows the predicted time
the content first reached the screen, so the delay is still measured from its first appearance. An
app that removes repeated frames (PushFPS's "60→30" mode) then sees 30 new frames a second.

To test what frame generation makes of motion, add `--motion PX`: under the same stamps, clock and frame
number the generator draws a sunset city that pans PX pixels a second to the left (a camera turning
right), with a disc of coloured rings moving over it on its own path. Positions follow the content
frame's time, so `--motion 960` moves as fast with `--content-fps 30` as with 60. Without `--motion` the
picture is the plain grey one, as before. Used with PushFPS's *Test frame quality* in
[evidence/pushfps-fg-quality-motion-2026-11-29.md](evidence/pushfps-fg-quality-motion-2026-11-29.md).

### 4b. Own viewer, self-measured (no phone)

`lowlat-view` reads the generator's clock from every captured frame and draws its own clock (the
predicted scan-out time of those rows) next to it, so it reports the same quantity as the phone
test for every frame:

1. `lowlat-probe gen --output 1 --windowed`
2. `lowlat-view --seconds 30 --csv view.csv` (main monitor, full screen; Esc closes it)
3. Read the `source display -> screen row` line. Leave out the first ~10 s: the first 4–5 s after
   the card is opened read about one frame higher.

The own clock is a model (raster position + present mode). Check it once with a phone video of the
viewer (`read_clocks.py` reads the own clock as the native one), and with PresentMon
(`--process_name lowlat-view.exe`), which should show `Hardware: Independent Flip`. It is not valid
for a window that does not cover the output (`--window-scale`), which DWM composes.

## 5. Recording what was used

Paste the JSON of each run in the issue or pull request. It contains the backend, format, generator
mode, timing method, Windows build and frame server mode.
