"""Effect files (.RFX, made by rfx.py on a PC) in the SP-808: the ones in the disk's main folder follow VOICE in MFX > FX CHAIN > ENGINE, by the name
inside the file. Without such a file the row ends at VOICE as before and nothing else shows. The effect sits where SLOT 1 is, SLOT 1 LEVEL is its level.

pick   ENGINE was moved past VOICE: look for the file in the root directory, read it (one cluster holds any of them), check each word, build the
       program in RAM. A file that can't be used lets the sound through and its row says why.
load   the program into DSP1, as the MFX one; Roland's own words at 00-39 stay and fade it in. Before it, for 10 ms, a program that only writes 0 into i[20]:
       cells move on by one each sample, so that wipes them all. A level follower or a slow filter would start from what the last effect left there.
A file is only ever in RAM: KEYS, the tuner, ENGINE or the power switch take it out again. It can't jump, can't reach the mixer, delay memory or host port:
the rules are rfx.check's, one look at each word.
"""
import esp, rfx
E = esp.encode
BASE = 0x20                                                     # the file's cells 10.. sit at i[20]..i[CF] (Roland's fixed words keep below)
MAXF = 16
IO_IN, IO_OUT = (0x12, 0x18), (0x13, 0x19)                      # the FX insert, in Roland's fixed words
DIRB, FILB, TABB, CLRB = 0x5E0000, 0x5E4000, 0x5E5000, 0x5E6000 # the file code's buffer: 32 directory sectors, the file, the program as the loader wants it, one that only wipes
DATA = 0x40F426
NO_RFX, TOO_BIG, DAMAGED, NOT_OK, NO_READ = range(5)
ERRS = ['NOT AN RFX', 'TOO BIG', 'DAMAGED', 'NOT ALLOWED', 'CANT READ']


def adapter():
    """-> the words before the file's, after it, and after none (sound straight through). The two with 64 (= 1.0) are the level"""
    i, o = BASE, BASE + 4
    pre = [E(0x04, IO_IN[0], 6, 64), E(0x14, IO_IN[1], 6, 64), 0, 0, E(0x58, i, 7, 0), E(0x5C, i + 2, 7, 0)]
    post = lambda m: [E(0x04, m, 6, 64), E(0x14, m + 2, 6, 64), 0, 0, E(0x58, IO_OUT[0], 7, 0), E(0x5C, IO_OUT[1], 7, 0)]
    return pre, post(o), post(i)


def wiper(): return ((0x3C, E(0x04, 1, 7, 0)), (0x3F, E(0x58, BASE, 7, 0)))      # A = 0; 3 words later A -> i[20]


def model(ws):
    """what the SP-808 should build from a file's words ([] = a refused one): ({word: value}, the two level words)"""
    pre, post, thru = adapter(); prog, t, lev = {}, 0x3C, []
    seq = [(w, 0) for w in pre] + [(w + (BASE - rfx.LOC << 10) if w and (w >> 16) & 0x7C != 0x34 and (w >> 10) & 0xFF >= rfx.LOC else w, 0) for w in ws]
    for w, l in seq + [(w, k < 2) for k, w in enumerate(post if ws else thru)]:
        if 0xF0 <= t < 0x100 and not (t == 0xF0 and (w >> 16) & 0x7C == 0x34): t = 0x100      # F1-FF: the loader's own jump lands there; the low half stays with its multiply
        prog[t] = w
        if l: lev.append(t)
        t += 1
    return prog, lev


def code(a, G, set_byte, wait_ms, fx):
    """fx = RAM: on, count, ready, lim (bytes), lev (2 words), clus, left, t (words), size (long), name (13 bytes)"""
    B = G.__getitem__
    lb = lambda n: a.label('ff_' + n)
    def err(n): a.mov_b_imm(n, 'r1l'); a.bra16('ff_err')

    lb('pick')                                                  # r0l = 0: load what MON says now; 1 = nothing changes
    for r in range(2, 7): a.push_l(r)
    for v in ('MSTATE', 'LRUN', 'KACTIVE', 'CH_PLAY'): a.mov_b_from_abs(B(v), 'r0l'); a.bne16('ff_busy')
    a.mov_b_from_abs(B('DISK_STATE'), 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne16('ff_none')
    a.mov_w_from_abs(B('CUR_SCREEN'), 0); a.cmp_w_imm(B('SCREEN'), 0); a.bne16('ff_back')
    # ---- the directory
    a.mov_l_from_abs(DATA + 22, 3); a.mov_l_from_abs(DATA + 28, 4); a.sub_l(3, 4); a.beq16('ff_none'); a.cmp_l_imm(33, 4); a.bcs('ff_d1'); a.mov_l_imm(32, 4)
    lb('d1'); a.mov_l_imm(DIRB, 2); a.bsr16('ff_read'); a.bne16('ff_none')
    lb('again')
    a.mov_b_from_abs(B('MON'), 'r6l'); a.add_b_imm(-3, 'r6l'); a.mov_b_imm(0, 'r6h')                # r6l = which one, r6h = how many so far
    a.mov_l_imm(DIRB, 2); a.mov_w_rr(4, 5); [a.shll_w(5) for _ in range(4)]                       # 16 entries a sector
    lb('e'); a.mov_b_ld(2, 'r0l'); a.beq16('ff_ee'); a.cmp_b_imm(0xE5, 'r0l'); a.beq16('ff_en')
    a.mov_b_ld_disp(11, 2, 'r0l'); a.and_b_imm(0x18, 'r0l'); a.bne16('ff_en')                     # a folder, the disk's name, a part of a long name
    a.mov_l_ld_disp(8, 2, 0)
    a.shr32(0, 8); a.cmp_l_imm(int.from_bytes(b'RFX', 'big'), 0); a.bne16('ff_en')                # ("RFX" + the attribute byte)
    a.cmp_b_rr('r6l', 'r6h'); a.bne('ff_ec')
    a.mov_b_ld_disp(27, 2, 'r0h'); a.mov_b_ld_disp(26, 2, 'r0l'); a.mov_w_to_abs(0, fx['clus'])
    for k in range(4): a.mov_b_ld_disp(31 - k, 2, 'r0l'); a.mov_b_to_abs('r0l', fx['size'] + k)
    lb('ec'); a.inc_b('r6h'); a.cmp_b_imm(MAXF, 'r6h'); a.bcc('ff_ee')
    lb('en'); a.add_l_imm(32, 2); a.dec_w1(5); a.bne16('ff_e')
    lb('ee'); a.mov_b_to_abs('r6h', fx['count'])
    a.cmp_b_rr('r6h', 'r6l'); a.bcs16('ff_file')                                                  # there is such a one
    a.mov_b_rr('r6h', 'r6h'); a.beq16('ff_none')
    a.add_b_imm(2, 'r6h'); a.mov_b_to_abs('r6h', B('MON')); a.mov_b_from_abs(B('MPREV'), 'r0l'); a.cmp_b_rr('r6h', 'r0l'); a.beq16('ff_same'); a.bra16('ff_again')      # past the last: the last
    lb('none'); set_byte(fx['count'], 0); a.mov_b_from_abs(B('MPREV'), 'r0l'); a.cmp_b_imm(3, 'r0l'); a.bcs('ff_n1'); a.mov_b_imm(2, 'r0l')
    a.mov_b_to_abs('r0l', B('MON')); a.mov_b_imm(0, 'r0l'); a.bra16('ff_x')                       # the disk with the file is gone: VOICE, where the row ends now
    lb('n1'); a.mov_b_to_abs('r0l', B('MON')); a.bra16('ff_same')
    lb('busy'); a.mov_b_from_abs(fx['count'], 'r0l'); a.beq('ff_back'); set_byte(B('MSG'), 10)     # STOP PLAYING FIRST: only said to who has such files
    lb('back'); a.mov_b_from_abs(B('MPREV'), 'r0l'); a.mov_b_to_abs('r0l', B('MON'))
    lb('same'); a.mov_b_imm(1, 'r0l')
    lb('x')
    for r in range(6, 1, -1): a.pop_l(r)
    a.mov_b_rr('r0l', 'r0l'); a.rts()

    # ---- the file
    lb('file')
    a.mov_l_imm(FILB, 1); a.mov_w_imm(rfx.HEAD // 2, 2); a.mov_w_imm(0, 0)
    lb('z0'); a.mov_w_st(0, 1); a.adds2(1); a.dec_w1(2); a.bne('ff_z0')
    a.mov_l_from_abs(fx['size'], 4); a.cmp_l_imm(rfx.HEAD, 4); a.bcc('ff_s1'); err(NO_RFX)
    lb('s1'); a.cmp_l_imm(rfx.HEAD + 4 * rfx.WORDS + 1, 4); a.bcs('ff_s2'); err(TOO_BIG)
    lb('s2'); a.add_l_imm(511, 4); a.shr32(4, 9)
    a.mov_w_from_abs(fx['clus'], 3); a.extu_l(3); a.cmp_l_imm(2, 3); a.bcc('ff_s3'); err(NO_READ)
    lb('s3'); a.sub_l_imm(2, 3); a.shl32(3, 6); a.mov_l_from_abs(DATA + 28, 0); a.add_l_rr(0, 3)
    a.mov_l_imm(FILB, 2); a.bsr16('ff_read'); a.beq('ff_s4'); err(NO_READ)
    lb('s4')
    a.mov_l_from_abs(FILB, 0); a.cmp_l_imm(int.from_bytes(rfx.MAGIC, 'big'), 0); a.bne('ff_s5'); a.mov_b_from_abs(FILB + 4, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('ff_s6')
    lb('s5'); err(NO_RFX)
    lb('s6'); a.mov_w_from_abs(FILB + 6, 4); a.cmp_w_imm(rfx.WORDS + 1, 4); a.bcc('ff_s7'); a.mov_w_from_abs(FILB + 8, 0); a.cmp_w_imm(rfx.CELLS + 1, 0); a.bcc('ff_s7')
    a.add_b_imm(rfx.LOC, 'r0l'); a.mov_b_to_abs('r0l', fx['lim']); a.mov_w_from_abs(FILB + 10, 0); a.beq('ff_s8')
    lb('s7'); err(TOO_BIG)
    lb('s8'); a.mov_w_rr(4, 4); a.beq('ff_dam'); a.extu_l(4); a.shll_l2(4); a.add_l_imm(rfx.HEAD, 4); a.mov_l_from_abs(fx['size'], 0); a.cmp_l_rr(0, 4); a.bne('ff_dam')
    a.mov_l_imm(0xFFFFFFFF, 0); a.mov_l_imm(FILB, 2); a.mov_w_imm(44, 3); a.bsr16('ff_crc')        # the checksum
    a.mov_l_imm(FILB + rfx.HEAD, 2); a.mov_w_rr(4, 3); a.add_w_imm(-rfx.HEAD & 0xFFFF, 3); a.bsr16('ff_crc')
    a.mov_l_from_abs(FILB + 44, 1); a.add_l_rr(0, 1); a.cmp_l_imm(0xFFFFFFFF, 1); a.beq('ff_s9')   # (ours is not turned over: both add up to all ones)
    lb('dam'); err(DAMAGED)
    lb('s9'); a.mov_w_from_abs(FILB + 6, 0); a.mov_w_to_abs(0, fx['left'])
    a.bsr16('ff_begin'); a.mov_l_imm(FILB + rfx.HEAD, 3)
    # ---- each word: b0 b1 b2 b3 -> r0h, r1h, r2h, r2l (op << 0 | mem's top 2, mem's low 6 | shift, factor)
    lb('w'); a.mov_b_ldinc(3, 'r0h'); a.mov_b_ldinc(3, 'r1h'); a.mov_b_ldinc(3, 'r2h'); a.mov_b_ldinc(3, 'r2l')
    a.mov_b_rr('r0h', 'r0h'); a.bne16('ff_wbad'); a.btst_imm(7, 'r1h'); a.bne16('ff_wbad')    # delay memory
    a.mov_b_rr('r1h', 'r0l'); a.or_b_rr('r2h', 'r0l'); a.or_b_rr('r2l', 'r0l'); a.beq16('ff_wput')
    a.mov_b_rr('r1h', 'r4h'); a.and_b_imm(3, 'r4h'); a.mov_b_rr('r2h', 'r4l')
    a.mov_w_rr(4, 0); a.shlr_w(0); a.shlr_w(0); a.mov_b_rr('r0l', 'r4l')                          # r4l = memory cell
    a.mov_b_rr('r1h', 'r0l'); a.and_b_imm(0x7C, 'r0l'); a.cmp_b_imm(0x34, 'r0l'); a.bne('ff_w3')
    a.cmp_b_imm(0xA0, 'r4l'); a.bcs16('ff_wbad'); a.cmp_b_imm(0xA6, 'r4l'); a.bcs16('ff_wput')
    a.mov_b_rr('r4l', 'r0l'); a.and_b_imm(0xCF, 'r0l'); a.cmp_b_imm(0xC6, 'r0l'); a.beq16('ff_wput'); a.bra16('ff_wbad')
    lb('w3'); a.shlr_b('r0l'); a.shlr_b('r0l'); a.mov_b_imm(0, 'r0h'); a.extu_l(0); a.mov_l_imm('ff_ops', 5); a.add_l_rr(0, 5); a.mov_b_ld(5, 'r0h')      # 0 no, 1 own cells, 2 constants too, 3 = 30
    a.mov_b_rr('r0h', 'r0h'); a.beq16('ff_wbad')
    a.cmp_b_imm(3, 'r0h'); a.bne('ff_w4'); a.cmp_b_imm(0x60, 'r2l'); a.bcc16('ff_wbad'); a.btst_imm(2, 'r2l'); a.beq('ff_w4'); a.mov_b_imm(1, 'r0h')
    lb('w4'); a.cmp_b_imm(1, 'r0h'); a.beq('ff_w5'); a.mov_b_rr('r4l', 'r4l'); a.beq16('ff_wbad'); a.cmp_b_imm(5, 'r4l'); a.bcs16('ff_wput')
    lb('w5'); a.cmp_b_imm(rfx.LOC, 'r4l'); a.bcs16('ff_wbad'); a.mov_b_from_abs(fx['lim'], 'r0l'); a.cmp_b_rr('r0l', 'r4l'); a.bcc16('ff_wbad')
    a.mov_b_rr('r1h', 'r4h'); a.mov_b_rr('r2h', 'r4l'); a.add_w_imm(BASE - rfx.LOC << 2, 4); a.mov_b_rr('r4h', 'r1h'); a.mov_b_rr('r4l', 'r2h')
    lb('wput'); a.bsr16('ff_put')
    a.mov_w_from_abs(fx['left'], 0); a.dec_w1(0); a.mov_w_to_abs(0, fx['left']); a.bne16('ff_w')
    a.mov_l_imm('ff_post', 3); a.bsr16('ff_end')
    a.mov_l_imm(FILB + 16, 2); a.mov_l_imm(fx['name'], 3); a.mov_b_imm(12, 'r4l')                 # its name, as far as the row's letters go
    lb('nm'); a.mov_b_ldinc(2, 'r0l'); a.cmp_b_imm(0x61, 'r0l'); a.bcs('ff_nm1'); a.cmp_b_imm(0x7B, 'r0l'); a.bcc('ff_nm1'); a.add_b_imm(-32, 'r0l')
    lb('nm1'); a.cmp_b_imm(0x20, 'r0l'); a.beq('ff_nm3'); a.cmp_b_imm(0x2B, 'r0l'); a.bcs('ff_nm2'); a.cmp_b_imm(0x3A, 'r0l'); a.bcs('ff_nm3')
    a.cmp_b_imm(0x41, 'r0l'); a.bcs('ff_nm2'); a.cmp_b_imm(0x5B, 'r0l'); a.bcs('ff_nm3')
    lb('nm2'); a.mov_b_imm(ord('-'), 'r0l')
    lb('nm3'); a.mov_b_st('r0l', 3); a.adds1(3); a.dec_b('r4l'); a.bne('ff_nm')
    a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 3); a.bra('ff_done')
    lb('wbad'); a.mov_b_imm(NOT_OK, 'r1l')
    lb('err')                                                   # r1l = why: the name says so, the sound goes straight through
    a.extu_w(1); a.extu_l(1); a.shll_l2(1); a.mov_l_imm('ff_errs', 2); a.add_l_rr(1, 2); a.mov_l_ld(2, 2); a.mov_l_imm(fx['name'], 1)
    lb('en1'); a.mov_b_ldinc(2, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); a.mov_b_rr('r0l', 'r0l'); a.bne('ff_en1')
    a.bsr16('ff_begin'); a.mov_l_imm('ff_thru', 3); a.bsr16('ff_end')
    lb('done'); set_byte(fx['ready'], 1); a.mov_b_imm(0, 'r0l'); a.bra16('ff_x')

    lb('begin')                                                 # an empty program, then the words that bring the sound in
    a.mov_l_imm(TABB, 1); a.mov_w_imm((CLRB - TABB + (0x300 - 0x3C) * 3) // 2, 2); a.mov_w_imm(0, 0)      # (and the wiping one)
    lb('z1'); a.mov_w_st(0, 1); a.adds2(1); a.dec_w1(2); a.bne('ff_z1')
    for t, w in wiper():
        for k, x in enumerate(esp.dsp_to_rom(w).to_bytes(3, 'big')):
            if x: a.mov_b_imm(x, 'r0l'); a.mov_b_to_abs('r0l', CLRB + 3 * (t - 0x3C) + k)
    a.mov_l_imm(TABB, 6); a.mov_w_imm(0x3C, 0); a.mov_w_to_abs(0, fx['t'])
    a.mov_l_imm('ff_pre', 3); a.mov_b_imm(6, 'r4l'); a.bra('ff_six')
    lb('end')                                                   # the 6 words at er3 after it, the first two are the level
    a.bsr16('ff_one'); a.mov_w_to_abs(0, fx['lev']); a.bsr16('ff_one'); a.mov_w_to_abs(0, fx['lev'] + 2); a.mov_b_imm(4, 'r4l')
    lb('six'); a.bsr16('ff_one'); a.dec_b('r4l'); a.bne('ff_six'); a.rts()
    lb('one'); a.mov_b_ldinc(3, 'r1h'); a.mov_b_ldinc(3, 'r2h'); a.mov_b_ldinc(3, 'r2l')          # -> r0 = the word it went to
    lb('put')                                                   # r1h r2h r2l = a word, er6 = where; words F1-FF stay empty: the loader's own jump lands there
    a.mov_w_from_abs(fx['t'], 0); a.cmp_w_imm(0xF0, 0); a.bcs('ff_p2'); a.cmp_w_imm(0x100, 0); a.bcc('ff_p2')
    a.cmp_w_imm(0xF0, 0); a.bne('ff_p1'); a.mov_b_rr('r1h', 'r1l'); a.and_b_imm(0x7C, 'r1l'); a.cmp_b_imm(0x34, 'r1l'); a.beq('ff_p2')      # the low half of the multiply before it
    lb('p1'); a.adds2(6); a.adds1(6); a.inc_w1(0); a.cmp_w_imm(0x100, 0); a.bcs('ff_p1')
    lb('p2'); a.mov_b_st('r2l', 6); a.adds1(6); a.mov_b_st('r2h', 6); a.adds1(6); a.mov_b_st('r1h', 6); a.adds1(6)
    a.mov_w_rr(0, 1); a.inc_w1(1); a.mov_w_to_abs(1, fx['t']); a.rts()

    lb('crc'); a.mov_l_imm(0xEDB88320, 5)                       # er0 = CRC-32 so far over r3 bytes at er2; not turned over at the end; uses er1, er5
    lb('c1'); a.mov_b_ldinc(2, 'r1l'); a.xor_b_rr('r1l', 'r0l'); a.mov_b_imm(8, 'r1h')
    lb('c2'); a.shlr_l(0); a.bcc('ff_c3'); a.xor_w_rr(5, 0); a.xor_w_rr(13, 8)
    lb('c3'); a.dec_b('r1h'); a.bne('ff_c2'); a.dec_w1(3); a.bne('ff_c1'); a.rts()

    lb('read')                                                  # r4 sectors from er3 on to er2; Z = fine. Three tries, as the card check
    a.push_l(4); a.mov_b_imm(3, 'r4h')
    lb('r1'); a.push_l(2); a.mov_l_rr(3, 0); a.mov_b_rr('r4l', 'r1l'); a.jsr(B('VEC_READ')); a.adds4(7); a.jsr(0x106142)
    a.mov_b_from_abs(B('DISK_CMD'), 'r0l'); a.bne('ff_r2'); a.mov_w_from_abs(0x40101E, 0); a.beq('ff_r3')
    lb('r2'); a.dec_b('r4h'); a.bne('ff_r1'); a.mov_b_imm(1, 'r0l')
    lb('r3'); a.pop_l(4); a.mov_b_rr('r0l', 'r0l'); a.rts()

    # ---- into the DSP
    lb('load')
    a.mov_b_from_abs(fx['ready'], 'r0l'); a.bne('ff_l0')
    lb('off'); set_byte(fx['on'], 1); set_byte(B('MON'), 0); a.bra16('mfx_off')                   # its program is not in RAM any more: Roland's effect instead
    lb('l0'); set_byte(fx['ready'], 0)
    for w in B('FX_MUTE_WORDS'): a.mov_w_imm(0xF800, 8); a.mov_w_imm(0x1000 | (w << 2), 0); a.jsr('own_coef')
    wait_ms(15)
    for src in (CLRB, TABB):
        a.mov_l_imm(src, 0); a.push_l(0); a.mov_w_imm(0x300 - 0x3C, 1); a.mov_w_imm(0x3C, 8); a.mov_w_imm(1, 0); a.jsr('own_load'); a.adds4(7)
        if src == CLRB: wait_ms(10)                             # 441 samples for 176 cells
    a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, B('FX_CUR'))
    set_byte(fx['on'], 1)
    for v in ('MLOADED', 'KLOADED', 'VLOADED'): set_byte(B(v), 0)
    a.push_l(2); a.mov_w_imm(0x1000 | (0x3C << 2), 2)           # the last program's delay memory off
    lb('l1'); a.mov_l_imm(0, 1); a.mov_w_rr(2, 0); a.push_l(2); a.jsr('own_eram'); a.pop_l(2); a.add_w_imm(5 << 2, 2); a.cmp_w_imm(0x1000 | (0x2F0 << 2), 2); a.bcs('ff_l1')
    a.pop_l(2); a.bsr16('ff_level')
    for w in B('FX_MUTE_WORDS'): a.mov_w_imm(0x0100, 8); a.mov_w_imm(0x1000 | (w << 2), 0); a.jsr('own_coef')
    a.rts()
    lb('level')                                                 # SLOT 1 LEVEL (64 = as it is) -> its two words
    for k in (0, 2):
        a.mov_b_from_abs(B('MLVL'), 'r0h'); a.mov_b_imm(rfx.SH.index(6), 'r0l'); a.mov_w_rr(0, 8)
        a.mov_w_from_abs(fx['lev'] + k, 0); a.shll_w(0); a.shll_w(0); a.add_w_imm(0x1000, 0); a.jsr('own_coef')
    a.rts()

    w3 = lambda ws: b''.join((w & 0x7FFFFF).to_bytes(3, 'big') for w in ws)
    pre, post, thru = adapter()
    for n, ws in (('pre', pre), ('post', post), ('thru', thru)): lb(n); a.raw(w3(ws))
    lb('ops'); a.raw(bytes(3 if op == 0x30 else 0 if op not in rfx.ACC_OPS else 2 if op in rfx.CONST_OPS else 1 for op in range(0, 0x80, 4)))
    for k, s in enumerate(ERRS): lb('er%d' % k); a.string(s)
    a.align2(); lb('errs')
    for k in range(len(ERRS)): a.dc_l('ff_er%d' % k)
