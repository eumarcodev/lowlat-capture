# Roadmap

What comes next, in order. Detailed plans and gates: [PLAN.md](PLAN.md), [fw4-plan.md](fw4-plan.md),
[notes/end-user-app-feasibility.md](notes/end-user-app-feasibility.md). Status as of 2026-11-28.

Goal: HDMI → photons **20–35 ms** with a cheap MS2131 card (stock: ~62 ms with PushFPS, the card
itself ~41 ms; FW4.5c + `lowlat-view`: 25 ms, phone median).

## Now: the reference card

Everything here runs on the one card we have (see the README, "Reference card").

| Step | What | Status |
|---|---|---|
| FW1–FW3 | HID access, flash backup, firmware analysis, phase sweep, PC-side phase hold | Done ([evidence](evidence/)) |
| FW4.0 | HID path analysis, RAM check, image builder, 8051 simulator, flash writer, two independent reviews | Done |
| FW4.1 | First flash write, timestamp only | **Done**, boots, verified ([evidence](evidence/fw4-1-write-test-2026-11-28.md)) |
| FW4.1b | Routine appended, new code length, hook not installed | **Done**, boots, verified ([evidence](evidence/fw4-1b-write-test-2026-11-28.md)) |
| FW4.2 | Hook installed, genlock disabled by default | **Done**, boots, verified; PS5 check open ([evidence](evidence/fw4-2-write-test-2026-11-28.md)) |
| FW4.3 | Genlock tuning over HID (volatile) | **Done**: mean 35.98 ms, 0 slips/min (stock 41.6, 6.3) ([evidence](evidence/fw4-3-genlock-tuning-2026-11-28.md)) |
| FW4.4 | Genlock on by default, full tests (loopback 60/59.94 Hz, PS5, 1 h soak) | **Written, 60 Hz passed**: 2 h soak mean 36.45 ms, 1.0 slip/min, 0 restarts; 59.94 Hz and 4K input held, 720p untouched; PS5 open ([evidence](evidence/fw4-4-genlock-on-2026-11-28.md)) |
| FR | Fast output readout (shorter line or faster pixel clock, keep 60 fps) | **Tested** (volatile): the readout follows the timing; shorter line −1.7 ms; 240 MHz corrupts the image, 160 MHz is the limit ([evidence](evidence/fr-sb-tests-2026-11-28.md)) |
| SB | Single buffer, readout trailing the write | **Works** (volatile, 3 min): mean 20.84 ms, p95 22.16, picture checked by eye ([evidence](evidence/fr-sb-tests-2026-11-28.md)) |
| FW4.5 | Single buffer + genlock target 30 baked into the image | **Done (FW4.5c)**: 20 min soak mean 21.08 ms, p95 22.20, 0.8 slips/min, no release during a run; FW4.5 and FW4.5b toggled on hardware ([evidence](evidence/fw4-5-single-buffer-2026-11-28.md)). Phone test HDMI → photons with PushFPS: 46 ms (stock 62) ([evidence](evidence/phone-test-fw45c-2026-11-28.md)) |
| Viewer | Own low-latency viewer `lowlat-view` (flip model, tearing, present on arrival) | **Done**: HDMI in → photons 25 ms (phone, median; PushFPS 46, stock 62), self-measurement within 1 ms of the phone, Independent Flip confirmed by PresentMon ([evidence](evidence/viewer-2026-11-28.md)) |
| Docs | README: reference hardware and USB port, troubleshooting section | Reference PC and USB port: done; troubleshooting: to do. AI models and mistakes: done |

## Later, only if the project gets traction

The owner will invest in more hardware **only if** two things are true: the project gets real
interest from the community, and the result on the current card is satisfying in daily use.

Then:

- **More cards for testing:** cards from different sellers on Mercado Livre, Shopee and AliExpress,
  to see which chips and firmware builds are out there.
- **An SPI programmer** (CH341A + SOIC-8 clip): a safety net that can recover a card a bad write
  bricked, and needed to test the ROM recovery mode.
- **End-user app** for people without hardware knowledge or a paid AI plan
  ([feasibility](notes/end-user-app-feasibility.md)):
  - P1 read-only: check the card, measure, back up, report an unsupported build as a GitHub issue
    (`.github/ISSUE_TEMPLATE/firmware-report.yml`);
  - P2 writer for the reference build, only after FW4.4, a proven restore and a second card of the
    same build;
  - P3 public beta, ideally with the SPI programmer at hand;
  - P4 more firmware builds, one at a time, from the issue reports.
- **Other phases of the main plan:** raw UVC capture (F3), outputs such as an OBS plugin and a
  PushFPS sender (F4; the own viewer is done), and a 1.0 release (F6).

Nothing here is a promise: each step depends on measured results and on the owner's time.
