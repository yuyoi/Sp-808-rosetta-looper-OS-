"""LOOP page, v2.27: LEFT = undo, RIGHT = redo, and undo / clear never touch a pad that holds something else by now (another bank or song).
usage: python -I tools/test_loop_redo.py work/build_v227/sp808_v10.bin out.png"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_timing                                                # (sets test_v09 up for this build)
import test_v09, ui_gfx
bm = test_v09.bm


def main(image_path, out):
    image = open(image_path, 'rb').read(); L_ = bm.build()[1]; shots, bad = [], []; sim = e = None
    def check(ok, what):
        print('%s %s' % ('ok  ' if ok else 'FAIL', what))
        if not ok: bad.append(what)
    def new(n):                                                        # n loops recorded, playing
        nonlocal sim, e
        sim = test_v09.Sim(image, L_); e = sim.e; e.stubs[bm.STRIP_PUSH] = lambda e: None
        s23 = sim.stock23
        def stock23(ev):                                               # as Roland: the recorded start / end stay in the entry (+16, +20)
            w = ev.g16(0) == 2; s23(ev)
            if w: p = sim.pads[ev.rb(bm.SMP_PAD)]; p[16:24] = p[0:8]
        e.stubs[bm.STOCK_SCR23] = stock23
        e.wb(bm.PAGE, bm.P_LOOP); sim.call('menu', 5); sim.tap(); sim.run(1500); sim.tap(); sim.run(400)
        for _ in range(n - 1): sim.tap(); sim.run(2 * e.rw(bm.LLEN_MS) + 300)      # (a new loop comes in one round later)
        assert e.rb(bm.NLAYER) == n
    def key(k): e.ww(bm.KEY_EVENT, k); sim.call('menu', 9); sim.commit()
    def tkey(k):
        for c in (k, k | 0x4000): e.ww(bm.KEY_EVENT, c); sim.call('g3'); sim.commit()
    undo, redo = (lambda: key(bm.K_LEFT)), (lambda: key(bm.K_RIGHT))
    used = lambda: [p for p in range(16) if sim.pads[p][:2] != b'\xff\xff']
    since = lambda t, w: [a for x, k, a in sim.log if k == w and x >= t]
    st = lambda: (e.rb(bm.NLAYER), e.rb(bm.LRED), sim.state())
    phase = lambda t: ((t - z) % (e.rl(bm.LLEN) / test_v09.UNITS_PER_MS))

    new(3); L = e.rw(bm.LLEN_MS); z = [t for t, w, p in sim.log if w == 'on' and p == 0][-1]; p2 = phase([t for t, w, p in sim.log if w == 'on' and p == 2][-1])
    t = sim.t; redo(); check(st() == (3, 0, 'PLAY') and not since(t, 'on'), 'RIGHT with nothing undone: nothing')
    undo(); check(st() == (2, 1, 'PLAY') and since(t, 'stop') == [2] and not since(t, 'free') and used() == [0, 1, 2], 'undo: loop 3 stops, its sample is still there'); sim.call('lp_draw'); shots.append(('undone', sim.shot()))
    sim.run(300); t = sim.t; redo(); sim.run(L + 100); on = [x for x, w, p in sim.log if w == 'on' and p == 2 and x >= t]
    check(st() == (3, 0, 'PLAY') and len(on) == 1 and min(abs(phase(on[0]) - p2), L - abs(phase(on[0]) - p2)) < 25, 'redo: loop 3 joins again at its own place (%.0f / %.0f ms)' % (phase(on[0]) if on else -1, p2))
    for i in range(3): undo()
    check(st() == (0, 3, 'EMPTY') and used() == [0, 1, 2], 'three times undo: empty, all three kept'); t = sim.t
    redo(); sim.run(100); check(st() == (1, 2, 'PLAY') and since(t, 'on') == [0], 'redo from empty: loop 1 plays'); redo(); redo(); redo(); sim.run(L + 100); check(st() == (3, 0, 'PLAY') and sorted(since(t, 'on')) == [0, 1, 2], 'and the other two')

    undo(); undo(); t = sim.t; sim.tap(); sim.run(L + 600); check(st() == (2, 0, 'PLAY') and sorted(since(t, 'free')) != [] and len(since(t, 'free')) == 2 and len(used()) == 2, 'a new overdub: the two undone ones are freed for good %s' % used())
    undo(); uw = int.from_bytes(sim.pads[used()[1]][12:14], 'big'); t = sim.t; sim.tap(); sim.run(300); key2 = e.rb(bm.LRED); sim.call('lp_cancel'); sim.commit(); sim.run(100); check(key2 == 1 and st() == (1, 1, 'PLAY') and uw not in since(t, 'free'), 'a cancelled overdub: only its own take is freed %s' % since(t, 'free')); redo(); check(st()[0] == 2, 'redo after it')
    undo(); t = sim.t; e.wb(bm.PAGE, bm.P_HOME); sim.run(60); check(st()[:2] == (1, 0) and len(since(t, 'free')) == 1 and len(used()) == 1, 'leaving the LOOP page: the undone one is freed')
    new(2); undo(); t = sim.t; sim.call('menu', 1); check(st()[1] == 0 and len(since(t, 'free')) == 1, 'so does a stock screen')
    new(2); tkey(bm.K_STOP); undo(); redo(); check(st() == (2, 0, 'STOP'), 'stopped: undo and redo stay stopped'); t = sim.t; undo(); key(bm.K_DOWN); check(st() == (0, 0, 'EMPTY') and len(since(t, 'free')) == 2 and not used(), 'DOWN = clear: everything freed, the undone one too')

    new(2); undo(); mine = dict(sim.pads)
    for p in range(16): sim.pads[p] = bytearray(mine[p]) if p in (0, 1) else bytearray(b'\x01' * 32)
    t = sim.t; sim.tap(); sim.run(200); check(sim.state() == 'DUB' and since(t, 'free') == [int.from_bytes(mine[1][12:14], 'big')], 'no free pad: the undone loop makes room for the new one')

    for what, chg in (('another bank', lambda: e.wb(bm.CUR_BANK, 5)), ('another song, other waves', lambda: [sim.pads[p].__setitem__(slice(12, 14), b'\x00\x77') for p in range(3)]),
                      ('another song, same wave numbers', lambda: [sim.pads[p].__setitem__(slice(20, 24), b'\x00\x99\x12\x34') for p in range(3)])):
        new(3); undo(); chg(); keep = {p: bytes(sim.pads[p]) for p in range(16)}; t = sim.t; hard = 'same' not in what
        if hard:
            tkey(bm.K_PLAY); m1 = e.rb(bm.LMSG); e.wb(bm.LMSG, 0); sim.tap(); m2 = e.rb(bm.LMSG); check(m1 == m2 == 6 and sim.state() == 'PLAY' and not since(t, 'on'), '%s: PLAY and overdub say so and do nothing' % what)
            if what == 'another bank': sim.call('lp_draw'); shots.append((what, sim.shot()))
        redo(); undo(); undo(); undo(); key(bm.K_DOWN); sim.run(50); check(st() == (0, 0, 'EMPTY') and not since(t, 'free') and {p: bytes(sim.pads[p]) for p in range(16)} == keep, '%s: undo, redo and clear leave all its pads alone' % what)
    new(2); tkey(bm.K_STOP); e.wb(bm.CUR_BANK, 5); tkey(bm.K_PLAY); check(sim.state() == 'STOP', 'stopped, another bank: PLAY waits'); e.wb(bm.CUR_BANK, 0); t = sim.t; tkey(bm.K_PLAY); sim.run(L + 100); check(sim.state() == 'PLAY' and sorted(since(t, 'on')) == [0, 1], 'back in the bank: PLAY works again')
    check(not e.odd, 'no odd accesses'); print(ui_gfx.render(shots, out))
    if bad: sys.exit(1)


if __name__ == '__main__': main(*sys.argv[1:3])
