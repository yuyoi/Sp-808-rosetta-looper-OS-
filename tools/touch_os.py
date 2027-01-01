"""The OS knows that a touch screen is there (v2.43): own code at 0x19D000. Does nothing until the glass has said so, and stops 3 s after its last word.

GLASS -> OS, as MIDI on channel 16 (over the slot, or the MIDI plug): controllers 20-27 fill registers, controller 30 = the command:
  4  "I am here", about once a second. Alone, no check
  5  set a setting: 20-23 = the value, 28 bits with sign, highest first; 24 = the setting's number; 25 = PG from the table; 26 = the order's number, another one each time, comes back with the answer
  6  choose a setting (move the cursor there): 24, 25, 26 as above
  7  answer the open window: value 1 = YES, 0 = NO; 25, 26 as above
  8  open screen number (value), from any page: 24 and 25 don't count. Only the ones that Roland opens by a key or a menu row without asking anything first (OPEN), and the page before / after the open one (+10, +11), others 83h: choose them in their menu.
     82h = not now: a take is running or waits, the disk works, or a page is open that has to be finished first (STAY)
27 = the check of an order: s1 = s2 = 0, for controllers 20-26 and then the command: s1 += b, s2 += s1; (s2 + 15h) and 7Fh. A wrong one: no order, no answer, send it again. The same number twice is done once.
Every order needs all eight controllers 20-27 anew: afterwards they are empty (80h), so a lost one is always noticed.
A name (bit 10h): 5 sets the letter under the cursor, the keys LEFT / RIGHT go to the next one, and the value is then that letter.
Done in the main loop, where the dial is done, by Roland's own functions: 0x128A92 chooses, 0x12907C sets (limits, the handler, the picture, all as with the dial).

OS -> GLASS: the table at TB, always whole, always up to date while the glass is there:
  +0  'T', 1 (version)   +2 SEQ   +3 PG: 1-127, another number with every other page   +4 screen (word)
  +6  what it is: 0 nothing, 1 a page of Roland's, 2 a page of Rosetta's (N = 0: one without rows, like LOOP or KEYS), 3 a list to choose from ("Divide?", our menus),
      84h = a window is open: the N entries are its lines of text, up to 31 letters from +16; C4h = it asks YES or NO. Nothing can be set or chosen behind it
  +7  N = settings   +8 the chosen one (FF none)   +9 more settings than fit   +10 the page before, +11 the page after (screen numbers, 0 none)
  +12 length of it all (word) = 32 + 48 x N + 2   +14 / +15 the last command: its number, 80h = done, 81h = another page by now, 82h = locked, 83h = no such setting, 84h = a window is open
  +16 title, 16 letters
  +32 N x 48: +0 row (80h + n: in the part that scrolls, 60h bits: a box, the row is then a pixel), +1 column, +2 width in letters,
      +3 bits: 1 with sign, 2 a plain number, 4 shown one higher, 8 locked now (the song plays), 10h a letter of a name, 20h a question: choose it, then ENTER; the value = the screen it opens (low byte), below 0 = a headline; 40h only to read
      +4 value, +8 lowest, +12 highest (longs), +16 name (16), +32 the value in the unit's own words (16), as last drawn, without the spaces around it. Names and words end with 0 and may be empty
  end: SEQ, and SEQ inverted. SEQ at the top changes before anything else does, the one at the end after everything: a copy is good when all three fit.

For the patch that sends the table over the slot, 136 bytes at a time: two blocks at BLOCKS, READY (ours) = the one to send next, TAKEN (the patch's) = the one it is sending. In front of byte 0: TAKEN = READY. Ours writes only the other one, and only while both are the same.
  0-31 head: 1, counter, +2..+11 and +14..+31 of the table, check.   32-83, 84-135: a setting each: PG (0 none), its number, the 48 bytes, check.   Check: s1 = 5Ah, s2 = 0, every byte: s1 += b, s2 += s1; s1, s2.
  What changed goes first and three times, then all in turn."""
from h8asm import Asm
BASE, ROOM = 0x19D000, 0x2000
TB, MAXN, HEAD, ENT = 0x43F100, 24, 32, 48
V = TB + 0x500
TMON, HERE, SETP, SETD, TXK, RK, CNT, TACT, TN, PGN, SEQ, KPOP, KSCR, KIND, KMENU = (V + i for i in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15))
KTAB, TSEEN, ORIG, TDST, LPTR, LO, HI, LROW, LCOL, LBEST, LDEEP = (V + 0x10 + 4 * i for i in range(11))
TANY, TPIX, TROW, TX0 = (V + 0x3C + i for i in range(4))
DIRTY, LASTK, LTAG, SNAP, KMSG, COUNTER = 0x43F7C4, 0x43F7DC, 0x43F7DD, 0x43F7DE, 0x43F7E0, 0x43F7E4
BLOCKS, READY, TAKEN, BLK = 0x43F6B0, 0x43F7C0, 0x43F7C1, 136
OPEN = (5, 6, 7, 8, 9, 0x0A, 0x0B, 0x0C, 0x0D, 0x28, 0x29, 0x2A, 0x2B, 0x2F, 0x41, 0x42, 0x43, 0x52, 0x57, 0x58, 0x5A)
STAY = (0, 1, 2, 3, 4, 0x1C, 0x1D, 0x1E, 0x1F, 0x20, 0x21, 0x22, 0x23, 0x24)     # disk messages, eject, song and pad recording
ARMED = 0x22                                                              # pad sampling waits for the signal: its page shows a neighbour, but Roland's cursor doesn't go there
GO = 0x13FC0E
NAME, PADOFF = 0x14C874, 0x128FA0                                         # the handler of a name (one letter is the value); er0 = setting -> + the pad's / track's offset
KMAN, URG, PK = 0x43F7E8, 0x43F7EC, 0x43F7ED
WINDOW, WINMAN, MSGHAND, MSGLIST, SURE = 0x166C60, 0x42791E, 0x14D284, 0x43B5C0, 0x16A206     # Roland's windows: the record they all share; where the open one is: flags(word), picture list, settings, handler; of messages: handler, list; "ARE YOU SURE?"
KPAGE, PREC, ROWS, ROWAT, KOURS, WBUF = V + 0x6C, V + 0x70, V + 0x74, V + 0x78, V + 0x7C, V + 0x80
SETQ, SETC, TBUF, ROOT, OC1, OC2, INIT = V + 0x40, V + 0x48, V + 0x50, V + 0x60, V + 0x64, V + 0x68, [(TMON, 0), (HERE, 0), (SETP, 0), (SETD, 0), (TACT, 0), (PGN, 0), (SEQ, 0), (TB + 6, 0), (TB + 7, 0), (READY, 0), (TAKEN, 0), *((BLOCKS + i, 0) for i in (0, 1, 30, 31, BLK, BLK + 1, BLK + 30, BLK + 31)), *((BLOCKS + BLK * j + 32 + 52 * i, 0) for i in (0, 1) for j in (0, 1))]
TABLE, CHOSEN, RECORD, SCR, PENDING, UIFLAGS, DEFAULT, CHARFN = 0x426D7C, 0x403126, 0x4278F6, 0x4278FC, 0x4278FE, 0x42790E, 0x166B08, 0x401EC8
CHOOSE, SETVAL, VALUE, LIMITS, DRAW1, PLAYING = 0x128A92, 0x12907C, 0x128FFA, 0x128EC2, 0x128DA8, 0x141C14
MENU, MENU_AT, MENU_GO, CUR1, CUR2 = 0x13FE56, 0x427902, 0x13FFC4, 0x400434, 0x400438          # a page that is a list of questions ("Divide?"); the boot ROM's two "write here" (letters / pixels)
LOCK1, LOCK2, SITE_IN, SITE_OUT = 0x426D4C, 0x426D4E, 0x128DEC, 0x128E14
ALIVE = 3000


def code(x):
    """x: now = ms clock (er0), screen = Rosetta's screen number, reg = the 8 registers of channel 16"""
    a = Asm(BASE)
    def sb(v, at): a.mov_b_imm(v, 'r0l'); a.mov_b_to_abs('r0l', at)
    def regs(f, l):
        for n in l: f(n)
    for l in ('pass', 'cc', 'in', 'out'): a.bra16(l)                      # BASE + 0, 4, 8, 12

    # ---- controller 30 with a value from 4 on (r1h), in the MIDI handler. Keeps er1-er6
    a.label('cc'); a.cmp_b_imm(4, 'r1h'); a.bne('cc_cmd'); sb(1, HERE); a.rts()
    a.label('cc_cmd'); a.cmp_b_imm(9, 'r1h'); a.bcc16('cc_x')
    for i in range(8): a.mov_b_from_abs(x['reg'] + i, 'r0l'); a.bpl('cc_%d' % i); a.bra16('cc_lost'); a.label('cc_%d' % i)     # one of them didn't come: no order
    a.push_l(1); a.mov_w_imm(0, 1)                                        # the check: r1l = s1, r1h = s2
    for i in range(7): a.mov_b_from_abs(x['reg'] + i, 'r0l'); a.add_b_rr('r0l', 'r1l'); a.add_b_rr('r1l', 'r1h')
    a.mov_w_disp(2, 7, 0); a.add_b_rr('r0h', 'r1l'); a.add_b_rr('r1l', 'r1h'); a.add_b_imm(0x15, 'r1h'); a.and_b_imm(0x7F, 'r1h'); a.mov_b_from_abs(x['reg'] + 7, 'r0l'); a.mov_b_rr('r1h', 'r0h'); a.pop_l(1)
    a.cmp_b_rr('r0h', 'r0l'); a.bne('cc_lost')
    for i in range(7): a.mov_b_from_abs(x['reg'] + i, 'r0l'); a.mov_b_to_abs('r0l', SETQ + i)
    a.mov_b_to_abs('r1h', SETQ + 7); a.mov_b_from_abs(SETP, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', SETP)
    a.label('cc_lost'); a.mov_l_imm(0x80808080, 0); a.mov_l_to_abs(0, x['reg']); a.mov_l_to_abs(0, x['reg'] + 4)
    a.label('cc_x'); a.rts()

    a.label('begin'); a.mov_b_from_abs(SEQ, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', SEQ); a.mov_b_to_abs('r0l', TB + 2); a.rts()
    a.label('end'); a.push_l(1); sb(1, URG)                                          # the end mark, and the length
    a.mov_b_from_abs(CNT, 'r0l'); a.mov_b_imm(ENT, 'r0h'); a.mulxu_b('r0h', 0); a.add_w_imm(HEAD, 0); a.extu_l(0); a.mov_l_rr(0, 1); a.add_w_imm(2, 0); a.mov_w_to_abs(0, TB + 12)
    a.add_l_imm(TB, 1); a.mov_b_from_abs(SEQ, 'r0l'); a.mov_b_rr('r0l', 'r0h'); a.not_b('r0h'); a.mov_b_st_disp('r0h', 1, 1); a.mov_b_st('r0l', 1); a.pop_l(1); a.rts()
    a.label('entry')                                                     # r0l = k -> er0 = its place in the table
    a.mov_b_imm(ENT, 'r0h'); a.mulxu_b('r0h', 0); a.extu_l(0); a.add_l_imm(TB + HEAD, 0); a.rts()
    a.label('setting')                                                   # r0l = k -> er0 = Roland's entry
    a.push_l(1); a.mov_b_imm(22, 'r0h'); a.mulxu_b('r0h', 0); a.extu_l(0); a.mov_l_from_abs(KTAB, 1); a.add_l_rr(1, 0); a.pop_l(1); a.rts()
    a.label('copy15')                                                    # text er0 (0 = none) -> er1, 16 bytes, the rest 0
    regs(a.push_l, (1, 2)); a.mov_b_imm(15, 'r2h'); a.cmp_l_imm(0, 0); a.beq('c_fill')
    a.label('c_1'); a.mov_b_ldinc(0, 'r2l'); a.beq('c_fill'); a.mov_b_st('r2l', 1); a.adds1(1); a.dec_b('r2h'); a.bne('c_1')
    a.label('c_fill'); a.mov_b_imm(0, 'r2l')
    a.label('c_2'); a.mov_b_st('r2l', 1); a.adds1(1); a.dec_b('r2h'); a.bpl('c_2'); regs(a.pop_l, (2, 1)); a.rts()

    # ---- once per main loop pass. Keeps all but er0
    a.label('pass')
    a.mov_b_from_abs(TMON, 'r0l'); a.mov_b_from_abs(HERE, 'r0h'); a.or_b_rr('r0h', 'r0l'); a.bne('p_go'); a.rts()
    a.label('p_go'); regs(a.push_l, range(1, 7))
    a.jsr(x['now']); a.mov_l_rr(0, 3)
    a.mov_b_from_abs(HERE, 'r0l'); a.beq('p_old'); sb(0, HERE); a.mov_l_to_abs(3, TSEEN)
    a.mov_b_from_abs(TMON, 'r0l'); a.bne('p_on'); sb(1, TMON); sb(0xFF, LTAG); a.mov_l_imm(1, 0); a.mov_l_to_abs(0, KTAB)                    # 1 = no list is there: made afresh
    a.mov_b_from_abs(SETP, 'r0l'); a.mov_b_to_abs('r0l', SETD); a.mov_w_imm(0x5401, 0); a.mov_w_to_abs(0, TB); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, TB + 14); a.bra('p_on')
    a.label('p_old'); a.mov_l_from_abs(TSEEN, 1); a.sub_l(1, 3); a.cmp_l_imm(ALIVE, 3); a.bcs('p_on')
    sb(0, TMON); a.bsr16('begin'); sb(0, CNT); a.mov_b_to_abs('r0l', TB + 6); a.mov_b_to_abs('r0l', TB + 7); a.bsr16('end'); a.bra16('p_x')      # the glass is gone
    a.label('p_on'); a.bsr16('sync'); a.bsr16('command'); a.bsr16('words'); a.bsr16('fresh'); a.bsr16('block')
    a.label('p_x'); regs(a.pop_l, range(6, 0, -1)); a.rts()

    # ---- is the page still the one in the table? Else a new table. Uses er0-er6
    a.label('sync')
    a.mov_l_from_abs(TABLE, 0); a.mov_l_from_abs(KTAB, 1); a.cmp_l_rr(1, 0); a.bne('s_new')
    a.mov_w_from_abs(SCR, 0); a.mov_w_from_abs(KSCR, 1); a.cmp_w_rr(1, 0); a.bne('s_new')
    a.mov_b_from_abs(UIFLAGS, 'r0l'); a.and_b_imm(0x1C, 'r0l'); a.mov_b_from_abs(KPOP, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bne('s_new')
    a.mov_b_rr('r0l', 'r0l'); a.beq('s_nw'); a.bsr16('window'); a.mov_l_from_abs(KMSG, 1); a.cmp_l_rr(1, 0); a.bne('s_new'); a.mov_l_from_abs(WINMAN, 0); a.mov_l_from_abs(KMAN, 1); a.cmp_l_rr(1, 0); a.bne('s_new')      # another window right after the first
    a.label('s_nw'); a.bsr16('ours'); a.mov_l_from_abs(KPAGE, 1); a.cmp_l_rr(1, 0); a.bne('s_new'); a.rts()
    a.label('s_new')
    a.bsr16('begin')
    a.mov_l_from_abs(TABLE, 0); a.mov_l_to_abs(0, KTAB); a.mov_w_from_abs(SCR, 0); a.mov_w_to_abs(0, KSCR); a.mov_w_to_abs(0, TB + 4)
    a.mov_b_from_abs(UIFLAGS, 'r0l'); a.and_b_imm(0x1C, 'r0l'); a.mov_b_to_abs('r0l', KPOP)
    a.bsr16('ours'); a.mov_l_to_abs(0, KPAGE); sb(0, KOURS); a.mov_b_to_abs('r0l', KMENU)
    a.mov_b_from_abs(PGN, 'r0l'); a.inc_b('r0l'); a.bpl('s_pg'); a.mov_b_imm(1, 'r0l'); a.label('s_pg'); a.mov_b_to_abs('r0l', PGN); a.mov_b_to_abs('r0l', TB + 3)
    sb(0, CNT); a.mov_b_to_abs('r0l', TXK); a.mov_b_to_abs('r0l', RK); a.mov_b_to_abs('r0l', TACT); a.mov_b_to_abs('r0l', TB + 9)
    # title, and the pages next to this one
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, TB + 10)
    a.mov_l_imm(0x03030303, 0)                                            # all of it goes out, three times
    for i in range(0, 24, 4): a.mov_l_to_abs(0, DIRTY + i)
    a.mov_b_from_abs(KPOP, 'r0l'); a.bne16('p_new')
    a.mov_l_from_abs(KPAGE, 0); a.bne16('n_new')                         # a page of ours
    a.bsr16('root'); a.mov_w_imm(0xFFFF, 0); a.bsr16('find'); a.mov_l_from_abs(LPTR, 0); a.mov_l_imm(TB + 16, 1); a.bsr16('copy15')
    sb(1, KIND); a.mov_l_from_abs(KTAB, 4); a.beq16('s_kind'); a.cmp_l_imm(DEFAULT, 4); a.beq16('s_kind'); a.mov_b_from_abs(KMENU, 'r0l'); a.bne16('s_menu')
    a.label('s_1'); a.mov_w_ld(4, 0); a.cmp_w_imm(0xFFFF, 0); a.beq16('s_kind')
    a.mov_b_from_abs(CNT, 'r0l'); a.cmp_b_imm(MAXN, 'r0l'); a.bcs('s_fits'); sb(1, TB + 9); a.bra16('s_kind')
    a.label('s_fits'); a.bsr16('entry'); a.mov_l_rr(0, 5)
    a.mov_b_ld_disp(3, 4, 'r0l'); a.mov_b_st('r0l', 5); a.mov_b_ld_disp(2, 4, 'r0h'); a.mov_b_st_disp('r0h', 1, 5); a.mov_b_ld_disp(4, 4, 'r1l'); a.mov_b_st_disp('r1l', 2, 5)
    a.bsr16('find'); a.mov_l_from_abs(LPTR, 0); a.mov_l_rr(5, 1); a.add_l_imm(16, 1); a.bsr16('copy15')
    a.mov_l_imm(0, 0); a.add_l_imm(16, 1); a.bsr16('copy15')             # no words yet
    a.bsr16('gather'); a.bsr16('store')
    a.mov_b_from_abs(CNT, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', CNT); a.add_l_imm(22, 4); a.bra16('s_1')
    a.label('s_kind'); a.mov_b_from_abs(KIND, 'r6l'); a.mov_b_from_abs(KPOP, 'r0l'); a.beq('s_k'); a.or_b_imm(0x80, 'r6l'); a.label('s_k'); a.mov_b_to_abs('r6l', TB + 6)
    a.mov_b_from_abs(CNT, 'r0l'); a.mov_b_to_abs('r0l', TB + 7); a.bsr16('chosen'); a.mov_b_to_abs('r0l', TB + 8); a.bsr16('end'); a.rts()
    a.label('chosen'); a.mov_b_from_abs(KPOP, 'r0l'); a.beq('h_nw'); a.mov_b_imm(0xFF, 'r0l'); a.rts()
    a.label('h_nw'); a.mov_b_from_abs(KOURS, 'r0l'); a.beq('h_ro'); a.push_l(1); a.mov_l_from_abs(ROWAT, 1); a.mov_b_ld(1, 'r0l'); a.pop_l(1); a.rts()
    a.label('h_ro'); a.mov_b_from_abs(CHOSEN + 1, 'r0l'); a.mov_b_from_abs(KMENU, 'r0h'); a.beq('h_x'); a.mov_b_from_abs(MENU_AT, 'r0l'); a.label('h_x'); a.rts()
    # a list of questions: 6 bytes each (the screen it opens, text), FFFF = the end. In front of them, the picture list the same way
    a.label('s_menu'); sb(3, KIND); a.mov_l_from_abs(RECORD, 0); a.mov_l_ld_disp(12, 0, 4); a.add_l_imm(6, 4)
    a.label('q_1'); a.mov_w_ld(4, 3); a.cmp_w_imm(0xFFFF, 3); a.beq16('s_kind'); a.mov_b_from_abs(CNT, 'r0l'); a.cmp_b_imm(MAXN, 'r0l'); a.bcs('q_fits'); sb(1, TB + 9); a.bra16('s_kind')
    a.label('q_fits'); a.mov_b_rr('r0l', 'r2l'); a.or_b_imm(0x80, 'r2l'); a.bsr16('entry'); a.mov_l_rr(0, 5); a.mov_b_st('r2l', 5)
    for i, v in ((1, 4), (2, 16), (3, 0x20)): a.mov_b_imm(v, 'r0l'); a.mov_b_st_disp('r0l', i, 5)
    a.raw(b'\x17\xF3'); a.mov_l_st_disp(3, 4, 5); a.mov_l_imm(0, 0); a.mov_l_st_disp(0, 8, 5); a.mov_l_st_disp(0, 12, 5)        # exts.l er3
    a.mov_l_ld_disp(2, 4, 0); a.mov_l_rr(5, 1); a.add_l_imm(16, 1); a.bsr16('copy15'); a.mov_l_imm(0, 0); a.add_l_imm(16, 1); a.bsr16('copy15')
    a.mov_b_from_abs(CNT, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', CNT); a.add_l_imm(6, 4); a.bra16('q_1')
    a.label('root')                                                      # -> ROOT = the picture list, KMENU
    a.push_l(1); sb(0, KMENU); a.mov_l_from_abs(RECORD, 1); a.mov_l_ld_disp(12, 1, 1); a.mov_l_from_abs(KTAB, 0); a.cmp_l_imm(0x100000, 0); a.bcs('u_x')
    a.mov_l_ld_disp(14, 0, 0); a.cmp_l_imm(MENU, 0); a.bne('u_x'); sb(1, KMENU); a.mov_l_ld_disp(2, 1, 1)
    a.label('u_x'); a.mov_l_to_abs(1, ROOT); a.pop_l(1); a.rts()

    # ---- a window is open: its lines of text instead of settings
    a.label('window')                                                    # -> er0 = its picture list. Keeps the rest
    a.push_l(1); a.mov_l_from_abs(RECORD, 1); a.cmp_l_imm(WINDOW, 1); a.beq('p_man'); a.mov_l_ld_disp(12, 1, 0); a.bra('p_rx')
    a.label('p_man'); a.mov_l_from_abs(WINMAN, 1); a.mov_l_ld_disp(10, 1, 0); a.cmp_l_imm(MSGHAND, 0); a.beq('p_msg'); a.mov_l_ld_disp(2, 1, 0); a.bra('p_rx')
    a.label('p_msg'); a.mov_l_from_abs(MSGLIST, 0); a.label('p_rx'); a.pop_l(1); a.rts()
    a.label('p_new')
    sb(4, KIND); sb(1, KMENU); a.mov_l_imm(0, 0); a.mov_l_imm(TB + 16, 1); a.bsr16('copy15'); a.bsr16('window'); a.mov_l_to_abs(0, KMSG); a.mov_l_rr(0, 4); a.mov_l_from_abs(WINMAN, 0); a.mov_l_to_abs(0, KMAN); sb(0, LDEEP); a.bsr16('p_list')
    a.mov_l_from_abs(RECORD, 0); a.cmp_l_imm(WINDOW, 0); a.bne16('s_kind'); a.mov_l_from_abs(WINMAN, 1); a.mov_b_ld_disp(1, 1, 'r0l'); a.and_b_imm(6, 'r0l'); a.beq16('s_kind')
    sb(0x44, KIND); a.mov_l_imm(SURE, 5); a.mov_b_imm(0x50, 'r3l'); a.mov_b_imm(0x1F, 'r2l'); a.bsr16('p_text'); a.bra16('s_kind')              # Roland's engine itself adds "ARE YOU SURE?"
    a.label('p_list')                                                    # er4 = a picture list, flash only
    a.cmp_l_imm(0x100000, 4); a.bcs16('p_e'); a.cmp_l_imm(0x1C0000, 4); a.bcc16('p_e'); a.mov_b_from_abs(LDEEP, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.bcc16('p_e'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', LDEEP); a.mov_b_imm(40, 'r6h')
    a.label('p_1'); a.mov_w_ld(4, 2); a.mov_w_disp(2, 4, 3); a.mov_l_ld_disp(4, 4, 5); a.mov_b_rr('r2h', 'r0h'); a.and_b_imm(0xF8, 'r0h')
    a.cmp_b_imm(0xF8, 'r0h'); a.beq16('p_end'); a.cmp_b_imm(0xF0, 'r0h'); a.bne('p_2'); a.push_l(4); a.push_l(6); a.mov_l_rr(5, 4); a.bsr16('p_list'); a.pop_l(6); a.pop_l(4); a.bra16('p_next')
    a.label('p_2'); a.cmp_b_imm(0x78, 'r0h'); a.bne('p_3'); a.cmp_l_imm(0xB1, 5); a.bne16('p_next'); sb(0x44, KIND); a.bra16('p_next')      # the light of ENTER / YES: it asks
    a.label('p_3'); a.cmp_b_imm(0, 'r0h'); a.bne16('p_next'); a.bsr16('p_text')
    a.label('p_next'); a.add_l_imm(8, 4); a.dec_b('r6h'); a.bne16('p_1')
    a.label('p_end'); a.mov_b_from_abs(LDEEP, 'r0l'); a.dec_b('r0l'); a.mov_b_to_abs('r0l', LDEEP)
    a.label('p_e'); a.rts()
    a.label('p_text'); a.mov_b_from_abs(CNT, 'r0l'); a.cmp_b_imm(MAXN, 'r0l'); a.bcc16('p_e'); a.mov_b_rr('r0l', 'r0h'); a.inc_b('r0h'); a.mov_b_to_abs('r0h', CNT); a.bsr16('entry')
    a.mov_b_st('r3l', 0); a.mov_b_st_disp('r2l', 1, 0); a.mov_b_imm(31, 'r1l'); a.mov_b_st_disp('r1l', 2, 0); a.mov_b_imm(0x40, 'r1l'); a.mov_b_st_disp('r1l', 3, 0)
    a.mov_l_imm(0, 1)
    for i in (4, 8, 12): a.mov_l_st_disp(1, i, 0)
    a.add_l_imm(16, 0); a.mov_b_imm(31, 'r1h')                           # 31 letters, name and words in one
    a.label('p_4'); a.mov_b_ld(5, 'r1l'); a.beq('p_5'); a.adds1(5); a.label('p_5'); a.mov_b_st('r1l', 0); a.adds1(0); a.dec_b('r1h'); a.bne('p_4'); a.mov_b_imm(0, 'r1l'); a.mov_b_st('r1l', 0); a.rts()

    # ---- what the patch of the glass sends: 136 bytes, head and two settings, the next ones as soon as it has taken these
    a.label('mark')                                                      # er0 = somewhere in an entry of the table: that one goes out next, three times. Keeps all
    regs(a.push_l, (0, 1)); a.sub_l_imm(TB + HEAD, 0); a.mov_b_imm(ENT, 'r1l'); a.divxu_b('r1l', 0); a.extu_w(0); a.extu_l(0); a.add_l_imm(DIRTY, 0); a.mov_b_imm(3, 'r1l'); a.mov_b_st('r1l', 0); regs(a.pop_l, (1, 0)); a.rts()
    a.label('b_st'); a.mov_b_st('r2l', 1); a.adds1(1); a.mov_b_st('r2h', 1); a.adds1(1); a.rts()
    a.label('block')
    a.mov_b_from_abs(READY, 'r0l'); a.mov_b_from_abs(TAKEN, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.beq('b_go'); a.mov_b_from_abs(URG, 'r0l'); a.bne('b_back'); a.rts()     # not taken yet
    a.label('b_back'); a.mov_b_from_abs(TAKEN, 'r0h'); a.mov_b_to_abs('r0h', READY); a.mov_b_from_abs(TAKEN, 'r0l'); a.cmp_b_rr('r0h', 'r0l'); a.bne('b_back')               # something changed: take it back and write it anew. It may be taken just now: then it is the other one
    for i in (0, 1):
        a.mov_b_from_abs(PK + i, 'r1l'); a.cmp_b_imm(MAXN, 'r1l'); a.bcc('b_f%d' % i); a.extu_w(1); a.extu_l(1); a.add_l_imm(DIRTY, 1); a.mov_b_ld(1, 'r0h'); a.inc_b('r0h'); a.mov_b_st('r0h', 1); a.label('b_f%d' % i)    # what was in it still has to go
    a.label('b_go'); sb(0, URG); a.mov_b_imm(0xFF, 'r0l'); a.mov_b_to_abs('r0l', PK); a.mov_b_to_abs('r0l', PK + 1); a.mov_b_from_abs(READY, 'r0l'); a.mov_l_imm(BLOCKS, 6); a.mov_b_rr('r0l', 'r0l'); a.bne('b_0'); a.add_l_imm(BLK, 6); a.label('b_0')             # er6 = the other one
    a.mov_b_from_abs(COUNTER, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', COUNTER)
    a.mov_l_rr(6, 1); a.mov_b_imm(1, 'r3h'); a.mov_b_st('r3h', 1); a.mov_w_imm(0x005A, 2); a.add_b_rr('r3h', 'r2l'); a.add_b_rr('r2l', 'r2h')   # version 1, the counter
    a.mov_b_st_disp('r0l', 1, 1); a.add_b_rr('r0l', 'r2l'); a.add_b_rr('r2l', 'r2h'); a.add_l_imm(2, 1); a.mov_l_imm(TB + 2, 0); a.mov_b_imm(10, 'r3l'); a.bsr16('b_s2')
    a.mov_l_imm(TB + 14, 0); a.mov_b_imm(18, 'r3l'); a.bsr16('b_s2'); a.bsr16('b_st')
    a.mov_b_imm(2, 'r5l')
    a.label('b_e'); a.mov_b_from_abs(CNT, 'r5h'); a.beq('b_none'); a.bsr16('pick'); a.mov_b_from_abs(PK, 'r3h'); a.mov_b_to_abs('r3h', PK + 1); a.mov_b_to_abs('r0l', PK); a.mov_b_from_abs(PGN, 'r3h'); a.mov_b_st('r3h', 1); a.mov_w_imm(0x005A, 2); a.add_b_rr('r3h', 'r2l'); a.add_b_rr('r2l', 'r2h')
    a.mov_b_st_disp('r0l', 1, 1); a.add_b_rr('r0l', 'r2l'); a.add_b_rr('r2l', 'r2h'); a.adds2(1); a.bsr16('entry'); a.mov_b_imm(ENT, 'r3l'); a.bsr16('b_s2'); a.bsr16('b_st'); a.bra('b_n')
    a.label('b_none'); a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1); a.mov_b_st_disp('r0l', 50, 1); a.mov_b_st_disp('r0l', 51, 1); a.add_l_imm(52, 1)      # PG 0: nothing
    a.label('b_n'); a.dec_b('r5l'); a.bne16('b_e')
    a.mov_b_from_abs(READY, 'r0l'); a.xor_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', READY); a.rts()
    a.label('b_s2'); a.mov_b_ldinc(0, 'r3h'); a.mov_b_st('r3h', 1); a.adds1(1); a.add_b_rr('r3h', 'r2l'); a.add_b_rr('r2l', 'r2h'); a.dec_b('r3l'); a.bne('b_s2'); a.rts()
    a.label('pick')                                                      # r5h = N -> r0l = which one: the next changed one after the last, else just the next. Keeps er1, r5
    a.push_l(1); a.mov_b_rr('r5h', 'r1h'); a.mov_b_from_abs(LASTK, 'r1l')
    a.label('b_p'); a.inc_b('r1l'); a.cmp_b_rr('r5h', 'r1l'); a.bcs('b_q'); a.mov_b_imm(0, 'r1l'); a.label('b_q'); a.mov_b_rr('r1l', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_imm(DIRTY, 0); a.mov_b_ld(0, 'r2l'); a.beq('b_r')
    a.dec_b('r2l'); a.mov_b_st('r2l', 0); a.bra('b_k')
    a.label('b_r'); a.dec_b('r1h'); a.bne('b_p'); a.mov_b_from_abs(LASTK, 'r1l'); a.inc_b('r1l'); a.cmp_b_rr('r5h', 'r1l'); a.bcs('b_k'); a.mov_b_imm(0, 'r1l')
    a.label('b_k'); a.mov_b_to_abs('r1l', LASTK); a.mov_b_rr('r1l', 'r0l'); a.pop_l(1); a.rts()

    # ---- er4 = Roland's entry: its value, limits and bits now -> er6, LO, HI, r3l. Keeps er4, er5
    a.label('gather')
    a.mov_l_imm(HI, 0); a.push_l(0); a.mov_l_imm(LO, 1); a.mov_l_rr(4, 0); a.jsr(LIMITS); a.pop_l(0)
    a.mov_w_ld(4, 2); a.mov_b_imm(0, 'r3l')
    a.btst_imm(2, 'r2l'); a.beq('g_1'); a.or_b_imm(1, 'r3l'); a.label('g_1')
    a.btst_imm(1, 'r2l'); a.beq('g_2'); a.or_b_imm(2, 'r3l'); a.label('g_2')
    a.btst_imm(0, 'r2l'); a.beq('g_3'); a.or_b_imm(4, 'r3l'); a.label('g_3')
    a.btst_imm(0, 'r2h'); a.beq('g_4'); a.mov_w_from_abs(LOCK1, 0); a.bne('g_lock'); a.label('g_4')
    a.btst_imm(1, 'r2h'); a.beq('g_5'); a.mov_w_from_abs(LOCK2, 0); a.bne('g_lock'); a.label('g_5')
    a.btst_imm(2, 'r2h'); a.beq('g_6'); a.jsr(PLAYING); a.mov_w_rr(0, 0); a.beq('g_6')
    a.label('g_lock'); a.or_b_imm(8, 'r3l'); a.label('g_6')
    a.mov_l_from_abs(LO, 0); a.cmp_l_imm(32, 0); a.bne('g_7'); a.mov_l_from_abs(HI, 0); a.cmp_l_imm(127, 0); a.bne('g_7'); a.or_b_imm(0x10, 'r3l'); a.label('g_7')
    a.push_l(3); a.mov_l_rr(4, 0); a.jsr(VALUE); a.mov_l_rr(0, 6); a.pop_l(3); a.rts()
    a.label('store')                                                     # er5 = the place in the table
    a.mov_b_st_disp('r3l', 3, 5); a.mov_l_st_disp(6, 4, 5); a.mov_l_from_abs(LO, 0); a.mov_l_st_disp(0, 8, 5); a.mov_l_from_abs(HI, 0); a.mov_l_st_disp(0, 12, 5); a.rts()

    # ---- one setting a pass: still the same?
    a.label('fresh')
    a.bsr16('chosen'); a.mov_b_from_abs(TB + 8, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.beq('f_ch'); a.bsr16('begin'); a.bsr16('chosen'); a.mov_b_to_abs('r0l', TB + 8); a.bsr16('end')
    a.label('f_ch'); a.mov_b_from_abs(KMENU, 'r0l'); a.bne16('f_x'); a.mov_b_from_abs(KOURS, 'r0l'); a.bne16('o_fresh'); a.mov_b_from_abs(CNT, 'r1l'); a.beq('f_x'); a.mov_b_from_abs(RK, 'r0l'); a.inc_b('r0l'); a.cmp_b_rr('r1l', 'r0l'); a.bcs('f_k'); a.mov_b_imm(0, 'r0l')
    a.label('f_k'); a.mov_b_to_abs('r0l', RK); a.bsr16('setting'); a.mov_l_rr(0, 4); a.mov_b_from_abs(RK, 'r0l'); a.bsr16('entry'); a.mov_l_rr(0, 5)
    a.bsr16('gather')
    a.mov_b_ld_disp(3, 5, 'r0l'); a.cmp_b_rr('r0l', 'r3l'); a.bne('f_new'); a.mov_l_ld_disp(4, 5, 0); a.cmp_l_rr(0, 6); a.bne('f_new')
    a.mov_l_ld_disp(8, 5, 0); a.mov_l_from_abs(LO, 1); a.cmp_l_rr(0, 1); a.bne('f_new'); a.mov_l_ld_disp(12, 5, 0); a.mov_l_from_abs(HI, 1); a.cmp_l_rr(0, 1); a.beq('f_x')
    a.label('f_new'); a.bsr16('begin'); a.bsr16('store'); a.bsr16('end'); a.mov_l_rr(5, 0); a.bsr16('mark')
    a.label('f_x'); a.rts()

    # ---- words that were drawn before the glass came: Roland draws that setting once more
    a.label('words')
    a.mov_b_from_abs(KMENU, 'r0l'); a.mov_b_from_abs(KOURS, 'r0h'); a.or_b_rr('r0h', 'r0l'); a.bne16('w_x'); a.mov_b_from_abs(TXK, 'r0l'); a.mov_b_from_abs(CNT, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bcc('w_x')
    a.mov_b_rr('r0l', 'r4l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', TXK); a.mov_b_rr('r4l', 'r0l'); a.bsr16('entry'); a.mov_b_ld_disp(32, 0, 'r1l'); a.bne('w_x')
    a.mov_b_rr('r4l', 'r0l'); a.bsr16('setting'); a.jsr(DRAW1)
    a.label('w_x'); a.rts()

    # ---- what the glass wants done
    a.label('command')
    a.mov_b_from_abs(SETP, 'r4l'); a.mov_b_from_abs(SETD, 'r0h'); a.cmp_b_rr('r0h', 'r4l'); a.bne('d_go'); a.rts()
    a.label('d_go')
    for i in range(0, 8, 4): a.mov_l_from_abs(SETQ + i, 0); a.mov_l_to_abs(0, SETC + i)
    a.mov_b_from_abs(SETP, 'r0h'); a.cmp_b_rr('r0h', 'r4l'); a.beq('d_got'); a.rts()                                           # another one came in just now: next pass
    a.label('d_got'); a.mov_b_to_abs('r4l', SETD)
    a.mov_b_from_abs(SETC + 6, 'r0l'); a.mov_b_from_abs(LTAG, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bne('d_new'); a.rts()                      # the same one again: it has its answer
    a.label('d_new'); a.mov_b_to_abs('r0l', LTAG); a.mov_b_from_abs(SETC + 7, 'r0l'); a.cmp_b_imm(8, 'r0l'); a.beq16('d_scr'); a.mov_b_imm(0x81, 'r5l'); a.mov_b_from_abs(SETC + 5, 'r0l'); a.mov_b_from_abs(PGN, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bne16('d_say')
    a.mov_b_from_abs(SETC + 7, 'r0l'); a.cmp_b_imm(7, 'r0l'); a.beq16('d_win'); a.mov_b_imm(0x84, 'r5l'); a.mov_b_from_abs(KPOP, 'r0l'); a.bne16('d_say'); a.mov_b_imm(0x81, 'r5l')
    a.mov_w_from_abs(SCR, 0); a.mov_w_from_abs(PENDING, 1); a.cmp_w_rr(1, 0); a.bne16('d_say')                                  # on its way to another page
    a.mov_b_imm(0x83, 'r5l'); a.mov_b_from_abs(SETC + 4, 'r0l'); a.mov_b_from_abs(CNT, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bcc16('d_say')
    a.mov_b_from_abs(KOURS, 'r0l'); a.bne16('o_do')
    a.mov_b_from_abs(KMENU, 'r0l'); a.beq('d_list'); a.mov_b_from_abs(SETC + 7, 'r0l'); a.cmp_b_imm(6, 'r0l'); a.bne16('d_say')
    a.mov_b_from_abs(SETC + 4, 'r0l'); a.extu_w(0); a.mov_w_imm(2, 8); a.jsr(MENU_GO); a.mov_b_imm(0x80, 'r5l'); a.bra16('d_say')
    a.label('d_list')
    a.mov_b_from_abs(SETC + 4, 'r0l'); a.bsr16('setting'); a.mov_l_rr(0, 4); a.bsr16('gather'); a.mov_b_imm(0x82, 'r5l')
    a.mov_b_from_abs(SETC + 7, 'r0l'); a.cmp_b_imm(6, 'r0l'); a.beq('d_free'); a.btst_imm(3, 'r3l'); a.bne16('d_say')
    a.label('d_free'); a.mov_b_from_abs(SETC + 4, 'r0l'); a.extu_w(0); a.mov_w_from_abs(CHOSEN, 1); a.cmp_w_rr(1, 0); a.beq('d_there'); a.jsr(CHOOSE)
    a.label('d_there'); a.mov_b_imm(0x80, 'r5l'); a.mov_b_from_abs(SETC + 7, 'r0l'); a.cmp_b_imm(6, 'r0l'); a.beq('d_say')
    a.mov_b_imm(0x81, 'r5l'); a.mov_l_from_abs(TABLE, 0); a.mov_l_from_abs(KTAB, 1); a.cmp_l_rr(1, 0); a.bne('d_say')             # choosing it led somewhere else
    a.bsr16('number')
    a.mov_l_rr(2, 0); a.jsr(SETVAL); a.mov_b_imm(0x80, 'r5l')
    a.label('d_say'); a.mov_b_from_abs(SETC + 4, 'r0l'); a.dec_b('r0l'); a.mov_b_to_abs('r0l', RK); a.bsr16('begin'); a.mov_b_from_abs(SETC + 6, 'r0l'); a.mov_b_to_abs('r0l', TB + 14); a.mov_b_to_abs('r5l', TB + 15); a.bsr16('end'); a.rts()

    a.label('d_scr')                                                     # open a screen
    a.mov_b_imm(0x84, 'r5l'); a.mov_b_from_abs(KPOP, 'r0l'); a.bne16('d_say'); a.bsr16('number'); a.mov_b_imm(0x83, 'r5l'); a.mov_b_imm(0, 'r3l'); a.cmp_l_imm(0x6C, 2); a.bcc16('d_say')
    a.mov_b_rr('r2l', 'r2l'); a.beq16('d_say'); a.mov_b_from_abs(TB + 10, 'r0l'); a.cmp_b_rr('r2l', 'r0l'); a.beq('d_next'); a.mov_b_from_abs(TB + 11, 'r0l'); a.cmp_b_rr('r2l', 'r0l'); a.beq('d_next')
    a.mov_l_rr(2, 0); a.bsr16('d_open'); a.beq16('d_say'); a.bra('d_busy')
    a.label('d_next'); a.mov_b_imm(1, 'r3l')                              # next door: where Roland's own cursor goes, too
    a.label('d_busy')
    a.mov_b_imm(0x82, 'r5l')
    for v in x['busy']: a.mov_b_from_abs(v, 'r0l'); a.bne16('d_say')
    a.mov_w_from_abs(PENDING, 0); a.mov_w_from_abs(SCR, 1); a.cmp_w_rr(1, 0); a.bne16('d_say')
    a.cmp_b_imm(ARMED, 'r0l'); a.beq16('d_say'); a.mov_b_rr('r3l', 'r3l'); a.bne('d_to'); a.bsr16('d_stay'); a.bne16('d_say'); a.label('d_to')
    a.mov_w_rr(2, 0); a.push_l(2); a.push_l(5); a.jsr(GO); a.pop_l(5); a.pop_l(2); a.mov_w_from_abs(PENDING, 0); a.and_b_imm(0x7F, 'r0h'); a.cmp_w_rr(2, 0); a.bne16('d_say')          # Roland said no (pads are being sampled)
    a.mov_b_imm(0x80, 'r5l'); a.bra16('d_say')
    a.label('d_stay')                                                    # r0l = one of STAY? Z = no
    for n in STAY: a.cmp_b_imm(n, 'r0l'); a.beq16('d_yes')
    a.bra16('d_no')
    a.label('d_open')                                                    # er0 = one of OPEN? Z = no
    for n in OPEN: a.cmp_b_imm(n, 'r0l'); a.beq16('d_yes')
    a.label('d_no')
    a.mov_b_imm(0, 'r0h'); a.rts()
    a.label('d_yes'); a.mov_b_imm(1, 'r0h'); a.rts()

    a.label('d_win')                                                     # YES or NO for the window: as the unit's own key, pressed and let go
    a.mov_b_imm(0x83, 'r5l'); a.mov_b_from_abs(KPOP, 'r0l'); a.beq16('d_say'); a.bsr16('number'); a.mov_w_imm(0xB0, 3); a.mov_l_rr(2, 2); a.beq('d_key')
    a.cmp_l_imm(1, 2); a.bne16('d_say'); a.mov_w_imm(0xB1, 3)
    a.label('d_key'); a.mov_b_from_abs(x['rkr'], 'r0l'); a.mov_b_from_abs(x['rkw'], 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bne16('d_say')    # keys from afar are waiting: not now
    a.bsr('d_put'); a.or_b_imm(0x40, 'r3h'); a.bsr('d_put'); a.mov_b_imm(0x80, 'r5l'); a.bra16('d_say')
    a.label('d_put'); a.mov_b_from_abs(x['rkw'], 'r0l'); a.mov_b_rr('r0l', 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_rr(1, 1); a.add_l_imm(x['rkq'], 1); a.mov_w_st(3, 1); a.inc_b('r0l'); a.and_b_imm(7, 'r0l'); a.mov_b_to_abs('r0l', x['rkw']); a.rts()

    a.label('number')                                                    # the value the glass sent -> er2
    a.mov_l_imm(0, 2)
    for i in range(4):
        if i: a.shl32(2, 7)
        a.mov_b_from_abs(SETC + i, 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 2)
    a.shl32(2, 4); a.raw(b'\x11\xF2\x11\xF2')                             # shar.l #2,er2 twice: the sign
    a.rts()

    # ---- Rosetta's own pages, from the tables of build_v10 (tm_pages)
    a.label('ours')                                                      # -> er0 = 0: not ours. Else FF, page, its tab, 1 = the list of its tabs is open. PREC = its table
    a.mov_w_from_abs(SCR, 0); a.cmp_w_imm(x['screen'], 0); a.bne('z_no'); a.push_l(1); a.push_l(2); a.mov_l_imm(x['pages'], 1); a.mov_b_from_abs(x['page'], 'r0h')
    a.label('z_1'); a.mov_b_ld(1, 'r0l'); a.cmp_b_rr('r0h', 'r0l'); a.beq('z_got'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('z_none'); a.add_l_imm(20, 1); a.bra('z_1')
    a.label('z_got'); a.mov_l_to_abs(1, PREC); a.mov_w_imm(0xFF00, 2); a.mov_b_rr('r0h', 'r2l'); a.mov_w_rr(2, 8 + 2); a.mov_b_imm(0, 'r2l')
    a.mov_b_ld_disp(2, 1, 'r0h'); a.cmp_b_imm(1, 'r0h'); a.bne('z_nm'); a.mov_b_from_abs(x['menu'], 'r2l'); a.label('z_nm')
    a.mov_b_imm(0, 'r2h'); a.cmp_b_imm(2, 'r0h'); a.beq('z_go'); a.mov_b_ld_disp(1, 1, 'r0h'); a.beq('z_go'); a.mov_l_ld_disp(4, 1, 1); a.mov_b_ld(1, 'r2h')      # not the cursor of a list, that is no new page
    a.label('z_go'); a.mov_l_rr(2, 0); a.pop_l(2); a.pop_l(1); a.rts()
    a.label('z_none'); a.pop_l(2); a.pop_l(1)
    a.label('z_no'); a.mov_l_imm(0, 0); a.rts()

    a.label('n_new')                                                     # a new table for it
    sb(1, KOURS); sb(2, KIND); a.mov_l_from_abs(PREC, 4); a.mov_l_ld_disp(8, 4, 0); a.mov_l_to_abs(0, ROWAT); a.mov_l_ld_disp(16, 4, 3)          # er3 = the title
    a.mov_b_ld_disp(1, 4, 'r5l'); a.beq16('n_title')                      # nothing but a name
    a.mov_l_ld_disp(12, 4, 2); a.mov_b_ld_disp(2, 4, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq('n_list')
    a.mov_b_from_abs(KPAGE + 3, 'r0l'); a.beq('n_tab'); a.mov_l_imm(x['menusel'], 0); a.mov_l_to_abs(0, ROWAT)
    a.label('n_list'); sb(3, KIND); sb(1, KMENU); a.mov_b_to_abs('r5l', CNT); a.mov_b_imm(0, 'r5h')
    a.label('n_l1'); a.push_l(3); a.mov_b_rr('r5h', 'r0l'); a.bsr16('entry'); a.mov_l_rr(0, 6); a.mov_b_imm(0x20, 'r3l'); a.bsr16('o_place')
    a.mov_b_rr('r5h', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_st_disp(0, 4, 6); a.mov_l_ld(2, 0); a.bsr16('o_name'); a.mov_l_imm(0, 0); a.add_l_imm(16, 1); a.bsr16('copy15'); a.pop_l(3)
    a.add_l_imm(12, 2); a.inc_b('r5h'); a.cmp_b_rr('r5l', 'r5h'); a.bne('n_l1'); a.bra16('n_title')
    a.label('n_tab'); a.mov_b_from_abs(KPAGE + 2, 'r0l'); a.cmp_b_rr('r5l', 'r0l'); a.bcc16('n_title'); a.mov_b_imm(12, 'r0h'); a.mulxu_b('r0h', 0); a.extu_l(0); a.add_l_rr(0, 2)
    a.mov_l_ld(2, 3); a.mov_l_ld_disp(4, 2, 0); a.beq16('n_title'); a.mov_l_to_abs(0, ROWS); a.mov_b_ld_disp(9, 2, 'r5l'); a.cmp_b_imm(MAXN + 1, 'r5l'); a.bcs('n_fit'); a.mov_b_imm(MAXN, 'r5l'); sb(1, TB + 9); a.label('n_fit'); a.mov_b_to_abs('r5l', CNT); a.mov_b_imm(0, 'r5h')
    a.label('n_r1'); a.push_l(3); a.mov_b_rr('r5h', 'r0l'); a.bsr16('entry'); a.mov_l_rr(0, 6); a.mov_b_rr('r5h', 'r0l'); a.bsr16('o_row'); a.mov_l_rr(0, 4)
    a.mov_b_ld_disp(18, 4, 'r3l'); a.and_b_imm(0x48, 'r3l'); a.bsr16('o_place'); a.mov_b_ld_disp(16, 4, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_st_disp(0, 8, 6)
    a.mov_b_ld_disp(17, 4, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_st_disp(0, 12, 6); a.bsr16('o_value'); a.mov_l_st_disp(0, 4, 6)
    a.bsr16('o_label'); a.bsr16('o_name'); a.bsr16('o_words'); a.mov_l_rr(6, 1); a.add_l_imm(32, 1); a.bsr16('copy15'); a.pop_l(3)
    a.inc_b('r5h'); a.cmp_b_rr('r5l', 'r5h'); a.bne('n_r1')
    a.label('n_title'); a.mov_l_rr(3, 0); a.mov_l_imm(TB + 16, 1); a.bsr16('copy15'); a.bra16('s_kind')
    a.label('o_place'); a.mov_b_rr('r5h', 'r0l'); a.or_b_imm(0x80, 'r0l'); a.mov_b_st('r0l', 6); a.mov_b_imm(0, 'r0l'); a.mov_b_st_disp('r0l', 1, 6); a.mov_b_st_disp('r0l', 2, 6)
    a.mov_b_st_disp('r3l', 3, 6); a.mov_l_imm(0, 0); a.mov_l_st_disp(0, 8, 6); a.mov_l_st_disp(0, 12, 6); a.rts()
    a.label('o_name'); a.mov_l_rr(6, 1); a.add_l_imm(16, 1); a.bsr16('copy15'); a.rts()                                              # text er0 = the name of entry er6
    a.label('o_row'); a.mov_b_imm(20, 'r0h'); a.mulxu_b('r0h', 0); a.extu_l(0); a.push_l(1); a.mov_l_from_abs(ROWS, 1); a.add_l_rr(1, 0); a.pop_l(1); a.rts()       # r0l = k -> er0
    a.label('o_value'); a.mov_l_ld(4, 0); a.mov_b_ld(0, 'r0l'); a.extu_w(0); a.extu_l(0); a.rts()                                       # row er4 -> er0
    a.label('o_label'); a.mov_l_ld_disp(4, 4, 0); a.mov_b_ld_disp(18, 4, 'r1l'); a.btst_imm(0, 'r1l'); a.beq('v_x')                        # row er4 -> er0 = its name
    a.push_l(2); a.mov_l_ld(0, 2); a.mov_b_ld(2, 'r1l'); a.mov_b_ld_disp(5, 0, 'r1h'); a.cmp_b_rr('r1h', 'r1l'); a.bcs('v_in'); a.mov_b_imm(0, 'r1l')
    a.label('v_in'); a.extu_w(1); a.extu_l(1); a.shll_l2(1); a.add_l_rr(1, 0); a.mov_l_ld_disp(6, 0, 0); a.pop_l(2); a.label('v_x'); a.rts()
    a.label('o_words')                                                   # row er4 -> er0 = its value in words (WBUF)
    regs(a.push_l, (2, 3, 4, 5, 6)); a.mov_l_ld_disp(12, 4, 2); a.mov_l_imm(WBUF, 1); a.jsr_ind(2); a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1); regs(a.pop_l, (6, 5, 4, 3, 2)); a.mov_l_imm(WBUF, 0); a.rts()
    a.label('o_put')                                                     # text er0 -> the table at er1, if it is another one (15 letters count)
    regs(a.push_l, (0, 1)); a.mov_b_imm(15, 'r3l')
    a.label('j_1'); a.mov_b_ldinc(0, 'r2l'); a.mov_b_ldinc(1, 'r2h'); a.cmp_b_rr('r2l', 'r2h'); a.bne('j_no'); a.mov_b_rr('r2l', 'r2l'); a.beq('j_yes'); a.dec_b('r3l'); a.bne('j_1')
    a.label('j_yes'); regs(a.pop_l, (1, 0)); a.rts()
    a.label('j_no'); a.bsr16('begin'); regs(a.pop_l, (1, 0)); a.bsr16('copy15'); a.bsr16('end'); a.mov_l_rr(1, 0); a.bsr16('mark'); a.rts()

    a.label('o_fresh')                                                   # one row a pass
    a.mov_b_from_abs(CNT, 'r1l'); a.beq16('f_x'); a.mov_b_from_abs(RK, 'r0l'); a.inc_b('r0l'); a.cmp_b_rr('r1l', 'r0l'); a.bcs('y_k'); a.mov_b_imm(0, 'r0l')
    a.label('y_k'); a.mov_b_to_abs('r0l', RK); a.mov_b_rr('r0l', 'r5h'); a.bsr16('entry'); a.mov_l_rr(0, 6); a.mov_b_rr('r5h', 'r0l'); a.bsr16('o_row'); a.mov_l_rr(0, 4)
    a.bsr16('o_value'); a.mov_l_ld_disp(4, 6, 1); a.cmp_l_rr(0, 1); a.beq('y_1'); a.mov_l_rr(0, 3); a.bsr16('begin'); a.mov_l_st_disp(3, 4, 6); a.bsr16('end'); a.mov_l_rr(6, 0); a.bsr16('mark')
    a.label('y_1'); a.bsr16('o_label'); a.mov_l_rr(6, 1); a.add_l_imm(16, 1); a.bsr16('o_put'); a.bsr16('o_words'); a.mov_l_rr(6, 1); a.add_l_imm(32, 1); a.bsr16('o_put'); a.bra16('f_x')

    a.label('o_do')                                                      # an order for a page of ours: k is good, r5l is the answer so far (83h)
    a.mov_b_from_abs(SETC + 4, 'r5h'); a.mov_b_from_abs(SETC + 7, 'r0l'); a.cmp_b_imm(6, 'r0l'); a.beq16('m_go')
    a.mov_b_from_abs(KMENU, 'r0l'); a.bne16('d_say')                      # a question has no value
    a.mov_b_imm(0x82, 'r5l'); a.mov_b_rr('r5h', 'r0l'); a.bsr16('o_row'); a.mov_l_rr(0, 4); a.mov_b_ld_disp(18, 4, 'r0l'); a.and_b_imm(0x48, 'r0l'); a.bne16('d_say')
    a.bsr16('number'); a.mov_b_ld_disp(16, 4, 'r0l'); a.extu_w(0); a.extu_l(0); a.cmp_l_rr(0, 2); a.blt('m_lim'); a.mov_b_ld_disp(17, 4, 'r0l'); a.cmp_l_rr(0, 2); a.bgt('m_lim'); a.mov_l_rr(2, 0)
    a.label('m_lim'); a.mov_l_from_abs(ROWAT, 1); a.mov_b_st('r5h', 1)
    a.mov_l_ld(4, 1); a.mov_b_ld(1, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.beq('m_go'); a.mov_b_st('r0l', 1); sb(1, x['remkey'])               # as a key over Wi-Fi
    a.mov_l_ld_disp(8, 4, 2); a.beq('m_go'); a.push_l(5); a.jsr_ind(2); a.pop_l(5)
    a.label('m_go'); a.mov_l_from_abs(ROWAT, 1); a.mov_b_st('r5h', 1); sb(0, x['msg'])
    a.mov_w_from_abs(SCR, 0); a.mov_w_from_abs(PENDING, 1); a.cmp_w_rr(1, 0); a.bne('m_say'); a.push_l(5); a.jsr(x['draw']); a.pop_l(5)
    a.label('m_say'); a.mov_b_imm(0x80, 'r5l'); a.bra16('d_say')

    # ---- the name of a setting: the nearest text that Roland's picture list of this page writes left of it in the same row. r0l = row, r0h = column; FFFF = the title (and the pages next door).
    # -> LPTR (0 = none). Keeps er1-er6
    a.label('find')
    regs(a.push_l, range(1, 7)); a.mov_b_to_abs('r0l', LROW); a.mov_b_to_abs('r0h', LCOL)
    a.mov_l_imm(0, 1); a.mov_l_to_abs(1, LPTR); a.mov_b_imm(0, 'r1l'); a.mov_b_to_abs('r1l', LBEST); a.mov_b_to_abs('r1l', LDEEP)
    a.cmp_w_imm(0xFFFF, 0); a.beq('l_go'); a.and_b_imm(0x60, 'r0l'); a.bne16('l_x')                                              # boxes: no
    a.label('l_go'); a.mov_l_from_abs(ROOT, 4); a.bsr16('walk')
    a.label('l_x'); regs(a.pop_l, range(6, 0, -1)); a.rts()
    a.label('walk')                                                      # er4 = a picture list: 8 bytes each, flash only
    a.cmp_l_imm(0x100000, 4); a.bcs16('k_x'); a.cmp_l_imm(0x1C0000, 4); a.bcc16('k_x'); a.mov_b_from_abs(LDEEP, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.bcc16('k_x')
    a.inc_b('r0l'); a.mov_b_to_abs('r0l', LDEEP); a.mov_b_imm(80, 'r6h')
    a.label('k_1'); a.mov_w_ld(4, 2); a.mov_w_disp(2, 4, 3); a.mov_l_ld_disp(4, 4, 5); a.mov_b_rr('r2h', 'r0h'); a.and_b_imm(0xF8, 'r0h')
    a.cmp_b_imm(0xF8, 'r0h'); a.beq16('k_end'); a.cmp_b_imm(0xF0, 'r0h'); a.bne('k_2')
    a.push_l(4); a.push_l(6); a.mov_l_rr(5, 4); a.bsr16('walk'); a.pop_l(6); a.pop_l(4); a.bra16('k_next')
    a.label('k_2'); a.mov_b_from_abs(LCOL, 'r1h'); a.mov_b_from_abs(LROW, 'r1l'); a.cmp_w_imm(0xFFFF, 1); a.beq('k_title')
    a.cmp_b_imm(0, 'r0h'); a.bne('k_3'); a.mov_b_rr('r3h', 'r0l'); a.and_b_imm(0x60, 'r0l'); a.bne16('k_next'); a.cmp_b_rr('r3l', 'r1l'); a.bne16('k_next'); a.bsr16('better'); a.bra16('k_next')
    a.label('k_3'); a.cmp_b_imm(0x48, 'r0h'); a.bne16('k_next')           # a column of names: row after row, from row r3l on
    a.label('k_col'); a.mov_l_ld(5, 0); a.beq16('k_next'); a.mov_b_rr('r3l', 'r0l'); a.or_b_imm(0x80, 'r0l'); a.cmp_b_rr('r0l', 'r1l'); a.beq('k_hit')
    a.inc_b('r3l'); a.adds4(5); a.bra('k_col')
    a.label('k_hit'); a.mov_l_ld(5, 5); a.bsr16('better'); a.bra('k_next')
    a.label('k_title'); a.cmp_b_imm(0x80, 'r0h'); a.beq('k_t'); a.cmp_b_imm(0x50, 'r0h'); a.bne('k_next'); a.mov_w_imm(0, 2); a.mov_w_imm(0, 3)
    a.label('k_t'); a.cmp_l_imm(0, 5); a.beq('k_t0'); a.mov_l_to_abs(5, LPTR)
    a.label('k_t0'); a.mov_b_rr('r2l', 'r2h'); a.mov_b_rr('r3l', 'r2l'); a.mov_w_to_abs(2, TB + 10)
    a.label('k_next'); a.add_l_imm(8, 4); a.dec_b('r6h'); a.bne16('k_1')
    a.label('k_end'); a.mov_b_from_abs(LDEEP, 'r0l'); a.dec_b('r0l'); a.mov_b_to_abs('r0l', LDEEP)
    a.label('k_x'); a.rts()
    a.label('better')                                                    # text er5 at column r2l: left of the setting, and nothing nearer so far?
    a.cmp_b_rr('r1h', 'r2l'); a.bcc('b_x'); a.mov_b_from_abs(LBEST, 'r0l'); a.cmp_b_rr('r0l', 'r2l'); a.bcs('b_x')
    a.push_l(5); a.mov_b_imm(0x20, 'r0l')                                # its last letter that is no space: none, or one that only ties two numbers together ("Bank  -", "Hz/"): not a name
    a.label('b_1'); a.mov_b_ldinc(5, 'r0h'); a.beq('b_2'); a.cmp_b_imm(0x20, 'r0h'); a.beq('b_1'); a.mov_b_rr('r0h', 'r0l'); a.bra('b_1')
    a.label('b_2'); a.pop_l(5)
    for c in b' -/': a.cmp_b_imm(c, 'r0l'); a.beq('b_x')
    a.mov_b_to_abs('r2l', LBEST); a.mov_l_to_abs(5, LPTR); a.label('b_x'); a.rts()

    # ---- Roland draws the value of setting er6 (0x128DA8). In front of it: er0 = the value. The letters go through `tee` from here to `out`
    a.label('in')
    a.mov_l_rr(0, 5); a.mov_b_from_abs(TMON, 'r0l'); a.bne('i_on')
    a.label('i_x'); a.mov_w_rr(8 + 4, 0); a.rts()                         # as the two instructions that were here: er5 = the value, r0 = e4
    a.label('i_on'); regs(a.push_l, (1, 2, 3, 4, 5, 6)); a.push_l(6); a.bsr16('sync'); a.pop_l(6); a.mov_b_from_abs(KMENU, 'r0l'); a.mov_b_from_abs(KOURS, 'r0h'); a.or_b_rr('r0h', 'r0l'); a.bne16('i_no')
    a.mov_l_from_abs(KTAB, 1); a.mov_l_rr(6, 0); a.cmp_l_rr(1, 0); a.bcs16('i_no'); a.sub_l(1, 0); a.cmp_l_imm(22 * MAXN, 0); a.bcc16('i_no')
    a.mov_b_imm(22, 'r1l'); a.divxu_b('r1l', 0); a.mov_b_from_abs(CNT, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.bcc16('i_no'); a.cmp_b_imm(0, 'r0h'); a.bne16('i_no')
    a.mov_l_ld_disp(14, 6, 1); a.cmp_l_imm(NAME, 1); a.bne('i_nn'); a.mov_b_rr('r0l', 'r1l'); a.dec_b('r1l'); a.mov_b_to_abs('r1l', RK); a.label('i_nn')       # maybe another letter: this one is looked at next
    a.bsr16('entry'); a.add_l_imm(32, 0); a.mov_l_to_abs(0, TDST)
    a.mov_b_ld_disp(3, 6, 'r0l'); a.mov_b_rr('r0l', 'r0h'); a.and_b_imm(0x60, 'r0h'); a.mov_b_to_abs('r0h', TPIX); a.cmp_b_imm(0x60, 'r0h'); a.bne('i_row'); a.and_b_imm(0x9F, 'r0l')
    a.label('i_row'); a.mov_b_to_abs('r0l', TROW); a.mov_b_ld_disp(2, 6, 'r0l'); a.mov_b_to_abs('r0l', TX0); sb(0, TN); a.mov_b_to_abs('r0l', TANY)
    a.mov_l_imm(0x20202020, 0)
    for i in range(0, 16, 4): a.mov_l_to_abs(0, TBUF + i)
    a.mov_b_from_abs(TACT, 'r0l'); a.bne('i_tee')                         # inside another one: that one is over
    for v, keep, own in ((CUR1, OC1, 'cur1'), (CUR2, OC2, 'cur2')): a.mov_l_from_abs(v, 0); a.mov_l_to_abs(0, keep); a.raw(b'\x7A\x00\x5A'); a.items.append(('abs24', own)); a.mov_l_to_abs(0, v)
    a.label('i_tee'); a.bsr16('tap'); sb(1, TACT)
    a.label('i_no'); regs(a.pop_l, (6, 5, 4, 3, 2, 1)); a.bra16('i_x')
    a.label('tap')                                                       # from now on every letter goes by `tee`
    a.mov_l_from_abs(CHARFN, 0); a.raw(b'\x7A\x01'); a.dc_l('tee'); a.cmp_l_rr(1, 0); a.beq('a_x'); a.mov_l_to_abs(0, ORIG); a.mov_l_to_abs(1, CHARFN); a.label('a_x'); a.rts()
    # the value writes at another place: r0l = column, r0h = row. The boot ROM's own one first (uses er0, er1), then: where is that in the words?
    a.label('cur1'); a.push_w(0); a.mov_l_from_abs(OC1, 1); a.mov_b_imm(0, 'r0h'); a.bra('e_go')
    a.label('cur2'); a.push_w(0); a.mov_l_from_abs(OC2, 1); a.mov_b_imm(0x60, 'r0h')
    a.label('e_go'); a.push_w(0); a.mov_w_disp(2, 7, 0); a.shl32(1, 8); a.shr32(1, 8); a.jsr_ind(1); a.bsr('tap'); a.pop_w(1); a.pop_w(0); a.push_l(2)
    a.mov_b_from_abs(TPIX, 'r2l'); a.cmp_b_imm(0x60, 'r2l'); a.beq('e_pix'); a.mov_b_imm(0, 'r2l'); a.label('e_pix'); a.mov_b_imm(0xFF, 'r2h')
    a.cmp_b_rr('r1h', 'r2l'); a.bne('e_say'); a.mov_b_from_abs(TROW, 'r1l'); a.cmp_b_rr('r1l', 'r0h'); a.bne('e_say')                                 # in another row: not ours
    a.mov_b_from_abs(TX0, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.bcc('e_right'); a.mov_b_from_abs(TANY, 'r1l'); a.bne('e_say')                                    # left of it: only as the first thing
    a.mov_b_to_abs('r0l', TX0); a.mov_b_rr('r0l', 'r1l')
    a.label('e_right'); a.sub_b_rr('r1l', 'r0l'); a.mov_b_rr('r0l', 'r2h'); a.cmp_b_imm(0, 'r2l'); a.beq('e_say'); a.extu_w(0); a.mov_b_imm(6, 'r1l'); a.divxu_b('r1l', 0); a.mov_b_rr('r0l', 'r2h')
    a.label('e_say'); a.mov_b_to_abs('r2h', TN); a.pop_l(2); a.rts()
    a.label('tee')                                                       # r0l = the letter, r2h = dark on light; er0-er3 are free
    a.mov_b_from_abs(TN, 'r1l'); a.cmp_b_imm(15, 'r1l'); a.bcc('t_x'); a.extu_w(1); a.extu_l(1); a.add_l_imm(TBUF, 1); a.mov_b_rr('r0l', 'r0h'); a.bne('t_st'); a.mov_b_imm(0x20, 'r0h')
    a.label('t_st'); a.mov_b_st('r0h', 1); a.mov_b_from_abs(TN, 'r1l'); a.inc_b('r1l'); a.mov_b_to_abs('r1l', TN); a.mov_b_to_abs('r0h', TANY)
    a.label('t_x'); a.mov_l_from_abs(ORIG, 3); a.raw(b'\x59\x30')         # jmp @er3
    a.label('out')
    a.mov_b_from_abs(TACT, 'r0l'); a.beq16('o_x'); regs(a.push_l, (1, 2, 3)); sb(0, TACT)
    for v, keep in ((CUR1, OC1), (CUR2, OC2)): a.mov_l_from_abs(keep, 0); a.mov_l_to_abs(0, v)
    a.mov_l_from_abs(CHARFN, 0); a.raw(b'\x7A\x01'); a.dc_l('tee'); a.cmp_l_rr(1, 0); a.bne('o_own'); a.mov_l_from_abs(ORIG, 0); a.mov_l_to_abs(0, CHARFN); a.label('o_own')
    a.mov_b_from_abs(TANY, 'r0l'); a.beq16('o_y')
    a.mov_l_ld_disp(14, 6, 0); a.cmp_l_imm(NAME, 0); a.bne('o_nn'); a.mov_l_imm(0x20202020, 0)                               # a name: from the memory. Roland draws the letter under the cursor once more, in boxes at another place
    for i in range(0, 16, 4): a.mov_l_to_abs(0, TBUF + i)
    a.mov_l_rr(6, 0); a.jsr(PADOFF); a.mov_l_ld_disp(6, 6, 1); a.add_l_rr(1, 0); a.mov_l_imm(TBUF, 1); a.mov_b_ld_disp(4, 6, 'r3l'); a.cmp_b_imm(16, 'r3l'); a.bcs('o_n1'); a.mov_b_imm(15, 'r3l')
    a.label('o_n1'); a.mov_b_ldinc(0, 'r2l'); a.bne('o_n2'); a.mov_b_imm(0x20, 'r2l'); a.label('o_n2'); a.mov_b_st('r2l', 1); a.adds1(1); a.dec_b('r3l'); a.bne('o_n1')
    a.label('o_nn'); a.mov_l_imm(TBUF + 15, 0); a.mov_b_imm(15, 'r3l')                          # the spaces at both ends off
    a.label('o_t'); a.mov_b_imm(0, 'r1l'); a.mov_b_st('r1l', 0); a.subs1(0); a.dec_b('r3l'); a.bmi('o_lead'); a.mov_b_ld(0, 'r1l'); a.cmp_b_imm(0x20, 'r1l'); a.beq('o_t')
    a.label('o_lead'); a.mov_l_imm(TBUF, 0); a.label('o_l'); a.mov_b_ld(0, 'r1l'); a.cmp_b_imm(0x20, 'r1l'); a.bne('o_cmp'); a.adds1(0); a.bra('o_l')
    a.label('o_cmp'); a.mov_l_rr(0, 3); a.mov_l_from_abs(TDST, 1)
    a.label('o_1'); a.mov_b_ldinc(0, 'r2l'); a.mov_b_ldinc(1, 'r2h'); a.cmp_b_rr('r2l', 'r2h'); a.bne('o_new'); a.mov_b_rr('r2l', 'r2l'); a.bne('o_1'); a.bra('o_y')
    a.label('o_new'); a.bsr16('begin'); a.mov_l_rr(3, 0); a.mov_l_from_abs(TDST, 1); a.bsr16('copy15'); a.bsr16('end'); a.mov_l_from_abs(TDST, 0); a.bsr16('mark')
    a.label('o_y'); regs(a.pop_l, (3, 2, 1))
    a.label('o_x'); a.mov_b_ld_disp(3, 6, 'r5l'); a.rts()                 # the instruction that was here
    return a


def apply(img, x):
    a = code(x); blob = a.assemble(); o = BASE - 0x100000
    assert len(blob) <= ROOM and not any(img[o:o + ROOM]), 'touch_os: no room (%d)' % len(blob)
    assert WBUF + 0x28 <= BLOCKS and BLOCKS + 2 * BLK <= READY and TB + HEAD + ENT * MAXN + 2 <= V
    img[o:o + len(blob)] = blob
    for site, was, at in ((SITE_IN, '0f850dc0', 8), (SITE_OUT, '6e6d0003', 12)):
        s = site - 0x100000; assert bytes(img[s:s + 4]).hex() == was, 'touch_os: site %06X' % site
        img[s:s + 4] = b'\x5E' + (BASE + at).to_bytes(3, 'big')
    return a.labels, len(blob)
