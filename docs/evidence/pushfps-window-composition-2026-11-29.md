# PushFPS plan step 4: saying in the app what a window costs

Date: 29 November 2026, night (UTC-3). Same PC and generator as
[pushfps-measure-clock-2026-11-29.md](pushfps-measure-clock-2026-11-29.md): AMD Radeon RX 9070 XT,
Samsung QN90F over HDMI at 3840×2160 165 Hz (Game Mode, VRR on, Windows' dynamic refresh rate off,
12 bpc), `lowlat-probe gen --output 1 --windowed` (60 fps) into the card.

## Why

In a window the desktop compositor (DWM) presents PushFPS's picture, and the app did not say so. Users
who keep PushFPS in a window lose the gain of "Lowest latency" without knowing why.

## The change

In PushFPS at [eumarcodev/PushFPS](https://github.com/eumarcodev/PushFPS), pull request
[#4](https://github.com/eumarcodev/PushFPS/pull/4), branch `feat/window-composition-hint` (QML and
the translation catalog only; the C++ is untouched):

- while a picture plays in a window, the hint of "Lowest latency" adds: *"In a window, Windows' desktop
  compositor makes each frame wait up to two more refreshes (about N ms); full screen avoids it"*,
  N = 2000 / the screen's refresh rate (12 ms at 165 Hz). Nothing is said in full screen or with nothing
  playing. Source text in Simplified Chinese through `qsTr`, all 14 languages in `i18n/catalog.json`;
- QML test `test_lowest_latency_says_a_window_adds_a_refresh`, guard F93;
- in the same pull request, a fix for the fork's `checks` on `main`: `extract.py` orders source files with
  Python's `Path` sorting, which ignores case on Windows and not on Linux, so a catalog made on Windows
  named another source file for one string.

The plan said "a refresh (~11 ms)". The measurement below shows two refreshes against full screen with
"Lowest latency" (tearing), so the text says "up to two".

## Measured

Each run from a new empty data folder (= the installed defaults, [principle 2](../../README.md)), the QML
cache removed before each series, PresentMon 2.6.0 for 20 s, `Present` → screen over the last three
quarters, p50 / p95 in ms. "Before" is the QML of `main` (1dd9ab71), "after" the branch; the exe is the
local MSVC build of `main` (after: the same C++ with the new catalog compiled in). Changed settings: none
("defaults, window"), or the real `setLowestLatency(true)` of the quick setup through the bench harness,
which goes full screen; "window" leaves full screen again 2.5 s later.

| Case | Before | After |
|---|---|---|
| Defaults, window | Composed: Flip 11.96 / 17.11, 11.76 / 17.52 | Composed: Flip 11.96 / 18.10, 11.78 / 17.72, 11.80 / 17.50, 12.32 / 17.93, 12.11 / 17.88 |
| Lowest latency, window (tearing) | Composed: Flip 12.75 / 18.33, 12.99 / 17.86 | Composed: Flip 12.70 / 17.39, 12.68 / 18.11, 15.71 / 18.56, 12.85 / 17.45, 12.73 / 18.46, 14.42 / 18.57 |
| Lowest latency, full screen | Hardware: Independent Flip 0.87 / 0.93, 0.86 / 0.93 | Hardware: Independent Flip 0.81 / 0.92, 0.81 / 0.91, 0.85 / 0.94, 0.85 / 1.89, 0.87 / 0.97, 0.85 / 0.93 |

Every present of every window run was composed, every present of every full-screen run independent
(PresentMon per 2 s: 0 independent / 120 composed, and 120 / 0). In a window the tearing flag of "Lowest
latency" is sent and ignored (`AllowsTearing` 0).

The hint as the app showed it (pt-BR, read from the visible quick setup in Professional mode through the
harness): in a window *"... Em uma janela, o compositor da área de trabalho do Windows faz cada quadro
esperar até duas atualizações a mais (cerca de 12 ms); a tela cheia evita isso."*; in full screen without
that sentence.

## Findings

- A window costs ~12 ms at 165 Hz against full screen with "Lowest latency": the compositor takes the
  frame at one refresh and shows it at the next. With the default V-Sync in full screen (4.0 ms in the
  [baseline](pushfps-baseline-2026-11-28.md)) the difference is about one refresh; "up to two" covers both.
- The change does not move the numbers: before and after are within run-to-run spread (two window runs
  with "Lowest latency" had a p50 of 14–16 ms; their p95 stayed at 18.6).
- A quick setup card that is in no window (the home page's, while Professional mode or full screen is
  shown) has `Window.window` null; it now counts as "not in a window". The bench harness first read that
  hidden card and showed the hint as missing: read the visible card.
- The pt-BR text of the existing short hint ("Menos espera em uma torneira") is a poor machine
  translation of "one tap"; not changed here.
- The fork's `Linux OBS filter checks` fails on any change to `CMakeLists.txt` (the root CMake requires
  MSVC); it is inherited from upstream, where it does not run.

Not checked: a fixed-refresh screen (60 Hz: N = 33 ms), the phone test (the owner's last step).
