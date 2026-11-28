# FW4.1: first flash write, timestamp only (2026-11-28)

First real write to the reference card's flash, approved by the owner. Plan:
[../fw4-plan.md](../fw4-plan.md). No SPI programmer (owner's decision).

## Image

`fw-backup/ms2131_fw41_timestamp.bin`, built by `tools/fw-probe/patch_genlock.py` from the verified
stock backup: only the build timestamp bytes (file `0x0C–0x0F`, outside both checksums) changed to
`1a 0b 1c 01`; code identical to stock. SHA-256
`6d0eeab4c923c56d5b55746d897239ac89ba57f420afe7384b03ce180089f24a`.

## Write

`python -I tools/fw-probe/flash_write.py fw-backup/ms2131_fw41_timestamp.bin --expect-current
22c054b0cd8635267b654287e861d0f5abee19e323b51ef964b28170545eba9b --yes-write-flash`, no capture
running, PC kept awake.

- Current flash read twice: SHA-256 `22c054b0…` (stock), as expected.
- Erase, 245 pages programmed, full read-back: **equal on attempt 1/3**, no HID error, exit 0.

## After the re-plug

- The card enumerated normally: `USB\VID_345F&PID_2131` with MI_00 (video), MI_02 (audio), MI_04
  (HID), all OK. So the boot loader accepts images we write.
- Loopback, 3 min, MF YUY2 1080p60 (`results/2026-11-28_02-03-53-run-fw41-loopback`): mean 39.63 ms,
  p5 33.37, p50 37.52, p95 48.85, 6.3 slips/min. Stock after a re-plug the same night: mean 41.60,
  p5 33.33, p95 49.34, 6.3 slips/min. Same within the phase noise (the mean depends on where the free
  phase sits).
- Flash read back with `flash_backup.py` (two identical reads): SHA-256 `6d0eeab4…`, header checksum
  `2617` ok, code checksum `44fc` ok, build bytes `1a0b1c01`.

## Result

FW4.1 gate passed: write path, verify and boot work on this card. Next step: FW4.1b (routine
appended, new code length and checksum position, hook not installed), after the owner's approval.

Writer note from the app feasibility analysis (to evaluate before the next write): write page 0 (the
header) last, so an interrupted write leaves an invalid header and the mask ROM takes over.
