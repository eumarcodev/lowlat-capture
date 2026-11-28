"""FW4.3: control the FW4.2 genlock routine over HID (volatile; a re-plug clears everything).

Writes go ONLY to the routine's state block XDATA 0x5C00-0x5C7F (layout: top of patch_genlock.py).
The routine itself writes htotal 0xF622/23 (and the strobe 0xF620 in strobe mode 1) and holds the
Timer 1 trim counters 0x1C42/0x1C45 at 0 while enabled. Flash commands are never sent.

HID traffic slows the card's output, so read and write only BETWEEN loopback runs, never during.

Commands:
  status                      read the block, htotal, the restart counter (IRAM 0x48), the log
  init  --target T --dead D --half H --period P --maxgap G [--step S] [--strobe M] [--enable]
                              write the whole block. Values in main-loop passes. With the magic in
                              place (FW4.4 always): disable, parameters, enable last (host_block_live);
                              otherwise magic broken first, magic last (host_block).
  measure                     init for measuring only: enabled, dead band 0xFFFF (never steers),
                              so the routine logs phase readings and the input period (INPER)
  enable | disable            write the enable byte 0x5C00 (0xA5 / 0x00); on FW4.4 disable lasts
                              until the next re-plug (then the baked defaults are back)
  target T                    disable, write the 16-bit target, enable again (no torn reads)
  sbmode 0|1                  FW4.5: double / single buffer (the routine gives W1 back itself)

FW4.5 note: init writes the whole block, so pass --sbmode 1 to keep the single buffer.

Usage: python -I genlock_ctl.py status
"""
import argparse
import ctypes
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_genlock as pg  # noqa: E402
from hid_readonly_probe import Card, hid  # noqa: E402

WRITABLE = range(pg.S, pg.STATE_END)
RESTARTS = 0x48  # IRAM, read through B5 at 0x00xx


class GenlockCard(Card):
    def write_x(self, addr, val):
        if addr not in WRITABLE:
            raise RuntimeError(f"write to {addr:#06x} is outside the genlock block")
        out = (ctypes.c_ubyte * 9)(0x01, 0xB6, addr >> 8, addr & 0xFF, val & 0xFF)
        if not hid.HidD_SetFeature(self.h, out, 9):
            raise OSError(f"SetFeature failed: {ctypes.get_last_error()}")

    def be16(self, addr):
        return (self.read_x(addr) << 8) | self.read_x(addr + 1)

    def write_be16(self, addr, v):
        self.write_x(addr, v >> 8)
        self.write_x(addr + 1, v & 0xFF)


def status(c):
    blk = bytes(c.read_x(a) for a in range(pg.S, pg.STATE_END))

    def be(addr):
        i = addr - pg.S
        return (blk[i] << 8) | blk[i + 1]

    magic_ok = blk[pg.MAGIC - pg.S:pg.MAGIC - pg.S + 8] == pg.MAGIC_BYTES
    ht = c.read_x(0xF622) | (c.read_x(0xF623) << 8)
    print(f"magic {'ok' if magic_ok else 'MISSING'}  enable {blk[0]:#04x}  active {blk[pg.ACTIVE - pg.S]}  "
          f"strobe_mode {blk[pg.STROBE_MODE - pg.S]}  step {blk[pg.STEP - pg.S]}")
    print(f"target {be(pg.TARGET)}  dead {be(pg.DEAD)}  half {be(pg.HALF)}  period {be(pg.PERIOD)}  "
          f"maxgap {be(pg.MAXGAP)}")
    print(f"inper {be(pg.INPER)}  phase {be(pg.PHASE)}  d {be(pg.D)}  decide {blk[pg.DECIDE - pg.S]}  "
          f"curh {be(pg.CURH)}  nout {be(pg.NOUT)}  nign {be(pg.NIGN)}  nwr {be(pg.NWR)}  "
          f"pending {blk[pg.PENDING - pg.S]}")
    print(f"htotal {ht}  base {c.be16(pg.BASE)}  restarts(IRAM 0x48) {c.read_x(RESTARTS)}  "
          f"fmt {c.read_x(pg.IRAM_FMT)}  fps {c.read_x(pg.IRAM_FPS)}")
    w1s = c.read_x(0xF594) | (c.read_x(0xF595) << 8) | (c.read_x(0xF596) << 16)
    w1e = c.read_x(0xF587) | (c.read_x(0xF588) << 8) | (c.read_x(0xF589) << 16)
    single = (w1s, w1e) == (0x000000, 0x0FFFFF)
    print(f"FW4.5 sbmode {blk[pg.SBMODE - pg.S]}  lockcnt {blk[pg.LOCKCNT - pg.S]}  "
          f"sblock {blk[pg.SBLOCK - pg.S]}  locktol {be(pg.LOCKTOL)}  relgap {be(pg.RELGAP)}  "
          f"offcnt {be(pg.OFFCNT)}  sb_on_count {be(pg.NSBON)}  "
          f"W1 {w1s:#08x}-{w1e:#08x} ({'single buffer' if single else 'double buffer'})")
    idx = blk[pg.LOGIDX - pg.S] & 0x1F
    log = [be(pg.LOG + 2 * ((idx + k) & 0x1F)) for k in range(32)]
    print("log (oldest first):", " ".join(str(v) for v in log))


def init(c, target, dead, half, period, maxgap, step, strobe, enable, sbmode=0, sblock=0, locktol=0,
         relgap=0):
    """Magic in place (FW4.4 always, FW4.2 after an init): host_block_live, which never breaks the
    magic (a FW4.4 routine would re-init with its defaults in the middle). Else: host_block."""
    magic_ok = bytes(c.read_x(pg.MAGIC + k) for k in range(8)) == pg.MAGIC_BYTES
    build = pg.host_block_live if magic_ok else pg.host_block
    for addr, v in build(target, dead, half, period, maxgap, step, strobe, enable, sbmode, sblock,
                         locktol, relgap):
        c.write_x(addr, v)


def main():
    ap = argparse.ArgumentParser(description="FW4.3/FW4.4 genlock control (see the module doc).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p = sub.add_parser("init")
    for name in ("target", "dead", "half", "period", "maxgap"):
        p.add_argument(f"--{name}", type=int, required=True)
    p.add_argument("--step", type=int, default=3)
    p.add_argument("--strobe", type=int, default=0, choices=(0, 1))
    p.add_argument("--enable", action="store_true")
    p.add_argument("--sbmode", type=int, default=0, choices=(0, 1), help="FW4.5: 1 = single buffer")
    p.add_argument("--sblock", type=int, default=120, help="FW4.5: locked readings before it")
    p.add_argument("--locktol", type=int, default=0xFFFF,
                   help="FW4.5: lock tolerance (passes; FW4.5c default 0xFFFF = never far)")
    p.add_argument("--relgap", type=int, default=1024, help="FW4.5b: passes out of control before release")
    sub.add_parser("measure")
    sub.add_parser("enable")
    sub.add_parser("disable")
    p = sub.add_parser("target")
    p.add_argument("value", type=int)
    p = sub.add_parser("sbmode")
    p.add_argument("value", type=int, choices=(0, 1))
    a = ap.parse_args()

    c = GenlockCard()
    try:
        if a.cmd == "status":
            status(c)
        elif a.cmd == "init":
            init(c, a.target, a.dead, a.half, a.period, a.maxgap, a.step, a.strobe, a.enable,
                 a.sbmode, a.sblock, a.locktol, a.relgap)
            print("block written")
        elif a.cmd == "measure":
            init(c, 0, 0xFFFF, 0x7FFF, 0xFFFF, 0xFFFF, 0, 0, True)
            print("measuring: enabled, dead band 0xFFFF (never steers)")
        elif a.cmd == "enable":
            c.write_x(pg.EN, 0xA5)
        elif a.cmd == "disable":
            c.write_x(pg.EN, 0x00)
        elif a.cmd == "target":
            c.write_x(pg.EN, 0x00)
            c.write_be16(pg.TARGET, a.value)
            c.write_x(pg.EN, 0xA5)
            print(f"target {a.value}")
        elif a.cmd == "sbmode":
            c.write_x(pg.SBMODE, a.value)
            print(f"sbmode {a.value}")
    finally:
        c.close()


if __name__ == "__main__":
    main()
