"""Closed-loop simulator tests for the FW4.2 genlock routine (stdlib unittest, no card needed).

Runs the routine's real bytes (patch_genlock.build_routine) on sim8051.CPU once per simulated
main-loop pass, against a model of the card: HDMI input frames toggle 0xE160 bit 0, output frames
add 0x68 to 0xF1AC, and the output frame period follows the htotal written with strobe 0xF620.

Checks on every call: returns (bounded instruction count), tail-jumps to 0xb525 exactly once,
restores SP/B/PSW and leaves IRAM alone, writes only the allowed XDATA addresses, writes htotal only
when it changes and only within base +- step.

Usage: python -I test_genlock.py [-v]
Image tests (hook site, checksums) also run when the stock backup is present in fw-backup/.
"""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_genlock as pg  # noqa: E402
from sim8051 import CPU, Halt  # noqa: E402

BASE_H = 2370
OUT_HZ_AT_BASE = 60.0
MAX_STEPS = 5000          # far above the longest path (~400 instructions)


class Card:
    """Model of the card around the routine. Times in seconds.

    htotal: the routine writes 0xF622/23 (the register); the output period changes when the value
    is loaded, which happens at the next output frame after 0xF620 bit 0 is set (strobe), and the
    hardware then clears bit 0. The stock watchdog 0x993B also strobes now and then
    (stock_strobe_s). Interrupts are not modelled (see the evidence note)."""

    def __init__(self, passes_per_s=2000, in_hz=60.0, jitter=0.0, phase_ms=5.0, seed=1,
                 toggle_prob=1.0, step=3, enabled=True, target_frac=0.3, dead_passes=1,
                 strobe_mode=1, stock_strobe_s=0.25, host_init=True, defaults=None, sb=False):
        self.rng = random.Random(seed)
        routine, labels = pg.build_routine(pg.STOCK_CODE_LEN, defaults, sb)
        self.writable = pg.WRITABLE_SB if sb else pg.WRITABLE
        code = bytearray(0x10000)
        code[pg.STOCK_CODE_LEN:pg.STOCK_CODE_LEN + len(routine)] = routine
        code[pg.B525] = 0x22                      # stand-in for the stock 0xb525: RET
        self.cpu = cpu = CPU(code)
        self.entry = labels["genlock"]
        self.b525_hits = 0
        cpu.pc_hooks[pg.B525] = self._b525
        cpu.sfr[0x81] = 0x60                      # SP somewhere in the main-loop range
        cpu.sfr[0xD0] = 0x00
        cpu.sfr[0xF0] = 0x3C
        cpu.sfr[0xA8] = 0x8F                      # IE: EA, ET1, EX1, ET0, EX0
        for i in range(0x80):
            cpu.iram[i] = self.rng.randrange(256)
        cpu.iram[pg.IRAM_FMT], cpu.iram[pg.IRAM_FPS] = 2, 60
        x = cpu.x
        for i in range(pg.S, pg.STATE_END):          # power-on RAM is random (FW4.0 RAM check)
            x[i] = self.rng.randrange(256)
        x[pg.BASE], x[pg.BASE + 1] = BASE_H >> 8, BASE_H & 0xFF
        x[pg.HT_LO], x[pg.HT_HI] = BASE_H & 0xFF, BASE_H >> 8
        x[pg.STROBE] = 0
        x[pg.IN_W:pg.IN_W + 4] = bytes([0x07, 0x80, 0x04, 0x38])
        x[pg.IN_RATE], x[pg.IN_RATE + 1] = divmod(int(round(in_hz * 100)), 256)
        cpu.xread_hooks[pg.E160] = lambda: self.e160
        cpu.xread_hooks[pg.F1AC] = lambda: self.f1ac
        cpu.xwrite_hooks[pg.STROBE] = self._strobe
        x[pg.W1S:pg.W1S + 3] = bytes([0x00, 0x00, 0x10])       # stock 1080p window W1
        x[pg.W1E:pg.W1E + 3] = bytes([0xFF, 0xFF, 0x1F])
        self.sb_events = []                                    # (t, "on"/"off")
        cpu.xwrite_hooks[pg.W1S_TOP] = lambda v: self._w1(pg.W1S_TOP, v)
        cpu.xwrite_hooks[pg.W1E_TOP] = lambda v: self._w1(pg.W1E_TOP, v)
        self.p = passes_per_s
        self.jitter = jitter
        self.t = 0.0
        self.in_hz = in_hz
        self.in_t0 = 0.0
        self.toggle_prob = toggle_prob
        self.frozen_input = False
        self.frozen_output = False
        self.e160 = 0
        self.in_frames = 0
        self.f1ac = 0
        self.out_pos = 1.0 - phase_ms / 1000 * OUT_HZ_AT_BASE  # output edge phase_ms after input edge
        self.h = BASE_H                           # loaded (active) htotal
        self.writes = []                          # (t, htotal) written by the routine
        self.loads = []                           # (t, htotal) loaded by the hardware
        self.n_strobes = 0
        self.stock_strobe_s = stock_strobe_s
        self.next_stock_strobe = stock_strobe_s
        self.max_steps = 0
        if host_init:
            period = passes_per_s / in_hz
            for addr, v in pg.host_block(target=int(round(period * target_frac)), dead=dead_passes,
                                         half=int(round(period / 2)), period=int(round(period)),
                                         maxgap=int(round(period * 1.5)), step=step,
                                         strobe_mode=strobe_mode, enable=enabled):
                x[addr] = v                       # as the host would over HID (B6)

    def set16(self, addr, v):
        self.cpu.x[addr], self.cpu.x[addr + 1] = v >> 8, v & 0xFF

    def get16(self, addr):
        return (self.cpu.x[addr] << 8) | self.cpu.x[addr + 1]

    def reg(self):
        return self.cpu.x[pg.HT_LO] | (self.cpu.x[pg.HT_HI] << 8)

    def w1(self, override=None):
        x = bytearray(self.cpu.x[0:0x10000]) if override else self.cpu.x
        if override:
            x[override[0]] = override[1]
        s = x[pg.W1S] | (x[pg.W1S + 1] << 8) | (x[pg.W1S + 2] << 16)
        e = x[pg.W1E] | (x[pg.W1E + 1] << 8) | (x[pg.W1E + 2] << 16)
        return s, e

    def single(self):
        return self.w1() == (0x000000, 0x0FFFFF)

    def _w1(self, addr, v):
        s, e = self.w1((addr, v))
        assert s <= e, f"W1 start {s:#x} > end {e:#x} after a write"
        if (s, e) == (0x000000, 0x0FFFFF):
            self.sb_events.append((self.t, "on"))
        elif (s, e) == (0x100000, 0x1FFFFF):
            self.sb_events.append((self.t, "off"))

    def _b525(self, cpu):
        self.b525_hits += 1

    def _strobe(self, v):
        if v & 1:
            assert not self.cpu.x[pg.STROBE] & 1, "strobe while the previous one is not consumed"
            self.n_strobes += 1

    def phase_ms(self):
        """True phase: time from the last input edge to the last output edge, in ms."""
        tin = 1.0 / self.in_hz
        last_in = self.in_t0 + int((self.t - self.in_t0) / tin) * tin
        frac = self.out_pos - int(self.out_pos)
        tout = (self.h / BASE_H) / OUT_HZ_AT_BASE
        last_out = self.t - frac * tout
        return ((last_out - last_in) % tin) * 1000

    def advance(self, dt):
        tin = 1.0 / self.in_hz
        new_t = self.t + dt
        x = self.cpu.x
        if self.stock_strobe_s and new_t >= self.next_stock_strobe:   # stock 0x993B re-strobe
            self.next_stock_strobe += self.stock_strobe_s
            x[pg.STROBE] |= 1
        if not self.frozen_input:
            frames = int((new_t - self.in_t0) / tin)
            while self.in_frames < frames:
                self.in_frames += 1
                if self.rng.random() < self.toggle_prob:
                    self.e160 ^= 1
        else:
            self.in_t0 = new_t  # keep phase_ms() meaningful; no edges
        if not self.frozen_output:
            tout = (self.h / BASE_H) / OUT_HZ_AT_BASE
            before = int(self.out_pos)
            self.out_pos += dt / tout
            for _ in range(int(self.out_pos) - before):
                self.f1ac = (self.f1ac + 0x68) & 0xFF
                if x[pg.STROBE] & 1:              # load at the frame boundary, clear the strobe
                    x[pg.STROBE] &= 0xFE
                    if self.reg() != self.h:
                        self.h = self.reg()
                        self.loads.append((new_t, self.h))
        self.t = new_t

    def run_pass(self):
        cpu = self.cpu
        sp, b, psw, ie = cpu.sp, cpu.sfr[0xF0], cpu.sfr[0xD0] & 0xFE, cpu.sfr[0xA8]
        iram = bytes(cpu.iram[:sp + 1])
        cpu.xwrites.clear()
        hits = self.b525_hits
        prev_reg = self.reg()
        n = cpu.call(self.entry, max_steps=MAX_STEPS)
        self.max_steps = max(self.max_steps, n)
        assert self.b525_hits == hits + 1, "0xb525 not reached exactly once"
        assert (cpu.sp, cpu.sfr[0xF0], cpu.sfr[0xD0] & 0xFE) == (sp, b, psw), "registers not restored"
        assert cpu.sfr[0xA8] == ie, "IE not restored"
        assert bytes(cpu.iram[:sp + 1]) == iram, "IRAM below SP changed"
        bad = [hex(a) for a, _ in cpu.xwrites if a not in self.writable]
        assert not bad, f"write outside the allowed set: {bad}"
        assert sum(1 for a, _ in cpu.xwrites if a == pg.STROBE) <= 1
        if any(a in (pg.HT_LO, pg.HT_HI) for a, _ in cpu.xwrites):
            new = self.reg()
            assert new != prev_reg, f"htotal rewritten with the same value {new}"
            step = cpu.x[pg.STEP] & 7
            base = self.get16(pg.BASE)
            assert base - step <= new <= base + step, f"htotal {new} outside base+-{step}"
            self.writes.append((self.t, new))
        return cpu.xwrites

    def run(self, seconds):
        end = self.t + seconds
        while self.t < end:
            dt = 1.0 / self.p
            if self.jitter:
                dt *= 1 + self.jitter * (2 * self.rng.random() - 1)
            self.advance(dt)
            self.run_pass()

    def target_ms(self):
        return self.get16(pg.TARGET) / self.p * 1000

    def phase_err_ms(self):
        tin = 1000.0 / self.in_hz
        e = (self.phase_ms() - self.target_ms()) % tin
        return e - tin if e > tin / 2 else e


class CpuTests(unittest.TestCase):
    def run_bytes(self, prog, setup=None):
        code = bytearray(0x10000)
        code[0x100:0x101 + len(prog)] = bytes(prog) + b"\x22"
        c = CPU(code)
        if setup:
            setup(c)
        c.call(0x100)
        return c

    def test_subb_borrow_and_add_carry(self):
        c = self.run_bytes([0x74, 0x10, 0xC3, 0x94, 0x20])         # 0x10 - 0x20
        self.assertEqual((c.a, c.cy), (0xF0, 1))
        c = self.run_bytes([0x74, 0xF0, 0x24, 0x20])               # 0xF0 + 0x20
        self.assertEqual((c.a, c.cy), (0x10, 1))
        c = self.run_bytes([0x74, 0x01, 0xD3, 0x34, 0x00])         # 1 + 0 + C
        self.assertEqual((c.a, c.cy), (0x02, 0))

    def test_movx_cjne_djnz(self):
        # write 0x42 to 0x5C10, read back, loop 5 times on R7
        prog = [0x90, 0x5C, 0x10, 0x74, 0x42, 0xF0, 0xE4, 0xE0, 0x7F, 0x05, 0x04, 0xDF, 0xFD]
        c = self.run_bytes(prog)
        self.assertEqual(c.x[0x5C10], 0x42)
        self.assertEqual(c.a, 0x47)
        prog = [0x74, 0x05, 0xB4, 0x06, 0x02, 0x74, 0x99, 0x00]    # cjne taken: skips mov a,#99
        c = self.run_bytes(prog)
        self.assertEqual((c.a, c.cy), (0x05, 1))

    def test_push_pop_mov_dir_dir(self):
        prog = [0x75, 0xF0, 0x33, 0xC0, 0xF0, 0x75, 0xF0, 0x00, 0xD0, 0xF0, 0x85, 0xF0, 0x82]
        c = self.run_bytes(prog)
        self.assertEqual((c.sfr[0xF0], c.sfr[0x82]), (0x33, 0x33))


class GenlockTests(unittest.TestCase):
    def test_disabled_does_nothing(self):
        card = Card(enabled=False)
        writes = []
        for _ in range(3000):
            card.advance(1 / card.p)
            writes += card.run_pass()
        self.assertEqual(writes, [])
        self.assertEqual(card.writes, [])

    def test_random_ram_writes_nothing(self):
        # Power-on RAM is random: without the host-written magic the routine must write nothing,
        # whatever ACTIVE/PENDING/EN happen to hold; also with 7 of the 8 magic bytes right.
        for seed in range(30):
            card = Card(seed=seed, host_init=False, in_hz=59.94, phase_ms=8)
            x = card.cpu.x
            x[pg.EN], x[pg.ACTIVE], x[pg.PENDING] = 0xA5, 1, 1
            x[pg.HT_LO] ^= 0x01                    # register differs from base
            if seed % 2:
                x[pg.MAGIC:pg.MAGIC + 8] = pg.MAGIC_BYTES
                x[pg.MAGIC + seed % 8] ^= 0x01 << (seed % 7)
            writes = []
            for _ in range(500):
                card.advance(1 / card.p)
                writes += card.run_pass()
            self.assertEqual(writes, [], f"seed {seed}")

    def test_host_block_order(self):
        w = pg.host_block(target=10, dead=1, half=16, period=33, maxgap=50, step=3)
        self.assertEqual(w[0], (pg.MAGIC, 0))                     # magic broken first
        self.assertEqual(w[-1], (pg.MAGIC, pg.MAGIC_BYTES[0]))   # and completed last
        self.assertEqual({a for a, _ in w}, set(range(pg.S, pg.STATE_END)))

    def test_no_strobe_mode_uses_stock_strobes(self):
        card, start, err = self._converges(59.94, step=7, strobe_mode=0, stock_strobe_s=0.05)
        self.assertEqual(card.n_strobes, 0)
        self.assertLess(err, 2.0, f"start {start:.2f} ms, end {err:.2f} ms")

    def test_strobe_waits_for_previous_load(self):
        # The stock watchdog may have strobed just before: bit 0 still set at our write.
        card = Card(in_hz=59.94, step=7, phase_ms=8.0, stock_strobe_s=0)
        seen = 0
        for i in range(6000):
            card.advance(1 / card.p)
            if (i // 7) % 3 == 0:
                card.cpu.x[pg.STROBE] |= 1
            card.run_pass()
            seen += card.cpu.x[pg.PENDING] == 1
        self.assertGreater(seen, 0, "pending path not exercised")
        self.assertGreater(card.n_strobes, 0)

    def test_timer1_masked_during_htotal_write(self):
        card = Card(in_hz=59.94, step=7, phase_ms=8.0)
        cpu = card.cpu
        states = []
        cpu.xwrite_hooks[pg.HT_LO] = lambda v: states.append(cpu.sfr[0xA8] & 0x08)
        cpu.xwrite_hooks[pg.HT_HI] = lambda v: states.append(cpu.sfr[0xA8] & 0x08)
        card.run(1.0)
        self.assertTrue(states and not any(states))
        cpu.sfr[0xA8] = 0x87                       # ET1 off before: must stay off
        card.run(0.5)
        self.assertEqual(cpu.sfr[0xA8], 0x87)

    def test_wrong_mode_does_nothing(self):
        cases = {
            "fps30": lambda x, i: i.__setitem__(pg.IRAM_FPS, 30),
            "mjpeg": lambda x, i: i.__setitem__(pg.IRAM_FMT, 1),
            "720p": lambda x, i: x.__setitem__(pg.IN_H + 1, 0xD0),
            "50Hz": lambda x, i: x.__setitem__(pg.IN_RATE, 0x13),
            "bad base": lambda x, i: x.__setitem__(pg.BASE, 0x08),
            "enable 0x01": lambda x, i: x.__setitem__(pg.EN, 0x01),
        }
        for name, change in cases.items():
            card = Card(in_hz=59.94, phase_ms=8)
            change(card.cpu.x, card.cpu.iram)
            card.run(1.0)
            self.assertEqual(card.writes, [], name)

    def test_locked_holds_with_few_writes(self):
        card = Card(in_hz=60.0, phase_ms=5.0, target_frac=0.3)  # target 5.0 ms at 60 Hz
        card.run(3.0)
        self.assertLess(abs(card.phase_err_ms()), 1.5)
        self.assertLessEqual(len(card.writes), 20)

    def _converges(self, in_hz, step, seconds=4.0, **kw):
        card = Card(in_hz=in_hz, step=step, phase_ms=8.0, target_frac=0.3, **kw)
        start = abs(card.phase_err_ms())
        card.run(seconds)
        errs = []
        for _ in range(20):
            card.run(0.05)
            errs.append(abs(card.phase_err_ms()))
        return card, start, max(errs)

    def test_drift_5994_converges_and_holds(self):
        card, start, err = self._converges(59.94, step=7)
        self.assertGreater(start, 2.0)
        self.assertLess(err, 1.5, f"start {start:.2f} ms, end {err:.2f} ms")
        self.assertLess(len(card.writes), 400)

    def test_drift_6006_converges_and_holds(self):
        card, start, err = self._converges(60.06, step=7)
        self.assertLess(err, 1.5, f"start {start:.2f} ms, end {err:.2f} ms")

    def test_jitter_and_fast_loop(self):
        card, start, err = self._converges(59.94, step=7, jitter=0.5, passes_per_s=5000, seconds=3.0)
        self.assertLess(err, 1.5, f"start {start:.2f} ms, end {err:.2f} ms")

    def test_step1_cannot_cover_5994(self):
        # Documents the plan's open question: +-1 pixel (0.042 %) is less than 59.94 vs 60 (0.1 %).
        card = Card(in_hz=59.94, step=1, phase_ms=5.0, target_frac=0.3)
        card.run(4.0)
        self.assertGreater(abs(card.phase_err_ms()), 1.5)

    def test_frozen_input_returns_to_base(self):
        card, _, _ = self._converges(59.94, step=7, seconds=2.0)
        card.frozen_input = True
        nign = card.get16(pg.NIGN)
        card.run(1.0)
        self.assertEqual(card.h, BASE_H)
        self.assertGreater(card.get16(pg.NIGN), nign + 30)
        writes_after = [s for s in card.writes if s[0] > card.t - 0.9]
        self.assertEqual(writes_after, [], "htotal rewritten while the input is frozen")

    def test_sparse_input_toggles(self):
        card = Card(in_hz=59.94, step=7, phase_ms=8.0, toggle_prob=0.6)
        card.run(3.0)
        phases = [card.get16(pg.LOG + 2 * i) for i in range(32)]
        self.assertTrue(all(p <= card.get16(pg.MAXGAP) for p in phases))
        self.assertGreater(card.get16(pg.NIGN), 0)

    def test_stream_stop_restores_base_once(self):
        card, _, _ = self._converges(59.94, step=7, seconds=2.0)
        card.frozen_output = True
        card.run(0.5)
        self.assertEqual(card.reg(), BASE_H)       # loads only at output frames, so check the register
        self.assertEqual(card.cpu.x[pg.ACTIVE], 0)
        n = len(card.writes)
        card.run(0.5)
        self.assertEqual(len(card.writes), n)

    def test_disable_while_active_restores_base(self):
        card, _, _ = self._converges(59.94, step=7, seconds=2.0)
        card.cpu.x[pg.EN] = 0
        card.run(0.2)
        self.assertEqual(card.h, BASE_H)
        n = len(card.writes)
        card.run(0.5)
        self.assertEqual(len(card.writes), n)

    def test_fuzz_random_state(self):
        rng = random.Random(7)
        for seed in range(40):
            card = Card(seed=seed, in_hz=rng.choice([59.94, 60.0, 60.06]), jitter=rng.random() * 0.8,
                        toggle_prob=rng.choice([1.0, 0.5]))
            for i in range(pg.TARGET, pg.STEP + 1):       # random parameters
                card.cpu.x[i] = rng.randrange(256)
            for i in range(pg.LASTIN, pg.MAGIC):          # random runtime state
                card.cpu.x[i] = rng.randrange(256)
            card.run(0.3)
        self.assertLess(card.max_steps, MAX_STEPS)

    def test_static_structure(self):
        for defaults, sb in ((None, False), (pg.FW44_DEFAULTS, False), (pg.FW45_DEFAULTS, True)):
            with self.subTest(defaults=defaults is not None, sb=sb):
                self._static_structure(defaults, sb)

    def _static_structure(self, defaults, sb=False):
        # No calls, no loops (no backward branch), the only way out is the tail jump to 0xb525,
        # and EA (bit 0xAF) is never touched.
        from sim8051 import decode
        org = pg.STOCK_CODE_LEN
        routine, labels = pg.build_routine(org, defaults, sb)
        code = bytearray(0x10000)
        code[org:org + len(routine)] = routine
        a, back, outside, ops = org, [], [], set()
        while a < org + len(routine):
            n, text, targets = decode(code, a)
            ops.add(text.split()[0])
            for t in targets:
                if t <= a:
                    back.append(t)
                if not org <= t < org + len(routine):
                    outside.append(t)
            a += n
        self.assertEqual(a, org + len(routine))
        self.assertEqual(back, [pg.B525])
        self.assertNotIn(bytes([0xC2, 0xAF]), routine)
        self.assertNotIn(bytes([0xD2, 0xAF]), routine)
        self.assertEqual(outside, [pg.B525])
        self.assertFalse(ops & {"LCALL", "ACALL", "RET", "RETI", "JMP"})
        self.assertTrue(routine.endswith(bytes([0x02, pg.B525 >> 8, pg.B525 & 0xFF])))

    # ---- FW4.4 auto-init (defaults baked into the routine)
    P44 = 133 * 60                                  # passes/s that match the baked period

    def _card44(self, **kw):
        kw.setdefault("passes_per_s", self.P44)
        kw.setdefault("in_hz", 60.0)
        kw.setdefault("phase_ms", 8.0)
        return Card(host_init=False, defaults=pg.FW44_DEFAULTS, **kw)

    def _block(self, card):
        return bytes(card.cpu.x[pg.S:pg.STATE_END])

    def expected_block(self):
        b = bytearray(pg.STATE_END - pg.S)
        for addr, v in pg.host_block(**pg.FW44_DEFAULTS):
            b[addr - pg.S] = v
        return bytes(b)

    def test_autoinit_from_random_ram(self):
        for seed in range(20):
            card = self._card44(seed=seed)
            card.advance(1 / card.p)
            writes = card.run_pass()
            self.assertEqual(self._block(card), self.expected_block(), f"seed {seed}")
            self.assertFalse(any(a in (pg.HT_LO, pg.HT_HI, pg.STROBE) for a, _ in writes))
            self.assertEqual(writes[-1], (pg.MAGIC, pg.MAGIC_BYTES[0]))      # magic completed last
            self.assertTrue(all(pg.S <= a < pg.STATE_END for a, _ in writes))
            n = len(writes)
            card.advance(1 / card.p)
            self.assertLess(len(card.run_pass()), n)                          # no second init

    def test_autoinit_converges_and_holds_60(self):
        card = self._card44()
        card.run(6.0)
        errs = []
        for _ in range(20):
            card.run(0.05)
            errs.append(abs(card.phase_err_ms()))
        self.assertLess(max(errs), 1.5)
        self.assertEqual(card.n_strobes, 0)                                   # strobe mode 0

    def test_autoinit_converges_5994(self):
        card = self._card44(in_hz=59.94)
        card.run(8.0)
        errs = []
        for _ in range(20):
            card.run(0.05)
            errs.append(abs(card.phase_err_ms()))
        self.assertLess(max(errs), 1.5)

    def test_autoinit_host_disable_keeps_off(self):
        card = self._card44()
        card.run(3.0)
        card.cpu.x[pg.EN] = 0
        card.run(0.2)
        self.assertEqual(card.reg(), BASE_H)
        n = len(card.writes)
        card.run(1.0)
        self.assertEqual(len(card.writes), n)
        self.assertEqual(card.cpu.x[pg.EN], 0)                                # not re-enabled

    def test_autoinit_after_broken_magic(self):
        card = self._card44()
        card.run(1.0)
        card.cpu.x[pg.MAGIC + 3] ^= 0x10
        card.cpu.x[pg.TARGET + 1] = 99
        card.advance(1 / card.p)
        card.run_pass()
        self.assertEqual(self._block(card), self.expected_block())

    def test_live_block_never_reinits(self):
        card = self._card44()
        card.run(1.0)
        w = pg.host_block_live(target=30, dead=2, half=66, period=133, maxgap=140, step=2,
                               strobe_mode=0, enable=True)
        self.assertEqual(w[0], (pg.EN, 0))
        self.assertEqual(w[-1], (pg.EN, 0xA5))
        self.assertFalse(any(pg.MAGIC <= a < pg.MAGIC + 8 for a, _ in w))
        for addr, v in w:                          # one HID write per main-loop pass
            card.cpu.x[addr] = v
            card.advance(1 / card.p)
            card.run_pass()
        self.assertEqual(card.get16(pg.TARGET), 30)
        self.assertEqual(card.cpu.x[pg.STEP], 2)
        card.run(4.0)
        self.assertLess(abs(card.phase_err_ms()), 1.5)

    def test_autoinit_wrong_mode_does_nothing(self):
        for name, change in {"fps30": lambda c: c.cpu.iram.__setitem__(pg.IRAM_FPS, 30),
                             "mjpeg": lambda c: c.cpu.iram.__setitem__(pg.IRAM_FMT, 1),
                             "720p": lambda c: c.cpu.x.__setitem__(pg.IN_H + 1, 0xD0)}.items():
            card = self._card44()
            change(card)
            card.run(1.0)
            self.assertEqual(card.writes, [], name)
            self.assertEqual(self._block(card)[pg.MAGIC - pg.S:pg.MAGIC - pg.S + 8], pg.MAGIC_BYTES)

    def test_autoinit_strobe_mode1_never_reinits(self):
        # The strobe path must jump to exit, not fall into the auto-init block.
        card = self._card44(stock_strobe_s=0)
        card.run(0.5)
        for addr, v in pg.host_block_live(target=17, dead=4, half=66, period=133, maxgap=140,
                                          step=3, strobe_mode=1, enable=True):
            card.cpu.x[addr] = v
        inits = 0
        for _ in range(int(3.0 * card.p)):
            card.advance(1 / card.p)
            w = card.run_pass()
            inits += sum(1 for a, _ in w if a == pg.MAGIC)
        self.assertGreater(card.n_strobes, 0)
        self.assertEqual(inits, 0)

    def test_fw42_routine_unchanged_by_defaults_option(self):
        import hashlib
        if os.path.exists(pg.BACKUP):
            img, _ = pg.build_genlock(pg.load_backup(pg.BACKUP))
            self.assertEqual(hashlib.sha256(img).hexdigest(),
                             "8ed74fc3c0dddc84d37cc575cd5b20526733a5e720ef5a6b1c3a24f08b5d9ca5")
        self.assertNotEqual(pg.build_routine(pg.STOCK_CODE_LEN)[0],
                            pg.build_routine(pg.STOCK_CODE_LEN, pg.FW44_DEFAULTS)[0])

    # ---- FW4.5 single buffer
    def _card45(self, defaults=None, **kw):
        kw.setdefault("passes_per_s", self.P44)
        kw.setdefault("in_hz", 60.0)
        kw.setdefault("phase_ms", 8.0)
        return Card(host_init=False, defaults=defaults or pg.FW45_DEFAULTS, sb=True, **kw)

    def _card45b(self, **kw):
        """FW4.5b defaults (LOCKTOL 16): exercises the far-reading logic of the same routine."""
        return self._card45(defaults=pg.FW45B_DEFAULTS, **kw)

    def _engaged(self, card, seconds):
        card.run(seconds)
        return card.single()

    def test_sb_engages_only_after_lock(self):
        # FW4.5b defaults (LOCKTOL 16): the count only grows near the target. FW4.5c (LOCKTOL
        # 0xFFFF) engages after SBLOCK readings whatever the phase: see test_fw45c_engages_early.
        for in_hz in (60.0, 59.94):
            with self.subTest(in_hz=in_hz):
                card = self._card45b(in_hz=in_hz, phase_ms=12.0)
                errs = []
                orig = card._w1

                def spy(addr, v, card=card, errs=errs, orig=orig):
                    orig(addr, v)
                    errs.append(abs(card.phase_err_ms()))
                card.cpu.xwrite_hooks[pg.W1S_TOP] = lambda v: spy(pg.W1S_TOP, v)
                card.cpu.xwrite_hooks[pg.W1E_TOP] = lambda v: spy(pg.W1E_TOP, v)
                card.run(1.0)
                self.assertFalse(card.single(), "single buffer before the lock")
                card.run(12.0)
                self.assertTrue(card.single())
                self.assertEqual([e for _, e in card.sb_events], ["on"])   # once, never toggled
                self.assertLess(max(errs), 1.0, "switched on away from the target")
                self.assertGreaterEqual(card.cpu.x[pg.LOCKCNT], 120)

    def test_sb_engage_order_start_first(self):
        # _w1 asserts start <= end after every write; check the order explicitly too
        card2 = self._card45()
        order = []
        card2.cpu.xwrite_hooks[pg.W1S_TOP] = lambda v: (order.append("s"), card2._w1(pg.W1S_TOP, v))
        card2.cpu.xwrite_hooks[pg.W1E_TOP] = lambda v: (order.append("e"), card2._w1(pg.W1E_TOP, v))
        card2.run(12.0)
        card2.cpu.x[pg.EN] = 0
        card2.run(0.3)
        self.assertEqual(order, ["s", "e", "e", "s"])

    def test_sb_released_when_control_ends(self):
        cases = {
            "host disable": lambda c: c.cpu.x.__setitem__(pg.EN, 0),
            "sbmode 0": lambda c: c.cpu.x.__setitem__(pg.SBMODE, 0),
            "fps30": lambda c: c.cpu.iram.__setitem__(pg.IRAM_FPS, 30),
            "mjpeg": lambda c: c.cpu.iram.__setitem__(pg.IRAM_FMT, 1),
            "720p": lambda c: c.cpu.x.__setitem__(pg.IN_H + 1, 0xD0),
            "stream stop": lambda c: setattr(c, "frozen_output", True),
        }
        for name, change in cases.items():
            with self.subTest(name):
                card = self._card45()
                self.assertTrue(self._engaged(card, 12.0))
                change(card)
                card.run(0.2)
                self.assertEqual(card.w1(), (0x100000, 0x1FFFFF))
                n = len(card.sb_events)
                card.run(0.5)
                if name != "sbmode 0":
                    self.assertEqual(len(card.sb_events), n, "toggled after release")

    def test_sb_relock_after_stream_restart(self):
        card = self._card45()
        self.assertTrue(self._engaged(card, 12.0))
        card.frozen_output = True
        card.run(0.5)
        self.assertFalse(card.single())
        self.assertEqual(card.cpu.x[pg.LOCKCNT], 0)
        card.frozen_output = False
        card.run(0.5)
        self.assertFalse(card.single(), "single buffer again before a new lock")
        card.run(10.0)
        self.assertTrue(card.single())

    def test_sb_reasserted_after_stock_rewrite(self):
        card = self._card45()
        self.assertTrue(self._engaged(card, 12.0))
        x = card.cpu.x
        x[pg.W1S:pg.W1S + 3] = bytes([0x00, 0x00, 0x10])     # stock mode setup (0xAD91) again
        x[pg.W1E:pg.W1E + 3] = bytes([0xFF, 0xFF, 0x1F])
        card.run(0.05)
        self.assertTrue(card.single())

    def test_sb_never_touches_other_windows(self):
        layouts = (((0x00, 0x00, 0x08), (0xFF, 0xFF, 0x0F)),     # another layout
                   ((0x00, 0x10, 0x10), (0xFF, 0xFF, 0x1F)),     # stock tops, low bytes differ
                   ((0x34, 0x12, 0x00), (0x33, 0x12, 0x0F)),     # our tops, low bytes differ
                   ((0x00, 0x00, 0x00), (0xFF, 0xFE, 0x0F)))     # one low byte differs
        paths = {"in control": lambda c: None,
                 "disabled": lambda c: c.cpu.x.__setitem__(pg.EN, 0),
                 "sbmode 0": lambda c: c.cpu.x.__setitem__(pg.SBMODE, 0),
                 "720p": lambda c: c.cpu.x.__setitem__(pg.IN_H + 1, 0xD0)}
        for w1s, w1e in layouts:
            for name, change in paths.items():
                with self.subTest(w1s=w1s, path=name):
                    card = self._card45()
                    card.run(0.02)                  # auto-init
                    change(card)
                    card.cpu.x[pg.W1S:pg.W1S + 3] = bytes(w1s)
                    card.cpu.x[pg.W1E:pg.W1E + 3] = bytes(w1e)
                    card.run(12.0)
                    self.assertEqual(bytes(card.cpu.x[pg.W1S:pg.W1S + 3]), bytes(w1s))
                    self.assertEqual(bytes(card.cpu.x[pg.W1E:pg.W1E + 3]), bytes(w1e))

    def _jump_output_phase(self, card, frac):
        """Move the next output edge earlier by frac of a frame, without crossing an edge: a later
        edge would exceed MAXGAP and end control (the off path), hiding the lock logic."""
        while card.out_pos - int(card.out_pos) > 0.5:
            card.run(0.001)
        card.out_pos += frac
        assert card.out_pos - int(card.out_pos) < 0.98

    def test_sb_far_reading_releases_in_control(self):
        card = self._card45b()
        self.assertTrue(self._engaged(card, 12.0))
        self.assertEqual(card.get16(pg.NSBON), 1)
        self._jump_output_phase(card, 0.4)
        card.run(0.7)                             # 255 / FAR_PENALTY far readings at most
        self.assertFalse(card.single(), "single buffer kept after losing the lock")
        self.assertEqual(card.cpu.x[pg.ACTIVE], 1, "released by losing control, not by the lock")
        self.assertLess(card.cpu.x[pg.LOCKCNT], 120)
        card.run(12.0)
        self.assertTrue(card.single())
        self.assertEqual(card.get16(pg.NSBON), 2)
        self.assertEqual([e for _, e in card.sb_events], ["on", "off", "on"])

    def test_sb_far_reading_resets_count_before_engage(self):
        card = self._card45b()
        card.run(0.5)
        card.cpu.x[pg.SBMODE] = 0                 # count only
        card.run(8.0)
        self.assertGreaterEqual(card.cpu.x[pg.LOCKCNT], 120)
        self._jump_output_phase(card, 0.4)
        card.run(0.7)
        self.assertEqual(card.cpu.x[pg.ACTIVE], 1)
        self.assertLess(card.cpu.x[pg.LOCKCNT], 10)

    def test_sb_input_frozen_then_resumed(self):
        card = self._card45b()
        self.assertTrue(self._engaged(card, 12.0))
        card.frozen_input = True
        card.run(0.5)
        card.frozen_input = False
        far_since = None
        for _ in range(200):
            card.run(0.01)
            far = card.single() and abs(card.phase_err_ms()) >= 2.5
            if far and far_since is None:
                far_since = card.t
            if not far:
                far_since = None
            self.assertTrue(far_since is None or card.t - far_since < 0.7,
                            "single buffer held far from the target for 0.7 s")

    def test_sb_lone_outliers_keep_single(self):
        # One far reading every ~0.5 s: the output edge moves 0.3 frame early for one frame only
        # (as a stray reading on the hardware), then back. The single buffer must survive.
        card = self._card45b()
        self.assertTrue(self._engaged(card, 12.0))
        for _ in range(10):
            card.run(0.5)
            nout = card.get16(pg.NOUT)
            self._jump_output_phase(card, 0.3)
            while card.get16(pg.NOUT) == nout:      # the one early edge is read
                card.run(1 / card.p)
            card.out_pos -= 0.3                       # and the phase is back
        card.run(0.5)
        self.assertTrue(card.single())
        self.assertEqual(card.get16(pg.NSBON), 1)

    def test_sb_transient_off_keeps_single(self):
        cases = {"rate glitch": lambda c, on: c.cpu.x.__setitem__(pg.IN_RATE, 0x10 if on else 0x17),
                 "late output": lambda c, on: setattr(c, "frozen_output", on)}
        for name, glitch in cases.items():
            with self.subTest(name):
                card = self._card45()
                self.assertTrue(self._engaged(card, 12.0))
                rate = card.cpu.x[pg.IN_RATE]
                glitch(card, True)
                card.run(0.05)                    # 50 ms: below RELGAP (~128 ms)
                glitch(card, False)
                card.cpu.x[pg.IN_RATE] = rate
                card.run(1.0)
                self.assertTrue(card.single(), name)
                self.assertEqual(card.get16(pg.NSBON), 1, name)
                self.assertEqual([e for _, e in card.sb_events], ["on"], name)

    def test_sb_broken_magic_releases(self):
        card = self._card45()
        self.assertTrue(self._engaged(card, 12.0))
        card.cpu.x[pg.MAGIC + 2] ^= 0x01
        card.advance(1 / card.p)
        card.run_pass()
        self.assertFalse(card.single())
        self.assertEqual(card.cpu.x[pg.LOCKCNT], 0)

    def test_sb_host_writes_one_per_pass(self):
        for live in (False, True):
            with self.subTest(live=live):
                card = self._card45()
                self.assertTrue(self._engaged(card, 12.0))
                fn = pg.host_block_live if live else pg.host_block
                writes = fn(**pg.FW44_DEFAULTS)
                for i, (addr, v) in enumerate(writes):
                    card.cpu.x[addr] = v
                    card.advance(1 / card.p)
                    card.run_pass()
                    if i >= 1 and not live:       # magic broken: auto-init gives W1 back at once
                        self.assertFalse(card.single(), f"single after host write {i}")
                card.run(0.1)                     # live: SBMODE 0 is written, then given back
                self.assertFalse(card.single())

    def test_fw45c_far_readings_never_release(self):
        # FW4.5c: a real phase slip keeps the single buffer and the genlock steers back.
        card = self._card45()
        self.assertEqual(pg.FW45_DEFAULTS["step"], 5)
        self.assertTrue(self._engaged(card, 12.0))
        for _ in range(3):
            self._jump_output_phase(card, 0.4)
            card.run(8.0)
            self.assertTrue(card.single())
            self.assertLess(abs(card.phase_err_ms()), 1.0)
        self.assertEqual(card.get16(pg.NSBON), 1)
        self.assertEqual(card.get16(pg.LOCKTOL), 0xFFFF)

    def test_fw45c_engages_early_then_converges(self):
        # Documents the trade-off accepted in FW4.5c: single buffer ~2 s after the stream starts,
        # possibly before the phase is on target (old frames for a few seconds, never a broken one);
        # the genlock then converges with the single buffer on.
        card = self._card45(phase_ms=12.0)
        card.run(3.0)
        self.assertTrue(card.single())
        card.run(8.0)
        self.assertTrue(card.single())
        self.assertLess(abs(card.phase_err_ms()), 1.0)
        self.assertEqual(card.get16(pg.NSBON), 1)

    def test_fw45c_still_releases_out_of_control(self):
        card = self._card45()
        self.assertTrue(self._engaged(card, 12.0))
        card.frozen_output = True
        card.run(0.3)
        self.assertFalse(card.single())

    def test_sb_repeated_late_frames_keep_single(self):
        # Many short output stalls (one late frame each, below RELGAP): OFFCNT must restart at every
        # real output edge, or the stalls would add up and end the single buffer.
        # FW4.5c only: each stall really moves the output phase, which FW4.5b (LOCKTOL 16) answers
        # with far readings and a release (its known weakness on the hardware).
        for defaults in (pg.FW45_DEFAULTS,):
            with self.subTest(locktol=defaults["locktol"]):
                card = self._card45(defaults=defaults)
                self.assertTrue(self._engaged(card, 12.0))
                for _ in range(40):
                    card.frozen_output = True
                    card.run(0.03)                # ~2 frames without an output edge
                    card.frozen_output = False
                    card.run(0.25)
                self.assertTrue(card.single())
                self.assertEqual(card.get16(pg.NSBON), 1)

    def test_fw45b_and_fw45c_differ_only_in_autoinit_values(self):
        b, lb = pg.build_routine(pg.STOCK_CODE_LEN, pg.FW45B_DEFAULTS, True)
        c, lc = pg.build_routine(pg.STOCK_CODE_LEN, pg.FW45_DEFAULTS, True)
        # Everything before the auto-init block (the whole control logic) is byte-identical; only
        # the auto-init immediates differ (its length may change by a byte or two, because equal
        # consecutive values reuse A). The exit tail after it is the same 6 bytes.
        start = lb["autoinit"] - pg.STOCK_CODE_LEN
        self.assertEqual(lb["autoinit"], lc["autoinit"])
        self.assertEqual({k: v for k, v in lb.items() if v < lb["autoinit"]},
                         {k: v for k, v in lc.items() if v < lc["autoinit"]})
        # Before it, only the operands of jumps to "exit" (right after the auto-init) may differ.
        eb, ec = lb["exit"], lc["exit"]
        i = 0
        while i < start:
            if b[i] != c[i]:                          # the low address byte of an LJMP exit
                self.assertEqual(bytes(b[i - 2:i + 1]), bytes([0x02, eb >> 8, eb & 0xFF]), hex(i))
                self.assertEqual(bytes(c[i - 2:i + 1]), bytes([0x02, ec >> 8, ec & 0xFF]), hex(i))
            i += 1
        self.assertEqual(b[-6:-2], c[-6:-2])
        self.assertNotEqual(b[start:], c[start:])

    def test_sb_disabled_by_default_in_fw44_blocks(self):
        w = dict(pg.host_block(**pg.FW44_DEFAULTS))
        self.assertEqual((w[pg.SBMODE], w[pg.SBLOCK], w[pg.LOCKTOL], w[pg.LOCKTOL + 1]), (0, 0, 0, 0))
        b = bytearray(pg.STATE_END - pg.S)
        for addr, v in pg.host_block(**pg.FW45_DEFAULTS):
            b[addr - pg.S] = v
        card = self._card45()
        card.advance(1 / card.p)
        card.run_pass()
        self.assertEqual(bytes(card.cpu.x[pg.S:pg.STATE_END]), bytes(b))     # FW4.5 auto-init
        self.assertEqual(card.cpu.x[pg.SBMODE], 1)
        self.assertEqual(card.get16(pg.TARGET), 30)

    def test_fw44_routine_unchanged_by_sb_option(self):
        import hashlib
        if os.path.exists(pg.BACKUP):
            img, _ = pg.build_genlock(pg.load_backup(pg.BACKUP), defaults=pg.FW44_DEFAULTS)
            self.assertEqual(hashlib.sha256(img).hexdigest(),
                             "61fda44abd4854da8f2885c2eaa39e9cdd9633b424c94861e673164db6534b54")

    def test_sb_fuzz_random_state(self):
        rng = random.Random(11)
        for seed in range(30):
            card = self._card45(seed=seed, in_hz=rng.choice([59.94, 60.0]), jitter=rng.random() * 0.5)
            card.run(0.05)                                   # auto-init done
            for i in range(pg.LASTIN, pg.MAGIC):              # random runtime state
                card.cpu.x[i] = rng.randrange(256)
            for _ in range(100):
                card.run(0.005)
                if card.single():
                    x = card.cpu.x
                    self.assertEqual(x[pg.EN], 0xA5, f"seed {seed}")
                    self.assertNotEqual(x[pg.SBMODE], 0, f"seed {seed}")
                    self.assertEqual(x[pg.ACTIVE], 1, f"seed {seed}")
            self.assertLess(card.max_steps, 700, f"seed {seed}")

    def test_sb_max_path_length(self):
        card = self._card45(in_hz=59.94)
        card.run(12.0)
        card.cpu.x[pg.EN] = 0
        card.run(0.2)
        print(f"\nFW4.5 longest call: {card.max_steps} instructions", file=sys.stderr)
        self.assertLess(card.max_steps, 600)

    def test_max_path_length(self):
        card, _, _ = self._converges(59.94, step=7, seconds=1.0)
        print(f"\nlongest call: {card.max_steps} instructions", file=sys.stderr)
        self.assertLess(card.max_steps, 500)


@unittest.skipUnless(os.path.exists(pg.BACKUP), "stock backup not present")
class ImageTests(unittest.TestCase):
    def setUp(self):
        self.stock = pg.load_backup(pg.BACKUP)

    def test_timestamp_image(self):
        img = pg.build_timestamp(self.stock)
        self.assertEqual(pg.verify(img), pg.STOCK_CODE_LEN)
        self.assertEqual([i for i in range(len(img)) if img[i] != self.stock[i]], [0x0C, 0x0D, 0x0E, 0x0F])

    def test_genlock_image(self):
        img, labels = pg.build_genlock(self.stock)
        n = pg.verify(img)
        self.assertLessEqual(n, pg.MAX_CODE_LEN)
        hook = pg.HEADER_LEN + pg.HOOK_ADDR
        self.assertEqual(img[hook:hook + 3], bytes([0x12, labels["genlock"] >> 8, labels["genlock"] & 0xFF]))
        self.assertEqual(labels["genlock"], pg.STOCK_CODE_LEN)
        self.assertTrue(all(b == 0xFF for b in img[pg.HEADER_LEN + n + 4:]))

    def test_length_image_has_no_hook(self):
        img, _ = pg.build_genlock(self.stock, hook=False)
        full, _ = pg.build_genlock(self.stock)
        n = pg.verify(img)
        self.assertEqual(n, pg.verify(full))
        hook = pg.HEADER_LEN + pg.HOOK_ADDR
        self.assertEqual(img[hook:hook + 3], pg.HOOK_STOCK)
        # stock code byte-identical; only length, appended routine and checksums differ
        self.assertEqual(img[pg.HEADER_LEN:pg.HEADER_LEN + pg.STOCK_CODE_LEN],
                         self.stock[pg.HEADER_LEN:pg.HEADER_LEN + pg.STOCK_CODE_LEN])
        diff = [i for i in range(len(img)) if img[i] != full[i]]
        self.assertEqual(diff, [hook + 1, hook + 2] + [i for i in diff if i >= pg.HEADER_LEN + n])

    def test_fw44_image(self):
        img, labels = pg.build_genlock(self.stock, defaults=pg.FW44_DEFAULTS)
        fw42, _ = pg.build_genlock(self.stock)
        n = pg.verify(img)
        self.assertLessEqual(n, pg.MAX_CODE_LEN)
        hook = pg.HEADER_LEN + pg.HOOK_ADDR
        self.assertEqual(img[hook:hook + 3], fw42[hook:hook + 3])
        self.assertEqual(img[pg.HEADER_LEN:pg.HEADER_LEN + pg.STOCK_CODE_LEN],
                         fw42[pg.HEADER_LEN:pg.HEADER_LEN + pg.STOCK_CODE_LEN])
        self.assertEqual(img[0xFF00:], b"\xff" * 256)            # flash_write's realign page

    def test_fw45_image(self):
        img, labels = pg.build_genlock(self.stock, defaults=pg.FW45_DEFAULTS, sb=True)
        fw42, _ = pg.build_genlock(self.stock)
        n = pg.verify(img)
        self.assertLessEqual(n, pg.MAX_CODE_LEN)
        hook = pg.HEADER_LEN + pg.HOOK_ADDR
        self.assertEqual(img[hook:hook + 3], fw42[hook:hook + 3])
        self.assertEqual(img[pg.HEADER_LEN:pg.HEADER_LEN + pg.STOCK_CODE_LEN],
                         fw42[pg.HEADER_LEN:pg.HEADER_LEN + pg.STOCK_CODE_LEN])
        self.assertEqual(img[0xFF00:], b"\xff" * 256)

    def test_refuses_other_image(self):
        import tempfile
        bad = bytearray(self.stock)
        bad[0x100] ^= 1
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.bin")
            open(p, "wb").write(bad)
            with self.assertRaises(SystemExit):
                pg.load_backup(p)


if __name__ == "__main__":
    unittest.main()
