"""FR/SB experiments over HID (volatile; a re-plug restores everything).

FR = fast readout: a shorter output line (htotal) with more lines (vtotal) at the same pixel clock,
so the 1080 active lines leave the card sooner while the frame rate stays ~60 Hz.
SB = single buffer: point frame-memory window W1 at W0, so the reader trails the writer in one
buffer instead of reading the previous whole frame.

Addresses come from a static analysis of the stock code (Apr 09 2025 build); see
docs/evidence/fr-sb-tests-2026-11-28.md. Flash commands are never sent. HID traffic slows the
card's output, so write in a burst and stay quiet while a loopback run measures.

Commands:
  dump                 read-only: timing, frame-memory and mode blocks, the pixel clock divider
  sample [--seconds N] read-only: poll candidate status bytes fast and report which ones change
  geom H V             write output htotal H and vtotal V (and the stock htotal base 0x1BC1, so
                       the Timer 1 trim works around H), then strobe the load bit 0xF620
  stock-geom           geom 2370 1125
  sb on|off            on: W1 = W0 (0x000000-0x0FFFFF); off: W1 back to 0x100000-0x1FFFFF
  pclk D V             E4: divider register 0xF006 = D (2 = stock 160 MHz, 1 = 240 MHz, the
                       only faster value) with vtotal V; htotal stays, the vtotal goes first
  state                one line: htotal, vtotal, base, divider, windows, restarts

Usage: python -I frsb_ctl.py dump
"""
import argparse
import ctypes
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hid_readonly_probe import Card, hid  # noqa: E402

HT, VT, STROBE = 0xF622, 0xF624, 0xF620   # little-endian 16-bit
BASE = 0x1BC1                              # big-endian 16-bit, stock htotal base
STREAKS = (0x1C42, 0x1C45)                 # Timer 1 trim streak counters
W1_START, W1_END = 0xF594, 0xF587          # 3-byte little-endian word addresses
PCLK_DIV = 0xF006
RESTARTS = 0x48                            # IRAM through B5 at 0x00xx

ALLOWED = {HT, HT + 1, VT, VT + 1, STROBE, BASE, BASE + 1, *STREAKS, PCLK_DIV,
           *range(W1_START, W1_START + 3), *range(W1_END, W1_END + 3)}
HT_RANGE = (1960, 2560)
VT_RANGE = (1100, 1700)
STOCK = (2370, 1125)

DUMP_RANGES = [(0xF580, 0x30, "frame memory F580"), (0xF5C0, 0x30, "status F5C0"),
               (0xF600, 0x70, "output timing F600"), (0x22B3, 0x3D, "mode records 22B3"),
               (0x1AA7, 0x1A, "working copies 1AA7")]
SAMPLE = [0xF1AC, 0xF5C0, 0xF5C1, 0xF5C2, *range(0xF5E0, 0xF5F0), *range(0xF580, 0xF590)]


class FrsbCard(Card):
    def write_x(self, addr, val):
        if addr not in ALLOWED:
            raise RuntimeError(f"write to {addr:#06x} is not allowed")
        out = (ctypes.c_ubyte * 9)(0x01, 0xB6, addr >> 8, addr & 0xFF, val & 0xFF)
        if not hid.HidD_SetFeature(self.h, out, 9):
            raise OSError(f"SetFeature failed: {ctypes.get_last_error()}")

    def le16(self, a):
        return self.read_x(a) | (self.read_x(a + 1) << 8)

    def le24(self, a):
        return self.read_x(a) | (self.read_x(a + 1) << 8) | (self.read_x(a + 2) << 16)

    def be16(self, a):
        return (self.read_x(a) << 8) | self.read_x(a + 1)


def state(c):
    return (f"htotal {c.le16(HT)}  vtotal {c.le16(VT)}  base {c.be16(BASE)}  pclkdiv {c.read_x(PCLK_DIV)}  "
            f"W1 {c.le24(W1_START):#08x}-{c.le24(W1_END):#08x}  f620 {c.read_x(STROBE):#04x}  "
            f"fps {c.read_x(0x32)}  restarts {c.read_x(RESTARTS)}")


def dump(c):
    for addr, n, name in DUMP_RANGES:
        data = c.read_block(addr, n)
        print(f"-- {name}")
        for i in range(0, n, 16):
            print(f"  {addr + i:04x}: " + " ".join(f"{b:02x}" for b in data[i:i + 16]))
    print(f"-- F006 {c.read_x(PCLK_DIV):02x}")
    print(state(c))


def sample(c, seconds):
    last = {a: c.read_x(a) for a in SAMPLE}
    changes = {a: 0 for a in SAMPLE}
    seen = {a: {last[a]} for a in SAMPLE}
    t_end = time.perf_counter() + seconds
    rounds = 0
    while time.perf_counter() < t_end:
        for a in SAMPLE:
            v = c.read_x(a)
            if v != last[a]:
                changes[a] += 1
                last[a] = v
            seen[a].add(v)
        rounds += 1
    print(f"{rounds} rounds in {seconds} s ({rounds / seconds:.0f}/s per address)")
    for a in SAMPLE:
        if changes[a]:
            vals = " ".join(f"{v:02x}" for v in sorted(seen[a])[:12])
            print(f"  {a:04x}: {changes[a] / seconds:7.1f} changes/s  values {vals}")
    print("  (all other sampled addresses constant)")


def scan(c, start, end, per):
    """Poll one address at a time (~140 reads/s), so a per-frame toggle (30 Hz) still shows."""
    for a in range(start, end):
        first = last = c.read_x(a)
        n = changes = 0
        seen = {first}
        t_end = time.perf_counter() + per
        while time.perf_counter() < t_end:
            v = c.read_x(a)
            n += 1
            if v != last:
                changes += 1
                last = v
            seen.add(v)
        if changes:
            vals = " ".join(f"{x:02x}" for x in sorted(seen)[:10])
            print(f"  {a:04x}: {changes / per:6.1f} changes/s ({n / per:.0f} reads/s)  values {vals}", flush=True)


def geom(c, h, v):
    if not (HT_RANGE[0] <= h <= HT_RANGE[1] and VT_RANGE[0] <= v <= VT_RANGE[1]):
        raise SystemExit(f"refused: htotal {h} or vtotal {v} outside {HT_RANGE} / {VT_RANGE}")
    print("before:", state(c))
    for s in STREAKS:
        c.write_x(s, 0)
    c.write_x(BASE, h >> 8)
    c.write_x(BASE + 1, h & 0xFF)
    c.write_x(VT, v & 0xFF)
    c.write_x(VT + 1, v >> 8)
    c.write_x(HT, h & 0xFF)
    c.write_x(HT + 1, h >> 8)
    c.write_x(STROBE, 1)
    time.sleep(0.2)
    print("after: ", state(c))
    print(f"frame rate at 160 MHz: {160e6 / (h * v):.3f} Hz, 1080 lines in {1080 * h / 160e3:.2f} ms")


def pclk(c, d, v):
    if d not in (1, 2) or not VT_RANGE[0] <= v <= VT_RANGE[1]:
        raise SystemExit("refused: divider must be 1 or 2, vtotal within range")
    print("before:", state(c))
    h = c.le16(HT)
    for s in STREAKS:
        c.write_x(s, 0)
    c.write_x(VT, v & 0xFF)
    c.write_x(VT + 1, v >> 8)
    c.write_x(STROBE, 1)
    time.sleep(0.1)
    c.write_x(PCLK_DIV, d)
    time.sleep(0.3)
    print("after: ", state(c))
    mhz = 480 / (d + 1)
    print(f"{mhz:.0f} MHz: {mhz * 1e6 / (h * v):.3f} Hz, 1080 lines in {1080 * h / (mhz * 1e3):.2f} ms")


def sb(c, on):
    start, end = (0x000000, 0x0FFFFF) if on else (0x100000, 0x1FFFFF)
    print("before:", state(c))
    # Keep start <= end after every write: going down, lower the start first (the window briefly
    # spans W0+W1); going back up, raise the end first. Only the top byte changes either way.
    order = [(W1_START, start), (W1_END, end)] if on else [(W1_END, end), (W1_START, start)]
    for base, val in order:
        for i in range(3):
            c.write_x(base + i, (val >> (8 * i)) & 0xFF)
    time.sleep(0.2)
    print("after: ", state(c))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dump")
    sub.add_parser("state")
    sp = sub.add_parser("sample")
    sp.add_argument("--seconds", type=float, default=5)
    sc = sub.add_parser("scan")
    sc.add_argument("start", type=lambda s: int(s, 16))
    sc.add_argument("end", type=lambda s: int(s, 16))
    sc.add_argument("--per", type=float, default=1.0)
    g = sub.add_parser("geom")
    g.add_argument("h", type=int)
    g.add_argument("v", type=int)
    sub.add_parser("stock-geom")
    pc = sub.add_parser("pclk")
    pc.add_argument("d", type=int)
    pc.add_argument("v", type=int)
    s = sub.add_parser("sb")
    s.add_argument("mode", choices=("on", "off"))
    a = ap.parse_args()
    c = FrsbCard()
    try:
        if a.cmd == "dump":
            dump(c)
        elif a.cmd == "state":
            print(state(c))
        elif a.cmd == "sample":
            sample(c, a.seconds)
        elif a.cmd == "scan":
            scan(c, a.start, a.end, a.per)
        elif a.cmd == "geom":
            geom(c, a.h, a.v)
        elif a.cmd == "stock-geom":
            geom(c, *STOCK)
        elif a.cmd == "pclk":
            pclk(c, a.d, a.v)
        elif a.cmd == "sb":
            sb(c, a.mode == "on")
    finally:
        c.close()


if __name__ == "__main__":
    main()
