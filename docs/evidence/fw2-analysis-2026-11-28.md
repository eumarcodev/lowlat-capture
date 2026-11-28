# FW2: static analysis of the stock MS2131 firmware (2026-11-28)

Target: our flash backup (build `Apr 09 2025`, code length `0xf4c7`, SHA-256 `22c054b0…545eba9b`, see
[fw1-research-2026-11-28.md](fw1-research-2026-11-28.md)). Code image = file bytes from `0x30`
(ROM address 0).

Tooling: Ghidra 12.1.4 headless, language `8051:BE:16:default`, raw binary loader, with
[`tools/fw-probe/ghidra/ExportMs213x.java`](../../tools/fw-probe/ghidra/ExportMs213x.java) (seeds the
interrupt vectors and LCALL targets, exports decompiled C and a listing; 943 functions). REA 6.7.0 was
installed and registered, but its raw-binary loader does not accept 8051 and its firmware tools need
Binwalk on Linux, so Ghidra was driven directly. The decompiled output stays out of git (vendor code).

Every address below is observed in our build unless marked *inference*. Our ROM addresses differ
from danilobreda's build; the XDATA variables and hardware registers are the same.

## Vectors

| Vector | Target | Role |
|---|---|---|
| reset `0x00` | `0xA4EB` | init, then main loop |
| INT0 `0x03` | `0xD595` | |
| Timer 0 `0x0B` | `0xC5ED` | |
| INT1 `0x13` | `0xB44D` | output frame counter (danilobreda: EX1 counts output frames in IRAM `0x28:0x29`) |
| Timer 1 `0x1B` | `0x624F` | once-per-second rate control, below |

## Output rate control (Timer 1 ISR, `0x624F`)

Runs once per second. IRAM `0x28:0x29` = output frames counted in the last second, IRAM `0x30` = UVC
format, IRAM `0x32` = requested frame rate.

1. **htotal trim** (YUY2 and 60 fps requested, and the 16-bit variable `0x1BBA` ≥ 1600):
   - fewer than 60 frames for 2 seconds in a row (`0x1C42`) → htotal (`0xF622/23`) −50 pixels,
     not below base − 100 (base in `0x1BC1:1BC2`);
   - more than 61 frames for 5 seconds in a row (`0x1C45`) → htotal +50 pixels, not above base + 50.
   - The reference is the requested USB rate. **The HDMI input is not used.**
2. **Frame-rate conversion switch** (YUY2, requested rate ≥ 30): compares the counted output rate
   with the input rate (`0x22EE` / 100). If the input is more than 5 fps faster for 3 seconds
   (`0x1C44`), sets bits `0x22` of `0xF58E` and bit 7 of `0xF582`; if it is slower again (`0x1C43`),
   clears them. *Inference:* a frame drop/repeat mode in the buffer manager.

*Inference:* the ±50-pixel htotal steps are a 2 % rate change. If this loop dithers around 60, it
can explain why a 60.000 Hz source still gave 2.7 slips per minute in F2.

## Other routines

| Address | What |
|---|---|
| `0xAD91` | Frame memory init: pitch `0xF597..9A` = 960, windows 0/1 = `0x000000–0x0FFFFF` / `0x100000–0x1FFFFF`, window 2 = `0x180000–0x1FFFFF` (stock double buffer, as read live) |
| `0x993B` | Output watchdog: once `0xF007 & 3`, re-strobes `0xF620`; if the previous strobe was not consumed, polls `0xF041` and calls the pipeline restart `0xE132`, counted in IRAM `0x48` |
| `0xBD87` | Output pixel clock divider `0xF006` (writes `0xF0` while reprogramming, then the value − 1) |
| `0x307C`, `0x48BF`, `0x569E` | Read the active output timing record `0x22D9`; `0x569E` also uses the size limit `0x268C` |
| `0x2402`, `0x481A`, `0x6DBD`… (9) | Read the output timing table `0x1A76` |
| `0x4F20` | Main loop at `0x50DA–0x5113`: 9 calls per pass, ending in `0xB525` → `0x993B` |

`0xE160` (input frame toggle) and `0xF1AC` (output frame counter) have **no** references in the code:
the hardware drives them. Both change live on our card (FW1).

Free space: 2,821 bytes after the code in the 64 KB flash (danilobreda's patched images boot with
code up to `0xf9ff`; vendor builds go up to `0xfba0`).

HID read latency measured on this PC: **6.6 ms per `B5` read**, so a PC-side loop cannot sample the
phase signals once per frame. A firmware loop can (danilobreda's main loop: ~8,000 passes per second).

## Go/no-go

**Go.** There is a plausible timing control:

- no hardware genlock, but the output timing (`0xF622`…, strobe `0xF620`) can be changed live, and the
  stock rate loop shows the firmware already does so;
- both phase signals exist on our card;
- danilobreda shows a firmware genlock built from the same parts working on an MS2131.

## Proposed FW3 (volatile, needs the owner's approval of this list)

Loopback setup (GPU 60.000 Hz → card), measured with `lowlat-probe run`. Lost on re-plug.

| # | Write | Why |
|---|---|---|
| 1 | Hold the Timer 1 trim off: write `0x1C42` = 0 and `0x1C45` = 0 before each second ends (or read and log htotal `0xF622` to see if it moves at all) | Separates the stock rate loop from our changes |
| 2 | Output vtotal `0xF624/25` = 1125 ± 1..2 for one frame, then back, with strobe `0xF620` = 1 | Moves the output phase by a known step |
| 3 | Repeat 2 to sweep the phase across one frame, measuring latency at each step | Gives the best-phase latency, i.e. the gain a genlock could keep |

FW4 (flash) only if step 3 shows a best phase that beats the run-to-run noise (~2.6 ms in mean).
