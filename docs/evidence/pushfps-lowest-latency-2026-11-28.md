# PushFPS plan step 2: "Lowest latency" presents with tearing when frame generation is off

Date: 28–29 November 2026, night (UTC-3). Same PC, card, generator and method as
[pushfps-clean-install-2026-11-28.md](pushfps-clean-install-2026-11-28.md): AMD Radeon RX 9070 XT,
Samsung QN90F over HDMI at 3840×2160 165 Hz, `lowlat-probe gen --output 1 --windowed` (60 fps) into the
card, every case from a copy of a fresh 4.5.9 install with its own new, empty `--data-dir`, PresentMon
2.6.0 for 20 s, `Present` → screen = `MsUntilDisplayed` over the last three quarters of each run.

## The change

In PushFPS at [eumarcodev/PushFPS](https://github.com/eumarcodev/PushFPS) (branch
`feat/lowest-latency-tearing`, commits `03846424` and `41020aff`, not pushed yet), QML only
(`qml/Veyra/PushQuickSetup.qml`):

- with frame generation off, the one-tap "Lowest latency" switch sets display sync to "allow tearing".
  PushFPS's presenter then presents with `ALLOW_TEARING` and waits neither for a refresh nor on the
  latency object (it paces only explicit vsync), so no C++ change was needed;
- with frame generation on it stays as it was: smooth pacing with VRR, or the sync from before on a
  screen without VRR (generated frames need even spacing);
- while the switch is on, the sync follows frame generation being switched on or off;
- the hint says "nothing tears inside the VRR range" only when VRR can run (PushFPS's VRR level 3 or
  more), and "the picture can tear" below it. Level 2 is a screen that supports VRR with it switched off.

Tests: PushFPS's own QML tests, built and run locally on Windows (Qt 6.8.3, software renderer): 27
`tst_push_*` files, 383 passed, 0 failed, a new test for this change included. Translations complete
(`extract.py --check`: 0 missing).

The measuring QML block calls the app's own `setLowestLatency(true)` from the home page's quick setup,
so "before" is 4.5.9's QML and "after" is the changed one, through the same code path. Frame generation is
off in every case below (the installed default).

## Results

`Present` → screen, p50 / p95, two runs per cell (three for the first "after").

| Screen state | 4.5.9 "Lowest latency" (vsync) | Changed "Lowest latency" (tearing) |
|---|---|---|
| VRR off on the TV (fixed 165 Hz) | Hardware Composed: Independent Flip; 3.97 / 6.50, 3.86 / 6.65 ms | Hardware: Independent Flip; 0.77 / 0.90, 0.76 / 0.88, 0.81 / 0.92 ms |
| VRR on, Windows dynamic refresh rate on | Composed: Flip at 60 Hz; 23.72 / 24.35, 33.03 / 33.08 ms | Hardware: Independent Flip; 0.86 / 0.92, 0.55 / 0.88 ms |
| VRR on, Windows dynamic refresh rate off | Hardware Composed: Independent Flip; 0.86 / 0.92, 0.87 / 0.94 ms | Hardware: Independent Flip; 0.86 / 0.92, 0.85 / 0.92 ms |

With frame generation on (FSR 4 2×) and the changed switch on, display sync stays vsync + VRR:
3.69 / 6.42 ms (VRR off on the TV), as before the change. The capture callback to `Present` return p95
did not change (about 0.7 ms in both).

## What the VRR runs showed

- **The TV needs Game Mode for VRR.** With it off, AMD Software showed FreeSync "Not Supported" and
  PushFPS reported VRR level 2 (supported, not usable). After Game Mode and VRR were switched on in the
  TV, AMD Software showed "VRR: Enabled" (48–165 Hz) and PushFPS level 3. The bit depth went from 8 to
  12 bpc at the same time (AMD Software chose it).
- **Windows switches on "Dynamic refresh rate" with VRR.** Its display settings then show the desktop
  mode as "60 Hz or 120 Hz" while the active signal stays 165 Hz, and PushFPS's own log says
  `refreshHz=60`. A 60 fps picture keeps the desktop at 60 Hz, so 4.5.9's vsync path was composed by the
  DWM and waited two refreshes: 24–33 ms. With tearing the same setup stays in independent flip, under
  1 ms. Anyone with VRR and dynamic refresh rate on (Windows' default once VRR is there) gets this gain.
- **With VRR running and dynamic refresh rate off, vsync costs nothing at 60 fps.** The panel follows
  the frames (`refreshes=61` a second in PushFPS's DXGI statistics), and both versions measure the same.
- So tearing with frame generation off is never worse here: about 3 ms better on a fixed refresh, 23 to
  32 ms better when dynamic refresh rate holds the desktop at 60 Hz, equal with VRR running.

## What is not known

- How it looks on a screen with a fixed refresh, where tearing can show. Not looked at.
- The end-to-end delay. PresentMon measures from `Present` to the screen only; the phone test, the last
  step of the plan, measures the whole path.
- A user who had "Lowest latency" on in 4.5.9 sees the switch off with frame generation off until they
  switch it on again (the saved state has no "on" marker in 4.5.9).

The measuring PC was left with VRR on in the TV and Windows' dynamic refresh rate off. Raw data
(PresentMon CSVs and logs of each case) were kept in the session's scratchpad, not in the repository.
