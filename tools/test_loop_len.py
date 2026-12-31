"""Loop length from Roland's packed pad positions (v2.15), with Roland's own position math running (0x14D584 / 0x14D498).

usage: python -I tools/test_loop_len.py work/build_v215/sp808_v10.bin
Takes of many lengths, mono / stereo, 44.1 / 32 kHz, with and without VARI: LLEN, LLEN_MS, the pad's end and loop point,
the 60 s cut, an overdub cut to one loop, the loop clock's speed, and three takes measured on the real unit.
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_timing as tl
import test_v09
bm = test_v09.bm


def main(image_path):
    image, labels, bad, n = open(image_path, 'rb').read(), bm.build()[1], [], 0
    hz = 1000
    for t in (0, 1, 65535, 65536, 1307531, 0x12345678):        # the counter -> real ms, 1307.53 a second
        sim = test_v09.Sim(image, labels); e = sim.e; e.on_step = None; e.wl(bm.TICK_MS, t)
        for r in (0, 1, 4):
            e.er[:7] = [0x1111 * (i + 1) for i in range(7)]; keep = list(e.er[:7]); sim.call('now_ms%d' % r); got = list(e.er[:7])
            want = keep[:]; want[r] = bm.tick_ms(t)
            if got != want or abs(want[r] - t * .7648) > 1 + t * 2e-6: bad.append('now_ms%d(%d) = %s, want %s' % (r, t, got, want)); print('FAIL', bad[-1])
    def check(ok, what, show=True):
        nonlocal n; n += 1
        if show or not ok: print('%s %s' % ('ok  ' if ok else 'FAIL', what))
        if not ok: bad.append(what)
    def fresh(mono=True, song=1, vari=1000):
        sim = test_v09.Sim(image, labels); e = sim.e; sim.mono = mono
        e.ww(bm.VARI_PM, vari); e.wb(bm.SONG_44K, song); e.wb(bm.CUR_BANK, 0); e.wb(bm.SMP_BANK, 0); return sim, e
    def layer(sim, pad, units, start=0):                       # as after stock's 0x23 event 2: the take is in the pad
        e = sim.e; s, en = sim.new_wave(sim.wave, units, start)
        sim.pads[pad] = bytearray(struct.pack('>IIIHBB', s, en, s, sim.wave, 0x05, 100) + bytes(16)); sim.wave += 1
        e.wb(bm.SMP_PAD, pad); sim.call('lp_layer_done')
    # the real unit's three takes: end - start as seen in RAM, mono, VARI 700 at 44.1 kHz
    for raw, want in ((29831, 1.29), (81855, 2.12), (93939, 2.64)):
        blk, off = raw >> 16, raw & 0xFFFF; u = blk * (0x8000 // 12) + off // 12
        sim, e = fresh(vari=700); layer(sim, 0, u); got = e.rw(bm.LLEN_MS) / hz
        check(e.rl(bm.LLEN) == u and abs(got - want) < .02, 'unit take, raw %d: %d units, %.2f s (want %.2f; the third was heard as 2.65)' % (raw, u, got, want))
    for mono in (True, False):
        for song, fs in ((1, 44100), (0, 32000)):
            for vari in (1000, 700, 300):
                rate = fs * vari / 1000 / 16; per = 0x8000 // (12 if mono else 24)
                name = '%s %.0f kHz VARI %d' % ('mono' if mono else 'stereo', fs / 1000, vari)
                worst, cap = 0, 60 * rate
                for u in sorted({int(.11 * rate), int(rate), per - 1, per, per + 1, 2 * per, int(7.3 * rate), int(59 * rate), int(70 * rate)}):
                    for start in (0, 37, per - 5):
                        sim, e = fresh(mono, song, vari); layer(sim, 0, u, start); s, en, lp = sim.units(0); at = start + (bm.BL_X if u > cap else 0)      # (cut: it starts later in its take, for the blend)
                        L, ms = e.rl(bm.LLEN), e.rw(bm.LLEN_MS)
                        if u > cap: ok = abs(L - cap) < cap * .001
                        else: ok = L == u
                        err = abs(ms / hz - L / rate); worst = max(worst, err)
                        check(ok and s == at and lp == at and en == at + L and err < .012 and sim.entry(0)[4] & 15 == 5,
                              '%s: take %d from %d -> LLEN %d, %d ms, pad %d..%d loop %d' % (name, u, start, L, ms, s, en, lp), False)
                sim, e = fresh(mono, song, vari); u = int(5 * rate); layer(sim, 0, u); layer(sim, 1, u + 900, 21); s, en, lp = sim.units(1)
                check((s, en, lp) == (21, 21 + u, 21), '%s: overdub cut to one loop (%d of %d units)' % (name, en - s, u + 900), False)
                layer(sim, 2, u // 2); check(sim.units(2)[:2] == (0, u // 2), '%s: a short overdub keeps its end' % name, False)
                e.wb(bm.LRUN, 1); e.wl(bm.LPHASE, 0); e.ww(bm.LACC, 0); t = 5000; e.wl(bm.TICK_MS, bm.ticks(t)); e.wl(bm.LCLK_LAST, t)
                on, e.on_step = e.on_step, None; k = 0
                while k < 3000: k += 7; e.wl(bm.TICK_MS, bm.ticks(t + k)); sim.call('lp_clock')
                e.on_step = on; got = e.rl(bm.LPHASE); want = k / hz * rate
                check(abs(got - want) < 2.5, '%s: loop clock %d units after %d ms, want %.0f; times within %.0f ms' % (name, got, k, want, worst * 1000))
    sim, e = fresh(); layer(sim, 0, int(.08 * 44100 / 16)); check(e.rb(bm.NLAYER) == 0 and sim.pads[0][:2] == b'\xff\xff', '80 ms: too short, dropped')
    sim, e = fresh(); s, en = sim.new_wave(9, 3000); sim.pads[0] = bytearray(struct.pack('>IIIHBB', s, 0x7FFF0000, s, 9, 5, 100) + bytes(16))
    e.wb(bm.SMP_PAD, 0); sim.call('lp_layer_done'); check(e.rb(bm.NLAYER) == 0, 'an end that is not in the take: dropped, no hang')
    print('%d checks, %d bad' % (n, len(bad)))
    if bad: sys.exit(1)


if __name__ == '__main__':
    main(sys.argv[1])
