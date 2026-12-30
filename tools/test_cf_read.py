"""A card read that never arrives (v2.33). The block reader of the pads and loops notes a block as loaded before it reads it, and nobody looks at the
error: the buffer keeps the older sound that was in it. RGUARD (cf_patch.py) marks the buffer, looks whether the data came, and reads again.
The OS's own reader (0x104756) and the boot ROM's own read run against a virtual card (ide_model).

usage: python -I tools/test_cf_read.py card_build_raw.bin [case number]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_patch, ide_model, test_cf

C, READER, SERVICE_LOOK, FIRST = cf_patch, 0x104756, 0x120C62, 1000
BUFS = 0x4C0000, 0x4C8000, 0x450000


class Card(ide_model.CFCard):
    held, fail, pause, at, seen = 0, 0, 0, 0, 0                       # held = looks it stays busy before the next command; fail = read commands that end
    def command(self, c):                                             # in an error at sector `at`; pause = looks with neither busy nor data
        super().command(c)
        if c == 0x20 and self.fail and self.dir == 'in':
            self.fail -= 1
            if not self.at: self.buf, self.dir, self.status, self.err = b'', None, 0x51, 0x40
            else: self.cut = self.at * 512
        elif c == 0x20: self.cut = 0; self.seen = self.pause
    def read_data(self):
        v = super().read_data()
        if getattr(self, 'cut', 0) and self.pos >= self.cut: self.cut = 0; self.buf, self.dir, self.status, self.err, self.irq = b'', None, 0x51, 0x40, True
        return v


class Emu(ide_model.IdeEmu):
    def rb(self, a):
        if a & 0xFFFFFF == 0x60001C:
            c = self.card
            if c.held: c.held -= 1; return 0x80
            if c.seen and c.dir == 'in': c.seen -= 1; return 0x50
        return super().rb(a)
    def rw(self, a):
        if a & 0xFFFFFF == 0x60001C and self.card.held: self.card.held -= 1; return 0x8080
        return super().rw(a)


ide_model.CFCard, ide_model.IdeEmu = Card, Emu
OLD, block = bytes([0xEE]) * 0x8000, lambda n: bytes((i * 7 + n * 31 + (i >> 9)) & 0xFF for i in range(0x8000))


def machine(image, cpu=False, short=True):
    img = bytearray(512 * 64 * 200)
    for n in range(100): img[512 * (FIRST + 64 * n):512 * (FIRST + 64 * n) + 0x8000] = block(n)
    e, card = test_cf.make(image, bytes(img), 'generic-2gb', True)
    if short:                                                          # the ROM's wait before a command: 0x3000 looks instead of 0xFFFF0
        d = bytearray(e.boot); assert d[0x207A:0x2080].hex() == '7a05000ffff0'; d[0x207C:0x2080] = (0x3000).to_bytes(4, 'big'); e.boot = bytes(d)
    e.call(0xF30, limit=5_000_000); e.ww(0x40101E, 0); e.ww(0x40F93A, 0x8000); e.wl(0x40F93C, FIRST)
    for o in range(C.RG_LBA, C.WR_COUNT + 4, 4): e.wl(o, 0)
    for n in range(56): e.ww(0x403320 + 2 * n, 0xFFFF)
    for b in BUFS: e.ram[b - 0x400000:b - 0x400000 + 0x8000] = OLD
    if cpu: e.wl(C.READ, 0x5A000000 | C.PREAD)
    return e, card


def read(e, n, buf, settle=True):
    """the OS asks for block n (as the pads do), then its disk service looks until nothing runs any more"""
    e.er[7] = 0x43F000; e.push32(buf); e.s16(0, n + 2); e.s16(1, 0x4000)
    for i in (2, 3, 4, 5, 6): e.er[i] = 0x11110000 * i + i
    e.steps = 0; e.call(READER, sp=e.er[7], limit=60_000_000); kept = all(e.er[i] == 0x11110000 * i + i for i in (2, 3, 4, 5, 6)) and e.g16(0) == 1
    if settle: kept = look(e) and kept
    got = bytes(e.ram[buf - 0x400000:buf - 0x400000 + 0x8000])
    return 'new' if got == block(n) else 'old' if got == OLD else 'silence' if not any(got) else 'mixed', kept


def look(e):
    guard = e.rb(SERVICE_LOOK) == 0x5E
    for _ in range(9):
        e.steps = 0; e.call(test_cf.IDLE, limit=60_000_000)
        if not guard: return True
        for i in range(7): e.er[i] = 0x01010101 * (i + 1)
        e.er[7] = 0x43F000; e.steps = 0; e.call(e.rl(SERVICE_LOOK) & 0xFFFFFF, sp=0x43F000, limit=60_000_000)
        if any(e.er[i] != 0x01010101 * (i + 1) for i in range(1, 7)) or e.er[0] >> 8 != 0x010101: return False
        if not e.g8(8): return True
    return False


def main(path, only=None):
    image = open(path, 'rb').read(); fails = []
    def check(ok, text): print(('  ok   ' if ok else '  FAIL ') + text); ok or fails.append(text)
    log = lambda e: (e.rw(C.RG_READS), e.rb(C.RG_AGAIN), e.rb(C.RG_LOST))
    stock = bytearray(image); r, looks = 0x10483E - 0x100000, [a - 0x100000 for a in (0x120C62, 0x1217A4, 0x1217C8)]
    check(stock[r] == 0x5E and int.from_bytes(stock[r + 1:r + 4], 'big') == C.wguard_stub()[1]['wread'], "the reader's READ goes through the guards (WGUARD, then RGUARD)")
    check(all(int.from_bytes(stock[o:o + 6], 'big') == (0x5E000000 | C.wguard_stub()[1]['wdone']) << 16 for o in looks), 'so do its three looks whether the card is done')
    stock[r:r + 4] = bytes.fromhex('5e4003a8')
    for o in looks: stock[o:o + 6] = bytes.fromhex('6a2800401000')
    stock = bytes(stock)
    def c0():
        for t, k in (('the card stays busy', dict(held=0x7000)), ('an error at the start', dict(fail=1)), ('an error half way', dict(fail=1, at=30))):
            e, card = machine(stock); card.__dict__.update(k); r, _ = read(e, 3, BUFS[0]); r2, _ = read(e, 3, BUFS[0])
            check(r in ('old', 'mixed') and r2 == r, "Roland's way, %s: the older sound stays (%s), error %04X, and it counts as loaded" % (t, r, e.rw(0x40101E)))
    def c1():
        for cpu in (False, True):
            e, card = machine(image, cpu); n0 = len(card.log); r, kept = read(e, 3, BUFS[0]); check(r == 'new' and kept and log(e) == (1, 0, 0) and len(card.log) == n0 + 1, '%s read, a good card: there, one read (%s, %s, %s)' % ('the CPU\'s' if cpu else "the ROM's", r, kept, log(e)))
            read(e, 3, BUFS[0]); check(log(e) == (1, 0, 0), 'the same block again: not read twice')
            r, _ = read(e, 4, BUFS[1]); check(r == 'new' and log(e) == (2, 0, 0) and e.rw(C.RG_ON) == 0, 'the next one too')
    def c2():
        for cpu in (False, True):
            for t, k in (('an error at the start', dict(fail=1)), ('an error half way', dict(fail=1, at=30)), ('an error in the last sector', dict(fail=1, at=63)), ('two errors', dict(fail=2, at=5))):
                e, card = machine(image, cpu); card.__dict__.update(k); r, kept = read(e, 3, BUFS[0]); check(r == 'new' and kept and log(e) == (1, k['fail'], 0), '%s, %s: read again, there (%s, %s)' % ('CPU' if cpu else 'ROM', t, r, log(e)))
    def c3():
        e, card = machine(image); card.held = 0x7000; r, kept = read(e, 3, BUFS[0]); check(r == 'new' and kept and log(e)[1] >= 1 and not log(e)[2], "the card stays busy longer than the ROM waits: asked again, there (%s, %s)" % (r, log(e)))
    def c4():
        for cpu in (False, True):
            e, card = machine(image, cpu); card.fail, card.at = 99, 10; r, kept = read(e, 3, BUFS[0]); check(r == 'silence' and kept and log(e) == (1, 2, 1) and e.rw(C.RG_ON) == 0, 'only errors: it ends, silence instead of the older sound (%s, %s)' % (r, log(e)))
            check(bytes(e.ram[BUFS[1] - 0x400000:BUFS[1] - 0x400000 + 0x8000]) == OLD, '  and only in its own buffer'); card.fail = 0; r, _ = read(e, 4, BUFS[1]); check(r == 'new', '  the next block is a normal one')
        e, card = machine(image); e.wb(0x401001, 0); r, kept = read(e, 3, BUFS[0]); check(r == 'silence' and log(e) == (1, 2, 1), 'no card: it ends at once')
    def c5():
        for looks in (40, 3000):
            e, card = machine(image, True); card.pause = looks; r, kept = read(e, 3, BUFS[0]); check(r == 'new' and log(e) == (1, 0, 0), 'the CPU read, a card that is neither busy nor ready for %d looks: waited for (%s, %s)' % (looks, r, log(e)))
    def c6():
        e, card = machine(image); card.fail, card.at = 1, 10; read(e, 3, BUFS[0], False); e.steps = 0; e.call(test_cf.IDLE, limit=60_000_000)
        r, _ = read(e, 4, BUFS[2]); idx = (BUFS[0] - 0x440000) >> 15
        check(r == 'new' and e.rw(0x403320 + 2 * idx) == 0xFFFF, 'nobody looked before the next read: the failed one no longer counts as loaded'); r, _ = read(e, 3, BUFS[0]); check(r == 'new', '  and is read when it is asked for again')
        e, card = machine(image); e.ww(C.RG_ON, 0); e.er[7] = 0x43F000; e.s8(8, 9); e.call(C.rguard_stub()[1]['done'], sp=0x43F000); check(e.g8(8) == 0, 'nothing pending: the look reads nothing')
    for i, c in enumerate((c0, c1, c2, c3, c4, c5, c6)):
        if only in (None, i): c()
    print('FAILED: %d' % len(fails) if fails else 'all OK'); return len(fails)


if __name__ == '__main__': sys.exit(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None))
