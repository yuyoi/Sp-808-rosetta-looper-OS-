"""TUNER for DSP1 (v2.25): the input goes through a low-pass into the delay RAM; the host reads it back one sample at a time.

  in     x = (L + R) / 2 (FX send L / R = the insert point MIC/LINE PRE-EQ), low-passed by four one-poles at 1 kHz
  record AGE += 256 per sample (16.8, wraps at 65536 samples like KEYS'), the low-passed input is written at offset 0
  read   X = AGE - IDX -> eramvar -> RD = the sample number IDX (host-written: a * 2048 + b * 32 + c / 2 samples)
  host   NUM = max(0, RD * cs (SH3) + 0x400000 * co (SH6) + AGE * ca (SH6) + 0x10000 * p2 (SH7) + 0x400 * p1 (SH7) + 0x10 * p0 (SH7))
         sample: cs = gain (4 = half scale), co = 64; clock: ca = 32, co = 64. Never negative.
         v2.30: NUM goes to g[78]; DSP0 (four words of its program changed while the tuner is open, DSP0_PATCH) puts it out as level meter g[84], and the
         CPU reads the 14 meters at 0x200008 (channel: 0x200010 bits 7-4). Second way: straight into meter cell g[86]. Up to v2.29: hostreg (op 0x34 mem
         0xCA), which a real unit never showed the CPU
  thru   out = in, unity: what is recorded or sent on at that insert point does not notice the tuner

The host must not be more than 32767 samples behind (X is signed, one copy of the recording).
build() returns the 768-word program and {name: ('coef'|'eram', word)}; eram_groups() what the loader can't write.
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import esp
from mfxdsp import Seq, E, SH7, SH6, SH5, SH3, FS

FC, NPOLE = 1000.0, 4
IO_L, IO_R, OUT_L, OUT_R = 0x12, 0x18, 0x13, 0x19
AGE, IDX, X, NX, RD = 0x20, 0x22, 0x24, 0x26, 0x28; HV = 0x34
LP = [0x2A + 2 * i for i in range(NPOLE)]
G_NUM, G_MET, G_MET2 = 0x78, 0x84, 0x86
# DSP0 words while the tuner is open: 25D reads g[79] into Roland's headphone mix (off: it would be heard), 28A-28D end meter 1, 295 stores meter 2
DSP0_PATCH = [(0x25D, 0), (0x28A, E(0x24, G_NUM + 1, 1, 64)), (0x28B, 0), (0x28D, E(0x38, G_MET, 2, 0)), (0x295, 0)]
DSP0_ROM = {0x25D: E(0x24, G_NUM + 1, 1, 64), 0x28D: E(0x3C, G_MET, 2, 0), 0x295: E(0x3C, G_MET2, 2, 0)}      # what has to be there in Roland's program
def host_long(w): return (w & 0xFF) << 24 | (w & 0xFF00) << 8 | (w >> 8 & 0xFF00)      # as the CPU writes it: coefficient byte first
HOST = ('ia', 'ib', 'ic', 'cs', 'co', 'ca', 'p2', 'p1', 'p0')     # the coefficients the host writes


def build():
    prog, params = [0] * 0x300, {}
    q = Seq(prog, params)
    k = int(round((1 - math.exp(-2 * math.pi * FC / FS)) * 16384)); hi, lo = k >> 7, k & 0x7F
    nh, nl = (-k) >> 7, (-k) & 0x7F
    q.mac(E(0x04, AGE + 1, SH6, 64)); q.mac(E(0x00, 2, SH7, 32))                   # AGE += 256
    q.put(E(0x40, AGE, SH7, 0))
    q.mac(E(0x04, IO_L, SH6, 32)); q.mac(E(0x00, IO_R, SH6, 32))                   # x = (L + R) / 2
    q.put(E(0x58, X, SH7, 0))
    src = X
    for y in LP:                                                                   # y += k (x - y), 15-bit k
        q.mac(E(0x04, y + 1, SH6, 64))
        q.pair(E(0x00, src, SH7, hi), E(0x34, 0xC6, SH7, lo))
        q.pair(E(0x00, y + 1, SH7, nh & 0xFF), E(0x34, 0xC6, SH7, nl))
        q.put(E(0x58, y, SH7, 0)); src = y
    q.mac(E(0x04, src, SH6, 64))
    q.put(E(0x34, 0xCB, SH7, 0), 'wr', eram=0x10)                                  # eramwr = y; WRITE at offset 0
    q.mac(E(0x04, 4, SH3, 0), 'A', 'ia'); q.mac(E(0x00, 3, SH3, 0), 'A', 'ib'); q.mac(E(0x00, 2, SH3, 0), 'A', 'ic')
    q.put(E(0x40, IDX, SH7, 0))
    q.mac(E(0x04, IDX, SH6, 64)); q.mac(E(0x00, AGE, SH6, -64 & 0xFF))             # -X
    q.put(E(0x44, NX, SH3, -128 & 0xFF))                                           # raw (wraps); A = 16 X
    r = q.put(E(0x34, 0xC7, SH7, 0), 'rd', eram=0x18)                              # eramvar = A; READvar
    q.rd(r, E(0x34, 0xDC, SH7, 0))                                                 # i[FC] = the sample
    q.mac(E(0x04, 0xFC, SH3, 4), 'A', 'cs'); q.mac(E(0x00, 4, SH6, 64), 'A', 'co')
    q.mac(E(0x00, AGE, SH6, 0), 'A', 'ca'); q.mac(E(0x00, 3, SH7, 0), 'A', 'p2'); q.mac(E(0x00, 2, SH7, 0), 'A', 'p1')
    q.mac(E(0x00, 1, SH7, 0), 'A', 'p0')
    q.put(E(0x48, HV, SH7, 0)); q.mac(E(0x04, HV, SH6, 64))                        # not below 0
    q.put(E(0x38, G_NUM, SH7, 0)); q.put(E(0x38, G_MET2, SH7, 0))                  # to DSP0; straight to a meter
    q.mac(E(0x04, IO_L, SH6, 64)); q.mac(E(0x14, IO_R, SH6, 64), 'B')              # thru
    q.put(E(0x58, OUT_L, SH7, 0)); q.put(E(0x5C, OUT_R, SH7, 0))
    q.finish()
    return prog, params


def eram_groups(): return [('wr', 0x10, 0), ('rd', 0x18, 0)]


def probe(bit):
    """{name: coef} that make NUM = 1 << bit (0..22)"""
    v = dict(cs=0, co=0, ca=0, p2=0, p1=0, p0=0)
    if bit >= 16: v['co'] = 1 << (bit - 16)
    elif bit >= 9: v['p2'] = 1 << (bit - 9)
    elif bit >= 3: v['p1'] = 1 << (bit - 3)
    else: v['p0'] = 8 << bit
    return v


def idx_fields(n):                                      # sample number (even) -> (ia, ib, ic)
    n &= 0xFFFF; return n >> 11, (n >> 5) & 63, (n & 31) * 2


def make_sim(prog, params):
    import keysdsp
    core, eram = keysdsp.make_sim(prog)
    for n, mode, off in eram_groups(): keysdsp.set_eram(core.prog, params[n][1], mode, off)
    def host(**kv):
        for n, c in kv.items(): keysdsp.set_coef(core.prog, params[n][1], c)
    def tick(l=0, r=0):
        core.wg(0x71, l); core.wg(0x75, r); core.run_sample(); eram.tick_sample()
    return core, host, tick


def num(core): return core.rg(G_NUM + 1)                 # (the next sample's name of the cell)


def selftest():
    prog, params = build()
    used = [w for w in range(0x3C, 0x2F1) if prog[w]]; print('words %d, last %03X' % (len(used), max(used)))
    core, host, tick = make_sim(prog, params); bad = 0
    def chk(ok, t):
        nonlocal bad; bad += not ok; print('ok  ' if ok else 'FAIL', t)
    for b in range(23):
        host(**probe(b)); [tick() for _ in range(3)]
        if num(core) != 1 << b or core.rg(G_MET2 + 1) != 1 << b: chk(False, 'probe bit %d -> %06X' % (b, num(core)))
    chk(True, 'probe done')
    A, f = 0x400000, 110.0; n = 0; hist = []
    def go(k):
        nonlocal n
        for _ in range(k):
            s = int(A * math.sin(2 * math.pi * f * n / FS)); tick(s, s); hist.append(core.ri(LP[-1] + 1)); n += 1
    clock = lambda: (num(core) >> 7) - 0x8000 & 0xFFFF
    host(cs=0, co=64, ca=32, p1=0, p2=0, p0=0); go(3); age0 = clock(); base = age0 - n + 1
    go(5000); chk(clock() == (base + n - 1) & 0xFFFF, 'the clock counts samples')
    chk(abs(core.rg(0x73) - int(A * math.sin(2 * math.pi * f * (n - 2) / FS))) <= 600, 'thru is unity, one sample late (like KEYS)')
    host(cs=4, co=64, ca=0); worst = 0
    for back in (4096, 4088, 4000, 3000, 2040, 1000, 200, 16):
        m = n - back; m -= (base + m) & 7                                          # an even sample number, multiple of 8
        a, b, c = idx_fields(base + m); host(ia=a, ib=b, ic=c); go(3)
        got = (num(core) >> 8) - 0x4000; want = min((hist[m + d] >> 9 for d in (-1, 0, 1)), key=lambda w: abs(w - got))
        exact = [d for d in (-1, 0, 1) if abs((hist[m + d] >> 9) - got) <= 2]; worst = max(worst, abs(got - want))
        if not exact: chk(False, 'sample %d back: %d, recorded %s' % (back, got, [hist[m + d] >> 9 for d in (-1, 0, 1)]))
    chk(worst <= 2, 'recorded samples read back (worst error %d of 16384)' % worst)
    return bad


if __name__ == '__main__': sys.exit(selftest() != 0)
