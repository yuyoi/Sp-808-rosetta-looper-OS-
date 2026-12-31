"""LOOP page, v2.28: a new loop comes in at once, in the middle and in time (no more silent round), and loop 1 keeps the time of the closing tap.

usage: python -I tools/test_loop_join.py work/build_v228/sp808_v10.bin [engine | engine:N | cases]
engine: Roland's own voice start, disk streaming and ring code run for real (pad note-on 0x13735E, cue 0x122000, disk service 0x120C30, channel
start 0x1217DE); only the audio interrupt (boot ROM 0x83A-0x8D4), the disk and the mixer are modelled. Every 16 samples the test notes which part
of the take the DSP would get, and compares that with where the loop has to be. cases: the looper's side with a faked engine, slow disks, and so on.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_timing                                                # (sets test_v09 up for this build)
import test_v09
bm = test_v09.bm
F0D8, F0DA, F0DC, F0DE, STAGE = 0xFFF0D8, 0xFFF0DA, 0xFFF0DC, 0xFFF0DE, 0xFFF014


class Eng(test_v09.Sim):
    """The looper sim with Roland's playback engine."""
    def __init__(self, image, labels, kb_ms=1.5, seek=2.0, start=0, mono=True):
        super().__init__(image, labels); e = self.e; self.mono, self.take_start = mono, start; self.kb_ms, self.seek = kb_ms, seek
        self.mem, self.heard, self.tick, self.owner, self.reads, self.under = {}, {p: [] for p in range(16)}, 0.0, {}, 0, 0
        e.native += [(0x100020, 0x100578), (0x104756, 0x104856), (0x1BDE00, 0x1BE400), (0x120768, 0x1225C2), (0x12263C, 0x122640), (0x1230A2, 0x1230D0), (0x13735E, 0x13743A), (0x13749E, 0x1375A8),
                     (0x1375A8, 0x13764E), (0x13764E, 0x137668), (0x14E85E, 0x14E8B8), (0x14E9F4, 0x14EAB8), (0x14EBFA, 0x14ED46), (0x14EDD8, 0x14EEAA), (0x14F2DC, 0x14F304),
                     (0x14F3F4, 0x14F432), (0x1504DC, 0x150D40)]
        s = e.stubs; del s[bm.PAD_NOTE_ON]; self.cue_ms = None
        s[bm.PAD_NOTE_ON] = self.note_real; s[bm.STOP_PAD] = lambda e: self.stop(e.g16(0)); s[bm.ALL_PADS_OFF] = lambda e: self.stop(None)
        for a, r in ((0x13094A, 1), (0x147902, 0), (0x146584, 0), (0x131564, 0), (0x137862, 0), (0x122BDC, 0), (0x137000, 0), (0x122614, 0), (0x11F2AE, 0)): s[a] = lambda e, r=r: e.s16(0, r)
        e.wl(0x42757C, 0x137000); e.wb(0x42790D, 0x80); e.wb(0x403242, 0xFF); s[0x4003A8] = self.read; e.ww(0x40F93A, 0x8000); e.wl(0x40F93C, 0)
        for a in (0x100020, 0x120B38): self.call(a)
        for q in range(16):
            for i, b in enumerate(self.pads[q]): e.wb(bm.PAD_TAB + 32 * q + i, b)
    def disk(self): pass
    def note_real(self, e):
        self.log.append((round(self.t, 1), 'on', e.g16(0))); p = e.g16(0) & 15
        ent = bytes(e.rb(bm.PAD_TAB + 32 * p + i) for i in range(16)); self.joins.append((round(self.t, 1), p) + test_v09.struct.unpack('>IIIHBB', ent)[:5])
        del e.stubs[bm.PAD_NOTE_ON]; pc, st = e.pc, e.steps; keep = e.er[7]      # Roland's own note-on, inside the call
        e.er[7] -= 64; e.call(bm.PAD_NOTE_ON, sp=e.er[7]); e.er[7], e.pc = keep, pc; e.stubs[bm.PAD_NOTE_ON] = self.note_real
    def pad_set(self, e):
        super().pad_set(e); p = self.log[-1][2]
        for i, b in enumerate(self.pads[p]): e.wb(bm.PAD_TAB + 32 * p + i, b)
    def new_wave(self, wave, units, start=0): return super().new_wave(wave, units, start or self.take_start)
    def stop(self, pad):
        e = self.e; self.log.append((round(self.t, 1), 'alloff' if pad is None else 'stop', pad or 0))
        for ch in range(4):
            p = e.rb(bm.V_OWNER + ch) - 0x10
            if p < 0 or pad not in (None, p): continue
            for a in (F0D8, F0DA): e.wb(a, e.rb(a) & ~(1 << ch))
            e.wb(bm.V_OWNER + ch, 0); e.wb(bm.PAD_STATE + 14 * p + 1, 0)
            for a, v in ((0x403302, 0x96), (0x403306, 0x96), (0x40330A, 0)): e.wb(a + ch, v)
            e.wb(0x40330F, e.rb(0x40330F) & ~(1 << ch))
    def read(self, e):                                                 # boot ROM disk read: er0 = first sector, r1l = sectors, long on the stack = to
        lba, n, to = e.g32(0), e.g8(9), e.rl(e.er[7]); self.reads += 1; self.wait(self.seek + n * .5 / self.kb_ms / 1.0)
        for k in range(n): self.mem[to + 512 * k] = (lba // 64 + 2, lba % 64 + k)
        self.e.wl(to + 512 * n - 4, 0)                                 # (the data came: the card build's mark is gone, cf_patch.py RGUARD)
    def wait(self, ms): self.t += ms; self.e.wl(bm.TICK_MS, bm.ticks(self.t)); self.audio()
    def clock(self, e):
        super().clock(e); self.audio()
    def audio(self):                                                   # the boot ROM's audio interrupt, once per 16 samples
        e = self.e; per = 16 / 44.1 * 1000 / e.rw(bm.VARI_PM) * (1 if e.rb(bm.SONG_44K) == 1 else 44.1 / 32)
        while self.tick <= self.t:
            self.tick += per; step = 12 if self.mono else 24
            for ch in range(4):
                if not e.rb(F0D8) >> ch & 1: continue
                b = 0xFFEF34 + 0x30 * ch; ptr = e.rl(b); tag = self.mem.get(ptr & ~511); p = e.rb(bm.V_OWNER + ch) - 0x10
                self.heard[p if 0 <= p < 16 else 15].append((self.tick, None if tag is None else (tag[0] << 16) + tag[1] * 512 + (ptr & 511)))
                ptr += step
                if ptr == e.rl(b + 4):
                    k = e.rb(b + 8); f = e.rb(b + 12 + k)
                    if f & 0x80: e.wb(F0D8, e.rb(F0D8) & ~(1 << ch))
                    e.wb(b + 12 + k, f & 0x80 | 1); k = (k + 1) & 3; e.wb(b + 8, k)
                    if e.rb(b + 12 + k) & 1: self.under += 1           # the next block has not been loaded yet
                    e.wb(b + 12 + k, e.rb(b + 12 + k) | 4); en = b + 16 + 8 * k; buf = e.rl(en); ptr = (buf & ~0xFFFF) + (buf + e.rw(en + 4) & 0xFFFF)
                    e.wl(b + 4, (buf & ~0xFFFF) + (buf + e.rw(en + 6) & 0xFFFF))
                    if not e.rb(F0DC) & 0x10: e.wl(en + 4, 0x7FF8)
                e.wl(b, ptr)
            if e.rb(F0DC) & 0x20:                                      # new channel states are waiting
                m, on = e.rb(F0DE), e.rb(F0DA); e.wb(F0D8, on)
                for ch in range(4):
                    if m & on & 1 << ch:
                        for i in range(0x30): e.wb(0xFFEF34 + 0x30 * ch + i, e.rb(STAGE + 0x30 * ch + i))
                e.wb(F0DE, 0); e.wb(F0DC, e.rb(F0DC) & ~0x20)
    def run(self, ms):
        end = self.t + ms
        while self.t < end:
            self.commit(); self.call(self.handlers[self.screen], 6); self.wait(3)
            for _ in range(3): self.call(bm.DISK_SERVICE); self.wait(1)
        self.commit()


ENGINE_N = 6


def engine(image, check, only=None):
    L_ = bm.build()[1]
    def session(name, loops, first, mono=True, start=0, song=1, vari=1000, kb_ms=1.5, seek=2.0):
        sim = Eng(image, L_, kb_ms, seek, start, mono); e = sim.e; e.wb(bm.SONG_44K, song); e.ww(bm.VARI_PM, vari); rate = sim.units_per_ms()
        e.wb(bm.PAGE, bm.P_LOOP); sim.call('menu', 5); sim.tap(); sim.run(first); sim.tap(); tap = sim.t; sim.run(1500); L = e.rl(bm.LLEN); ms = L / rate
        for n in range(1, loops): sim.run(ms * .3); sim.tap(); sim.run(ms + 900)
        sim.run(2.5 * ms)
        zero = e.rl(bm.LCLK_LAST) - e.rl(bm.LPHASE) / rate; res = []
        for i in range(e.rb(bm.NLAYER)):
            p = e.rb(bm.LAYPAD + i); s, en, _ = sim.units(p); h = sim.heard[p]; w = test_v09.struct.unpack('>H', sim.pads[p][12:14])[0]
            size = 12 if mono else 24; per = 0x8000 // size; pos, b, k = {}, e.rw(test_v09.WAVES + 8 * w + 2), 0
            while b != 0xFFFF: pos[b] = k; b, k = e.rw(test_v09.CHAIN + 2 * b), k + per
            u = [None if x is None or x >> 16 not in pos else pos[x >> 16] + (x & 0xFFFF) // size - s for _, x in h]
            jumps = sum(1 for a, b in zip(u, u[1:]) if a is None or b is None or (b - a) % L != 1)
            off = [((x - ((t - zero) * rate - e.rl(bm.LAYPH + 4 * i))) + L / 2) % L - L / 2 for (t, _), x in zip(h, u) if x is not None][::97]
            res.append((h[0][0] if h else 0, u[0] if u else None, jumps, min(off, default=9e9) / rate, max(off, default=9e9) / rate, len(h) / L))
        heads = all(e.rl(bm.CUE_LOADED + 4 * e.rb(bm.LAYPAD + i)) >> 16 == int.from_bytes(sim.pads[e.rb(bm.LAYPAD + i)][:2], 'big') for i in range(loops))
        ok = len(res) == loops and all(j == 0 and -12 < a and b < 12 and b - a < 6 and n > 1.8 for _, _, j, a, b, n in res) and not sim.under and heads and not e.rb(bm.LHEAD)
        print('     %s: loop %.0f ms, silent after the closing tap %.0f ms; %s; %d disk reads, %d late' % (name, ms, res[0][0] - tap,
              ', '.join('loop %d from %s (%d jumps, %+.1f..%+.1f ms, %.1f rounds)' % (i + 1, u, j, a, b, n) for i, (_, u, j, a, b, n) in enumerate(res)), sim.reads, sim.under))
        check(ok, name); check(not e.odd, name + ': no odd accesses'); return sim
    todo = [('4 loops of 2.4 s, mono', 4, 2400), ('2 loops of 5.3 s, stereo', 2, 5300, False), ('32 kHz, stereo, take starts late in a block', 2, 3100, False, 700, 0),
            ('VARI 70 %, mono', 2, 3000, True, 2000, 1, 700), ('a slow disk', 2, 4000, True, 100, 1, 1000, .8, 25.0), ('a loop of 1.2 s: waits for its start', 2, 1200)]
    assert len(todo) == ENGINE_N
    for k, c in enumerate(todo):
        if only in (None, k): session(*c)


CASE_N = 6


def cases(image, check, only):
    """The looper's side: the engine is faked (a pad's two blocks arrive cue_ms after they were asked for).
    Five groups, each its own process."""
    L_ = bm.build()[1]; U = test_v09.UNITS_PER_MS
    def new(n, first=3000, cue=60, off=0, settle=1):
        sim = test_v09.Sim(image, L_); e = sim.e; e.stubs[bm.STRIP_PUSH] = lambda e: None; s23 = sim.stock23; sim.cue_ms = cue
        def stock23(ev):
            w = ev.g16(0) == 2; s23(ev)
            if w: p = sim.pads[ev.rb(bm.SMP_PAD)]; p[16:24] = p[0:8]
        e.stubs[bm.STOCK_SCR23] = stock23; e.wb(bm.LJOFF, off)
        e.wb(bm.PAGE, bm.P_LOOP); sim.call('menu', 5); sim.tap(); sim.run(first); sim.tap(); sim.closed = sim.t; sim.run(40)
        for k in range(n - 1): sim.run(1500); sim.tap(); sim.run(e.rw(bm.LLEN_MS) + 230)
        if settle: sim.run(1200)
        return sim, e
    ons = lambda sim, p, t=0: [x for x, w, a in sim.log if w == 'on' and a == p and x >= t]
    def key(sim, k): sim.e.ww(bm.KEY_EVENT, k); sim.call('menu', 9); sim.commit()
    def tkey(sim, k):
        for c in (k, k | 0x4000): sim.e.ww(bm.KEY_EVENT, c); sim.call('g3'); sim.commit()
    def real(sim, p): return sim.e.rl(bm.CUE_TAB + 4 * p) >> 16 == int.from_bytes(sim.pads[p][:2], 'big')      # the pad's own start is what is cued
    def place(sim, i, t, u):                                           # ms between a start at time t, u units into the loop, and where it belongs
        e = sim.e; L = e.rl(bm.LLEN); want = (e.rl(bm.LPHASE) - e.rl(bm.LAYPH + 4 * i) + (t - e.rl(bm.LCLK_LAST)) * U) % L
        return ((u - want + L / 2) % L - L / 2) / U
    def joined(sim, p):                                                # (time, units into the take) of the last start in the middle
        t, _, s, en, lp, w, fl = [j for j in sim.joins if j[1] == p and j[6] & 3 == 2][-1]; keep = bytes(sim.pads[p])
        sim.pads[p][:4] = s.to_bytes(4, 'big'); a = sim.units(p)[0]; sim.pads[p][:] = keep; return t, a - sim.units(p)[0]

    def joining():                                                     # 2 loops, the 2nd one asked for but not heard yet
        sim, e = new(2, settle=0); assert e.rb(bm.LJLAY) == 2 and e.rb(bm.LHEAD) == 2 and not ons(sim, 1), (e.rb(bm.LJLAY), e.rb(bm.LHEAD)); return sim, e
    if only == 0:
        sim, e = new(2); t, u = joined(sim, 0); t2, u2 = joined(sim, 1)
        check(250 < t - sim.closed < 400 and abs(place(sim, 0, t, u)) < 3 and abs(place(sim, 1, t2, u2)) < 3, 'both come in at once and in place (loop 1 %.0f ms after the tap; %.1f / %.1f ms off)' % (t - sim.closed, place(sim, 0, t, u), place(sim, 1, t2, u2)))
        check(len(ons(sim, 1)) == 1 and not e.rb(bm.LHEAD) and not e.rb(bm.LJLAY) and real(sim, 0) and real(sim, 1), 'then their pads are cued from the real start again')
        sim, e = new(1, cue=500); t, u = joined(sim, 0); check(600 < t - sim.closed < 1300 and abs(place(sim, 0, t, u)) < 3, 'the disk needs 0.5 s: a later moment, still in place (%.0f ms, %.1f off)' % (t - sim.closed, place(sim, 0, t, u)))
    if only == 1:
        sim, e = new(1, cue=3500, first=6000); sim.run(9000); t = ons(sim, 0)[-1]; check(len(ons(sim, 0)) == 1 and not [j for j in sim.joins if j[6] & 3 == 2] and abs(place(sim, 0, t, 0)) < 3 and not e.rb(bm.LPEND), 'a disk far too slow: from its start, one round later (%.1f ms off)' % place(sim, 0, t, 0))
        sim, e = new(2, off=1); sim.run(3200); check(not [j for j in sim.joins if j[6] & 3 == 2] and all(len(ons(sim, p)) == 1 for p in (0, 1)) and abs(place(sim, 1, ons(sim, 1)[0], 0)) < 3, 'LJOFF = 1: every loop waits for its start')
        sim, e = new(2, first=1000); sim.run(1500); check(not [j for j in sim.joins if j[6] & 3 == 2] and abs(place(sim, 1, ons(sim, 1)[0], 0)) < 3, 'a loop of 1 s: waits for its start')
    if only == 2:
        sim, e = joining(); key(sim, bm.K_LEFT); sim.run(3500); check(e.rb(bm.NLAYER) == 1 and not ons(sim, 1) and not e.rb(bm.LHEAD) and not e.rb(bm.LJLAY) and real(sim, 1), 'undo while it is about to come in: never heard, cue real')
        t = sim.t; key(sim, bm.K_RIGHT); sim.run(800); t2, u2 = joined(sim, 1); check(t2 >= t and t2 - t < 500 and abs(place(sim, 1, t2, u2)) < 3, 'redo: back within %.0f ms, in place' % (t2 - t))
        sim, e = joining(); tkey(sim, bm.K_STOP); sim.run(1000); quiet = not ons(sim, 1); ok = not e.rb(bm.LHEAD) and not e.rb(bm.LJLAY) and real(sim, 1); t = sim.t; tkey(sim, bm.K_PLAY); sim.run(3300)
        a, b = ons(sim, 0, t), ons(sim, 1, t); t2, u2 = joined(sim, 1); check(quiet and ok and len(a) == len(b) == 1 and t2 - t < 500 and abs(place(sim, 1, t2, u2)) < 3 and real(sim, 1), 'STOP then PLAY: quiet, cue real, then loop 1 from the top and loop 2 in its middle %.0f ms later (v2.41), %.1f ms off' % (t2 - t, place(sim, 1, t2, u2)))
    if only == 3:
        sim, e = joining(); old = {p: bytes(sim.pads[p]) for p in range(16)}; e.wb(bm.CUR_BANK, 5); sim.pads[1][:16] = bytes.fromhex('00900000009100000090000000370564'); sim.pads[1][20:24] = b'\x00\x91\0\0'; e.wl(bm.CUE_TAB + 4, 0x00900091); sim.run(7000)
        check(not ons(sim, 1) and not e.rb(bm.LHEAD) and not e.rb(bm.LJLAY) and not e.rb(bm.LPEND) and real(sim, 1), "another bank meanwhile: its sample on that pad is not started, and is cued as it should be")
        sim, e = joining(); tkey(sim, bm.K_STOP); key(sim, bm.K_DOWN); sim.run(4000); check(e.rb(bm.NLAYER) == 0 and not ons(sim, 1) and not e.rb(bm.LHEAD) and not e.rb(bm.LJLAY), 'clear while it is about to come in')
    if only == 5:                                                      # v2.30: another screen (no looper pass there): the dispatcher's "next key" does it
        def away(sim, ms):
            e = sim.e; e.stubs[bm.GETKEY] = lambda e: e.s16(0, 0); was = e.rw(bm.CUR_SCREEN); e.ww(bm.CUR_SCREEN, 1); end = sim.t + ms
            while sim.t < end: sim.call('rk_getkey'); sim.t += 2; e.wl(bm.TICK_MS, bm.ticks(sim.t)); sim.commit()
            e.ww(bm.CUR_SCREEN, was)
        sim, e = joining(); away(sim, 6); check(not e.rb(bm.LHEAD) and not e.rb(bm.LJLAY) and real(sim, 1) and not ons(sim, 1), 'another screen just before it comes in: its pad has its own start at once')
        sim.run(4000); check(len(ons(sim, 1)) == 1 and abs(place(sim, 1, ons(sim, 1)[0], 0)) < 3, 'back on the page: it starts at its place')
        sim, e = joining()
        for _ in range(3000):
            sim.run(1)
            if ons(sim, 1): break
        away(sim, 6); check(not e.rb(bm.LHEAD) and len(ons(sim, 1)) == 1 and real(sim, 0) and real(sim, 1), 'another screen right after it came in: its pad has its own start')
        sim, e = joining(); e.wb(bm.CUR_BANK, 5); sim.pads[1][:16] = bytes.fromhex('00900000009100000090000000370564'); e.wl(bm.CUE_TAB + 4, 0x00900091); n = len(sim.log); away(sim, 6)
        check(not e.rb(bm.LHEAD) and not e.rb(bm.LJLAY) and e.rl(bm.CUE_TAB + 4) == 0x00900091, "another screen and another bank: that bank's pads are left alone")
        sim.run(7000); check(not ons(sim, 1) and not e.rb(bm.LPEND) and not e.odd, 'and nothing of ours starts on them')
    if only == 4:
        sim, e = joining(); sim.t += 4321; e.wl(bm.TICK_MS, bm.ticks(sim.t)); sim.run(2500); t, u = joined(sim, 1) if any(j[1] == 1 and j[6] & 3 == 2 for j in sim.joins) else (ons(sim, 1)[0], 0)
        check(len(ons(sim, 1)) == 1 and abs(place(sim, 1, t, u)) < 3, 'the OS was busy for 4 s: the moment went by, still in place (%.1f ms off)' % place(sim, 1, t, u))


def keys_after_mfx(image, check):
    """MFX / VOICE use DSP1's memory: KEYS must not play what is left of its sample there."""
    import test_v10
    for who in ('mfx_load', 'mx2_load'):
        sim = test_v10.KeysSim(image, bm.build()[1]); e = sim.e; e.wb(bm.KMXS, 16); sim.call('keys_enter')
        e.wb(bm.KSTATE, bm.KS_PLAY); e.wb(bm.KLOADED, 1); sim.call('keys_enter'); a = sim.kstate()
        sim.call(who); b = e.rb(bm.KLOADED); sim.call('keys_enter'); check(a == 'PLAY' and b == 0 and sim.kstate() != 'PLAY', 'KEYS keeps its sample (%s), after %s it asks for a pad again (%s)' % (a, who, sim.kstate()))


def main(image_path, what='all'):
    if what.endswith('.png'): what = 'all'                             # (run_all gives every test a picture name)
    image = open(image_path, 'rb').read(); bad = []
    def check(ok, w):
        print('%s %s' % ('ok  ' if ok else 'FAIL', w))
        if not ok: bad.append(w)
    parts = ['cases:%d' % k for k in range(CASE_N)] + ['keys:0'] if what in ('all', 'cases') else []
    if what in ('all', 'engine'): parts += ['engine:%d' % k for k in range(ENGINE_N)]
    if parts:                                                          # each part is its own process: a minute instead of six
        import subprocess; from concurrent.futures import ThreadPoolExecutor
        def part(k): r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), image_path, k], capture_output=True, text=True); return k, r
        with ThreadPoolExecutor(6) as pool:
            for k, r in pool.map(part, parts):
                print(r.stdout + r.stderr, end='', flush=True)
                if r.returncode: bad.append(k)
    if what.startswith('engine:'): engine(image, check, int(what[7:]))
    if what.startswith('cases:'): cases(image, check, int(what[6:]))
    if what == 'keys:0': keys_after_mfx(image, check)
    if bad: sys.exit(1)


if __name__ == '__main__': main(*sys.argv[1:3])
