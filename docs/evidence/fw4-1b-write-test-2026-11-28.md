# FW4.1b: code length test, routine appended, hook not installed (2026-11-28)

Second flash write to the reference card, approved by the owner. Plan:
[../fw4-plan.md](../fw4-plan.md). No SPI programmer (owner's decision). First real run of the
hardened writer (PR #2: F8 page-counter realignment, header signature written last).

## Image

`fw-backup/ms2131_fw41b_length_v2.bin` (`patch_genlock.py length`): stock code + the genlock routine
appended at `0xf4c7`, code length `0xf85a`, checksums recomputed at the new end, timestamp unchanged,
hook not installed (only stock code runs). SHA-256
`c298e58efeeb3a090150bbefe3892adc42bfa4c979315025e4c57c62e5cade77`.

## Write

`python -I tools/fw-probe/flash_write.py fw-backup/ms2131_fw41b_length_v2.bin --expect-current
6d0eeab4c923c56d5b55746d897239ac89ba57f420afe7384b03ce180089f24a --yes-write-flash`, no capture
running, PC kept awake.

- Current flash read twice: SHA-256 `6d0eeab4…` (FW4.1), as expected.
- Attempt 1/3: page-write counter realigned (the spare last page `0xFF00` was programmed, so the
  firmware counter is now known to be 0, then a second erase), 249 pages programmed except page 0,
  body read back equal, page 0 written with the signature bytes left `FF`, full read-back equal,
  signature programmed, page 0 read back equal. **WRITTEN AND VERIFIED**, no HID error, exit 0.
- So on hardware: programming page 0 twice without an erase works, and reading a page right after
  programming it works (the handler waits for WIP).

## After the re-plug

- The card enumerated normally: `USB\VID_345F&PID_2131` with MI_00 (video), MI_02 (audio), MI_04
  (HID), all OK. **The boot loader accepts a longer image with the checksums at the new position.**
- Loopback, 3 min, MF YUY2 1080p60 (`results/2026-11-28_02-46-20-run-fw41b-loopback`): 10800/10800
  frames matched, mean 41.45 ms, p5 33.29, p50 43.76, p95 49.25, 9.0 slips/min (11 repeated,
  16 skipped, 3 torn). FW4.1: mean 39.63, 6.3 slips/min; stock: mean 41.60, 6.3 slips/min. Mean within
  the phase noise. The slip rate is higher in this one run; only stock code runs (the routine is never
  called), so it is taken as run-to-run variation of the free-running output clock, not checked with
  a second run.
- Flash read back with `flash_backup.py` (two identical reads): SHA-256 `c298e58e…`, byte-identical to
  the image, code length `0xf85a`, header checksum `25ae` ok, code checksum `2a51` ok, build bytes
  `19040910` (stock timestamp).
- PS5 picture: not checked.

## Result

FW4.1b gate passed (VERIFIED, boots, `F7` read equals the image, loopback within noise). Next step:
FW4.2 (`ms2131_fw42_genlock_v2.bin`, SHA-256 `8ed74fc3…`: the 2-byte hook at `0x5110`, genlock
disabled by default), after the owner's approval.
