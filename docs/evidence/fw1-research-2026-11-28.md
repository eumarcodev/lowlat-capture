# FW1: firmware research and read-only HID probe (2026-11-28)

Part of the optional phase FW in [PLAN.md](../PLAN.md). No write of any kind was sent to the card.

## Prior work

| Project | What it gives us |
|---|---|
| [BertoldVdb/ms-tools](https://github.com/BertoldVdb/ms-tools) (Go, last push 2023-11) | MS2130 HID protocol, XDATA/SFR/flash regions. Detects the MS2130 by XDATA `0xF800` = `0x00`. |
| [steve-m/ms213x_flash](https://github.com/steve-m/ms213x_flash) | Reference flash read/write protocol for MS2130/MS2131. |
| [danilobreda/ms2131-1440p-firmware](https://github.com/danilobreda/ms2131-1440p-firmware) (2026-11) | Python flash tool tested on **345F:2131** on Windows 11, register map, firmware layout, and a working **firmware genlock** on the MS2131. |
| [steve-m/ms2130_patcher](https://github.com/steve-m/ms2130_patcher), [Starainrt/ms213x-rename](https://github.com/Starainrt/ms213x-rename) | Sharpening-off patch, EDID editing. |
| sandbox-pokhara/ms21xx-firmware-research | Gone (HTTP 404). |

### Findings that matter for latency (from danilobreda's notes, one card, firmware build `Jul 22 2026`)

- Pipeline: HDMI in → pre-scaler → frame memory (**double buffer**, 2 × 2²¹ pixel slots) → output
  scaler → USB. Input and output run on different clocks; every frame is stored and read back.
- No hardware genlock register was found. No readable line counter or input VSYNC flag either.
- The genlock is done in firmware: it watches `0xE160` bit 0 (toggles at every input frame) and
  `0xF1AC` (+`0x68` at every output frame), counts main-loop passes between them, and changes the
  output vtotal by ±2 lines (`0xF622`…, loaded with bit 0 of `0xF620`). Phase held within ±0.4 ms.
- Output timing: pixel clock = 480 MHz / (`0xF006` + 1); htotal/vtotal in `0xF622`…; frame buffer
  windows in `0xF584..F589` / `0xF591..F596`.
- All of these can be read (`B5`) and written (`B6`) live over HID; writes are volatile (lost on re-plug).

## Read-only probe of our card

Tool: [`tools/fw-probe/hid_readonly_probe.py`](../../tools/fw-probe/hid_readonly_probe.py)
(Python stdlib + ctypes, sends only command `0xB5`). The PS5 was the HDMI source; a capture stream was
running.

| Address | Value | Meaning |
|---|---|---|
| `0xF800` | `0x00` | Same ID as the MS2130 in ms-tools |
| IRAM `0x30` | `2` | UVC format YUY2 |
| `0xF007` | `0x23` | Stream running (`& 3 == 3`) |
| `0x22B3` (input) | 2200 × 1125, 1920x1080, 148.38 MHz, **59.94 Hz** | PS5 signal |
| `0x22D9` (output) | 2370 × 1125, 1920x1080, 148.50 MHz, **60.00 Hz** | Free-running output |
| `0xF006` | 2 | Output pixel clock 160 MHz |
| `0xF591..96` / `0xF584..89` | base 0 / 0x100000, end 0x0FFFFF / 0x1FFFFF | Stock double buffer |
| `0x268C` | 1920 × 1080 | Stock stored size limit |
| `0xF1AC`, `0xE160` | change between samples | The two phase signals exist on our card |

Conclusion: HID access to PID 2131 over MI_04 works, the register map matches danilobreda's notes,
and the root cause from F2 is confirmed in the registers: a 60.00 Hz output against a 59.94 Hz input
with a double buffer in between.

## Flash backup

Approved by the owner. Tool: [`tools/fw-probe/flash_backup.py`](../../tools/fw-probe/flash_backup.py).
The only writes it sends are the volatile pin-mux setup (`0xF01F`, SFR P2/P3); it refuses the flash
erase (`FE`) and write (`F8`) commands. The card was re-plugged afterwards.

| Item | Value |
|---|---|
| Size | 65,536 bytes, two identical reads |
| Header | `3C C3`, code length `0xf4c7` (62,663 bytes), 2,821 bytes free at the end |
| Checksums | header `2617` ok, code `44fc` ok |
| Build string | `Apr 09 2025` (file `0x4c`); product string `HD TO USB` |
| SHA-256 | `22c054b0cd8635267b654287e861d0f5abee19e323b51ef964b28170545eba9b` |

This is **not** the build danilobreda patched (`Jul 22 2026`, code length `0xf86b`, SHA-256
`45a74613…208134`), so his patch scripts refuse it and his ROM addresses do not apply. The XDATA
variables and hardware registers read live above do match his notes.

The image is the vendor's firmware with an unknown licence, so it is kept out of git (`/fw-backup/`
is ignored) with a second copy outside the repository.

## Gotchas

- `0xF007 & 3` stays `3` after the capture app closes. To check that no stream runs, watch the output
  frame counter `0xF1AC` instead: it stops moving.
- Python stdlib + ctypes (`hid.dll`, `setupapi.dll`) is enough; no `hidapi` install is needed.
  Report ID 1, 9-byte feature reports.
