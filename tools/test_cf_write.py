"""A card that is slow to take a write (v2.31). Roland's boot ROM looks 65535 times whether the card wants the data, then gives up; the recorder does not
look at the error, so that block of a take keeps the card's old content. PWRITE (cf_patch.py) waits longer and asks again.
The boot ROM's own code runs against a virtual card (ide_model) that stays busy for a number of looks after the write command.

usage: python -I tools/test_cf_write.py card_build_raw.bin [case number]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_patch, ide_model, test_cf

BUF, LBA = 0x4A0000, 1000


class Card(ide_model.CFCard):
    busy, left, fail, never = 0, 0, 0, False                          # fail = this many write commands end in an error first
    def command(self, c):
        super().command(c)
        if c != 0x30 or self.dir != 'out': return
        if self.fail: self.fail -= 1; self.dir = None; self.status, self.err = 0x51, 0x04; return
        self.left = 1 << 40 if self.never else self.busy; self.status = 0x80 if self.left else 0x58


class Emu(ide_model.IdeEmu):
    def rb(self, a):
        if a & 0xFFFFFF == 0x60001C and self.card.left:
            self.card.left -= 1; self.card.status = 0x80 if self.card.left else 0x58
        return super().rb(a)


ide_model.CFCard, ide_model.IdeEmu = Card, Emu
OLD = bytes([0xEE])
DATA = lambda n, k=7: bytes((i * k + (i >> 9)) & 0xFF for i in range(512 * n))


def machine(image):
    e, card = test_cf.make(image, OLD * (512 * 4000), 'generic-2gb', True); e.call(0xF30, limit=5_000_000)
    e.ww(0x40101E, 0); e.wl(cf_patch.WLOG, 0); e.wb(cf_patch.WLOG + 4, 0); return e, card


def write(e, card, entry, n=64, lba=LBA, data=None):
    data = data or DATA(n); e.ram[BUF - 0x400000:BUF - 0x400000 + len(data)] = data
    e.er[7] = 0x43F000; e.push32(BUF); e.er[0] = lba; e.s8(9, n)
    for i in (2, 3, 4, 5, 6): e.er[i] = 0x11110000 * i + i
    sp = e.er[7]; e.steps = 0; e.call(entry, sp=sp, limit=60_000_000); kept = all(e.er[i] == 0x11110000 * i + i for i in (2, 3, 4, 5, 6))
    e.steps = 0; e.call(test_cf.IDLE, limit=60_000_000); got = bytes(card.img[lba * 512:(lba + n) * 512])
    return ('new' if got == data else 'old' if got == OLD * len(data) else 'mixed'), kept


def main(path, only=None):
    image = open(path, 'rb').read(); fails = []; W = cf_patch.WLOG
    def check(ok, text): print(('  ok   ' if ok else '  FAIL ') + text); ok or fails.append(text)
    def log(e): return e.rb(W + 2), e.rb(W + 3), e.rb(W + 4)
    def c0():
        e, card = machine(image); card.busy = 200000; r, _ = write(e, card, cf_patch.ROM_WRITE)
        check(r == 'old' and e.rw(0x40101E) == 2 and e.rb(0x401000) == 0, "Roland's write, a slow card: given up, busy flag clear, the old content is still there (%s)" % r)
    def c1():
        for n in (1, 64):
            e, card = machine(image); r, kept = write(e, card, cf_patch.PWRITE, n); check(r == 'new' and kept and log(e) == (0, 0, 0) and not e.rw(0x40101E), 'ours, a quick card, %d sectors: written, registers kept, nothing counted' % n)
        a, b = machine(image), machine(image); a[0], b[0]; write(*a, cf_patch.ROM_WRITE); write(*b, cf_patch.PWRITE)
        check(a[1].log[-1] == b[1].log[-1] and a[1].img == b[1].img, "the same command and the same card content as Roland's write")
    def c2():
        e, card = machine(image); card.busy = 200000; r, kept = write(e, card, cf_patch.PWRITE)
        check(r == 'new' and kept and log(e) == (1, 0, 0) and e.rw(W) == 200000 >> 8, 'ours, a slow card: written, counted once, longest wait %d (%s, %s)' % (e.rw(W), r, log(e)))
        card.busy = 0; r, _ = write(e, card, cf_patch.PWRITE, 64, 2000, DATA(64, 5)); check(r == 'new' and log(e) == (1, 0, 0), 'the next write is a normal one')
    def c3():
        e, card = machine(image); card.fail = 2; r, kept = write(e, card, cf_patch.PWRITE); check(r == 'new' and kept and log(e) == (0, 0, 0), 'two errors, then it takes it: written (%s, %s)' % (r, log(e)))
        e, card = machine(image); card.fail = 9; r, kept = write(e, card, cf_patch.PWRITE); check(r == 'old' and kept and log(e) == (0, 1, 0) and e.rw(0x40101E) == 2 and not e.rb(0x401000), 'only errors: it ends, with an error, counted as lost (%s, %s)' % (r, log(e)))
        card.fail = 0; r, _ = write(e, card, cf_patch.PWRITE); check(r == 'new' and log(e) == (0, 1, 1), 'the error it left is noticed by the next write, which works')
    def c4():
        keep = cf_patch.WR_LOOKS, cf_patch.WR_TRIES
        img = bytearray(image); o = cf_patch.PWRITE - 0x100000; body = bytes(img[o:o + 0x200]); long = b'\x7a\x21' + cf_patch.WR_LOOKS.to_bytes(4, 'big')
        check(body.count(long) == 3, 'both waits have an end (and the look whether it was reached)'); img[o:o + 0x200] = body.replace(long, b'\x7a\x21' + (0x18000).to_bytes(4, 'big'))    # (shorter, so that the test ends)
        e, card = machine(bytes(img)); card.never = True; r, kept = write(e, card, cf_patch.PWRITE); asked = sum(c[0] == 0x30 for c in card.log if isinstance(c, tuple)); print('       writes asked:', asked, card.log[-3:]); check(r == 'old' and kept and log(e) == (1, 1, 0) and not e.rb(0x401000) and e.rw(0x40101E) == 2, 'a card that never answers: it ends, counted as lost (%s)' % (log(e),))
    def c5():
        for a, v, t in ((0x401014, 1, 'a Zip'), (0x401001, 0, 'no drive'), (0x401002, 0, 'a card without LBA')):
            e, card = machine(image); e.wb(a, v); seen = []; step = e.step
            def look():
                if e.pc == cf_patch.ROM_WRITE: seen.append((e.g32(0), e.g8(9), e.rl(e.er[7] + 4), e.er[2])); e.pc = RTS
                step()
            RTS = test_cf.IDLE + 8; e.step = look
            e.er[7] = 0x43F000; e.push32(BUF); e.er[0] = LBA; e.s8(9, 64); e.er[2] = 77; e.call(cf_patch.PWRITE, sp=e.er[7]); check(seen == [(LBA, 64, BUF, 77)], "%s: Roland's own write, same arguments" % t)
        e, card = machine(image); e.er[7] = 0x43F000; e.push32(BUF); e.er[0] = 3990; e.s8(9, 64); e.call(cf_patch.PWRITE, sp=e.er[7]); check(e.rw(0x40101E) == 0x800E, 'past the end of the card: error 800E, as before')
        d = open(os.path.join(test_cf.DUMP, 'BOOTROM.BIN'), 'rb').read(); check(int.from_bytes(d[cf_patch.WR_GO:cf_patch.WR_GO + 4], 'big') == cf_patch.WR_CHECK and d[cf_patch.WR_OUT:cf_patch.WR_OUT + 8].hex() == '01206d766d735470', 'the places in the boot ROM it goes on in')
    def c6():                                                          # opening the card turns the OS's write jump to ours
        o = cf_patch.STUB2 - 0x100000; mount = int.from_bytes(image[o + 9:o + 12], 'big'); assert image[o + 8] == 0x5A
        for t, rom, want in (('the boot ROM we know', None, cf_patch.PWRITE), ('another boot ROM', b'\x00\x00\x00\x00', cf_patch.ROM_WRITE)):
            e, card = machine(image); card.img[510:512] = b'\xAA\x55'; card.img[511], card.img[510] = 0xAA, 0x55
            if rom: d = bytearray(e.boot); d[cf_patch.WR_GO:cf_patch.WR_GO + 4] = rom; e.boot = bytes(d)
            e.wl(cf_patch.WLOG, 0x01020304); e.ww(cf_patch.LOG_ID, 0); e.stubs[mount] = lambda e: e.s8(8, 4); e.stubs[cf_patch.DELAY] = lambda e: None
            before = e.rl(cf_patch.WRITE); e.steps = 0; e.call(cf_patch.STUB2, limit=40_000_000)
            check(before == 0x5A000000 | cf_patch.ROM_WRITE and e.rl(cf_patch.WRITE) == 0x5A000000 | want and e.rl(cf_patch.WLOG) == 0, '%s: the write jump goes to %06X, counters start at 0' % (t, want))
            if not rom: r, _ = write(e, card, cf_patch.WRITE); check(r == 'new', 'a write through the jump, as the OS does it: written')
    for i, c in enumerate((c0, c1, c2, c3, c4, c5, c6)):
        if only in (None, i): c()
    print('FAILED: %d' % len(fails) if fails else 'all OK'); return len(fails)


if __name__ == '__main__': sys.exit(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None))
