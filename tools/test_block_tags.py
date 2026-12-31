"""v2.37: a block of the disk that is written anew must be read anew, also when a pad still has its old content in RAM.

usage: python -I tools/test_block_tags.py work/build_v237/sp808_v10.bin [out.png, not used]     (plain or card build)
Roland's own code runs: the pad loader 0x121726, the block reader 0x104756 (skips a block whose number is on the page) and the block writer
0x104856. Only the disk is modelled.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_patch
import test_loop_join as J
bm = J.bm
LOADER, WRITER, SITE, STOCK = 0x121726, 0x104856, 0x1048AA, bytes.fromhex('0d6017701bf0')


def session(image, say):
    s = J.Eng(image, bm.build()[1]); e = s.e; card, log = {}, []
    e.native += [(0x104856, 0x1048E6), (0x121726, 0x1217DE)]
    def read(e):
        lba, n, to = e.g32(0), e.g8(9), e.rl(e.er[7]); log.append(('r', lba // 64 + 2))
        for k in range(n): s.mem[to + 512 * k] = card.get(lba + k)
        e.wl(to + 512 * n - 4, 0)
    def write(e):
        lba, n, fr = e.g32(0), e.g8(9), e.rl(e.er[7]); log.append(('w', lba // 64 + 2))
        for k in range(n): card[lba + k] = s.mem.get(fr + 512 * k)
    e.stubs[0x4003A8], e.stubs[0x4003AC] = read, write
    if e.rb(cf_patch.WGUARD) not in (0, 0xFF):                             # a card build: its guard compares every block with the card (here: always right)
        e.wb(0x401014, 0); e.wb(0x401002, 1); e.stubs[cf_patch.wguard_stub()[1]['vfy']] = lambda e: e.s8(8, 0)
    def put(block, what, buf=0x4A0000):                                    # the recorder writes a block from its ring
        for k in range(64): s.mem[buf + 512 * k] = what
        e.s16(0, block); e.s32(1, buf); keep = e.er[4:7]; e.call(WRITER, sp=e.er[7]); assert e.g16(0) == 1 and e.er[4:7] == keep, 'registers'
    def load(pad, a, b):                                                   # the pad's first two blocks, as the disk service does it
        e.ww(bm.CUE_TAB + 4 * pad, a); e.ww(bm.CUE_TAB + 4 * pad + 2, b); e.ww(0x422132, pad); e.wb(0x401000, 0); del log[:]
        e.s16(0, pad); e.call(LOADER, sp=e.er[7]); base = 0x4C0000 + pad * 0x10000; return s.mem.get(base), s.mem.get(base + 0x8000), len(log)
    res = {}
    for pad in (0, 1, 15):
        put(10, 'old 1'); put(11, 'old 2'); first = load(pad, 10, 11); again = load(pad, 10, 11)
        put(10, 'new 1'); put(11, 'new 2', 0x4A8000); res[pad] = (first, again, load(pad, 10, 11))
        for i in range(56): e.ww(0x403320 + 2 * i, 0xFFFF)
    e.ww(0x403320 + 2 * 5, 77); e.ww(0x403320, 12); e.ww(0x403320 + 110, 12); put(12, 'x'); tags = e.rw(0x40332A), e.rw(0x403320), e.rw(0x403320 + 110)
    return res, tags, e.odd


def main(path, out=None):
    image = bytearray(open(path, 'rb').read()); bad = []
    def check(ok, what):
        print('%s %s' % ('ok  ' if ok else 'FAIL', what))
        if not ok: bad.append(what)
    res, tags, odd = session(bytes(image), print)
    for pad, (first, again, new) in res.items():
        check(first == ('old 1', 'old 2', 2) and again == ('old 1', 'old 2', 0), 'pad %d: two blocks loaded once, not read twice' % (pad + 1))
        check(new == ('new 1', 'new 2', 2), 'pad %d: written anew = read anew %s' % (pad + 1, new[:2]))
    check(tags == (77, 0xFFFF, 0xFFFF), 'every page with that block is dropped (first and last of 56), the others stay')
    check(not odd, 'no odd accesses')
    image[SITE - 0x100000:SITE - 0x100000 + 6] = STOCK; res, tags, odd = session(bytes(image), print)
    check(all(r[2] == ('old 1', 'old 2', 0) for r in res.values()), "with Roland's own bytes the pads keep the old sound (the test sees the fault)")
    print('%d failures' % len(bad)); return 1 if bad else 0


if __name__ == '__main__': sys.exit(main(*sys.argv[1:3]))
