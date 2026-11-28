"""Back up the SPI flash of an MS2131 capture card over its vendor HID interface (read only).

Protocol from steve-m/ms213x_flash, as ported in danilobreda/ms2131-1440p-firmware.
The only writes sent are the volatile pin-mux setup (XDATA 0xF01F, SFR P2/P3) that routes
the SPI flash pins; they are lost when the card is re-plugged. Flash erase (0xFE) and flash
write (0xF8) are never sent.

Usage: python -I flash_backup.py <out.bin> [--allow-streaming]
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hid_readonly_probe import Card, hid  # noqa: E402

import ctypes  # noqa: E402

FLASH_SIZE = 0x10000
PAGE = 256
HEADER_LEN = 0x30
SFR_P2, SFR_P3 = 0xA0, 0xB0
SPI_OUT = (1 << 4) | (1 << 3) | (1 << 2)
SPI_IN = 1 << 5
FORBIDDEN = {0xF8, 0xFE}


class FlashReader(Card):
    def _set(self, cmd):
        if cmd[0] in FORBIDDEN:
            raise RuntimeError("refusing to send a flash write/erase command")
        out = (ctypes.c_ubyte * 9)(0x01, *(list(cmd) + [0] * (8 - len(cmd))))
        if not hid.HidD_SetFeature(self.h, out, 9):
            raise OSError(f"SetFeature failed: {ctypes.get_last_error()}")

    def _get(self):
        inp = (ctypes.c_ubyte * 9)(0x01)
        if not hid.HidD_GetFeature(self.h, inp, 9):
            raise OSError(f"GetFeature failed: {ctypes.get_last_error()}")
        return bytes(inp)[1:9]

    def write_reg(self, addr, val):  # volatile XDATA register
        self._set([0xB6, addr >> 8, addr & 0xFF, val])

    def read_sfr(self, addr):
        self._set([0xC5, addr])
        return self._get()[2]

    def write_sfr(self, addr, val):  # volatile SFR
        self._set([0xC6, addr, val])

    def setup_spi(self):
        self.write_reg(0xF01F, 0x00)
        self.write_sfr(SFR_P3, (self.read_sfr(SFR_P3) | SPI_IN) & ~SPI_OUT & 0xFF)
        self.write_sfr(SFR_P2, self.read_sfr(SFR_P2) | SPI_OUT)
        self.write_reg(0xF01F, 0x10)

    def read_page(self, addr):
        self._set([0xF7, 0x01, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF, PAGE >> 8, PAGE & 0xFF])
        out = bytearray()
        for offs in range(0, PAGE, 8):
            self._set([0xF7, 0x00, 0x00, 0x00, 0x00, offs >> 8, offs & 0xFF, 0x00])
            out += self._get()
        return bytes(out)

    def read_flash(self):
        buf = bytearray()
        for addr in range(0, FLASH_SIZE, PAGE):
            buf += self.read_page(addr)
            if addr % 0x4000 == 0:
                print(f"  {addr:#07x}/{FLASH_SIZE:#x}", flush=True)
        return bytes(buf)


def info(fw):
    if fw[0:2] != b"\x3c\xc3":
        print("3C C3 signature missing")
        return False
    code_len = (fw[2] << 8) | fw[3]
    end = HEADER_LEN + code_len
    hcalc = sum(b for i, b in enumerate(fw[:HEADER_LEN]) if i >= 2 and not (0x0C <= i <= 0x0F)) & 0xFFFF
    ccalc = sum(fw[HEADER_LEN:end]) & 0xFFFF
    hst = (fw[end] << 8) | fw[end + 1]
    cst = (fw[end + 2] << 8) | fw[end + 3]
    print(f"code_len={code_len:#x} header_csum={hcalc:04x} ({'ok' if hcalc == hst else 'BAD'}) "
          f"code_csum={ccalc:04x} ({'ok' if ccalc == cst else 'BAD'}) build={fw[0x0C:0x10].hex()}")
    print("sha256", hashlib.sha256(fw).hexdigest())
    return hcalc == hst and ccalc == cst


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    path = args[0]
    if os.path.exists(path):
        raise SystemExit(f"{path} exists; refusing to overwrite")
    c = FlashReader()
    try:
        # 0xF007 keeps the last stream state after the app closes, so check that the
        # output frame counter (0xF1AC, +0x68 per output frame) is not moving instead.
        import time
        f0 = c.read_x(0xF1AC)
        time.sleep(0.1)
        if c.read_x(0xF1AC) != f0 and "--allow-streaming" not in args:
            raise SystemExit("Output frames are running (0xF1AC moves). Close the capture app first.")
        c.setup_spi()
        print("Read pass 1")
        a = c.read_flash()
        print("Read pass 2")
        b = c.read_flash()
    finally:
        c.close()
    if a != b:
        raise SystemExit("The two reads differ; backup NOT saved.")
    with open(path, "xb") as f:
        f.write(a)
    print(f"Saved {path} ({len(a)} bytes, two identical reads). Re-plug the card now.")
    info(a)


if __name__ == "__main__":
    main()
