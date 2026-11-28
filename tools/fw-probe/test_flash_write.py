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


# Command counts per attempt on a fresh mock (counter 0): the realign sends 1 setup + 43 data F8
# reports; F7 reports (33 per page) before the body check: erase poll (3 pages), realign (43 page
# reads), second erase poll (3 pages).
F8_REALIGN = 44
F7_BODY_VERIFY = 3 * 33 + 43 * 33 + 3 * 33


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
        # As the firmware (0x8F62): the byte counter (XDATA 0x0000/1) and buffer (0x0008) persist;
        # the setup report does NOT clear the counter, only a completed page program does.
        self.wr_buf = bytearray(0x1010)
        self.wr_count = 0
        self.wr_len = 0
        self.f7_resets_count = False  # not the stock firmware (simulated); keeps realign honest
        self.erase_fail_at = set()    # 1-based erase numbers that do nothing
        self.n_erases = 0
        self.ignore_f8 = False        # write path dead (protection, pin mux)
        self.corrupt_sig_writes = 0   # the next N signature programs (page 0, data[0] 3C) go wrong
        self.corrupt_writes = 0      # the next N erases (2 per attempt): page 0 gets one bit flipped
        self.corrupt_now = False
        self.corrupt_body_writes = 0  # the next N erases (2 per attempt): page 1 gets one bit flipped
        self.corrupt_body_now = False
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
                if self.f7_resets_count:
                    self.wr_count = 0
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
            elif self.ignore_f8:
                pass
            else:
                self.wr_buf[self.wr_count:self.wr_count + 6] = bytes(cmd[2:8])
                self.wr_count += 6
                if self.wr_count >= self.wr_len:
                    self.wr_count = 0
                    data = bytearray(self.wr_buf[:self.wr_len])
                    if self.corrupt_now and self.wr_addr == 0:
                        data[17] ^= 0x01
                    if self.corrupt_body_now and self.wr_addr == 0x100:
                        data[5] ^= 0x01
                    if self.corrupt_sig_writes and self.wr_addr == 0 and data[0] == 0x3C:
                        self.corrupt_sig_writes -= 1
                        data[1] ^= 0x01
                    for i, v in enumerate(data):
                        self.flash[self.wr_addr + i] &= v   # NOR: program clears bits only
        elif op == 0xFE:
            self.corrupt_now = self.corrupt_writes > 0
            self.corrupt_writes -= self.corrupt_now
            self.corrupt_body_now = self.corrupt_body_writes > 0
            self.corrupt_body_writes -= self.corrupt_body_now
            self.n_erases += 1
            if self.n_erases in self.erase_fail_at:
                pass
            elif self.erase_fails:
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
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 2)   # erase, realign, erase

    def test_never_sends_ff(self):
        card = MockCard(self.old)
        card.corrupt_writes = 4
        run(card, self.new)
        self.assertFalse([c for c in card.sent if c[0] == 0xFF])
        with self.assertRaises(RuntimeError):
            fw.Flasher(card)._set([0xFF])

    def test_retry_after_bad_readback(self):
        card = MockCard(self.old)
        card.corrupt_writes = 4            # attempts 1 and 2 bad
        code, _ = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 6)

    def test_restore_when_write_keeps_failing(self):
        card = MockCard(self.old)
        card.corrupt_writes = 6            # all three write attempts fail, the restore works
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
        self.assertEqual(setups[0], bytes([0xF8, 1, 0, 0xFF, 0, 1, 0, 0]))   # realign page
        self.assertEqual(len(setups), 1 + used_pages + 1)    # page 0 twice (signature last)
        self.assertEqual(setups[1], bytes([0xF8, 1, 0, 1, 0, 1, 0, 0]))
        data = [c for c in card.sent if c[0] == 0xF8 and c[1] == 0]
        self.assertEqual(len(data), 43 + 43 * (used_pages + 1))

    def test_header_page_written_last(self):
        card = MockCard(self.old)
        code, _ = run(card, self.new)
        self.assertEqual(code, 0)
        setups = [c for c in card.sent if c[0] == 0xF8 and c[1] == 1]
        addrs = [(c[2] << 16) | (c[3] << 8) | c[4] for c in setups if c[3] != 0xFF]
        used_pages = (len(self.new.rstrip(b"\xff")) + 255) // 256
        self.assertEqual(addrs, [p * 256 for p in range(1, used_pages)] + [0, 0])

        def page_setups(op, lo, hi):
            return [(c[2] << 16) | (c[3] << 8) | c[4] for c in card.sent[lo:hi] if c[0] == op and c[1] == 1]
        idx = [i for i, c in enumerate(card.sent) if c[0] == 0xF8 and c[1] == 1]
        i_header1, i_sig = idx[-2], idx[-1]
        # every body page is read back before page 0 is written
        self.assertEqual(page_setups(0xF7, idx[-3], i_header1), [p * 256 for p in range(1, used_pages)])
        # the whole flash is read back before the signature is programmed
        self.assertEqual(page_setups(0xF7, i_header1, i_sig), list(range(0, fw.FLASH_SIZE, 256)))
        # the first page-0 pass leaves the signature bytes FF; the second programs only them
        p0 = [c for c in card.sent[i_header1:i_sig] if c[0] == 0xF8 and c[1] == 0]
        self.assertEqual(p0[0][2:4], b"\xff\xff")
        sig = [c for c in card.sent[i_sig:] if c[0] == 0xF8 and c[1] == 0]
        self.assertEqual(sig[0][2:4], b"\x3c\xc3")
        self.assertEqual(b"".join(c[2:8] for c in sig)[2:256], b"\xff" * 254)

    def test_failed_final_readback_never_signs(self):
        card = MockCard(self.old)
        card.corrupt_writes = 100                # page 0 content bad in every attempt and restore
        code, logs = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertEqual(bytes(card.flash[:2]), b"\xff\xff")
        self.assertTrue(any("signature not written" in m for m in logs))

    def test_hid_error_during_body_verify(self):
        card = MockCard(self.old)
        card.fail = {0xF7: (F7_BODY_VERIFY + 50, OSError)}   # inside the body check
        code, _ = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertGreaterEqual(card.reopens, 1)

    def test_interrupt_during_header_pass_leaves_no_signature(self):
        card = MockCard(self.old)
        used_pages = (len(self.new.rstrip(b"\xff")) + 255) // 256
        card.fail = {0xF8: (F8_REALIGN + (used_pages - 1) * 44 + 10, KeyboardInterrupt)}   # page 0, pass 1
        code, _ = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertEqual(bytes(card.flash[:2]), b"\xff\xff")

    def test_restore_path_signs_last(self):
        card = MockCard(self.old)
        card.corrupt_writes = 6                  # the three write attempts fail, the restore works
        code, _ = run(card, self.new)
        self.assertEqual(code, 2)
        last_erase = max(i for i, c in enumerate(card.sent) if c[0] == 0xFE)
        addrs = [(c[2] << 16) | (c[3] << 8) | c[4] for c in card.sent[last_erase:]
                 if c[0] == 0xF8 and c[1] == 1]
        self.assertTrue(addrs)
        self.assertEqual(addrs[-2:], [0, 0])
        self.assertNotIn(0, addrs[:-2])

    def test_bad_body_never_gets_a_header(self):
        card = MockCard(self.old)
        card.corrupt_body_writes = 100           # every write and restore attempt: page 1 bad
        code, logs = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertEqual(bytes(card.flash[:256]), b"\xff" * 256)   # no 3C C3 signature
        self.assertFalse([c for c in card.sent if c[0] == 0xF8 and c[1] == 1 and c[2:5] == b"\0\0\0"])
        self.assertTrue(any("header not written" in m for m in logs))

    def test_bad_body_retry_succeeds(self):
        card = MockCard(self.old)
        card.corrupt_body_writes = 2
        code, _ = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 4)

    def test_interrupt_mid_body_leaves_no_signature(self):
        card = MockCard(self.old)
        card.fail = {0xF8: (200, KeyboardInterrupt)}   # inside the body of attempt 1
        code, _ = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertEqual(bytes(card.flash[:256]), b"\xff" * 256)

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
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 4)

    def test_hid_error_during_readback(self):
        card = MockCard(self.old)
        card.fail = {0xF7: (F7_BODY_VERIFY + 18 * 33 + 300, OSError)}   # inside the first full read-back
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

    def test_realign_after_leftover_counter(self):
        for leftover in (6, 60, 246, 252):
            card = MockCard(self.old)
            card.wr_count = leftover                 # a previous write was cut off mid-page
            code, _ = run(card, self.new)
            self.assertEqual(code, 0, leftover)
            self.assertEqual(bytes(card.flash), self.new)

    def test_leftover_counter_breaks_writes_without_realign(self):
        card = MockCard(self.old)
        card.wr_count = 60
        orig = fw.Flasher.realign
        fw.Flasher.realign = lambda self: False      # the old procedure
        try:
            code, _ = run(card, self.new)
        finally:
            fw.Flasher.realign = orig
        self.assertEqual(code, 3)                    # shifted pages in every attempt and restore

    def test_rerun_after_mid_page_interrupt(self):
        card = MockCard(self.old)
        card.fail = {0xF8: (F8_REALIGN + 3 * 44 + 10, KeyboardInterrupt)}   # mid page 4
        code, _ = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertNotEqual(card.wr_count, 0)
        card.fail = {}
        code, _ = run(card, self.old)                # a new run (new Flasher), as --restore-backup
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.old)

    def test_reads_reset_counter(self):
        card = MockCard(self.old)
        card.f7_resets_count = True
        card.wr_count = 60
        code, logs = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 1)   # no second erase needed
        self.assertTrue(any("no page program seen" in m for m in logs))

    def test_counter_over_page_with_blank_buffer(self):
        card = MockCard(self.old)
        card.wr_count = 300                      # >= 256: the first report programs only FF
        card.wr_buf[:] = b"\xff" * len(card.wr_buf)
        code, _ = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 2)   # first attempt worked

    def test_second_erase_not_done_is_caught(self):
        card = MockCard(self.old)
        card.erase_fail_at = {2}                 # the erase after the realign does nothing
        code, logs = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertIn("  erase not confirmed", logs)

    def test_dead_write_path_never_signs(self):
        card = MockCard(self.old)
        card.ignore_f8 = True
        code, logs = run(card, self.new)
        self.assertEqual(code, 3)
        self.assertTrue(any("no page program seen" in m for m in logs))
        self.assertTrue(any("header not written" in m for m in logs))

    def test_signature_pass_failure_fails_attempt(self):
        card = MockCard(self.old)
        card.corrupt_sig_writes = 1
        code, logs = run(card, self.new)
        self.assertEqual(code, 0)
        self.assertEqual(bytes(card.flash), self.new)
        self.assertEqual(sum(1 for c in card.sent if c[0] == 0xFE), 4)
        self.assertTrue(any("after writing the signature" in m for m in logs))

    def test_image_using_last_page_refused(self):
        img = bytearray(self.new)
        img[-1] = 0x00
        with self.assertRaises(SystemExit):
            fw.check_image(bytes(img), allow_unknown=True)

    def test_unknown_image_refused(self):
        with self.assertRaises(SystemExit):
            fw.check_image(self.new)              # synthetic image: not in KNOWN_IMAGES

    @unittest.skipUnless(os.path.exists(pg.BACKUP), "stock backup not present")
    def test_known_images_match_builds(self):
        stock = pg.load_backup(pg.BACKUP)
        built = {hashlib.sha256(i).hexdigest() for i in
                 (stock, pg.build_timestamp(stock), pg.build_genlock(stock, hook=False)[0],
                  pg.build_genlock(stock)[0], pg.build_genlock(stock, defaults=pg.FW44_DEFAULTS)[0],
                  pg.build_genlock(stock, defaults=pg.FW45B_DEFAULTS, sb=True)[0],
                  pg.build_genlock(stock, defaults=pg.FW45_DEFAULTS, sb=True)[0])}
        superseded = {"ab13d6b7d4b3ae1509bc362aad3a6628d5a40fa246c9cf8b013bdd7e21291341"}  # FW4.5
        self.assertEqual(built | superseded, set(fw.KNOWN_IMAGES))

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
