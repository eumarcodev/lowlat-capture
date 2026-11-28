# Low-latency PS5 capture on Windows: project plan

Status: draft 1, 2026-11-27. Owner decisions still open are listed at the end.

Goal: play the PS5 **on the PC monitor, through the capture card**, with the lowest possible delay,
and keep the picture usable in OBS Studio, Veyra (NRVideo) and PushFPS.

---

## 1. What is connected, and which driver runs it

Full evidence: [evidence/device-usb3.md](evidence/device-usb3.md).

- The card is `USB\VID_345F&PID_2131` ("USB3 Video"), a MacroSilicon MS2131-class HDMI-to-USB
  bridge: HDMI in up to 4K60, USB out up to **1080p60** (YUY2 or MJPEG), plus UAC1 audio and a
  vendor HID interface.
- It runs at **SuperSpeed 5 Gbps** on the CPU-attached AMD xHCI controller. Good port.
- **There is no vendor driver.** Every interface uses Microsoft inbox drivers: `usbvideo.sys`
  (the UVC class driver, an AVStream/KS minidriver) for video, `usbaudio.sys` for sound and
  `HidUsb` for the vendor HID. The card is a plain UVC 1.x device.
- Video uses one **bulk** endpoint. YUY2 1080p60 needs about 2.0 Gbit/s, which the link carries
  with room to spare, so the lossless YUY2 path is available.

### Was `rea` needed?

No, so it was not installed. REA is for reverse engineering shipped binaries. Here the driver is
Microsoft's own UVC class driver, whose behaviour is defined by the public USB Video Class
specification, and the device has no vendor software to analyse. The card's firmware is the part
that could hold latency, and no driver (ours or Microsoft's) can change it. REA becomes relevant
only if we later want to decode the vendor HID protocol (for example from a vendor tool for this
chip family); that would be a separate, optional task.

### Where the delay comes from

A frame goes through these stages. Only some of them are ours to change:

| # | Stage | Who controls it | Lever |
|---|---|---|---|
| 1 | PS5 renders and sends HDMI | Sony | none (constant) |
| 2 | Card receives HDMI, scales 4K→1080p if needed, buffers, packs YUY2/MJPEG | card firmware | PS5 output resolution, YUY2 vs MJPEG |
| 3 | USB transfer of the frame (≈ 4.1 MB per YUY2 frame) | link + `usbvideo.sys` | transfer queue, whole-frame vs partial delivery |
| 4 | `usbvideo.sys` completes the frame, KS hands it up | Windows | which API path the app uses |
| 5 | Frame Server (Media Foundation) or ksproxy (DirectShow) → app queue | Windows + app | Frame Server mode, app buffering |
| 6 | App processing (OBS scene, PushFPS frame generation) | app | app settings |
| 7 | Present → DWM composition → monitor scanout and response | app + Windows + monitor | flip model, fullscreen, VRR, refresh rate |

Hypothesis to test first: most of the controllable delay sits in stages 5–7 (queues and
presentation), plus stage 2 when the PS5 sends 4K and the card has to downscale. The driver
(stage 4) is probably a small share. The measurement suite in section 2 decides this with numbers
before any capture code is written.

---

## 2. How to measure latency

### Chosen method: loopback through the card, with one clock

The PC itself is the video source. A second output of the RX 9070 XT goes into the card's HDMI
input (the owner confirmed a free output and cable). Then:

1. **Generator** (`lowlat-probe gen`): runs fullscreen on that output at 1920×1080@60 and draws on
   every frame a machine-readable stamp: the frame number as a row of black/white blocks, once at
   the **top** and once at the **bottom** of the picture. For every frame it records the moment
   scanout starts, from DXGI frame statistics (`GetFrameStatistics`: `PresentCount`,
   `SyncQPCTime`), in `QueryPerformanceCounter` time.
2. **Analyser** (`lowlat-probe cap`): opens the card through the path under test (Media
   Foundation source reader, DirectShow, or later our raw backend), decodes the stamp of every
   captured frame and records the arrival time in the same QPC clock.
3. Latency per frame = arrival − scanout start. Top stamp vs bottom stamp shows whether the card
   delivers whole frames or streams rows. The tool reports p50 / p95 / p99 / max, jitter, dropped
   and repeated frames, and writes a CSV for every run.

Variables the generator can switch without the PS5: 1080p60 vs 2160p60 output (does the card's
downscaler add a frame?), and RGB vs YCbCr, limited vs full range.

### Second layer: what the eye sees (phone at 240 fps)

The loopback numbers stop at "the app has the frame". To include presentation (stage 7), a
240 fps phone (owner has one) films the main monitor while it shows, side by side:

- a native window that draws the current QPC counter directly at 165 Hz, and
- the app under test (OBS preview, PushFPS, our viewer) showing the captured counter.

Both are on the same monitor, so the monitor's own delay cancels out and the difference is
capture + app + composition. One phone frame is 4.2 ms; take at least 20 readings per setup and
report the median. This also checks the loopback tool against reality.

### Final sanity check with the PS5

With the best setup found, film the controller and the screen at 240 fps, press a button that
gives an instant on-screen response (a menu move), and compare against the starting setup. This
includes the game's own delay, so it is only used to compare setups, never as an absolute figure.

### Why not the web stopwatch

The original idea (a millisecond stopwatch web page on the PC and on the PS5, compared on screen)
was considered and rejected as the main method:

- The two clocks would be synchronised over the internet: browser time sync errors are in the
  10–50 ms range, the same size as the thing being measured.
- The PS5 browser is hidden and runs at 60 Hz with its own rendering jitter; the PC browser adds
  `requestAnimationFrame` jitter on top.
- The PS5 picture is only visible *through* the capture card, so there is no independent view of
  the PS5 timer anyway.
- It gives one reading per screenshot; the loopback gives 3,600 readings per minute, frame-exact,
  with one clock.

The loopback keeps the good part of the idea (show a counter, compare it with what was captured)
and removes the clock-sync error by making the PC both source and receiver.

---

## 3. Can the PC handle 1080p60? Yes

Ryzen 7 5700X, 32 GB, RX 9070 XT, SuperSpeed port on the CPU controller. YUY2 1080p60 uses about
40 % of the USB link; colour conversion and display cost well under 1 ms per frame on this GPU;
recording uses the GPU's AMF encoder. Details and caveats in
[evidence/device-usb3.md](evidence/device-usb3.md#host). Two things to set:

- Turn on **FreeSync/VRR** for the Samsung monitor: 60 fps on a fixed 165 Hz refresh shows uneven
  frame times (165/60 = 2.75).
- Keep the card on the current port (CPU-attached xHCI). Do comparisons on the same port.

The card itself is the limit: it outputs at most 1080p60 (2560×1440 only at 30 fps).

---

## 4. Should the driver be rewritten?

### A replacement kernel driver: no

- **Small gain at best.** A new KMDF/AVStream driver would still hand frames to the same KS,
  Frame Server and DirectShow layers that OBS and PushFPS use, which is where the queues are. It
  cannot change the card firmware (stage 2) or presentation (stage 7).
- **Signing.** Windows 11 only loads kernel drivers signed by Microsoft (attestation signing
  through the Partner Center, which needs an EV code-signing certificate held by a company or
  person, renewed yearly). Without it users must enable test signing, which many anti-cheat
  systems and some security setups refuse. That is a poor fit for a free project anyone can use.
- **Risk.** A kernel bug is a blue screen; `usbvideo.sys` is maintained and patched by Microsoft.

### A user-mode capture stack: maybe, if the numbers justify it

The only place a custom stack can win is stages 3–5: reading the UVC bulk stream directly, with
our own transfer queue, no Frame Server/ksproxy hop, and (for our own viewer) delivering the frame
in slices as rows arrive instead of waiting for the whole frame. This runs in user mode:

- **UsbDk** (Apache-2.0, Microsoft-signed, from Red Hat) can detach the card from `usbvideo.sys`
  at runtime and give raw access, with no INF to sign. When our app closes, the card is a normal
  camera again.
- Alternative: bind **WinUSB** with an INF installed through libwdi (self-generated certificate,
  as Zadig does). Simpler at runtime, but the card stops being a camera until the INF is removed.
- UVC parsing: `libuvc` (BSD) on `libusb` (LGPL-2.1, linked dynamically) or a small parser of our
  own (the bulk payload header is 12 bytes; YUY2 needs no decoding).

Trade-off: while our stack owns the card, other apps cannot open it as a camera, so frames must
reach OBS/PushFPS/Veyra through our own outputs (section 5).

**Go / no-go rule:** build the raw stack past the spike only if the loopback shows it beats
`usbvideo.sys` + the best API path by **≥ 2 ms at p50 or ≥ 5 ms at p99**. Otherwise the project
ships the measurement tools and the tuning guide, which is already a useful result.

---

## 5. How the picture reaches OBS, Veyra and PushFPS

| Target | Path | Notes |
|---|---|---|
| PushFPS (and its "Other app" input) | **Frame Input API**: named shared memory `Local\PushFPS.FrameInput.<channel>`, 3 slots, QPC timestamps. Header and samples are MIT. | Today it accepts BGRA/RGBA only, so YUY2→BGRA costs one conversion (< 1 ms on GPU). Propose upstream an NV12/YUY2 format (API version 2) to skip it. |
| OBS Studio | Native source plugin: async video source with `VIDEO_FORMAT_YUY2` and unbuffered mode | No conversion, no extra queue. Must be GPL-2.0-or-later (links libobs). |
| Veyra (NRVideo) | Reads capture cards as cameras, same base as PushFPS | Use the virtual camera, or Veyra's own frame input if it has one; check its current source code first. |
| Any camera app | Windows 11 virtual camera (`MFCreateVirtualCamera`) | Goes through Frame Server, so it may give back part of the gain. Measured like everything else. |
| Our own viewer | D3D11/12 flip-model swap chain, tearing allowed, VRR, optional slice presentation | The lowest-latency way to *play*; record/stream from the other outputs in parallel. |

If the go/no-go rule says no, all these apps simply keep using the card as a camera with the
settings from the tuning guide.

---

## 6. Phases

Each phase ends in a release on `main` (gitflow, section 7) and has a gate.

| Phase | Content | Gate / output |
|---|---|---|
| **F0 Bootstrap** | Repo, licences, gitflow, CI (GitHub Actions, MSVC + CMake), issue templates, move `tools/usb-probe` in | `v0.1.0`: repo public, CI green |
| **F1 Measurement suite** | `lowlat-probe run`, `capture`, `gen`, `counter`; Media Foundation and DirectShow backends; CSV + JSON; phone-test guide | Done: 3-minute runs reproduce p50 within 0.3 ms. Baseline 33–49 ms, see [evidence/baseline-2026-11-27.md](evidence/baseline-2026-11-27.md). `v0.2.0` |
| **F2 Tuning matrix (no new capture code)** — loopback part done in `v0.3.0`: no setting changes the 40–42 ms average; 60.000 Hz minimises stutter; see [tuning.md](tuning.md). Phone test done in `v0.4.0` (PushFPS 62 ms windowed, +10 ms with frame generation). PS5 check: signal confirmed (59.95 fps, HDR off); button-to-photon test skipped by the owner, since the loopback already measures the capture chain. **F2 closed.** | Measure: source 60.000 vs 59.94 Hz (moves the clock slips); YUY2 vs MJPEG; 1080p vs 4K input; HDR off/on; Frame Server mode on/off; OBS buffering on/off; PushFPS "lowest latency"; port; VRR. Then the PS5 sanity check | `docs/tuning.md` with numbers. Likely the biggest practical win. `v0.3.0` |
| **F3 Raw UVC spike** | UsbDk + raw bulk reader, YUY2 frames with QPC at USB completion and UVC PTS/SCR; same loopback test | Apply the go/no-go rule. If no-go: stop, publish `v1.0.0` with tools + guide |
| **F4 Outputs** | PushFPS Frame Input sender; OBS plugin; virtual camera; own viewer | Each output measured with the loopback; no output may add > 1 ms p50 over the raw reader. `v0.5.0`… |
| **F5 Advanced** | Slice (partial-frame) presentation in our viewer; upstream PR to PushFPS for YUY2/NV12 frame input; audio path (UAC1) with lip-sync offset | Measured gain or dropped |
| **F6 1.0** | Installer/zip, signed binaries if a free OSS signing service accepts the project (SignPath Foundation), docs, tested-card list | `v1.0.0` |

### Optional phase FW: card firmware research

Added 2026-11-27 at the owner's request, after F2 showed that the card itself sets the 33–49 ms.
Runs only after the phone test, and can stop at any step.

Why: the MS2131's 8051 firmware does not process video, it configures a fixed-function pipeline.
The only gain firmware could give is an input-locked output mode, if the silicon has one (no public
datasheet says so). That would remove the 0–16.7 ms phase spread (~8 ms on average) and the
stutters. If no such mode exists, the gain is zero.

Prior work: [BertoldVdb/ms-tools](https://github.com/BertoldVdb/ms-tools) (reads and writes the MS2130
flash over the vendor HID interface; the MS2130 runs its whole firmware from external flash) and
[sandbox-pokhara/ms21xx-firmware-research](https://github.com/sandbox-pokhara/ms21xx-firmware-research)
(firmware format, HID read/flash tool). Compatibility with PID 2131 is not confirmed.

| Step | Content | Rule |
|---|---|---|
| FW1 Read-only | Confirm the tools talk to the 2131 over HID (MI_04); back up the flash | No writes of any kind |
| FW2 Analysis | Disassemble the 8051 firmware; this is where `rea` is useful (firmware targets). Find the registers for output timing and frame buffering | Read-only |
| FW3 Volatile experiments | Change those registers in RAM only (lost on replug); measure each change with `lowlat-probe run` | Owner approves the list of registers first |
| FW4 Flash | Only if FW3 found a real gain: write a patched firmware, keeping the backup | Explicit owner approval; risk of bricking the card |

Go/no-go: stop after FW2 if no plausible timing control is found, and after FW3 if no change beats
the run-to-run noise (~2.6 ms in mean).

Status 2026-11-28: FW1 done (HID works on PID 2131, flash backed up, build `Apr 09 2025`,
[evidence](evidence/fw1-research-2026-11-28.md)). FW2 go (no hardware genlock; stock Timer 1 loop
trims htotal toward the USB rate, never the input; [evidence](evidence/fw2-analysis-2026-11-28.md)).
FW3 phase sweep go: best phase ~35 ms vs ~41 ms mean, ~5–6 ms possible gain. PC-side phase hold
(loopback only, htotal knob): mean 38.8 ms, p95 44 ms, 1.7–2.7 slips/min; stable floor ~36.5 ms
([evidence](evidence/fw3-phase-sweep-2026-11-28.md)). A genlock that helps a console needs FW4:
step-by-step plan with gates in [fw4-plan.md](fw4-plan.md).

Scope note: the card exposes the same UVC interface as many MS2130/MS2131 sticks, so the tools
should work for other cheap UVC cards; a "report your card" issue template collects
`uvcdump` output from users.

---

## 7. Repository and gitflow

### Licence (the owner asked which is best)

The owner wants anyone to be able to download, use and contribute. Recommendation:

- **MIT** for the project (core library, probe tools, PushFPS sender, viewer). It is the shortest
  and most widely understood permissive licence: anyone may use, change and redistribute, also in
  other projects (including GPL ones like PushFPS and commercial ones), as long as the notice is
  kept. Apache-2.0 would add an explicit patent grant but is longer; MIT is the usual choice for
  small tools.
- **GPL-2.0-or-later** only for the OBS plugin folder, because OBS plugins link libobs, which is
  GPL. The plugin folder gets its own `LICENSE`.
- Contributions under the **DCO** (`Signed-off-by:` line), no CLA.

### Branches

- `main`: released code only; every merge is tagged `vX.Y.Z` (SemVer).
- `develop`: integration branch; default branch for pull requests.
- `feature/<short-name>` from `develop`, merged back by pull request (squash).
- `release/X.Y.Z` from `develop`: version bump, changelog, fixes only; merged into `main` (tag)
  and back into `develop`.
- `hotfix/X.Y.Z` from `main`: merged into `main` (tag) and `develop`.
- Branch protection on `main` and `develop`: pull request + green CI required, no force push.
- Conventional Commits; `CHANGELOG.md` kept per release.

### Layout

```
docs/                 PLAN.md, measurement.md, tuning.md, evidence/
tools/usb-probe/      uvcdump.ps1, uvcparse.py (descriptor dump, no driver changes)
src/probe/            lowlat-probe: generator, analyser, backends (mf, dshow, raw)
src/core/             raw UVC capture (UsbDk/libusb), frame timing        (F3)
src/sinks/pushfps/    PushFPS Frame Input sender                          (F4)
src/sinks/obs/        OBS source plugin, own LICENSE (GPL-2.0-or-later)   (F4)
src/sinks/vcam/       Windows 11 virtual camera                           (F4)
src/viewer/           low-latency viewer                                  (F4/F5)
tests/
.github/              workflows (build, release), issue and PR templates
LICENSE  CONTRIBUTING.md  CODE_OF_CONDUCT.md  SECURITY.md  CHANGELOG.md  README.md
```

Stack: C++20, CMake, MSVC, Windows SDK; Python only for small tools.

---

## 8. Open decisions for the owner

1. Repository name on GitHub (`eumarcodev/<name>`). Suggestion: `lowlat-capture`.
2. Licence: confirm MIT (+ GPL-2.0-or-later for the OBS plugin folder).
3. Current PS5 video settings (resolution 4K/1080p, HDR, RGB range) for the baseline.
4. Whether FreeSync/VRR is on for the Samsung monitor.
5. Start F0 + F1 now?
