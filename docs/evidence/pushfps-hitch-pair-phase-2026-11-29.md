# PushFPS: a game hitch held the next second of frames about 10 ms late

Date: 29 November 2026, afternoon (UTC-3). Found in the PS5 runs of the released 4.5.9.2
([pushfps-target-60-vs-120-2026-11-29.md](pushfps-target-60-vs-120-2026-11-29.md)), fixed in eumarcodev/PushFPS
branch `fix/hitch-pair-phase`, released as 4.5.9.3.

## What was seen

On the PS5 with GTA VI (30 fps, the camera turning at one speed), the real frames fell into two groups, 24–28 ms
and 34–36 ms from arrival to the end of Present, with both targets. How many fell in the slow group changed from
run to run (19 to about 290 of 900), so the game's p95 was about 35 ms where the generator's was 25.

## The cause (read from the logs of the 16 PS5 runs)

- The slow frames come in blocks of about 30 real frames (one second). They do not arrive late (the time since the
  frame before is 33 ms) and the GPU is not slower; the whole extra time is the wait before Present.
- Every block starts at a **game hitch**: a kept frame 50 ms after the one before instead of 33, because the game
  showed one picture for 3 refreshes and the next for 1 (it missed a refresh and caught up). When another hitch
  came in the second before, a block followed 218 of 236 times; a hitch alone, 39 of 375 times.
- PushFPS learns how long to wait before showing a pair of real frames (`LivePairLatency` in its engine): the 95th
  percentile of what the pairs of the last second needed. In the hitch pair the two real frames are 50 ms apart,
  so the generated frame between them is shown 25 ms before the second one instead of 16.7, and that pair reads
  8.3 ms more. With about 30 pairs a second, two such readings are the 95th percentile: every pair of that second
  waited about 8 ms more (the log's `phaseMs` went from 25.5 to 34). Only one pair needed it.
- A second thing was found while fixing it: the interval PushFPS compares a pair with is the pair's own spacing,
  so a hitch pair reads its own 50 ms as the content interval and looks normal.

## The fix (eumarcodev/PushFPS)

What a pair needs only because of its own spacing is left out of the readings and of the phase that is kept, and
given to that pair alone; the steady content interval (33 ms) is kept apart from the pair's own and changes only
when 8 pairs in a row agree on a new one. Spacings above 2 intervals (a stall, not a hitch) are left as before.
`VEYRA_TEST_PAIR_PHASE_SHARED_SPACING=1` restores the old rule in the same build, which is how both were measured.

## Hitches on demand: `lowlat-probe gen --hitch-every S --hitch-pair-ms MS`

To measure without the console, the generator can now hitch: every S seconds one picture is shown a refresh longer
and the next a refresh shorter, with a second hitch MS ms later. Two things had to be right before it reproduced
the console (each was found because the first runs did not):

- the pattern is 3-1 (the game catches up), not a picture held while everything after it moves one refresh later;
  in the second form PushFPS saw pairs 17 ms apart instead of 50;
- "60→30" keeps every second sample, so it sees a 3-1 hitch on one half of the samples only: odd bursts are late
  (3-1) and even ones early (1-3), so half the bursts show on either half;
- the generator's clock changed on the repeated refresh, so the repeat was a new picture to PushFPS; the clock now
  shows the time the picture was first shown on all of its refreshes.

Unit test `hitch_test`.

## Measured

Local MSVC build of the branch (`4.5.9.2-fix.hitch`), one exe, the old rule by the variable, alternated, a fresh
data folder each run: FSR 4 2X, FSR upscaling to 4K, "60→30", Lowest latency, target 60, RX 9070 XT, Samsung
QN90F 165 Hz. Real frames, arrival → Present end, first 12 s left out; PresentMon 30 s a run.

Generator, 30 fps content in 60 Hz, `--motion 960 --hitch-every 4 --hitch-pair-ms 300`, 4 pairs:

| Rule | p50 | p95 | Generated frames p95 | Two hitches in a second → slow second |
|---|---|---|---|---|
| Old | 24.9, 24.9, 24.9, 24.9 ms | 32.5, 32.6, 32.6, 32.4 ms | 15.8–15.9 ms | 49 of 55 |
| **New** | **24.6, 24.8, 24.6, 24.6 ms** | **25.6, 25.9, 25.6, 25.6 ms** | **8.9–9.1 ms** | **7 of 59** |

Generator without hitches, 3 pairs: old 24.3 / 24.9 / 24.8 ms p50 and 24.8 / 25.9 / 25.2 ms p95, new 24.3 / 24.7 /
24.7 ms and 24.9 / 25.3 / 25.3 ms: the same.

PS5 with GTA VI, the owner holding the camera turning, 4 pairs:

| Pair | Hitches (old / new) | Mean, old → new | Slow frames that are not the hitch frame itself, old → new | p95, old → new |
|---|---|---|---|---|
| 1 | 40 / 74 | 28.2 → 27.4 ms | 217 → 0 | 34.9 → 35.2 ms |
| 2 | 79 / 68 | 32.6 → 27.3 ms | 534 → 1 | 35.5 → 35.0 ms |
| 3 | 45 / 0 | 29.6 → 25.1 ms | 325 → 0 | 34.9 → 25.5 ms |
| 4 | 0 / 2 | 25.1 → 25.5 ms | 0 → 0 | 25.7 → 26.3 ms |

PresentMon: Independent Flip in all 22 runs (57.5–60 fps on the PS5, fewer where the game hitched).

- With the new rule no frame but the hitch frame itself waits longer. Where the game hitched the mean is 27.3–27.4
  ms against 28.2–32.6 with the old rule.
- The p95 did not fall on the PS5 when the game hitched a lot: the hitch frames themselves (about 8 % of the frames
  in those runs) still wait the 8.3 ms they need, and 8 % is above the 5 % a p95 leaves out. The mean and the count
  of slow frames are what shows the change there.
- Pair 3 is not a clean comparison: the game hitched 45 times in the old run and never in the new one. Pair 4
  hitched in neither; there both rules give the same.
- In the two PS5 runs of the new rule with many hitches the fast group sat at 26–28 ms instead of 24–26. Why was not
  measured; it is not seen with the generator.

## The released 4.5.9.3 in 45 minutes of play

The owner played GTA VI on the PS5 for about 45 minutes on the installed 4.5.9.3 (16:46–17:31 UTC) with the
setting kept (FSR 4 2X, "60→30", Lowest latency) and said he liked the result. Read from PushFPS's own log
afterwards; this is free play, not an alternated measurement, so the game, the scene and how often it hitched differ
from session to session:

| Session (installed build, "60→30" on) | Minutes | Hitches PushFPS saw | Pair phase above 30 ms | Pair phase p90 | Generated frames dropped late / no room, a minute |
|---|---|---|---|---|---|
| 4.5.9, the night before | 20 | 318 (about 16 a minute) | 9 % of seconds | 27.5 ms | 1.6 / 0.75 |
| 4.5.9.2, 15:36 | 2 | (in a 7-minute session of 306) | 23–55 % of seconds | 34.5 ms | — |
| **4.5.9.3** | **45** | **1098 (about 24 a minute)** | **3 % of seconds** | **25.6 ms** | **1.3 / 0.6** |

- Pair phase is the `phaseMs` of the log's `live-anchor` line, once a second: the delay the learned phase gave a
  pair, the number the fix acts on. It is the one figure read the same way in all three versions (the per-second
  capture → Present p95 held 40 s of history before 4.5.9.2).
- In the 4.5.9.3 session the per-second capture → Present p95 (5 s window) had a median of 25.1 ms, a p90 of
  26.9 ms, and 7 % of seconds above 30 ms. PushFPS logged no error.
- With more hitches a minute than either earlier session, the phase stayed near its usual value: what the
  alternated runs above showed, seen once more in play.

The setting played, read from that session's log and PushFPS's preferences:

| | |
|---|---|
| Console and game | Base PS5 ("fat", with disc drive), GTA VI at 30 fps |
| Capture | Reference card on FW4.5c, 1920×1080 at 59.94 frames a second, YUY2 |
| Frame generation | FSR 4 (AMD provider 4.0.2), 2X |
| Upscaling | FSR 4.1.2, 1920×1080 → 3840×2160 |
| Duplicate removal | "60→30" |
| Target | 120 FPS (the console profile's) |
| Pacing | Smooth frame pacing (waits for the display's refresh, variable refresh requested), Lowest latency (low queue: 1 frame waiting), full screen |
| Off | AI picture enhancement, HUD areas, Crosshair Hold |
| PC and screen | AMD Radeon RX 9070 XT; Samsung QN90F, 3840×2160 at 165 Hz, variable refresh on |

Frames a second over the 45 minutes (one reading a second, 2 682 seconds):

| | Median | Lowest 5 % | Lowest 1 % |
|---|---|---|---|
| Samples from the capture card | 59.94 | — | — |
| New pictures from the game (frame generation's real frames) | 30 | 29 | — |
| Frames shown (DXGI Present calls) | 60 | 59 | 46 |
| Present → screen (DXGI frame statistics) | 0.47 ms (p50) | 0.84 ms (p95) | — |

The target of 120 shows 60: FSR stops at 2X, and 30 × 2 is 60.

## Not done

- The fix was measured on a local build of the branch; it was released the same day as eumarcodev/PushFPS 4.5.9.3
  (signature checked, installed on the measuring PC). The released build was read in play (above), not measured
  again in alternated runs.
- How the hitch frame looks on screen with the extra wait (one frame 8 ms later) against the old rule (a second of
  frames 8 ms later) was not judged by eye.
