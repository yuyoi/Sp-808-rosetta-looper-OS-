"""LOOP page, overdub decay (v2.26): the VALUE dial sets 0-90 %, every overdub turns the loops under it down by that much, undo brings them back.
usage: python -I tools/test_loop_decay.py work/build_v226/sp808_v10.bin out.png"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_timing                                                # (sets test_v09 up for this build)
import test_v09, ui_gfx
bm = test_v09.bm


def main(image_path, out):
    sim = test_v09.Sim(open(image_path, 'rb').read(), bm.build()[1]); e, shots, bad = sim.e, [], []
    e.stubs[bm.STRIP_PUSH] = lambda e: None
    def check(ok, what):
        print('%s %s' % ('ok  ' if ok else 'FAIL', what))
        if not ok: bad.append(what)
    def voices():                                                      # a stand-in for Roland's voices: pad p plays on voice p
        for v in range(4): e.wb(bm.V_OF_PAD + v, v); e.wb(bm.V_OWNER + v, 0x10 + v); e.wl(bm.V_CB + 4 * v, bm.V_CB_NONE)
    def dial(n):
        for _ in range(abs(n)):
            e.ww(bm.ENC_DELTA, 1 if n > 0 else 0xFFFF); sim.call('menu', 6); e.ww(bm.ENC_DELTA, 0); sim.commit()
    def undo(): e.ww(bm.KEY_EVENT, bm.K_LEFT); sim.call('menu', 9); sim.commit(); sim.run(60)
    def lv(): voices(); sim.run(60); return [e.rb(bm.V_MULT + i) for i in range(e.rb(bm.NLAYER))]
    def dub(): sim.tap(); sim.run(L + 600)
    def pic(t): sim.call('lp_draw'); shots.append((t, sim.shot()))
    e.wb(bm.PAGE, bm.P_LOOP); sim.call('menu', 5); check(e.rb(bm.LDEC) == 0, 'off at power-on'); pic('empty')
    dial(-1); check(e.rb(bm.LDEC) == 0, 'the dial stops at 0'); dial(12); check(e.rb(bm.LDEC) == 9, 'and at 90 %'); pic('90 %'); dial(-9); check(e.rb(bm.LDEC) == 0 and e.rb(bm.NLAYER) == 0, 'back to 0')
    sim.tap(); sim.run(2000); sim.tap(); sim.run(300); L = e.rw(bm.LLEN_MS); sim.run(500); dub()
    check(lv() == [0x80, 0x80], '0 %%: an overdub changes nothing %s' % lv())
    dial(1); check(e.rb(bm.LDEC) == 1 and e.rb(bm.NLAYER) == 2 and lv() == [0x80, 0x80], '10 %%: nothing yet, no loop undone %s' % lv()); sim.run(3 * L); check(lv() == [0x80, 0x80], 'playing without recording: no fading')
    dub(); check(lv() == [115, 115, 128], 'overdub 3: the first two at 0.9 %s' % lv())
    dial(1); dub(); check(lv() == [92, 92, 102, 128], '20 %%, overdub 4: 0.72, 0.72, 0.8 %s' % lv()); pic('4 loops, 20 %')
    e.wb(bm.ADC_TAB, 128); sim.run(60); check(lv() == [47, 92, 102, 128], 'fader A at half works on top of it %s' % lv()); e.wb(bm.ADC_TAB, 255)
    e.wb(bm.LMUTE, 2); check(lv()[1] == 0, 'mute still mutes'); e.wb(bm.LMUTE, 0)
    undo(); check(lv() == [115, 115, 128], 'undo: back to what it was %s' % lv()); undo(); check(lv() == [128, 128], 'undo: full level again %s' % lv())
    dub(); check(lv() == [102, 102, 128], 'another one at 20 %% %s' % lv())
    for _ in range(3): undo()
    check(e.rb(bm.NLAYER) == 0 and sim.state() == 'EMPTY', 'all undone'); sim.tap(); sim.run(1500); sim.tap(); sim.run(900); check(lv() == [128], 'a new first loop starts at full level %s' % lv()); check(e.rb(bm.LDEC) == 2, 'the setting stays')
    check(not e.odd, 'no odd accesses'); print(ui_gfx.render(shots, out))
    if bad: sys.exit(1)


if __name__ == '__main__': main(*sys.argv[1:3])
