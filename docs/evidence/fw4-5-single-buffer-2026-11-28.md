# FW4.5: single buffer in the image (2026-11-28)

The single buffer of [fr-sb-tests](fr-sb-tests-2026-11-28.md) is baked into the image, with the
genlock at target 30. This file also records what went wrong with the first build.

## Volatile checks before the image

These checks used SB = W1 over W0, with target 30 and FW4.4 code. They were set over HID on the
reference card in a loopback, with exclusive fullscreen.

| Run | Mean | p95 | Slips/min |
|---|---|---|---|
| 59.94 Hz, 3 min | 21.73 | 27.82 | 1.0 |
| MJPEG, 1 min | 20.50 | 20.87 | 0 |
| 4K input, 1 min | 21.54 | 31.51 | 1.0 |
| 720p input, 1 min, genlock inactive | 30.93 | 33.30 | 3.0 |
| **60 Hz soak, 20 min** | **21.28** | **25.39** | **0.7** |

Mean and p95 are in ms. The 20-minute soak had 71,992 frames and 0 restarts.

With a 720p input the genlock does not run and the phase is free, so the image only uses the
single buffer while the genlock is locked.

## First build (FW4.5, SHA `ab13d6b7…`): written, then found too sensitive

The rules of the first build:
- switch the single buffer on after 120 readings within 16 passes (2 ms) of the target;
- give it back as soon as one reading was farther than that;
- give it back as soon as the genlock was out of control for a single pass. That happens when the
  mode check fails, or when no output edge arrives within MAXGAP = 140 passes (the period is 133).

An independent review (Claude Fable 5.2) asked for the first rule. 52 simulator tests passed. The
image was written and verified, and it booted with the auto-init correct.

**On the hardware the single buffer kept toggling.** In the first minute it switched on 4 times.
Each single-buffer stretch (~20.7 ms) lasted a few seconds and ended with one late frame
(> 45 ms). The card then stayed in double buffer at ~38 ms, worse than FW4.4, because target 30 also
applies in double buffer. Over HID (volatile, no new write), the cause was narrowed down step by
step:

| Parameters (volatile) | Result in 3 min |
|---|---|
| locktol 26 | Worse: 13 switch-ons |
| locktol 65535 (far readings can no longer end it) | Still 11 switch-ons, so the out-of-control path ends it |
| maxgap 300 | Worse: readings after missed input edges are accepted, so the lock is never reached |
| **maxgap 280 + locktol 65535** | **Mean 22.44 ms, p50 21.15**: the single buffer stays on nearly all the time |

The likely cause has two parts:
- in single-buffer mode the card now and then delays or repeats an output frame, so for one pass
  the routine sees "no output edge" and leaves control;
- stray outlier phase readings occur.

FW4.4 ignored both, and they did no harm in the volatile E3 tests, where nothing gave the single
buffer back.

Watching the state over HID during a capture did not work. Even 7 reads per second slowed the
card's output enough to unlock the genlock: the phase went all the way round in ~3 s. Only runs
without any HID traffic count.

## FW4.5b (SHA `baebeb63…`): tolerant to transients

FW4.5b changes two rules:
- **Out of control:** the single buffer is given back, and the lock count restarts, only after
  1024 passes in a row out of control (~128 ms, `RELGAP`). A stream stop or a mode change still gives
  it back. A single late frame does not.
- **Far reading:** one far reading takes 8 off the lock count instead of zeroing it. The single
  buffer goes back when the count reaches 0. A real loss of lock still ends it within ~0.5 s.

While writing the out-of-control counter, the simulator caught a bug: the counter was reset on every
active pass, so a stream stop would never have released the single buffer. The fix resets it only
on a real output edge.

54 simulator tests passed, including transients, stray readings and stream stop. Mutation checks
confirmed that the tests catch the cases above. After an independent review by Claude Fable 5.2,
FW4.5b was written and verified.

**On the hardware FW4.5b still toggled, less often: about 1.7 switch-ons per minute.** After one of
the card's late frames the output phase really moves. The readings then stay far for a few seconds,
the penalty takes the lock count to 0, and each release costs 5–11 s of double buffer.

## FW4.5c (SHA `3d062b8a…`): phase readings no longer end the single buffer

FW4.5c uses the control logic of FW4.5b and changes two defaults. The auto-init is 1 byte shorter,
so 6 `LJMP exit` instructions point 1 byte lower; Claude Fable 5.2 checked each of them.
- **LOCKTOL 0xFFFF:** no reading is far. A phase slip now shows as a few seconds of the previous
  frame and never as a broken one. Only 1024 passes out of control, SBMODE 0 or a broken magic
  give W1 back.
- **Step 5** instead of 3: it re-locks after a slip faster.

Before the write, the same parameters ran volatile on FW4.5b:

| Run (volatile on FW4.5b) | Mean | p50 | p95 | Slips/min | In-run releases |
|---|---|---|---|---|---|
| step 3, 3 min | 22.13 | — | 28.45 | — | — |
| step 5, 3 min | 21.88 | — | 26.13 | — | 1 switch-on in 3 min |
| step 5, 20 min soak | 21.59 | 20.84 | 25.66 | 1.1 | 0 |

On the reference card with FW4.5c in flash, loopback in exclusive fullscreen, with no HID traffic
during the runs:

| Run | Mean | p50 | p95 | p99 | Slips/min | Torn |
|---|---|---|---|---|---|---|
| 60 Hz, 3 min | 21.48 | 20.84 | 23.28 | 37.52 | 1.0 | 2 |
| 59.94 Hz, 3 min | 21.72 | 20.84 | 30.60 | 37.27 | 1.3 | 2 |
| 720p input, 1 min (genlock does not run, double buffer) | 40.33 | 39.85 | 47.58 | 48.12 | 0 | 0 |
| 60 Hz right after the 720p run, 1 min | 21.51 | 20.82 | 22.90 | 38.22 | 3.0 | 0 |
| MJPEG, 1 min | 21.34 | 20.84 | 23.43 | 36.75 | 3.0 | 0 |
| **60 Hz soak, 20 min** | **21.08** | **20.83** | **22.20** | **30.86** | **0.8** | **5** |

Times are in ms. The soak had 71,998 frames, with a single outlier of 87.85 ms. After the battery,
the status showed 0 restarts and `sb_on_count` 6, one switch-on per stream start, so the single
buffer was never given back during a run. The torn-frame rate matches FW4.4 and FW4.5b. Against
stock, the soak is −49 % on the mean, −55 % on p95 and −87 % on slips.

A first try of this battery lost the generator output: Windows dropped DISPLAY2 near the end of
the first run (`Present failed 0x887A0001`, then "output 1 not found"). The card stayed up. The
battery was rerun with nothing changed, and the numbers above come from that rerun.

### Risks accepted with FW4.5c

Both come from Claude Fable 5.2's review, and the owner accepted them before the write.
1. **Early switch-on.** Since every reading counts, the single buffer turns on ~2 s after the
   stream starts (SBLOCK readings), even before the phase reaches the target. For ~1–1.6 s, once
   per stream start or mode change, old frames can come out.
2. **Off-nominal source rates.** Step 5 holds 59.87–60.13 Hz, while the mode check accepts
   58.88–61.43 Hz. A source in between, such as a ~59.7 Hz retro console, keeps the single buffer on
   with a rotating phase, so the reader crosses the writer once per turn, which may tear. The
   simulator does not model the picture, so this is not proven either way. 60 Hz PCs and the
   59.94 Hz PS5 are inside the range. Workaround: `genlock_ctl.py sbmode 0` (volatile). A possible
   later fix is to give W1 back when the steering stays saturated.
