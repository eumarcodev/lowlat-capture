# FW4.4: genlock on by default (2026-11-28)

Reference card (MS2131, build `Apr 09 2025`), reference PC, loopback (`lowlat-probe run --output 1`,
MF YUY2 1080p60 unless noted). The owner was away; the whole sequence ran unattended from 03:50 to
07:15.

## The image

`fw-backup/ms2131_fw44_genlock_on_v2.bin`, SHA-256
`61fda44abd4854da8f2885c2eaa39e9cdd9633b424c94861e673164db6534b54`, built by
`patch_genlock.py genlock-on`. It is FW4.2 plus an auto-init block: when the routine finds no magic
in its state block (`0x5C00–0x5C7F`), it writes the FW4.3 parameters itself and turns the genlock
on. The parameters: target 17, dead 4, half 66, period 133, maxgap 140, step 3, strobe mode 0.

- Code length `0xf98b`; the routine is 1220 bytes, the auto-init block starts at `0xf856`.
- The FW4.2 image built by the same script is byte-identical to before (SHA `8ed74fc3…`).
- Simulator (`test_genlock.py`, 37 tests): auto-init from random RAM, convergence at 60 and
  59.94 Hz, host disable (`EN = 0`) holds until the next power-up, a broken magic re-inits, a live
  retune keeps the magic.
- Written with `flash_write.py` (signature last), verified, then the card was re-plugged.

## Boot and state

After the re-plug, with no HID write at all: magic ok, enable `0xa5`, target 17, step 3, maxgap 140,
htotal at base (2370), restarts (IRAM `0x48`) 0.

The status was read between every run. In all seven reads, across 3 h 25 min:
- the magic stayed ok, with enable `0xa5`;
- the parameters were unchanged;
- htotal was at base;
- restarts stayed at 0.

## Results

| Run | Generator | Mean | p95 | p99 | Max | Slips/min | Frames |
|---|---|---|---|---|---|---|---|
| 60hz-1, 3 min | 60.000 Hz exclusive | 36.56 | 39.88 | 41.54 | 47.87 | 1.0 | 10 801 |
| 60hz-2, 3 min | borderless window | 37.03 | 43.58 | 48.13 | 49.98 | 2.3 | 10 802 |
| 60hz-3, 3 min | borderless window | 37.36 | 41.38 | 47.81 | 51.78 | 67.3 ¹ | 9 707 |
| "59.94"-1, 3 min ² | borderless window | 36.88 | 40.31 | 48.21 | 56.62 | 1.3 | 10 800 |
| "59.94"-2, 3 min ² | borderless window | 37.46 | 46.03 | 48.74 | 50.85 | 3.0 | 10 800 |
| "59.94"-3, 3 min ² | borderless window | 36.63 | 41.95 | 48.86 | 50.74 | 2.3 | 10 803 |
| MJPEG, 1 min | borderless window | 36.42 | 39.89 | 48.20 | 52.42 | 3.0 | 3 602 |
| 30 fps capture, 1 min | borderless window | 62.68 | 65.18 | 65.39 | 65.73 | ³ | 1 803 |
| **Soak 2 h** | borderless window | **36.45** | **40.90** | 48.37 | 60.19 | **1.0** | 431 950 |
| Soak 1 h ² | borderless window | 37.63 | 46.63 | 48.98 | 63.93 | 3.8 | 215 894 |

Mean, p95, p99 and max are in ms.

1. 60hz-3: from 31.5 s to 49.7 s no frame carried a readable stamp (1093 frames). The stamps
   then jumped by 1286 frames. The run before and the run after are normal, and the status in
   between shows no restart. This was most likely the generator window being covered, not the
   card. Outside that window the run had 3 slips.
2. **Not a 59.94 Hz test.** From the second run on, exclusive fullscreen failed with
   `0x887A0022`, `DXGI_ERROR_NOT_CURRENTLY_AVAILABLE`. The generator fell back to a borderless
   window at the desktop rate (60 Hz), so `--gen-hz 59.94` and `--gen-size` had no effect, and the
   720p and 4K input runs read no stamps. These runs are **not results**.
   - First guess: the screen locked or slept. The attended reruns showed the same failure with the
     owner at the PC, so the real cause is the Windows foreground lock. After the first run, the
     generator window could no longer take the focus.
   - Fixed in `generator.cpp`: the generator now attaches to the foreground thread's input and
     retries. The valid reruns are below.
3. The 30 fps capture of a 60 Hz source skips every other frame by design; the slip count means
   nothing there. Its mean of 62.7 ms is close to stock at 30 fps (60.4 ms, 3 min). The genlock
   was tuned for 60 fps output and does not help here. It caused no restart in this mode.

### Soak over time (2 h, 10-minute windows)

| Window (min) | Mean | p95 | Slips |
|---|---|---|---|
| 0–10 | 36.65 | 40.50 | 11 |
| 10–20 | 36.50 | 40.50 | 3 |
| 20–30 | 35.95 | 37.88 | 2 |
| 30–40 | 36.04 | 39.40 | 4 |
| 40–50 | 36.12 | 39.76 | 2 |
| 50–60 | 36.30 | 39.55 | 5 |
| 60–70 | 36.78 | 46.38 | 8 |
| 70–80 | 36.97 | 46.01 | 12 |
| 80–90 | 36.99 | 45.25 | 9 |
| 90–100 | 36.63 | 42.24 | 5 |
| 100–110 | 36.35 | 40.82 | 5 |
| 110–120 | 36.17 | 39.22 | 10 |

No drift and no degradation over the two hours: every 10-minute mean was between 35.95 and 36.99 ms.
The p95 rose to about 46 ms between minutes 60 and 90 and came back down. The 1 h soak after it had a
higher p95 (44.8–47.3 in every window) at the same generator settings. We do not know yet whether
that came from the generator in a borderless window (DWM composition) or from the card.

## Against stock

Stock on the same card and night: mean 41.60 ms, p95 49.34, 6.3 slips/min (exclusive, 3 min).

| | Mean | p95 | Slips/min |
|---|---|---|---|
| FW4.4, 2 h soak | 36.45 (−5.15 ms, **−12.4 %**) | 40.90 (−8.44 ms, **−17.1 %**) | 1.0 (**−84 %**) |
| FW4.4, 60hz-1 (exclusive, like stock) | 36.56 (−12.1 %) | 39.88 (−19.2 %) | 1.0 (−84 %) |
| FW4.3, volatile (exclusive, 3 min) | 35.98 (−13.5 %) | 37.67 (−23.7 %) | 0 |

FW4.4 keeps the FW4.3 gain without any HID write after power-up.

## Flash read-back

At the end, `flash_backup.py` read the whole flash. The read-back was byte-identical to the image:
same SHA-256, header checksum ok, code checksum ok. The read-back leaves the SPI pins muxed, so the
card needs a re-plug before the next use.

## Attended reruns (09:43–10:13, after a re-plug)

The genlock came up by itself again after the re-plug (magic ok, enable `0xa5`, 0 restarts).

| Run | Generator | Mean | p95 | Slips/min |
|---|---|---|---|---|
| 59.94-1, 3 min | 59.940 Hz exclusive | 36.88 | 41.55 | 1.0 |
| 59.94-a, 1 min (fixed probe) | 59.940 Hz exclusive | 37.07 | 48.26 | 4.0 |
| 59.94-b, 1 min (fixed probe) | 59.940 Hz exclusive | 36.62 | 39.02 | 3.0 |
| 720p input, 1 min | 1280x720 exclusive | 42.09 | 48.79 | 5.0 |
| 4K input, 1 min | 3840x2160 exclusive | 36.85 | 40.44 | 0 |
| 60 Hz, 10 min (old probe) | borderless window | 37.09 | 44.95 | 1.8 |

Mean, p95 and slips as above; slip counts from 1-minute runs are a handful of events. The probe fix
landed after the 10-minute run, which is why that one ran in a borderless window.

- **59.94 Hz works:** the same mean as at 60 Hz. The fixed `period 133` holds a 59.94 Hz source.
- **720p input is untouched:** the routine only runs with a 1920x1080 input, so the card behaves as
  stock and free-runs (mean 42.09, close to the stock 41.6).
- **4K input is held** like 1080p.
- The 10-minute borderless run again had a higher p95 (44.95) than the exclusive runs. That fits
  the generator, not the card.

## Gate status

From the FW4.4 gate in [fw4-plan.md](../fw4-plan.md):

| Check | Status |
|---|---|
| Loopback 60.000 Hz, three 3-minute runs | Done: mean 36.6–37.4 ms (≤ 37.5) |
| 2 h soak at 60 Hz: no freeze, no restart | Done: 431 950 frames, 0 restarts |
| MJPEG and 30 fps capture untouched | Done |
| Loopback 59.94 Hz | Done in the attended reruns: mean 36.6–37.1 ms |
| 720p and 4K input | Done in the attended reruns: 720p untouched (stock), 4K held |
| PS5, phone test, 1 h PS5 soak | **Open**: needs the owner |

Slips: 1.0/min in exclusive mode and in the 2 h soak, which meets the ≤ 1/min FW4.3 gate. The 3-minute
runs in a borderless window had 2.3–3.0/min. The PS5 test, with no PC generator at all, settles
whether the card or the generator causes them.
