# 1080p30 capture + frame generation 2x vs 1080p60 capture (2026-11-28)

Question: for casual games, does capturing the MS2131 at 1080p30 and letting PushFPS (or an NVIDIA
frame generation path) double it to 60 fps give more headroom or lower latency than today's 1080p60
capture?

**Short answer: no.** At 30 fps the card itself is ~19 ms slower (measured), and interpolation at a
30 fps base costs about twice what it costs at 60 fps. The 30 fps path frees USB bandwidth and some
GPU time, but neither was ever a limit, and none of it turns into lower latency. Capture at 1080p60;
use frame generation 2x (60 → 120) only when smoothness matters more than ~10 ms.

Labels: **[O]** observation (measured or read from a source), **[I]** inference, **[U]** unknown.

## 1. Card latency at 1080p30 (source stays 60 Hz)

### Estimate before measuring [I]

The 60 fps model is: store a full input frame (~16.7 ms) → wait for the card's free-running output
phase (0–16.7 ms) → read the frame out over USB, paced at the output rate (~16.7 ms). Floor ~33 ms,
ceiling ~49 ms. At a 30 fps UVC stream with a 60 Hz input, two cases:

- readout still paced at 60 Hz line timing, frames simply sent every other period: same 33–49 ms;
- readout paced over the 33.3 ms output period: floor 16.7 + 33.3 ≈ 50 ms, ceiling ≈ 67 ms
  (the phase wait still spans one *input* frame, 16.7 ms, because the card can pick any stored
  input frame), mean ≈ 58 ms.

### Measurement [O]

Loopback as in [measurement.md](../measurement.md): RX 9070 XT output 1, 1920x1080@60.000 exclusive
→ `USB3 Video`, Media Foundation, 3-minute runs, copy of `lowlat-probe.exe` run from a scratch folder,
no other app on the card, no HID access. Windows 26320.10022. CSVs:
`results/2026-11-28_01-20-16-run-p30-yuy2`, `…01-23-20-run-p30-mjpeg`, `…01-26-23-run-p60-ref`.

At 30 fps the probe's own `skipped` counter counts every second source frame (1,799/min); real slips
below are frame-ID steps other than the nominal one (2 at 30 fps, 1 at 60 fps), counted from the CSV.

| Run | Delivered fps | Interval p5 / p50 / p95 | mean | p5 | p50 | p95 | Real slips |
|---|---|---|---|---|---|---|---|
| **YUY2 1080p30** | 30.005 | 33.25 / 33.33 / 33.40 ms | **60.0** | **52.3** | **60.3** | **66.8** | 6 in 3 min (2.0/min), 0 torn |
| MJPEG 1080p30 (negotiated) | **60.64** | 15.91 / 15.97 / 22.15 ms | 41.9 | 32.8 | 42.7 | 48.7 | 746 (249/min), 148 torn |
| YUY2 1080p60, same session | 62.63 | 15.90 / 15.96 / 16.02 ms | 40.6 | 33.1 | 40.6 | 48.1 | 478 (159/min, all repeats) |
| F2 reference, YUY2 1080p60 ([tuning matrix](../evidence/tuning-matrix-2026-11-27.md)) | ~60 | — | 41.8 | 34.2 | — | 48.6 | 2.7/min |

Latency in ms, display → app (top stamp; bottom equal, so whole frames).

Findings:

1. **YUY2 at 30 fps: 60 ms mean, ~19 ms worse than 60 fps** at every percentile (floor 52 vs 33,
   ceiling 67 vs 49). This matches the second estimate: the card reads the frame out paced over the
   whole 33 ms output period, not in a 16.7 ms burst. [O] numbers, [I] mechanism.
2. The phase sawtooth is still there, one input frame wide (52 → 67 ms): 10-second medians fall
   ~1.6 ms per 10 s and wrap by ~15 ms about every 95 s. Output 30.005 fps against 30.000 of usable
   input frames. Very few slips (2/min) because the output runs only 0.017 % fast. [O]
3. **MJPEG at "30 fps" is not 30 fps:** Media Foundation negotiated MJPG 1920x1080@30 but the card
   delivered 60.6 fps, with the 60 fps latency (41.9 ms). So with MJPEG an app asking for 30 gets 60
   anyway; nothing to gain or lose there. [O] Whether that is the firmware ignoring the 30 fps frame
   interval for MJPEG, or a state left by earlier HID work (see 4.), is [U].
4. **Card state caveat.** The 60 fps run in this session delivered 62.6 fps (476 repeated frames in
   3 min), so the card's 60 fps output timing is not at stock (the FW3 gotcha: htotal walked down by
   the stock trim after HID traffic, kept until a re-plug). Latency stayed at the stock level (mean
   40.6 ms, sitting on a ~40.5 ms plateau), so the comparison holds, but the slip counts of the 60 fps
   and MJPEG rows are not stock. The 30 fps YUY2 run ran at 30.005 fps and looks unaffected. [O/I]
   Re-plug the card and repeat `p30-yuy2` and `p60-ref` to confirm.

## 2. What frame generation 2x adds at a 30 vs a 60 fps base

Frame generation in PushFPS **interpolates**: to show the generated frame between real frames N and
N+1 it must already have N+1, so real frame N is shown later than without frame generation. PushFPS's
own FAQ says generated frames add up to one game frame, "about 33 ms at 30 FPS", on top of the
capture card delay ([PushFPS site][site]). [O, source's claim]

Model [I]: delay ≈ half to one base frame + generation time. At 60 fps base: 8–17 ms + compute.
Measured: **+10 ms** with FSR 4 ML 2x on the RX 9070 XT
([phone test](../evidence/phone-test-2026-11-27.md), 72 vs 62 ms median) [O]. At a 30 fps base the
same model gives **+17–33 ms**, i.e. ~+20 ms scaled from the measured 0.6 frame. Not measured at a
30 fps base [U].

Frame generation modes in PushFPS ([README][readme], [site][site]) [O, project's claims]:

| Mode | GPU | Multipliers |
|---|---|---|
| PushFlow (PushFPS's own, RIFE on DirectML) | any DX12 GPU (NVIDIA, AMD, Intel) | 2x–4x, Fast/Balanced/Quality |
| NVIDIA Video Frame Generation (VFG) | RTX 40, RTX 50 (RTX 30 experimental) | 2x–8x |
| NVIDIA (DLSS) Frame Generation | RTX 40 (2x), RTX 50 (up to 6x) | 2x–6x |
| AMD FSR Frame Generation | any DX12 GPU (FSR 4 ML on RX 9000, FSR 3.1 otherwise) | 2x |
| AMD FRC video interpolation | AMD GPU, current driver | 2x |
| Intel XeSS FG, ANR by Apex Compute | experimental | up to 4x / 6x |

On NVIDIA specifically:

- **DLSS Frame Generation in a game** uses the game's motion vectors and depth. A captured HDMI
  stream has neither, so any FG on it must estimate motion from the pixels (optical flow). The
  pages read do not say how PushFPS feeds its "NVIDIA Frame Generation" mode without game motion
  vectors (estimated optical flow vs zero motion vectors) [U]. Whatever the input, it is still
  interpolation between two captured frames, so the latency rule above holds [I].
- **NVIDIA Video Frame Generation** (Maxine Video Effects SDK) is an AI temporal interpolation filter
  that synthesises frames between two consecutive source frames, 2x–8x, on Ada and Blackwell; NVIDIA
  lists 1.3 ms (RTX 4090) and 1.9 ms (RTX 5090) per call at 720p 2x, Medium model
  ([NVIDIA VFG docs][vfg], [performance reference][vfgperf]) [O]. Compute is small; the wait for the
  next real frame dominates [I].
- **NVIDIA Smooth Motion** (driver-level FG for DX11/DX12/Vulkan games, RTX 40/50) works on an app's
  swap chain ([TechSpot][techspot], [NVIDIA Linux README][smooth]). Whether it would engage on
  PushFPS's own window, and whether that is useful on top of a video, is not documented [U].
- PushFPS's setup guide says to **capture the console at 60 fps even for a 30 fps game**: half the
  frames are repeats and PushFPS removes them before generating ([site][site]) [O]. That is the
  project's own answer to this question.

## 3. Net HDMI → photons

Today's split (phone test, scenario A): ~41 ms card + USB + driver, ~21 ms PushFPS + composition +
wait for the 165 Hz refresh.

| Setup | Card (loopback) | App + display | FG cost | **Total** | Status |
|---|---|---|---|---|---|
| (a) 1080p60, FG off | 41 | 21 | 0 | **62** (p5–p95 49–76) | measured (phone) |
| (b) 1080p30 + FG 2x → 60 | **60** (measured) | ~21 [I] | +17–33 [I] | **~98–114, ~100** | estimate |
| (c) 1080p60 + FG 2x → 120 | 41 | 21 | +10 | **72** (p5–p95 60–92) | measured (phone) |
| (b') game at 30 fps on the PS5, captured at 60, FG 2x (PushFPS's advice) | 41 | ~21 | +17–33 | ~80–95 | estimate |

So (b) is ~40 ms worse than (a) and ~30 ms worse than (c), and its motion is worse too: the
interpolator works on 33 ms gaps instead of 16.7 ms, so artefacts on fast motion are larger [I]. For
a PS5 game that runs at 60 fps, capturing at 30 also throws away every second real frame.

Where the "headroom" is, and what it buys:

| Resource | 1080p60 YUY2 | 1080p30 YUY2 | Limit? |
|---|---|---|---|
| USB 3 Gen 1 bulk payload | 249 MB/s (~2.0 Gbit/s, ~60 % of 3.2–3.6 Gbit/s practical) | 124 MB/s | **No** at 60 already ([device evidence](../evidence/device-usb3.md)) [O] |
| PC GPU (FG + scaling) | FSR 4 ML 2x at 1080p on RX 9070 XT ran fine | half the FG input rate | **No** for 2x; NVIDIA VFG ~1–2 ms per frame [O/I] |
| Card memory / readout engine | stores and reads 60 frames/s | still stores 60 input frames/s (phase span = one input frame) and reads out more slowly | **No** sign of a limit; its internals are [U] |

Freed bandwidth and GPU time can only buy smoothness (higher FG multipliers, quality tiers,
upscaling) or nothing. Latency is set by the card's frame buffering and paced readout, and by the
interpolator's wait for the next frame, and 30 fps makes both longer.

## 4. Does 30 fps help the firmware work?

- **Genlock (FW4.2–4.4):** the phase spread at 30 fps is still one *input* frame (16.7 ms), so a
  genlock could gain the same ~5 ms, from a 60 ms base instead of 41 [I]. The FW4 routine is gated
  to 1080p60 YUY2 (IRAM `0x32` = 60), so 30 fps stays stock; FW4.4 already lists "30 fps capture
  untouched" as a test ([fw4-plan](../fw4-plan.md)).
- **Fast readout:** the measurement shows the card paces the readout over the output period. At 30
  fps the period is 33 ms, so the readout is *slower*, not faster. A burst readout at 30 fps would at
  best bring it back to the 60 fps numbers, never below them [I].
- **Single buffer / scan-out while storing:** depends on line-level overlap of write and read, which
  is the same at either rate; 30 fps only adds the longer period [I].

30 fps gives the firmware more idle time per frame but no lower bound on latency; for the latency
work it is strictly worse. [I]

## 5. Recommendation for casual play

- **Capture at 1080p60 YUY2**, always, even for a 30 fps game (PushFPS removes repeated frames).
- **Frame generation off** when timing matters (rhythm, platformers, shooters): 62 ms today.
- **Frame generation 2x, 60 → 120**, for slow casual games where smoothness on the 165 Hz monitor is
  worth ~10 ms: 72 ms measured. On NVIDIA, the same rule applies to VFG or "NVIDIA Frame
  Generation" in PushFPS: all are interpolation [I].
- **Do not capture at 30 fps**: ~100 ms estimated, the worst option here.

The 20–35 ms target: today's 62 ms is ~41 card + ~21 app/display. The genlock (floor ~36.5 ms in
FW3) would give ~55–57 ms total; reaching 20–35 needs the card near one frame (~17–20 ms, i.e. a
working single-buffer + fast readout) **and** a leaner app/display path (~10–15 ms: VRR,
"Lowest latency", no FG). Frame generation of any kind moves away from that target, never towards it.

## Open items

- [U] FG cost at a 30 fps base on this PC (phone test with `--fps 30` capture and FG 2x) — only worth
  doing if someone wants to confirm the ~100 ms estimate.
- [U] Re-plug the card and repeat the 30 and 60 fps runs to get stock slip counts (see 1.4).
- [U] How PushFPS's NVIDIA Frame Generation mode gets motion from a captured stream; not tested
  (no NVIDIA GPU here).

[site]: https://dosukasol.github.io/PushFPS/
[readme]: https://github.com/DosukaSOL/PushFPS
[vfg]: https://docs.nvidia.com/maxine/vfx/latest/Filters/VideoFrameGeneration.html
[vfgperf]: https://docs.nvidia.com/maxine/vfx/1.3.0/WindowsVFXSDK/PerformanceReference.html
[techspot]: https://www.techspot.com/news/106625-nvidia-answer-amd-fluid-motion-frames-works-all.html
[smooth]: https://download.nvidia.com/XFree86/Linux-x86_64/595.58.03/README/nvpresent.html

## Re-run after a re-plug (2026-11-28 01:41–01:50)

Card re-plugged, no HID access, same loopback, 3-minute runs (`results/2026-11-28_01-4*-run-replug-*`):

| Run | Delivered fps | mean | p5 | p50 | p95 | Real slips |
|---|---|---|---|---|---|---|
| YUY2 1080p60 | 59.961 | 41.60 | 33.33 | 41.18 | 49.34 | 19 (6.3/min) |
| YUY2 1080p30 | 30.005 | 60.35 | 52.18 | 60.76 | 66.28 | 4 (1.3/min) |
| MJPEG 1080p30 (negotiated) | 59.986 | 40.95 | 35.05 | 39.95 | 48.54 | 10 (3.3/min) |

The 30 fps result is confirmed (+19 ms), and MJPEG at "30 fps" is delivered at 60 fps also on a
stock card, so that is firmware behaviour, not a state left by HID work. The 62.6 fps / 476 repeats
of the first `p60-ref` run did not come back; htotal read 2370 shortly after that run, so its cause
stays unknown (possibly HID traffic from another session during the preceding MJPEG run).
