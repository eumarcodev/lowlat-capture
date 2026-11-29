# PushFPS 4.5.9 from a clean install: frame generation does reach independent flip

Date: 28 November 2026, evening (UTC-3). Same PC, card, port and generator as
[pushfps-baseline-2026-11-28.md](pushfps-baseline-2026-11-28.md). PushFPS code unchanged.

This run follows engineering principle 2 (every test starts from a clean install). It **corrects** the
baseline's main finding about frame generation: with the settings at their installed defaults and only
the settings under test changed, frame generation with upscaling reaches independent flip in full
screen. The baseline measured it composed all the time; that came from settings left over on the PC,
not from the frame generation path.

## Setup

- PushFPS 4.5.9 uninstalled, then installed again with the official installer (`-ExperimentalExtras No`,
  the installer's default answer). AMD Radeon RX 9070 XT, screen 3840×2160 at 165 Hz.
- Each case ran from a copy of that install with its own new, empty `--data-dir`, so every case started
  from the installed defaults. The installed copy itself was left as the installer made it.
- The settings under test were set by a small QML block added to the copy's `Main.qml` only. Once a
  source plays it calls the same bridge setters the app's own interface calls (`fgBackendName`,
  `fgMultiplier`, `fgEnabled`, `videoSrQuality`/`srTargetIndex`/`srEnabled` as "Upscale to my screen"
  does, `displaySync`, `variableRefresh`, `outputRateMode`) and logs the values before and after. The
  defaults it logged: FSR 4 frame generation chosen but off, upscaling FSR to 4K chosen but off, smooth
  pacing (vsync, VRR requested, cap at the display rate).
- Source: `lowlat-probe gen --output 1 --windowed` (60 fps) into the card; PushFPS opened on the card from
  the command line, full screen.
- PresentMon 2.6.0, 20 s per case, started 4 s after PushFPS logged that the full-screen controls were
  hidden. `Present` → screen is PresentMon's `MsUntilDisplayed`, over the last three quarters of each run.

## Results

Tearing cases: display sync "allow tearing", VRR off, no output cap (as the baseline's tearing rows).

| Case | Settings changed from the defaults | Presents | Mode | `Present` → screen p50 | p95 |
|---|---|---|---|---|---|
| D0 control | tearing | 1196 | Independent Flip 100 % | 0.77 ms | 0.89 |
| A | tearing, FG FSR 4 2×, upscaling | 2387 | Independent Flip 86 %, composed 14 % | 0.39 ms | 3.54 |
| B | tearing, FG FSR 4 2× | 2382 | Independent Flip 86 %, composed 14 % | 0.53 ms | 0.97 |
| C | tearing, upscaling | 1196 | Independent Flip 100 % | 3.14 ms | 3.30 |
| A, no window region | as A, plus `--video-probe no-region` | 2393 | Independent Flip 100 % | 0.39 ms | 4.84 |
| E | FG FSR 4 2×, upscaling (sync left at the default) | 2381 | Hardware Composed: Independent Flip 86 %, composed 14 % | 3.68 ms | 6.36 |
| F | none (sync left at the default) | 1197 | Hardware Composed: Independent Flip 100 % | 3.98 ms | 6.81 |

Against the baseline (owner's settings at that time): FG + upscaling measured 16.2–16.7 ms p50, composed
all the time, in the same full-screen setup.

## Where the composed 14 % comes from

In every frame generation case the composed presents are one block of about 3 s, a few seconds after
frame generation starts, and never later in the run (2 s windows of case A, independent/composed:
`183/52 0/241 195/40 240/0 240/0 …`). The log shows the cause:

- at that moment PushFPS shows a notice, `[push-cadence] game set to 30 but content measured 60 …;
  suggested the fixed 60->30 mode`. The installed default for the game's frame rate is 30, and the
  generator sends 60;
- the notice is a QML item over the picture. PushFPS cuts it out of the video window
  (`SetWindowRgn covers=2`), and a window with a cut-out region is composed by the DWM until the notice
  is gone (`covers=1` again 3 s later);
- with `--video-probe no-region` the cut-out is never made, and the same case stays in independent flip
  100 % of the time.

The one cover that stays for the whole run (`covers=1` from entering full screen) does not stop
independent flip: D0 and C have it too.

So any notice shown over the picture in full screen costs about 3 s of composition, with frame
generation or without. With frame generation on, the cadence notice makes it happen at every source
while the game's frame rate is at its default.

## What is not known

- Which setting left on the PC made the baseline's frame generation runs composed the whole time. Those
  settings were restored and then removed with the uninstall, so they cannot be tested any more.
- The end-to-end delay. PresentMon measures from `Present` to the screen only. The wait for the next real
  frame that interpolation needs is not in these numbers. The phone test measures it.

## Consequence for the fork plan

Step 1 ("make the frame generation present path reach independent flip") is not needed as written: the
path already does. What is left of it:

- notices and other items over the picture in full screen force composition while they are shown.
  Candidates: queue non-urgent notices while full screen plays, or show them where they cover no picture;
- the vsync default costs about 3 ms over tearing (E against A). That is step 2's subject ("Lowest
  latency").

Raw data (PresentMon CSVs and logs of each case) were kept in the session's scratchpad. They are not in
the repository.
