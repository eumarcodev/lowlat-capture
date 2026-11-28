# FW4.3: genlock tuning over HID (volatile, 2026-11-28)

The card runs FW4.2 ([evidence](fw4-2-write-test-2026-11-28.md)): the genlock routine is hooked into
the main loop and stays off until the host writes its state block. Everything here is volatile
(XDATA `0x5C00–0x5C7F` only, written by `tools/fw-probe/genlock_ctl.py`); a re-plug turns it off.
HID was used only between loopback runs. Plan: [../fw4-plan.md](../fw4-plan.md).

## Main-loop pass rate (measure mode)

`genlock_ctl.py measure` (enabled, dead band `0xFFFF`: logs phase readings and holds the Timer 1 trim
off, never steers), then a 60 s loopback:

- input period `INPER` = **133 passes** (about 8000 passes/s, **0.125 ms per pass**);
- phase readings 79–88 plus 213–220, 344–353, 486 (= 87 + 133·k): `0xE160` bit 0 sometimes does not
  toggle and an input edge is missed (the sparse-toggle issue danilobreda describes). Readings that
  carry a missed edge must be dropped: `maxgap` (passes without an input edge) must be below
  phase + 133, and above the output period so a slightly late output frame does not switch control
  off. `maxgap 140` does both for targets ≥ ~8.
- latency 44.77 ms, 3.0 slips/min, restarts 0.

## Target sweep

`init --dead 4 --half 66 --period 133 --maxgap 200 --step 2 --strobe 0 --enable`, 30 s warm-up then
45 s measured per target (`results/*-run-fw43-t<T>`):

| Target | Locked phase | Mean | p95 | Slips/min |
|---|---|---|---|---|
| 0 | ~128 (wrap edge) | 36.04 | 48.12 | 4.0 |
| 17 | ~13 | **35.76** | **36.89** | **0.0** |
| 34 | ~37 | 38.12 | 39.89 | 0.0 |
| 51 | ~54 | 40.14 | 41.74 | 0.0 |
| 68 | ~11 (no lock, see below) | 42.17 | 43.92 | 4.0 |
| 85 | ~80–88 | 44.47 | 48.47 | 8.0 |
| 102 | ~97–105 | 44.87 | 48.10 | 2.7 |
| 119 | ~138 | 47.13 | 48.96 | 9.3 |

- The routine locks onto the requested phase within a few passes and steers in the right direction.
  Latency rises ~2.2 ms per 17 passes (0.13 ms/pass), as expected.
- Phases from ~70 up slip (the output read crosses the input write). Usable band: ~10–50 passes.
- Target 68 did not lock: with `maxgap 200` the missed-edge readings (phase + 133) were accepted and
  steered the wrong way. Fixed with `maxgap 140` below.
- Strobe mode 0 (no strobe from the routine) is enough. No restarts in any run.

## Gate runs (3 min, target 17, `maxgap 140`)

| Step | Mean | p50 | p95 | p99 | Max | Slips/min | Restarts | Run |
|---|---|---|---|---|---|---|---|---|
| 2 | 36.55 | 35.62 | 46.87 | 49.10 | 56.33 | 1.3 | 0 | `2026-11-28_03-19-37-run-fw43-gate-t17` |
| **3** | **35.98** | **35.82** | **37.67** | 41.40 | 43.17 | **0.0** | **0** | `2026-11-28_03-23-47-run-fw43-gate-t17-s3` |

- Step 2: locked at 35–36 ms for most of the run, but one event at 126 s (a frame delayed to 56 ms)
  left the output one frame late (47–49 ms) for 13 s until the phase wrapped and the lock came back.
  Step 2 moves the phase only ~1 ms/s, so recovery was slow. Whether the first delay came from the PC
  or the card is not known.
- Step 3: 0 repeated, 0 skipped, 0 torn frames in 3 minutes. The first 10 s (just after the warm-up)
  averaged 38.75 ms; from 10 s on every 10 s window averaged 35.3–37.1 ms.

**FW4.3 gate passed with step 3**: mean 35.98 ms ≤ 37.5, 0 slips/min ≤ 1, restarts unchanged (0).

Against stock on the same card and night (mean 41.60, p95 49.34, 6.3 slips/min): mean −5.6 ms
(−13.5 %), p95 −11.7 ms (−24 %), slips 6.3 → 0 per minute. One gate run per setting only.

## Chosen parameters for FW4.4

`target 17, dead 4, half 66, period 133, maxgap 140, step 3, strobe 0` (passes; YUY2 1080p60 at a
60.000 Hz source). Open before baking them in: repeatability (FW4.4's three runs), a 59.94 Hz source
(the PS5) where the input period differs, and whether a fixed `period` is right for it.
