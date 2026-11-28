# FW4.2: genlock hook installed, genlock disabled (2026-11-28)

Third flash write to the reference card, approved by the owner. Plan:
[../fw4-plan.md](../fw4-plan.md). No SPI programmer (owner's decision).

## Image

`fw-backup/ms2131_fw42_genlock_v2.bin` (`patch_genlock.py genlock`): FW4.1b + the 2-byte hook at
`0x5110` (`lcall 0xb525` -> `lcall 0xf4c7`). The routine runs on every main-loop pass; without the
magic in XDATA `0x5C30` it reads 8 bytes and leaves, so the genlock is off after every power-up.
SHA-256 `8ed74fc3c0dddc84d37cc575cd5b20526733a5e720ef5a6b1c3a24f08b5d9ca5`.

## Write

`python -I tools/fw-probe/flash_write.py fw-backup/ms2131_fw42_genlock_v2.bin --expect-current
c298e58efeeb3a090150bbefe3892adc42bfa4c979315025e4c57c62e5cade77 --yes-write-flash`, no capture
running, PC kept awake.

- Current flash read twice: SHA-256 `c298e58e…` (FW4.1b), as expected.
- Attempt 1/3: counter realigned, 249 pages, body verified, page 0 unsigned, full read-back,
  signature, page 0 read back. **WRITTEN AND VERIFIED**, no HID error, exit 0.

## After the re-plug

- The card enumerated normally: `USB\VID_345F&PID_2131` with MI_00 (video), MI_02 (audio), MI_04
  (HID), all OK. **The hooked main loop runs** (streaming and HID work).
- Loopback, 3 min, MF YUY2 1080p60 (`results/2026-11-28_02-59-07-run-fw42-loopback`): 10799/10799
  frames matched, mean 42.25 ms, p5 34.33, p50 43.65, p95 48.66, 1.3 slips/min (1 repeated,
  3 skipped, 1 torn). Stock: mean 41.60, 6.3 slips/min; FW4.1 39.63 / 6.3; FW4.1b 41.45 / 9.0. Mean
  within the phase noise. The slip rate of a single free-running run varies a lot (1.3 to 9.0 per
  minute on this card tonight), so it is not read as an effect of the hook.
- Flash read back with `flash_backup.py` (two identical reads): byte-identical to the image, code
  length `0xf85a`, header checksum `25ae` ok, code checksum `2b32` ok.
- PS5 picture: not checked.

## Result

FW4.2 gate: boots with the genlock disabled and the loopback behaves like stock. The PS5 part of the
gate is still open. Next step: FW4.3, volatile tuning over HID (start with strobe mode 0, few HID
operations, watch IRAM `0x48` watchdog restarts), after the owner's approval.
