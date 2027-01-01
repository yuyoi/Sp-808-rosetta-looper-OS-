"""v2.47: MFX off and leaving the tuner bring back what Roland had on, the effect patch or FILTER & ISOLATOR (up to v2.46 always the second);
ROUTING's FX RETURN moves the return of Roland's SEND/RETURN effect (mixer group 6, index 8), ESP RETURN the spare input (group 5, index 0).
usage: python -I tools/test_fxback.py work/build_v247/sp808_v10.bin"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_v10
bm = test_v10.bm


def main(path):
    image = open(path, 'rb').read(); labels = bm.build()[1]; bad = 0
    def ok(c, t):
        nonlocal bad
        bad += not c; print('OK  ' if c else 'FAIL', t)
    def off(which, flags_then, flags_now, alg=(7, 0), voice=False):
        sim = test_v10.KeysSim(image, labels); e = sim.e; loads = []; applied = []
        e.stubs[bm.FX_LOAD_PATCH] = lambda e: loads.append(e.g32(0)); e.stubs[bm.FX_LOC_APPLY] = lambda e: applied.append((e.rb(bm.MIXER_LOC_IDX), e.rb(bm.MIXER_LOC_FLAGS)))
        e.ww(bm.FX_PATCH_BUF, alg[0]); e.ww(bm.FX_FIL_BUF, alg[1]); e.ww(bm.FX_WHICH, which)
        e.wb(bm.MSAVEIDX, 14); e.wb(bm.MSAVEFLG, flags_then); e.wb(bm.MIXER_LOC_FLAGS, flags_now); e.wb(bm.MLOADED, 0 if voice else 1); e.wb(bm.VLOADED, 1 if voice else 0); e.wb(bm.MON, 0)
        sim.call('mfx_off'); return loads, applied
    for voice in (False, True):
        t = 'VOICE' if voice else 'MFX'
        l, a = off(0, 0x8E, 0x8E, voice=voice); ok(l == [0x42225E] and a == [(14, 0x8E)], '%s off, an effect was on: %s %s' % (t, ['%06X' % x for x in l], a))
        l, a = off(1, 0x0E, 0x8E, voice=voice); ok(l == [0x42235E] and a == [(14, 0x0E)], '%s off, FILTER was on: %s %s' % (t, ['%06X' % x for x in l], a))
        l, a = off(1, 0x0E, 0xCE, voice=voice); ok(l == [0x42235E] and a == [(14, 0x4E)], '%s off, ISOLATOR chosen meanwhile stays: %s %s' % (t, ['%06X' % x for x in l], a))
    l, _ = off(0, 0x8E, 0x8E, alg=(0xFFFF, 0)); ok(l == [], 'an effect patch without a sane algorithm number is not loaded')
    l, _ = off(1, 0x0E, 0x8E, alg=(0xFFFF, 0)); ok(l == [0x42235E], 'and it does not stop FILTER from being loaded')
    rows = {it[0]: it for _, items in bm.ROUTE_TABS for it in items if isinstance(it[4], str)}
    for name, g, i in (('FX RETURN', 6, 8), ('ESP RETURN', 5, 0), ('MASTER', 6, 0), ('REC BUS', 6, 2)):
        sim = test_v10.KeysSim(image, labels); e = sim.e; n = len(sim.routing); e.wb(rows[name][1], 77); sim.call(rows[name][4]); got = [tuple(r[1:]) for r in sim.routing[n:]]
        ok(got == [(g, i, 77)] and rows[name][1] == bm.mx(g, i), 'ROUTING %s: mixer call %s' % (name, got))
    print('ALL OK' if not bad else '%d FAILED' % bad); assert not bad


if __name__ == '__main__': main(sys.argv[1])
