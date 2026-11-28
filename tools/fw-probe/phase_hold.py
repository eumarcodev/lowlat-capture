"""PC-side phase hold for MS2131 cards in the lowlat-probe loopback (FW3, volatile only).

Reads the live latency that `lowlat-probe run --live FILE` appends every 0.5 s and steers the
card's output htotal (XDATA 0xF622/23 + strobe 0xF620) so the latency stays near --target:
  latency above target + band -> htotal --fast  (output faster, latency falls)
  latency below target - band -> htotal --slow  (output slower, latency rises)
  otherwise                   -> htotal --mid
Writes happen only when the chosen value changes. Any HID traffic delays the firmware main loop,
which strobes every output frame, and slows the output; so the script never reads the card during
the run and does not hold the Timer 1 trim counters unless --hold-trim is given. htotal is restored
to 2370 at the end.

  python -I phase_hold.py --live live.txt --seconds 180 --target 36 --band 1 --log hold.log
"""
import argparse
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fw3_phase import Fw3Card, qpc_hns  # noqa: E402

STOCK_HTOTAL = 2370


def last_line(path):
    try:
        with open(path, encoding="ascii") as f:
            lines = f.read().strip().splitlines()
        return lines[-1].split() if lines else None
    except OSError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", required=True)
    ap.add_argument("--seconds", type=float, default=180)
    ap.add_argument("--target", type=float, default=36.0)
    ap.add_argument("--band", type=float, default=1.0)
    ap.add_argument("--fast", type=int, default=2369)
    ap.add_argument("--mid", type=int, default=2370)
    ap.add_argument("--slow", type=int, default=2371)
    ap.add_argument("--wrap-above", type=float, default=0.0,
                    help="if > 0: above this latency go --wrap (slower) so the phase wraps to the low end")
    ap.add_argument("--wrap", type=int, default=2373)
    ap.add_argument("--hold-trim", action="store_true", help="also zero 0x1C42/0x1C45 once per second")
    ap.add_argument("--log", required=True)
    a = ap.parse_args()

    c = Fw3Card()
    log = open(a.log, "w", encoding="ascii")
    current = STOCK_HTOTAL
    seen = None
    writes = 0
    next_trim = 0.0
    try:
        end = time.time() + a.seconds
        while time.time() < end:
            if a.hold_trim and time.time() >= next_trim:
                c.hold_trim()
                next_trim = time.time() + 0.9
            ln = last_line(a.live)
            if ln and ln[0] != seen:
                seen = ln[0]
                med = float(ln[1])
                want = current
                if not math.isnan(med):
                    if a.wrap_above > 0 and med > a.wrap_above:
                        want = a.wrap
                    elif med > a.target + a.band:
                        want = a.fast
                    elif med < a.target - a.band:
                        want = a.slow
                    else:
                        want = a.mid
                if want != current:
                    c.set_htotal(want)
                    current = want
                    writes += 1
                log.write(f"{qpc_hns()} med={med:.2f} n={ln[2]} htotal={current}\n")
                log.flush()
            time.sleep(0.1)
    finally:
        c.set_htotal(STOCK_HTOTAL)
        log.write(f"{qpc_hns()} END htotal restored to {STOCK_HTOTAL}; {writes} changes\n")
        log.close()
        c.close()


if __name__ == "__main__":
    main()
