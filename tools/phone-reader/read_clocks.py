"""Read the two lowlat-probe millisecond clocks from a phone video (or a screenshot).

The phone films the main monitor while it shows:
  * the native clock  (`lowlat-probe counter`), drawn directly, and
  * the captured clock (`lowlat-probe gen` on the output cabled to the capture card,
    shown by the app under test).
Both clocks are 7 seven-segment digits (milliseconds, QPC) on a black panel whose size
is 10 x 3 digit widths. For every video frame where both clocks read cleanly,
delay = native - captured.

Standard library only; frames are decoded by ffmpeg (must be on PATH or given with
--ffmpeg). Usage:

    python -I read_clocks.py VIDEO [--csv out.csv] [--ffmpeg path] [--debug calib.pgm]
"""

import argparse
import json
import shutil
import statistics
import subprocess
import sys
from collections import deque

SEGMENTS = {  # a b c d e f g
    0b1111110: 0, 0b0110000: 1, 0b1101101: 2, 0b1111001: 3, 0b0110011: 4,
    0b1011011: 5, 0b1011111: 6, 0b1110000: 7, 0b1111111: 8, 0b1111011: 9,
}
DIGITS = 7
PANEL_ASPECT = 10.0 / 3.0  # (9 dw + dw) / (2 dw + dw)
INSET = 0.75  # sample this many segment thicknesses in from the measured cell edge


def probe_size(ffprobe, path):
    out = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,nb_frames", "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    s = json.loads(out)["streams"][0]
    return int(s["width"]), int(s["height"]), s.get("avg_frame_rate", "?"), s.get("nb_frames", "?")


def frames(ffmpeg, path, w, h):
    cmd = [ffmpeg, "-v", "quiet", "-i", path, "-fps_mode", "passthrough",
           "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size = w * h
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield buf
    finally:
        p.stdout.close()
        p.wait()


def otsu(img, step=4):
    hist = [0] * 256
    for v in img[::step]:
        hist[v] += 1
    total = sum(hist)
    sum_all = sum(i * c for i, c in enumerate(hist))
    best, thr, w_b, sum_b = -1.0, 128, 0, 0
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        between = w_b * w_f * (m_b - m_f) ** 2
        if between > best:
            best, thr = between, t
    return thr


def find_panels(img, w, h, scale=4):
    """Dark, roughly 10:3 rectangles, found on a downscaled copy. Returns bboxes in full pixels."""
    sw, sh = w // scale, h // scale
    small = bytes(img[(y * scale) * w + x * scale] for y in range(sh) for x in range(sw))
    thr = otsu(small, 1)
    dark = bytearray(1 if v < thr else 0 for v in small)
    seen = bytearray(sw * sh)
    panels = []
    for start in range(sw * sh):
        if not dark[start] or seen[start]:
            continue
        q = deque([start])
        seen[start] = 1
        x0 = x1 = start % sw
        y0 = y1 = start // sw
        area = 0
        while q:
            i = q.popleft()
            area += 1
            x, y = i % sw, i // sw
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for j in (i - 1 if x > 0 else -1, i + 1 if x < sw - 1 else -1, i - sw, i + sw):
                if 0 <= j < sw * sh and dark[j] and not seen[j]:
                    seen[j] = 1
                    q.append(j)
        bw, bh = x1 - x0 + 1, y1 - y0 + 1
        if bw < 20 or bh < 6:
            continue
        aspect = bw / bh
        fill = area / (bw * bh)
        # Clock panels are 10:3 (3.33); the frame-number panel under each clock is 3:1. The loose
        # lower bound lets a small panel through (blur and perspective squeeze it); pick_clocks
        # decides which panels are the clocks.
        if LOOSE_ASPECT < aspect < 3.9 and fill > 0.45:
            panels.append((area, (x0 * scale, y0 * scale, (x1 + 1) * scale, (y1 + 1) * scale), aspect, fill))
    panels.sort(reverse=True)
    return panels, thr


LOOSE_ASPECT = 2.9
STRICT_ASPECT = 3.12


def pick_clocks(panels):
    """Return (native_box, captured_box) or None.

    The captured clock is the largest strict 10:3 panel. A panel left of it whose vertical centre
    lies inside it is the native clock (lowlat-view draws its own clock there, small). Otherwise
    the two largest strict panels are used, the left one being native (lowlat-probe counter).
    """
    strict = [p for p in panels if STRICT_ASPECT < p[2]]
    if not strict:
        return None
    capt = strict[0][1]
    aligned = [p for p in panels if p[1] != capt and p[1][2] <= capt[0]
               and capt[1] <= (p[1][1] + p[1][3]) / 2 <= capt[3]]
    if aligned:
        return aligned[0][1], capt
    if len(strict) < 2:
        return None
    two = sorted([strict[0][1], strict[1][1]], key=lambda b: b[0])
    return two[0], two[1]


def digit_points(box):
    """Sample points (x, y) of the 7 segments of each digit inside a clock panel."""
    x0, y0, x1, y1 = box
    dw = (x1 - x0) / 10.0
    dh = (y1 - y0) / 3.0  # vertical digit unit (allows mild perspective squeeze)
    t = dw / 6.0
    left, top = x0 + dw / 2.0, y0 + dh / 2.0
    pts = []
    for d in range(DIGITS):
        x = left + d * (dw + dw / 3.0)
        h = 2.0 * dh
        tv = dh / 6.0
        pts.append([
            (x + dw / 2, top + tv / 2),          # a
            (x + dw - t / 2, top + h / 4),       # b
            (x + dw - t / 2, top + 3 * h / 4),   # c
            (x + dw / 2, top + h - tv / 2),      # d
            (x + t / 2, top + 3 * h / 4),        # e
            (x + t / 2, top + h / 4),            # f
            (x + dw / 2, top + h / 2),           # g
        ])
    return pts


def runs(profile, thr, min_len):
    out, start = [], None
    for i, v in enumerate(profile + [0]):
        if v >= thr and start is None:
            start = i
        elif v < thr and start is not None:
            if i - start >= min_len:
                out.append((start, i))
            start = None
    return out


def calibrate_digits(images, w, box):
    """Locate the 7 digit cells inside a panel from the union of lit pixels over many frames.

    Every segment lights up in some frame, so the union shows each digit as a full "8".
    This follows the real position of each digit, including perspective from the phone.
    Returns per-digit segment sample points, or None.
    """
    x0, y0, x1, y1 = box
    pw, ph = x1 - x0, y1 - y0
    lit = bytearray(pw * ph)
    for img in images:
        for y in range(ph):
            row = (y0 + y) * w + x0
            seg = img[row:row + pw]
            thr = 128
            base = y * pw
            for x, v in enumerate(seg):
                if v > thr:
                    lit[base + x] = 1
    # Rows and columns lit across (almost) the whole box are bright background caught by the
    # coarse panel box, not digits: clear them.
    for y in range(ph):
        if sum(lit[y * pw:(y + 1) * pw]) > 0.85 * pw:
            lit[y * pw:(y + 1) * pw] = bytes(pw)
    for x in range(pw):
        if sum(lit[y * pw + x] for y in range(ph)) > 0.85 * ph:
            for y in range(ph):
                lit[y * pw + x] = 0
    cols = [sum(lit[y * pw + x] for y in range(ph)) for x in range(pw)]
    peak = max(cols) or 1
    cells = runs(cols, max(2, peak // 8), max(3, pw // 60))
    # The panel box comes from a downscaled search and may include a sliver of the bright
    # background at its edges: drop runs touching the box edge and runs much narrower than a digit.
    cells = [c for c in cells if c[0] > 0 and c[1] < pw]
    if not cells:
        return None
    # Fast-changing neighbours can blur into one run (frame generation blends them): split a
    # run that spans k digit widths into k cells, using the typical width and gap.
    if len(cells) >= 3:
        typical = statistics.median(c[1] - c[0] for c in cells)
        gaps = [b[0] - a[1] for a, b in zip(cells, cells[1:])]
        gap = statistics.median(gaps) if gaps else typical / 3
        split = []
        for c in cells:
            k = round((c[1] - c[0] + gap) / (typical + gap))
            if k >= 2:
                step = (c[1] - c[0] + gap) / k
                for i in range(k):
                    split.append((int(c[0] + i * step), int(c[0] + i * step + step - gap)))
            else:
                split.append(c)
        cells = split
    # A digit that never changed during calibration may be a "1", which lights only its right
    # segments. So build the grid from the right: the last digit always cycles through all
    # segments, and full-width cells give the digit width and pitch.
    widest = max(c[1] - c[0] for c in cells)
    full = [c for c in cells if c[1] - c[0] >= widest * 0.7]
    if len(full) < 2:
        return None
    width = int(statistics.median(c[1] - c[0] for c in full))
    if len(cells) == DIGITS:
        # All seven found: keep their real positions; a narrow one is a "1", anchor it on the right.
        cells = [c if c[1] - c[0] >= widest * 0.7 else (c[1] - width, c[1]) for c in cells]
    else:
        steps = [b[0] - a[0] for a, b in zip(full, full[1:]) if b[0] - a[0] < 2 * width]  # neighbours
        if not steps:
            return None
        pitch = statistics.median(steps)
        right = full[-1][1]
        cells = [(int(right - (DIGITS - 1 - i) * pitch - width), int(right - (DIGITS - 1 - i) * pitch))
                 for i in range(DIGITS)]
    if cells[0][0] < 0:
        return None
    # Vertical extent from the dark panel itself, measured in the gaps between digits (where the
    # panel is dark from top to bottom). This follows a tilted panel (phone perspective); the
    # digits sit one third of the panel height... (panel = 3 units high, digit = 2 units).
    ref = images[len(images) // 2]

    def panel_span(x):
        x = min(max(int(x), 0), pw - 1)
        best, start = (0, 0, 0), None
        for y in range(ph + 1):
            dark = y < ph and ref[(y0 + y) * w + x0 + x] < 128
            if dark and start is None:
                start = y
            elif not dark and start is not None:
                if y - start > best[0]:
                    best = (y - start, start, y)
                start = None
        return best[1], best[2]

    # Measure at the two outer margins only (between digits, blended frames can leave light
    # trails) and interpolate linearly in between: perspective tilts the panel edges linearly.
    gap = max(2, (cells[1][0] - cells[0][1]) if len(cells) > 1 else 4)
    xl, xr = cells[0][0] - gap / 2.0, cells[-1][1] + gap / 2.0
    (tl, bl), (tr, br) = panel_span(xl), panel_span(xr)

    pts = []
    for (cx0, cx1) in cells:
        f = ((cx0 + cx1) / 2.0 - xl) / (xr - xl) if xr > xl else 0.5
        top, bottom = tl + (tr - tl) * f, bl + (br - bl) * f
        unit = (bottom - top) / 3.0
        if unit <= 2:
            rows = [sum(lit[y * pw + x] for x in range(cx0, cx1)) for y in range(ph)]
            rr = runs(rows, 1, max(3, ph // 20))
            if not rr:
                return None
            ry0, ry1 = rr[0][0], rr[-1][1]
        else:
            ry0, ry1 = top + unit / 2.0, top + unit / 2.0 + 2 * unit
        dw, hh = cx1 - cx0, ry1 - ry0
        # Segment thickness is a sixth of the digit width. The measured cell is slightly wider
        # than the digit (camera blur), so sample a little inside the segment centre line.
        t = max(2.0, dw / 6.0) * INSET
        tv = max(2.0, hh / 12.0) * INSET
        X, Y = x0 + cx0, y0 + ry0
        pts.append([
            (X + dw / 2, Y + tv),           # a
            (X + dw - t, Y + hh / 4),       # b
            (X + dw - t, Y + 3 * hh / 4),   # c
            (X + dw / 2, Y + hh - tv),      # d
            (X + t, Y + 3 * hh / 4),        # e
            (X + t, Y + hh / 4),            # f
            (X + dw / 2, Y + hh / 2),       # g
        ])
    return pts


def read_clock(img, w, pts):
    vals = []
    for digit in pts:
        row = []
        for (x, y) in digit:
            xi, yi = int(x), int(y)
            s = 0
            for dy in (-1, 0, 1):
                base = (yi + dy) * w
                s += img[base + xi - 1] + img[base + xi] + img[base + xi + 1]
            row.append(s / 9.0)
        vals.append(row)
    flat = [v for r in vals for v in r]
    lo, hi = min(flat), max(flat)
    if hi - lo < 40:
        return None
    thr = (lo + hi) / 2.0
    value = 0
    for i, row in enumerate(vals):
        bits = 0
        for v in row:
            bits = (bits << 1) | (1 if v > thr else 0)
        digit = SEGMENTS.get(bits)
        if digit is None and i == len(vals) - 1:
            # The phone often catches the units digit mid-change (the monitor switches frames
            # during the exposure), so its segments look half lit. It is worth 1 ms: take the
            # nearest digit pattern if it is clearly closer than the others.
            norm = [(v - lo) / (hi - lo) for v in row]
            scored = sorted(
                (sum((n - ((pattern >> (6 - k)) & 1)) ** 2 for k, n in enumerate(norm)), d)
                for pattern, d in SEGMENTS.items())
            if scored[0][0] < 1.2 and scored[1][0] - scored[0][0] > 0.15:
                digit = scored[0][1]
        if digit is None:
            return None
        value = value * 10 + digit
    return value


def write_pgm(path, img, w, h, boxes):
    out = bytearray(img)
    for (x0, y0, x1, y1) in boxes:
        for x in range(max(0, x0), min(w, x1)):
            for y in (max(0, y0), min(h - 1, y1 - 1)):
                out[y * w + x] = 255
        for y in range(max(0, y0), min(h, y1)):
            for x in (max(0, x0), min(w - 1, x1 - 1)):
                out[y * w + x] = 255
    with open(path, "wb") as f:
        f.write(b"P5\n%d %d\n255\n" % (w, h))
        f.write(out)


def pct(sorted_vals, p):
    if not sorted_vals:
        return float("nan")
    k = max(0, min(len(sorted_vals) - 1, int(round(p / 100.0 * (len(sorted_vals) - 1)))))
    return sorted_vals[k]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--csv")
    ap.add_argument("--ffmpeg", default=shutil.which("ffmpeg") or "ffmpeg")
    ap.add_argument("--calib-frame", type=int, default=5, help="frame used to locate the clocks")
    ap.add_argument("--debug", help="write the calibration frame with the found panels (PGM)")
    a = ap.parse_args()
    import os
    head, tail = os.path.split(a.ffmpeg)
    ffprobe = os.path.join(head, tail.replace("ffmpeg", "ffprobe")) if head else tail.replace("ffmpeg", "ffprobe")

    w, h, rate, count = probe_size(ffprobe, a.video)
    print(f"video: {w}x{h}, rate {rate}, frames {count}")

    # Pass 1: find the two clock panels, then the digit cells from many frames.
    calib = []
    native_box = capt_box = None
    for n, img in enumerate(frames(a.ffmpeg, a.video, w, h)):
        if n < a.calib_frame:
            continue
        if native_box is None:
            panels, thr = find_panels(img, w, h)
            picked = pick_clocks(panels)
            if picked is None:
                print(f"error: found {len(panels)} clock panel(s) in frame {n}; need both clocks in view "
                      f"(dark threshold {thr}). Use --debug to see the frame.", file=sys.stderr)
                if a.debug:
                    write_pgm(a.debug, img, w, h, [p[1] for p in panels])
                return 2
            native_box, capt_box = picked
            two = [native_box, capt_box]
            if a.debug:
                write_pgm(a.debug, img, w, h, two)
            print(f"native clock panel   {native_box}\ncaptured clock panel {capt_box}")
        if (n - a.calib_frame) % 7 == 0:
            calib.append(img)
        if len(calib) >= 60:
            break
    cal_n = calibrate_digits(calib, w, native_box)
    cal_c = calibrate_digits(calib, w, capt_box)
    print(f"digit cells located: native {'yes' if cal_n else 'no (fixed geometry)'}, "
          f"captured {'yes' if cal_c else 'no (fixed geometry)'}")
    pts_native = cal_n or digit_points(native_box)
    pts_capt = cal_c or digit_points(capt_box)
    del calib

    # Pass 2: read every frame.
    rows = []
    unread = 0
    for n, img in enumerate(frames(a.ffmpeg, a.video, w, h)):
        nat = read_clock(img, w, pts_native)
        cap = read_clock(img, w, pts_capt)
        if nat is None or cap is None:
            unread += 1
            continue
        diff = (nat - cap) % 10_000_000
        if diff > 5_000_000:
            diff -= 10_000_000
        rows.append((n, nat, cap, diff))

    # Drop misreads: keep delays within 150 ms of the median.
    if not rows:
        print("error: no frame had both clocks readable", file=sys.stderr)
        return 3
    med = statistics.median(r[3] for r in rows)
    good = [r for r in rows if abs(r[3] - med) <= 150 and r[3] >= 0]
    d = sorted(r[3] for r in good)
    print(f"frames read: {len(rows)} (+{unread} unreadable), kept {len(good)}")
    print(f"delay native - captured: median {pct(d, 50):.0f} ms, p5 {pct(d, 5):.0f}, p95 {pct(d, 95):.0f}, "
          f"min {d[0]}, max {d[-1]}, mean {statistics.mean(d):.1f} ms")
    if a.csv:
        with open(a.csv, "w", encoding="utf-8") as f:
            f.write("frame,native_ms,captured_ms,delay_ms\n")
            for r in good:
                f.write("%d,%d,%d,%d\n" % r)
        print(f"csv: {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
