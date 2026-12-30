"""GUITAR TUNER page (v2.25): own code at 0x1BA800, called from the page dispatcher of build_v10 through the four jumps at its start.

The input (insert point MIC/LINE PRE-EQ) goes into the effects DSP's delay RAM (tundsp.py), the CPU reads 512 samples of it back (every 8th,
93 ms at 44.1 kHz), finds the period and shows the nearest note. While the page is open the MASTER and AUX outputs are silent: FX inserts 2 / 3
sit on those buses with their return level at 0. What a pad take records is not touched.

One measurement, spread over main-loop passes of a few ms each so that loops and MIDI keep running (measure() is the same thing in Python):
  READ  32 samples a pass   PREP mean off, scale to 12 bits   ACF n(lag) = 2 r / m for lags 0-192 (McLeod's normalised autocorrelation)
  PICK  the first peak that reaches 13/16 of the best one   FINE the peak's top by a parabola, then the same at 2, 4, 8.. periods, as far as fits
  DONE  1/4 cents above MIDI note 0, a new note counts when it is seen twice

How the number gets from the DSP to the CPU: v2.25 - v2.29 looked for it in the DSP's host bytes 0xC00000-7. On a real unit they stayed 00 04 00 00 0F 0F 0F 00
whatever was sent (photo, 2026-12-30). v2.30 takes the way of Roland's level meters: DSP0 puts 14 values out, the CPU chooses one (boot call 0x400354,
r0l = 0-13) and reads 16 bits at 0x200008. tundsp.DSP0_PATCH makes the first meter carry our number while the page is open (and the second one, by a shorter
way). tn_on sends four numbers and looks which of the 14 follows (TCH). None: TERR = 1 and the page shows all 14, for two of the numbers.
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tundsp, keysdsp, gfxlib, ui_gfx
from h8asm import Asm

BASE, ROOM, DSP_AT = 0x1BA800, 0x1800, 0x1BC000
IDLE, OFF, DRAW, KEY = (BASE + 4 * i for i in range(4))              # the jumps
STRIDE, N, MAXL, M = 8, 512, 192, 320
PROBE = [(64, 0), (42, 64), (21, 32), (0, 0)]                          # numbers sent: coefficients co, p2 -> the meter word co << 8 | p2 << 1
PWORD = [co << 8 | p2 << 1 for co, p2 in PROBE]; NCH = 14
METER, SELECT, ROLAND_CH, DSP0_RAW, SHADOW0 = 0x200008, 0x400354, 0x4277FA, 0x1088C0, 0x410362    # meter word, its channel; Roland's next channel; DSP word write, its copy in RAM
INPUT_L, INPUT_R = 0x4277FC + 6 * 10, 0x4277FC + 6 * 11                 # what Roland's meter loop read last for the input (it goes on while the page is open)
SAMPLES_WAIT, BURST = 8, 32                                              # samples to wait for an answer; samples read in one pass
QUIET, GAINS = 262, (4, 8, 16, 32, 64, 127)
A4_LO, A4_HI = 430, 450
PROG, PARAMS = tundsp.build()

# ---- RAM (looper lane's block, behind its variables) ----
TR = 0x43D100
TBUF, TNS, TSAVE, TCH = TR, TR + 0x400, TR + 0x590, TR + 0x5D0          # samples, n(lag), DSP0's words as they were, the meter channel that answers
TPRB = TBUF                                                              # the probe's words: 14 channels for each number (the samples take their place)
_v = TR + 0x640
(TACT, TST, TERR, TGAIN, TK, TTRY, THAVE, TNOTE, TOCT, TA4, TROUTE, TNEWK) = (_v + i for i in range(12))   # bytes; TA4 = A4 - 430
(TI, TSTART, TWAIT, TLHI, TL, TTAU, THW, TNA, TNB, TNC, TSV, TCV, TCENT, TPK, TV, TSEEN) = (_v + 12 + 2 * i for i in range(16))   # words
(TE0, TEA, TEB, TE1, TT) = (_v + 44 + 4 * i for i in range(5))         # longs
RAM_END = _v + 64
S_FILL, S_CLOCK, S_READ, S_PREP, S_ACF, S_PICK, S_FINE, S_DONE = range(8)
NOTES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

# ---- the sums, as the firmware does them ----
LGT = [int(round(8 * 4800 * math.log2(1 + i / 128))) for i in range(129)]
def lg(t):                                                              # 1/4 cents of log2(t), t = 1..65535
    e = 15
    while t < 0x8000: t <<= 1; e -= 1
    i, f = (t >> 8) & 0x7F, t & 0xFF
    return e * 4800 + ((LGT[i] + (((LGT[i + 1] - LGT[i]) * f) >> 8) + 4) >> 3)
def kconst(a4, fs=44100): return int(round(4800 * math.log2(fs / STRIDE * 256 / (a4 / 2 ** (69 / 12))))) & 0xFFFF
K32 = int(round(4800 * math.log2(32000 / 44100))) & 0xFFFF
VBASE = {44100: 587, 32000: 625}                                        # the sample clock's timer period at the normal speed (0x403310)
def nsdf(r, m):
    if r <= 0: return 0
    r *= 2
    while m >= 65536: m >>= 1; r >>= 1
    return 32767 if r >= m else (r << 15) // m
def measure(raw, k):
    """raw: 512 samples (-16384..16383) -> (1/4 cents above MIDI note 0 or None, peak)"""
    mean = sum(raw) >> 9; x = [v - mean for v in raw]; pk = max(abs(v) for v in x)
    if pk < QUIET: return None, pk
    sh = 0
    while pk >> sh >= 2048: sh += 1
    s = [v >> sh for v in x]
    e0 = sum(s[2 * j] ** 2 for j in range(M // 2)); n = []
    for L in range(MAXL + 1):
        n.append(nsdf(sum(s[2 * j] * s[2 * j + L] for j in range(M // 2)), e0 + sum(s[2 * j + L] ** 2 for j in range(M // 2))))
    i = 1
    while i <= MAXL and n[i] > 0: i += 1
    if i >= MAXL - 2: return None, pk
    mx = max(n[i:MAXL])
    if mx < 0x5000: return None, pk
    th = (mx * 13) >> 4
    while i < MAXL and n[i] < th: i += 1
    while i < MAXL - 1 and n[i + 1] > n[i]: i += 1
    if i < 4 or i >= MAXL - 1: return None, pk
    e1 = sum(v * v for v in s[:M])
    def full(L): return nsdf(sum(s[j] * s[j + L] for j in range(M)), e1 + sum(s[j + L] ** 2 for j in range(M)))
    kk, tau, L = 0, 0, i
    while True:
        h = max(1, (L >> kk) >> 5)
        for _ in range(4):
            if L + h >= MAXL or L <= h: a = None; break
            a, b, c = full(L - h), full(L), full(L + h)
            if _ == 3: break
            if a > b and a >= c: L -= 1
            elif c > b and c > a: L += 1
            else: break
        if a is None or (tau and b < 0x4000): break
        d = 2 * b - a - c
        if d <= 0: break
        num = abs(a - c) * 128 * h; q = 256 * h
        if num >> 16 < d: q = min(q, num // d)
        tau = L * 256 + (q if c > a else -q); kd = kk
        L = (tau + 64) >> 7; kk += 1
        if L >= MAXL - 2: break
    if not tau: return None, pk
    return (k - lg(tau) + 4800 * kd) & 0xFFFF, pk


def big(ch, k=3):                                                       # a 5x7 letter k times as large, as an icon
    cols = ui_gfx.F57[ch]
    return [''.join('X' * k if (cols[x] >> y) & 1 else '.' * k for x in range(5)) for y in range(7) for _ in range(k)]


def code(G, main):
    """G = build_v10's names, main = its labels (own_coef, draw, gfx_..)"""
    a = Asm(BASE); a.labels.update(main); u = [0]
    def uniq(p): u[0] += 1; return 'tn_%s%d' % (p, u[0])
    def raw(*b): a.raw(bytes(b))
    def shar_w(n): raw(0x11, 0x90 | n)
    def shar_l(n): raw(0x11, 0xB0 | n)
    def neg_w(n): raw(0x17, 0x90 | n)
    def exts_l(n): raw(0x17, 0xF0 | n)
    def ldinc_w(p, n): raw(0x6D, p << 4 | n)
    def mulxs(s, d): raw(0x01, 0xC0, 0x52, s << 4 | d)
    def setb(var, v): a.mov_b_imm(v, 'r0l'); a.mov_b_to_abs('r0l', var)
    def state(s): setb(TST, s)
    def waddr(n): return 0x1000 | PARAMS[n][1] << 2
    def cv(n, c): return keysdsp.coef_value(PROG, PARAMS, n, c)
    def coef(n, c): a.mov_w_imm(cv(n, c), 8); a.mov_w_imm(waddr(n), 0); a.jsr('own_coef')
    def coef_r0h(n): a.mov_b_imm(cv(n, 0) & 0xFF, 'r0l'); a.mov_w_rr(0, 8); a.mov_w_imm(waddr(n), 0); a.jsr('own_coef')
    def mixer(i, v): a.mov_w_imm(v, 1); a.mov_w_imm(i, 8); a.mov_w_imm(7, 0); a.jsr(G.MIXER_PARAM)
    def mute(on):
        for w in G.FX_MUTE_WORDS: a.mov_w_imm(0xF800 if on else 0x0100, 8); a.mov_w_imm(0x1000 | w << 2, 0); a.jsr('own_coef')
    for l in ('tn_idle', 'tn_off', 'tn_draw', 'tn_key'): a.jmp(l)

    # ================= every main-loop pass on our screens =================
    a.label('tn_idle')
    a.mov_b_from_abs(G.PAGE, 'r0l'); a.cmp_b_imm(G.P_TUNE, 'r0l'); a.bne16('tn_off')
    a.mov_w_from_abs(G.CUR_SCREEN, 0); a.cmp_w_imm(G.SCREEN, 0); a.bne16('tn_off')
    for r in range(2, 7): a.push_l(r)
    a.mov_b_from_abs(TACT, 'r0l'); a.bne('tn_run'); a.bsr16('tn_on'); a.jsr('draw'); a.bra('tn_ix')
    a.label('tn_run')
    a.mov_b_from_abs(TERR, 'r0l'); a.bne('tn_ix')
    a.bsr16('tn_ours')
    a.mov_b_from_abs(TST, 'r0l'); a.extu_w(0); a.extu_l(0); a.shll_l2(0); a.mov_l_imm('tn_states', 1); a.add_l_rr(1, 0)
    a.mov_l_ld(0, 0); a.jsr_ind(0); a.bsr16('tn_theirs')
    a.label('tn_ix')
    for r in range(6, 1, -1): a.pop_l(r)
    a.rts()

    # ================= on: silence the outputs, our program in, learn the readback =================
    a.label('tn_on')
    setb(TACT, 1); a.bset_abs(2, G.KGATE)                                # Roland's writes to DSP1 stop here
    for v in (TERR, THAVE, TK): setb(v, 0)
    setb(TNOTE, 0xFF); setb(TGAIN, 2); a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, TLHI); a.mov_w_to_abs(0, TCV)
    for k, c in ((1, 0x0C), (2, 0x0E)): mixer(3 + k, 0); mixer(6 + k, 0); mixer(k, c)     # slots 2 / 3 on MASTER / AUX OUT, nothing comes back
    mute(1); a.jsr('now_ms0'); a.mov_l_rr(0, 5); a.add_l_imm(15, 5)
    a.label('tn_on15'); a.jsr('now_ms0'); a.cmp_l_rr(5, 0); a.bcs('tn_on15')
    a.mov_l_imm('tn_dtab', 4); a.mov_l_imm(TSAVE, 5); a.mov_b_imm(len(tundsp.DSP0_PATCH), 'r6l')      # DSP0: keep Roland's word, ours in
    a.label('tn_i1'); a.mov_l_ld(4, 1); a.adds4(4); a.mov_w_rr(1, 0); a.add_w_imm(-SHADOW0 & 0xFFFF, 0); a.mov_l_ld(1, 1); a.mov_l_st(1, 5); a.adds4(5)
    a.mov_l_ld(4, 1); a.adds4(4); a.jsr(DSP0_RAW); a.dec_b('r6l'); a.bne('tn_i1')
    a.mov_l_imm(DSP_AT, 0); a.push_l(0); a.mov_w_imm(0x300 - 0x3C, 1); a.mov_w_imm(0x3C, 8); a.mov_w_imm(1, 0); a.jsr('own_load'); a.adds4(7)
    a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, G.FX_CUR)                  # (the stock engine has to reload its algorithm)
    a.mov_b_imm(0, 'r0l')
    for v in (G.MLOADED, G.KLOADED, G.VLOADED): a.mov_b_to_abs('r0l', v)
    a.mov_b_to_abs('r0l', G.KSTATE)                                      # the KEYS sample is overwritten: pick a pad again
    a.mov_w_imm(0x1000 | 0x3C << 2, 5)                                   # all delay-RAM groups off, then ours
    a.label('tn_one'); a.mov_l_imm(0, 1); a.mov_w_rr(5, 0); a.jsr('own_eram'); a.add_w_imm(5 << 2, 5); a.cmp_w_imm(0x1000 | 0x2F0 << 2, 5); a.bcs('tn_one')
    for n, mode, off in tundsp.eram_groups(): a.mov_l_imm(keysdsp.host_image_eram(mode, off), 1); a.mov_w_imm(waddr(n), 0); a.jsr('own_eram')
    a.mov_b_from_abs(G.FX_ROUTE_CODE, 'r0l'); a.mov_b_to_abs('r0l', TROUTE); mixer(0, 0x0A); setb(G.FX_ROUTE_CODE, 0x0A)
    mute(0)
    a.mov_w_imm(4000, 0); a.mov_w_to_abs(0, TWAIT)                       # a safe wait until the real one is measured
    # ---- probe: four numbers, and what all 14 meters say each time; the channel that says all four is ours ----
    a.bsr16('tn_zero'); a.mov_l_imm(TPRB, 5); a.mov_l_imm('tn_ptab', 4); a.mov_b_imm(len(PROBE), 'r6h')
    a.label('tn_pl'); a.mov_b_ldinc(4, 'r0h'); coef_r0h('co'); a.mov_b_ldinc(4, 'r0h'); coef_r0h('p2'); a.bsr16('tn_wait'); a.bsr16('tn_all')
    a.dec_b('r6h'); a.bne('tn_pl')
    a.mov_b_imm(0, 'r6l'); a.mov_l_imm(TPRB, 5)
    a.label('tn_p1c')
    for k, w in enumerate(PWORD):                                        # (2 more or less will do)
        a.mov_w_disp(2 * NCH * k, 5, 0); a.add_w_imm(2 - w & 0xFFFF, 0); a.cmp_w_imm(4, 0); a.bhi('tn_p1n')
    a.mov_b_to_abs('r6l', TCH); a.bra('tn_p1y')
    a.label('tn_p1n'); a.adds1(5); a.adds1(5); a.inc_b('r6l'); a.cmp_b_imm(NCH, 'r6l'); a.bcs('tn_p1c'); a.bra16('tn_bad')
    a.label('tn_p1y'); coef('p2', 0); a.bsr16('tn_ours')
    # ---- how long is a sample: count them over a known number of turns of the wait loop ----
    a.bsr16('tn_clk'); a.mov_w_rr(0, 5)
    a.mov_w_imm(0x2000, 1); a.label('tn_c1'); a.dec_w1(1); a.bne('tn_c1')
    a.bsr16('tn_age'); a.mov_w_rr(0, 1); a.sub_w_rr(5, 1)                # r1 = samples
    a.mov_l_imm(SAMPLES_WAIT * 0x2000, 0); a.cmp_w_imm(4, 1); a.bcs16('tn_bad2'); a.divxu_w(1, 0); a.add_w_imm(2, 0); a.mov_w_to_abs(0, TWAIT)
    a.bsr16('tn_age'); a.mov_w_to_abs(0, TSTART); state(S_FILL); a.bra16('tn_theirs')
    a.label('tn_bad'); setb(TERR, 1); a.bra16('tn_theirs')
    a.label('tn_bad2'); setb(TERR, 2); a.bra16('tn_theirs')

    # ================= off: everything back =================
    a.label('tn_off')                                                    # (also from keys_enter and when another screen opens)
    a.mov_b_from_abs(TACT, 'r0l'); a.bne('tn_off1'); a.rts()
    a.label('tn_off1')
    for r in range(2, 7): a.push_l(r)
    setb(TACT, 0); mute(1)
    a.bsr16('tn_zero')                                                   # our number is 0 before Roland's mix gets that cell back
    a.mov_w_imm(4000, 0); a.mov_w_to_abs(0, TWAIT); a.bsr16('tn_wait')
    a.mov_l_imm('tn_dtab', 4); a.mov_l_imm(TSAVE, 5); a.mov_b_imm(len(tundsp.DSP0_PATCH), 'r6l')      # DSP0: Roland's words back
    a.label('tn_i2'); a.mov_l_ld(4, 1); a.adds4(4); a.adds4(4); a.mov_w_rr(1, 0); a.add_w_imm(-SHADOW0 & 0xFFFF, 0); a.mov_l_ld(5, 1); a.adds4(5)
    a.jsr(DSP0_RAW); a.dec_b('r6l'); a.bne('tn_i2')
    for n, _, _ in tundsp.eram_groups(): a.mov_l_imm(0, 1); a.mov_w_imm(waddr(n), 0); a.jsr('own_eram')
    a.mov_b_from_abs(TROUTE, 'r1l'); a.mov_b_to_abs('r1l', G.FX_ROUTE_CODE); a.mov_b_imm(0, 'r1h'); a.mov_w_imm(0, 8); a.mov_w_imm(7, 0); a.jsr(G.MIXER_PARAM)
    a.bclr_abs(2, G.KGATE)
    a.mov_b_from_abs(G.MON, 'r0l'); a.beq('tn_ofs')
    a.jsr('mx2_engine'); a.jsr('mfx_route'); a.bra('tn_ofm')             # MFX / VOICE was on: its program and slots again
    a.label('tn_ofs')
    a.mov_w_from_abs(G.FX_PATCH_BUF, 0); a.cmp_w_imm(20, 0); a.bcc('tn_ofm'); a.mov_l_imm(G.FX_PATCH_BUF, 0); a.jsr(G.FX_LOAD_PATCH)    # else Roland's
    a.label('tn_ofm')
    a.mov_b_from_abs(G.MON, 'r0l'); a.bne('tn_ofx')
    mute(0)                                                              # (an insane patch buffer: at least not muted)
    for k in (1, 2): mixer(k, 0)                                         # the outputs last
    a.label('tn_ofx')
    for r in range(6, 1, -1): a.pop_l(r)
    a.rts()

    # ================= the DSP's side =================
    a.label('tn_wait')                                                   # until what we wrote has come back; uses r0, r1
    a.mov_w_imm(4000, 0)
    a.label('tn_w1'); a.btst_abs(7, 0xC00003); a.beq('tn_w2'); a.dec_w1(0); a.bne('tn_w1')
    a.label('tn_w2'); a.mov_w_from_abs(TWAIT, 1)
    a.label('tn_w3'); a.dec_w1(1); a.bne('tn_w3'); a.rts()
    a.label('tn_zero')
    for n in ('cs', 'co', 'ca', 'p2', 'p1', 'p0'): coef(n, 0)
    a.rts()
    a.label('tn_ours'); a.mov_b_from_abs(TCH, 'r0l'); a.jsr(SELECT); a.bra('tn_wait')                              # our meter channel
    a.label('tn_theirs'); a.mov_b_from_abs(ROLAND_CH, 'r0l'); a.jsr(SELECT); a.bra('tn_wait')                      # the one Roland's meter loop reads next
    a.label('tn_get')                                                    # r0 = bits 22..8 of the DSP's number, times 2; uses r1, r2
    a.mov_b_imm(6, 'r2l')
    a.label('tn_g1'); a.mov_w_from_abs(METER, 1); a.mov_w_from_abs(METER, 0); a.cmp_w_rr(1, 0); a.beq('tn_g2'); a.dec_b('r2l'); a.bne('tn_g1')      # the same twice
    a.label('tn_g2'); a.add_w_rr(0, 0); a.rts()
    a.label('tn_all')                                                    # all 14 meters -> @er5+
    a.mov_b_imm(0, 'r6l')
    a.label('tn_all1'); a.mov_b_rr('r6l', 'r0l'); a.jsr(SELECT); a.bsr16('tn_wait'); a.mov_w_from_abs(METER, 0); a.mov_w_st(0, 5); a.adds1(5); a.adds1(5)
    a.inc_b('r6l'); a.cmp_b_imm(NCH, 'r6l'); a.bcs('tn_all1'); a.rts()
    a.label('tn_clk')                                                    # r0 = the DSP's sample counter now
    coef('cs', 0); coef('co', 64); coef('ca', 32); a.bsr16('tn_wait')
    a.label('tn_age'); a.bsr16('tn_get'); a.add_w_imm(0x8000, 0); a.rts()

    # ================= the states (er2-er6 are free) =================
    a.label('tn_s_fill')                                                 # just opened: a whole window has to be in first
    a.bsr16('tn_age'); a.mov_w_from_abs(TSTART, 1); a.sub_w_rr(1, 0); a.cmp_w_imm(N * STRIDE + 200, 0); a.bcs('tn_sfx'); state(S_CLOCK)
    a.label('tn_sfx'); a.rts()
    a.label('tn_s_clock')                                                # the window = the last 4096 samples
    a.bsr16('tn_clk'); a.sub_w_rr(1, 1); a.add_w_imm(-(N * STRIDE + 8) & 0xFFFF, 0); a.and_w_imm(0xFFE0, 0); a.mov_w_to_abs(0, TSTART); a.mov_w_to_abs(1, TI)
    coef('ca', 0)
    a.mov_b_from_abs(TGAIN, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('tn_gains', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0h'); coef_r0h('cs')
    state(S_READ); a.rts()
    a.label('tn_s_read')
    a.mov_w_from_abs(TI, 0); a.extu_l(0); a.add_l_rr(0, 0); a.mov_l_rr(0, 6); a.add_l_imm(TBUF, 6)                              # er6 -> the buffer
    a.mov_w_from_abs(TI, 4); [a.shll_w(4) for _ in range(3)]; a.mov_w_from_abs(TSTART, 0); a.add_w_rr(0, 4)                     # r4 = sample number
    a.mov_w_imm(BURST, 5)
    a.label('tn_r1')
    a.mov_w_rr(4, 0); [a.shlr_w(0) for _ in range(5)]; a.mov_w_from_abs(TLHI, 1); a.cmp_w_rr(0, 1); a.beq('tn_r2')
    a.mov_w_to_abs(0, TLHI); a.push_w(0); a.mov_b_rr('r0l', 'r0h'); a.and_b_imm(63, 'r0h'); coef_r0h('ib')
    a.pop_w(0); [a.shlr_w(0) for _ in range(6)]; a.mov_b_rr('r0l', 'r0h'); coef_r0h('ia')
    a.label('tn_r2'); a.mov_b_rr('r4l', 'r0h'); a.and_b_imm(31, 'r0h'); a.shll_b('r0h'); coef_r0h('ic')
    a.bsr16('tn_wait'); a.bsr16('tn_get'); a.add_w_imm(0x8000, 0); shar_w(0); a.mov_w_st(0, 6); a.adds1(6); a.adds1(6)
    a.add_w_imm(STRIDE, 4); a.dec_w1(5); a.bne16('tn_r1')
    a.mov_w_from_abs(TI, 0); a.add_w_imm(BURST, 0); a.mov_w_to_abs(0, TI); a.cmp_w_imm(N, 0); a.bcs('tn_r3'); state(S_PREP)
    a.label('tn_r3'); a.rts()

    a.label('tn_s_prep')
    a.mov_l_imm(TBUF, 1); a.mov_w_imm(N, 2); a.sub_l(0, 0)               # the mean
    a.label('tn_q1'); ldinc_w(1, 3); exts_l(3); a.add_l_rr(3, 0); a.dec_w1(2); a.bne('tn_q1')
    [shar_l(0) for _ in range(9)]
    a.mov_l_imm(TBUF, 1); a.mov_w_imm(N, 2); a.sub_w_rr(4, 4)            # off it goes; r4 = the peak
    a.label('tn_q2'); a.mov_w_ld(1, 3); a.sub_w_rr(0, 3); a.mov_w_st(3, 1); a.adds1(1); a.adds1(1); a.mov_w_rr(3, 3); a.bpl('tn_q3'); neg_w(3)
    a.label('tn_q3'); a.cmp_w_rr(4, 3); a.bls('tn_q4'); a.mov_w_rr(3, 4)
    a.label('tn_q4'); a.dec_w1(2); a.bne('tn_q2')
    a.mov_w_to_abs(4, TPK)
    a.mov_b_from_abs(TGAIN, 'r0l')                                       # the gain for the next one
    a.cmp_w_imm(13000, 4); a.bcs('tn_q5'); a.mov_b_rr('r0l', 'r0l'); a.beq('tn_q7'); a.dec_b('r0l'); a.bra('tn_q6')
    a.label('tn_q5'); a.cmp_w_imm(5000, 4); a.bcc('tn_q7'); a.cmp_b_imm(len(GAINS) - 1, 'r0l'); a.bcc('tn_q7'); a.inc_b('r0l')
    a.label('tn_q6'); a.mov_b_to_abs('r0l', TGAIN)
    a.label('tn_q7'); a.cmp_w_imm(QUIET, 4); a.bcs16('tn_none')
    a.mov_b_imm(0, 'r5l')
    a.label('tn_q8'); a.cmp_w_imm(2048, 4); a.bcs('tn_q9'); a.shlr_w(4); a.inc_b('r5l'); a.bra('tn_q8')
    a.label('tn_q9'); a.mov_b_rr('r5l', 'r5l'); a.beq('tn_qc')
    a.mov_l_imm(TBUF, 1); a.mov_w_imm(N, 2)
    a.label('tn_qa'); a.mov_w_ld(1, 3); a.mov_b_rr('r5l', 'r5h')
    a.label('tn_qb'); shar_w(3); a.dec_b('r5h'); a.bne('tn_qb')
    a.mov_w_st(3, 1); a.adds1(1); a.adds1(1); a.dec_w1(2); a.bne('tn_qa')
    a.label('tn_qc')
    a.mov_l_imm(TBUF, 1); a.mov_l_rr(1, 2); a.bsr16('tn_mac4'); a.mov_l_to_abs(5, TE0); a.mov_l_to_abs(5, TEA)
    a.mov_l_imm(TBUF + 2, 1); a.mov_l_rr(1, 2); a.bsr16('tn_mac4'); a.mov_l_to_abs(5, TEB)
    a.mov_l_imm(TBUF, 1); a.mov_l_rr(1, 2); a.bsr16('tn_mac2'); a.mov_l_to_abs(5, TE1)
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, TL); state(S_ACF); a.rts()

    for name, four, loops in (('tn_mac4', 1, M // 16), ('tn_mac2', 0, M // 8)):         # er5 = sum of @er1 * @er2, every 2nd word (160) / every word (320)
        a.label(name); a.sub_l(5, 5); a.mov_b_imm(loops, 'r4l'); a.label(name + 'l')
        for _ in range(8):
            ldinc_w(1, 0); ldinc_w(2, 3)
            if four: a.adds1(1); a.adds1(1); a.adds1(2); a.adds1(2)
            mulxs(3, 0); a.add_l_rr(0, 5)
        a.dec_b('r4l'); a.bne16(name + 'l'); a.rts()
    a.label('tn_nsdf')                                                   # r0 = 2 er5 / er3 in 1/32768, 0 for er5 <= 0
    a.mov_l_rr(5, 5); a.bgt('tn_n1'); a.sub_w_rr(0, 0); a.rts()
    a.label('tn_n1'); a.shll_l(5)
    a.label('tn_n2'); a.mov_w_rr(11, 11); a.beq('tn_n3'); a.shlr_l(3); a.shlr_l(5); a.bra('tn_n2')
    a.label('tn_n3'); a.cmp_l_rr(3, 5); a.bcs('tn_n4'); a.mov_w_imm(32767, 0); a.rts()
    a.label('tn_n4'); a.mov_w_rr(5, 13); a.sub_w_rr(5, 5); a.shlr_l(5); a.divxu_w(3, 5); a.mov_w_rr(5, 0); a.rts()

    def at(reg, base, idx):                                              # er<reg> = base + 2 * r<idx>
        a.mov_w_rr(idx, reg); a.extu_l(reg); a.add_l_rr(reg, reg); a.add_l_imm(base, reg)
    a.label('tn_s_acf')
    a.mov_b_imm(16, 'r6h')
    a.label('tn_a1')
    a.mov_w_from_abs(TL, 0); a.mov_l_imm(TBUF, 1); at(2, TBUF, 0); a.bsr16('tn_mac4')
    a.mov_w_from_abs(TL, 0); a.btst_imm(0, 'r0l'); a.bne('tn_a2'); a.mov_l_imm(TEA, 4); a.bra('tn_a3'); a.label('tn_a2'); a.mov_l_imm(TEB, 4); a.label('tn_a3')
    a.mov_l_ld(4, 3); at(1, TBUF, 0); a.push_l(5)                        # the energy of the shifted window moves on by one step: + the new end, - the old start
    a.mov_w_disp(2 * M, 1, 0); mulxs(0, 0); a.mov_l_rr(3, 5); a.add_l_rr(0, 5); a.mov_w_ld(1, 0); mulxs(0, 0); a.sub_l(0, 5); a.mov_l_st(5, 4)
    a.pop_l(5); a.mov_l_from_abs(TE0, 0); a.add_l_rr(0, 3); a.bsr16('tn_nsdf')
    a.mov_w_from_abs(TL, 2); at(1, TNS, 2); a.mov_w_st(0, 1)
    a.add_w_imm(1, 2); a.mov_w_to_abs(2, TL); a.cmp_w_imm(MAXL + 1, 2); a.bcc('tn_a4'); a.dec_b('r6h'); a.bne16('tn_a1'); a.rts()
    a.label('tn_a4'); state(S_PICK); a.rts()

    a.label('tn_s_pick')                                                 # r2 = lag, er1 -> n(lag)
    a.mov_l_imm(TNS + 2, 1); a.mov_w_imm(1, 2)
    a.label('tn_b1'); a.mov_w_ld(1, 0); a.beq('tn_b2'); a.adds1(1); a.adds1(1); a.adds1(2); a.cmp_w_imm(MAXL, 2); a.bls('tn_b1')
    a.label('tn_b2'); a.cmp_w_imm(MAXL - 2, 2); a.bcc16('tn_none')
    a.mov_l_rr(1, 3); a.sub_w_rr(4, 4)                                   # r4 = the best from here on
    a.label('tn_b3'); ldinc_w(3, 0); a.cmp_w_rr(4, 0); a.bls('tn_b4'); a.mov_w_rr(0, 4)
    a.label('tn_b4'); a.cmp_l_imm(TNS + 2 * MAXL, 3); a.bcs('tn_b3')
    a.cmp_w_imm(0x5000, 4); a.bcs16('tn_none'); a.mov_w_imm(13, 0); a.mulxu_w(0, 4); a.shr32(4, 4)
    a.label('tn_b5'); a.cmp_w_imm(MAXL, 2); a.bcc('tn_b6'); a.mov_w_ld(1, 0); a.cmp_w_rr(4, 0); a.bcc('tn_b6'); a.adds1(1); a.adds1(1); a.adds1(2); a.bra('tn_b5')
    a.label('tn_b6'); a.cmp_w_imm(MAXL - 1, 2); a.bcc('tn_b7'); a.mov_w_ld(1, 0); a.mov_w_disp(2, 1, 3); a.cmp_w_rr(0, 3); a.bls('tn_b7')
    a.adds1(1); a.adds1(1); a.adds1(2); a.bra('tn_b6')
    a.label('tn_b7'); a.cmp_w_imm(4, 2); a.bcs16('tn_none'); a.cmp_w_imm(MAXL - 1, 2); a.bcc16('tn_none')
    a.mov_w_to_abs(2, TL); setb(TK, 0); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, TTAU); state(S_FINE); a.rts()

    a.label('tn_full')                                                   # r0 = lag -> r0 = n over all 320
    at(2, TBUF, 0); a.push_l(2); a.mov_l_imm(TBUF, 1); a.bsr16('tn_mac2'); a.pop_l(1); a.push_l(5); a.mov_l_rr(1, 2); a.bsr16('tn_mac2')
    a.mov_l_from_abs(TE1, 3); a.add_l_rr(5, 3); a.pop_l(5); a.bra16('tn_nsdf')
    a.label('tn_s_fine')                                                 # one multiple of the period a pass
    a.mov_w_from_abs(TL, 6); a.mov_w_rr(6, 0); a.mov_b_from_abs(TK, 'r1l'); a.beq('tn_f2')
    a.label('tn_f1'); a.shlr_w(0); a.dec_b('r1l'); a.bne('tn_f1')
    a.label('tn_f2'); [a.shlr_w(0) for _ in range(5)]; a.bne('tn_f3'); a.mov_w_imm(1, 0)
    a.label('tn_f3'); a.mov_w_to_abs(0, THW); setb(TTRY, 4)
    a.label('tn_f4')                                                     # r6 = lag
    a.mov_w_from_abs(THW, 0); a.cmp_w_rr(0, 6); a.bls16('tn_fend'); a.add_w_rr(6, 0); a.cmp_w_imm(MAXL, 0); a.bcc16('tn_fend')
    a.bsr16('tn_full'); a.mov_w_to_abs(0, TNC)
    a.mov_w_rr(6, 0); a.bsr16('tn_full'); a.mov_w_to_abs(0, TNB)
    a.mov_w_rr(6, 0); a.mov_w_from_abs(THW, 1); a.sub_w_rr(1, 0); a.bsr16('tn_full'); a.mov_w_to_abs(0, TNA)
    a.mov_b_from_abs(TTRY, 'r2l'); a.dec_b('r2l'); a.mov_b_to_abs('r2l', TTRY); a.beq('tn_f7')
    a.mov_w_from_abs(TNB, 1); a.mov_w_from_abs(TNC, 2)                   # r0 = n(L - h), r1 = n(L), r2 = n(L + h)
    a.cmp_w_rr(1, 0); a.bls('tn_f5'); a.cmp_w_rr(2, 0); a.bcs('tn_f5'); a.add_w_imm(0xFFFF, 6); a.bra16('tn_f4')
    a.label('tn_f5'); a.cmp_w_rr(1, 2); a.bls('tn_f7'); a.cmp_w_rr(0, 2); a.bls('tn_f7'); a.add_w_imm(1, 6); a.bra16('tn_f4')
    a.label('tn_f7')
    a.mov_w_from_abs(TNB, 1); a.mov_w_from_abs(TTAU, 0); a.beq('tn_f8'); a.cmp_w_imm(0x4000, 1); a.bcs16('tn_fend')
    a.label('tn_f8')
    a.extu_l(1); a.add_l_rr(1, 1); a.mov_w_from_abs(TNA, 0); a.extu_l(0); a.sub_l(0, 1); a.mov_w_from_abs(TNC, 2); a.extu_l(2); a.sub_l(2, 1)   # er1 = 2b - a - c
    a.mov_l_rr(1, 1); a.ble16('tn_fend')
    a.mov_l_rr(2, 3); a.sub_l(0, 3); a.mov_l_rr(3, 4); a.bpl('tn_f9'); a.sub_l(4, 4); a.sub_l(3, 4)                      # er3 = c - a, er4 = |c - a|
    a.label('tn_f9'); a.mov_w_from_abs(THW, 5); a.mov_w_rr(5, 0); a.mulxu_w(0, 4); a.shl32(4, 7); a.shl32(5, 8)          # er4 = num, r5 = 256 h
    a.mov_w_rr(9, 9); a.bne('tn_fa'); a.cmp_w_rr(1, 12); a.bcc('tn_fa')                                                  # (too flat to divide: the limit)
    a.divxu_w(1, 4); a.cmp_w_rr(5, 4); a.bcc('tn_fa'); a.mov_w_rr(4, 5)
    a.label('tn_fa'); a.mov_b_rr('r6l', 'r0h'); a.mov_b_imm(0, 'r0l'); a.mov_l_rr(3, 3); a.bgt('tn_fb'); a.sub_w_rr(5, 0); a.bra('tn_fc')
    a.label('tn_fb'); a.add_w_rr(5, 0)
    a.label('tn_fc'); a.mov_w_to_abs(0, TTAU)
    a.mov_b_from_abs(TK, 'r1l'); a.mov_b_to_abs('r1l', TNEWK); a.inc_b('r1l'); a.mov_b_to_abs('r1l', TK)
    a.extu_l(0); a.add_l_imm(64, 0); a.shr32(0, 7); a.mov_w_to_abs(0, TL); a.cmp_w_imm(MAXL - 2, 0); a.bcc('tn_fend'); a.rts()
    a.label('tn_fend'); a.mov_w_from_abs(TTAU, 0); a.beq16('tn_none'); state(S_DONE); a.rts()

    a.label('tn_lg')                                                     # r0 -> r0 = 4800 log2 (mod 65536); uses er1-er3
    a.mov_b_imm(15, 'r1l'); a.mov_w_rr(0, 0)
    a.label('tn_l1'); a.bmi('tn_l2'); a.dec_b('r1l'); a.shll_w(0); a.bra('tn_l1')
    a.label('tn_l2'); a.extu_w(1); a.mov_w_imm(4800, 2); a.mulxu_w(2, 1)                                                 # (bmi looks at the shift's sign flag)
    a.mov_b_rr('r0h', 'r2l'); a.and_b_imm(0x7F, 'r2l'); a.extu_w(2); a.extu_l(2); a.add_l_rr(2, 2); a.mov_l_imm('tn_lgt', 3)
    a.add_l_rr(2, 3); ldinc_w(3, 2); a.mov_w_ld(3, 3); a.sub_w_rr(2, 3); a.extu_w(0); a.mulxu_w(3, 0); a.shr32(0, 8)
    a.add_w_rr(2, 0); a.add_w_imm(4, 0); [a.shlr_w(0) for _ in range(3)]; a.add_w_rr(1, 0); a.rts()

    a.label('tn_s_done')
    a.mov_b_from_abs(TA4, 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0); a.mov_l_imm('tn_ktab', 1); a.add_l_rr(0, 1)
    a.mov_w_ld(1, 6); a.mov_w_imm(VBASE[44100], 5)                       # r6 = the constant for A4 at this sample rate
    a.mov_b_from_abs(G.SONG_44K, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('tn_d1'); a.add_w_imm(K32, 6); a.mov_w_imm(VBASE[32000], 5)
    a.label('tn_d1')
    a.mov_w_from_abs(G.VARI_PM, 0); a.beq('tn_d2'); a.cmp_w_imm(1000, 0); a.beq('tn_d2')                                 # VARI: from the clock's own period
    a.mov_w_from_abs(0x403310, 0); a.beq('tn_d2'); a.push_w(0); a.mov_w_rr(5, 0); a.bsr16('tn_lg'); a.add_w_rr(0, 6); a.pop_w(0); a.bsr16('tn_lg'); a.sub_w_rr(0, 6)
    a.label('tn_d2')
    a.mov_w_from_abs(TTAU, 0); a.bsr16('tn_lg'); a.sub_w_rr(0, 6)
    a.mov_b_from_abs(TNEWK, 'r0l'); a.beq('tn_d4'); a.label('tn_d3'); a.add_w_imm(4800, 6); a.dec_b('r0l'); a.bne('tn_d3')
    a.label('tn_d4'); a.mov_w_to_abs(6, TV); a.mov_w_from_abs(TSEEN, 0); a.add_w_imm(1, 0); a.mov_w_to_abs(0, TSEEN)
    # ---- steady it: half way to the new value; another note only when it comes twice ----
    def dist(to):                                                        # r0 = r6 - @to, r1 = |r0|
        a.mov_w_rr(6, 0); a.mov_w_from_abs(to, 1); a.sub_w_rr(1, 0); a.mov_w_rr(0, 1); p = uniq('p'); a.mov_w_rr(1, 1); a.bpl(p); neg_w(1); a.label(p)
    a.mov_b_from_abs(THAVE, 'r0l'); a.beq('tn_d5'); dist(TSV); a.cmp_w_imm(200, 1); a.bhi('tn_d5')
    shar_w(0); a.mov_w_from_abs(TSV, 1); a.add_w_rr(1, 0); a.mov_w_to_abs(0, TSV); a.bra('tn_d6')
    a.label('tn_d5'); dist(TCV); a.mov_w_to_abs(6, TCV); a.cmp_w_imm(100, 1); a.bhi16('tn_wait2')
    a.mov_w_to_abs(6, TSV); setb(THAVE, 1)
    a.label('tn_d6'); a.mov_w_to_abs(6, TCV); a.jsr('now_ms0'); a.mov_l_to_abs(0, TT)
    a.mov_w_from_abs(TSV, 0); a.add_w_imm(200, 0); a.extu_l(0); a.mov_w_imm(400, 1); a.divxu_w(1, 0); a.mov_w_rr(0, 2)   # r2 = MIDI note
    a.mulxu_w(1, 0); a.mov_w_from_abs(TSV, 1); a.sub_w_rr(0, 1); a.mov_w_to_abs(1, TCENT)
    a.mov_b_imm(12, 'r0l'); a.divxu_b('r0l', 2); a.mov_b_to_abs('r2h', TNOTE); a.mov_b_to_abs('r2l', TOCT)
    a.bra('tn_shown')
    a.label('tn_none')                                                   # nothing to hear: the last note stays for 1.5 s; without one the levels go on
    a.mov_b_from_abs(THAVE, 'r0l'); a.beq('tn_shown'); a.jsr('now_ms0'); a.mov_l_from_abs(TT, 1); a.sub_l(1, 0); a.cmp_l_imm(1500, 0); a.bcs('tn_wait2')
    setb(THAVE, 0); setb(TNOTE, 0xFF); a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, TCV)
    a.label('tn_shown'); a.jsr('draw')
    a.label('tn_wait2'); state(S_CLOCK); a.rts()

    # ================= keys (r5 = key; dial = LEFT / RIGHT) =================
    a.label('tn_key')
    a.mov_b_from_abs(TA4, 'r0l')
    a.cmp_w_imm(G.K_LEFT, 5); a.bne('tn_k1'); a.mov_b_rr('r0l', 'r0l'); a.beq('tn_k3'); a.dec_b('r0l'); a.bra('tn_k2')
    a.label('tn_k1'); a.cmp_w_imm(G.K_RIGHT, 5); a.bne('tn_k4'); a.cmp_b_imm(A4_HI - A4_LO, 'r0l'); a.bcc('tn_k3'); a.inc_b('r0l')
    a.label('tn_k2'); a.mov_b_to_abs('r0l', TA4); setb(THAVE, 0)
    a.label('tn_k3'); a.jmp('redraw')
    a.label('tn_k4'); a.jmp('k_other')

    # ================= the page =================
    D = gfxlib.Draw(a, G.GMODE); TXT = _v + 0x44                         # 17 bytes for numbers
    a.label('tn_draw')                                                   # (from draw: er2 / er3 are on the stack, the picture is empty)
    a.mov_b_from_abs(TERR, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne16('tn_xe')
    #                                                     # two rows: the 14 meters while PWORD[0] was sent, two rows: PWORD[1]
    D.text(1, 1, 's_tnerr', 'font_tiny'); D.text(68, 1, 's_tnexit', 'font_tiny')
    a.push_l(4); a.push_l(5); a.mov_l_imm(TPRB, 5); a.mov_w_imm(8 << 8, 4)                                              # r4h = y, r4l = x
    a.label('tn_e1'); a.mov_l_rr(5, 3); a.mov_l_imm(TXT, 1); a.bsr16('tn_hex4'); a.mov_w_rr(4, 1); D.text_at_r1(TXT, 'font_tiny')
    a.adds1(5); a.adds1(5); a.add_b_imm(18, 'r4l'); a.cmp_b_imm(7 * 18, 'r4l'); a.bne('tn_e1')
    a.mov_b_imm(0, 'r4l'); a.add_b_imm(6, 'r4h'); a.cmp_b_imm(32, 'r4h'); a.bne('tn_e1'); a.pop_l(5); a.pop_l(4)
    a.jmp('d_flush')
    a.label('tn_xe')
    a.mov_b_from_abs(TA4, 'r0l'); a.extu_w(0); a.add_w_imm(A4_LO, 0); a.mov_l_imm(TXT, 3); a.bsr16('tn_num3'); D.text(101, 1, 's_tna4', 'font_tiny'); D.text(109, 1, TXT, 'font_tiny')
    a.mov_w_from_abs(G.VARI_PM, 0); a.beq('tn_x0'); a.cmp_w_imm(1000, 0); a.beq('tn_x0'); D.text(109, 8, 's_tnvari', 'font_tiny')
    a.label('tn_x0')
    a.mov_b_from_abs(TERR, 'r0l'); a.beq('tn_x1'); D.text(19, 8, 's_tnerr'); D.text(38, 20, 's_tnexit', 'font_tiny'); a.jmp('d_flush')
    a.label('tn_hex4')                                                   # 2 bytes @er3 -> 4 digits @er1
    a.push_l(4); a.mov_b_imm(2, 'r4l'); a.label('tn_h1'); a.mov_b_ldinc(3, 'r0l'); a.push_l(3); a.jsr('hex2'); a.pop_l(3); a.dec_b('r4l'); a.bne('tn_h1')
    a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1); a.pop_l(4); a.rts()
    a.label('tn_x1'); a.mov_b_from_abs(THAVE, 'r0l'); a.bne16('tn_x2')
    D.text(25, 5, 's_tnplay'); D.text(39, 16, 's_tnmute', 'font_tiny')
    # v2.32: where does the sound get lost? The input as Roland's level meter has it (L, R), and the peak the tuner found in its samples
    D.text(1, 26, 's_tnin', 'font_tiny'); D.text(77, 26, 's_tnhrd', 'font_tiny')
    for x, var in ((13, INPUT_L), (33, INPUT_R), (105, TPK)):
        a.mov_l_imm(var, 3); a.mov_l_imm(TXT, 1); a.bsr16('tn_hex4'); D.text(x, 26, TXT, 'font_tiny')
    a.jmp('d_flush')
    a.label('tn_x2')                                                     # ---- the letter over the centre mark ----
    a.mov_b_from_abs(TNOTE, 'r0l'); a.extu_w(0); a.extu_l(0); a.shll_l2(0); a.mov_l_imm('tn_lets', 1); a.add_l_rr(1, 0); a.mov_l_ld(0, 0)
    a.mov_b_imm(57, 'r1l'); a.mov_b_imm(1, 'r1h'); a.bsr16('gfx_bitmap')
    a.mov_b_from_abs(TNOTE, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('tn_shp', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l'); a.beq('tn_x3')
    D.bitmap(75, 1, 'tn_sharp')
    a.label('tn_x3')
    a.mov_b_from_abs(TOCT, 'r0l'); a.add_b_imm(ord('0') - 1, 'r0l'); a.mov_b_to_abs('r0l', TXT); setb(TXT + 1, 0); D.text(76, 17, TXT, 'font_tiny')
    # ---- cents: r6 = the rounded number, -50..50 ----
    a.push_l(6)
    a.mov_w_from_abs(TCENT, 6); a.add_w_imm(2, 6); shar_w(6); shar_w(6)
    a.mov_w_rr(6, 0); a.mov_b_imm(ord('+'), 'r1l'); a.mov_w_rr(0, 0); a.beq('tn_x4'); a.bpl('tn_x5'); neg_w(0); a.mov_b_imm(ord('-'), 'r1l'); a.bra('tn_x5')
    a.label('tn_x4'); a.mov_b_imm(ord(' '), 'r1l')
    a.label('tn_x5'); a.mov_b_to_abs('r1l', TXT); a.mov_l_imm(TXT + 1, 3); a.bsr16('tn_num2'); D.text(3, 2, TXT)
    a.mov_w_rr(6, 0); a.add_w_imm(3, 0); a.cmp_w_imm(6, 0); a.bls('tn_xin')                                              # -3..3 = in tune
    a.mov_w_rr(6, 6); a.bpl('tn_xsh'); D.text(4, 13, 's_tnflat', 'font_tiny'); a.bra16('tn_xsc')
    a.label('tn_xsh'); D.text(105, 15, 's_tnsharp', 'font_tiny'); a.bra16('tn_xsc')
    a.label('tn_xin'); D.mode(gfxlib.M_INV); D.fill(54, 0, 21, 23); D.mode(gfxlib.M_SET)
    a.label('tn_xsc')                                                    # ---- the scale: a tick per 10 cents, 1 px per cent ----
    D.fill(14, 31, 101, 1)
    for c in range(-50, 51, 10): D.fill(64 + c, 29 if c else 25, 1, 2 if c else 6)
    a.mov_b_imm(62, 'r1l'); a.add_b_rr('r6l', 'r1l'); a.mov_b_imm(24, 'r1h'); a.mov_b_imm(5, 'r2l'); a.mov_b_imm(5, 'r2h'); a.bsr16('gfx_fill')
    a.pop_l(6); a.jmp('d_flush')
    a.label('tn_num3')                                                   # r0 (< 1000) -> 3 digits at er3; uses r0, r1
    a.extu_l(0); a.mov_w_imm(100, 1); a.divxu_w(1, 0); a.add_b_imm(ord('0'), 'r0l'); a.mov_b_st('r0l', 3); a.adds1(3); a.mov_w_rr(8, 0)
    a.label('tn_num2')
    a.mov_b_imm(10, 'r1h'); a.divxu_b('r1h', 0); a.add_b_imm(ord('0'), 'r0l'); a.add_b_imm(ord('0'), 'r0h'); a.mov_b_st('r0l', 3); a.mov_b_st_disp('r0h', 1, 3)
    a.mov_b_imm(0, 'r0l'); a.mov_b_st_disp('r0l', 2, 3); a.rts()

    # ================= tables =================
    a.align2(); a.label('tn_states')
    for l in ('fill', 'clock', 'read', 'prep', 'acf', 'pick', 'fine', 'done'): a.dc_l('tn_s_' + l)
    a.label('tn_lets')
    for n in NOTES: a.dc_l('tn_g' + n[0])
    a.label('tn_lgt'); a.raw(b''.join(v.to_bytes(2, 'big') for v in LGT))
    a.label('tn_ktab'); a.raw(b''.join(kconst(f).to_bytes(2, 'big') for f in range(A4_LO, A4_HI + 1)))
    a.label('tn_ptab')
    a.raw(bytes(v for x in PROBE for v in x)); a.label('tn_dtab')
    for w, v in tundsp.DSP0_PATCH: a.dc_l(SHADOW0 + 4 * w); a.dc_l(tundsp.host_long(v))
    a.label('tn_gains'); a.raw(bytes(GAINS)); a.label('tn_shp'); a.raw(bytes(len(n) > 1 for n in NOTES))
    for n in 'ABCDEFG': a.label('tn_g' + n); a.raw(gfxlib.bitmap(big(n)))
    a.label('tn_sharp'); a.raw(gfxlib.bitmap(big('#', 2)))
    for l, s in (('s_tna4', 'A='), ('s_tnvari', 'VARI'), ('s_tnerr', 'NO DSP READBACK'), ('s_tnexit', 'EXIT = BACK'), ('s_tnplay', 'PLAY A STRING'), ('s_tnin', 'IN'), ('s_tnhrd', 'TUNER'),
                 ('s_tnmute', 'OUTPUTS MUTED'), ('s_tnflat', 'FLAT'), ('s_tnsharp', 'SHARP')): a.label(l); a.string(s)
    a.align2()
    return a.assemble(), a.labels


INIT = [(TPK, 0), (TPK + 1, 0), (TACT, 0), (TNOTE, 0xFF), (THAVE, 0), (TA4, 440 - A4_LO)]


def apply(img, G, main):
    for w, v in tundsp.DSP0_ROM.items(): o = 0x51FE2 + 3 * w; assert img[o + 2] << 16 | img[o + 1] << 8 | img[o] == v, 'DSP0 word %03X' % w
    blob, labels = code(G, main); o = BASE - 0x100000
    assert len(blob) <= ROOM and not any(img[o:o + ROOM]), 'tuner code area (%d bytes)' % len(blob)
    img[o:o + len(blob)] = blob
    tab = keysdsp.rom_table(PROG); o = DSP_AT - 0x100000
    assert BASE + ROOM <= DSP_AT and not any(img[o:o + len(tab)]), 'tuner DSP table'
    img[o:o + len(tab)] = tab
    return len(blob), labels
