"""v2.42 the blend: the end of a loop runs into its start without a click. Real sound: Roland's R-DAC routines (boot ROM) pack it, lp_blend of the image works on it
through Roland's block reader / writer and unit <-> disk position code; the card is modelled, byte for byte. Needs the boot ROM dump.
python -I tools/test_loop_blend.py IMAGE [part]"""
import sys, os, math, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h8emu, build_v10 as bm
ROM = next((p for p in (os.path.join(os.path.dirname(os.path.abspath(__file__)), *up, 'dump', 'BOOTROM.BIN') for up in (('..',), ('..', '..', '..'))) if os.path.exists(p)), None)
WAVES, CHAIN, X, W, PAD = 0x4227B6, 0x411B7E, bm.BL_X, 7, 5
SRC, FR, OUT = 0x43CA80, 0x43CA60, 0x43CB00


class Card(h8emu.Emu):
    def __init__(s, image, mono, blocks):
        super().__init__(image); s.boot = open(ROM, 'rb').read(); s.disk = {}; s.reads = s.writes = s.served = 0; s.fail = s.zero = None; s.waits = 0; s.ms = 0
        s.native += [(0x30, 0x10000), (0x14D462, 0x14D65A), (0x1504DC, 0x15053E), (0x106142, 0x106198), (0x104756, 0x1048E6)]
        s.stubs[0x4003A8] = s.rd; s.stubs[0x4003AC] = s.wr; s.stubs[0x4002C8] = lambda e: e.idle(); s.stubs[bm.DISK_SERVICE] = lambda e: e.serve()
        s.ww(0x40F93A, 3000); s.wl(0x40F93C, 0x1000); s.ww(WAVES + 8 * W + 2, blocks[0]); s.mono = mono; s.ch = 1 if mono else 2; s.size = 12 * s.ch; s.per = 0x8000 // s.size
        s.ww(WAVES + 8 * W, 0x8000 if mono else 0)
        if bool(s.mono_flag()) != mono: raise Exception('mono flag')
        for a, b in zip(blocks, blocks[1:] + [0xFFFF]): s.ww(CHAIN + 2 * a, b)
        s.blocks = blocks
        for b in blocks: s.disk[b] = bytearray((b * 7 + i * 13 & 0xFF for i in range(0x8000)))
        for i in range(56): s.ww(bm.PAGE_TAGS + 2 * i, 0xFFFF)
        s.ww(bm.CUE_DIRTY, 0xFFFF)
    def mono_flag(s): s.s16(0, W); s.call(bm.IS_MONO); return s.g16(0)
    def idle(s): s.waits += 1; s.wb(0x401000, 0)
    def serve(s): s.served += 1
    def rd(s, e):
        lba, n, to = e.g32(0), e.g8(9), e.rl(e.er[7]); assert not e.rb(0x401000), 'READ while the card is busy'; b, o = divmod(lba - 0x1000, 64); s.reads += 1; s.wb(0x401000, 0x20)
        s.ww(0x40101E, 0)
        if s.fail == s.reads: s.ww(0x40101E, 2); return
        for i in range(512 * n): s.wb(to + i, 0 if s.zero == s.reads else s.disk[b + 2][512 * o + i])
    def wr(s, e):                                                      # (the card build's guard jumps here: the way back is on the stack, too)
        lba, n, fr = e.g32(0), e.g8(9), e.rl(e.er[7]); fr = fr if fr >= 0x400000 else e.rl(e.er[7] + 4); assert not e.rb(0x401000), 'WRITE while the card is busy'; b, o = divmod(lba - 0x1000, 64); s.writes += 1; s.wb(0x401000, 0x30); assert o == 0 and n == 64
        s.disk[b + 2][:] = bytes(s.rb(fr + i) for i in range(512 * n))
    def frame(s, u, c): return s.blocks[u // s.per], u % s.per * s.size + 12 * c
    def put(s, lo, hi, sig):                                           # units lo..hi-1 of the take get real sound
        for c in range(s.ch):
            st = 0
            for u in range(lo, hi):
                for i in range(16): s.ww(SRC + 4 * i, int(sig(16 * u + i, c)) & 0xFFFF)
                s.er[0], s.er[1] = SRC, FR; s.s16(2, st); s.call(bm.RDAC_PACK); st = s.g16(2); b, o = s.frame(u, c); s.disk[b][o:o + 12] = bytes(s.rb(FR + i) for i in range(12))
    def play(s, units, c):                                             # as the audio interrupt plays them, one after the other
        out = []; st = 0
        for u in units:
            b, o = s.frame(u, c)
            for i in range(12): s.wb(FR + i, s.disk[b][o + i])
            s.er[0], s.er[1] = FR, OUT; s.s16(2, st); s.call(bm.RDAC_UNPACK); st = s.g16(2); out += [struct.unpack('>h', struct.pack('>H', s.rw(OUT + 16 * i)))[0] for i in range(16)]
        return out


def rough(o, at): return max(abs(o[i + 1] - 2 * o[i] + o[i - 1]) for i in range(at - 16, at + 16)), max(abs(o[i + 1] - 2 * o[i] + o[i - 1]) for i in range(20, 200))
def pad(n, c): return 7000 * math.sin(2 * math.pi * (110.7 + c) * n / 44100) + 3500 * math.sin(2 * math.pi * (331.3 - c) * n / 44100 + c) + 1500 * math.sin(2 * math.pi * 553.9 * n / 44100)


CASES = [('stereo, from the top (start 380)', 0, 380, 14700, {}), ('mono', 1, 380, 14900, {}), ('stereo, an ordinary take (start 32)', 0, 32, 5000, {}), ('a short loop in one block', 0, 32, 300, {}),
         ('the end just over a block edge', 0, 100, 1365 * 3 - 100 + 11, {}), ('the end right on a block edge', 0, 50, 1365 * 2 - 50, {}), ('a mix: start in the 2nd block, just over its edge', 0, 1365 + 9, 1365 * 3 + 200, {}),
         ('the card gives an error', 0, 380, 5000, dict(fail=2)), ('the read guard gave up (silence)', 0, 380, 5000, dict(zero=1)), ('another boot ROM', 0, 380, 5000, dict(rom=1)), ('no room before the start', 0, 20, 5000, {})]


def one(image, L, k, check):
    name, mono, S, ln, how = CASES[k]; blocks = [200 + 3 * i if i & 1 else 260 + 3 * i for i in range(12)]; s = Card(image, bool(mono), blocks); E = S + ln
    s.put(max(0, S - X - 6), min(S + 44, E), pad); s.put(max(S + 44, E - X - 60), E + 6, pad); s.fail, s.zero = how.get('fail'), how.get('zero')
    if how.get('rom'): b = bytearray(s.boot); b[0x55B9] ^= 1; s.boot = bytes(b)
    old = {b: bytes(d) for b, d in s.disk.items()}; run = list(range(E - 40, E)) + list(range(S, S + 24)); before = [rough(s.play(run, c), 640) for c in range(s.ch)] if not how.get('rom') else []
    s.er[4], s.er[5], s.er[6] = ln, S, PAD << 8 | 1; s.er[2] = s.er[3] = 0x1234; s.s16(0, W); s.odd.clear(); s.steps = 0; s.reads = s.writes = 0
    s.call(L['lp_blend']); n = s.steps; keep = (s.er[4], s.er[5], s.er[6], s.er[3]) == (ln, S, PAD << 8 | 1, 0x1234); print('--', name); ok = s.rb(bm.BLDONE) == 1 and s.rb(bm.BLNOT) == 0
    check(keep and not s.odd, 'registers kept, no odd accesses')
    mine = {(b, o + i) for u in range(E - X, E) for c in range(s.ch) for b, o in [s.frame(u, c)] for i in range(12)}; other = [(b, i) for b in blocks for i in range(0x8000) if s.disk[b][i] != old[b][i] and (b, i) not in mine]
    if how or S < X:
        check(not ok and s.rb(bm.BLNOT) == 1 and not s.writes and all(bytes(s.disk[b]) == old[b] for b in blocks), 'no blend, and nothing is written'); return
    after = [rough(s.play(run, c), 640) for c in range(s.ch)]
    check(ok and all(a < 1.6 * z + 12 for a, z in after), 'the jump is as smooth as the rest: %s (was %s; elsewhere %s)' % ([a for a, _ in after], [a for a, _ in before], [z for _, z in after]))
    check(not other, 'only the last %d units of the loop changed on the card' % X)
    check([s.rw(bm.PAGE_TAGS + 2 * ((0x80000 + PAD * 0x10000 >> 15) + i)) for i in (0, 1)] == [0xFFFF] * 2 and s.rw(bm.CUE_DIRTY) == 0xFFFF & ~s.rw(bm.CUE_MASK + 2 * PAD), "the pad's two pages count as empty, Roland isn't loading its cue meanwhile")
    print('     %d reads, %d writes, %d instructions, voices served %d times' % (s.reads, s.writes, n, s.served))


def main(image_path, part='all'):
    if not ROM: print('no boot ROM dump: not run'); return
    image, L = open(image_path, 'rb').read(), bm.build()[1]; bad = []; part = part if part.isdigit() else 'all'
    def check(ok, what): print('%s %s' % ('ok  ' if ok else 'FAIL', what)); ok or bad.append(what)
    for k in range(len(CASES)):
        if part in ('all', str(k)): one(image, L, k, check)
    print('%d FAILED' % len(bad) if bad else 'all ok'); sys.exit(bool(bad))


if __name__ == '__main__': main(*sys.argv[1:3])
