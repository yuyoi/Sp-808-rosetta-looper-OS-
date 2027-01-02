"""v2.48: count-in and click for loop 1, the 5th slider says what it moves and ROUTING switches it, LAB > LED SHOW: all on.
usage: python -I tools/test_click.py work/build_v248/sp808_v10.bin      (models: see test_loop_mix.py)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_mix as X, test_loop_bars as B
bm = X.bm


def part(path, k):
    image = open(path, 'rb').read(); L_ = bm.build()[1]; bad = []
    def check(ok, w):
        print('%s %s' % ('ok  ' if ok else 'FAIL', w), flush=True)
        if not ok: bad.append(w)
    def new(click=0, bpm=120, bars=0):
        s = X.Mix(image, L_)
        for v, x in bm.INIT_LOOP: s.e.wb(v, x)
        s.clicks = []; s.levels = 0
        s.e.stubs[bm.CLK_HI] = lambda e: s.clicks.append((s.now(), 1)); s.e.stubs[bm.CLK_LO] = lambda e: s.clicks.append((s.now(), 0))
        def lev(e): s.levels += 1
        s.e.stubs[bm.CLK_LEVEL] = lev
        def swap(e): e.wb(bm.SLD_SONG, e.rb(bm.SLD_SONG) ^ 4)
        s.e.stubs[bm.SLD_SWAP] = swap
        s.e.wb(bm.LCLICK, click); s.e.wb(bm.LBPM, bpm); s.e.wb(bm.LSYNC, 1 if bars else 0); s.e.wb(bm.LBARS, bars or 4); s.now = lambda: s.t; return s
    st = lambda s: s.b(bm.LSTATE); ok1 = lambda s: s.on() == set(s.loops()) and all(abs(s.off_ms(p)) < 3 for p in s.loops())
    def upto(s, want, most=70000):
        t = s.t
        while st(s) != want and s.t < t + most: s.run(5)
        return s.t - t
    def even(c, ms): return all(abs(b[0] - a[0] - ms) <= 5.1 for a, b in zip(c, c[1:]))
    if k < 2: print('-- count-in')
    for bpm, bars in (((120, 2), (97, 1), (240, 2)), ((40, 1), (120, 0), (200, 0)))[k] if k < 2 else ():
        s = new(1, bpm, bars); s.run(50); s.tap(); beat = 60000 / bpm; check(st(s) == bm.LS_EMPTY and s.b(bm.CNTST) == 1 and s.levels == 1, '%d BPM, %s: tap, it counts' % (bpm, '%d bars' % bars if bars else 'by taps'))
        upto(s, bm.LS_REC1); rec = s.rec_start; one = s.e.rl(bm.CNT1); check([x for _, x in s.clicks] == [1, 0, 0, 0] and even(s.clicks, beat), '4 clicks, the first one higher (%s)' % [round(t) for t, _ in s.clicks])
        s.run(20); lead = s.e.rl(bm.LLEAD) / X.test_v09.UNITS_PER_MS; check(50 < lead <= bm.TOP_LEAD_MS + 1 and s.e.rl(bm.REC_T0) == one, 'the take runs %.0f ms before the "1"' % lead)
        if bars: upto(s, bm.LS_PLAY)
        else: s.run(3000 - 20 + lead); long = s.t - s.clicks[3][0] - beat; s.tap(); upto(s, bm.LS_PLAY)
        s.run(900); p = s.loops()[0]; a, z, _ = s.units(p); L = s.e.rl(bm.LLEN)
        off = rec + a / X.test_v09.UNITS_PER_MS - (s.clicks[3][0] + beat); check(abs(off) < 8, 'the loop starts on the "1" (%.1f ms off)' % off)
        want = B.exact(bpm, bars) if bars else None; check(z - a == L and (abs(L - want) <= 1 if bars else abs(L / X.test_v09.UNITS_PER_MS - long) < 25), 'its length: %d units (%.1f ms, %.1f wanted)' % (L, L / X.test_v09.UNITS_PER_MS, 0 if bars else long))
        check(ok1(s) and len(s.clicks) == 4, 'it goes on in time, no click after the count')
    if k == 2:
        print('-- clicks while it records')
        s = new(2, 150, 2); s.tap(); upto(s, bm.LS_PLAY); check(len(s.clicks) == 12 and [x for _, x in s.clicks] == [1, 0, 0, 0] * 3 and even(s.clicks, 400), '4 + 8 clicks, the "1" of every bar higher'); n = len(s.clicks); s.run(3000); check(len(s.clicks) == n and ok1(s), 'silent when it plays')
        s.dub(.3); check(len(s.clicks) == n and s.b(bm.NLAYER) == 2, 'loop 2: no count, no click')
        s = new(2, 120, 0); s.tap(); upto(s, bm.LS_REC1); s.run(2300); s.tap(); upto(s, bm.LS_PLAY); check(4 + 4 <= len(s.clicks) <= 4 + 6 and s.b(bm.NLAYER) == 1, 'by taps: clicks until the tap (%d)' % len(s.clicks))
    if k == 3:
        s = new(2, 240, 0); s.tap(); upto(s, bm.LS_REC1); upto(s, bm.LS_PLAY, 75000); check(len(s.clicks) in range(240, 246) and s.b(bm.NLAYER) == 1, 'the longest take, 240 BPM (%d clicks)' % len(s.clicks))
    if k == 2:
        s = new(1, 120, 4); s.tap(); upto(s, bm.LS_REC1); s.run(150 + 2000 + 300); s.tap(); upto(s, bm.LS_PLAY); s.run(600); check(abs(s.e.rl(bm.LLEN) - B.exact(120, 1)) <= 1 and ok1(s), 'by bars: a tap after 1.1 bars = 1 bar, counted from the "1"')
    if k == 4:
        print('-- taking it back')
        for w, f in (('a second tap', lambda s: s.tap()), ('STOP', lambda s: s.tkey(bm.K_STOP)), ('EXIT', lambda s: s.press(bm.K_EXIT)), ('ENTER', lambda s: s.press(bm.K_ENTER))):
            s = new(1, 120, 2); s.tap(); s.run(700); n = len(s.clicks); f(s); s.run(3000); check(n == 2 and len(s.clicks) == n and not s.b(bm.CNTST) and st(s) == bm.LS_EMPTY and not s.used(), w + ': no count, no take')
        s.press(bm.K_EXIT); s.tap(); upto(s, bm.LS_PLAY); s.run(500); check(s.b(bm.NLAYER) == 1 and ok1(s), 'and the next tap counts and records again')
        s = new(1, 120, 2); s.e.wb(bm.TRIG_MODE, 1); s.tap(); upto(s, bm.LS_REC1); m = s.e.rb(bm.TRIG_MODE); upto(s, bm.LS_PLAY); check(m == 0 and s.e.rb(bm.TRIG_MODE) == 1, 'a wait for the signal is off for a counted take, and back after it')
        s = new(1, 120, 2); s.tap(); upto(s, bm.LS_REC1); s.run(300); s.e.ww(bm.KEY_EVENT, bm.K_EXIT); s.call('w22', 9); s.commit(); s.run(300); s.e.wb(bm.LCLICK, 0); s.e.wb(bm.LSYNC, 0); s.first(1500); s.run(2500); check(s.e.rl(bm.LLEAD) == 0 and s.b(bm.NLAYER) == 1 and ok1(s), 'EXIT in the take, CLICK off: an ordinary loop, nothing cut')
        check(not s.e.odd, 'no odd accesses')
    if k == 5:
        print('-- the 5th slider')
        s = new(); e = s.e; e.wb(bm.PAGE, bm.P_HOME); s.run(30); adc = lambda v: e.wb(bm.ADC_TAB + 4, 2 * v); adc(40); e.wb(bm.SLDV, 0xFF); s.run(30); check(s.b(bm.MSG) == 0, 'nothing to say at the start')
        adc(41); s.run(50); check(s.b(bm.MSG) == 0, 'a shaky value is no move'); adc(50); s.run(30); check(s.b(bm.MSG) == bm.MSG_SLD, 'moved: SLIDER = MIC/LINE'); s.run(1000); adc(60); s.run(1000); check(s.b(bm.MSG) == bm.MSG_SLD, 'it stays while you move it'); s.run(900); check(s.b(bm.MSG) == 0, 'and goes')
        e.wb(bm.SLD_SONG, 4); adc(20); s.run(30); check(s.b(bm.MSG) == bm.MSG_SLD + 1 and s.b(bm.SLDSEL) == 1, 'with the pads on it: SLIDER = PADS'); s.run(1700); e.wb(bm.MSG, 4); adc(90); s.run(30); check(s.b(bm.MSG) == 4, 'another message goes first'); e.wb(bm.MSG, 0)
        e.wb(bm.PAGE, bm.P_ROUTE); e.wb(bm.RTAB, 0); e.wb(bm.RCUR, 4); e.wb(bm.KDMENU, 0); s.run(20); s.press(bm.K_LEFT); s.run(20); check(e.rb(bm.SLD_SONG) == 0 and s.b(bm.SLDSEL) == 0, 'ROUTING: MIC/LINE'); s.press(bm.K_RIGHT); s.run(20); check(e.rb(bm.SLD_SONG) == 4 and s.b(bm.SLDSEL) == 1, 'ROUTING: PADS'); s.press(bm.K_RIGHT); s.run(20); check(e.rb(bm.SLD_SONG) == 4, 'the end of the list: no switch')
        check(not e.odd, 'no odd accesses')
    if k == 6:
        print('-- every light on')
        s = new(); e = s.e; lit = set()
        def led(on):
            def f(e): c = e.g16(0) & 0xFF; m = int.from_bytes(image[bm.LED_MASKS - 0x100000 + 2 * (c & 15):][:2], 'big'); a = bm.LED_ROWS + 2 * (c >> 4); e.ww(a, e.rw(a) | m if on else e.rw(a) & ~m)
            return f
        e.stubs[bm.LED_ON], e.stubs[bm.LED_OFF] = led(1), led(0); rows = lambda: bytes(e.rb(bm.LED_ROWS + i) for i in range(32)); on = lambda c: e.rw(bm.LED_ROWS + 2 * (c >> 4)) & int.from_bytes(image[bm.LED_MASKS - 0x100000 + 2 * (c & 15):][:2], 'big')
        for c in bm.LED_CODES[::3]: e.s16(0, c); led(1)(e)
        was = rows(); e.wb(bm.PAGE, bm.P_LAB); e.wb(bm.LTAB, 2); e.wb(bm.KDMENU, 0); e.wb(bm.LEDIX, 1); e.wb(bm.LEDAUTO, 0); e.wb(bm.LEDON, 0); s.call('menu', 5); s.run(50); check(rows() != was, 'LED SHOW: one light')
        s.press(bm.K_UP); s.run(500); check(s.b(bm.LEDAUTO) == 1 and s.b(bm.LEDIX) > 2, 'UP: it runs'); s.press(bm.K_UP); s.run(300); check(s.b(bm.LEDAUTO) == 2 and all(on(c) for c in bm.LED_CODES), 'UP again: all %d on' % len(bm.LED_CODES))
        s.press(bm.K_DOWN); s.run(50); check(s.b(bm.LEDAUTO) == 0 and s.b(bm.LEDALL) == 0 and not all(on(c) for c in bm.LED_CODES), 'DOWN: back to one'); s.press(bm.K_UP); s.press(bm.K_UP); s.run(50); s.press(bm.K_RIGHT); s.run(50); check(s.b(bm.LEDAUTO) == 0 and not s.b(bm.LEDALL), 'RIGHT: one light, the next')
        s.press(bm.K_UP); s.press(bm.K_UP); s.run(50); e.wb(bm.PAGE, bm.P_HOME); s.run(50); check(rows() == was, 'another page: every light as it was'); check(not e.odd, 'no odd accesses')
    print('failed: %s' % bad if bad else 'part ok'); return bool(bad)



def main(path):
    import subprocess; from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as pool: rs = list(pool.map(lambda k: subprocess.run([sys.executable, '-I', os.path.abspath(__file__), path, 'part:%d' % k], capture_output=True, text=True), (3, 0, 1, 2, 4, 5, 6)))
    for r in rs: print(r.stdout.rstrip() + (r.stderr[-900:] if r.returncode else ''))
    bad = any(r.returncode for r in rs); print('FAILED' if bad else 'ALL OK'); return bad


if __name__ == '__main__': sys.exit(part(sys.argv[1], int(sys.argv[2][5:])) if sys.argv[2:] and sys.argv[2].startswith('part:') else main(sys.argv[1]))
