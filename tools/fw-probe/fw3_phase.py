"""FW3 volatile phase experiment for MS2131 cards (owner-approved register list only).

All writes go to chip RAM/registers and are lost when the card is re-plugged. Flash commands are
never sent. Writes used:
  - output vtotal  XDATA 0xF624/0xF625 (16-bit LE), loaded by writing 1 to 0xF620 (strobe)
  - Timer 1 htotal-trim streak counters XDATA 0x1C42 and 0x1C45, held at 0

Commands:
  status  [--seconds N]                    read-only log, once per second
  ramcheck [--seconds N]                   FW4.0: test pattern at XDATA 0x5C00-0x5C7F, read back now
                                           and after N s (default 30); refuses while a stream runs
  aliascheck --phase write|verify --state FILE
                                           FW4.0 review: write a pattern at 0x5C00-0x5C7F and check the
                                           possible alias windows (0x0C00/1C00/3C00/7C00/DC00 +0x7F);
                                           verify after captures run in between (no HID during them)
  drift   --vtotal V --seconds N [--delay D]
          waits D s, sets vtotal V for N s while holding the trim counters at 0, then restores
  restore --vtotal V                       write vtotal V + strobe (manual recovery)

Every line is stamped with QPC time in 100 ns units (same clock as lowlat-probe's arrival_hns).
"""
import argparse
import ctypes
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hid_readonly_probe import Card, hid  # noqa: E402

# Owner-approved: vtotal + strobe + trim counters (2026-11-28), htotal 0xF622/23 (2026-11-28).
ALLOWED_WRITES = {0xF622, 0xF623, 0xF624, 0xF625, 0xF620, 0x1C42, 0x1C45}
HTOTAL_RANGE = (2360, 2380)  # stock 2370; small steps only
# FW4.0 RAM check only (owner-approved 2026-11-28): unreferenced XDATA planned for the genlock state.
RAMCHECK_WRITES = range(0x5C00, 0x5C80)


def qpc_hns():
    c, f = ctypes.c_longlong(), ctypes.c_longlong()
    ctypes.windll.kernel32.QueryPerformanceCounter(ctypes.byref(c))
    ctypes.windll.kernel32.QueryPerformanceFrequency(ctypes.byref(f))
    return c.value * 10_000_000 // f.value


class Fw3Card(Card):
    def write_x(self, addr, val, ramcheck=False):
        if addr not in ALLOWED_WRITES and not (ramcheck and addr in RAMCHECK_WRITES):
            raise RuntimeError(f"write to {addr:#06x} is not on the approved list")
        out = (ctypes.c_ubyte * 9)(0x01, 0xB6, addr >> 8, addr & 0xFF, val & 0xFF)
        if not hid.HidD_SetFeature(self.h, out, 9):
            raise OSError(f"SetFeature failed: {ctypes.get_last_error()}")

    def u16(self, addr):
        return self.read_x(addr) | (self.read_x(addr + 1) << 8)

    def be16(self, addr):
        return (self.read_x(addr) << 8) | self.read_x(addr + 1)

    def set_vtotal(self, v):
        self.write_x(0xF624, v & 0xFF)
        self.write_x(0xF625, v >> 8)
        self.write_x(0xF620, 1)

    def set_htotal(self, h):
        if not HTOTAL_RANGE[0] <= h <= HTOTAL_RANGE[1]:
            raise RuntimeError(f"htotal {h} outside {HTOTAL_RANGE}")
        self.write_x(0xF622, h & 0xFF)
        self.write_x(0xF623, h >> 8)
        self.write_x(0xF620, 1)

    def hold_trim(self):
        self.write_x(0x1C42, 0)
        self.write_x(0x1C45, 0)

    def snapshot(self):
        return (f"htotal={self.u16(0xF622)} vtotal={self.u16(0xF624)} pclkdiv={self.read_x(0xF006)} "
                f"fmt={self.read_x(0x30)} fps={self.read_x(0x32)} "
                f"cnt={self.read_x(0x28) << 8 | self.read_x(0x29)} var1bba={self.be16(0x1BBA)} "
                f"base1bc1={self.be16(0x1BC1)} streak42={self.read_x(0x1C42)} streak45={self.read_x(0x1C45)} "
                f"f58e={self.read_x(0xF58E):#04x} f1ac={self.read_x(0xF1AC):#04x} restarts={self.read_x(0x48)}")


def log(msg):
    print(f"{qpc_hns()} {msg}", flush=True)


def output_running(c):
    f0 = c.read_x(0xF1AC)
    time.sleep(0.05)
    return c.read_x(0xF1AC) != f0


def ramcheck(c, seconds):
    if output_running(c):
        raise SystemExit("output frames are running (0xF1AC moves): close the capture app first")
    addrs = list(RAMCHECK_WRITES)
    before = bytes(c.read_x(a) for a in addrs)
    log(f"before (power-on content): {before.hex()}")
    # a pattern that differs from the power-on content in every byte
    pattern = bytes((before[i] ^ ((i * 37 + 0x5A) & 0xFF or 0xFF)) for i in range(len(addrs)))
    for a, v in zip(addrs, pattern):
        c.write_x(a, v, ramcheck=True)
    now = bytes(c.read_x(a) for a in addrs)
    log(f"pattern: {pattern.hex()}")
    log(f"readback: {'OK' if now == pattern else 'MISMATCH ' + now.hex()}")
    time.sleep(seconds)
    later = bytes(c.read_x(a) for a in addrs)
    bad = [f"{addrs[i]:#06x}" for i in range(len(addrs)) if later[i] != pattern[i]]
    log(f"after {seconds:g} s: {'OK' if not bad else 'CHANGED at ' + ' '.join(bad) + ' ' + later.hex()}")
    log(f"htotal={c.u16(0xF622)} (stock 2370; a re-plug restores it if the trim moved it)")
    return now == pattern and not bad


ALIAS_WINDOWS = (0x0C00, 0x1C00, 0x3C00, 0x7C00, 0xDC00)


def aliascheck(c, phase, state_path):
    import json
    addrs = list(RAMCHECK_WRITES)
    if output_running(c):
        raise SystemExit("output frames are running (0xF1AC moves): stop the capture first")
    if phase == "write":
        old = c.read_block(0x5C00, 0x80)
        win0 = {w: c.read_block(w, 0x80) for w in ALIAS_WINDOWS}
        log(f"0x5C00 now: {old.hex()}")
        for w, b in win0.items():
            log(f"{w:#06x} before: {b.hex()}  equal to 0x5C00: {b == old}")
        pattern = bytes(old[i] ^ (((i * 53 + 0x3C) & 0xFF) or 0x81) for i in range(0x80))
        for a, v in zip(addrs, pattern):
            c.write_x(a, v, ramcheck=True)
        now = c.read_block(0x5C00, 0x80)
        log(f"pattern readback: {'OK' if now == pattern else 'MISMATCH ' + now.hex()}")
        ok = now == pattern
        for w in ALIAS_WINDOWS:
            b = c.read_block(w, 0x80)
            changed = [i for i in range(0x80) if b[i] != win0[w][i]]
            follows = [i for i in changed if b[i] == pattern[i]]
            log(f"{w:#06x} after: {len(changed)} bytes changed, {len(follows)} of them equal the pattern"
                + (f" at +{','.join(hex(i) for i in follows)}" if follows else ""))
            ok &= len(follows) == 0
        json.dump({"pattern": pattern.hex(), "windows": {hex(w): c.read_block(w, 0x80).hex() for w in ALIAS_WINDOWS}},
                  open(state_path, "w"))
        return ok
    st = json.load(open(state_path))
    pattern = bytes.fromhex(st["pattern"])
    now = c.read_block(0x5C00, 0x80)
    bad = [f"{0x5C00 + i:#06x}" for i in range(0x80) if now[i] != pattern[i]]
    log(f"0x5C00 vs pattern: {'OK, unchanged' if not bad else 'CHANGED at ' + ' '.join(bad) + ' now ' + now.hex()}")
    log(f"htotal={c.u16(0xF622)} restarts(IRAM 0x48)={c.read_x(0x48)}")
    return not bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "drift", "restore", "ramcheck", "aliascheck"])
    ap.add_argument("--phase", choices=["write", "verify"])
    ap.add_argument("--state")
    ap.add_argument("--seconds", type=float, default=None, help="default 10 (ramcheck: 30)")
    ap.add_argument("--delay", type=float, default=0)
    ap.add_argument("--vtotal", type=int)
    ap.add_argument("--htotal", type=int, help="drift: set htotal instead of vtotal")
    a = ap.parse_args()
    if a.seconds is None:
        a.seconds = 30 if a.cmd == "ramcheck" else 10

    c = Fw3Card()
    try:
        if a.cmd == "status":
            end = time.time() + a.seconds
            while time.time() < end:
                log(c.snapshot())
                time.sleep(1)
            return

        if a.cmd == "aliascheck":
            if not (a.phase and a.state):
                raise SystemExit("--phase and --state required")
            raise SystemExit(0 if aliascheck(c, a.phase, a.state) else 1)

        if a.cmd == "ramcheck":
            ok = ramcheck(c, a.seconds)
            raise SystemExit(0 if ok else 1)

        if a.cmd == "restore":
            if not a.vtotal:
                raise SystemExit("--vtotal required")
            c.set_vtotal(a.vtotal)
            log(f"restored vtotal={a.vtotal}; now {c.snapshot()}")
            return

        use_h = a.htotal is not None
        if use_h:
            if not HTOTAL_RANGE[0] <= a.htotal <= HTOTAL_RANGE[1]:
                raise SystemExit(f"--htotal must be within {HTOTAL_RANGE}")
        elif not a.vtotal or not 1100 <= a.vtotal <= 1150:
            raise SystemExit("--vtotal must be within 1100..1150")
        time.sleep(a.delay)
        if not output_running(c):
            raise SystemExit("no output frames (0xF1AC not moving): start the capture first")
        reg, setter, value = (0xF622, c.set_htotal, a.htotal) if use_h else (0xF624, c.set_vtotal, a.vtotal)
        name = "htotal" if use_h else "vtotal"
        orig = c.u16(reg)
        log(f"before: {c.snapshot()}")
        try:
            setter(value)
            log(f"DRIFT_START {name} {orig} -> {value}")
            end = time.time() + a.seconds
            nxt = 0
            while time.time() < end:
                c.hold_trim()
                if time.time() >= nxt:
                    log(c.snapshot())
                    nxt = time.time() + 5
                time.sleep(0.3)
        finally:
            setter(orig)
            log(f"DRIFT_END {name} restored to {orig}; {c.snapshot()}")
    finally:
        c.close()


if __name__ == "__main__":
    main()
