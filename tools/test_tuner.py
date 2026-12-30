"""TUNER page (v2.25). The firmware runs in the H8S emulator; the DSP is either the chip model running our real program (`chip`, slow) or a
quick stand-in with the same registers (the rest). Strings are made up here: a low-passed sum of harmonics, as the DSP's filter would leave it.
usage: python -I tools/test_tuner.py work/build_v225/sp808_v10.bin"""
import concurrent.futures as cf, math, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_v10, tuner as T, tundsp, keysdsp, esp
bm = test_v10.bm
FS = 44100
STEPS = 100                                                             # instructions per DSP sample (20 MHz / 44.1 kHz at 4.5 cycles)


P0 = dict(tundsp.DSP0_PATCH)


def string(f, seed, fs=FS, amp=0.25, lp=True):
    """t (samples) -> value -1..1 of a plucked string: many harmonics, the pick's comb, slow decay"""
    r = random.Random(seed); pos = r.uniform(.08, .25); hs = []; k = 1 - math.exp(-2 * math.pi * 1000 / 44100)
    for h in range(1, 31):
        fh = f * h
        if fh > fs * 0.45: break
        w = 2 * math.pi * fh / fs; H = abs(k / (1 - (1 - k) * complex(math.cos(w), -math.sin(w)))) ** 4 if lp else 1
        hs.append((w, (abs(math.sin(math.pi * h * pos)) / h ** 1.2 + 0.02 / h) * H, r.uniform(0, 6.28)))
    t = sum(a for _, a, _ in hs)
    return lambda n: amp / t * math.exp(-1.0 * n / fs) * sum(a * math.sin(w * n + p) for w, a, p in hs)


class Sim(test_v10.KeysSim):
    """The CPU sees the DSP's numbers as Roland's OS sees the level meters: channel chosen with boot call 0x400354, 16 bits at 0x200008. A new channel or a new value is
    there one sample later. ways: 'both' = meter cells g[84] and g[86] reach the CPU, 'A' / 'B' = only that one follows, 'dead' = neither. order: which channel shows which
    of the 14 cells (None = as Roland's OS has them, a number = shuffled with that seed). The host bytes 0xC00000-7 say what a real unit says: 00 04 00 00 0F 0F 0F 00."""
    CELLS = (0x84, 0x86, 0x90, 0x92, 0x94, 0x96, 0x9C, 0xB4, 0xB6, 0xC0, 0xC2, 0xC4, 0xC6, 0xCC)
    def __init__(self, image, labels, chip=False, ways='both', order=None, fs=FS):
        super().__init__(image, labels); self.chip, self.fs = chip, fs; self.sig = lambda n: 0.0; self.n = 0; self.last = 0
        self.ways, self.frac = ways, 0; self.cells = list(self.CELLS)
        if order is not None: random.Random(order).shuffle(self.cells)
        e = self.e; e.stubs[labels['mx2_engine']] = lambda e: self.log.append((0, 'engine')); self.base = 0
        e.stubs[bm.FX_LOAD_PATCH] = lambda e: (self.log.append((0, 'stock fx')), e.ww(bm.FX_CUR, e.rw(bm.FX_PATCH_BUF)))
        rom = [image[0x51FE2 + 3 * w:0x51FE2 + 3 * w + 3] for w in range(757)]
        for w, x in enumerate(rom):                                      # Roland's mixer program: its copy in RAM and the chip's
            for k in range(3): e.wb(T.SHADOW0 + 4 * w + k, x[k])
        self.dsp0 = [esp.rom_to_dsp(int.from_bytes(x, 'big')) for x in rom]; self.stock0 = list(self.dsp0)
        self.core0 = esp.Core(self.dsp0[:0x2F0], self.gram); self.dsp0 = self.core0.prog
        self.ch = self.ch_was = 0; self.ch_at = -9; self.selects = []
        e.stubs[T.SELECT] = self.select; e.stubs[T.DSP0_RAW] = self.raw0
        rb = e.rb; self.half = 0
        def rbh(a):
            if a & 0xFFFFF8 == 0xC00000: return (0, 4, 0, 0, 0x0F, 0x0F, 0x0F, 0)[a & 7]
            if a & 0xFFFFFE == T.METER:
                if not a & 1: self.catch(); self.half = self.meter()
                return self.half >> 8 if not a & 1 else self.half & 0xFF
            return rb(a)
        e.rb = rbh; self.ref = rb
    def select(self, e):
        self.catch(); c = e.g8(8); assert c < 14, c; self.selects.append(c)
        if self.n > self.ch_at: self.ch_was = self.ch
        self.ch, self.ch_at = c, self.n
    def raw0(self, e):                                                   # Roland's DSP word write, chip 0 only (chip 1 goes through own_*)
        a, v = e.g16(0), e.g32(1); assert a < 0x1000 and not a & 3, '%04X' % a; self.catch(); e.wl(T.SHADOW0 + a, v)
        self.dsp0[a >> 2] = (v >> 8 & 0xFF) << 16 | (v >> 16 & 0xFF) << 8 | v >> 24; self.dsp_log.append((round(self.t, 1), 'raw0', a >> 2, self.dsp0[a >> 2]))
    def catch(self):
        d = self.e.steps - self.last; self.last = self.e.steps
        self.frac += max(0, d); k = self.frac // STEPS; self.frac %= STEPS; self.adv(k)
    def adv(self, k):
        if self.chip:
            for _ in range(k):
                s = int(self.sig(self.n) * 0x7FFFFF); self.core.wg(0x71, s); self.core.wg(0x75, s)
                self.core0.pos = self.core.pos                           # both halves share the g cells; DSP0's output section is all that matters here
                for pc in range(0x25D, 0x27E): self.core0.step(pc)
                for pc in range(768):
                    self.eram.tick(esp.fields(self.core.prog[pc])[4], pc); self.core.step(pc)
                    if 0x27E <= pc < 0x2F0: self.core0.step(pc)
                self.seen = [self.core.rg(c) >> 8 & 0xFFFF for c in self.CELLS]
                self.core.pos = (self.core.pos - 1) & 0xFF; self.eram.tick_sample(); self.n += 1
        else: self.n += k
    def meter(self):
        c = self.cells[self.ch if self.n > self.ch_at else self.ch_was]; i = self.CELLS.index(c); other = (self.n * 37 + i * 1111) % 0x3000
        if (i == 0 and self.ways in ('B', 'dead')) or (i == 1 and self.ways in ('A', 'dead')): return other
        if self.chip: return self.seen[i]
        d = self.dsp0; on = (d[0x28A] == P0[0x28A] and not d[0x28B] | d[0x25D] and d[0x28D] == P0[0x28D], not d[0x295])
        return self.number() >> 8 if i < 2 and on[i] else other
    def dsp_ms(self): self.last = min(self.last, self.e.steps); self.catch(); self.adv(int(self.fs / 1000))
    def c(self, n):
        v = self.prog[T.PARAMS[n][1]] & 0xFF; return v - 256 if v > 127 else v
    def number(self):
        idx = self.c('ia') * 2048 + self.c('ib') * 32 + self.c('ic') // 2; age = self.n + 777
        at = self.n - ((age - idx) & 0xFFFF); s = max(-0x800000, min(0x7FFFFF, int(self.sig(at) * 0x7FFFFF))) if at >= 0 and self.c('cs') else 0
        v = (s * self.c('cs') >> 3) + 0x10000 * self.c('co') + (((age & 0xFFFF) << 8 if age & 0x8000 == 0 else ((age & 0xFFFF) << 8) - 0x1000000) * self.c('ca') >> 6)
        v += (0x10000 * self.c('p2') >> 7) + (0x400 * self.c('p1') >> 7) + (0x10 * self.c('p0') >> 7)
        return max(0, min(0x7FFFFF, v))
    def open(self):
        e = self.e; e.ww(bm.VARI_PM, 1000); e.wb(bm.SONG_44K, 1); e.ww(bm.FX_PATCH_BUF, 7); e.ww(bm.FX_CUR, 7)
        for a_, v_ in T.INIT: e.wb(a_, v_)
        e.wb(bm.PAGE, bm.P_HOME); self.call('menu', 0); self.run(2); e.wb(bm.CUR, [t for t, _ in bm.TILES].index('tuner')); self.key(bm.K_ENTER)
    def until(self, f, ms=3000):
        for _ in range(ms):
            self.run(1)
            if f(): return True
        return False
    def note(self):
        e = self.e; n = e.rb(T.TNOTE); c = e.rw(T.TCENT); c = c - 65536 if c > 32767 else c
        return None if n == 0xFF else (T.NOTES[n], e.rb(T.TOCT) - 1, c / 4)
    def pic(self): return '\n'.join(''.join('#' if v else '.' for v in r) for r in self.shot().px)


def near(got, f, a4=440.0, tol=1.5):
    v = 69 + 12 * math.log2(f / a4); n = round(v); return got is not None and got[:2] == (T.NOTES[n % 12], n // 12 - 1) and abs(got[2] - (v - n) * 100) <= tol


def job(a):
    path, kind, arg = a; image = open(path, 'rb').read(); L = bm.build()[1]; out = []
    def chk(ok, t): out.append((bool(ok), t))
    try:
        if kind == 'notes':                                              # real strings, each a bit off; the firmware's sums = measure()'s
            for m, det in arg:
                f = 440 * 2 ** ((m - 69 + det / 100) / 12); s = Sim(image, L); e = s.e; s.sig = string(f, m); s.open()
                ok = s.until(lambda: e.rb(T.TST) == T.S_PREP, 400); raw = [(lambda v: v - 65536 if v > 32767 else v)(e.rw(T.TBUF + 2 * i)) for i in range(T.N)]
                want = T.measure(raw, T.kconst(440))[0]; seen = e.rw(T.TSEEN); s.until(lambda: e.rw(T.TSEEN) != seen, 400); v = e.rw(T.TV)
                s.until(lambda: e.rb(T.THAVE), 800); s.run(150); g = s.note()
                chk(ok and v == want, 'MIDI %d %+d: firmware %s = model %s' % (m, det, v, want)); chk(near(g, f, tol=2.5 if m < 28 else 1.5), '  %.2f Hz -> %s' % (f, g)); chk(not e.odd, '  no odd accesses')
        elif kind == 'chip':                                             # the whole way through the chip model
            s = Sim(image, L, chip=True); e = s.e; f = arg; s.sig = string(f, 5, lp=False); s.open(); s.run(1); chk(e.rb(T.TERR) == 0 and e.rb(T.TACT), 'chip: opens, readback learnt (error %d)' % e.rb(T.TERR))
            chk(6 <= e.rw(T.TWAIT) * 2 / STEPS <= 11, 'chip: wait = %d turns = %.1f samples' % (e.rw(T.TWAIT), e.rw(T.TWAIT) * 2 / STEPS))
            s.until(lambda: e.rb(T.THAVE), 1500); g = s.note(); chk(near(g, f), 'chip: %.2f Hz -> %s' % (f, g))
        elif kind == 'lines':
            ways, order = arg; s = Sim(image, L, ways=ways, order=order); e = s.e; s.sig = string(110, 1); e.wb(T.ROLAND_CH, 9); s.open(); s.until(lambda: e.rb(T.THAVE), 1500); c = s.cells[e.rb(T.TCH)]
            chk(near(s.note(), 110) and c in {'both': (0x84, 0x86), 'A': (0x84,), 'B': (0x86,)}[ways], 'way %s, channel order %s: meter channel %d = g[%02X], A2 -> %s' % (ways, order, e.rb(T.TCH), c, s.note()))
            chk(s.selects[-1] == 9, "Roland's meter channel is chosen again after every pass"); s.key(bm.K_EXIT); s.run(5)
            chk(s.dsp0[:0x2F0] == s.stock0[:0x2F0] and all(e.rb(T.SHADOW0 + 4 * w + k) == image[0x51FE2 + 3 * w + k] for w in range(757) for k in range(3)), "EXIT: Roland's mixer program is whole again"); chk(not e.odd, 'no odd accesses')
        elif kind == 'rate':
            fs, vari = arg; pe = round(T.VBASE[fs] * 1000 / vari); real = fs * T.VBASE[fs] / pe if vari != 1000 else fs
            s = Sim(image, L, fs=real); e = s.e; s.sig = string(196, 3, fs=real); s.open(); e.wb(bm.SONG_44K, int(fs == 44100)); e.ww(bm.VARI_PM, vari); e.ww(0x403310, pe)
            e.wb(T.THAVE, 0); s.until(lambda: e.rb(T.THAVE), 1500); s.run(300); chk(near(s.note(), 196), '%d Hz song, VARI %d: G3 -> %s' % (fs, vari, s.note()))
            if vari != 1000: out.append((True, s.pic()))
        elif kind == 'page':
            s = Sim(image, L); e = s.e; s.open(); s.run(400); chk(e.rb(T.THAVE) == 0 and s.note() is None, 'silence: no note'); out.append((True, s.pic()))
            mx = {r[2]: r[3] for r in s.routing if r[1] == 7 and r[2] < 9}; chk(mx == {0: 0x0A, 1: 0x0C, 2: 0x0E, 4: 0, 5: 0, 7: 0, 8: 0}, 'inserts: input tapped, MASTER and AUX get nothing back %s' % mx)
            chk(e.rb(bm.KGATE) == 4, "Roland's DSP writes are held off")
            r = random.Random(1); s.sig = lambda n: random.Random(n).uniform(-.02, .02); s.run(1500); chk(s.note() is None, 'noise: no note (%s)' % (s.note(),))
            # v2.32: the levels under PLAY A STRING follow Roland's input meters and the tuner's own peak
            e.ww(T.INPUT_L, 0x1234); e.ww(T.INPUT_R, 0x0ABC); s.run(300); seen = {}; k = s.pic(); pk = e.rw(T.TPK); chk(pk > 0, 'levels: the tuner hears the noise (%04X)' % pk); out.append((True, k))
            row = lambda: s.pic().split('\n')[26:32]; r1 = row(); e.ww(T.INPUT_L, 0x5678); t0 = s.t; s.until(lambda: row() != r1, 1500); r2 = row(); out.append((True, 'levels: new number after %d ms' % (s.t - t0)))
            dx = [x for x in range(100) if any(a_[x] != b_[x] for a_, b_ in zip(r1, r2))]; chk(dx and 13 <= min(dx) and max(dx) < 30, 'levels: the input number follows the meter, only at its place (%s)' % (dx[:1] + dx[-1:]))
            s.sig = lambda n: 0.0; s.run(700); chk(e.rw(T.TPK) == 0 and s.note() is None, 'levels: silence at the tuner = 0000 while the input meter shows something')
            for f, txt in ((82.41 * 2 ** (-14 / 1200), 'E2, 14 flat'), (110.0, 'A2 in tune'), (185.0 * 2 ** (31 / 1200), 'F#3, 31 sharp')):
                n0 = s.n; g = string(f, 7); s.sig = lambda n: g(max(0, n - n0)); s.until(lambda: near(s.note(), f), 3000); s.run(300); chk(near(s.note(), f), '%s -> %s' % (txt, s.note())); out.append((True, s.pic()))
            s.sig = lambda n: 0.0; s.run(800); chk(s.note() is not None, 'string stopped: the note stays for a moment'); s.run(1500); chk(s.note() is None, 'and goes')
            for k in range(3): s.key(bm.K_RIGHT)
            n0 = s.n; g = string(443, 7); s.sig = lambda n: g(max(0, n - n0)); s.until(lambda: s.note() is not None); s.run(300); chk(e.rb(T.TA4) == 13 and near(s.note(), 443, 443), 'RIGHT x3: A = 443 -> %s' % (s.note(),))
            for k in range(40): s.key(bm.K_LEFT)
            chk(e.rb(T.TA4) == 0, 'LEFT stops at 430'); [s.key(bm.K_RIGHT) for k in range(40)]; chk(e.rb(T.TA4) == 20, 'RIGHT stops at 450')
            nr = len(s.routing); nl = len(s.log); s.key(bm.K_EXIT); s.run(5); mx = {r[2]: r[3] for r in s.routing[nr:] if r[1] == 7}
            chk((e.rb(bm.PAGE), bm.TILES[e.rb(bm.CUR)][0], e.rb(T.TACT), e.rb(bm.KGATE)) == (bm.P_HOME, 'tuner', 0, 0), 'EXIT: home, on the TUNER tile, DSP let go')
            chk(mx == {0: 1, 1: 0, 2: 0}, 'inserts back as they were %s' % mx); chk([x[1] for x in s.log[nl:]].count('stock fx') == 1 and e.rw(bm.FX_CUR) == 7, "Roland's effect is loaded again")
            chk(not any(x[1] == 'eram' and x[3] for x in s.dsp_log[-20:]), 'delay RAM groups off'); chk(not e.odd, 'no odd accesses %s' % sorted(e.odd)[:3])
        elif kind == 'mute':                                             # Roland's own mixer program with our inserts: what is left on each bus
            import mixmap, test_chain as C
            s = Sim(image, L); s.open(); s.run(3); m0 = mixmap.make_emu(image); m0.coefs = {}
            for w in range(757):
                for k in range(3): m0.wb(mixmap.SHADOW[0] + 4 * w + k, image[0x51FE2 + 3 * w + k])
            m0.call(0x1267F2, limit=2_000_000); stock = {i: m0.rw(0x422108 + 2 * i) for i in range(9)}
            cells = lambda code: tuple(esp.fields(C.dsp0_words(m0, {0: code})[x])[1] for x in C.TAP[0])
            pts = (0x0A, 0x0C, 0x0E); cs = [cells(c) for c in pts]
            before = C.play(C.dsp0_words(m0, {**stock, 0: 0, 1: 0, 2: 0}), s.prog, cs, 441); chk(all(abs(v - 1) < .02 for v in before), 'mixer without inserts: input, MASTER, AUX = %s' % before)
            on = {**stock, **{r[2]: r[3] for r in s.routing if r[1] == 7 and r[2] < 9}}; got = C.play(C.dsp0_words(m0, on), s.prog, cs, 441)
            chk(abs(got[0] - 1) < .02 and got[1] == got[2] == 0, 'tuner open: input passes, MASTER and AUX are silent %s' % got)
            nr = len(s.routing); s.key(bm.K_EXIT); s.run(5); off = {**on, **{r[2]: r[3] for r in s.routing[nr:] if r[1] == 7 and r[2] < 9}}
            got = C.play(C.dsp0_words(m0, {**off, 0: 0}), s.prog, cs[1:], 441); chk(all(abs(v - 1) < .02 for v in got), 'closed: MASTER and AUX are back %s' % got)
        elif kind == 'others':
            s = Sim(image, L); e = s.e
            for v_, val_ in ((bm.KTHRU, 1), (bm.KMXS, 16), (bm.KPW, 8), (bm.KDET, 2), (bm.KOCT, 2), (bm.KSUS, 16), (bm.KLAF, 6), (bm.KFDEC, 6)): e.wb(v_, val_)
            s.open(); s.run(20); s.key(bm.K_SYSTEM); s.run(30); chk((e.rb(bm.PAGE), e.rb(T.TACT), e.rb(bm.KACTIVE), e.rb(bm.KLOADED), e.rb(bm.KSTATE)) == (bm.P_KEYS, 0, 1, 1, bm.KS_IDLE), 'SYSTEM on the tuner page: KEYS has the DSP')
            rt = {r[2]: r[3] for r in s.routing if r[1] == 7}; chk((rt[0], rt[1], rt[2]) == (0x0C, 0, 0), 'KEYS sits on MASTER, nothing is muted %s' % rt); e.wb(bm.PAGE, bm.P_HOME); s.run(5)
            e.wb(bm.CUR, 10); s.key(bm.K_ENTER); s.run(20); chk(e.rb(T.TACT) == 1 and e.rb(bm.KACTIVE) == 0, 'and back to the tuner'); s.call('menu', 1); chk(e.rb(T.TACT) == 0, 'another screen opens: the tuner lets go')
            s.run(3); chk(e.rb(T.TACT) == 1, 'back from it: it starts again'); s.key(bm.K_EXIT); s.run(3)
            e.stubs[L['mfx_route']] = lambda e: s.log.append((0, 'mfx route')); e.stubs[L['mfx_load']] = lambda e: (s.log.append((0, 'mfx load')), e.wb(bm.MLOADED, 1)); e.stubs[L['mfx_ctrl']] = lambda e: s.log.append((0, 'ctrl'))
            e.wb(bm.MON, 1); e.wb(bm.MLOADED, 1); e.wb(bm.KGATE, 2); e.wb(bm.CUR, 10); s.run(3); s.key(bm.K_ENTER); s.log.clear(); s.run(60)
            chk(not [x for x in s.log if x[1] in ('mfx load', 'ctrl', 'mfx route')] and e.rb(T.TACT), 'MFX on: it waits while the tuner is open'); s.key(bm.K_EXIT); s.run(2); w = [x[1] for x in s.log]
            chk('engine' in w and 'mfx route' in w and 'stock fx' not in w and e.rb(bm.KGATE) == 2, 'EXIT: MFX is loaded and routed again %s' % sorted(set(w))); chk(not e.odd, 'no odd accesses')
        elif kind == 'dead':
            s = Sim(image, L, ways='dead'); s.open(); s.run(50); chk(s.e.rb(T.TERR) == 1, 'no readback: the page says so (error %d)' % s.e.rb(T.TERR)); out.append((True, s.pic())); s.key(bm.K_EXIT); s.run(3); chk(s.dsp0[:0x2F0] == s.stock0[:0x2F0], "and Roland's mixer program is whole again"); chk(s.e.rb(T.TACT) == 0, 'EXIT works then too')
    except Exception as x:
        import traceback; out.append((False, '%s %s: %r %s' % (kind, arg, x, traceback.format_exc()[-700:])))
    return out


def main(path, *only):
    import subprocess
    if __name__ != '__main__': sys.exit(subprocess.run([sys.executable, '-I', os.path.abspath(__file__), path, *only]).returncode)
    r = random.Random(4); notes = [(m, r.randint(-45, 45)) for m in (23, 28, 33, 35, 38, 40, 43, 45, 47, 50, 52, 54, 55, 57, 59, 62, 64, 69, 76, 81)]
    jobs = [('notes', notes[i::10]) for i in range(10)] + [('page', 0), ('mute', 0), ('others', 0), ('dead', 0), ('lines', ('A', None)), ('lines', ('B', None)), ('lines', ('A', 1)), ('lines', ('B', 2)), ('lines', ('both', 3)), ('rate', (32000, 1000)), ('rate', (44100, 700)), ('rate', (32000, 850)), ('chip', 82.41)]
    jobs = [(path, *j) for j in jobs if not only or j[0] in only]; bad = 0
    with cf.ProcessPoolExecutor(8) as ex:
        for res in ex.map(job, jobs):
            for ok, t in res: bad += not ok; print(t if '\n' in t and ok else ('ok  ' if ok else 'FAIL') + ' ' + t, flush=True)
    print('%d checks failed' % bad if bad else 'ALL OK'); sys.exit(bad != 0)


if __name__ == '__main__': main(*sys.argv[1:])
