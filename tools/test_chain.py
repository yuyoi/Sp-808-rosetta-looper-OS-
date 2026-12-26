"""FX slots 1-3 end to end (v2.01): the firmware sets AT / TYPE / LEVEL, then Roland's real DSP0 mixer program (from the
built image, insert codes applied by Roland's own mixer API) and our MFX program in DSP1 run side by side on one shared
memory. A tone goes into the mixer at an insert point, and what the mixer has there after the inserts is measured.
g[00]-g[6F] is zeroed every sample, as DSP0's hardware inputs would do. The effect of each slot is its LEVEL (gain 1/2,
1/4, 3/4), so the product shows which slots were heard, plus one FILTER case (the 2026-10-15 report: "slot 2 makes no
difference"). usage: python -I tools/test_chain.py work/build_v10/sp808_v10.bin [out.png]"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import esp, mfxdsp as M, mixmap, test_v10
bm = test_v10.bm
LEVELS = (32, 16, 48)                                               # x0.5, x0.25, x0.75
A = 0x200000
TAP = {0: (0x238, 0x23A), 1: (0x23F, 0x241), 2: (0x246, 0x248)}     # DSP0 words that read the insert point, per slot


def dsp0_words(emu, params):
    """params: {index in mixer group 7: value} -> DSP0's program after Roland's mixer API took them (its coefficient
    writes end in a stub that only logs them, so they are put in here)"""
    for i, v in sorted(params.items()):
        log, err = mixmap.run(emu, 7, i, v); assert err is None, err
        for x in log:
            if x[0] == 'coef' and not x[1] & 0x1000: emu.coefs[(x[1] & 0xFFC) >> 2] = x[2]
    p = mixmap.shadow(emu, 0)[:0x2F0]                               # (without the closing jump)
    for w, v in emu.coefs.items():
        if w < 0x2F0: p[w] = esp_coef(p[w], v)
    return p


def esp_coef(word, v):                                              # as the chip: coefficient byte + shift bits
    p = [word]; test_v10.keysdsp.set_coef(p, 0, v >> 8, v & 3); return p[0]


def play(p0, p1, taps, f, n=700, skip=300):
    """a tone into the insert point cells `taps` (L, R) before the inserts -> peak there after them, per point"""
    gram, eram = [0] * 256, esp.Eram()
    c0, c1 = esp.Core(p0, gram), esp.Core(p1, gram, eram)
    peak = [0.0] * len(taps)
    for i in range(n):
        s = int(A * math.sin(2 * math.pi * f * i / 44100))
        for m in range(0x70): c0.wg(m, 0)
        for pc in range(0x22F, 0x25D):                              # DSP0: the insert section is all that matters here
            if pc == 0x236:
                for l, r in taps: c0.wi(l, s); c0.wi(r, s)
            c0.step(pc)
        for k, (l, r) in enumerate(taps):
            if i >= skip: peak[k] = max(peak[k], abs(c0.ri(l)), abs(c0.ri(r)))
        c1.pos = c0.pos
        for pc in range(768):
            eram.tick(esp.fields(c1.prog[pc])[4], pc); c1.step(pc)
        c0.pos = c1.pos = (c0.pos - 1) & 0xFF; eram.tick_sample()
    return [round(p / A, 3) for p in peak]


def main(image_path, out=None):
    image = open(image_path, 'rb').read()
    sim = test_v10.KeysSim(image, bm.build()[1]); e = sim.e
    code0 = [0]
    def loc_apply(e): code0[0] = bm.RT_LOC_CODES[e.rb(bm.MIXER_LOC_IDX)] or 0
    e.stubs[bm.FX_LOC_APPLY] = loc_apply; e.stubs[bm.FX_LOAD_PATCH] = lambda e: None
    e.wb(0x426D98, 2); e.wb(bm.MIXER_LOC_IDX, 14); e.wb(bm.MIXER_LOC_FLAGS, 0); e.ww(bm.FX_PATCH_BUF, 7)
    for v_, val_ in ((bm.KSTEP, 1), (bm.KTHRU, 1), (bm.KMXS, 16), (bm.KSUS, 16), (bm.MSLOT, 12),
                     *((bm.MLVL + k, LEVELS[k]) for k in range(3))): e.wb(v_, val_)
    for i in range(6): e.wb(bm.MCLAST + i, 0xFF)
    e.wb(bm.PAGE, bm.P_HOME); sim.call('menu', 0); sim.run(5)
    for _ in range([t for t, _ in bm.TILES].index('mfx')): sim.key(bm.K_RIGHT)
    sim.key(bm.K_ENTER); sim.run(5); sim.key(bm.K_RIGHT); sim.run(10)      # MFX page, ENGINE ON
    m0 = mixmap.make_emu(image)
    for w in range(757):
        for k in range(3): m0.wb(mixmap.SHADOW[0] + 4 * w + k, image[0x51FE2 + 3 * w + k])
    m0.coefs = {}
    m0.call(0x1267F2, limit=2_000_000)                                     # Roland's power-on mixer defaults
    stock = {i: m0.rw(0x422108 + 2 * i) for i in range(9)}
    print('Roland defaults, group 7: insert points %s, send levels %s, return levels %s' % tuple(
        [stock[3 * j + k] for k in range(3)] for j in range(3)))
    bad = [0]
    def codes():
        n = len(sim.routing); sim.call('mfx_route')
        return {**stock, 0: code0[0], **{r[2]: r[3] for r in sim.routing[n:] if r[1] == 7}}
    def cells(code):                                                       # the insert point's IRAM cells
        w = dsp0_words(m0, {0: code}); return tuple(esp.fields(w[x])[1] for x in TAP[0])
    def check(name, got, want):
        ok = all(abs(g - w) <= 0.02 for g, w in zip(got, want)); bad[0] += not ok
        print('%-44s %-22s expect %-22s %s' % (name, got, want, 'OK' if ok else 'FAIL'))
    gain = [v / 64 for v in LEVELS]
    for at in ((12, 0, 0), (12, 12, 0), (12, 12, 12), (12, 0, 12), (11, 11, 11), (12, 11, 0), (12, 11, 11), (12, 11, 12),
               (12, 11, 10), (0, 11, 11), (0, 0, 13), (4, 5, 6)):
        for k in range(3): e.wb(bm.MSLOT + k, at[k])
        c = codes()
        s1, s2, f, want_c = M.chain(at)
        assert tuple(c[k] for k in range(3)) == want_c, (at, c, want_c)
        for var, val, nm in M.CHAIN_WORDS:
            assert (sim.prog[bm.MFX_PARAMS[nm][1]] & 0xFF) == (64 if (s1, s2, f)[var] == val else 0), (at, nm)
        pts = sorted({a for a in at if a})
        want = [round(math.prod(gain[k] for k in range(3) if at[k] == p), 3) for p in pts]
        cs = [cells(p) for p in pts]; got = play(dsp0_words(m0, c), sim.prog, cs, 441)
        check('AT %s' % ' / '.join(bm.MF_CODE_NAMES[a] for a in at), got, want)
    # ---- the 2026-10-15 report: slot 2 left at AT = OFF, an effect picked on it ----
    for k in range(3): e.wb(bm.MSLOT + k, (11, 0, 0)[k]); e.wb(bm.MLVL + k, 64)
    sim.call('mfx_levels'); codes()
    sim.key(bm.K_ENTER)                                                    # the tab list -> SLOT 2
    for _ in range(5): sim.key(bm.K_UP)
    for _ in range(2): sim.key(bm.K_DOWN)
    sim.key(bm.K_ENTER); sim.run(5); sim.key(bm.K_RIGHT); sim.run(10)       # TYPE -> FILTER (low-pass, 509 Hz)
    print('SLOT 2 TYPE FILTER: type %s, AT now %s' % (M.TYPES[e.rb(bm.MTYPE + 1)], bm.MF_CODE_NAMES[e.rb(bm.MSLOT + 1)]))
    bad[0] += e.rb(bm.MSLOT + 1) != 11
    c = codes(); at_cells = cells(11); p0 = dsp0_words(m0, c)
    lo, hi = (play(p0, sim.prog, [at_cells], f, 1100, 600)[0] for f in (100, 6000))
    print('  100 Hz %.3f (pass), 6 kHz %.3f (cut) %s' % (lo, hi, 'OK' if lo > 0.8 and hi < 0.05 else 'FAIL'))
    bad[0] += not (lo > 0.8 and hi < 0.05)
    # ---- v2.00 on the same mixer: slot 2 inserted by DSP0, its levels left at Roland's 0 ----
    got = play(dsp0_words(m0, {**stock, 0: 0, 1: 11}), sim.prog, [at_cells], 100)[0]
    print('  v2.00 (levels 0): slot 2 alone at the same place gives %.3f' % got)
    print('ALL OK' if not bad[0] else '%d FAILED' % bad[0])


if __name__ == '__main__':
    main(*sys.argv[1:])
