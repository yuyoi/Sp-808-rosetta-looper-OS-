"""LOOP page, v2.39: UP = TOP on: a tap for loops 2-4 (or a mix) waits for the start of loop 1, and the take is cut to start exactly there.
usage: python -I tools/test_loop_top.py work/build_v239/sp808_v10.bin [cases:N | engine:N]      (models: see test_loop_mix.py)"""
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_mix as X
bm = X.bm; CASE_N = 6
ENGINE = [(2100, 1.5, 2, 0), (3300, .8, 12, 1), (1300, .8, 12, 0), (1300, 1.5, 2, 1)]                        # first loop ms, card KB per ms, seek ms, mono; the last two: 4 loops, STOP, PLAY


def cases(image, check, k):
    L_ = bm.build()[1]
    def new(top=1, first=2600):
        s = X.Mix(image, L_)
        if first: s.first(first)
        if top: s.press(bm.K_UP); check(s.b(bm.LTOP) == 1, 'UP: TOP is on')
        return s
    ph = lambda s: (s.e.rl(bm.LPHASE) + (s.t - s.e.rl(bm.LCLK_LAST)) * X.test_v09.UNITS_PER_MS) % s.e.rl(bm.LLEN) / X.test_v09.UNITS_PER_MS
    ms = lambda s: s.e.rl(bm.LLEN) / X.test_v09.UNITS_PER_MS
    ok4 = lambda s: s.on() == set(s.loops()) and all(abs(s.off_ms(p)) < 3 for p in s.loops())
    def to(s, at):                                                     # run until that part of the round
        while not 0 <= ph(s) - at * ms(s) < 60: s.run(10)
    def wait_take(s):
        t = s.t
        while s.b(bm.LSTATE) != bm.LS_DUB and s.t < t + 9000: s.run(2)
        return ph(s)
    def done(s):
        while s.b(bm.LSTATE) != bm.LS_PLAY: s.run(5)
    if k == 0:
        s = new(); to(s, .4); s.tap(); check(s.b(bm.LSTATE) == bm.LS_PLAY and s.b(bm.LTOPW) == 1 and len(s.used()) == 1, 'tap: nothing is recorded yet')
        s.run(.3 * ms(s)); check(s.b(bm.LSTATE) == bm.LS_PLAY, 'still waiting'); p = wait_take(s); check(ms(s) - 151 <= p < ms(s), 'the take starts %.0f ms before the top' % (ms(s) - p)); t = s.t; done(s)
        q = s.loops()[1]; a, z, l = s.units(q); L = s.e.rl(bm.LLEN); check(s.e.rl(bm.LAYPH + 4) == 0 and z - a == L and a == s.e.rl(bm.LMIXX) and 0 < a, 'the pad starts at the top: %d units cut, %d long' % (a, z - a))
        check(s.t - t < ms(s) + 700, 'over after %.0f ms' % (s.t - t)); s.run(1.5 * ms(s)); check(ok4(s), 'it sounds in its place'); check(s.b(bm.LTOPW) == 0, 'nothing waits any more')
        for _ in range(2): to(s, .6); s.tap(); wait_take(s); done(s)
        s.run(2 * ms(s)); check(len(s.loops()) == 4 and ok4(s) and all(s.e.rl(bm.LAYPH + 4 * i) == 0 for i in range(4)), '4 loops, all from the top'); old = s.loops()
        to(s, .3); s.tap(); check(s.b(bm.LTOPW) == 1 and not s.b(bm.LMIXT) & 1, 'the mix waits, too'); p = wait_take(s); check(s.b(bm.LMIXT) & 1 and s.on() == set(old), 'mix take %.0f ms before the top' % (ms(s) - p)); done(s); m = s.loops()[0]; a, z, l = s.units(m)
        check(len(s.loops()) == 1 and s.e.rl(bm.LROT) == 0 and z - a == L and s.pads[m][14] & 0xF == 5, 'its pad: from the top, loop S-E'); s.run(1.5 * ms(s)); check(s.on() == {m} and ok4(s) and not s.stolen, 'the mix in its place'); s.press(bm.K_LEFT); s.run(3 * ms(s)); check(s.loops() == old and ok4(s), 'undo')
    if k == 1:                                                         # ways out
        for name, act in (('a second tap', lambda s: s.tap()), ('UP', lambda s: s.press(bm.K_UP)), ('STOP', lambda s: s.tkey(bm.K_STOP)), ('home', lambda s: s.e.wb(bm.PAGE, bm.P_HOME)), ('LEFT', lambda s: s.press(bm.K_LEFT))):
            s = new(first=1500); to(s, .3); s.tap(); s.run(50); act(s); s.run(2 * ms(s) + 400); check(s.b(bm.LTOPW) == 0 and s.b(bm.LSTATE) != bm.LS_DUB and len(s.used()) == 1, '%s while it waits: no take' % name)
    if k == 2:
        s = new(); s.tkey(bm.K_STOP); s.run(300); s.tap(); check(s.b(bm.LSTATE) == bm.LS_PLAY and s.b(bm.LTOPW) == 1, 'tap while stopped: the loop starts, the take waits'); t = s.t; p = wait_take(s); check(ms(s) - 250 < s.t - t < ms(s), 'one round later (%.0f ms)' % (s.t - t)); done(s); s.run(1.5 * ms(s)); check(ok4(s) and s.e.rl(bm.LAYPH + 4) == 0, 'in place')
        s = new(first=0); s.tap(); s.run(20); check(s.b(bm.LSTATE) == bm.LS_REC1, 'loop 1 itself starts at once'); s.run(2000); s.tap(); s.run(2500); check(s.b(bm.NLAYER) == 1 and ok4(s), 'and is an ordinary one')
    if k == 3:                                                         # the start takes too long
        for slow in (90, 260):
            s = new(); e = s.e; real = e.stubs[bm.STOCK_SCR22]
            def scr22(ev):
                if ev.g16(0) == 0: s.t += slow; ev.wl(bm.TICK_MS, bm.ticks(s.t))
                real(ev)
            e.stubs[bm.STOCK_SCR22] = scr22; to(s, .5); s.tap(); wait_take(s); x = s.e.rl(bm.LMIXX); done(s); lay = s.e.rl(bm.LAYPH + 4); s.run(2 * ms(s))
            check(ok4(s) and (x > bm.BL_X and lay == 0 if slow < 150 else x == bm.BL_X and lay > 0), 'recorder %d ms late: %s, in its place' % (slow, 'cut to the top' if x > bm.BL_X else 'an ordinary take from %.0f ms on' % (lay / X.test_v09.UNITS_PER_MS)))
    if k == 4:
        s = new(top=0); to(s, .4); s.tap(); check(s.b(bm.LSTATE) == bm.LS_DUB and s.b(bm.LTOPW) == 0, 'TOP off: at once, as before'); done(s); check(s.e.rl(bm.LAYPH + 4) > 0 and s.units(s.loops()[1])[0] == bm.BL_X, 'nothing is cut but the %d units for the blend' % bm.BL_X)
        s = new(first=400); s.tap(); wait_take(s); done(s); s.run(1500); check(s.b(bm.NLAYER) == 2 and ok4(s) and s.e.rl(bm.LAYPH + 4) == 0, 'a loop of 0.4 s')
    if k == 5:                                                         # v2.41: PLAY, every loop sounds from the start (a real unit played one more per round)
        def play(s): s.tkey(bm.K_STOP); s.run(400); s.air = {}; t = s.t; s.tkey(bm.K_PLAY); s.run(1500); return [s.air.get(p, [[1e9]])[0][0] - t for p in s.loops()]
        s = new(first=1300)
        for _ in range(3): s.tap(); wait_take(s); done(s)
        s.run(2 * ms(s)); a = play(s); check(max(a) < 60 and max(a) - min(a) < 3 and ok4(s) and not s.stolen, 'from the top: all 4 at once (%s ms)' % ', '.join('%.0f' % x for x in a))
        s.mute(1); a = play(s); check(max(a) < 60 and s.b(bm.LMUTE) == 2 and s.b(bm.V_MULT + s.b(bm.V_OF_PAD + s.loops()[1])) == 0, 'a muted one starts with them and stays muted'); s.mute(1)
        s.tkey(bm.K_STOP); s.run(300); s.tap(); s.run(200); check(s.on() == set(s.loops()) and s.b(bm.LTOPW) == 1, 'a tap while stopped: all 4 at once, the mix waits for the top'); wait_take(s); done(s); s.run(1500); check(len(s.loops()) == 1 and ok4(s), 'the mix'); s.press(bm.K_LEFT); s.run(4000); check(len(s.loops()) == 4 and ok4(s) and not s.stolen, 'undo: 4 loops in place')
        s = new(top=0, first=2600)
        for w in (.3, .5, .2): s.dub(w)
        s.run(1.5 * ms(s)); a = play(s); check(max(a) < 1300 and ok4(s) and not s.stolen, 'started anywhere: they join within %.1f s, in place' % (max(a) / 1000))
    check(not s.e.odd, 'no odd accesses')


def engine(image, check, k):
    import loop_engine as E; first, kb, seek, mono = ENGINE[k]; s = E.X(image, bm.build()[1], float(kb), float(seek), bool(mono), 2.0, True); e = s.e; b = e.rb
    e.wb(bm.SONG_44K, 1); e.ww(bm.VARI_PM, 1000); e.wb(bm.PAGE, bm.P_LOOP); s.call('menu', 5); s.tap(); s.run(first); s.tap(); s.run(1300); rate = s.units_per_ms(); L = e.rl(bm.LLEN); ms = L / rate; size = 12 if mono else 24; per = 0x8000 // size
    e.ww(bm.KEY_EVENT, bm.K_UP); s.call('menu', 9); s.commit(); s.run(.2 * ms); s.tap()
    if k > 1: return four(s, check, L, per, size)
    while b(bm.LSTATE) != bm.LS_DUB: s.run(5)
    while b(bm.LSTATE) != bm.LS_PLAY: s.run(5)
    s.run(2.3 * ms); p = b(bm.LAYPAD + 1); a, z, _ = s.units(p); h = s.heard[p]; pos = [None if x is None else (x >> 16 & 0xFF) * per + (x & 0xFFFF) // size for _, x in h]; r = s.rect[2]
    check(z - a == L and a > 0 and e.rl(bm.LAYPH + 4) == 0, 'the pad starts at the top, %.0f ms into the take' % (a / rate)); jumps = [(x, y) for x, y in zip(pos, pos[1:]) if x is None or y is None or (y - x) % L != 1]; check(len(h) > L and not jumps, 'no wrong sound %s' % jumps[:3])
    late = [abs((t - r[n] + ms / 2) % ms - ms / 2) for (t, _), n in list(zip(h, pos))[::53] if n < len(r)]; check(max(late) < 3, 'played where it was recorded: %.1f ms' % max(late))
    q = b(bm.LAYPAD); one = [t for (t, x) in s.heard[q] if (x >> 16 & 0xFF) * per + (x & 0xFFFF) // size == s.units(q)[1] - L]; top = [t for t, n in zip((t for t, _ in h), pos) if n == a]; d = [min(abs(t - u) for u in one) for t in top]
    check(top and max(d) < 3, 'its start and the start of loop 1 sound together: %s ms' % ', '.join('%.1f' % x for x in d)); check(not s.under and not s.lostb and not s.bad and not e.odd, 'no late reads, nothing lost, no odd accesses')


def four(s, check, L, per, size):                                      # 4 loops from the top, STOP, PLAY: Roland's voices start at once and the card keeps up
    e = s.e; b = e.rb
    def key(k):
        for c in (k, k | 0x4000): e.ww(bm.KEY_EVENT, c); s.call('g3'); s.commit()
    for i in range(3):
        if i: s.run(100); s.tap()
        while b(bm.LSTATE) != bm.LS_DUB: s.run(5)
        while b(bm.LSTATE) != bm.LS_PLAY: s.run(5)
    s.run(300); key(bm.K_STOP); s.run(300); n = {p: len(s.heard[p]) for p in range(16)}; t = s.t; key(bm.K_PLAY); s.run(2.4 * L / s.units_per_ms()); st = []
    for i in range(4):
        p = b(bm.LAYPAD + i); h = s.heard[p][n[p]:]; pos = [None if x is None else (x >> 16 & 0xFF) * per + (x & 0xFFFF) // size for _, x in h]; a, z, _ = s.units(p)
        bad = [(x, y) for x, y in zip(pos, pos[1:]) if x is None or y is None or (y - x) % L != 1]; check(len(h) > 2 * L and pos[0] is not None and abs(pos[0] - a) < 3 and not bad, 'loop %d: from its first sound on, nothing wrong or missing %s' % (i + 1, bad[:3])); st.append(h[0][0] - t if h else 1e9)
    check(max(st) - min(st) < 3 and max(st) < 450, 'all 4 start together: %s ms after PLAY' % ', '.join('%.1f' % x for x in st)); check(not s.under and not s.lostb and not s.bad and not e.odd and (e.boot is None or (b(bm.BLDONE), b(bm.BLNOT)) == (4, 0)), 'no late reads, nothing lost, no odd accesses, 4 blends')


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
