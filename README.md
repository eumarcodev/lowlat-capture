# lowlat-capture

*[Português (Brasil)](README.pt-BR.md)*

Measure and reduce the delay of USB (UVC) HDMI capture cards on Windows, so a console can be played
on the PC monitor through the capture card. First target: MacroSilicon MS2131-class cards
(`USB\VID_345F&PID_2131`, "USB3 Video") feeding OBS Studio, Veyra and PushFPS.

> Status: the measurement tool (`lowlat-probe`) works. A modified firmware (FW4.5c: genlock plus a
> single buffer) cuts the card's mean delay by 49 % (41.6 → 21.1 ms) and its stutters by 87 % on the
> reference card. HDMI in → photons with PushFPS drops from 62 to 46 ms (see
> [Firmware results](#firmware-results)). Our own viewer (`lowlat-view`) brings the PC side down
> from ~25 to ~3 ms: HDMI in → photons is **25 ms** (phone, median), against 46 ms with PushFPS and
> 62 ms with stock ([evidence](docs/evidence/viewer-2026-11-28.md)). Nothing here replaces or
> modifies Windows drivers.

> **⚠️ Warning: use at your own risk.** The firmware tools (`tools/fw-probe/`) read and can **write**
> the card's memory. Misuse, a wrong image or an interrupted write can **brick the card for good**.
> Everything here was tested on **one single card**, the reference card below, with one firmware
> build (`Apr 09 2025`), and on no other. Cards with the same chip can have other firmware or other
> hardware. The author **takes no responsibility** for any damage, lost card or other loss: anyone
> using these tools does so at their own risk. The software is provided "as is", without warranty
> (see the [licence](LICENSE)). The measurement tools (`lowlat-probe`, `tools/usb-probe`) only read
> and never change the card.

## How this project is run: engineering principles and AI

AI writes much of the code and analysis in this project, but nothing here is improvised. The
problem, the goals, the architecture, the acceptance criteria and the quality rules are mine, and
the AI works inside them. They are the same rules I apply in my professional work, and each one
can be checked in the repository itself:

1. **Measure before claiming.** A gain counts only with a real measurement: before and after, on
   the same PC, port and settings, with medians and percentiles (never a single number) and without
   the warm-up. When there is no measurable gain, it is reported as such.
   [CONTRIBUTING](CONTRIBUTING.md) requires `lowlat-probe` results before and after, and the raw
   logs are in [`docs/evidence/`](docs/evidence/), failed attempts included (FW4.5 and FW4.5b).
2. **Every test starts from a clean install.** A setting left over from an earlier test can make
   a result look better or worse than it is: a false positive. So before each test of an app's
   settings (PushFPS included), the app goes back to the settings it has right after it is
   installed, only the settings under test are changed, and only then does the test run. What was
   changed is written next to the result. For the same reason PushFPS was removed from the
   measuring PC on 28 November 2026, and each test starts from a fresh install.
3. **More than one instrument for the same number.** The loopback measures the card. A 240 fps
   phone video measures the light leaving the screen. `lowlat-view` measures itself. A new
   instrument counts only after it has been checked against the physical reference.

   For the PC side I chose [PresentMon](https://github.com/GameTechDev/PresentMon) (Intel, open
   source). It reads the presentation events that Windows itself records (ETW), so it does not
   depend on what an app says about itself, and it works the same on any app: ours, PushFPS, OBS.
   It answers what neither the phone nor the app can: whether a frame went through the desktop
   compositor (DWM) or straight to the screen (independent flip), whether vsync and tearing were
   on, and how long it took from `Present` to the screen. That is how the ~25 ms that PushFPS adds
   was split into its parts before any code was changed.
4. **Gates before any irreversible step.** Before a flash write, in this order:
   - a backup checked by SHA-256;
   - a volatile experiment on the hardware (the single buffer was proven in RAM before FW4.5c);
   - tests in an 8051 simulator;
   - an independent review by another model, which gets only the code and not the conclusions of
     whoever wrote it;
   - and last, my approval of each write.
5. **Done only with evidence.** Nothing is called finished while something is pending. What was not
   verified is said in so many words (for example, "to be confirmed with the phone").
6. **Generic, not built for my bench.** Runtime decisions come from what the system reports
   (tearing support, display output, refresh rate), not from values fixed to my machine. The
   reference card is a measuring instrument. What was tested only on it is written as such,
   starting with the warning at the top of this README.
7. **Architecture with separate responsibilities and a set budget.**
   - The measurement tools only read and never change the card.
   - Capture is one library shared by `lowlat-probe` and `lowlat-view`.
   - Each output has a delay budget, and [PLAN](docs/PLAN.md) holds the go/no-go rules of every
     phase. An output may not add more than 1 ms (p50) over the raw capture; the viewer adds
     0.37 ms.
8. **Team process, even on a personal project.**
   - Git Flow (`develop` and `main`, one branch per topic, small pull requests) and Conventional
     Commits with DCO.
   - Green CI, C++20 with `/W4 /permissive-` and no warnings.
   - Unit tests for the logic that decides results (stamp and clock decoding, the flash writer, the
     firmware patches).
   - Code and commits in English; documentation in Portuguese and English.
9. **Mistakes in the open.** The AI's mistakes and how they were caught are listed in
   [AI models used, and the mistakes they made](#ai-models-used-and-the-mistakes-they-made), not
   erased from the history.
10. **Cost and continuity.** Every step is checked before waiting on it, because a test that never
   started must not burn hours of agent time. What each step taught (numbers, pitfalls, procedures)
   goes into a project memory, [ai-memory](https://github.com/akitaonrails/ai-memory), so any
   session, from any agent, can continue without losing context.
11. **Test the real use case, not only the easy one.** The measurements reproduce how the
   project is meant to be used: playing GTA VI on a base PlayStation 5 (the original "fat" model,
   with the disc drive), which runs the game at 30 fps in a 60 Hz signal. So the generator also
   simulates 30 fps of content (`lowlat-probe gen --content-fps 30`), and a setting is recommended
   only after it was measured in that scenario, not only in the 60 fps test.

**Who does what.**

| Who | What |
|---|---|
| Me | The problem and the goal (20–35 ms from HDMI to the screen), the architecture and scope decisions, the acceptance criteria, the process rules, the approval of every irreversible step, the hardware and the physical tests |
| The AI | The research, the firmware analysis, the implementation, the tests, running the measurements and drafting the documentation, always inside these rules and with the result reviewed before it goes into the project |

## Reference card

The card used in every test, bought on Mercado Livre (Brazil):
[Placa de Captura 4K USB 3.0 HD 60 fps Full HD 1080p, 8x Tech, black](https://produto.mercadolivre.com.br/MLB-5724926550-placa-de-captura-4k-usb-30-hd-60-fps-full-hd-1080p-8x-tech-preto-_JM).
The link is only a reference: I sell nothing and have no relation with the seller. Listings change
and the same product can ship with another chip, so check yours: in Device Manager it should show
as "USB3 Video" with ID `USB\VID_345F&PID_2131` (MacroSilicon MS2131). Despite the "4K" in the
listing, it captures at most 1080p60 (it accepts a 4K input and scales it down).

### Reference PC and USB port

Every number in this README was measured on this PC:

| Part | What |
|---|---|
| Motherboard | Gigabyte B550M AORUS ELITE (BIOS FG) |
| CPU | AMD Ryzen 7 5700X (8 cores, 16 threads) |
| RAM | 32 GB DDR4 at 3600 MT/s (2 modules) |
| GPU | AMD Radeon RX 9070 XT (driver 32.0.32029.2010) |
| Main monitor | Samsung QN90F 43" (Neo QLED TV), 3840×2160 at 165 Hz, Game Mode on |
| Card input | RX 9070 XT DisplayPort output → DP-to-HDMI cable → card HDMI input, 1920×1080 at 60 Hz |
| OS | Windows 11 Pro Insider Preview, build 26320, inbox drivers only (`usbvideo.sys`), Frame Server left at the Windows default |

**The card is on a rear USB port wired straight to the CPU**: the AMD xHCI controller of the
Ryzen CPU itself (`VEN_1022&DEV_149C`, ACPI `XHC0`, root port 6), at SuperSpeed 5 Gbps. There is no
chipset, hub, front panel or add-in controller between the card and the CPU. A hub or a slower
controller adds its own delay and jitter, so compare results only on the same port. Use
[`tools/usb-probe/`](tools/usb-probe/) to see which controller and port your card is on, and the
link speed.

## Firmware results

The card's USB output clock is not locked to the HDMI input, so the phase between them drifts and
adds 0–16.7 ms plus small stutters ("slips"). Our modified firmware adds a **genlock**: a routine in
the card's 8051 main loop that measures that phase and nudges the output line length (htotal) to
hold it at a fixed point. Since FW4.4 it turns itself on at power-up.

Loopback on the reference card (MF YUY2 1080p60, 60 Hz source, display → app):

| Firmware | What changed | Mean (ms) | p95 (ms) | Slips/min | Mean vs previous | Mean vs stock | p95 vs stock | Slips vs stock |
|---|---|---|---|---|---|---|---|---|
| Stock (`Apr 09 2025`) | — | 41.60 | 49.34 | 6.3 | — | — | — | — |
| FW4.1 | Timestamp only | 39.63 | 48.85 | 6.3 | −4.7 % | −4.7 % | −1.0 % | 0 % |
| FW4.1b | Routine added, not hooked | 41.45 | 49.25 | 9.0 | +4.6 % | −0.4 % | −0.2 % | +43 % |
| FW4.2 | Routine hooked, genlock off | 42.25 | 48.66 | 1.3 | +1.9 % | +1.6 % | −1.4 % | −79 % |
| FW4.3 | Genlock on over HID (volatile), tuned | 35.98 | 37.67 | 0 | **−14.8 %** | −13.5 % | −23.7 % | −100 % |
| FW4.4 | Genlock on by default, 2 h soak | 36.45 | 40.90 | 1.0 | +1.3 % | −12.4 % | −17.1 % | −84 % |
| **FW4.5c** | **Single buffer + genlock target 30, 20 min soak** | **21.08** | **22.20** | **0.8** | **−42.2 %** | **−49.3 %** | **−55.0 %** | **−87 %** |

- **FW4.1 to FW4.2 behave like stock.** The genlock is off in all of them. The differences between
  them, slips included, are the free-running phase landing in different places on each run, not an
  effect of the firmware.
- **The gain comes from the genlock (FW4.3).** It is about 5 ms less on the mean, the worst frames
  are much closer to the mean, and the stutters are almost gone.
- **FW4.4 keeps that gain without the PC doing anything.** Over a 2-hour
  soak (431,950 frames), every 10-minute mean stayed between 35.95 and 36.99 ms, with no card restart.
  The flash read back byte-identical.
- FW4.1 to FW4.3 are single 3-minute runs; FW4.4 is a 2 h run. FW4.3 and stock ran in exclusive
  fullscreen, while most FW4.4 runs ran in a borderless window, which may explain part of its higher
  p95. A 3-minute FW4.4 run in exclusive fullscreen gave 36.56 / 39.88 ms / 1.0 slips per minute.
- **Other inputs:** a 59.94 Hz source gives the same result (mean 36.6–37.1 ms). A 4K input is held
  too (36.85 ms). A 720p input is left as stock (the genlock only runs with a 1080p input).
- **FW4.5c (the final result so far): single buffer.** Both frame buffers point at the same
  memory, and the genlock keeps the reader just behind the writer. Over a 20-minute soak (71,998
  frames) the mean is **21.08 ms (−49 % against stock)**, p50 20.83, p95 22.20, with no card
  restart and no single-buffer release during a run. 59.94 Hz gives 21.72 ms (p95 30.60), MJPEG
  21.34 ms, and after a 720p input the card goes back to the single buffer by itself. A 720p input
  stays in double buffer at about stock latency (40.3 ms), because the genlock does not run there
  ([evidence](docs/evidence/fw4-5-single-buffer-2026-11-28.md)).
- **Known limits of FW4.5c:** for ~1–1.6 s after the stream starts, a few old frames can come out
  (the single buffer turns on before the phase reaches its target). A source that is not at 60 or
  59.94 Hz (for example ~59.7 Hz retro consoles) keeps the single buffer on with a rotating phase,
  which may tear; `genlock_ctl.py sbmode 0` turns the single buffer off (volatile).
- **HDMI in → photons (phone test, PushFPS):** **46 ms** with FW4.5c, against 62 ms with stock
  (−16 ms, −26 %). The card part is now ~21 ms; the remaining ~25 ms are PushFPS, Windows
  composition and the monitor refresh ([evidence](docs/evidence/phone-test-fw45c-2026-11-28.md)).
- **Not tested yet:** a real console (PS5).

Details: [FW4.3](docs/evidence/fw4-3-genlock-tuning-2026-11-28.md),
[FW4.4](docs/evidence/fw4-4-genlock-on-2026-11-28.md),
[FW4.5](docs/evidence/fw4-5-single-buffer-2026-11-28.md), plan and gates in
[docs/fw4-plan.md](docs/fw4-plan.md). The firmware tools carry the warning at the top of this page.

## What is in the repository

| Path | What |
|---|---|
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | **Roadmap**: what comes next, and what depends on the project getting traction |
| [`docs/PLAN.md`](docs/PLAN.md) | Project plan: findings, method, phases, go/no-go rules |
| [`docs/measurement.md`](docs/measurement.md) | How to measure capture latency with `lowlat-probe` |
| [`docs/tuning.md`](docs/tuning.md) | Which settings matter, with measured effects |
| [`docs/evidence/`](docs/evidence/) | What was observed on the reference PC |
| [`tools/usb-probe/`](tools/usb-probe/) | Dump a card's USB/UVC descriptors (read-only, no driver changes) |
| [`src/probe/`](src/probe/) | `lowlat-probe`: frame-stamp generator + capture analyser; the capture backends (`lowlat_capture`) |
| [`src/viewer/`](src/viewer/) | `lowlat-view`: low-latency viewer (flip model, tearing, present on arrival) that measures itself |

## 60 Hz vs 59.94 Hz, and why it matters for capture

"60 Hz" video comes in two flavours:

- **60.000 Hz** exactly, common for PC outputs.
- **59.94 Hz**, exactly 60 × 1000/1001 = 59.94006 Hz. It comes from 1953 colour TV (NTSC), where
  the frame rate was lowered by 0.1 % so the colour signal would not interfere with the sound
  carrier. TVs, consoles and capture cards still use it, often while labelling it "60 Hz".

The gap is only 0.06 Hz, which is **one frame every ~16.7 seconds**. A capture card whose output
clock is not locked to its input (most cheap USB cards, including the MS2131 class) must repeat or
drop a frame each time the two clocks drift a whole frame apart. At that moment:

- the picture shows a small stutter, and
- the capture latency jumps by up to one frame (16.7 ms at 60 Hz).

So the source rate closest to the card's own clock gives the fewest stutters and the steadiest
latency. `lowlat-probe run --gen-hz 59.94` and `--gen-hz 60` measure both on your card; the
`slips` line in the summary counts the repeats and drops per minute.

Measured on the MS2131-class reference card: **60.000 Hz input gave 2.7 slips per minute, 59.94 Hz
gave 5.7–14.7**, with the same average delay. This card's own clock is closer to 60.000 Hz, so a
source set to exactly 60 Hz stutters least. See [docs/tuning.md](docs/tuning.md).

## Capturing at 30 fps does not help (it hurts)

Many users capture these cards at 30 fps, sometimes to use frame generation back to 60. Measured in
the loopback (3-minute runs, 60 Hz source, freshly re-plugged card; an earlier round gave the same
values):

| Capture | Card delay (mean) | p5 | p95 |
|---|---|---|---|
| 1080p60 YUY2 | 41.6 ms | 33.3 | 49.3 |
| **1080p30 YUY2** | **60.4 ms** | 52.2 | 66.3 |
| 1080p30 MJPEG | the card delivers 60 fps anyway (41.0 ms) | | |

At 30 fps the card sends each frame paced over the 33 ms output period instead of 16.7 ms: ~19 ms
slower. Frame generation (PushFPS, FSR, NVIDIA) interpolates and must wait for the next real frame,
which takes twice as long at 30 fps. HDMI to photons:

| Setup | Total |
|---|---|
| 1080p60, no frame generation | **62 ms** (measured; **46 ms** with FW4.5c) |
| 1080p60 + frame generation 2x (60 → 120) | 72 ms (measured) |
| 1080p30 + frame generation 2x (30 → 60) | **~100 ms** (estimate) |

Capture at **1080p60**, even for 30 fps games (PushFPS drops the repeated frames). Details and
sources: [docs/notes/1080p30-framegen.md](docs/notes/1080p30-framegen.md).

## Frame generation for a 30 fps game: GTA VI on the PS5, simulated

One reason for this project is to play **GTA VI**, which runs at 30 fps on the PlayStation 5, with a
better picture and smoother motion. The console here is a **base PS5, the original "fat" model with the
disc drive**. Until it can be measured with the game, it is simulated: `lowlat-probe gen
--content-fps 30` holds every frame for two refreshes of the 60 Hz signal, as a 30 fps game does, and
PushFPS takes 30 new frames a second with its "60→30" mode.

PushFPS with frame generation 2X (30 → 60), upscaling FSR 4.1 from 1080p to 4K, "Lowest latency", full
screen; RX 9070 XT, 4K 165 Hz TV with VRR; every run from a clean install. Delay on the PC only (the card
and the TV come on top):

| Frame generation | 30 fps game (GTA VI simulation) | 60 fps game | GPU (30 fps) |
|---|---|---|---|
| **FSR 4** | **24.7 ms**, 60 fps even | 16.6–16.8 ms, steady | 22 % |
| FSR 3.1 | 24.6–24.7 ms, 60 fps even | 16.0–18.1 ms, one run lost most generated frames | 22 % |
| AMD FRC | 25.3–25.6 ms, 60 fps even | 14.8–19.7 ms, one run lost most generated frames | 13 % |

- A 30 fps game costs ~8 ms more than a 60 fps one: the real frame waits longer for the generated one.
- At 30 fps the three are within 1 ms; at 60 fps FSR 4 is the steadiest. Recommended start: **FSR 4 upscaling
  with FSR 4 frame generation**, as played with GTA VI below (the picture quality test below favours
  FSR 3.1 on a synthetic scene; FSR 3.1 was not played).
- Anything over the full-screen picture (another window, a notification, the control bar) makes Windows
  compose it: from 0.4 to ~15 ms between Present and the screen.

**Picture quality.** `lowlat-probe gen --motion PX` draws a moving scene (a sunset city that pans like a
camera turn, with an object moving over it) under the same stamps and clock, at the same speed in
pixels a second at 30 or 60 fps. PushFPS's own frame quality test withholds every second real frame and
compares the generated frame with it; the number is the **gain over a plain blend** of the two real
frames (higher is better; below 0 the method does worse than blending). The rows below have the gap and
motion of a **30 fps game in play** (3 runs each, every run from a clean install):

| Frame generation | Moderate camera turn (960 px/s) | Fast camera turn (2880 px/s) |
|---|---|---|
| FSR 4 | +0.34 dB | +0.13 dB |
| **FSR 3.1** | **+0.83 dB** | **+0.79 dB** |
| AMD FRC | +0.87 dB | −0.06 dB (most bad pixels) |

- On this synthetic scene FSR 3.1 makes the best picture at the same delay as FSR 4, and FSR 4 is the
  weakest of the three. The scene is not a game (its stamps and clock change every frame), so the test
  with GTA VI compares **FSR 4 and FSR 3.1** frame generation, both with FSR 4 upscaling.
- The differences are under 1 dB; at twice the gap every method falls below a blend on the fast turn.

**Played with GTA VI on the PS5.** The same chain with the real game (FSR 4 frame generation 2X, FSR 4.1
upscaling to 4K, "60→30", full screen), three settings in turn, from PushFPS's log:

| Setting | Capture → Present (p95 a second, median) | Present → screen p50 / p95 | Lowest frames a second |
|---|---|---|---|
| Game fps 60, target 120, Lowest latency off | 33.3 ms | 1.22 / 6.17 ms | 29 |
| Game fps 30, target 60, Lowest latency on | 35.3 ms | 0.51 / 0.86 ms | 53 |
| **Game fps 30, target 120, Lowest latency on** | **25.7 ms** | **0.49 / 0.85 ms** | **54** |

- The last is the one kept: the lowest and steadiest, the same as the simulated 30 fps game (24.7 ms), and
  the owner found it better while playing and liked its picture. A target of exactly 60 felt and measured
  worse. FSR still stops at 2X, so 120 gives 60 frames a second.
- **Why the target of 60 cost more (measured afterwards with the generator).** Two causes in PushFPS, both
  fixed in eumarcodev/PushFPS (pull request #6): a cap of 60 over frames that are already 60 held each frame
  to the phase of the session's first present (0 to 16.7 ms, a different amount each session: real frames
  24.9 to 30.6 ms against 24.8 ms with 120), and the per-second figure these numbers come from kept 40 s of
  history, start-up seconds included (it read 33.7 to 42.6 ms while the frames took 25 to 31). After the fix
  both targets take 24.3 to 24.6 ms and the figure agrees. The GTA VI preset now sets this whole setting in
  one click (pull request #7).

| Target (30 fps game, FSR 4 2X) | Real frames, p50 per run, before | After the fix |
|---|---|---|
| 120 | 24.7–24.9 ms | 24.3–24.4 ms |
| 60 | 24.9, 26.0, 27.1, 30.6 ms | 24.4–24.6 ms |

- **The released build (eumarcodev/PushFPS 4.5.9.2) measured again from a clean install:** both targets
  24.3–24.7 ms p50, PresentMon Independent Flip at 60 fps in every run. A target of 120 is unchanged (a cap of
  120 is never reached by 60 frames a second); only its per-second figure now reads true. The GTA VI preset
  sets everything in one click and measures 25.3 ms p50. Its 3 HUD areas, measured on their own in
  alternated pairs, cost about 0.5 ms (+0.4 to +0.5 ms p50 in all 4 pairs, GPU work: still Independent Flip).
- **The PS5 with GTA VI on the released build** (camera turning at one speed, 4 runs each): target 60 25.6–27.1 ms p50,
  target 120 25.5–28.4 ms, p95 about 35 ms for both (a second group of real frames about 10 ms later, in both
  targets). The HUD areas in the game: about 0.5 to 1 ms (p95 +0.5 to +1.0 ms in all 4 pairs).
- **The second group was the game's hitches** (a picture shown 3 refreshes, the next 1): two in a second made PushFPS
  wait about 8 ms longer for that whole second. Fixed in eumarcodev/PushFPS 4.5.9.3 (measured on a local build of the
  same code): with the generator hitching (`lowlat-probe gen --hitch-every 4 --hitch-pair-ms 300`) p95 32.5 → 25.7 ms,
  no change without hitches; on the PS5 the slow frames that are not the hitch frame itself went from hundreds a
  run to 0–1, mean 28.2–32.6 → 27.3–27.4 ms where the game hitched. In 45 minutes of play on the released
  4.5.9.3 the pair phase was above 30 ms in 3 % of seconds with about 24 hitches a minute (9 % on 4.5.9 with 16)
  ([evidence](docs/evidence/pushfps-hitch-pair-phase-2026-11-29.md)).
- FSR 3.1 frame generation was not played (the owner's choice).

**What changed in PushFPS because of these measurements** (eumarcodev/PushFPS, each measured before it went in):

| Release | Change | Measured gain |
|---|---|---|
| 4.5.9.2 | A target of 60 no longer waits for the output cap when frames already come at 60 | Real frames p50 24.9–30.6 → 24.3–24.7 ms with target 60 (target 120 unchanged) |
| 4.5.9.2 | The per-second capture → Present figure looks back 5 s, not 40 s | The figure reads the frames' real delay (33.7–42.6 ms shown for frames of 25–31) |
| 4.5.9.2 | The GTA VI preset sets the kept setting in one click (duplicate removal, "60→30", upscaling, Lowest latency, 3 HUD areas) | Same delay as setting it by hand (25.3 ms p50); the HUD areas cost 0.5 to 1 ms |
| 4.5.9.3 | A game hitch no longer holds the next second of frames about 8 ms late | Generator hitching: p95 32.5 → 25.7 ms; PS5: slow frames that are not the hitch frame itself hundreds a run → 0–1 |

Details: [docs/evidence/pushfps-fg-amd-4k-2026-11-29.md](docs/evidence/pushfps-fg-amd-4k-2026-11-29.md),
[docs/evidence/pushfps-fg-quality-motion-2026-11-29.md](docs/evidence/pushfps-fg-quality-motion-2026-11-29.md),
[docs/evidence/pushfps-ps5-gta6-2026-11-29.md](docs/evidence/pushfps-ps5-gta6-2026-11-29.md),
[docs/evidence/pushfps-target-60-vs-120-2026-11-29.md](docs/evidence/pushfps-target-60-vs-120-2026-11-29.md).

## Build

Requirements: Windows 10/11, Visual Studio 2022 (Desktop C++ workload, includes CMake and Ninja).

From a "Developer PowerShell for VS 2022":

```powershell
cmake --preset release
cmake --build --preset release
ctest --preset release
```

The binaries are `build/release/src/probe/lowlat-probe.exe` and
`build/release/src/viewer/lowlat-view.exe`.

To play through the card with the least delay: `lowlat-view` (full screen on the main monitor, Esc
closes it; `lowlat-view --help` lists the options).

## Roadmap

Full roadmap: [docs/ROADMAP.md](docs/ROADMAP.md). In short: test FW4.5c with a real console (the PS5).
HDMI → photons is 46 ms with FW4.5c and PushFPS, and 25 ms with our own viewer (phone, median),
inside the 20–35 ms goal. After that comes the same work in a PushFPS fork, with a pull
request upstream. More cards from different sellers, an SPI programmer and an end-user app come
only if the project gets traction and the result on the current card is satisfying in daily use.

**PushFPS improvements are developed, tested and released in my fork,
[eumarcodev/PushFPS](https://github.com/eumarcodev/PushFPS).** Use the fork's versions to test
them. Each change is also offered to the original project
([DosukaSOL/PushFPS](https://github.com/DosukaSOL/PushFPS)) as a pull request. When one is merged
there, I say so here.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Card reports (`tools/usb-probe` output plus a latency run)
are very welcome.

## References and credits

What we used to understand the chip:

| Reference | What it gave us |
|---|---|
| [danilobreda/ms2131-1440p-firmware](https://github.com/danilobreda/ms2131-1440p-firmware) by Daniel: [README](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/README.md), [docs/details.md](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/docs/details.md), [tools/ms2131_flash.py](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/tools/ms2131_flash.py) | The main reference: the chip's video path (pre-scaler → double-buffered frame memory → output scaler → USB), register map (output timing `0xF622`/`0xF620`, buffer windows `0xF584`–`0xF596`, DRAM PLL, pixel clock divider `0xF006`), phase signals `0xE160`/`0xF1AC`, firmware image format, HID protocol, and the first firmware genlock on an MS2131 |
| [steve-m/ms213x_flash](https://github.com/steve-m/ms213x_flash) | SPI flash read/write protocol over HID (basis of our `flash_backup.py`) |
| [BertoldVdb/ms-tools](https://github.com/BertoldVdb/ms-tools) | MS21xx architecture (8051 + mask ROM + external flash), factory HID commands, chip ID at `0xF800`, SPI pin setup |
| [steve-m/ms2130_patcher](https://github.com/steve-m/ms2130_patcher) | Example of image register patches (sharpening, scaling) on the MS2130 |
| [Starainrt/ms213x-rename](https://github.com/Starainrt/ms213x-rename) | MS2130 and MS2131 share the firmware format (embedded EDID) |

Tools used in the analysis:

- [REA](https://github.com/morluto/rea) 6.7.0 (`rea-agents`), the reverse-engineering layer of the AI
  agent used in this project: environment checks (`doctor`) and MCP registration (`setup`). Its
  raw-binary loader does not accept 8051 yet, so the disassembly ran on the same Ghidra install
  directly.
- [Ghidra](https://github.com/NationalSecurityAgency/ghidra) 12.1.4, `8051:BE:16:default`, with
  [`tools/fw-probe/ghidra/ExportMs213x.java`](tools/fw-probe/ghidra/ExportMs213x.java).
- Python 3 stdlib + `ctypes` with the Windows HID API ([`tools/fw-probe/`](tools/fw-probe/)).
- [Claude Code](https://claude.com/claude-code), the AI agent that ran the research, analysis and
  documentation with the author.
- [PresentMon](https://github.com/GameTechDev/PresentMon) 2.6.0 (Intel, console build, signed):
  presentation mode, vsync and tearing, and the time from `Present` to the screen, for any app.
- [ai-memory](https://github.com/akitaonrails/ai-memory) 3.4.7 by Fabio Akita: the agent's
  long-term memory. It keeps the project rules, measured numbers, pitfalls and procedures, and hands
  the context over from one session to the next.

## AI models used, and the mistakes they made

This project is built with AI, and we want to be clear about how.

**Models**
- **Claude Opus 5.5** (`claude-opus-5-5`), in [Claude Code](https://claude.com/claude-code): the
  main agent, working with the author. It did the research, the firmware analysis, the code
  (`lowlat-probe`, `tools/fw-probe/`, the firmware patches), the simulator tests, the hardware runs
  and the documentation. Its commits carry the `Co-Authored-By: Claude Opus 5.5` trailer. Helper
  agents on the same model did parts of the static analysis.
- **Claude Fable 5.2** (`claude-fable-5-2`): independent read-only reviews and functional checks of
  firmware images before a flash write. It only got the code, not the main agent's conclusions.

**What stays with the author:** every decision, the approval of every flash write, plugging and
re-plugging the card, the visual check of the picture, and the hardware itself.

**Every number in this README was measured** on the reference card. The raw logs are in
[`docs/evidence/`](docs/evidence/).

**Mistakes the AI made, and how they were caught:**
- **Flash writer (before FW4.1b):** the test mock reset the firmware's page-write counter on every
  report, which the real firmware does not do. The mock hid a bug that could shift every later write.
  It was found while hardening the writer and fixed in `flash_write.py` (PR #2), with the mock
  corrected.
- **FW4.4 unattended tests:** the 59.94 Hz, 720p and 4K runs ran at the wrong settings and were not
  valid, and the AI first blamed a screen lock. The real cause was the Windows foreground lock:
  every run after the first silently fell back to a borderless window at 60 Hz. This was found in
  the attended reruns. The probe was fixed and the tests were repeated
  ([evidence](docs/evidence/fw4-4-genlock-on-2026-11-28.md)).
- **E2 (fast readout):** the static analysis suggested an htotal of 2000. That breaks the
  firmware's own minimum (it would end the line before the active area). This was caught by
  reading the live registers first (E0), and the test used 2120 instead.
- **FW4.5 first build:** it was written to the card with a single-buffer release that was too
  sensitive, so it toggled every few seconds on the hardware. The design passed 52 simulator tests,
  but the simulator did not model the card's occasional late frame. It was found on the first
  hardware run and narrowed down with volatile tests. FW4.5b, more tolerant, still toggled about
  1.7 times a minute: after a late frame the phase really moves, and far phase readings still
  ended the single buffer. FW4.5c no longer lets phase readings end it, and holds
  ([evidence](docs/evidence/fw4-5-single-buffer-2026-11-28.md)).
- **PushFPS baseline (28 November 2026):** the AI measured PushFPS with the settings it found on the
  PC and concluded that frame generation never reaches independent flip. Measured again the same
  evening from a clean install, it does; the composition came from leftover settings. This is why
  engineering principle 2 exists. The baseline keeps its numbers with a correction note
  ([evidence](docs/evidence/pushfps-clean-install-2026-11-28.md)).
- **Two test series at once (29 November 2026):** to restart PushFPS's picture quality series with
  a new scene, the AI stopped the running series with its background-task tool, which ended only
  the outer shell: the loop under it went on. Both series then started PushFPS on the same capture
  card and fought over the same PresentMon session; the owner saw two PushFPS windows and asked for
  a restart. No numbers from that stretch were kept. The runner now closes any bench copy of PushFPS
  left open before each run and stops on a `STOP` file instead of being killed
  ([evidence](docs/evidence/pushfps-fg-quality-motion-2026-11-29.md)).
- **A cause guessed from a log field (29 November 2026):** when the owner felt the PS5 session worse
  after a settings change, the AI compared the logs with the seconds where frame generation was not
  running still in (a p95 of 0.0), which made the difference look larger (27.4 → 35.4 ms instead of
  33.3 → 35.3), and blamed the target of 60 FPS on a `[pacing] requested=` field that is in fact the
  low-latency queue. It corrected both when measuring the next setting
  ([evidence](docs/evidence/pushfps-ps5-gta6-2026-11-29.md)).
- **A per-second figure that was not per second (29 November 2026):** the PS5 comparison of targets 60
  and 120 was read from PushFPS's `callbackToPresentReturnP95Ms`, which the AI took as one p95 a second; it
  was the p95 of the last 40 s. Measuring the cause from per-frame logs showed the figure 8 to 15 ms above the
  frames it describes after a start. Later that night a runner also read a log PushFPS had rotated and mixed
  old runs into four results; they were thrown away and run again with the log cleared before each run
  ([evidence](docs/evidence/pushfps-target-60-vs-120-2026-11-29.md)).
- **A cost estimated from two separate series (29 November 2026):** the AI wrote that the GTA VI preset cost
  about 0.9 ms more than the same settings set by hand, "most likely its HUD areas", comparing 2 preset runs
  with a separate series. The owner asked for the HUD areas to be measured on their own; in alternated pairs
  they cost about 0.5 ms, and the rest was spread between the two series
  ([evidence](docs/evidence/pushfps-target-60-vs-120-2026-11-29.md)).
- **A hitch generator that did not hitch (29 November 2026):** the AI's first `--hitch-every` held a picture and
  moved everything after it (PushFPS saw pairs 17 ms apart, not the console's 50), and its clock changed on the
  repeated refresh, so PushFPS saw a new picture and no hitch. Both were found because the first runs showed
  nothing to fix; the first fix also did nothing, because it compared a pair with its own spacing. Each was
  checked in the log before measuring ([evidence](docs/evidence/pushfps-hitch-pair-phase-2026-11-29.md)).

## Licence

MIT, see [LICENSE](LICENSE). A future OBS plugin folder will be GPL-2.0-or-later because OBS is GPL;
it will carry its own licence file.

## Trademarks

This project is fully independent. It is not affiliated with, endorsed or sponsored by Rockstar Games,
Take-Two Interactive or Sony Interactive Entertainment. Grand Theft Auto, GTA and GTA VI are
trademarks of Take-Two Interactive Software, Inc. (Rockstar Games); PlayStation and PS5 are trademarks
of Sony Interactive Entertainment Inc. The names are used only to describe the game and the console
this project is tested for. No game content is used: the test picture of `lowlat-probe gen --motion`
is drawn by the program itself.
