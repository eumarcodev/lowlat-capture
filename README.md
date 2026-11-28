# lowlat-capture

*[Português (Brasil)](README.pt-BR.md)*

Measure and reduce the delay of USB (UVC) HDMI capture cards on Windows, so a console can be played
on the PC monitor through the capture card. First target: MacroSilicon MS2131-class cards
(`USB\VID_345F&PID_2131`, "USB3 Video") feeding OBS Studio, Veyra and PushFPS.

> Status: early. The measurement tool (`lowlat-probe`) is being built. Nothing here replaces or
> modifies Windows drivers.

## What is in the repository

| Path | What |
|---|---|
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

## Build

Requirements: Windows 10/11, Visual Studio 2022 (Desktop C++ workload, includes CMake and Ninja).

From a "Developer PowerShell for VS 2022":

```powershell
cmake --preset release
cmake --build --preset release
ctest --preset release
```

The binary is `build/release/src/probe/lowlat-probe.exe`.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Card reports (`tools/usb-probe` output plus a latency run)
are very welcome.

## Licence

MIT, see [LICENSE](LICENSE). A future OBS plugin folder will be GPL-2.0-or-later because OBS is GPL;
it will carry its own licence file.
