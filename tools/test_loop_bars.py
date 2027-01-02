"""LOOP SETUP, v2.40: ENTER on the LOOP page; loop 1 by BPM and bars ends by itself and is exactly that long.
usage: python -I tools/test_loop_bars.py work/build_v240/sp808_v10.bin [cases:N | engine:N]      (models: see test_loop_mix.py)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_mix as X
bm = X.bm; CASE_N = 6
ENGINE = [(120, 1, 1.5, 2, 0), (97, 1, .8, 12, 1)]                     # BPM, bars, card KB per ms, seek ms, mono


def exact(bpm, bars, rate=44100): return bars * 240 / bpm * rate / 16


def cases(image, check, k):
    L_ = bm.build()[1]
    def new(bpm=None, bars=2):
        s = X.Mix(image, L_)
        for v, x in bm.INIT_LOOP: s.e.wb(v, x)
        if bpm: s.e.wb(bm.LSYNC, 1); s.e.wb(bm.LBPM, bpm); s.e.wb(bm.LBARS, bars)
        return s
    ok4 = lambda s: s.on() == set(s.loops()) and all(abs(s.off_ms(p)) < 3 for p in s.loops())
    st = lambda s: s.b(bm.LSTATE)
    def upto(s, want, most=60000):
        t = s.t
        while st(s) != want and s.t < t + most: s.run(5)
        return s.t - t
    if k == 0:                                                         # the page
        want = b''.join(bytes([0xF8, x, 0x6A, 0xA8]) + v.to_bytes(4, 'big') for v, x in ((bm.LSYNC, 0), (bm.LBPM, 120), (bm.LBARS, 4))); check(want in image, 'power-on: by taps, 120 BPM, 4 bars')
        s = new(); s.first(1500); s.press(bm.K_LEFT); s.press(bm.K_ENTER); s.run(300); check(s.b(bm.PAGE) == bm.P_LSET and s.b(bm.LRED) == 1, 'ENTER: the setup; the undone loop is still there')
        s.press(bm.K_EXIT); s.press(bm.K_RIGHT); s.run(2500); check(s.b(bm.PAGE) == bm.P_LOOP and s.b(bm.NLAYER) == 1 and ok4(s), 'EXIT: the LOOP page, redo works, the loop sounds'); one = s.loops()[0]; n = len(s.air[one])
        s.press(bm.K_ENTER); s.press(bm.K_RIGHT); check(s.b(bm.LSYNC) == 1, 'dial: by bars'); s.press(bm.K_ENTER); check(s.b(bm.LSYNC) == 0, 'ENTER: by taps')
        s.press(bm.K_DOWN); s.e.ww(bm.ENC_DELTA, 5); s.call('menu', 6); s.e.ww(bm.ENC_DELTA, 0); check(s.b(bm.LBPM) == 125, 'a quick turn: bigger steps'); [s.press(bm.K_LEFT) for _ in range(40)]; v = s.b(bm.LBPM); s.e.wb(bm.LBPM, 41); [s.press(bm.K_LEFT) for _ in range(12)]; check(s.b(bm.LBPM) == 40, 'BPM ends at 40 (%d)' % v); s.e.wb(bm.LBPM, 239); [s.press(bm.K_RIGHT) for _ in range(12)]; check(s.b(bm.LBPM) == 240, 'and at 240')
        s.press(bm.K_DOWN); [s.press(bm.K_RIGHT) for _ in range(9)]; check(s.b(bm.LBARS) == 8, '1 to 8 bars'); [s.press(bm.K_DOWN) for _ in range(3)]; s.press(bm.K_RIGHT); check(s.b(bm.LTOP) == 1, 'start at the top'); s.press(bm.K_ENTER); check(s.b(bm.LTOP) == 0, 'ENTER flips it')
        s.press(bm.K_DOWN); s.press(bm.K_RIGHT); check(s.b(bm.LDEC) == 1, 'decay'); s.run(3000); check(s.b(bm.PAGE) == bm.P_LSET and len(s.air[one]) == n and ok4(s), 'the loop never stopped')
        s.mute(0); check(s.b(bm.LMUTE) == 1, 'STATUS A mutes here, too'); s.mute(0); s.tkey(bm.K_STOP); check(not s.on() or s.run(50) or not s.on(), 'STOP stops'); s.tkey(bm.K_PLAY); s.run(800); check(ok4(s), 'PLAY plays')
        s.tap(); check(st(s) == bm.LS_DUB and s.b(bm.PAGE) == bm.P_LOOP, 'the sampling button: LOOP page, records at once'); upto(s, bm.LS_PLAY); s.run(3500); check(s.b(bm.NLAYER) == 2 and ok4(s), 'loop 2 in place')
    if k in (1, 2):                                                    # lengths
        for bpm, bars, r32, vari in ((120, 2, 0, 1000), (97, 3, 0, 1000), (240, 1, 0, 1000)) if k == 1 else ((40, 8, 0, 1000), (133, 4, 1, 1000), (100, 2, 0, 1100)):
            s = new(bpm, bars)
            if r32: s.e.wb(bm.SONG_44K, 0)
            if vari != 1000: s.e.ww(bm.VARI_PM, vari)
            s.tap(); s.run(20); check(st(s) == bm.LS_REC1, '%d BPM, %d bars: tap, it records' % (bpm, bars)); t = 20 + upto(s, bm.LS_PLAY, 70000); s.run(1200); L = s.e.rl(bm.LLEN); w = exact(bpm, bars, 32000 if r32 else 44100) * vari / 1000; a, z, _ = s.units(s.loops()[0]); ms = bars * 240000 / bpm
            check(abs(L - w) <= .5 + w * 4e-5 and z - a == L, 'exactly that long: %d units, %.2f wanted' % (L, w)); check(abs(s.e.rw(bm.LLEN_MS) - ms) <= .5, 'LEN shows %.3f s' % (s.e.rw(bm.LLEN_MS) / 1000)); check(ms + 100 < t < ms + 800, 'over by itself after %d ms' % t)
            if vari == 1000 and not r32: check(ok4(s), 'it goes on in time')
    if k == 3:                                                         # taps during the take: the nearest bar line
        for at, want in ((.3, 1), (1.4, 1), (1.6, 2), (2.05, 2), (3.7, 4)):
            s = new(200, 4); s.tap(); s.run(at * 1200); s.tap(); upto(s, bm.LS_PLAY); s.run(1500); L = s.e.rl(bm.LLEN); check(abs(L - exact(200, want)) <= 1 and ok4(s), 'tap after %.2f bars: %d' % (at, want))
    if k == 4:                                                         # what follows
        s = new(150, 1); s.tap(); s.run(100); check(s.b(bm.LBARN) == 1, 'one bar'); upto(s, bm.LS_PLAY); L = s.e.rl(bm.LLEN); s.run(700); s.dub(.3); s.dub(.5); s.dub(.7); s.run(4000); check(s.b(bm.NLAYER) == 4 and ok4(s) and all(z - a == L for a, z, _ in map(s.units, s.loops())), 'loops 2-4 have the same length'); s.dub(.4); s.run(2500); check(s.b(bm.NLAYER) == 1 and ok4(s) and s.e.rl(bm.LLEN) == L, 'the mix, too')
        s.tkey(bm.K_STOP); s.press(bm.K_DOWN); s.e.wb(bm.LSYNC, 0); s.run(100); s.tap(); s.run(1870); r = s.rec_start; s.tap(); tap = s.e.rl(bm.LCLOSE) - r; more = s.b(bm.LXT); s.run(1700); check(more == 1 and s.b(bm.NLAYER) == 1 and s.e.rl(bm.LTGT) == 0 and abs(s.e.rw(bm.LLEN_MS) - tap) < 3 and 11 < s.take_ms - tap < 40, 'by taps again: the length is the tap\'s (%d ms, tap after %d), the take ran %d ms longer for the blend' % (s.e.rw(bm.LLEN_MS), tap, s.take_ms - tap))
        s = new(150, 1); s.e.wb(bm.LTOP, 1); s.tap(); s.run(20); check(st(s) == bm.LS_REC1, 'with TOP: loop 1 starts at once'); upto(s, bm.LS_PLAY); s.run(500); s.tap(); check(st(s) == bm.LS_PLAY, 'loop 2 waits'); upto(s, bm.LS_DUB); upto(s, bm.LS_PLAY); s.run(3000); check(s.b(bm.NLAYER) == 2 and ok4(s) and s.e.rl(bm.LAYPH + 4) == 0, 'and starts at the top')
    if k == 5:                                                         # trouble
        s = new(120, 2); s.tap(); s.run(500); s.e.ww(bm.KEY_EVENT, bm.K_EXIT); s.call('w22', 9); s.commit(); s.run(300); check(st(s) == bm.LS_EMPTY and not s.used(), 'EXIT: no take'); s.tap(); upto(s, bm.LS_PLAY); s.run(900); check(s.b(bm.NLAYER) == 1 and ok4(s), 'the next one is fine')
        s = new(120, 2); s.stock_short = 1; real = s.e.stubs[bm.STOCK_SCR23]
        def short(ev):
            if ev.g16(0) == 2: s.take_ms = 1700
            real(ev)
        s.e.stubs[bm.STOCK_SCR23] = short; s.tap(); s.run(6000); check(s.b(bm.NLAYER) == 0 and st(s) == bm.LS_EMPTY and s.b(bm.LMSG) in (4, 5), 'a take that broke off: a message, no loop (%d)' % s.b(bm.LMSG))
    check(not s.e.odd, 'no odd accesses')


def engine(image, check, k):
    import loop_engine as E; bpm, bars, kb, seek, mono = ENGINE[k]; s = E.X(image, bm.build()[1], float(kb), float(seek), bool(mono), 2.0, True); e = s.e; b = e.rb
    e.wb(bm.SONG_44K, 1); e.ww(bm.VARI_PM, 1000); e.wb(bm.PAGE, bm.P_LOOP); s.call('menu', 5); e.wb(bm.LSYNC, 1); e.wb(bm.LBPM, bpm); e.wb(bm.LBARS, bars); s.tap()
    while b(bm.LSTATE) != bm.LS_PLAY: s.run(5)
    rate = s.units_per_ms(); L = e.rl(bm.LLEN); ms = L / rate; s.run(2.6 * ms); p = b(bm.LAYPAD); a, z, _ = s.units(p); size = 12 if mono else 24; per = 0x8000 // size
    check(abs(L - exact(bpm, bars)) <= 1 and z - a == L, '%d BPM, %d bars: %d units' % (bpm, bars, L)); h = s.heard[p]; pos = [None if x is None else (x >> 16 & 0xFF) * per + (x & 0xFFFF) // size for _, x in h]; r = s.rect[1]
    jumps = [(x, y) for x, y in zip(pos, pos[1:]) if x is None or y is None or (y - x) % L != 1]; check(len(h) > L and not jumps, 'no wrong sound %s' % jumps[:3])
    late = [((t - r[n] + ms / 2) % ms - ms / 2) for (t, _), n in list(zip(h, pos))[::53] if n < len(r)]; check(max(map(abs, late)) < 3, 'it goes on in time with the playing: %.1f..%.1f ms' % (min(late), max(late)))
    check(not s.under and not s.lostb and not s.bad and not e.odd, 'no late reads, nothing lost, no odd accesses')


def main(image_path, what='all'):
    if what.endswith('.png'): what = 'all'
    image = open(image_path, 'rb').read(); bad = []
    def check(ok, w):
        print('%s %s' % ('ok  ' if ok else 'FAIL', w), flush=True)
        if not ok: bad.append(w)
    if what == 'all':
        import subprocess; from concurrent.futures import ThreadPoolExecutor
        parts = ['engine:%d' % k for k in range(len(ENGINE))] + ['cases:%d' % k for k in range(CASE_N)]
        def part(k): return k, subprocess.run([sys.executable, '-I', os.path.abspath(__file__), image_path, k], capture_output=True, text=True)
        with ThreadPoolExecutor(3) as pool:
            for k, r in pool.map(part, parts):
                print('--', k); print(r.stdout.rstrip())
                if r.returncode: print(r.stderr[-900:]); bad.append(k)
    else: (cases if what.startswith('cases') else engine)(image, check, int(what.split(':')[1]))
    print('FAILED: %s' % bad if bad else 'all ok'); return bool(bad)


if __name__ == '__main__': sys.exit(main(*sys.argv[1:]))
