"""Build FW4 test images for the MS2131 from the verified stock flash backup (no flash access).

Python stdlib only. Never talks to the card: it only reads the backup and writes a new .bin file.

Modes:
  timestamp  FW4.1: the backup with only the build timestamp bytes 0x0C-0x0F changed. Those bytes are
             outside both checksums, so the code and both checksums stay identical.
  length     FW4.1b: the genlock routine appended (new code length, checksums moved) but the hook
             NOT installed, so only stock code runs; a boot failure here can only be the loader or
             the checksums.
  genlock    FW4.2: hook at main-loop address 0x5110 (lcall 0xb525 -> lcall GENLOCK) plus the
             genlock routine appended after the stock code (0xf4c7). Disabled by default; enabled
             by writing 0xA5 to XDATA 0x5C00 over HID (volatile).
  genlock-on FW4.4: as genlock, plus auto-init: without the magic (every power-up) the routine
             writes FW44_DEFAULTS (the FW4.3 result) itself, so the genlock is on by default.
             The host turns it off with 0x00 at 0x5C00 (volatile) and retunes with
             host_block_live().
  genlock-sb FW4.5c: as genlock-on with FW45_DEFAULTS, plus the single buffer: after SBLOCK
             readings in control (with LOCKTOL 0xFFFF every reading counts, so ~2 s after the
             stream starts, before the phase is on target), frame-memory window W1 is pointed at
             W0, and given back when control ends for ~128 ms (or SBMODE 0 / a broken magic). --variant fw45b builds the superseded
             FW4.5b defaults.
  listing    print the genlock routine's disassembly and the XDATA state layout.

Usage: python -I patch_genlock.py timestamp|length|genlock|genlock-on|genlock-sb|listing [--backup PATH] [--out PATH]

Image format (see flash_backup.info): 0x30-byte header (3C C3, code length BE at 2..3, build
timestamp at 0x0C..0x0F), code, then header checksum (BE16) and code checksum (BE16). Header
checksum = sum of header bytes 2..0x2F except 0x0C..0x0F; code checksum = sum of code bytes.
"""
import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
BACKUP = os.path.join(REPO, "fw-backup", "ms2131_stock_2026-11-28.bin")
STOCK_SHA256 = "22c054b0cd8635267b654287e861d0f5abee19e323b51ef964b28170545eba9b"
HEADER_LEN = 0x30
STOCK_CODE_LEN = 0xF4C7
MAX_CODE_LEN = 0xFBA0          # largest vendor build seen; danilobreda's patched images stay below
FW41_TIMESTAMP = bytes([0x1A, 0x0B, 0x1C, 0x01])  # 26-11-28 01 (stock: 19 04 09 10 = 25-04-09 16)

HOOK_ADDR = 0x5110             # main loop: 12 b5 25  lcall 0xb525 (last call of each pass)
HOOK_STOCK = bytes([0x12, 0xB5, 0x25])
B525 = 0xB525

# ---------------------------------------------------------------- XDATA state (0x5C00-0x5C7F)
# Verified as plain RAM, unreferenced by the stock code and not aliased (FW4.0). Power-on content is
# random. FW4.2: the routine never initializes it; the host writes the whole block over HID
# (host_block()) and the 8-byte magic last; without the magic the routine writes nothing at all.
# FW4.4 (genlock-on): without the magic the routine writes FW44_DEFAULTS itself (auto-init).
# All 16-bit values big-endian.
S = 0x5C00
EN = S + 0x00        # 0xA5 = enabled; anything else = disabled (base restored once if we steered)
TARGET = S + 0x04    # target phase, main-loop passes from input edge to output edge
DEAD = S + 0x06      # dead band (passes); default 0xFFFF = never steer
HALF = S + 0x08      # half an input period (passes): errors below are "late", above "early"
PERIOD = S + 0x0A    # input period (passes), for the phase wrap
MAXGAP = S + 0x0C    # no input edge for this many passes -> reading ignored; no output edge -> off
STEP = S + 0x0E      # htotal step (pixels), masked to 0..7
STROBE_MODE = S + 0x0F  # 1: strobe 0xF620 after a write (only when bit 0 is clear); 0: no strobe,
                        # the stock watchdog 0x993B re-strobes periodically (as for the stock trim)
LASTIN = S + 0x10    # last 0xE160 bit 0
LASTOUT = S + 0x11   # last 0xF1AC value
INCNT = S + 0x12     # passes since the last input edge (saturates at 0xFFFF)
OUTCNT = S + 0x14    # passes since the last output edge (saturates)
ACTIVE = S + 0x16    # 1 while htotal is under genlock control
CURH = S + 0x17      # last htotal written (log only)
PHASE = S + 0x19     # last phase reading
D = S + 0x1B         # (phase - target) mod period
INPER = S + 0x1D     # last measured input period (passes between input edges)
LOGIDX = S + 0x1F    # next log slot 0..31
NOUT = S + 0x20      # output edges seen while enabled (wraps)
NIGN = S + 0x22      # readings ignored (no recent input edge)
NWR = S + 0x24       # htotal writes
DECIDE = S + 0x26    # last decision: 0 base, 1 faster (base-step), 2 slower (base+step)
TMP = S + 0x28       # scratch 16-bit
PENDING = S + 0x2A   # 1: htotal written, strobe still to do (F620 bit 0 was set)
# FW4.5 single buffer (only used by the sb=True routine; zero in FW4.2/FW4.4 blocks)
SBMODE = S + 0x2B    # 1: single buffer (W1 = W0) once locked; 0: double buffer (stock)
LOCKCNT = S + 0x2C   # lock count: +1 per reading within LOCKTOL, -FAR_PENALTY per farther one
SBLOCK = S + 0x2D    # LOCKCNT needed before the single buffer is switched on
LOCKTOL = S + 0x2E   # a steering reading farther than this (passes) counts as far (0xFFFF: never)
NSBON = S + 0x38     # single-buffer switch-ons (wraps), for the host to see toggling
OFFCNT = S + 0x3A    # passes out of control in a row (saturates)
RELGAP = S + 0x3C    # OFFCNT needed before the single buffer is given back
FAR_PENALTY = 8      # LOCKCNT lost per far reading (a near one adds 1)
MAGIC = S + 0x30     # 'G' 'L' 'K' VERSION, then the four complements (8 bytes)
LOG = S + 0x40       # 32 x 16-bit phase readings (ring)
STATE_END = S + 0x80
VERSION = 2
MAGIC_BYTES = bytes([ord("G"), ord("L"), ord("K"), VERSION])
MAGIC_BYTES += bytes(b ^ 0xFF for b in MAGIC_BYTES)

# Hardware / stock variables
E160 = 0xE160        # bit 0 toggles per HDMI input frame (hardware)
F1AC = 0xF1AC        # += 0x68 per output frame (hardware)
HT_LO, HT_HI, STROBE = 0xF622, 0xF623, 0xF620   # output htotal (LE), load strobe
BASE = 0x1BC1        # stock htotal base (BE16, 2370 at 1080p60)
STREAK_LO, STREAK_HI = 0x1C42, 0x1C45           # Timer 1 trim streak counters
IN_W, IN_H, IN_RATE = 0x22B8, 0x22BA, 0x22EE    # input record: width, height (BE16), rate*100
# Frame-memory window W1 (3-byte little-endian word addresses). Stock 1080p: start 0x100000, end
# 0x1FFFFF; W0 is 0x000000-0x0FFFFF. Single buffer = W1 over W0: only the top bytes change.
W1S, W1E = 0xF594, 0xF587
W1S_TOP, W1E_TOP = W1S + 2, W1E + 2
IRAM_FMT, IRAM_FPS = 0x30, 0x32                  # UVC format (2 = YUY2), requested fps
ACC, B, PSW, DPL, DPH = 0xE0, 0xF0, 0xD0, 0x82, 0x83
BIT_ET1, BIT_F0 = 0xAB, 0xD5   # IE.3 (Timer 1 interrupt enable), PSW.5 (user flag, saved by push PSW)

# Every XDATA address the routine may write. The simulator enforces this list.
WRITABLE = set(range(S, STATE_END)) | {HT_LO, HT_HI, STROBE, STREAK_LO, STREAK_HI}
WRITABLE_SB = WRITABLE | {W1S_TOP, W1E_TOP}   # FW4.5 only


# ---------------------------------------------------------------- tiny 8051 assembler
class Asm:
    """Fixed-size encodings only; labels resolved in a second pass. Branch range is checked."""

    def __init__(self, org):
        self.org = org
        self.buf = bytearray()
        self.labels = {}
        self.fix = []  # (offset, kind, label, insn_end)
        self.n = 0

    def pc(self):
        return self.org + len(self.buf)

    def label(self, name):
        if name in self.labels:
            raise ValueError(f"label {name} defined twice")
        self.labels[name] = self.pc()

    def new(self, stem):
        self.n += 1
        return f"{stem}_{self.n}"

    def emit(self, *b):
        self.buf += bytes(b)

    def _rel(self, opbytes, label):
        self.emit(*opbytes, 0)
        self.fix.append((len(self.buf) - 1, "rel", label, len(self.buf)))

    def _abs(self, op, target):
        if isinstance(target, int):
            self.emit(op, target >> 8, target & 0xFF)
        else:
            self.emit(op, 0, 0)
            self.fix.append((len(self.buf) - 2, "abs", target, None))

    # instructions
    def mov_dptr(self, v): self.emit(0x90, v >> 8, v & 0xFF)
    def movx_a(self): self.emit(0xE0)          # MOVX A,@DPTR
    def movx_st(self): self.emit(0xF0)         # MOVX @DPTR,A
    def mov_a_imm(self, v): self.emit(0x74, v & 0xFF)
    def mov_a_dir(self, d): self.emit(0xE5, d)
    def mov_dir_a(self, d): self.emit(0xF5, d)
    def mov_dir_imm(self, d, v): self.emit(0x75, d, v & 0xFF)
    def mov_dir_dir(self, dst, src): self.emit(0x85, src, dst)
    def clr_a(self): self.emit(0xE4)
    def clr_c(self): self.emit(0xC3)
    def inc_a(self): self.emit(0x04)
    def inc_dptr(self): self.emit(0xA3)
    def rl_a(self): self.emit(0x23)
    def add_imm(self, v): self.emit(0x24, v & 0xFF)
    def add_dir(self, d): self.emit(0x25, d)
    def addc_imm(self, v): self.emit(0x34, v & 0xFF)
    def addc_dir(self, d): self.emit(0x35, d)
    def subb_imm(self, v): self.emit(0x94, v & 0xFF)
    def subb_dir(self, d): self.emit(0x95, d)
    def anl_imm(self, v): self.emit(0x54, v & 0xFF)
    def orl_dir(self, d): self.emit(0x45, d)
    def xrl_dir(self, d): self.emit(0x65, d)
    def mov_c_bit(self, b): self.emit(0xA2, b)
    def mov_bit_c(self, b): self.emit(0x92, b)
    def clr_bit(self, b): self.emit(0xC2, b)
    def push(self, d): self.emit(0xC0, d)
    def pop(self, d): self.emit(0xD0, d)
    def ljmp(self, t): self._abs(0x02, t)
    def jz(self, l): self._rel((0x60,), l)
    def jnz(self, l): self._rel((0x70,), l)
    def jc(self, l): self._rel((0x40,), l)
    def jnc(self, l): self._rel((0x50,), l)
    def sjmp(self, l): self._rel((0x80,), l)
    def cjne_imm(self, v, l): self._rel((0xB4, v & 0xFF), l)

    def far(self, branch, label):
        """Conditional jump with any range: inverse short branch over an LJMP."""
        inverse = {"jz": self.jnz, "jnz": self.jz, "jc": self.jnc, "jnc": self.jc}[branch]
        skip = self.new("far")
        inverse(skip)
        self.ljmp(label)
        self.label(skip)

    def assemble(self):
        out = bytearray(self.buf)
        for off, kind, label, end in self.fix:
            t = self.labels[label]
            if kind == "abs":
                out[off], out[off + 1] = t >> 8, t & 0xFF
            else:
                d = t - (self.org + end)
                if not -128 <= d <= 127:
                    raise ValueError(f"branch at {self.org + end - 2:#06x} to {label} out of range ({d})")
                out[off] = d & 0xFF
        return bytes(out)

    # ---- macros on XDATA variables (use only A, B, DPTR, PSW flags)
    def ld(self, addr):
        self.mov_dptr(addr)
        self.movx_a()

    def st(self, addr):
        self.mov_dptr(addr)
        self.movx_st()

    def st_imm(self, addr, v):
        self.mov_a_imm(v)
        self.st(addr)

    def ld_b(self, addr):  # B = [addr]
        self.ld(addr)
        self.mov_dir_a(B)

    def sub16(self, dst, x, y):
        """[dst] = [x] - [y] (dst None: compare only). Afterwards C = 1 iff x < y (unsigned)."""
        self.ld_b(y + 1)
        self.ld(x + 1)
        self.clr_c()
        self.subb_dir(B)
        if dst is not None:
            self.st(dst + 1)
        self.ld_b(y)
        self.ld(x)
        self.subb_dir(B)       # MOV/MOVX/MOV DPTR leave C alone
        if dst is not None:
            self.st(dst)

    def add16(self, dst, x, y):
        self.ld_b(y + 1)
        self.ld(x + 1)
        self.add_dir(B)
        self.st(dst + 1)
        self.ld_b(y)
        self.ld(x)
        self.addc_dir(B)
        self.st(dst)

    def copy16(self, dst, src):
        for k in (0, 1):
            self.ld(src + k)
            self.st(dst + k)

    def zero16(self, dst):
        self.clr_a()
        self.st(dst)
        self.inc_dptr()
        self.movx_st()

    def inc16(self, addr, saturate):
        done = self.new("inc")
        self.ld(addr + 1)
        self.add_imm(1)
        self.mov_dir_a(B)
        self.ld(addr)
        self.addc_imm(0)
        if saturate:
            self.jc(done)      # was 0xFFFF: keep it
        self.movx_st()         # DPTR still = addr
        self.mov_a_dir(B)
        self.inc_dptr()
        self.movx_st()
        self.label(done)


def far_reading(a, dist):
    """FW4.5, on a steering reading: within LOCKTOL of the target it counts as locked (at 59.94 Hz
    the loop steers nearly every frame, so in-band readings alone would never add up); farther
    away it takes FAR_PENALTY off LOCKCNT (floor 0), so a lone outlier reading (seen on the
    hardware) does not end the single buffer, but a real loss of lock does within ~0.5 s. With
    the FW4.5c LOCKTOL 0xFFFF no reading is far: LOCKCNT only counts up."""
    near = a.new("near")
    done = a.new("lockdone")
    floor = a.new("lockfloor")
    a.sub16(None, LOCKTOL, dist)                # C = LOCKTOL < distance
    a.jnc(near)
    a.ld(LOCKCNT)
    a.clr_c()
    a.subb_imm(FAR_PENALTY)
    a.jnc(floor)
    a.clr_a()
    a.label(floor)
    a.movx_st()                                 # DPTR still = LOCKCNT
    a.sjmp(done)
    a.label(near)
    lock_count_up(a)
    a.label(done)


def lock_count_up(a):
    """LOCKCNT += 1, saturating at 255."""
    sat = a.new("locksat")
    a.ld(LOCKCNT)
    a.inc_a()
    a.jz(sat)
    a.movx_st()
    a.label(sat)


def sb_release(a, tag):
    """W1 back to 0x100000-0x1FFFFF, only if it holds exactly our single-buffer values (start
    00 00 00, end FF FF 0F; top bytes first, the common case leaves after one read). End first,
    so start <= end after each write."""
    done = f"sbrel_{tag}"
    for addr, v in ((W1S_TOP, 0x00), (W1E_TOP, 0x0F), (W1S, 0x00), (W1S + 1, 0x00),
                    (W1E, 0xFF), (W1E + 1, 0xFF)):
        a.ld(addr)
        if v == 0:
            a.jnz(done)
        else:
            a.cjne_imm(v, done)
    a.st_imm(W1E_TOP, 0x1F)
    a.st_imm(W1S_TOP, 0x10)
    a.label(done)


def sb_active(a):
    """FW4.5, once per output frame while in control: SBMODE 0 -> release; single -> keep while
    LOCKCNT > 0 (far readings take it down), release at 0; double -> switch on when LOCKCNT
    >= max(SBLOCK, 1) and W1 holds the stock 1080p values (start 00 00 10, end FF FF 1F). Start
    first, so start <= end after each write. NSBON counts the switch-ons."""
    a.ld(SBMODE)
    a.far("jz", "sb_off")
    a.ld(W1S_TOP)
    a.jnz("sb_check")
    a.ld(W1E_TOP)
    a.cjne_imm(0x0F, "sb_check")
    a.ld(LOCKCNT)                               # single buffer now: kept while LOCKCNT > 0
    a.far("jz", "sb_off")
    a.ljmp("sb_done")
    a.label("sb_check")
    a.ld(LOCKCNT)
    a.far("jz", "sb_done")                      # never on an unlocked count, even with SBLOCK 0
    a.ld_b(SBLOCK)
    a.ld(LOCKCNT)
    a.clr_c()
    a.subb_dir(B)                               # C = LOCKCNT < SBLOCK
    a.far("jc", "sb_done")
    for addr, v in ((W1S, 0x00), (W1S + 1, 0x00), (W1S_TOP, 0x10),
                    (W1E, 0xFF), (W1E + 1, 0xFF), (W1E_TOP, 0x1F)):
        a.ld(addr)
        a.cjne_imm(v, "sb_done_n")
    a.clr_a()
    a.st(W1S_TOP)
    a.st_imm(W1E_TOP, 0x0F)
    a.inc16(NSBON, saturate=False)
    a.label("sb_done_n")
    a.ljmp("sb_done")
    a.label("sb_off")
    sb_release(a, "active")
    a.label("sb_done")


def build_routine(org, defaults=None, sb=False):
    """Assemble the genlock routine at code address org. Returns (bytes, labels).

    sb: FW4.5 single buffer. While the genlock is in control and LOCKCNT >= SBLOCK, point
    W1 at W0 so the reader trails the writer in one buffer; give W1 back when LOCKCNT falls to 0,
    after RELGAP passes out of control, with SBMODE 0 or a broken magic. sb=False emits exactly the
    FW4.2/FW4.4 bytes. Only the auto-init values change with defaults; its length (and so the exit
    address the earlier LJMPs use) can differ by a byte, e.g. FW4.5b vs FW4.5c.

    defaults: None (FW4.2: without the host-written magic the routine writes nothing) or a dict of
    host_block() keyword arguments (FW4.4 auto-init: without the magic, e.g. after power-up, the
    routine writes that block itself, magic last, and leaves; control starts on the next pass)."""
    a = Asm(org)
    a.label("genlock")
    # Runs before 0xb525 each main-loop pass and ends in a tail jump to it, so 0xb525 runs at the
    # stock stack depth. Uses A, B, DPTR and PSW flags (F0 as scratch); never writes IRAM or R0-R7;
    # never touches EA; clears ET1 (IE.3) around the htotal LO/HI writes (0xf819-0xf831) and
    # restores it from PSW.F0.
    a.push(B)
    a.push(PSW)

    # -- the block must hold the 8-byte magic (power-on RAM is random). Without it: FW4.2 leaves at
    #    once and writes nothing; FW4.4 writes its defaults (autoinit) and leaves.
    a.mov_dptr(MAGIC)
    for k, v in enumerate(MAGIC_BYTES):
        if k:
            a.inc_dptr()
        a.movx_a()
        a.cjne_imm(v, "exit_m")
    a.sjmp("strobe_pending")
    a.label("exit_m")
    a.ljmp("autoinit" if defaults is not None else "exit")

    # -- a strobe left from an earlier pass (0xF620 bit 0 was still set then)
    a.label("strobe_pending")
    a.ld(PENDING)
    a.jz("check")
    a.ld(STROBE)
    a.anl_imm(1)
    a.jnz("check")                              # previous load still not consumed: wait
    a.st_imm(STROBE, 1)
    a.clr_a()
    a.st(PENDING)

    # -- conditions: enabled, YUY2 at 60 fps requested, 1920x1080 input at ~60 Hz, sane base
    a.label("check")
    a.ld(EN)
    a.cjne_imm(0xA5, "off_n1")
    a.mov_a_dir(IRAM_FPS)
    a.cjne_imm(60, "off_n1")
    a.mov_a_dir(IRAM_FMT)
    a.cjne_imm(2, "off_n1")
    for addr, v in ((IN_W, 0x07), (IN_W + 1, 0x80), (IN_H, 0x04), (IN_H + 1, 0x38),
                    (IN_RATE, 0x17),           # rate*100 in 0x1700-0x17FF = 58.88-61.43 Hz
                    (BASE, 0x09)):             # base htotal 2304-2559 (stock 2370)
        a.ld(addr)
        a.cjne_imm(v, "off_n1")
    a.sjmp("active")
    a.label("off_n1")
    a.ljmp("off")

    # -- pass counters and input edge
    a.label("active")
    a.inc16(INCNT, saturate=True)
    a.inc16(OUTCNT, saturate=True)
    a.ld(E160)
    a.anl_imm(1)
    a.mov_dir_a(B)
    a.ld(LASTIN)
    a.xrl_dir(B)
    a.jz("no_in")
    a.mov_a_dir(B)
    a.movx_st()                                 # DPTR = LASTIN
    a.copy16(INPER, INCNT)
    a.zero16(INCNT)
    a.label("no_in")

    # -- output edge?
    a.ld(F1AC)
    a.mov_dir_a(B)
    a.ld(LASTOUT)
    a.xrl_dir(B)
    a.jnz("out_edge")
    a.sub16(None, MAXGAP, OUTCNT)               # C = MAXGAP < OUTCNT: stream stopped
    a.jnc("exit_n1")
    a.ljmp("off")
    a.label("exit_n1")
    a.ljmp("exit")

    a.label("out_edge")
    a.mov_a_dir(B)
    a.movx_st()                                 # DPTR = LASTOUT
    a.zero16(OUTCNT)
    if sb:
        a.zero16(OFFCNT)                        # a real output frame: back in control
    a.inc16(NOUT, saturate=False)
    a.clr_a()                                   # hold the stock Timer 1 trim off
    a.st(STREAK_LO)
    a.st(STREAK_HI)
    a.sub16(None, MAXGAP, INCNT)                # C = MAXGAP < INCNT: no recent input edge
    a.jnc("reading")
    a.inc16(NIGN, saturate=False)
    a.ljmp("set_base")

    # -- phase reading, log, error modulo the input period
    a.label("reading")
    a.copy16(PHASE, INCNT)
    a.ld(LOGIDX)
    a.anl_imm(0x1F)
    a.rl_a()
    a.add_imm(LOG & 0xFF)
    a.mov_dir_a(B)                              # B = log slot low byte
    a.ld(PHASE)
    a.mov_dir_dir(DPL, B)
    a.mov_dir_imm(DPH, LOG >> 8)
    a.movx_st()
    a.ld(PHASE + 1)
    a.mov_dir_dir(DPL, B)
    a.mov_dir_imm(DPH, LOG >> 8)
    a.inc_dptr()
    a.movx_st()
    a.ld(LOGIDX)
    a.inc_a()
    a.anl_imm(0x1F)
    a.movx_st()

    a.sub16(D, PHASE, TARGET)
    a.jnc("d_pos")
    a.add16(D, D, PERIOD)                       # negative: wrap up
    a.label("d_pos")
    a.sub16(TMP, D, PERIOD)
    a.jc("d_ok")
    a.copy16(D, TMP)                            # >= period: wrap down
    a.label("d_ok")

    # -- decide: inside the dead band on either side -> base; late -> faster; early -> slower
    band = "in_band" if sb else "set_base"
    a.sub16(None, DEAD, D)                      # C = DEAD < D
    a.far("jnc", band)
    a.sub16(TMP, PERIOD, D)                     # distance to the next target (early side)
    a.sub16(None, DEAD, TMP)
    a.far("jnc", band)
    a.sub16(None, D, HALF)                      # C = D < HALF: output late
    a.jc("set_fast")

    to_apply = a.ljmp if sb else a.sjmp

    a.label("set_slow")                         # TMP = base + step
    a.st_imm(DECIDE, 2)
    if sb:
        far_reading(a, TMP)                     # early side: distance = PERIOD - D (in TMP)
    a.ld(STEP)
    a.anl_imm(0x07)
    a.mov_dir_a(B)
    a.ld(BASE + 1)
    a.add_dir(B)
    a.st(TMP + 1)
    a.ld(BASE)
    a.addc_imm(0)
    a.st(TMP)
    to_apply("apply")

    a.label("set_fast")                         # TMP = base - step
    a.st_imm(DECIDE, 1)
    if sb:
        far_reading(a, D)                       # late side: distance = D
    a.ld(STEP)
    a.anl_imm(0x07)
    a.mov_dir_a(B)
    a.ld(BASE + 1)
    a.clr_c()
    a.subb_dir(B)
    a.st(TMP + 1)
    a.ld(BASE)
    a.subb_imm(0)
    a.st(TMP)
    to_apply("apply")

    if sb:
        a.label("in_band")
        lock_count_up(a)

    a.label("set_base")
    a.st_imm(DECIDE, 0)
    a.copy16(TMP, BASE)

    # -- write htotal only when it differs from the live register (stock code may change it too)
    a.label("apply")
    a.st_imm(ACTIVE, 1)
    if sb:
        sb_active(a)
        a.ljmp("compare")
    else:
        a.sjmp("compare")

    # -- leaving control: put the base back once
    a.label("off")
    if sb:
        # Out of control for RELGAP passes in a row (~128 ms) before W1 goes back and the lock
        # count restarts: one late output edge or a transient mode-check failure (seen on the
        # hardware every few seconds in single-buffer mode) must not end the single buffer.
        a.inc16(OFFCNT, saturate=True)
        a.sub16(None, OFFCNT, RELGAP)           # C = OFFCNT < RELGAP
        a.far("jc", "off_keep")
        sb_release(a, "off")
        a.clr_a()
        a.st(LOCKCNT)
        a.label("off_keep")
    a.ld(ACTIVE)
    a.far("jz", "exit")
    a.clr_a()
    a.movx_st()                                 # ACTIVE = 0
    a.copy16(TMP, BASE)
    a.label("compare")
    a.ld_b(HT_HI)
    a.ld(TMP)
    a.xrl_dir(B)
    a.jnz("write_ht")
    a.ld_b(HT_LO)
    a.ld(TMP + 1)
    a.xrl_dir(B)
    a.far("jz", "exit")
    a.label("write_ht")
    a.copy16(CURH, TMP)
    a.inc16(NWR, saturate=False)
    a.mov_c_bit(BIT_ET1)                        # keep the Timer 1 trim ISR (also writes 0xF622/23)
    a.mov_bit_c(BIT_F0)                         # out of the LO/HI pair; F0 is restored by pop PSW
    a.clr_bit(BIT_ET1)
    a.ld(TMP + 1)
    a.st(HT_LO)
    a.ld(TMP)
    a.st(HT_HI)
    a.mov_c_bit(BIT_F0)
    a.mov_bit_c(BIT_ET1)
    a.ld(STROBE_MODE)
    a.far("jz", "exit")
    a.ld(STROBE)
    a.anl_imm(1)
    a.jz("do_strobe")
    a.st_imm(PENDING, 1)                        # still loading the previous value: next pass
    a.ljmp("exit")
    a.label("do_strobe")
    a.st_imm(STROBE, 1)

    if defaults is not None:
        a.ljmp("exit")
        # -- FW4.4 auto-init: the host_block() writes (minus its first "break the magic"), straight
        #    line, ascending, magic last. Writes only the state block; leaves at once.
        a.label("autoinit")
        if sb:
            sb_release(a, "autoinit")           # magic broken: no lock any more, W1 back first
        dptr = acc = None
        for addr, v in host_block(**defaults)[1:]:
            if dptr is not None and addr == dptr + 1:
                a.inc_dptr()
            elif addr != dptr:
                a.mov_dptr(addr)
            if v != acc:
                if v == 0:
                    a.clr_a()
                else:
                    a.mov_a_imm(v)
            a.movx_st()
            dptr, acc = addr, v

    a.label("exit")
    a.pop(PSW)
    a.pop(B)
    a.ljmp(B525)
    return a.assemble(), dict(a.labels)


def host_block(target, dead, half, period, maxgap, step, strobe_mode=0, enable=False,
               sbmode=0, sblock=0, locktol=0, relgap=0):
    """XDATA writes (addr, value) that initialize the state block over HID, in a safe order:
    break the magic first, write parameters and zeroed state, then the magic (complements first)."""
    w = [(MAGIC, 0x00)]
    block = bytearray(STATE_END - S)
    for addr, v in ((TARGET, target), (DEAD, dead), (HALF, half), (PERIOD, period), (MAXGAP, maxgap)):
        block[addr - S], block[addr - S + 1] = v >> 8, v & 0xFF
    block[STEP - S] = step & 7
    block[STROBE_MODE - S] = strobe_mode
    block[SBMODE - S] = sbmode
    block[SBLOCK - S] = sblock
    block[LOCKTOL - S], block[LOCKTOL - S + 1] = locktol >> 8, locktol & 0xFF
    block[RELGAP - S], block[RELGAP - S + 1] = relgap >> 8, relgap & 0xFF
    block[EN - S] = 0xA5 if enable else 0
    for i, v in enumerate(block):
        if not MAGIC <= S + i < MAGIC + 8:
            w.append((S + i, v))
    order = list(range(4, 8)) + list(range(1, 4)) + [0]
    w += [(MAGIC + k, MAGIC_BYTES[k]) for k in order]
    return w


def host_block_live(target, dead, half, period, maxgap, step, strobe_mode=0, enable=False,
                    sbmode=0, sblock=0, locktol=0, relgap=0):
    """Writes that change the parameters while the magic is in place (FW4.2 after an init, FW4.4
    always): disable first, write parameters and zeroed state, the enable byte last. The magic is
    never broken, so a FW4.4 routine does not re-init with its defaults in the middle."""
    full = host_block(target, dead, half, period, maxgap, step, strobe_mode, enable,
                      sbmode, sblock, locktol, relgap)
    body = [(addr, v) for addr, v in full if not MAGIC <= addr < MAGIC + 8 and addr != EN]
    return [(EN, 0x00)] + body + [(EN, 0xA5 if enable else 0x00)]


# FW4.3 result (docs/evidence/fw4-3-genlock-tuning-2026-11-28.md, one 3-minute gate run): 133
# passes per input frame at 1080p60; loopback mean 35.98 ms, 0 slips/min. Baked into the FW4.4 image.
FW44_DEFAULTS = dict(target=17, dead=4, half=66, period=133, maxgap=140, step=3, strobe_mode=0,
                     enable=True)

# FW4.5b (written 2026-11-28, superseded): single buffer at target 30 after 120 readings within 16
# passes (2 ms) of the target; a far reading takes 8 off the count, the single buffer goes back at
# 0 or after 1024 passes out of control. On the hardware it still toggled (~1.7 switch-ons/min):
# after the card's occasional late frame the phase really moves, the readings stay far for a few
# seconds and the release costs 5-11 s of double buffer (docs/evidence/fw4-5-single-buffer-*.md).
FW45B_DEFAULTS = dict(FW44_DEFAULTS, target=30, sbmode=1, sblock=120, locktol=16, relgap=1024)

# FW4.5c: same control logic (the auto-init is 1 byte shorter), two defaults changed after volatile tests on FW4.5b. LOCKTOL 0xFFFF:
# no reading is "far", so phase readings never end the single buffer (a phase slip then shows as
# a few seconds of the previous frame, never a broken one); only 1024 passes out of control, SBMODE
# 0 or a broken magic give W1 back. Step 5 re-locks after a slip faster than step 3. Measured:
# mean 21.88 ms, p95 26.13, 1 switch-on in 3 minutes (step 3: 22.13 / 28.45).
FW45_DEFAULTS = dict(FW45B_DEFAULTS, locktol=0xFFFF, step=5)


# ---------------------------------------------------------------- image handling
def checksums(img, code_len):
    h = sum(b for i, b in enumerate(img[:HEADER_LEN]) if i >= 2 and not 0x0C <= i <= 0x0F) & 0xFFFF
    c = sum(img[HEADER_LEN:HEADER_LEN + code_len]) & 0xFFFF
    return h, c


def verify(img):
    """Re-check an image the way flash_backup.info does. Returns code length; raises on error."""
    if img[0:2] != b"\x3c\xc3":
        raise ValueError("3C C3 signature missing")
    code_len = (img[2] << 8) | img[3]
    if code_len > MAX_CODE_LEN:
        raise ValueError(f"code length {code_len:#x} > {MAX_CODE_LEN:#x}")
    end = HEADER_LEN + code_len
    h, c = checksums(img, code_len)
    if (img[end] << 8 | img[end + 1]) != h or (img[end + 2] << 8 | img[end + 3]) != c:
        raise ValueError("checksum mismatch")
    if len(img) != 0x10000:
        raise ValueError("image is not 64 KB")
    return code_len


def load_backup(path):
    data = open(path, "rb").read()
    sha = hashlib.sha256(data).hexdigest()
    if sha != STOCK_SHA256:
        raise SystemExit(f"{path}: SHA-256 {sha} is not the verified stock backup; refusing")
    if verify(data) != STOCK_CODE_LEN:
        raise SystemExit("unexpected stock code length")
    return data


def build_timestamp(stock):
    img = bytearray(stock)
    img[0x0C:0x10] = FW41_TIMESTAMP
    verify(img)
    diff = [i for i in range(len(img)) if img[i] != stock[i]]
    assert diff and all(0x0C <= i <= 0x0F for i in diff), diff
    return bytes(img)


def build_genlock(stock, hook=True, defaults=None, sb=False):
    """FW4.2 image (hook=True) or FW4.1b (hook=False: routine appended, new code length and moved
    checksums, but the stock code never jumps to it); defaults=FW44_DEFAULTS gives FW4.4 (genlock
    on after every power-up, see build_routine)."""
    org = STOCK_CODE_LEN
    routine, labels = build_routine(org, defaults, sb)
    code = bytearray(stock[HEADER_LEN:HEADER_LEN + STOCK_CODE_LEN])
    if code[HOOK_ADDR:HOOK_ADDR + 3] != HOOK_STOCK:
        raise SystemExit("hook site does not hold lcall 0xb525")
    entry = labels["genlock"]
    if hook:
        code[HOOK_ADDR:HOOK_ADDR + 3] = bytes([0x12, entry >> 8, entry & 0xFF])
    code += routine
    code_len = len(code)
    if code_len > MAX_CODE_LEN:
        raise SystemExit(f"code length {code_len:#x} exceeds {MAX_CODE_LEN:#x}")
    img = bytearray(b"\xff" * 0x10000)
    img[:HEADER_LEN] = stock[:HEADER_LEN]
    img[2], img[3] = code_len >> 8, code_len & 0xFF
    img[HEADER_LEN:HEADER_LEN + code_len] = code
    h, c = checksums(img, code_len)
    end = HEADER_LEN + code_len
    img[end:end + 4] = bytes([h >> 8, h & 0xFF, c >> 8, c & 0xFF])
    verify(img)
    # Only the hook, the length field and the area after the stock code may differ.
    stock_end = HEADER_LEN + STOCK_CODE_LEN
    for i in range(stock_end):
        if img[i] != stock[i] and not (i in (2, 3) or HEADER_LEN + HOOK_ADDR <= i < HEADER_LEN + HOOK_ADDR + 3):
            raise AssertionError(f"unexpected change at file offset {i:#x}")
    return bytes(img), labels


def write_out(path, img):
    if os.path.exists(path):
        raise SystemExit(f"{path} exists; refusing to overwrite")
    with open(path, "xb") as f:
        f.write(img)
    print(f"wrote {path}")
    print("sha256", hashlib.sha256(img).hexdigest())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=["timestamp", "length", "genlock", "genlock-on", "genlock-sb",
                                     "listing"])
    ap.add_argument("--backup", default=BACKUP)
    ap.add_argument("--out")
    ap.add_argument("--variant", choices=["fw42", "fw44", "fw45b", "fw45"], default=None,
                    help="listing: which routine to print (default fw42); genlock-sb: fw45b builds "
                         "the superseded FW4.5b")
    a = ap.parse_args()
    stock = load_backup(a.backup)
    if a.mode == "listing":
        sys.path.insert(0, HERE)
        from sim8051 import disasm
        kw = {"fw42": {}, "fw44": dict(defaults=FW44_DEFAULTS),
              "fw45b": dict(defaults=FW45B_DEFAULTS, sb=True),
              "fw45": dict(defaults=FW45_DEFAULTS, sb=True)}[a.variant or "fw42"]
        img, labels = build_genlock(stock, **kw)
        code_len = verify(img)
        code = img[HEADER_LEN:HEADER_LEN + code_len]
        names = {v: k for k, v in labels.items()}
        for line in disasm(code, STOCK_CODE_LEN, code_len).splitlines():
            addr = int(line[:4], 16)
            if addr in names:
                print(f"{names[addr]}:")
            print("   ", line)
        print(f"routine {code_len - STOCK_CODE_LEN} bytes at {STOCK_CODE_LEN:#x}, code length {code_len:#x}")
        return
    if a.mode == "timestamp":
        img = build_timestamp(stock)
        out = a.out or os.path.join(REPO, "fw-backup", "ms2131_fw41_timestamp.bin")
    elif a.mode == "length":
        img, labels = build_genlock(stock, hook=False)
        out = a.out or os.path.join(REPO, "fw-backup", f"ms2131_fw41b_length_v{VERSION}.bin")
        print(f"routine appended at {labels['genlock']:#06x} (not called), code length {verify(img):#x}")
    elif a.mode == "genlock-sb":
        old = a.variant == "fw45b"
        defaults = FW45B_DEFAULTS if old else FW45_DEFAULTS
        img, labels = build_genlock(stock, defaults=defaults, sb=True)
        name = "fw45b" if old else "fw45c"
        out = a.out or os.path.join(REPO, "fw-backup", f"ms2131_{name}_single_buffer_v{VERSION}.bin")
        print(f"genlock entry {labels['genlock']:#06x}, auto-init {labels['autoinit']:#06x}, "
              f"defaults {defaults}, code length {verify(img):#x}")
    elif a.mode == "genlock-on":
        img, labels = build_genlock(stock, defaults=FW44_DEFAULTS)
        out = a.out or os.path.join(REPO, "fw-backup", f"ms2131_fw44_genlock_on_v{VERSION}.bin")
        print(f"genlock entry {labels['genlock']:#06x}, auto-init {labels['autoinit']:#06x}, "
              f"defaults {FW44_DEFAULTS}, code length {verify(img):#x}")
    else:
        img, labels = build_genlock(stock)
        out = a.out or os.path.join(REPO, "fw-backup", f"ms2131_fw42_genlock_v{VERSION}.bin")
        print(f"genlock entry {labels['genlock']:#06x}, code length {verify(img):#x}")
    write_out(out, img)


if __name__ == "__main__":
    main()
