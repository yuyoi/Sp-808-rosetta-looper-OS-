"""OS update without the card: the receiver in the OS (v2.17). Format, states and errors: tools/wu_pack.py.

Own code at 0x19C000, called from the main loop (rk_getkey) when a frame has come in; from then on the main loop stands still until it is over.
Bytes are picked up where the OS reads the boot ROM's MIDI queue (0x1349AA), so they may come from the MIDI plug or from the screen board.
The new image is built at 0x440000 (sample RAM), where Roland's updater keeps it too, and written by Roland's own flash routine."""
import wu_pack as wp
from h8asm import Asm

BASE, ROOM = 0x19C000, 0x1000
TAB, RAW, DEC = 0x43D800, 0x43DC00, 0x43DD00                            # CRC-32 table (1 KB), a raw frame, the same unpacked (up to 200)
WI, RDY = 0x43DDE0, 0x43DDE1                                            # bytes in RAW, 1 = a whole frame is there
FLAGS, NVER, NCRC, NBLK, DIST, T0, PLEN, HOT = 0x43DDE2, 0x43DDE4, 0x43DDE6, 0x43DDEA, 0x43DDEC, 0x43DDF0, 0x43DDF4, 0x43DDF6
STATE, ERR, NEXT, RCRC, MADE = (wp.STATUS + i for i in (0, 1, 2, 4, 8))
INIT = [(WI, 0), (RDY, 0)] + [(wp.STATUS + i, 0) for i in range(12)]
IMG, FLASH, SIZE = 0x440000, 0x100000, wp.SIZE
READ_SITE, MIDI_READ, MIDI_RESET = 0x1349AA, 0x4004B4, 0x134AC4
TRANSPORT, V_RUN, V_CARD, KEYS = 0x42792D, 0x426CB4, 0x426CBC, 0xE00046   # 2 = stopped; versions on Roland's question; YES = bit 3, NO = bit 1
CLEAR, SHOW, NUM, QUESTION = 0x4003D4, 0x13177C, 0x14860A, 0x168462
AT, STR = 0x400434, 0x400440
NOTES_OFF = (0x134E88, 0x134E7A, 0x12E1F8)                               # as when MIDI active sensing is lost
SAVE, SONG = 0x14845A, 0x42790D                                          # r0 = 1: the song too, 0 = only what is open on the disk; bit 7 = a song is open, bit 2 = it is protected
# v2.23 UPDATE: ASK / AUTO. With AUTO the question answers itself after 10 s. AUTO lies below 43C000 on purpose: a remote POKE cannot get there
AUTO, REMKEY, AUTO_DEF, SECS, SELF, AUTOST, SAVED, WAIT_S = 0x43BF00, 0x43BF01, 0x1BFFD9, 0x43BF02, 0x43BF03, 0x43DFEC, 0x43DFEE, 10      # 1 = AUTO; the last key came over MIDI / Wi-Fi; 1 in the OS file = AUTO at power-on; seconds left; 1 = nobody pressed YES; to read: 80h = AUTO + seconds left; the drive's error word after the save
DISK_DONE, DISK_ERR = 0x106142, 0x40101E
SSR, TDR = 0xFFFF7C, 0xFFFF7B
WAIT_MS = 30000
FLASH_IT = 0x4005BC                                                      # Roland's flash routine: never returns


def code(x):
    """x = addresses from build_v10: now (now_ms0), page, home, cur, screen, busy (bytes that must be 0), cmd (the disk command that is running), force, state (disk), check, go, sig (drive_sig)"""
    a = Asm(BASE)
    def sb(v, addr): a.mov_b_imm(v, 'r0l'); a.mov_b_to_abs('r0l', addr)
    a.bra16('run'); a.label('head'); a.raw(wp.HEAD)                       # HEAD at BASE + 4
    a.label('run')                                                       # from BASE: a frame is in RAW, nothing under way
    for r in range(7): a.push_l(r)
    a.bsr16('frame'); a.beq16('r_out')
    a.mov_b_from_abs(DEC, 'r0l'); a.cmp_b_imm(wp.START, 'r0l'); a.bne16('r_out')
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, NEXT); a.mov_l_imm(0, 0); a.mov_l_to_abs(0, MADE); a.mov_l_to_abs(0, DIST); a.mov_l_to_abs(0, RCRC)
    sb(0, HOT); sb(0, ERR)
    a.mov_b_imm(wp.E_FORMAT, 'r1l')
    a.mov_w_from_abs(PLEN, 0); a.cmp_w_imm(16, 0); a.bne16('stop')
    a.mov_b_from_abs(DEC + 3, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne16('stop')
    a.mov_b_imm(wp.E_BUSY, 'r1l')
    a.mov_b_from_abs(TRANSPORT, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne16('stop')
    a.mov_w_from_abs(x['cur'], 0); a.cmp_w_imm(x['screen'], 0); a.bne16('stop')
    a.mov_b_from_abs(x['page'], 'r0l'); a.cmp_b_imm(x['home'], 'r0l'); a.bne16('stop')
    for v in x['busy']: a.mov_b_from_abs(v, 'r0l'); a.bne16('stop')
    a.mov_b_from_abs(x['state'], 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('r_nodisk')     # a drive without a disk leaves its last command there (A0, on the unit)
    a.mov_b_from_abs(x['cmd'], 'r0l'); a.bne16('stop')
    a.label('r_nodisk')
    a.mov_l_imm(DEC + 3, 2)                                              # START's payload; DEC + 3 is odd: byte by byte
    a.mov_b_ld_disp(1, 2, 'r0l'); a.mov_b_to_abs('r0l', FLAGS)
    for src, dst, n in ((4, NVER, 2), (10, NCRC, 4), (14, NBLK, 2)):
        for i in range(n): a.mov_b_ld_disp(src + i, 2, 'r0l'); a.mov_b_to_abs('r0l', dst + i)
    sb(wp.CHECK, STATE); a.bsr16('reply')
    a.mov_l_imm(FLASH, 2); a.bsr16('crc32'); a.mov_l_to_abs(0, RCRC)
    a.mov_b_from_abs(FLAGS, 'r1l'); a.btst_imm(0, 'r1l'); a.bne('r_ask')
    a.mov_l_imm(DEC + 3, 2); a.mov_l_imm(RCRC, 3); a.mov_b_imm(4, 'r1h'); a.mov_b_imm(wp.E_BASE, 'r1l')
    a.label('r_cb'); a.mov_b_ld_disp(6, 2, 'r0l'); a.mov_b_ldinc(3, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bne16('stop')
    a.adds1(2); a.dec_b('r1h'); a.bne('r_cb')
    # ---- Roland's question with both versions
    a.label('r_ask')
    a.mov_w_from_abs(NVER, 0); a.mov_w_to_abs(0, V_CARD)
    a.jsr(CLEAR); a.mov_l_imm(QUESTION, 0); a.jsr(SHOW)
    for v, col in ((V_RUN, 0x07), (V_CARD, 0x0F)):
        a.mov_w_from_abs(v, 1); a.extu_l(1); a.cmp_l_imm(1110, 1); a.bcs('r_n%d' % col)                # Roland's 1050 = 1.05. Ours: 1223 = 2.23, he would show 1.22
        a.sub_l_imm(1000, 1); a.add_l_rr(1, 1); a.mov_l_rr(1, 0); a.add_l_rr(1, 1); a.add_l_rr(1, 1); a.add_l_rr(0, 1)            # (n - 1000) x 10
        a.label('r_n%d' % col); a.mov_w_imm(0x0200 | col, 0); a.jsr(NUM)
    a.mov_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', HOT)                     # 1 = our screen has to come back
    # AUTO: only if YES would lose nothing, which means a disk is open and its song is not protected. Else it asks as ever
    a.mov_b_from_abs(AUTO, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne('q_ask')
    a.mov_b_from_abs(x['late'], 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('q_auto')                             # v2.45: the disk was not loaded yet: nothing to lose
    a.mov_b_from_abs(x['state'], 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('q_ask')
    a.mov_b_from_abs(SONG, 'r0l'); a.btst_imm(2, 'r0l'); a.bne('q_ask'); a.label('q_auto'); a.mov_b_imm(WAIT_S, 'r0l'); a.bra('q_set')
    a.label('q_ask'); a.mov_b_imm(0, 'r0l')
    a.label('q_set'); a.mov_b_to_abs('r0l', SECS); sb(0, SELF); sb(wp.ASK, STATE); a.bsr16('q_tell')
    a.label('q_up'); a.mov_b_from_abs(KEYS, 'r0l'); a.and_b_imm(0x0A, 'r0l'); a.bne('q_up'); a.jsr(x['now']); a.mov_l_to_abs(0, T0)
    a.label('q_wait')
    a.mov_b_from_abs(KEYS, 'r0l'); a.btst_imm(3, 'r0l'); a.bne('q_yes')
    a.mov_b_imm(wp.E_NO, 'r1l'); a.btst_imm(1, 'r0l'); a.bne16('stop')
    a.mov_b_from_abs(SECS, 'r0l'); a.beq('q_nt')
    a.jsr(x['now']); a.mov_l_from_abs(T0, 1); a.sub_l(1, 0); a.cmp_l_imm(1000, 0); a.bcs('q_nt')
    a.mov_l_from_abs(T0, 1); a.add_l_imm(1000, 1); a.mov_l_to_abs(1, T0)
    a.mov_b_from_abs(SECS, 'r0l'); a.dec_b('r0l'); a.mov_b_to_abs('r0l', SECS); a.beq16('q_self'); a.bsr16('q_tell')
    a.label('q_nt')
    a.bsr16('poll'); a.beq16('q_wait')
    a.mov_b_from_abs(DEC, 'r0l'); a.cmp_b_imm(wp.ABORT, 'r0l'); a.bne('q_other')
    a.mov_b_imm(wp.E_ABORT, 'r1l'); a.bra16('stop')
    a.label('q_other'); a.bsr16('reply'); a.bra16('q_wait')
    # ---- YES: the song goes to the disk, then the sample RAM is ours
    a.label('q_self'); sb(1, SELF)
    a.label('q_yes'); sb(0, SECS); a.bsr16('q_stat')
    a.jsr(CLEAR); a.mov_w_imm(0x0204, 0); a.jsr(AT); a.mov_l_imm('t_recv', 0); a.jsr(STR)
    for f in NOTES_OFF: a.jsr(f)
    a.mov_b_from_abs(x['state'], 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('q_nosave')
    a.mov_w_imm(0, 0); a.mov_b_from_abs(SONG, 'r1l'); a.btst_imm(7, 'r1l'); a.beq('q_sv'); a.btst_imm(2, 'r1l'); a.bne('q_sv'); a.mov_w_imm(1, 0)
    a.label('q_sv'); a.jsr(SAVE)                                          # up to v2.22 r0 was the word Roland's own questions set (0x42740C), 0 without one: the song's changes were lost
    a.jsr(DISK_DONE); a.mov_w_from_abs(DISK_ERR, 1); a.mov_w_to_abs(1, SAVED); a.mov_b_from_abs(x['cmd'], 'r0l'); a.beq('q_dd'); a.or_b_imm(0x80, 'r1h'); a.mov_w_to_abs(1, SAVED)
    a.label('q_dd'); a.mov_w_rr(1, 1); a.beq('q_nosave')
    a.mov_b_from_abs(SELF, 'r0l'); a.beq('q_nosave'); a.mov_b_imm(wp.E_SAVE, 'r1l'); a.bra16('stop')                  # nobody there to decide: stop, all is still in RAM. With a finger on YES it goes on as before
    a.label('q_nosave')
    sb(2, HOT)                                                            # 2 = the samples have to be loaded again
    a.jsr(x['now']); a.mov_l_to_abs(0, T0)
    sb(wp.RECV, STATE); a.bsr16('reply')
    # ---- blocks
    a.label('b_wait')
    a.bsr16('poll'); a.bne('b_got')
    a.mov_b_from_abs(KEYS, 'r0l'); a.mov_b_imm(wp.E_NO, 'r1l'); a.btst_imm(1, 'r0l'); a.bne16('stop')
    a.jsr(x['now']); a.mov_l_from_abs(T0, 1); a.sub_l(1, 0); a.cmp_l_imm(WAIT_MS, 0); a.bcs('b_wait')
    a.mov_b_imm(wp.E_TIME, 'r1l'); a.bra16('stop')
    a.label('b_got')
    a.mov_b_from_abs(DEC, 'r0l'); a.mov_b_imm(wp.E_ABORT, 'r1l'); a.cmp_b_imm(wp.ABORT, 'r0l'); a.beq16('stop')
    a.mov_b_from_abs(DEC + 1, 'r1h'); a.mov_b_from_abs(DEC + 2, 'r1l'); a.mov_w_from_abs(NEXT, 2); a.cmp_w_rr(1, 2); a.bne('b_no')
    a.mov_w_from_abs(NBLK, 3)
    a.cmp_b_imm(wp.END, 'r0l'); a.beq('b_end'); a.cmp_b_imm(wp.DATA, 'r0l'); a.bne('b_no')
    a.cmp_w_rr(3, 2); a.bcc('b_no')
    a.bsr16('unpack'); a.beq('b_ok'); a.mov_b_imm(wp.E_DATA, 'r1l'); a.bra16('stop')
    a.label('b_ok'); a.mov_w_from_abs(NEXT, 0); a.add_w_imm(1, 0); a.mov_w_to_abs(0, NEXT)
    a.jsr(x['now']); a.mov_l_to_abs(0, T0)
    a.label('b_no'); a.bsr16('reply'); a.bra16('b_wait')
    a.label('b_end'); a.cmp_w_rr(3, 2); a.bne('b_no')
    # ---- everything is here: check the whole image, then Roland's way (as at 0x1486AC, without the eject)
    sb(wp.VERIFY, STATE); a.bsr16('reply')
    a.mov_l_from_abs(MADE, 0); a.cmp_l_imm(SIZE, 0); a.bne16('v_bad')
    a.mov_l_imm(IMG, 2); a.bsr16('crc32'); a.mov_l_from_abs(NCRC, 1); a.cmp_l_rr(1, 0); a.bne16('v_bad')
    a.mov_l_from_abs(IMG + 4, 0); a.cmp_l_imm(0x54533235, 0); a.bne16('v_bad')                      # "TS25"
    a.mov_l_from_abs(IMG + 8, 0); a.cmp_l_imm(0x45535953, 0); a.bne16('v_bad')                      # "ESYS"
    a.mov_l_imm(IMG, 2); a.mov_l_imm(IMG + SIZE - 32, 3); a.mov_b_imm(32, 'r1h')
    a.label('v_ht'); a.mov_b_ldinc(2, 'r0l'); a.mov_b_ldinc(3, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bne16('v_bad'); a.dec_b('r1h'); a.bne('v_ht')
    sb(wp.WRITE, STATE); a.bsr16('reply')
    a.jsr(x['now']); a.mov_l_rr(0, 6)                                     # time for the other side to read that
    a.label('v_w'); a.jsr(x['now']); a.sub_l(6, 0); a.cmp_l_imm(500, 0); a.bcs('v_w')
    a.jsr(0x4002E0); a.jsr(0x14169E); a.jsr(0x1356AE); a.mov_b_imm(0, 'r0l'); a.jsr(0x13089C); a.jsr(x['sig'])
    a.jmp(FLASH_IT)                                                       # a plain jmp: see apply()
    a.label('v_bad'); a.mov_b_imm(wp.E_IMAGE, 'r1l')
    # ---- r1l = error: back to normal
    a.label('stop')
    a.mov_b_from_abs(SECS, 'r0l'); a.beq('s_ns'); sb(0, SECS); a.bsr16('q_stat'); a.label('s_ns')               # no countdown any more
    a.mov_b_to_abs('r1l', ERR); sb(wp.STOPPED, STATE); a.bsr16('reply')
    a.mov_b_from_abs(HOT, 'r0l'); a.beq16('r_done'); a.cmp_b_imm(2, 'r0l'); a.bne('s_home')
    a.mov_b_from_abs(x['state'], 'r0l'); a.beq('s_home')                  # no disk: nothing to load
    sb(0, x['state']); a.jsr(x['check'])                                  # mount again, that loads song and samples
    a.mov_b_from_abs(x['state'], 'r0l'); a.beq('s_home'); a.jsr(x['go']); a.bra('r_done')
    a.label('s_home'); a.mov_w_imm(x['screen'], 0); a.jsr(x['force']); a.bra('r_done')
    a.label('r_out'); a.bsr16('reply')
    a.label('r_done')
    sb(0, RDY); sb(0, WI)
    for r in reversed(range(7)): a.pop_l(r)
    a.rts()

    # ---- the OS reads its MIDI queue here (0x1349AA): every byte passes, we keep our frames
    a.label('midi')
    a.jsr(MIDI_READ); a.mov_w_rr(0, 0); a.bmi('m_x')
    a.push_l(0); a.push_l(1); a.push_l(2); a.bsr16('rx'); a.pop_l(2); a.pop_l(1); a.pop_l(0)
    a.label('m_x'); a.rts()
    a.label('rx')                                                        # r0l = a byte (uses er0-er2)
    a.cmp_b_imm(0xF8, 'r0l'); a.bcc('rx_x')
    a.mov_b_from_abs(RDY, 'r1l'); a.bne('rx_x')
    a.mov_b_from_abs(WI, 'r1l'); a.cmp_b_imm(0xF0, 'r0l'); a.bne('rx_n'); a.mov_b_imm(0, 'r1l'); a.bra('rx_put')
    a.label('rx_n'); a.cmp_b_imm(0, 'r1l'); a.beq('rx_x')
    a.cmp_b_imm(0xF7, 'r0l'); a.beq('rx_put'); a.btst_imm(7, 'r0l'); a.bne('rx_drop')
    a.cmp_b_imm(240, 'r1l'); a.bcc('rx_drop')
    a.label('rx_put')
    a.mov_l_imm(0, 2); a.mov_b_rr('r1l', 'r2l'); a.add_l_imm(RAW, 2); a.mov_b_st('r0l', 2)
    a.inc_b('r1l'); a.mov_b_to_abs('r1l', WI)
    a.cmp_b_imm(0xF7, 'r0l'); a.bne('rx_h')
    a.cmp_b_imm(8, 'r1l'); a.bcs('rx_drop'); a.mov_b_imm(1, 'r1l'); a.mov_b_to_abs('r1l', RDY); a.rts()
    a.label('rx_h'); a.cmp_b_imm(5, 'r1l'); a.bcc('rx_x')                    # the first four: ours, or none of our business
    a.add_l_imm(BASE + 4 - RAW, 2); a.mov_b_ld(2, 'r1h'); a.cmp_b_rr('r1h', 'r0l'); a.beq('rx_x')
    a.label('rx_drop'); a.mov_b_imm(0, 'r1l'); a.mov_b_to_abs('r1l', WI)
    a.label('rx_x'); a.rts()

    a.label('poll')                                                      # -> Z clear: a good frame is in DEC
    a.jsr(MIDI_READ); a.cmp_w_imm(0xFFFF, 0); a.beq('p_none')
    a.cmp_w_imm(0xFFFE, 0); a.bne('p_byte')
    a.jsr(MIDI_RESET); a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', WI)       # the queue ran over: the block comes again
    a.label('p_none'); a.mov_b_imm(0, 'r0l'); a.rts()
    a.label('p_byte'); a.bsr16('rx'); a.mov_b_from_abs(RDY, 'r0l'); a.beq('p_none')
    a.bsr16('frame'); a.bne('p_yes'); a.bsr16('reply'); a.bra('p_none')
    a.label('p_yes'); a.rts()

    a.label('frame')                                                     # RAW -> DEC, PLEN; Z clear = CRC-16 right. Frees RAW
    a.mov_l_imm(RAW + 4, 2); a.mov_l_imm(DEC, 3)
    a.mov_l_imm(0, 4); a.mov_b_from_abs(WI, 'r4l'); a.add_l_imm(RAW - 1, 4)       # er4 = where F7 is
    a.label('f_g'); a.cmp_l_rr(4, 2); a.bcc('f_e'); a.mov_b_ldinc(2, 'r1h'); a.mov_b_imm(7, 'r1l')
    a.label('f_b'); a.cmp_l_rr(4, 2); a.bcc('f_e'); a.mov_b_ldinc(2, 'r0l')
    a.shlr_b('r1h'); a.bcc('f_0'); a.or_b_imm(0x80, 'r0l')
    a.label('f_0'); a.mov_b_st('r0l', 3); a.adds1(3); a.dec_b('r1l'); a.bne('f_b'); a.bra('f_g')
    a.label('f_e'); a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', RDY); a.mov_b_to_abs('r0l', WI)
    a.sub_l_imm(DEC, 3); a.cmp_l_imm(5, 3); a.bcs('f_bad')
    a.mov_w_rr(3, 0); a.add_w_imm(-5, 0); a.mov_w_to_abs(0, PLEN)
    a.mov_l_imm(DEC, 2); a.mov_w_imm(0xFFFF, 1)                             # over everything with its own CRC: 0
    a.label('f_c'); a.mov_b_ldinc(2, 'r0l'); a.xor_b_rr('r0l', 'r1h'); a.mov_b_imm(8, 'r0h')
    a.label('f_c1'); a.shll_w(1); a.bcc('f_c0'); a.xor_b_imm(0x10, 'r1h'); a.xor_b_imm(0x21, 'r1l')
    a.label('f_c0'); a.dec_b('r0h'); a.bne('f_c1'); a.dec_w1(3); a.bne('f_c')
    a.mov_w_rr(1, 1); a.bne('f_bad'); a.mov_b_imm(1, 'r0l'); a.rts()
    a.label('f_bad'); a.mov_b_imm(0, 'r0l'); a.rts()

    a.label('unpack')                                                    # DEC + 3, PLEN -> the image; Z set = fine
    a.mov_l_imm(DEC + 3, 2); a.mov_l_imm(0, 3); a.mov_w_from_abs(PLEN, 3); a.add_l_rr(2, 3)       # er2 = next, er3 = end
    a.mov_l_from_abs(MADE, 6); a.add_l_imm(IMG, 6)
    a.label('u_op'); a.cmp_l_rr(3, 2); a.bcc16('u_end')
    a.mov_b_ldinc(2, 'r4l'); a.mov_l_imm(0, 5); a.mov_b_rr('r4l', 'r5l'); a.and_b_imm(0x3F, 'r5l'); a.and_b_imm(0xC0, 'r4l'); a.adds1(5)
    a.beq('u_ln'); a.cmp_b_imm(0, 'r4l'); a.beq('u_ln'); a.cmp_b_imm(64, 'r5l'); a.bne('u_ln')
    a.bsr16('u_num'); a.bne16('u_bad'); a.mov_l_rr(0, 5); a.cmp_l_imm(0, 5); a.beq16('u_bad')
    a.label('u_ln')
    a.mov_l_imm(IMG + SIZE, 0); a.sub_l(6, 0); a.cmp_l_rr(5, 0); a.bcs16('u_bad')             # more than is left
    a.cmp_b_imm(0, 'r4l'); a.bne('u_copy')
    a.mov_l_rr(3, 0); a.sub_l(2, 0); a.cmp_l_rr(5, 0); a.bcs16('u_bad')                        # literals past the block
    a.label('u_l'); a.mov_b_ldinc(2, 'r0l'); a.mov_b_st('r0l', 6); a.adds1(6); a.subs1(5); a.cmp_l_imm(0, 5); a.bne('u_l'); a.bra16('u_op')
    a.label('u_copy')
    a.cmp_b_imm(0x40, 'r4l'); a.bne('u_far')
    a.mov_l_rr(6, 0); a.sub_l_imm(IMG, 0); a.mov_l_from_abs(DIST, 1); a.add_l_rr(1, 0); a.bra('u_base')
    a.label('u_far'); a.bsr16('u_num'); a.bne16('u_bad'); a.cmp_b_imm(0xC0, 'r4l'); a.bne('u_base')
    a.mov_l_rr(6, 1); a.sub_l_imm(IMG, 1); a.cmp_l_rr(1, 0); a.bcc16('u_bad'); a.add_l_imm(IMG, 0); a.bra('u_go')
    a.label('u_base')
    a.mov_b_from_abs(FLAGS, 'r1l'); a.btst_imm(0, 'r1l'); a.bne16('u_bad')
    a.cmp_l_imm(SIZE, 0); a.bcc16('u_bad'); a.mov_l_rr(0, 1); a.add_l_rr(5, 1); a.cmp_l_imm(SIZE + 1, 1); a.bcc16('u_bad')
    a.mov_l_rr(0, 1); a.sub_l(6, 1); a.add_l_imm(IMG, 1); a.mov_l_to_abs(1, DIST)
    a.add_l_imm(FLASH, 0)
    a.label('u_go'); a.bsr16('copy'); a.bra16('u_op')
    a.label('u_end'); a.sub_l_imm(IMG, 6); a.mov_l_to_abs(6, MADE); a.mov_b_imm(0, 'r0l'); a.rts()
    a.label('u_bad'); a.mov_b_imm(1, 'r0l'); a.rts()
    a.label('copy')                                                      # er5 (> 0) bytes from er0 to er6, upwards one by one
    a.mov_b_ldinc(0, 'r1l'); a.mov_b_st('r1l', 6); a.adds1(6); a.subs1(5); a.cmp_l_imm(0, 5); a.bne('copy'); a.rts()
    a.label('u_num')                                                     # er0 = 3 bytes from er2; Z set = they were there
    a.mov_l_rr(3, 0); a.sub_l(2, 0); a.cmp_l_imm(3, 0); a.bcs('u_nx')
    a.mov_l_imm(0, 0); a.mov_b_ldinc(2, 'r0l'); a.shl32(0, 16); a.mov_b_ldinc(2, 'r0h'); a.mov_b_ldinc(2, 'r0l'); a.mov_b_imm(0, 'r1l'); a.rts()
    a.label('u_nx'); a.mov_b_imm(1, 'r1l'); a.rts()

    a.label('crc32')                                                     # er2 = SIZE bytes -> er0 (zlib's CRC-32); about 2 s
    a.mov_l_imm(TAB, 3); a.mov_l_imm(0, 1)
    a.label('c_t'); a.mov_l_rr(1, 0); a.mov_b_imm(8, 'r4l')
    a.label('c_b'); a.shlr_l(0); a.bcc('c_n'); a.mov_w_imm(0x8320, 5); a.xor_w_rr(5, 0); a.mov_w_imm(0xEDB8, 5); a.xor_w_rr(5, 8)
    a.label('c_n'); a.dec_b('r4l'); a.bne('c_b')
    a.mov_l_st(0, 3); a.adds4(3); a.adds1(1); a.cmp_w_imm(256, 1); a.bne('c_t')
    a.mov_l_imm(0xFFFFFFFF, 0); a.mov_l_imm(SIZE, 4); a.mov_l_imm(TAB, 5)
    a.label('c_l'); a.mov_l_imm(0, 1); a.mov_b_ldinc(2, 'r1l'); a.xor_b_rr('r0l', 'r1l'); a.shll_l2(1); a.add_l_rr(5, 1); a.mov_l_ld(1, 1)
    a.shr32(0, 8); a.xor_w_rr(1, 0); a.xor_w_rr(9, 8)
    a.subs1(4); a.cmp_l_imm(0, 4); a.bne('c_l')
    a.mov_w_imm(0xFFFF, 1); a.xor_w_rr(1, 0); a.xor_w_rr(1, 8); a.rts()

    a.label('q_stat')                                                    # SECS -> NEXT (only while the question is up; 0 else) and AUTOST
    a.mov_b_from_abs(SECS, 'r0l'); a.mov_b_to_abs('r0l', NEXT + 1)
    a.mov_b_from_abs(AUTO, 'r0h'); a.cmp_b_imm(1, 'r0h'); a.bne('qs_0'); a.or_b_imm(0x80, 'r0l'); a.label('qs_0'); a.mov_b_to_abs('r0l', AUTOST); a.rts()
    a.label('q_tell')                                                    # the same + the line on the screen + an answer
    a.bsr16('q_stat'); a.mov_b_from_abs(SECS, 'r0l'); a.beq('qt_x')
    a.mov_w_imm(0x0301, 0); a.jsr(AT)
    a.mov_b_from_abs(SECS, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 1)
    for _ in range(2): a.add_l_rr(0, 0)
    a.add_l_rr(1, 0); a.add_l_rr(0, 0); a.add_l_rr(0, 0)                  # x 20
    a.add_l_rr(1, 0); a.mov_l_imm('t_auto', 1); a.add_l_rr(1, 0); a.jsr(STR)              # x 21
    a.label('qt_x'); a.bra16('reply')
    a.label('reply')                                                     # STATUS out of MIDI OUT; keeps everything
    for r in range(3): a.push_l(r)
    a.mov_l_imm('head', 2); a.mov_b_imm(3, 'r1l')
    a.label('y_h'); a.mov_b_ldinc(2, 'r0l'); a.bsr16('tx'); a.dec_b('r1l'); a.bne('y_h'); a.mov_b_imm(0x11, 'r0l'); a.bsr16('tx')
    for at, n in ((0, 7), (7, 5)):
        a.mov_b_imm(0, 'r0l')
        for i in reversed(range(n)):                                     # the top bits, bit 0 = the first byte's
            a.mov_b_from_abs(wp.STATUS + at + i, 'r1l'); a.shll_b('r0l'); a.btst_imm(7, 'r1l'); a.beq('y_%d' % (at + i)); a.or_b_imm(1, 'r0l'); a.label('y_%d' % (at + i))
        a.bsr16('tx')
        for i in range(n): a.mov_b_from_abs(wp.STATUS + at + i, 'r0l'); a.and_b_imm(0x7F, 'r0l'); a.bsr16('tx')
    a.mov_b_imm(0xF7, 'r0l'); a.bsr16('tx')
    for r in reversed(range(3)): a.pop_l(r)
    a.rts()
    a.label('tx'); a.btst_abs(7, SSR); a.beq('tx'); a.mov_b_to_abs('r0l', TDR); a.bclr_abs(7, SSR); a.rts()
    a.label('t_recv'); a.string('RECEIVING UPDATE')
    a.label('t_auto')
    for i in range(WAIT_S + 1): a.string('YES IN %2d S, NO=STOP' % i)
    a.align2()
    return a.assemble(), a.labels


def apply(img, x):
    """into the image: the code, and the OS's MIDI read goes through it"""
    blob, labels = code(x); o = BASE - 0x100000
    assert len(blob) <= ROOM and not any(img[o:o + ROOM]), 'WU area'
    img[o:o + len(blob)] = blob
    s = READ_SITE - 0x100000
    assert bytes(img[s:s + 4]) == b'\x5e' + MIDI_READ.to_bytes(3, 'big'), 'MIDI read site'
    img[s:s + 4] = b'\x5e' + labels['midi'].to_bytes(3, 'big')
    # Neo's screen patch takes its LCD interrupt out of the flash before the write, at every plain jmp / jsr to this routine. Any other way there = a crash half way
    refs = [i for i in range(len(img) - 3) if bytes(img[i + 1:i + 4]) == FLASH_IT.to_bytes(3, 'big')]
    assert len(refs) == 2 and all(img[i] in (0x5A, 0x5E) and not i & 1 for i in refs), 'references to the flash routine: %s' % ['%X' % (0x100000 + i) for i in refs]
    return labels
