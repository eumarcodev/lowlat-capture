# lowlat-capture

*[Português (Brasil)](README.pt-BR.md)*

Measure and reduce the delay of USB (UVC) HDMI capture cards on Windows, so a console can be played
on the PC monitor through the capture card. First target: MacroSilicon MS2131-class cards
(`USB\VID_345F&PID_2131`, "USB3 Video") feeding OBS Studio, Veyra and PushFPS.

> Status: the measurement tool (`lowlat-probe`) works; firmware research is in progress. Nothing
> here replaces or modifies Windows drivers.

> **⚠️ Warning: use at your own risk.** The firmware tools (`tools/fw-probe/`) read and can **write**
> the card's memory. Misuse, a wrong image or an interrupted write can **brick the card for good**.
> Everything here was tested on **one single card**, the reference card below, with one firmware
> build (`Apr 09 2025`), and on no other. Cards with the same chip can have other firmware or other
> hardware. The author **takes no responsibility** for any damage, lost card or other loss: anyone
> using these tools does so at their own risk. The software is provided "as is", without warranty
> (see the [licence](LICENSE)). The measurement tools (`lowlat-probe`, `tools/usb-probe`) only read
> and never change the card.

## Reference card

The card used in every test, bought on Mercado Livre (Brazil):
[Placa de Captura 4K USB 3.0 HD 60 fps Full HD 1080p, 8x Tech, black](https://produto.mercadolivre.com.br/MLB-5724926550-placa-de-captura-4k-usb-30-hd-60-fps-full-hd-1080p-8x-tech-preto-_JM).
The link is only a reference: I sell nothing and have no relation with the seller. Listings change
and the same product can ship with another chip, so check yours: in Device Manager it should show
as "USB3 Video" with ID `USB\VID_345F&PID_2131` (MacroSilicon MS2131). Despite the "4K" in the
listing, it captures at most 1080p60 (it accepts a 4K input and scales it down).

## What is in the repository

| Path | What |
|---|---|
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | **Roadmap**: what comes next, and what depends on the project getting traction |
| [`docs/PLAN.md`](docs/PLAN.md) | Project plan: findings, method, phases, go/no-go rules |
| [`docs/measurement.md`](docs/measurement.md) | How to measure capture latency with `lowlat-probe` |
| [`docs/tuning.md`](docs/tuning.md) | Which settings matter, with measured effects |
| [`docs/evidence/`](docs/evidence/) | What was observed on the reference PC |
| [`tools/usb-probe/`](tools/usb-probe/) | Dump a card's USB/UVC descriptors (read-only, no driver changes) |
| [`src/probe/`](src/probe/) | `lowlat-probe`: frame-stamp generator + capture analyser |

## 60 Hz vs 59.94 Hz, and why it matters for capture

"60 Hz" video comes in two flavours:

- **60.000 Hz** exactly, common for PC outputs.
- **59.94 Hz**, exactly 60 × 1000/1001 = 59.94006 Hz. It comes from 1953 colour TV (NTSC), where
  the frame rate was lowered by 0.1 % so the colour signal would not interfere with the sound
  carrier. TVs, consoles and capture cards still use it, often while labelling it "60 Hz".

The gap is only 0.06 Hz, which is **one frame every ~16.7 seconds**. A capture card whose output
clock is not locked to its input (most cheap USB cards, including the MS2131 class) must repeat or
drop a frame each time the two clocks drift a whole frame apart. At that moment:

- the picture shows a small stutter, and
- the capture latency jumps by up to one frame (16.7 ms at 60 Hz).

So the source rate closest to the card's own clock gives the fewest stutters and the steadiest
latency. `lowlat-probe run --gen-hz 59.94` and `--gen-hz 60` measure both on your card; the
`slips` line in the summary counts the repeats and drops per minute.

Measured on the MS2131-class reference card: **60.000 Hz input gave 2.7 slips per minute, 59.94 Hz
gave 5.7–14.7**, with the same average delay. This card's own clock is closer to 60.000 Hz, so a
source set to exactly 60 Hz stutters least. See [docs/tuning.md](docs/tuning.md).

## Capturing at 30 fps does not help (it hurts)

Many users capture these cards at 30 fps, sometimes to use frame generation back to 60. Measured in
the loopback (3-minute runs, 60 Hz source, freshly re-plugged card; an earlier round gave the same
values):

| Capture | Card delay (mean) | p5 | p95 |
|---|---|---|---|
| 1080p60 YUY2 | 41.6 ms | 33.3 | 49.3 |
| **1080p30 YUY2** | **60.4 ms** | 52.2 | 66.3 |
| 1080p30 MJPEG | the card delivers 60 fps anyway (41.0 ms) | | |

At 30 fps the card sends each frame paced over the 33 ms output period instead of 16.7 ms: ~19 ms
slower. Frame generation (PushFPS, FSR, NVIDIA) interpolates and must wait for the next real frame,
which takes twice as long at 30 fps. HDMI to photons:

| Setup | Total |
|---|---|
| 1080p60, no frame generation | **62 ms** (measured) |
| 1080p60 + frame generation 2x (60 → 120) | 72 ms (measured) |
| 1080p30 + frame generation 2x (30 → 60) | **~100 ms** (estimate) |

Capture at **1080p60**, even for 30 fps games (PushFPS drops the repeated frames). Details and
sources: [docs/notes/1080p30-framegen.md](docs/notes/1080p30-framegen.md).

## Build

Requirements: Windows 10/11, Visual Studio 2022 (Desktop C++ workload, includes CMake and Ninja).

From a "Developer PowerShell for VS 2022":

```powershell
cmake --preset release
cmake --build --preset release
ctest --preset release
```

The binary is `build/release/src/probe/lowlat-probe.exe`.

## Roadmap

Full roadmap: [docs/ROADMAP.md](docs/ROADMAP.md). In short: finish the firmware genlock on the
reference card (FW4.1 written and verified), then test a fast readout and a single buffer, aiming at
20–35 ms HDMI → photons. More cards from different sellers, an SPI programmer and an end-user app come
only if the project gets traction and the result on the current card is satisfying in daily use.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Card reports (`tools/usb-probe` output plus a latency run)
are very welcome.

## References and credits

What we used to understand the chip:

| Reference | What it gave us |
|---|---|
| [danilobreda/ms2131-1440p-firmware](https://github.com/danilobreda/ms2131-1440p-firmware) by Daniel: [README](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/README.md), [docs/details.md](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/docs/details.md), [tools/ms2131_flash.py](https://github.com/danilobreda/ms2131-1440p-firmware/blob/main/tools/ms2131_flash.py) | The main reference: the chip's video path (pre-scaler → double-buffered frame memory → output scaler → USB), register map (output timing `0xF622`/`0xF620`, buffer windows `0xF584`–`0xF596`, DRAM PLL, pixel clock divider `0xF006`), phase signals `0xE160`/`0xF1AC`, firmware image format, HID protocol, and the first firmware genlock on an MS2131 |
| [steve-m/ms213x_flash](https://github.com/steve-m/ms213x_flash) | SPI flash read/write protocol over HID (basis of our `flash_backup.py`) |
| [BertoldVdb/ms-tools](https://github.com/BertoldVdb/ms-tools) | MS21xx architecture (8051 + mask ROM + external flash), factory HID commands, chip ID at `0xF800`, SPI pin setup |
| [steve-m/ms2130_patcher](https://github.com/steve-m/ms2130_patcher) | Example of image register patches (sharpening, scaling) on the MS2130 |
| [Starainrt/ms213x-rename](https://github.com/Starainrt/ms213x-rename) | MS2130 and MS2131 share the firmware format (embedded EDID) |

Tools used in the analysis:

- [REA](https://github.com/morluto/rea) 6.7.0 (`rea-agents`), the reverse-engineering layer of the AI
  agent used in this project: environment checks (`doctor`) and MCP registration (`setup`). Its
  raw-binary loader does not accept 8051 yet, so the disassembly ran on the same Ghidra install
  directly.
- [Ghidra](https://github.com/NationalSecurityAgency/ghidra) 12.1.4, `8051:BE:16:default`, with
  [`tools/fw-probe/ghidra/ExportMs213x.java`](tools/fw-probe/ghidra/ExportMs213x.java).
- Python 3 stdlib + `ctypes` with the Windows HID API ([`tools/fw-probe/`](tools/fw-probe/)).
- [Claude Code](https://claude.com/claude-code), the AI agent that ran the research, analysis and
  documentation with the author.

## Licence

MIT, see [LICENSE](LICENSE). A future OBS plugin folder will be GPL-2.0-or-later because OBS is GPL;
it will carry its own licence file.
