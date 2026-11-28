"""Minimal 8051 disassembler and instruction-level simulator (Python stdlib only).

Used to test the FW4 genlock routine (tools/fw-probe/patch_genlock.py) before any flash write, and
for small static checks of the stock image. Not cycle accurate: it counts instructions.

The CPU model covers the full MCS-51 instruction set (no timers, interrupts or serial port).
Memory: 64 KB code, 64 KB XDATA (with optional read/write hooks for hardware registers),
256 bytes IRAM, SFRs at 0x80-0xFF (direct addressing).
"""

# ---------------------------------------------------------------- opcode table
# Each entry: (length, mnemonic template). Operand codes in templates:
#   {d} direct, {d2} second direct, {i} #imm8, {i16} #imm16, {r} rel8 target, {b} bit,
#   {a11} addr11, {a16} addr16, {n} register number / Ri index
OPS = {}


def _op(code, length, text):
    OPS[code] = (length, text)


_op(0x00, 1, "NOP")
for _k in range(8):
    _op(0x01 | (_k << 5), 2, "AJMP {a11}")
    _op(0x11 | (_k << 5), 2, "ACALL {a11}")
_op(0x02, 3, "LJMP {a16}")
_op(0x03, 1, "RR A")
_op(0x04, 1, "INC A")
_op(0x05, 2, "INC {d}")
_op(0x10, 3, "JBC {b},{r}")
_op(0x12, 3, "LCALL {a16}")
_op(0x13, 1, "RRC A")
_op(0x14, 1, "DEC A")
_op(0x15, 2, "DEC {d}")
_op(0x20, 3, "JB {b},{r}")
_op(0x22, 1, "RET")
_op(0x23, 1, "RL A")
_op(0x24, 2, "ADD A,{i}")
_op(0x25, 2, "ADD A,{d}")
_op(0x30, 3, "JNB {b},{r}")
_op(0x32, 1, "RETI")
_op(0x33, 1, "RLC A")
_op(0x34, 2, "ADDC A,{i}")
_op(0x35, 2, "ADDC A,{d}")
_op(0x40, 2, "JC {r}")
_op(0x42, 2, "ORL {d},A")
_op(0x43, 3, "ORL {d},{i}")
_op(0x44, 2, "ORL A,{i}")
_op(0x45, 2, "ORL A,{d}")
_op(0x50, 2, "JNC {r}")
_op(0x52, 2, "ANL {d},A")
_op(0x53, 3, "ANL {d},{i}")
_op(0x54, 2, "ANL A,{i}")
_op(0x55, 2, "ANL A,{d}")
_op(0x60, 2, "JZ {r}")
_op(0x62, 2, "XRL {d},A")
_op(0x63, 3, "XRL {d},{i}")
_op(0x64, 2, "XRL A,{i}")
_op(0x65, 2, "XRL A,{d}")
_op(0x70, 2, "JNZ {r}")
_op(0x72, 2, "ORL C,{b}")
_op(0x73, 1, "JMP @A+DPTR")
_op(0x74, 2, "MOV A,{i}")
_op(0x75, 3, "MOV {d},{i}")
_op(0x80, 2, "SJMP {r}")
_op(0x82, 2, "ANL C,{b}")
_op(0x83, 1, "MOVC A,@A+PC")
_op(0x84, 1, "DIV AB")
_op(0x85, 3, "MOV {d2},{d}")  # encoding: 85 src dst
_op(0x90, 3, "MOV DPTR,{i16}")
_op(0x92, 2, "MOV {b},C")
_op(0x93, 1, "MOVC A,@A+DPTR")
_op(0x94, 2, "SUBB A,{i}")
_op(0x95, 2, "SUBB A,{d}")
_op(0xA0, 2, "ORL C,/{b}")
_op(0xA2, 2, "MOV C,{b}")
_op(0xA3, 1, "INC DPTR")
_op(0xA4, 1, "MUL AB")
_op(0xA5, 1, "DB 0A5h")
_op(0xB0, 2, "ANL C,/{b}")
_op(0xB2, 2, "CPL {b}")
_op(0xB3, 1, "CPL C")
_op(0xB4, 3, "CJNE A,{i},{r}")
_op(0xB5, 3, "CJNE A,{d},{r}")
_op(0xC0, 2, "PUSH {d}")
_op(0xC2, 2, "CLR {b}")
_op(0xC3, 1, "CLR C")
_op(0xC4, 1, "SWAP A")
_op(0xC5, 2, "XCH A,{d}")
_op(0xD0, 2, "POP {d}")
_op(0xD2, 2, "SETB {b}")
_op(0xD3, 1, "SETB C")
_op(0xD4, 1, "DA A")
_op(0xD5, 3, "DJNZ {d},{r}")
_op(0xE0, 1, "MOVX A,@DPTR")
_op(0xE4, 1, "CLR A")
_op(0xE5, 2, "MOV A,{d}")
_op(0xF0, 1, "MOVX @DPTR,A")
_op(0xF4, 1, "CPL A")
_op(0xF5, 2, "MOV {d},A")
for _n in range(2):
    _op(0x06 + _n, 1, f"INC @R{_n}")
    _op(0x16 + _n, 1, f"DEC @R{_n}")
    _op(0x26 + _n, 1, f"ADD A,@R{_n}")
    _op(0x36 + _n, 1, f"ADDC A,@R{_n}")
    _op(0x46 + _n, 1, f"ORL A,@R{_n}")
    _op(0x56 + _n, 1, f"ANL A,@R{_n}")
    _op(0x66 + _n, 1, f"XRL A,@R{_n}")
    _op(0x76 + _n, 2, f"MOV @R{_n},{{i}}")
    _op(0x86 + _n, 2, f"MOV {{d}},@R{_n}")
    _op(0x96 + _n, 1, f"SUBB A,@R{_n}")
    _op(0xA6 + _n, 2, f"MOV @R{_n},{{d}}")
    _op(0xB6 + _n, 3, f"CJNE @R{_n},{{i}},{{r}}")
    _op(0xC6 + _n, 1, f"XCH A,@R{_n}")
    _op(0xD6 + _n, 1, f"XCHD A,@R{_n}")
    _op(0xE2 + _n, 1, f"MOVX A,@R{_n}")
    _op(0xE6 + _n, 1, f"MOV A,@R{_n}")
    _op(0xF2 + _n, 1, f"MOVX @R{_n},A")
    _op(0xF6 + _n, 1, f"MOV @R{_n},A")
for _n in range(8):
    _op(0x08 + _n, 1, f"INC R{_n}")
    _op(0x18 + _n, 1, f"DEC R{_n}")
    _op(0x28 + _n, 1, f"ADD A,R{_n}")
    _op(0x38 + _n, 1, f"ADDC A,R{_n}")
    _op(0x48 + _n, 1, f"ORL A,R{_n}")
    _op(0x58 + _n, 1, f"ANL A,R{_n}")
    _op(0x68 + _n, 1, f"XRL A,R{_n}")
    _op(0x78 + _n, 2, f"MOV R{_n},{{i}}")
    _op(0x88 + _n, 2, f"MOV {{d}},R{_n}")
    _op(0x98 + _n, 1, f"SUBB A,R{_n}")
    _op(0xA8 + _n, 2, f"MOV R{_n},{{d}}")
    _op(0xB8 + _n, 3, f"CJNE R{_n},{{i}},{{r}}")
    _op(0xC8 + _n, 1, f"XCH A,R{_n}")
    _op(0xD8 + _n, 2, f"DJNZ R{_n},{{r}}")
    _op(0xE8 + _n, 1, f"MOV A,R{_n}")
    _op(0xF8 + _n, 1, f"MOV R{_n},A")
assert len(OPS) == 256, len(OPS)

SFR_NAMES = {0x80: "P0", 0x81: "SP", 0x82: "DPL", 0x83: "DPH", 0x87: "PCON", 0x88: "TCON", 0x89: "TMOD",
             0x8A: "TL0", 0x8B: "TL1", 0x8C: "TH0", 0x8D: "TH1", 0x90: "P1", 0x98: "SCON", 0x99: "SBUF",
             0xA0: "P2", 0xA8: "IE", 0xB0: "P3", 0xB8: "IP", 0xD0: "PSW", 0xE0: "ACC", 0xF0: "B"}


def _rel(addr, length, off):
    return (addr + length + (off - 256 if off >= 128 else off)) & 0xFFFF


def decode(code, addr):
    """Return (length, text, targets) for the instruction at addr. targets = static jump/call targets."""
    op = code[addr]
    length, t = OPS[op]
    b = [code[(addr + k) & 0xFFFF] for k in range(length)]
    targets = []
    f = {}
    if "{a11}" in t:
        tgt = ((addr + 2) & 0xF800) | ((op & 0xE0) << 3) | b[1]
        f["a11"] = f"{tgt:#06x}"
        targets.append(tgt)
    if "{a16}" in t:
        tgt = (b[1] << 8) | b[2]
        f["a16"] = f"{tgt:#06x}"
        targets.append(tgt)
    if "{i16}" in t:
        f["i16"] = f"#{(b[1] << 8) | b[2]:#06x}"
    if op == 0x85:
        f["d"], f["d2"] = _dname(b[1]), _dname(b[2])
    elif "{d}" in t:
        f["d"] = _dname(b[1])
    if "{b}" in t:
        f["b"] = f"{b[1]:#04x}"
    if "{i}" in t:
        # imm is the byte after the direct/bit operand when both exist
        idx = 2 if ("{d}" in t or "{b}" in t) and length == 3 else 1
        if op in (0xB4,) or (0xB6 <= op <= 0xBF):
            idx = 1
        f["i"] = f"#{b[idx]:#04x}"
    if "{r}" in t:
        tgt = _rel(addr, length, b[length - 1])
        f["r"] = f"{tgt:#06x}"
        targets.append(tgt)
    return length, t.format(**f), targets


def _dname(d):
    return SFR_NAMES.get(d, f"{d:#04x}")


def disasm(code, start, end):
    out = []
    a = start
    while a < end:
        n, t, _ = decode(code, a)
        out.append(f"{a:04x}: {' '.join(f'{code[a + k]:02x}' for k in range(n)):<9} {t}")
        a += n
    return "\n".join(out)


# ---------------------------------------------------------------- CPU
class Halt(Exception):
    pass


class CPU:
    """Instruction-level MCS-51. xread/xwrite hooks: dict addr -> callable."""

    def __init__(self, code):
        if len(code) > 0x10000:
            raise ValueError("code larger than 64 KB")
        self.code = bytearray(code) + bytearray(0x10000 - len(code))
        self.x = bytearray(0x10000)
        self.iram = bytearray(256)  # 0x00-0xFF indirect; 0x00-0x7F also direct
        self.sfr = bytearray(256)   # only 0x80-0xFF used
        self.pc = 0
        self.sfr[0x81] = 0x07
        self.xread_hooks = {}
        self.xwrite_hooks = {}
        self.xwrites = []           # (addr, value) log of every MOVX write
        self.call_stubs = {}        # code addr -> callable(cpu); executed instead of the call, then RET
        self.pc_hooks = {}          # code addr -> callable(cpu); runs before the instruction at addr
        self.steps = 0

    # ---- registers
    @property
    def a(self):
        return self.sfr[0xE0]

    @a.setter
    def a(self, v):
        self.sfr[0xE0] = v & 0xFF

    @property
    def psw(self):
        return self.sfr[0xD0]

    @property
    def cy(self):
        return self.sfr[0xD0] >> 7

    @cy.setter
    def cy(self, v):
        self.sfr[0xD0] = (self.sfr[0xD0] & 0x7F) | (0x80 if v else 0)

    @property
    def dptr(self):
        return (self.sfr[0x83] << 8) | self.sfr[0x82]

    @dptr.setter
    def dptr(self, v):
        self.sfr[0x83], self.sfr[0x82] = (v >> 8) & 0xFF, v & 0xFF

    @property
    def sp(self):
        return self.sfr[0x81]

    def _rbase(self):
        return self.sfr[0xD0] & 0x18

    def r(self, n):
        return self.iram[self._rbase() + n]

    def setr(self, n, v):
        self.iram[self._rbase() + n] = v & 0xFF

    # ---- memory
    def rd(self, d):
        return self.iram[d] if d < 0x80 else self.sfr[d]

    def wr(self, d, v):
        if d < 0x80:
            self.iram[d] = v & 0xFF
        else:
            self.sfr[d] = v & 0xFF

    def xr(self, addr):
        h = self.xread_hooks.get(addr)
        return (h() if h else self.x[addr]) & 0xFF

    def xw(self, addr, v):
        v &= 0xFF
        self.xwrites.append((addr, v))
        h = self.xwrite_hooks.get(addr)
        if h:
            h(v)
        self.x[addr] = v

    def bit_addr(self, b):
        if b < 0x80:
            return 0x20 + (b >> 3), b & 7
        return b & 0xF8, b & 7

    def rbit(self, b):
        d, k = self.bit_addr(b)
        return (self.rd(d) >> k) & 1

    def wbit(self, b, v):
        d, k = self.bit_addr(b)
        val = self.rd(d)
        self.wr(d, (val | (1 << k)) if v else (val & ~(1 << k)))

    def push(self, v):
        sp = (self.sp + 1) & 0xFF
        self.sfr[0x81] = sp
        self.iram[sp] = v & 0xFF

    def pop(self):
        sp = self.sp
        v = self.iram[sp]
        self.sfr[0x81] = (sp - 1) & 0xFF
        return v

    # ---- flags
    def _add(self, v, carry):
        a = self.a
        c = self.cy if carry else 0
        res = a + v + c
        cy = res > 0xFF
        ac = ((a & 0xF) + (v & 0xF) + c) > 0xF
        ov = ((a ^ res) & (v ^ res) & 0x80) != 0
        self._flags(cy, ac, ov)
        self.a = res

    def _subb(self, v):
        a = self.a
        c = self.cy
        res = a - v - c
        cy = res < 0
        ac = ((a & 0xF) - (v & 0xF) - c) < 0
        ov = ((a ^ v) & (a ^ res) & 0x80) != 0
        self._flags(cy, ac, ov)
        self.a = res & 0xFF

    def _flags(self, cy, ac, ov):
        p = self.sfr[0xD0] & ~0xC4
        self.sfr[0xD0] = p | (0x80 if cy else 0) | (0x40 if ac else 0) | (0x04 if ov else 0)

    # ---- execution
    def call(self, addr, max_steps=100000):
        """Call addr like LCALL from a sentinel return address; run until it returns."""
        sentinel = 0xFFFE
        self.push(sentinel & 0xFF)
        self.push(sentinel >> 8)
        sp0 = self.sp - 2
        self.pc = addr
        n = 0
        while self.pc != sentinel:
            self.step()
            n += 1
            if n > max_steps:
                raise Halt(f"no return after {max_steps} instructions (pc={self.pc:#06x})")
        if self.sp != sp0:
            raise Halt(f"stack unbalanced: sp {self.sp:#x} != {sp0:#x}")
        return n

    def step(self):
        pc = self.pc
        hook = self.pc_hooks.get(pc)
        if hook:
            hook(self)
        code = self.code
        op = code[pc]
        length = OPS[op][0]
        b1 = code[(pc + 1) & 0xFFFF]
        b2 = code[(pc + 2) & 0xFFFF]
        npc = (pc + length) & 0xFFFF
        self.steps += 1
        lo3 = op & 7
        hi = op & 0xF0
        if op & 0x0F == 0x01:  # AJMP / ACALL
            tgt = (npc & 0xF800) | ((op & 0xE0) << 3) | b1
            if op & 0x10:
                npc = self._do_call(npc, tgt)
            else:
                npc = tgt
            self.pc = npc
            return
        # register / indirect operand helpers
        if op & 0x0F >= 0x08:
            rn = op & 7
            opnd = ("r", rn)
        elif op & 0x0F in (0x06, 0x07):
            opnd = ("@", self.r(op & 1))
        else:
            opnd = None

        def get(o):
            return self.r(o[1]) if o[0] == "r" else self.iram[o[1]]

        def put(o, v):
            if o[0] == "r":
                self.setr(o[1], v)
            else:
                self.iram[o[1]] = v & 0xFF

        if op == 0x00:
            pass
        elif op == 0x02:
            npc = (b1 << 8) | b2
        elif op == 0x03:
            a = self.a
            self.a = (a >> 1) | ((a & 1) << 7)
        elif op == 0x04:
            self.a = self.a + 1
        elif op == 0x05:
            self.wr(b1, self.rd(b1) + 1)
        elif opnd and hi == 0x00:
            put(opnd, get(opnd) + 1)
        elif op == 0x10:
            if self.rbit(b1):
                self.wbit(b1, 0)
                npc = _rel(pc, 3, b2)
        elif op == 0x12:
            npc = self._do_call(npc, (b1 << 8) | b2)
        elif op == 0x13:
            a = self.a
            c = self.cy
            self.cy = a & 1
            self.a = (a >> 1) | (c << 7)
        elif op == 0x14:
            self.a = self.a - 1
        elif op == 0x15:
            self.wr(b1, self.rd(b1) - 1)
        elif opnd and hi == 0x10:
            put(opnd, get(opnd) - 1)
        elif op == 0x20:
            if self.rbit(b1):
                npc = _rel(pc, 3, b2)
        elif op in (0x22, 0x32):
            hi_ = self.pop()
            lo_ = self.pop()
            npc = (hi_ << 8) | lo_
        elif op == 0x23:
            a = self.a
            self.a = ((a << 1) | (a >> 7))
        elif hi in (0x20, 0x30) and lo3 >= 4 or (hi in (0x20, 0x30) and opnd):
            v = b1 if op & 0x0F == 4 else self.rd(b1) if op & 0x0F == 5 else get(opnd)
            self._add(v, hi == 0x30)
        elif op == 0x30:
            if not self.rbit(b1):
                npc = _rel(pc, 3, b2)
        elif op == 0x33:
            a = self.a
            c = self.cy
            self.cy = a >> 7
            self.a = (a << 1) | c
        elif op == 0x40:
            if self.cy:
                npc = _rel(pc, 2, b1)
        elif op == 0x50:
            if not self.cy:
                npc = _rel(pc, 2, b1)
        elif op == 0x60:
            if self.a == 0:
                npc = _rel(pc, 2, b1)
        elif op == 0x70:
            if self.a != 0:
                npc = _rel(pc, 2, b1)
        elif hi in (0x40, 0x50, 0x60) and (op & 0x0F) >= 2:
            fn = {0x40: lambda x, y: x | y, 0x50: lambda x, y: x & y, 0x60: lambda x, y: x ^ y}[hi]
            k = op & 0x0F
            if k == 2:
                self.wr(b1, fn(self.rd(b1), self.a))
            elif k == 3:
                self.wr(b1, fn(self.rd(b1), b2))
            elif k == 4:
                self.a = fn(self.a, b1)
            elif k == 5:
                self.a = fn(self.a, self.rd(b1))
            else:
                self.a = fn(self.a, get(opnd))
        elif op == 0x72:
            self.cy = self.cy | self.rbit(b1)
        elif op == 0x73:
            npc = (self.a + self.dptr) & 0xFFFF
        elif op == 0x74:
            self.a = b1
        elif op == 0x75:
            self.wr(b1, b2)
        elif opnd and hi == 0x70:
            put(opnd, b1)
        elif op == 0x80:
            npc = _rel(pc, 2, b1)
        elif op == 0x82:
            self.cy = self.cy & self.rbit(b1)
        elif op == 0x83:
            self.a = code[(self.a + npc) & 0xFFFF]
        elif op == 0x84:
            a, b = self.a, self.sfr[0xF0]
            if b == 0:
                self._flags(0, (self.psw >> 6) & 1, 1)
            else:
                self.a, self.sfr[0xF0] = a // b, a % b
                self._flags(0, (self.psw >> 6) & 1, 0)
        elif op == 0x85:
            self.wr(b2, self.rd(b1))
        elif opnd and hi == 0x80:
            self.wr(b1, get(opnd))
        elif op == 0x90:
            self.dptr = (b1 << 8) | b2
        elif op == 0x92:
            self.wbit(b1, self.cy)
        elif op == 0x93:
            self.a = code[(self.a + self.dptr) & 0xFFFF]
        elif hi == 0x90 and (lo3 >= 4 or opnd):
            v = b1 if op == 0x94 else self.rd(b1) if op == 0x95 else get(opnd)
            self._subb(v)
        elif op == 0xA0:
            self.cy = self.cy | (1 - self.rbit(b1))
        elif op == 0xA2:
            self.cy = self.rbit(b1)
        elif op == 0xA3:
            self.dptr = (self.dptr + 1) & 0xFFFF
        elif op == 0xA4:
            r = self.a * self.sfr[0xF0]
            self.a, self.sfr[0xF0] = r & 0xFF, r >> 8
            self._flags(0, (self.psw >> 6) & 1, r > 0xFF)
        elif op == 0xA5:
            raise Halt(f"reserved opcode A5 at {pc:#06x}")
        elif opnd and hi == 0xA0:
            put(opnd, self.rd(b1))
        elif op == 0xB0:
            self.cy = self.cy & (1 - self.rbit(b1))
        elif op == 0xB2:
            self.wbit(b1, 1 - self.rbit(b1))
        elif op == 0xB3:
            self.cy = 1 - self.cy
        elif hi == 0xB0 and (lo3 >= 4 or opnd):
            if op == 0xB4:
                x, y = self.a, b1
            elif op == 0xB5:
                x, y = self.a, self.rd(b1)
            else:
                x, y = get(opnd), b1
            self.cy = x < y
            if x != y:
                npc = _rel(pc, 3, b2)
        elif op == 0xC0:
            self.push(self.rd(b1))
        elif op == 0xC2:
            self.wbit(b1, 0)
        elif op == 0xC3:
            self.cy = 0
        elif op == 0xC4:
            a = self.a
            self.a = ((a << 4) | (a >> 4))
        elif op == 0xC5:
            a = self.a
            self.a = self.rd(b1)
            self.wr(b1, a)
        elif opnd and hi == 0xC0:
            a = self.a
            self.a = get(opnd)
            put(opnd, a)
        elif op == 0xD0:
            self.wr(b1, self.pop())
        elif op == 0xD2:
            self.wbit(b1, 1)
        elif op == 0xD3:
            self.cy = 1
        elif op == 0xD4:
            a = self.a
            if (a & 0xF) > 9 or (self.psw >> 6) & 1:
                a += 6
            if (a >> 4) > 9 or self.cy or a > 0xFF:
                a += 0x60
            if a > 0xFF:
                self.cy = 1
            self.a = a
        elif op == 0xD5:
            v = (self.rd(b1) - 1) & 0xFF
            self.wr(b1, v)
            if v:
                npc = _rel(pc, 3, b2)
        elif op in (0xD6, 0xD7):
            i = self.r(op & 1)
            a, m = self.a, self.iram[i]
            self.a = (a & 0xF0) | (m & 0x0F)
            self.iram[i] = (m & 0xF0) | (a & 0x0F)
        elif 0xD8 <= op <= 0xDF:
            v = (self.r(op & 7) - 1) & 0xFF
            self.setr(op & 7, v)
            if v:
                npc = _rel(pc, 2, b1)
        elif op == 0xE0:
            self.a = self.xr(self.dptr)
        elif op in (0xE2, 0xE3):
            self.a = self.xr((self.sfr[0xA0] << 8) | self.r(op & 1))
        elif op == 0xE4:
            self.a = 0
        elif op == 0xE5:
            self.a = self.rd(b1)
        elif opnd and hi == 0xE0:
            self.a = get(opnd)
        elif op == 0xF0:
            self.xw(self.dptr, self.a)
        elif op in (0xF2, 0xF3):
            self.xw((self.sfr[0xA0] << 8) | self.r(op & 1), self.a)
        elif op == 0xF4:
            self.a = ~self.a
        elif op == 0xF5:
            self.wr(b1, self.a)
        elif opnd and hi == 0xF0:
            put(opnd, self.a)
        else:
            raise Halt(f"unhandled opcode {op:#04x} at {pc:#06x}")
        # parity bit (PSW.0) follows A
        self.sfr[0xD0] = (self.sfr[0xD0] & 0xFE) | (bin(self.a).count("1") & 1)
        self.pc = npc

    def _do_call(self, ret, tgt):
        stub = self.call_stubs.get(tgt)
        if stub is not None:
            stub(self)
            return ret
        self.push(ret & 0xFF)
        self.push(ret >> 8)
        return tgt
