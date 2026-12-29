"""v2.23 LAB > UPDATE: ASK / AUTO in the H8S emulator: the row with the unit's own keys and with remote ones, the default byte in the OS file at power-on, POKE,
and (only on a PC with a boot ROM dump) the question as Roland's own text routines put it on the screen. The countdown itself: test_wu.py.
usage: python -I tools/test_auto.py work/build_v10/sp808_v10.bin"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_v10, wu_os as wu, h8emu, bootanim
bm = test_v10.bm; bad = []


def check(ok, what):
    print('%s %s' % ('ok  ' if ok else 'FAIL', what), flush=True); bad.extend([] if ok else [what])


class Stop(Exception): pass


def row(img):
    sim = test_v10.KeysSim(img, bm.build()[1]); e, L = sim.e, sim.L; pic = lambda: '\n'.join(''.join('#' if v else '.' for v in r) for r in sim.shot().px)
    e.wb(bm.PAGE, bm.P_HOME); sim.call('menu', 0); sim.run(5); e.wb(bm.CUR, [t for t, _ in bm.TILES].index('lab')); sim.key(bm.K_ENTER); sim.run(10)
    e.wb(bm.LTAB, [d for d, _ in bm.LAB_TABS].index('UPDATE')); e.wb(bm.LCURX, 0); e.wb(bm.KDMENU, 0)
    for v in (wu.AUTO, wu.REMKEY, bm.UPROW, wu.AUTOST): e.wb(v, 0)
    state = lambda: (e.rb(wu.AUTO), e.rb(bm.UPROW), e.rb(wu.AUTOST)); sim.call('draw'); sim.run(3); p0 = pic(); print(p0)
    e.stubs[bm.GETKEY] = lambda e: e.s16(0, 0)
    def remote(k): e.wb(bm.RKR, 0); e.wb(bm.RKW, 1); e.ww(bm.RKQ, k); r = sim.call('rk_getkey'); sim.key(k); return r
    def own(k): e.wb(bm.RKR, 0); e.wb(bm.RKW, 0); sim.call('rk_getkey'); sim.key(k)
    r = remote(bm.K_RIGHT); sim.run(3); check(r == bm.K_RIGHT and state() == (0, 0, 0) and pic() == p0, 'the same key over MIDI / Wi-Fi: stays ASK')
    own(bm.K_RIGHT); sim.run(3); check(state() == (1, 1, 0x80) and pic() != p0, "the unit's own key: AUTO, and the page shows it")
    remote(bm.K_LEFT); check(state() == (1, 1, 0x80), 'remote key back: stays AUTO'); own(bm.K_LEFT); sim.run(3); check(state() == (0, 0, 0) and pic() == p0, 'own key back: ASK')
    def poke(a, v):
        for i in range(4): e.wb(bm.RM_REG + i, a >> 7 * (3 - i) & 127)
        for i, x in ((4, 0), (5, 1), (6, v & 127), (7, v >> 7)): e.wb(bm.RM_REG + i, x)
        e.wb(bm.RM_CMD, 2); e.stubs[L['rm_tx']] = lambda e: None; sim.call('rm_exec')
    poke(bm.UPROW, 1); got = e.rb(bm.UPROW); poke(wu.AUTO, 1); check(got == 1 and e.rb(wu.AUTO) == 0, 'POKE reaches the row at most, not the switch itself')
    e.wb(bm.UPROW, 0); check(not e.odd, 'no odd accesses')


def power_on(img):
    at = bootanim.PATCH_AT - 0x100000; anim = int.from_bytes(img[at + 1:at + 4], 'big')
    for v, want in ((0, 0), (1, 1), (0xFF, 0), (2, 0)):
        w = bytearray(img); w[wu.AUTO_DEF - 0x100000] = v; sim = test_v10.KeysSim(bytes(w), bm.build()[1]); e, L = sim.e, sim.L
        for a in (wu.AUTO, wu.REMKEY, wu.SECS, bm.UPROW, wu.AUTOST): e.wb(a, 0xA5)                    # RAM holds anything at power-on
        def step(e):
            if e.pc == L['up_set']: raise Stop
        old = e.on_step; e.on_step = step; e.code_lo, e.code_hi = 0x100000, 0x1C0000
        try: e.call(anim, limit=2_000_000); r = 'not reached'
        except Stop: r = e.er[0] & 255
        e.on_step = old
        if r != 'not reached': e.call(L['up_set'])
        got = [e.rb(a) for a in (wu.AUTO, bm.UPROW, wu.AUTOST, wu.REMKEY, wu.SECS)]
        check(got == [want, want, 0x80 * want, 0, 0], 'power-on with %02X at %X: %s %s' % (v, wu.AUTO_DEF, 'AUTO' if want else 'ASK', got))
    check(img[wu.AUTO_DEF - 0x100000] == 0, 'this file says ASK')


def screen(img):
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'); p = [os.path.join(d, 'work', 'cmp_main', 'dump', 'BOOTROM.BIN'), os.path.join(d, '.wt', 'colour', 'work', 'colour', 'ram.pkl')]
    if not all(map(os.path.exists, p)): print('--   the question on the screen: skipped, no boot ROM dump here'); return
    import pickle; rom, ram = open(p[0], 'rb').read(), pickle.load(open(p[1], 'rb'))
    class U(h8emu.Emu):
        def __init__(self): super().__init__(img); self.ram[:0x40000] = ram[:0x40000]; self.code_lo, self.code_hi = 0, 0x1000000
        def rb(self, a): a &= 0xFFFFFF; return rom[a] if a < 0x100000 else super().rb(a)
        def wb(self, a, v):
            if not 0xE00000 <= a & 0xFFFFFF < 0xFFF000: super().wb(a, v)                       # LEDs
        def step(self):
            if self.pc < 0x100000 and rom[self.pc:self.pc + 4] == b'\x7B\xD4\x59\x8F':        # eepmov.w, not in h8emu
                while self.er[4] & 0xFFFF: self.wb(self.er[6], self.rb(self.er[5])); self.er[5] += 1; self.er[6] += 1; self.er[4] -= 1
                self.pc += 4; return
            super().step()
    e = U(); lab = wu.code(__import__('test_wu').Rig.x())[1]; e.stubs[lab['reply']] = lambda e: None; e.ww(wu.V_RUN, 1222); e.ww(wu.V_CARD, 1223)
    e.call(wu.CLEAR); e.er[0] = wu.QUESTION; e.call(wu.SHOW)
    for v, col in ((2220, 7), (2230, 15)): e.er[1] = v; e.er[0] = 0x0200 | col; e.call(wu.NUM)
    def pic(): return [''.join('#' if e.rb(0x4018AA + 24 * y + x // 6) >> (5 - x % 6) & 1 else '.' for x in range(132)) for y in range(32)]
    a = pic(); e.wb(wu.AUTO, 1); e.wb(wu.SECS, 10); e.call(lab['q_tell']); b = pic(); e.wb(wu.SECS, 9); e.call(lab['q_tell']); c = pic(); print('\n'.join(b))
    check(a[:24] == b[:24] and not any('#' in r for r in a[24:]) and any('#' in r for r in b[24:]), "the countdown stands alone in the fourth line, Roland's three are as they were")
    n = lambda q: sum(r.count('#') for r in q[24:]); w = [x for x in range(132) for r in b[24:] if r[x] == '#']; check(b != c and c[:24] == a[:24] and max(w) < 131, 'it changes with the seconds, columns %d-%d' % (min(w), max(w)))


def main(path):
    img = open(path, 'rb').read(); row(img); power_on(img); screen(img); print('FAILED: %d' % len(bad) if bad else 'ALL OK')
    if bad: sys.exit(1)


if __name__ == '__main__': main(sys.argv[1])
