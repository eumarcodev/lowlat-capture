# PushFPS: why a target of 60 FPS cost more than 120 with FSR 2X and a 30 fps game

Date: 29 November 2026, night (UTC-3), measured while the owner slept (he allowed overnight series on bench
copies). Step 2 of the PushFPS plan after the PS5 session, changed in eumarcodev/PushFPS.

## The question

On the PS5 with GTA VI ([pushfps-ps5-gta6-2026-11-29.md](pushfps-ps5-gta6-2026-11-29.md)) game fps 30 with
a target of 60 read 35.3 ms capture → Present and felt worse; the same with a target of 120 read 25.7 ms.
FSR stops at 2X, so both show 60 frames a second.

## Setup

- Reference card on FW4.5c (read back that night: genlock on, target 30, single buffer, 0 restarts), fed by
  `lowlat-probe gen --output 1 --windowed --content-fps 30 --motion 960` (a 30 fps moving picture in a 60 Hz
  signal), 1080p60 YUY2.
- AMD Radeon RX 9070 XT, Samsung QN90F 4K 165 Hz (VRR on, Windows' dynamic refresh rate off).
- PushFPS: a bench copy of the installed eumarcodev/PushFPS build `4.5.9-fork.351532f8`, the QML harness only
  added (principle 2: a fresh `--data-dir` each run = install defaults). Changed per run, through PushFPS's
  own functions: FSR 4 frame generation 2X, FSR upscaling to 4K, "60→30", the quick setup's target
  (`applyTarget("60")` or `"120"`), then the quick setup's Lowest latency (full screen, short queue).
- Runs alternate 60 / 120, PresentMon 25 s each, PushFPS's per-frame log on
  (`VEYRA_VERBOSE_FRAME_LOGS=1`, `capture-present-sample`: Present end minus the frame's arrival), the first
  12 s of each run left out.

## Finding 1: the figure the PS5 comparison used holds 40 s of history

`callbackToPresentReturnP95Ms` in the `capture-timing` line is printed every second but was the p95 of the
last 1200 pairs (about 40 s at 30 pairs a second), with no time limit. For the first seconds after a start
or a settings change a pair still waits the legacy delay (about 40 ms at 30 fps) before the learned phase
brings it to about 25 ms; those seconds stayed in the "per-second" p95 for 40 s.

| Runs (8, both targets) | Per-second line (median) | Real frames after 12 s, p95 (per-frame log) |
|---|---|---|
| Before the fix | 33.7–42.6 ms | 25.3–31.1 ms |

Two sessions with identical settings differed by up to 10 ms on the line alone.

## Finding 2: a cap equal to the output rate held every frame to a fixed phase

With a target of 60 the quick setup sets a fixed output cap of 60 FPS. The cap runs on an absolute grid
whose phase is the session's first present. 30 fps × 2X is already 60, so the cap limits nothing, but each
frame still waited for the grid's next slot: between 0 and 16.7 ms past its media time, a different amount
each session, and a frame was sometimes dropped as over the cap. With a target of 120 the cap is never
reached and frames keep their media time.

Real frames, arrival → Present end, after the first 12 s (4 runs each, before the fix):

| Target | p50 per run | p95 per run | Dropped by the cap (25 s) |
|---|---|---|---|
| 120 | 24.7, 24.8, 24.8, 24.9 ms | 25.5–25.8 ms | 0 |
| 60 | 24.9, 26.0, 27.1, 30.6 ms | 26.1–31.1 ms | 0–1 |

So the cost of a target of 60 is real but varies from session to session (up to +5.8 ms here; up to one
interval, 16.7 ms, in principle), and on the PS5 it came on top of Finding 1.

## The fix (eumarcodev/PushFPS)

Two commits on eumarcodev/PushFPS pull request #6 (branch `fix/target-60-latency`):

1. The live capture timings look back 5 s (`engine/PushLiveTiming.h`): the per-second line is the recent
   seconds again.
2. A cap the frames never pass is no cap (`engine/PushCapBinds.h`): 30 fps × 2X under a 60 cap keeps its
   media time, the path a target of 120 takes. A cap the frames pass still paces and drops them.

Same setup, a local MSVC build of that branch (`4.5.9-fix.target60`) in a second bench copy, 4 runs each:

| Target | p50 per run | p95 per run | Dropped by the cap (25 s) | Per-second line |
|---|---|---|---|---|
| 120, before | 24.7–24.9 ms | 25.5–25.8 ms | 0 | 33.7–37.9 ms |
| 60, before | 24.9, 26.0, 27.1, 30.6 ms | 26.1–31.1 ms | 0–1 | 33.7–42.6 ms |
| 120, after | 24.3–24.4 ms | 24.6–25.2 ms | 0 | 24.6–24.9 ms |
| **60, after** | **24.4–24.6 ms** | **25.0–25.4 ms** | 0–1 | **24.9–25.2 ms** |

A target of 60 now costs what 120 costs (within 0.2 ms), and the per-second line agrees with the per-frame
log. Unit tests `veyra_push_live_timing_tests` and `veyra_push_cap_binds_tests` (MSVC, 0 failures).

## The GTA VI preset in one click (step 3)

Applied from a clean install with the preset dialog's own `apply()`, the GTA VI preset gave FSR 4 at 2X with a
60 FPS target but **left duplicate removal off** (`contentRate` 0: frames generated between repeated pictures
of a 30 fps game), and no upscaling, no "60→30", no Lowest latency. Changed in pull request #7 (stacked on
#6): a preset that turns frame generation on removes duplicates first; three optional preset fields
(`halfRate`, `upscale`, `lowestLatency`, kept in share codes) that GTA VI now has. Applied again on the fixed
build: FSR 4 2X, FSR upscaling to 4K, "60→30", low queue, full screen, 3 HUD areas, capture → Present p95
25.1 ms: the setting the owner kept after playing, in one click (its target reads 60, which costs the same as
120 after #6).

## The released build 4.5.9.2

Both pull requests were merged and released as eumarcodev/PushFPS 4.5.9.2 (signature checked, installed on the
measuring PC with its installer). The same series ran again on a bench copy of that installed release, the QML
harness only added (its `Main.qml` is otherwise the release's, compared line by line), a fresh `--data-dir`
each run, targets alternated, 4 runs each. Two instruments: PushFPS's per-frame log (real frames, arrival →
Present end, first 12 s left out) and PresentMon (25 s a run).

| Target | p50 per run | p95 per run | Dropped by the cap (25 s) | Per-second line | PresentMon |
|---|---|---|---|---|---|
| 120 | 24.4, 24.7, 24.3, 24.6 ms | 24.8–25.8 ms | 0 | 24.7–25.6 ms | Independent Flip, 60.0 fps |
| 60 | 24.4, 24.3, 24.3, 24.7 ms | 24.8–25.3 ms | 0–2 | 24.8–25.1 ms | Independent Flip, 60.0 fps |

The released build gives what the local build of the branch gave: a target of 60 costs what 120 costs (the
p50 ranges are the same, 24.3–24.7 ms), and the per-second line agrees with the per-frame log. The two
instruments agree (every run Independent Flip at 60 frames a second).

What this means for a target of 120: nothing changed. A cap of 120 was never reached by 60 frames a second,
before or after the fix, so that path is the same code; its runs here (24.3–24.7 ms) and before the fix
(24.7–24.9 ms) differ by less than run-to-run spread, which is not counted as a gain. The only change a user of
120 sees is that the per-second line now reads the frames' real delay. A method that goes past 2X (so 120
frames a second are really shown) was not measured.

The GTA VI preset on the released build, from a clean install, the dialog's own `apply()`, 2 runs: FSR 4
2X, FSR upscaling to 4K, "60→30" (`contentRate` 5), target 60, low queue, full screen, 3 HUD areas, all in one
click. Real frames p50 25.3 / 25.3 ms, p95 26.0 / 25.7 ms, Independent Flip at 60 fps.

### What the HUD areas cost, measured on their own

The preset's one setting that the hand-set series did not have is its 3 HUD areas (HUD protection). They were
measured on their own the same morning: the hand-set settings above (target 60, FSR 4 2X, FSR upscaling to 4K,
"60→30", Lowest latency) without and with the GTA VI preset's 3 areas (set through the same
`pushSetExclusionRegions` the dialog uses; the log reads `exclusion=true/3`), alternated in pairs, 4 pairs, a
fresh data folder each run, the same released build.

| Pair | Without the areas, p50 / p95 | With the 3 areas, p50 / p95 | Difference, p50 |
|---|---|---|---|
| 1 | 24.3 / 24.7 ms | 24.8 / 25.3 ms | +0.5 ms |
| 2 | 24.6 / 25.4 ms | 25.1 / 25.6 ms | +0.5 ms |
| 3 | 24.6 / 25.1 ms | 25.1 / 25.8 ms | +0.5 ms |
| 4 | 24.7 / 25.2 ms | 25.1 / 25.7 ms | +0.4 ms |

The 3 HUD areas cost about 0.5 ms (p50 and p95), in every pair. The generated frames took 0.5 ms longer too
(p50 7.6–8.0 against 8.1–8.4 ms), and PresentMon shows Independent Flip at 60 fps in all 8 runs, so the cost is
GPU work, not a change in how frames reach the screen. The preset's own runs (25.3 ms) sit 0.2 ms above the
hand-set runs with the areas (24.8–25.1 ms), which is within run-to-run spread.

## The PS5 with GTA VI on the released build

The same morning the PS5 replaced the generator on the card input (GTA VI at 30 fps, 1080p60 YUY2). To give every
run the same motion, the owner held the right stick over so the camera turned at one speed in one direction,
standing still. The bench copy of the installed 4.5.9.2 set the hand-set settings above (FSR 4 2X, FSR upscaling
to 4K, "60→30", Lowest latency) from a fresh data folder each run; runs alternated, 4 of each. Same two
instruments as above.

| Target | p50 per run | p95 per run | Per-second line | PresentMon |
|---|---|---|---|---|
| 60 | 25.7, 25.6, 27.1, 26.7 ms | 34.5–35.4 ms | 34.5–35.4 ms | Independent Flip, 58.9–59.4 fps |
| 120 | 25.5, 27.6, 27.5, 28.4 ms | 28.0, 35.5, 35.3, 35.4 ms | 26.3–35.4 ms | Independent Flip, 58.9–59.4 fps |

In the real game a target of 60 costs what 120 costs: the p50 ranges overlap (60 is not higher), and so do the
p95. The per-second line agrees with the per-frame log in every run.

**Not seen with the generator: two groups of real frames, in both targets.** Most real frames take 24–28 ms;
a second group takes 34–36 ms, about one 10 ms step later. How many fall in the second group changes from run to
run (19 of about 900 in one run, 212 to 287 in others), which is why the game's p95 is about 35 ms and the
generator's 25 ms. It is the same for both targets, so it is not the cap. Its cause was not measured: the game
missing a frame and "60→30" then taking a later sample is a guess, not a finding.

The HUD areas in the game, 4 alternated pairs (target 60, the same settings, without and with the GTA VI preset's
3 areas, `exclusion=true/3` in every run with them):

| Pair | Without the areas, p50 / p95 | With the 3 areas, p50 / p95 | Difference, p50 / p95 |
|---|---|---|---|
| 1 | 27.8 / 35.0 ms | 29.3 / 35.5 ms | +1.5 / +0.5 ms |
| 2 | 27.5 / 35.0 ms | 28.2 / 36.0 ms | +0.7 / +1.0 ms |
| 3 | 28.3 / 35.5 ms | 28.2 / 36.1 ms | −0.1 / +0.6 ms |
| 4 | 27.1 / 35.2 ms | 28.5 / 35.8 ms | +1.4 / +0.6 ms |

In the game the areas cost about 0.5 to 1 ms (p95 +0.5 to +1.0 ms in every pair, p50 −0.1 to +1.5 ms), a little
more than with the generator's picture (0.5 ms) and with more spread, because the game's own frames vary. The
PushFPS log's GPU time for a frame (`gpuReady`) is 8.81 ms on average with the areas and 8.15 ms without.
PresentMon shows Independent Flip at about 59 fps in all 8 runs.

Not comparable with the night before: that PS5 session read a per-second p95 that held 40 s of history, while
playing normally; these runs read every frame while the camera turns.

## Mistakes made while measuring

- The PS5 numbers were read as one p95 a second; the figure was the last 40 s (Finding 1).
- A first series with the per-frame log on filled PushFPS's log past 16 MB; the runner then read the rotated
  log and mixed earlier runs into the four target-120 results (n ≈ 7000 frames where a run has ≈ 770). Those
  results were thrown away; the runner now deletes the bench copy's log before each run and the series was run
  again.
- The preset's extra cost was first written as "about 0.9 ms, most likely its HUD areas", from 2 preset runs
  set against a separate hand-set series. Measured on their own in alternated pairs, the HUD areas cost about
  0.5 ms; the rest was run-to-run spread between the two series.
- The first commit of this evidence went out without its DCO sign-off, which every commit here carries; it was
  signed when the released build's section was added.

## Not done

- Whether the GTA VI preset's HUD areas are worth their cost is for the eye: nothing here measures how the HUD
  looks with and without them, and the areas' edges are estimates from footage made before the game came out.
- The cause of the second group of real frames in the game (34–36 ms) was found and fixed afterwards:
  [pushfps-hitch-pair-phase-2026-11-29.md](pushfps-hitch-pair-phase-2026-11-29.md).
- The phone test (the owner dropped it).
- The FW4.2 / FW4.4 checks on the PS5 were closed as not needed (the owner, 29 November 2026): they were
  evidence only, and the card is on FW4.5c, the latest, with no firmware change.
