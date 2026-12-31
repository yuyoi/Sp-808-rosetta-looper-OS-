"""A recorded block that did not land on the card (v2.34). PWRITE (v2.31) only guards the start of a write; the boot ROM's interrupt can stop half way,
and the next read wipes its error away. WGUARD (cf_patch.py) looks after every block whether all sectors were taken and compares the card with the buffer.
The OS's own block writer (0x104856) and the boot ROM's own code run against a virtual card (ide_model).

usage: python -I tools/test_cf_wguard.py card_build_raw.bin [case number]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_patch as C, ide_model, test_cf

WRITER, READER, SERVICE_LOOK, FILE_WAIT, FIRST = 0x104856, 0x104756, 0x120C62, 0x106142, 1000
RING, OLD = 0x4A0000, bytes([0xEE]) * 0x8000
block = lambda n: bytes((i * 7 + n * 31 + (i >> 9)) & 0xFF for i in range(0x8000))


class Card(ide_model.CFCard):
    stop, lie, stall, readbad, hold = [], 0, 0, 0, 0                  # stop = at which sectors the next write commands end in an error; lie = writes it
    cut = None                                                        # says it took, but did not keep; stall = looks it is silent in the middle of one
    def command(self, c):
        lying = c == 0x30 and self.lie; self.keep = bytes(self.img[self.lba() * 512:(self.lba() + self.nsec()) * 512]) if c == 0x30 else None; self.at0 = self.lba()
        super().command(c); self.cut = None
        if c == 0x30 and self.dir == 'out':
            self.lying = bool(lying); self.lie -= lying and 1
            if self.stop: self.cut = self.stop.pop(0)
        if c == 0x20 and self.readbad: self.readbad -= 1; self.buf, self.dir, self.status, self.err = b'', None, 0x51, 0x40
    def write_data(self, v):
        super().write_data(v)
        if self.cut and self.pos >= self.cut * 512:
            for s in range(self.cut): self.img[(self.at0 + s) * 512:(self.at0 + s + 1) * 512] = self.buf[s * 512:s * 512 + 512]
            self.cut = None; self.dir, self.status, self.err, self.irq = None, 0x51, 0x04, True
        elif self.keep and self.dir != 'out' and self.lying: self.img[self.at0 * 512:self.at0 * 512 + len(self.keep)] = self.keep; self.lying = False


ide_model.CFCard = Card


def machine(image):
    e, card = test_cf.make(image, bytes([0xEE]) * (512 * 64 * 100), 'generic-2gb', True); e.call(0xF30, limit=5_000_000)
    card.stop = []; e.ww(0x40101E, 0); e.ww(0x40F93A, 0x8000); e.wl(0x40F93C, FIRST); e.wl(C.WRITE, 0x5A000000 | C.PWRITE)
    for o in range(C.WLOG, C.WLOG + 5): e.wb(o, 0)
    for o in range(C.RG_LBA, C.WG_END, 4): e.wl(o, 0)
    for n in range(56): e.ww(0x403320 + 2 * n, 0xFFFF)
    return e, card


def put(e, a, data): e.ram[a - 0x400000:a - 0x400000 + len(data)] = data
def idle(e): e.steps = 0; e.call(test_cf.IDLE, limit=60_000_000)
def regs(e):
    for i in range(7): e.er[i] = 0x01010101 * (i + 1)
def same(e, frm): return all(e.er[i] == 0x01010101 * (i + 1) for i in range(frm, 7))


def write(e, n, buf=RING, look=True):
    """the recorder writes block n, then the disk service looks until nothing runs any more"""
    put(e, buf, block(n)); regs(e); e.er[7] = 0x43F000; e.s16(0, n + 2); e.er[1] = buf; e.steps = 0; e.call(WRITER, sp=e.er[7], limit=60_000_000)
    ok = same(e, 2) and e.g16(0) == 1
    return look_(e) and ok if look else ok


def look_(e):
    for _ in range(12):
        idle(e); regs(e); e.er[7] = 0x43F000; e.steps = 0
        if e.rb(SERVICE_LOOK) != 0x5E: return True
        e.call(e.rl(SERVICE_LOOK) & 0xFFFFFF, sp=0x43F000, limit=60_000_000)
        if not same(e, 1) or e.er[0] >> 8 != 0x010101: return False
        if not e.g8(8): return True
    return False


def on_card(card, n):
    a = 512 * (FIRST + 64 * n); g = bytes(card.img[a:a + 0x8000]); return 'new' if g == block(n) else 'old' if g == OLD else 'mixed'


def main(path, only=None):
    image = open(path, 'rb').read(); fails = []; L = C.wguard_stub()[1]
    def check(ok, text): print(('  ok   ' if ok else '  FAIL ') + text); ok or fails.append(text)
    log = lambda e: tuple(e.rb(o) for o in (C.WG_AGAIN, C.WG_BAD, C.WG_GAVE)); done = lambda e: e.rw(C.WG_CHECKED)
    w, f = C.WRITER, C.WAITS; stock = bytearray(image)
    check(int.from_bytes(image[0x48D4:0x48D8], 'big') == 0x5E000000 | L['wguard'], "the block writer's WRITE goes through the guard")
    check(int.from_bytes(image[0x483E:0x4842], 'big') == 0x5E000000 | L['wread'], "so does the voices' reader")
    check(int.from_bytes(image[0x617E:0x6184], 'big') == (0x5E000000 | L['wfile']) << 16 and all(int.from_bytes(image[o:o + 6], 'big') == (0x5E000000 | L['wdone']) << 16 for o in (0x20C62, 0x217A4, 0x217C8)), 'and everybody who asks whether the card is done')
    stock[0x48D4:0x48D8] = bytes.fromhex('5e4003ac'); stock[0x483E:0x4842] = bytes.fromhex('5e4003a8')
    for o in (0x20C62, 0x217A4, 0x217C8): stock[o:o + 6] = bytes.fromhex('6a2800401000')
    stock = bytes(stock)
    def c0():
        e, card = machine(stock); card.stop = [20]; write(e, 1); err = e.rw(0x40101E); r = on_card(card, 1)
        put(e, 0x450000, OLD); e.er[7] = 0x43F000; e.push32(0x450000); e.s16(0, 5); e.s16(1, 0x4000); e.call(READER, sp=e.er[7], limit=60_000_000); idle(e); write(e, 2)
        check(r == 'mixed' and err and e.rb(C.WLOG + 4) == 0, 'v2.33: a write that stops half way leaves old content (%s), and after one read BROKEN OFF still says 0' % r)
    def c1():
        e, card = machine(image); ok = all(write(e, n, RING + 0x8000 * (n & 3)) for n in range(1, 6)); reads = [c for c in card.log if c[0] == 0x20]
        check(ok and all(on_card(card, n) == 'new' for n in range(1, 6)) and log(e) == (0, 0, 0) and done(e) == 5 and e.rw(C.WG_ON) == 0, 'a good card: 5 blocks written, each compared once (%s, %d)' % (log(e), done(e)))
    def c2():
        for s in ([1], [20], [63], [20, 40]):
            e, card = machine(image); n = len(s); card.stop = list(s); ok = write(e, 3); check(ok and on_card(card, 3) == 'new' and log(e) == (n, 0, 0) and e.rb(C.WG_AT) == s[-1] - 1 and e.rw(C.WG_CODE) == 4, 'stops after sector %s: written again, there (%s, at %d, code %04X)' % (s, log(e), e.rb(C.WG_AT), e.rw(C.WG_CODE)))
    def c3():
        for n in (1, 2):
            e, card = machine(image); card.lie = n; ok = write(e, 3); check(ok and on_card(card, 3) == 'new' and log(e) == (n, n, 0), 'the card says yes %d x but keeps the old content: noticed, written again, there (%s)' % (n, log(e)))
    def c4():
        e, card = machine(image); card.stop = [9] * 9; ok = write(e, 3); check(ok and log(e) == (2, 0, 1) and e.rw(C.WG_ON) == 0, 'it never works: it ends after three tries (%s)' % (log(e),)); card.stop = []; ok = write(e, 4); check(ok and on_card(card, 4) == 'new', '  the next block is a normal one')
        e, card = machine(image); card.readbad = 1; ok = write(e, 3); check(ok and on_card(card, 3) == 'new' and log(e) == (0, 0, 0) and done(e) == 1 and e.rb(C.WG_NOREAD) == 0, 'one read-back fails: read again, compared')
        e, card = machine(image); card.readbad, card.lie = 2, 1; ok = write(e, 3); check(ok and on_card(card, 3) == 'new' and log(e) == (1, 1, 0) and e.rb(C.WG_NOREAD) == 0, 'the card lies AND two read-backs fail: still noticed and written again (%s)' % (log(e),))
        e, card = machine(image); card.readbad = 9; ok = write(e, 3); check(ok and on_card(card, 3) == 'new' and log(e) == (0, 0, 0) and done(e) == 0 and e.rb(C.WG_NOREAD) == 1, 'it can not be read back at all: left as it is, NOT READ counts 1')
    def c5():
        for left in (True, False):
            e, card = machine(image); card.stop = [20] if left else []; write(e, 3, look=False); idle(e); put(e, RING, bytes(range(1, 255))); n = len(card.log); ok = look_(e)
            check(ok and len(card.log) == n and log(e) == (0, 0, int(left)) and e.rb(C.WG_LATE) == 1, 'nobody looked until the recorder filled the buffer again: nothing is written over it, %s' % ('counted as given up' if left else 'no false alarm'))
    def c6():
        e, card = machine(image); card.stop = [20]; write(e, 3, look=False); idle(e); e.er[7] = 0x43F000; e.push32(0x450000); e.s16(0, 12); e.s16(1, 0x4000); e.steps = 0; e.call(READER, sp=e.er[7], limit=90_000_000); idle(e)
        check(on_card(card, 3) == 'new' and log(e) == (1, 0, 0), 'a read comes before anybody looked: the block is written first'); check(bytes(e.ram[0x50000:0x58000]) == OLD, '  and the read still brings its data')
        e, card = machine(image); card.stop = [20]; write(e, 3, look=False); idle(e); ok = write(e, 4, RING + 0x8000); check(ok and on_card(card, 3) == on_card(card, 4) == 'new' and log(e) == (1, 0, 0), 'the next block comes before anybody looked: both are there')
        e, card = machine(image); card.stop = [20]; write(e, 3, look=False); e.ww(0x40101E, 0); e.wb(C.WAIT2, 0); put(e, 0x4E1000, bytes.fromhex('790000c8' '1b50' '46fc' '5470')); e.wl(C.DELAY, 0x5A4E1000); e.er[7] = 0x43F000; e.steps = 0; e.call(FILE_WAIT, sp=0x43F000, limit=90_000_000)
        print('       ', e.g16(0), on_card(card, 3), log(e), '%04X' % e.rw(0x40101E))
        check(e.g16(0) == 1 and on_card(card, 3) == 'new' and log(e) == (1, 0, 0), "the file code waits for the last block of a take: written again first, and no file error")
    def c7():
        e, card = machine(image); e.wb(0x401014, 1); seen = []; e.stubs[C.WRITE] = lambda e: seen.append((e.g32(0), e.g8(9), e.rl(e.er[7]))); e.er[7] = 0x43F000; e.s16(0, 5); e.er[1] = RING; e.call(WRITER, sp=0x43F000)
        check(len(seen) == 1 and seen[0][:2] == (FIRST + 192, 64) and e.rw(C.WG_ON) == 0, "a Zip: Roland's write, not watched")
    for i, c in enumerate((c0, c1, c2, c3, c4, c5, c6, c7)):
        if only in (None, i): c()
    print('FAILED: %d' % len(fails) if fails else 'all OK'); return len(fails)


if __name__ == '__main__': sys.exit(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None))
