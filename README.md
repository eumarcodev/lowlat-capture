# lowlat-capture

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
| [`docs/evidence/`](docs/evidence/) | What was observed on the reference PC |
| [`tools/usb-probe/`](tools/usb-probe/) | Dump a card's USB/UVC descriptors (read-only, no driver changes) |
| [`src/probe/`](src/probe/) | `lowlat-probe`: frame-stamp generator + capture analyser |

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
