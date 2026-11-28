"""Write a firmware image to the SPI flash of an MS2131 card over its vendor HID interface.

THIS WRITES THE FLASH. A wrong image, or a write that is cut off, can leave a card that only an SPI
programmer can recover (we have none). Rules:

  * NEVER unplug or re-plug the card while this runs, and never after a failure, until a read-back
    equals a known-good image byte for byte (this tool prints "VERIFIED" when it does). The running
    firmware keeps answering HID from RAM until the card loses power; a re-plug boots whatever is
    in the flash.
  * Close every program that uses the card first (the tool refuses while output frames run).
  * Only images built by patch_genlock.py (or the verified backup) are meant to be written.

Protocol (steve-m/ms213x_flash, as ported in danilobreda/ms2131-1440p-firmware; checked against our
firmware's handlers, see docs/evidence/fw4-0-prep-2026-11-28.md): feature report ID 1, 8 bytes.
  erase   FE 00 ...                    whole chip, handled directly in the INT0 handler (0xB874).
                                       Never FF: FF only sets a flag that the MAIN LOOP acts on.
  write   F8 01 a2 a1 a0 01 00 00      one 256-byte page at 24-bit address a2a1a0,
          F8 00 d0 d1 d2 d3 d4 d5      then 43 data reports of 6 bytes (the last carries 2 extra).
  read    F7 01 a2 a1 a0 01 00 00, then F7 00 00 00 00 oh ol 00 + GET (8 bytes) for 32 offsets.
Before flash access: SPI pin mux (volatile, as flash_backup.py).

Procedure: check the image file, read the whole flash twice (must agree and match --expect-current),
then up to 3 x (erase, wait until erased, write the used pages, read everything back and compare).
If all fail, up to 3 x restore the content read at the start. Exit codes: 0 written and verified,
1 refused (nothing written), 2 write failed but the old content was restored and verified,
3 NOT restored: DO NOT UNPLUG, run the tool again with the backup image.

Devices: 345F:2131 (MS2131, interface MI_04) and 534D:2130 (MS213x mask ROM, the fallback after a
bad image; same commands).

Usage: python -I flash_write.py IMAGE --expect-current SHA256 --yes-write-flash
"""
import argparse
import ctypes
import hashlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_genlock as pg  # noqa: E402

FLASH_SIZE = 0x10000
PAGE = 256
DEVICE_MATCHES = ("vid_345f&pid_2131&mi_04", "vid_534d&pid_2130&mi_04", "vid_534d&pid_2130#")
SFR_P2, SFR_P3 = 0xA0, 0xB0
SPI_OUT = (1 << 4) | (1 << 3) | (1 << 2)
SPI_IN = 1 << 5
ATTEMPTS = 3
ERASE_TIMEOUT_S = 30.0
NEVER = {0xFF}  # deferred erase: needs the main loop, which may be the thing that is broken


class HidTransport:
    """Windows HID feature reports (ctypes), report ID 1 + 8 bytes."""

    def __init__(self):
        from hid_readonly_probe import FILE_SHARE_RW, GENERIC_READ, GENERIC_WRITE, INVALID_HANDLE
        from hid_readonly_probe import OPEN_EXISTING, find_path, hid, k32
        self.hid, self.k32 = hid, k32
        path = find_path(DEVICE_MATCHES)
        if not path:
            raise SystemExit("no MS2131 (345F:2131 MI_04) or ROM-mode (534D:2130) HID interface found")
        self.rom_mode = "vid_534d&pid_2130" in path.lower()
        print("HID path:", path, "(ROM mode)" if self.rom_mode else "")
        self.h = k32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_RW, None, OPEN_EXISTING, 0, None)
        if self.h in (None, INVALID_HANDLE):
            raise SystemExit(f"CreateFile failed: {ctypes.get_last_error()}")

    def set(self, cmd):
        out = (ctypes.c_ubyte * 9)(0x01, *cmd)
        if not self.hid.HidD_SetFeature(self.h, out, 9):
            raise IOError(f"SetFeature failed: {ctypes.get_last_error()}")

    def get(self):
        inp = (ctypes.c_ubyte * 9)(0x01)
        if not self.hid.HidD_GetFeature(self.h, inp, 9):
            raise IOError(f"GetFeature failed: {ctypes.get_last_error()}")
        return bytes(inp)[1:9]

    def close(self):
        self.k32.CloseHandle(self.h)


class Flasher:
    def __init__(self, transport, log=print, sleep=time.sleep, clock=time.monotonic):
        self.t = transport
        self.log = log
        self.sleep = sleep
        self.clock = clock

    def _set(self, cmd):
        cmd = list(cmd) + [0] * (8 - len(cmd))
        if cmd[0] in NEVER:
            raise RuntimeError(f"command {cmd[0]:#04x} is never sent")
        self.t.set(cmd[:8])

    # volatile registers
    def read_x(self, addr):
        self._set([0xB5, addr >> 8, addr & 0xFF])
        return self.t.get()[3]

    def write_x(self, addr, v):
        self._set([0xB6, addr >> 8, addr & 0xFF, v])

    def read_sfr(self, addr):
        self._set([0xC5, addr])
        return self.t.get()[2]

    def write_sfr(self, addr, v):
        self._set([0xC6, addr, v])

    def setup_spi(self):
        self.write_x(0xF01F, 0x00)
        self.write_sfr(SFR_P3, (self.read_sfr(SFR_P3) | SPI_IN) & ~SPI_OUT & 0xFF)
        self.write_sfr(SFR_P2, self.read_sfr(SFR_P2) | SPI_OUT)
        self.write_x(0xF01F, 0x10)

    def output_running(self):
        f0 = self.read_x(0xF1AC)
        self.sleep(0.1)
        return self.read_x(0xF1AC) != f0

    # flash
    def read_page(self, addr):
        self._set([0xF7, 0x01, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF, PAGE >> 8, PAGE & 0xFF])
        out = bytearray()
        for offs in range(0, PAGE, 8):
            self._set([0xF7, 0x00, 0x00, 0x00, 0x00, offs >> 8, offs & 0xFF, 0x00])
            out += self.t.get()
        return bytes(out)

    def read_flash(self):
        return b"".join(self.read_page(a) for a in range(0, FLASH_SIZE, PAGE))

    def erase(self):
        self._set([0xFE])

    def write_page(self, addr, data):
        """data: 262 bytes (page + 6 bytes of padding for the last report)."""
        self._set([0xF8, 0x01, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF, PAGE >> 8, PAGE & 0xFF])
        for offs in range(0, PAGE, 6):
            self._set([0xF8, 0x00] + list(data[offs:offs + 6]))

    def wait_erased(self, pages):
        deadline = self.clock() + ERASE_TIMEOUT_S
        while self.clock() < deadline:
            try:
                if all(self.read_page(p) == b"\xff" * PAGE for p in pages):
                    return True
            except IOError:
                pass
            self.sleep(0.2)
        return False

    def program(self, image):
        """Erase, write and verify one image. Returns True when the read-back equals it."""
        used = len(image.rstrip(b"\xff"))
        n_pages = (used + PAGE - 1) // PAGE
        self.erase()
        if not self.wait_erased([0, max(0, n_pages - 1) * PAGE]):
            self.log("  erase not confirmed")
            return False
        padded = image + b"\xff" * 6
        for p in range(n_pages):
            self.write_page(p * PAGE, padded[p * PAGE:p * PAGE + PAGE + 6])
            if p % 64 == 0:
                self.log(f"  page {p}/{n_pages}")
        back = self.read_flash()
        bad = [i for i in range(FLASH_SIZE) if back[i] != image[i]]
        if bad:
            self.log(f"  read-back: {len(bad)} bytes differ, first at {bad[0]:#06x}")
            return False
        return True


def check_image(img):
    if len(img) != FLASH_SIZE:
        raise SystemExit(f"image is {len(img)} bytes, not {FLASH_SIZE}")
    try:
        n = pg.verify(img)
    except ValueError as e:
        raise SystemExit(f"image rejected: {e}")
    return n


def write_image(flasher, image, expect_current, rom_mode=False, log=print):
    """Returns the exit code (see module doc)."""
    check_image(image)
    if not rom_mode and flasher.output_running():
        log("Output frames are running (0xF1AC moves): close the capture app first.")
        return 1
    flasher.setup_spi()
    log("Reading the current flash (twice)...")
    a = flasher.read_flash()
    b = flasher.read_flash()
    if a != b:
        log("The two reads differ: nothing written.")
        return 1
    cur = hashlib.sha256(a).hexdigest()
    log(f"current flash sha256 {cur}")
    if cur != expect_current.lower():
        log(f"Current flash does not match --expect-current {expect_current}: nothing written.")
        return 1
    if a == image:
        log("Flash already holds this image: nothing to do. VERIFIED")
        return 0
    log("WRITING. DO NOT UNPLUG THE CARD.")
    for k in range(ATTEMPTS):
        log(f"write attempt {k + 1}/{ATTEMPTS}")
        if flasher.program(image):
            log(f"WRITTEN AND VERIFIED (sha256 {hashlib.sha256(image).hexdigest()}). "
                "Now unplug the card, wait a few seconds and plug it back in.")
            return 0
    log("WRITE FAILED. Restoring the previous content. DO NOT UNPLUG THE CARD.")
    for k in range(ATTEMPTS):
        log(f"restore attempt {k + 1}/{ATTEMPTS}")
        if flasher.program(a):
            log("Previous content restored and VERIFIED. The card is as before.")
            return 2
    log("COULD NOT RESTORE. DO NOT UNPLUG OR RE-PLUG THE CARD. Run this tool again with the backup "
        "image and --expect-current set to the sha256 it prints now. While powered, the card keeps "
        "running its old firmware from RAM and answers HID.")
    return 3


def main():
    ap = argparse.ArgumentParser(description="Write an MS2131 flash image (see the module doc).")
    ap.add_argument("image")
    ap.add_argument("--expect-current", required=True, help="sha256 the flash must hold before writing")
    ap.add_argument("--yes-write-flash", action="store_true")
    a = ap.parse_args()
    image = open(a.image, "rb").read()
    n = check_image(image)
    print(f"image {a.image}: code length {n:#x}, sha256 {hashlib.sha256(image).hexdigest()}")
    if not a.yes_write_flash:
        raise SystemExit("Writing requires --yes-write-flash (and the owner's approval of this image).")
    t = HidTransport()
    try:
        code = write_image(Flasher(t), image, a.expect_current, rom_mode=t.rom_mode)
    finally:
        t.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
