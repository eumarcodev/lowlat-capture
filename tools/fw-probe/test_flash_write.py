"""Offline tests of flash_write.py against a simulated card (no HID, no card needed).

The mock implements the vendor HID protocol as our firmware's handlers do (B5/B6/C5/C6, F7 read,
F8 page write with 6 data bytes per report, FE whole-chip erase) on a NOR-flash model (programming
can only clear bits), with fault injection.

Usage: python -I test_flash_write.py [-v]
"""
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flash_write as fw  # noqa: E402
import patch_genlock as pg  # noqa: E402


def make_image(fill=0x11, code_len=0x1000):
    img = bytearray(b"\xff" * fw.FLASH_SIZE)
    img[0:2] = b"\x3c\xc3"
    img[2], img[3] = code_len >> 8, code_len & 0xFF
    img[0x0C:0x10] = b"\x19\x04\x09\x10"
    for i in range(code_len):
        img[pg.HEADER_LEN + i] = (fill + i * 7) & 0xFF
    h, c = pg.checksums(img, code_len)
    end = pg.HEADER_LEN + code_len
    img[end:end + 4] = bytes([h >> 8, h & 0xFF, c >> 8, c & 0xFF])
    pg.verify(img)
    return bytes(img)


class MockCard:
    def __init__(self, flash, streaming=False):
        self.flash = bytearray(flash)
        self.sent = []
        self.reply = bytes(8)
        self.streaming = streaming
        self.f1ac = 0
        self.xdata = {}
        self.sfr = {0xA0: 0x00, 0xB0: 0xFF}
        self.rd_addr = 0
        self.wr_addr = None
        self.wr_buf = bytearray()
        self.wr_len = 0
        self.corrupt_writes = 0      # the next N erase+write cycles flip one bit in page 0
        self.corrupt_now = False
        self.erase_fails = 0         # next N erases do nothing
        self.erase_delay_reads = 0   # erased pages read as old content for N page reads
        # fault injection: raise on the Nth command of a kind (counted from the first FE)
        self.fail = {}               # op -> (n, exception class); FE fails AFTER erasing (stall)
        self.counts = {}
        self.erased_once = False
        self.reopens = 0

    def reopen(self):
        self.reopens += 1
        return True

    def set(self, cmd):
        assert len(cmd) == 8
        op = cmd[0]
        if op == 0xFE:
            self.erased_once = True
        if self.erased_once and op in self.fail:
            self.counts[op] = self.counts.get(op, 0) + 1
            n, exc = self.fail[op]
            if self.counts[op] == n:
                if op == 0xFE:
                    self._do(cmd)            # the chip erases, the host call times out
                raise exc(f"injected failure on {op:#04x} #{n}")
        self._do(cmd)

    def _do(self, cmd):
        self.sent.append(bytes(cmd))
        op = cmd[0]
        if op == 0xB5:
            a = (cmd[1] << 8) | cmd[2]
            if a == 0xF1AC:
                if self.streaming:
                    self.f1ac = (self.f1ac + 0x68) & 0xFF
                v = self.f1ac
            else:
                v = self.xdata.get(a, 0)
            self.reply = bytes([0xB5, cmd[1], cmd[2], v, 0, 0, 0, 0])
        elif op == 0xB6:
            self.xdata[(cmd[1] << 8) | cmd[2]] = cmd[3]
        elif op == 0xC5:
            self.reply = bytes([0xC5, cmd[1], self.sfr.get(cmd[1], 0), 0, 0, 0, 0, 0])
        elif op == 0xC6:
            self.sfr[cmd[1]] = cmd[2]
        elif op == 0xF7:
            if cmd[1] == 1:
                self.rd_addr = (cmd[2] << 16) | (cmd[3] << 8) | cmd[4]
            else:
                offs = (cmd[5] << 8) | cmd[6]
                a = (self.rd_addr + offs) & 0xFFFF
                data = bytes(self.flash[a:a + 8])
                if self.erase_delay_reads:
                    self.erase_delay_reads -= 1
                    data = b"\x00" * 8
                self.reply = data
        elif op == 0xF8:
            if cmd[1] == 1:
                self.wr_addr = (cmd[2] << 16) | (cmd[3] << 8) | cmd[4]
                self.wr_len = (cmd[5] << 8) | cmd[6]
                self.wr_buf = bytearray()
            else:
                self.wr_buf += bytes(cmd[2:8])
                if len(self.wr_buf) >= self.wr_len:
                    data = self.wr_buf[:self.wr_len]
                    if self.corrupt_now and self.wr_addr == 0:
                        data[17] ^= 0x01
                    for i, v in enumerate(data):
                        self.flash[self.wr_addr + i] &= v   # NOR: program clears bits only
                    self.wr_buf = bytearray()
                    self.wr_len = 1 << 30
        elif op == 0xFE:
            self.corrupt_now = self.corrupt_writes > 0
            self.corrupt_writes -= self.corrupt_now
            if self.erase_fails:
                self.erase_fails -= 1
            else:
                self.flash[:] = b"\xff" * fw.FLASH_SIZE
        else:
            raise AssertionError(f"unexpected command {op:#04x}")

    def get(self):
        return self.reply


def run(card, image, expect=None, rom_mode=False, restore_backup=False):
    logs = []
    now = [0.0]

    def sleep(s):
        now[0] += s

    fl = fw.Flasher(card, log=logs.append, sleep=sleep, clock=lambda: now[0])
    old = hashlib.sha256(bytes(card.flash)).hexdigest()
    code = fw.write_image(fl, image, None if restore_backup else (expect or old), rom_mode=rom_mode,
                          log=logs.append, restore_backup=restore_backup, allow_unknown=True)
    return code, logs


class FlashWriteTests(unittest.TestCase):
    def setUp(self):
        self.old = make_image(0x11)
        self.new = make_image(0x5A, code_len=0x1234)

    def writes(self, card):
        return [c for c in card.sent if c[0] in (0xF8, 0xFE)]

    def test_success(self):
        card = MockCard(self.old)
        code, logs = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertTrue(any("VERIFIED" in m for m in logs))
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 1)

    def test_never_sends_ff(self):
        card = MockCard(self.old)
        card.corrupt_writes = 4
        run(card, self.new)
        self.assertFalse([c for c in card.sent if c[0] == 0xFF])
        with self.assertRaises(RuntimeError):
            fw.Flasher(card)._set([0xFF])

    def test_retry_after_bad_readback(self):
        card = MockCard(self.old)
        card.corrupt_writes = 2
        code, _ = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 3)

    def test_restore_when_write_keeps_failing(self):
        card = MockCard(self.old)
        card.corrupt_writes = 3            # all three write attempts fail, the restore works
        code, logs = run(card, self.new)
        self.assertEqual(code, 2)
        self.assertEqual(bytes(card.flash), self.old)

    def test_restore_fails_says_do_not_unplug(self):
        card = MockCard(self.old)
        card.corrupt_writes = 100
        code, logs = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertIn("DO NOT UNPLUG", logs[-1])

    def test_erase_not_confirmed_retries(self):
        card = MockCard(self.old)
        card.erase_fails = 1
        code, _ = run(card, self.new)
        self.assertEqual(code, 0)

    def test_refuses_wrong_current_sha(self):
        card = MockCard(self.old)
        code, _ = run(card, self.new, expect="00" * 32)
        self.assertEqual(code, 1)
        self.assertEqual(self.writes(card), [])

    def test_refuses_while_streaming(self):
        card = MockCard(self.old, streaming=True)
        code, _ = run(card, self.new)
        self.assertEqual(code, 1)
        self.assertEqual(self.writes(card), [])

    def test_rom_mode_skips_stream_check(self):
        card = MockCard(self.old, streaming=True)   # ROM has no output counter; not consulted
        code, _ = run(card, self.new, rom_mode=True)
        self.assertEqual(code, 0)

    def test_refuses_bad_image(self):
        bad = bytearray(self.new)
        bad[0x100] ^= 1                              # code checksum now wrong
        card = MockCard(self.old)
        with self.assertRaises(SystemExit):
            run(card, bytes(bad))
        self.assertEqual(card.sent, [])

    def test_same_image_does_nothing(self):
        card = MockCard(self.old)
        code, _ = run(card, self.old)
        self.assertEqual(code, 0)
        self.assertEqual(self.writes(card), [])

    def test_page_protocol(self):
        card = MockCard(self.old)
        run(card, self.new)
        setups = [c for c in card.sent if c[0] == 0xF8 and c[1] == 1]
        used_pages = (len(self.new.rstrip(b"\xff")) + 255) // 256
        self.assertEqual(len(setups), used_pages)
        self.assertEqual(setups[1], bytes([0xF8, 1, 0, 1, 0, 1, 0, 0]))
        data = [c for c in card.sent if c[0] == 0xF8 and c[1] == 0]
        self.assertEqual(len(data), 43 * used_pages)

    def test_hid_error_on_erase_stall(self):
        card = MockCard(self.old)
        card.fail = {0xFE: (1, OSError)}         # erase happens, the request times out
        code, logs = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertGreaterEqual(card.reopens, 1)

    def test_hid_error_on_100th_write(self):
        card = MockCard(self.old)
        card.fail = {0xF8: (100, OSError)}
        code, logs = run(card, self.new)
        self.assertEqual(code, 0)                # attempt 1 fails, attempt 2 succeeds
        self.assertEqual(bytes(card.flash), self.new)
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 2)

    def test_hid_error_during_readback(self):
        card = MockCard(self.old)
        card.fail = {0xF7: (900, OSError)}       # inside the first full read-back
        code, logs = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)

    def test_hid_dead_after_erase_says_do_not_unplug(self):
        card = MockCard(self.old)
        orig = card.set

        def always_fail_after_erase(cmd):
            if card.erased_once and cmd[0] in (0xF8, 0xF7):
                raise OSError("device gone")
            orig(cmd)
        card.set = always_fail_after_erase
        code, logs = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertTrue(any("DO NOT UNPLUG" in m for m in logs))
        self.assertIn("restore-backup", "".join(logs))

    def test_ctrl_c_during_write(self):
        card = MockCard(self.old)
        card.fail = {0xF8: (50, KeyboardInterrupt)}
        code, logs = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertTrue(any("ABORTED" in m for m in logs))
        self.assertTrue(any("current flash sha256 now" in m for m in logs))
        self.assertEqual(logs[-1], "DO NOT UNPLUG THE CARD.")

    def test_unexpected_exception_during_write(self):
        card = MockCard(self.old)
        card.fail = {0xF8: (10, ValueError)}
        code, logs = run(card, self.new)
        self.assertEqual(code, 3)

    def test_unknown_image_refused(self):
        with self.assertRaises(SystemExit):
            fw.check_image(self.new)              # synthetic image: not in KNOWN_IMAGES

    @unittest.skipUnless(os.path.exists(pg.BACKUP), "stock backup not present")
    def test_known_images_match_builds(self):
        stock = pg.load_backup(pg.BACKUP)
        built = {hashlib.sha256(i).hexdigest() for i in
                 (stock, pg.build_timestamp(stock), pg.build_genlock(stock, hook=False)[0],
                  pg.build_genlock(stock)[0])}
        self.assertEqual(built, set(fw.KNOWN_IMAGES))

    @unittest.skipUnless(os.path.exists(pg.BACKUP), "stock backup not present")
    def test_restore_backup_from_any_content(self):
        stock = pg.load_backup(pg.BACKUP)
        garbage = bytes((i * 31) & 0xFF for i in range(fw.FLASH_SIZE))
        card = MockCard(garbage)
        code, logs = run(card, stock, restore_backup=True)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), stock)
        with self.assertRaises(SystemExit):        # only the backup may be written this way
            run(MockCard(garbage), pg.build_timestamp(stock), restore_backup=True)

    @unittest.skipUnless(os.path.exists(pg.BACKUP), "stock backup not present")
    def test_real_images_round_trip(self):
        stock = pg.load_backup(pg.BACKUP)
        for img in (pg.build_timestamp(stock), pg.build_genlock(stock, hook=False)[0], stock):
            card = MockCard(stock)
            code, _ = run(card, img)
            self.assertEqual(code, 0)
            self.assertEqual(bytes(card.flash), img)


if __name__ == "__main__":
    unittest.main()
