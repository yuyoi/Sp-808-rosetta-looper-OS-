"""LOOP page keys of v2.12: PLAY / STOP, STATUS A-D = mute, PAD SAMPLING when stopped = play + record, EXIT = home.

usage: python -I tools/test_loop_keys.py work/build_v212/sp808_v10.bin out.png
Runs the looper session sim (test_v09.Sim, stock faked) and presses the real key-group hooks (g3 transport, g6 STATUS).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_timing as tl
import test_v09, ui_gfx
bm = test_v09.bm


def main(image_path, out):
    sim = test_v09.Sim(open(image_path, 'rb').read(), bm.build()[1])
    e, shots, bad = sim.e, [], []
    away = []
    for a_, n in ((bm.STOCK_G3, 3), (bm.STOCK_G6, 6)): sim.e.stubs[a_] = lambda e, n=n: (away.append((n, e.rw(bm.KEY_EVENT))), e.s16(0, 0))
    def check(ok, what):
        print('%s %s' % ('ok  ' if ok else 'FAIL', what))
        if not ok: bad.append(what)
    def press(code):
        grp = {3: 'g3', 6: 'g6'}[code >> 4]
        for c in (code, code | 0x4000): e.ww(bm.KEY_EVENT, c); r = sim.call(grp); sim.commit()
        return r
    def exit_(): e.ww(bm.KEY_EVENT, bm.K_EXIT); sim.call(sim.handlers[sim.screen], 9); sim.commit()
    def ons(t0, pad): return [t for t, w, p in sim.log if w == 'on' and p == pad and t >= t0]
    def stops(t0, pad): return [t for t, w, p in sim.log if w == 'stop' and p == pad and t >= t0]
    phase = lambda t, z: ((t - z) % (e.rl(bm.LLEN) / test_v09.UNITS_PER_MS))
    near = lambda p, want, L: min((p - want) % L, (want - p) % L) < 25
    e.wb(bm.PAGE, bm.P_LOOP); sim.call('menu', 5)
    t = sim.t; press(bm.K_PLAY); press(bm.K_STATUS); press(bm.K_STOP)
    check(sim.state() == 'EMPTY' and not ons(t, 0) and e.rb(bm.LMUTE) == 0, 'empty looper: PLAY, STOP and STATUS A do nothing')
    sim.tap(); sim.run(2000); sim.tap(); sim.run(300); L = e.rw(bm.LLEN_MS)
    sim.run(500); sim.tap(); sim.run(L + 600)
    check(sim.state() == 'PLAY' and e.rb(bm.NLAYER) == 2, '2 loops recorded, %d ms long' % L)
    sim.run(L + 100); z = ons(0, 0)[-1]; ph2 = e.rl(bm.LAYPH + 4) / test_v09.UNITS_PER_MS     # (v2.28: it comes in in its middle)

    lvl = {0: 0x80, 1: 0x80}                               # a stand-in for Roland's voices: pad p plays on voice p
    pushed = []
    for v in range(4): e.wb(bm.V_OF_PAD + v, v); e.wb(bm.V_OWNER + v, 0x10 + v); e.wb(bm.V_MULT + v, 0x80); e.wl(bm.V_CB + 4 * v, bm.V_CB_NONE)
    e.stubs[bm.STRIP_PUSH] = lambda e: pushed.append((e.g16(0) >> 8, e.rb(bm.V_MULT + (e.g16(0) >> 8))))
    t = sim.t; r = press(bm.K_STATUS + 1); mid = e.rb(bm.V_MULT + 1); sim.run(L * 2)
    check(r == 1 and mid == 0 and set(pushed) == {(1, 0)} and not stops(t, 1) and not ons(t, 1) and e.rb(bm.LMUTE) == 2, 'STATUS B mutes loop 2 at once, its voice runs on')
    check(L * 2 / 250 < len(pushed) < L * 2 / 190 + 2 and e.rb(bm.LMSLIP) == 0, 'the mute is sent again about five times a second (%d times in %d ms)' % (len(pushed), L * 2))
    sim.call('lp_draw'); shots.append(('loop 2 muted', sim.shot()))
    e.stubs.pop(bm.V_CALC, None); e.native.append((bm.V_CALC, 0x14F5A0)); e.wb(0x43B6C1, 100)      # Roland's own level x multiplier
    pushed.clear(); e.wb(bm.V_EFF + 1, 0x64); sim.run(230)                          # Roland's level came back, the multiplier still says silent
    check((1, 0) in pushed and e.rb(bm.V_EFF + 1) == 0 and e.rb(bm.LMSLIP) == 1, 'a muted voice that got its level back is silent again within 0.2 s, SLIP counts 1')
    e.ww(bm.MIX_LEVEL + bm.MIX_STEP, 100); pushed.clear(); [pushed or sim.run(10) for _ in range(23)]; check((1, 0) in pushed and e.rb(bm.LMSLIP) == 2, 'the same when only the mixer has a level'); e.ww(bm.MIX_LEVEL + bm.MIX_STEP, 0)
    e.wb(bm.V_MULT + 1, 0x80); sim.run(12); check(e.rb(bm.V_MULT + 1) == 0 and e.rb(bm.LMSLIP) == 2, 'a voice that started again is muted in the next pass (no slip)')
    e.wb(bm.LDEBUG, 3); sim.call('lp_draw'); shots.append(('ENTER > voices, loop 2 muted', sim.shot())); e.wb(bm.LDEBUG, 0)
    pushed.clear(); press(bm.K_STATUS + 1); check(pushed == [(1, 0x80)] and not ons(t, 1), 'STATUS B again: back at full level, no restart')
    e.wb(bm.ADC_TAB, 5); pushed.clear(); sim.run(100); check(not pushed, 'a fader that jitters does nothing')
    e.wb(bm.ADC_TAB, 128); sim.run(100); check(pushed == [(0, 65)], 'fader A at half: loop 1 at half %s' % pushed)
    e.wb(bm.ADC_TAB, 255); sim.run(50); full = e.rb(bm.V_MULT); e.wb(bm.ADC_TAB, 0); sim.run(50); check(full == 0x80 and e.rb(bm.V_MULT) == 0, 'fader A up = full, down = silent')
    e.wl(bm.V_CB, 0x14F436); e.wb(bm.ADC_TAB, 200); sim.run(50); check(e.rb(bm.V_MULT) == 0, 'a voice that Roland is fading out is left alone')
    e.wl(bm.V_CB, bm.V_CB_NONE); e.wb(bm.V_OWNER, 0x15); sim.run(50); check(e.rb(bm.V_MULT) == 0, 'a voice that now plays another pad is left alone')
    e.wb(bm.V_OWNER, 0x10); e.wb(bm.ADC_TAB, 255); sim.run(50); check(e.rb(bm.V_MULT) == 0x80, 'and comes back when it is ours')
    u0, c0 = e.rl(bm.LPHASE), e.rl(bm.LCLK_LAST)            # the clock's own time stamp: position is right for that moment
    sim.t += 65317; e.wl(bm.TICK_MS, bm.ticks(sim.t)); sim.run(20); c1, U = e.rl(bm.LCLK_LAST), e.rl(bm.LLEN)
    d = (e.rl(bm.LPHASE) - u0 - (c1 - c0) * test_v09.UNITS_PER_MS) % U; d = min(d, U - d) / test_v09.UNITS_PER_MS
    check(d < 2 and int(sim.t) - c1 < 60, '65 s on a stock screen: the position is right again (%.1f ms off)' % d)
    t = sim.t; press(bm.K_STATUS + 2); check(not stops(t, 2) and e.rb(bm.LMUTE) == 0, 'STATUS C without a loop 3: nothing')

    t = sim.t; press(bm.K_STOP); sim.run(L)
    check(sim.state() == 'STOP' and not ons(t, 0) and not ons(t, 1), 'STOP stops all, the loops stay stored')
    press(bm.K_STATUS); t = sim.t; press(bm.K_PLAY); sim.run(L + 50)
    check(sim.state() == 'PLAY' and len(ons(t, 0)) == 1 and len(ons(t, 1)) == 1 and e.rb(bm.V_MULT) == 0, 'loop 1 muted while stopped, PLAY: it runs along silent')
    tj, _, s0, _, _, _, fl = [j for j in sim.joins if j[1] == 1 and j[0] >= t][-1]; keep = bytes(sim.pads[1]); sim.pads[1][:4] = s0.to_bytes(4, 'big'); into = sim.units(1)[0]; sim.pads[1][:] = keep      # v2.41: it joins in its middle
    into = (into - sim.units(1)[0]) / test_v09.UNITS_PER_MS; check(fl & 3 == 2 and tj - t < 500 and near(tj - ons(t, 0)[0] - into, ph2, L), 'loop 2 is in %.0f ms after PLAY, %.0f ms into its take, and keeps its place' % (tj - t, into))
    e.wb(bm.CH_PLAY, 0x0F); press(bm.K_STATUS); sim.run(L + 50); e.wb(bm.CH_PLAY, 0); t = sim.t; press(bm.K_PLAY); sim.run(30)      # (its voice is past its first blocks: the pad is cued from the real start again)
    check(len(ons(t, 0)) == 1 and ons(t, 0)[0] - t < 30, 'PLAY while playing: everything from the top')

    sim.run(500); exit_(); check(e.rb(bm.PAGE) == bm.P_HOME and sim.state() == 'PLAY' and e.rb(bm.LRUN), 'EXIT = home, the loops keep playing')
    t = sim.t; away.clear(); press(bm.K_STATUS); press(bm.K_PLAY); check([a for a in away if a[1] < 0x4000] == [(6, 0x60), (3, 0x31)] and e.rb(bm.LMUTE) == 0, 'on other pages STATUS and PLAY are stock')
    away.clear(); press(bm.K_STOP); check(sim.state() == 'STOP' and (3, 0x32) in away, 'STOP on another page: loops off, and stock gets the key too')

    e.wb(bm.PAGE, bm.P_LOOP); sim.call('menu', 5); sim.run(200); t = sim.t; sim.tap(); sim.run(60)
    check(sim.state() == 'DUB' and sim.screen == bm.SCR_RECORD and len(ons(t, 0)) == 1, 'PAD SAMPLING when stopped: loops start and loop 3 records')
    press(bm.K_PLAY); check(sim.state() == 'DUB', 'PLAY during a take: ignored')
    z = ons(t, 0)[0]; sim.run(L + 600)
    check(sim.state() == 'PLAY' and e.rb(bm.NLAYER) == 3 and e.rl(bm.LAYPH + 8) / test_v09.UNITS_PER_MS < 60, 'it ends by itself, loop 3 sits %.0f ms after the top' % (e.rl(bm.LAYPH + 8) / test_v09.UNITS_PER_MS))
    sim.tap(); sim.run(400); n = e.rb(bm.NLAYER); press(bm.K_STOP); sim.run(100)
    check(sim.state() == 'STOP' and e.rb(bm.NLAYER) == n == 3 and sim.screen == bm.SCREEN and e.rb(bm.LOOPTAKE) == 0, 'STOP during a take: take dropped, 3 loops kept, all quiet')
    press(bm.K_STATUS + 2); e.ww(bm.KEY_EVENT, bm.K_LEFT); sim.call('menu', 9)
    check(e.rb(bm.NLAYER) == 2 and e.rb(bm.LMUTE) == 0, 'undo of a muted loop clears its mute')
    sim.call('lp_draw'); shots.append(('stopped, 2 loops', sim.shot()))
    print(ui_gfx.render(shots, out))
    if bad: sys.exit(1)


if __name__ == '__main__':
    main(*sys.argv[1:3])
