# phone-reader

Reads the two `lowlat-probe` millisecond clocks from a slow-motion phone video and reports the
delay between them. See [docs/measurement.md](../../docs/measurement.md#4-phone-test-what-reaches-the-eye).

Requirements: Python 3 (standard library only) and ffmpeg on PATH (or `--ffmpeg path`).

```powershell
python -I read_clocks.py A.mp4 --csv A.csv
```

Film at the phone's native slow-motion rate (240 fps on most phones); interpolated modes such as
960 fps blend digits. Keep the native clock (`lowlat-probe counter`) to the left of the captured
clock and both fully visible.
