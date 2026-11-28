"""Write a firmware image to the SPI flash of an MS2131 card over its vendor HID interface.

THIS WRITES THE FLASH. A wrong image, or a write that is cut off, can leave a card that only an SPI
programmer can recover (we have none). Rules:

  * NEVER unplug or re-plug the card while this runs, and never after a failure, until a read-back
    equals a known-good image byte for byte (this tool prints "VERIFIED" when it does). The running
    firmware keeps answering HID from RAM until the card loses power; a re-plug boots whatever is
    in the flash.
  * Close every program that uses the card first (the tool refuses while output frames run).
  * Only known images are accepted (KNOWN_IMAGES: the verified stock backup and the FW4 images
    built by patch_genlock.py); anything else needs --allow-unknown-image.

Protocol (steve-m/ms213x_flash, as ported in danilobreda/ms2131-1440p-firmware; checked against our
firmware's handlers, see docs/evidence/fw4-0-prep-2026-11-28.md): feature report ID 1, 8 bytes.
  erase   FE 00 ...                    whole chip, handled directly in the INT0 handler (0xB874).
                                       Never FF: FF only sets a flag that the MAIN LOOP acts on.
                                       The erase runs inside the request, so the host call may
                                       stall or time out (inference): an error there is not fatal,
                                       the tool goes on to poll for the erased state.
  write   F8 01 a2 a1 a0 01 00 00      one 256-byte page at 24-bit address a2a1a0,
          F8 00 d0 d1 d2 d3 d4 d5      then 43 data reports of 6 bytes (the last carries 2 extra).
  read    F7 01 a2 a1 a0 01 00 00, then F7 00 00 00 00 oh ol 00 + GET (8 bytes) for 32 offsets.
Before flash access: SPI pin mux (volatile, as flash_backup.py).

Procedure: check the image file, read the whole flash twice (must agree and match --expect-current),
then up to 3 x (erase, wait until erased, realign the firmware's page-write counter (Flasher.realign;
a write cut off mid-page leaves it shifted and the setup report does not clear it) and erase again
if that programmed the spare last page, write the used pages except page 0, read those back and
compare, write page 0 with its 2 signature bytes left FF, read everything back and compare, then
program only the 3C C3 signature and read page 0 back).
Signature last: once an attempt's erase is confirmed, a write cut off before the signature leaves
no valid signature instead of a valid header over an unverified image; the mask ROM should then
take over as 534D:2130 (untested). Not covered: power loss during the FE chip erase itself (the old
header may survive over a partly erased body), and during the signature program (2 bytes).
The F8 handler (0x8F62 -> 0x89E6) sends WREN + page program (02) and polls WIP (0xB9A2) inside the
request, with no erase, so page 0 can be programmed twice and read right after. Untested on
hardware: the two-pass page 0 and the realignment.
A HID error during an attempt counts as a failed attempt: the handle is re-opened and the next
attempt starts. If all fail, up to 3 x restore the content read at the start. Any other exception
or Ctrl+C after the first erase ends with the DO-NOT-UNPLUG message.
Exit codes: 0 written and verified, 1 refused (nothing written), 2 write failed but the old content
was restored and verified, 3 NOT restored: DO NOT UNPLUG, run again with --restore-backup.

  --restore-backup   write the verified stock backup whatever the flash holds now (for exit 3);
                     the image must be the backup (SHA-256 checked), --expect-current not needed.

Devices: 345F:2131 (MS2131, interface MI_04) and 534D:2130 (MS213x mask ROM, the fallback after a
bad image). ROM mode is UNTESTED: the path match and whether the ROM answers B5/C5/C6 (used for the
SPI pin mux) come from the reference tools, not from our card.

Usage: python -I flash_write.py IMAGE --expect-current SHA256 --yes-write-flash
       python -I flash_write.py fw-backup/ms2131_stock_2026-11-28.bin --restore-backup --yes-write-flash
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
REOPEN_TIMEOUT_S = 20.0
SIGNATURE = b"\x3c\xc3"  # header bytes 0..1, written last (see program)
REALIGN_PAGE = FLASH_SIZE - PAGE  # must be FF in every image (check_image); see Flasher.realign
NEVER = {0xFF}  # deferred erase: needs the main loop, which may be the thing that is broken

KNOWN_IMAGES = {
    pg.STOCK_SHA256: "stock backup (Apr 09 2025)",
    "6d0eeab4c923c56d5b55746d897239ac89ba57f420afe7384b03ce180089f24a": "FW4.1 timestamp only",
    "c298e58efeeb3a090150bbefe3892adc42bfa4c979315025e4c57c62e5cade77": "FW4.1b routine appended, no hook",
    "8ed74fc3c0dddc84d37cc575cd5b20526733a5e720ef5a6b1c3a24f08b5d9ca5": "FW4.2 genlock v2, disabled",
    "61fda44abd4854da8f2885c2eaa39e9cdd9633b424c94861e673164db6534b54": "FW4.4 genlock on by default",
    # FW4.5 first build, written on the reference card 2026-11-28; superseded by FW4.5b (released
    # the single buffer on every transient). Kept so it can be named as --expect-current.
    "ab13d6b7d4b3ae1509bc362aad3a6628d5a40fa246c9cf8b013bdd7e21291341": "FW4.5 single buffer (superseded)",
    "baebeb636eeb4cfaea956aea62d6a9ae27e5969003875e9d699be6dd6308632b": "FW4.5b single buffer (superseded)",
    "3d062b8aba38a698f30d461ade329e2fdf593c45fcc9c4f8b75ede71faa319a1": "FW4.5c single buffer + genlock",
}

DO_NOT_UNPLUG = ("DO NOT UNPLUG OR RE-PLUG THE CARD. The flash may not hold a valid image. While "
                 "powered, the card keeps running its old firmware from RAM and answers HID. Run:\n"
                 "  python -I tools/fw-probe/flash_write.py fw-backup/ms2131_stock_2026-11-28.bin "
                 "--restore-backup --yes-write-flash\n"
                 "and re-plug only after it prints VERIFIED.")


class HidTransport:
    """Windows HID feature reports (ctypes), report ID 1 + 8 bytes."""

    def __init__(self):
        from hid_readonly_probe import FILE_SHARE_RW, GENERIC_READ, GENERIC_WRITE, INVALID_HANDLE
        from hid_readonly_probe import OPEN_EXISTING, find_path, hid, k32
        self.hid, self.k32 = hid, k32
        self._consts = (find_path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_RW, OPEN_EXISTING, INVALID_HANDLE)
        self.h = None
        if not self._open():
            raise SystemExit("no MS2131 (345F:2131 MI_04) or ROM-mode (534D:2130) HID interface found")
        print("HID path:", self.path, "(ROM mode, untested)" if self.rom_mode else "")

    def _open(self):
        find_path, access, share, existing, invalid = self._consts
        path = find_path(DEVICE_MATCHES)
        if not path:
            return False
        h = self.k32.CreateFileW(path, access, share, None, existing, 0, None)
        if h in (None, invalid):
            return False
        self.h, self.path = h, path
        self.rom_mode = "vid_534d&pid_2130" in path.lower()
        return True

    def reopen(self, timeout=REOPEN_TIMEOUT_S):
        if self.h is not None:
            self.k32.CloseHandle(self.h)
            self.h = None
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._open():
                return True
            time.sleep(0.5)
        return False

    def set(self, cmd):
        out = (ctypes.c_ubyte * 9)(0x01, *cmd)
        if not self.hid.HidD_SetFeature(self.h, out, 9):
            raise OSError(f"SetFeature failed: {ctypes.get_last_error()}")

    def get(self):
        inp = (ctypes.c_ubyte * 9)(0x01)
        if not self.hid.HidD_GetFeature(self.h, inp, 9):
            raise OSError(f"GetFeature failed: {ctypes.get_last_error()}")
        return bytes(inp)[1:9]

    def close(self):
        if self.h is not None:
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

    def reopen(self):
        """After a HID error: re-open the handle (if the transport can) and redo the pin mux."""
        ok = self.t.reopen() if hasattr(self.t, "reopen") else True
        if not ok:
            self.log("  HID interface not found again")
            return False
        try:
            self.setup_spi()
        except OSError as e:
            self.log(f"  pin mux after re-open failed: {e}")
            return False
        return True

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

    def realign(self):
        """Bring the firmware's F8 byte counter (XDATA 0x0000/0x0001) back to 0.

        The F8 setup report sets address and length but does not clear the counter; only a
        completed page program does (0x8F62, clear at 0x9006). A page write cut off mid-page (Ctrl+C,
        HID error, killed process) leaves it non-zero, and every later page would be programmed
        shifted. Call on an erased flash: zero bytes go to REALIGN_PAGE one report at a time until
        that page is programmed (counter now 0; the page then needs an erase). 44 reports cover any
        counter value, also >= 256 with an all-FF old buffer. Simulation of the stock firmware: F7,
        FE, B5/B6 and C5/C6 do not touch XDATA 0x0000-0x0007, so reading in between is safe. If 44
        reports program nothing, writes are not working (protection, pin mux) and the counter state
        is unknown: go on, the body and full read-backs then fail the attempt before the signature.
        Returns True when the page was programmed."""
        a = REALIGN_PAGE
        self._set([0xF8, 0x01, (a >> 16) & 0xFF, (a >> 8) & 0xFF, a & 0xFF, PAGE >> 8, PAGE & 0xFF])
        for _ in range(PAGE // 6 + 2):
            self._set([0xF8, 0x00, 0, 0, 0, 0, 0, 0])
            if self.read_page(a) != b"\xff" * PAGE:
                return True
        return False

    def erase_and_wait(self, pages):
        try:
            self.erase()
        except OSError as e:
            # The erase runs inside the request; the call may stall or time out. Poll anyway.
            self.log(f"  erase request: {e}; re-opening and polling")
            self.reopen()
        if not self.wait_erased(pages):
            self.log("  erase not confirmed")
            return False
        return True

    def wait_erased(self, pages):
        deadline = self.clock() + ERASE_TIMEOUT_S
        while self.clock() < deadline:
            try:
                if all(self.read_page(p) == b"\xff" * PAGE for p in pages):
                    return True
            except OSError as e:
                self.log(f"  poll: {e}; re-opening")
                self.reopen()
            self.sleep(0.2)
        return False

    def program(self, image):
        """Erase, write and verify one image. Returns True when the read-back equals it.
        A HID error is a failed attempt (handle re-opened), never an exception."""
        used = len(image.rstrip(b"\xff"))
        n_pages = (used + PAGE - 1) // PAGE
        check_pages = [0, max(0, n_pages - 1) * PAGE, REALIGN_PAGE]
        if not self.erase_and_wait(check_pages):
            return False
        try:
            hit = self.realign()
        except OSError as e:
            self.log(f"  HID error while realigning the page-write counter: {e}; re-opening")
            self.reopen()
            return False
        self.log("  page-write counter realigned" if hit else
                 "  realign: no page program seen in 44 reports; going on, the read-backs decide")
        if hit and not self.erase_and_wait(check_pages):
            return False
        padded = image + b"\xff" * 6
        try:
            # Page 0 (header, 3C C3 signature) goes last, and only after the body reads back
            # correctly; the signature itself goes after a full read-back (module doc).
            for p in range(1, n_pages):
                self.write_page(p * PAGE, padded[p * PAGE:p * PAGE + PAGE + 6])
                if p % 64 == 0:
                    self.log(f"  page {p}/{n_pages}")
            for p in range(1, n_pages):
                a = p * PAGE
                if self.read_page(a) != image[a:a + PAGE]:
                    self.log(f"  body read-back differs in page {p}; header not written")
                    return False
            # Page 0 in two passes: everything but the 2 signature bytes (left FF), full read-back,
            # then program only the signature (NOR: programming FF bytes leaves them unchanged).
            self.log("  body verified; writing page 0 (header) without the signature")
            unsigned = b"\xff" * len(SIGNATURE) + image[len(SIGNATURE):]
            page0 = unsigned[:PAGE] + b"\xff" * 6
            self.write_page(0, page0)
            back = self.read_flash()
            bad = [i for i in range(FLASH_SIZE) if back[i] != unsigned[i]]
            if bad:
                self.log(f"  read-back: {len(bad)} bytes differ, first at {bad[0]:#06x}; "
                         "signature not written")
                return False
            self.log("  everything verified; writing the signature")
            sig = image[:len(SIGNATURE)] + b"\xff" * (PAGE + 6 - len(SIGNATURE))
            self.write_page(0, sig)
            if self.read_page(0) != image[:PAGE]:
                self.log("  page 0 differs after writing the signature")
                return False
        except OSError as e:
            self.log(f"  HID error during write/read-back: {e}; re-opening")
            self.reopen()
            return False
        return True

    def current_sha(self):
        try:
            return hashlib.sha256(self.read_flash()).hexdigest()
        except Exception as e:  # noqa: BLE001 - best effort, only for the message
            return f"unreadable ({e})"


def check_image(img, allow_unknown=False):
    if len(img) != FLASH_SIZE:
        raise SystemExit(f"image is {len(img)} bytes, not {FLASH_SIZE}")
    try:
        n = pg.verify(img)
    except ValueError as e:
        raise SystemExit(f"image rejected: {e}")
    if img[REALIGN_PAGE:] != b"\xff" * (FLASH_SIZE - REALIGN_PAGE):
        raise SystemExit(f"image uses the last page ({REALIGN_PAGE:#06x}), needed blank to realign writes")
    sha = hashlib.sha256(img).hexdigest()
    if sha not in KNOWN_IMAGES and not allow_unknown:
        raise SystemExit(f"image sha256 {sha} is not a known image (KNOWN_IMAGES); "
                         "use --allow-unknown-image only with the owner's approval")
    return n


def write_image(flasher, image, expect_current, rom_mode=False, log=print, restore_backup=False,
                allow_unknown=False):
    """Returns the exit code (see module doc)."""
    check_image(image, allow_unknown)
    if restore_backup and hashlib.sha256(image).hexdigest() != pg.STOCK_SHA256:
        raise SystemExit("--restore-backup needs the verified stock backup as the image")
    if not restore_backup and not expect_current:
        raise SystemExit("--expect-current is required")
    if not rom_mode and flasher.output_running():
        log("Output frames are running (0xF1AC moves): close the capture app first.")
        return 1
    flasher.setup_spi()
    log("Reading the current flash (twice)...")
    a = flasher.read_flash()
    b = flasher.read_flash()
    cur = hashlib.sha256(a).hexdigest()
    log(f"current flash sha256 {cur}")
    if restore_backup:
        if a != b:
            log("The two reads differ; restoring the backup anyway (--restore-backup).")
    else:
        if a != b:
            log("The two reads differ: nothing written.")
            return 1
        if cur != expect_current.lower():
            log(f"Current flash does not match --expect-current {expect_current}: nothing written.")
            return 1
    if a == b == image:
        log("Flash already holds this image: nothing to do. VERIFIED")
        return 0
    log("WRITING. DO NOT UNPLUG THE CARD.")
    try:
        for k in range(ATTEMPTS):
            log(f"write attempt {k + 1}/{ATTEMPTS}")
            if flasher.program(image):
                log(f"WRITTEN AND VERIFIED (sha256 {hashlib.sha256(image).hexdigest()}). "
                    "Now unplug the card, wait a few seconds and plug it back in.")
                return 0
        if restore_backup or a != b:
            log("WRITE FAILED.")
        else:
            log("WRITE FAILED. Restoring the previous content. DO NOT UNPLUG THE CARD.")
            for k in range(ATTEMPTS):
                log(f"restore attempt {k + 1}/{ATTEMPTS}")
                if flasher.program(a):
                    log("Previous content restored and VERIFIED. The card is as before.")
                    return 2
    except BaseException as e:  # noqa: BLE001 - any failure after the erase: never leave silently
        log(f"ABORTED during the write: {type(e).__name__}: {e}")
    log("COULD NOT WRITE OR RESTORE. " + DO_NOT_UNPLUG)
    try:
        log(f"current flash sha256 now: {flasher.current_sha()}")
    except BaseException:  # noqa: BLE001 - a second Ctrl+C must not hide the message above
        pass
    log("DO NOT UNPLUG THE CARD.")
    return 3


def main():
    ap = argparse.ArgumentParser(description="Write an MS2131 flash image (see the module doc).")
    ap.add_argument("image")
    ap.add_argument("--expect-current", help="sha256 the flash must hold before writing")
    ap.add_argument("--restore-backup", action="store_true",
                    help="write the verified stock backup whatever the flash holds now")
    ap.add_argument("--allow-unknown-image", action="store_true")
    ap.add_argument("--yes-write-flash", action="store_true")
    a = ap.parse_args()
    image = open(a.image, "rb").read()
    n = check_image(image, a.allow_unknown_image)
    sha = hashlib.sha256(image).hexdigest()
    print(f"image {a.image}: code length {n:#x}, sha256 {sha} ({KNOWN_IMAGES.get(sha, 'UNKNOWN')})")
    if not a.yes_write_flash:
        raise SystemExit("Writing requires --yes-write-flash (and the owner's approval of this image).")
    t = HidTransport()
    try:
        code = write_image(Flasher(t), image, a.expect_current, rom_mode=t.rom_mode,
                           restore_backup=a.restore_backup, allow_unknown=a.allow_unknown_image)
    finally:
        t.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
