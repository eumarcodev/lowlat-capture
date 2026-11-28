"""PC-side phase hold for MS2131 cards in the lowlat-probe loopback (FW3, volatile only).

Reads the live latency that `lowlat-probe run --live FILE` appends every 0.5 s and steers the
card's output vtotal (XDATA 0xF624/25 + strobe 0xF620) so the latency stays near --target:
  latency above target + band -> vtotal 1124 (output slightly faster, latency falls)
  latency below target - band -> vtotal 1126 (output slightly slower, latency rises)
  otherwise                   -> vtotal 1125 (stock)
The Timer 1 trim streak counters (0x1C42, 0x1C45) are held at 0. The script never reads the card
during the run (heavy HID polling disturbs the stock rate loop) and restores vtotal 1125 at the end.

  python -I phase_hold.py --live live.txt --seconds 180 --target 37 --band 1 --log hold.log
"""
import argparse
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fw3_phase import Fw3Card, qpc_hns  # noqa: E402

STOCK = 1125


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
    ap.add_argument("--target", type=float, default=37.0)
    ap.add_argument("--band", type=float, default=1.0)
    ap.add_argument("--step", type=int, default=1, help="vtotal change in lines (1 or 2)")
    ap.add_argument("--log", required=True)
    a = ap.parse_args()
    if not 1 <= a.step <= 2:
        raise SystemExit("--step must be 1 or 2")

    c = Fw3Card()
    log = open(a.log, "w", encoding="ascii")
    current = STOCK
    seen = None
    try:
        end = time.time() + a.seconds
        while time.time() < end:
            c.hold_trim()
            ln = last_line(a.live)
            if ln and ln[0] != seen:
                seen = ln[0]
                med = float(ln[1])
                want = current
                if not math.isnan(med):
                    if med > a.target + a.band:
                        want = STOCK - a.step
                    elif med < a.target - a.band:
                        want = STOCK + a.step
                    else:
                        want = STOCK
                if want != current:
                    c.set_vtotal(want)
                    current = want
                log.write(f"{qpc_hns()} med={med:.2f} n={ln[2]} vtotal={current}\n")
                log.flush()
            time.sleep(0.1)
    finally:
        c.set_vtotal(STOCK)
        log.write(f"{qpc_hns()} END vtotal restored to {STOCK}\n")
        log.close()
        c.close()


if __name__ == "__main__":
    main()
