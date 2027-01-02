"""The OS and the touch screen (touch_os.py), Rosetta's own pages, in the emulator: python -I tools/test_touch_pages.py work/build/sp808_v10.bin
(Roland's pages: test_touch.py, needs your own boot ROM.) The image must come from the source that is here now: the rows are compared with the tables in build_v10.py.

Every tab of every page: names, limits and values against the source, the words against what the OS itself writes on the LCD. Every row set from the glass: lowest, highest, the middle,
one too much and one too little, against the same step made with the unit's own key: memory, picture, and what went to the DSP must be the same. Then: rows that are only to read,
the ones a touch may not change, the home tiles, the tab lists, pages without rows, old orders."""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_v10, touch_os as T, wu_os as wu
B = test_v10.bm
PNO = dict(lo=B.P_LSET, ks=B.P_KSET, dd=B.P_DDS, rt=B.P_ROUTE, lb=B.P_LAB, mf=B.P_MFX)
NOT_BY_GLASS = ('cd_go', 'sw_go', 'up_row')
# what may differ: the glass's table and registers, "the last key came from afar", the key itself and its step, the clock, the two places where numbers are written out, the stacks
OWN = ((T.TB, 0x600), (B.RM_REG, 16), (wu.REMKEY, 1), (B.KEY_EVENT, 2), (B.KSTEP, 1), (B.MIDI_NOTE, 2), (0x40185E, 4), (B.NUMBUF, 8), (B.KROW, 40), (0x43E800, 0x900), (0x43F700, 0x100))


PARTS = 11


def main(image):                                                         # twelve at once: every eleventh tab and every eleventh row, the single cases are number 11
    P = [subprocess.Popen([sys.executable, '-I', os.path.abspath(__file__), image, str(n)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for n in range(PARTS + 1)]
    for q in P: print(q.communicate()[0], end='')
    bad = sum(q.returncode != 0 for q in P); print('FAIL %d of %d parts' % (bad, len(P)) if bad else 'ALL OK'); assert not bad


def part(image, PART):
    img = open(image, 'rb').read(); sim = test_v10.KeysSim(img, B.build()[1]); e, L = sim.e, sim.L; fails = []; e.ww(T.PENDING, B.SCREEN); e.ww(T.SCR, B.SCREEN)
    for a, v in T.INIT: e.wb(a, v)
    clock = [1000]; ticks = [0]                  # time stands still, but not for a key that waits
    def now(e): clock[0] += ticks[0]; e.s32(0, clock[0])
    e.stubs[L['now_ms0']] = now; e.stubs[B.FX_LOC_APPLY] = lambda e: sim.routing.append((0, 'location', e.rb(B.MIXER_LOC_IDX), e.rb(B.MIXER_LOC_FLAGS))); gone = {}; most = [0]
    e.stubs[B.SLD_SWAP] = lambda e: (e.wb(B.SLD_SONG, e.rb(B.SLD_SONG) ^ 4), sim.routing.append((0, 'slider')))       # Roland's two routines behind MIC SLIDER MOVES and CLICK LEVEL
    e.stubs[B.CLK_LEVEL] = lambda e: sim.routing.append((0, 'metro level', e.rb(B.CLK_VOL)))
    for at in (B.CLK_HI, B.CLK_LO): e.stubs[at] = lambda e, at=at: sim.routing.append((0, 'click', at))

    def check(ok, *what):
        if not ok: fails.append(what); print('FAIL', *[str(w)[:300] for w in what], flush=True)
    text = lambda a: bytes(e.rb(a + i) for i in range(16)).split(b'\0')[0].decode('latin1')
    def look():
        n, ln, q = e.rb(T.TB + 7), e.rw(T.TB + 12), e.rb(T.TB + 2); assert ln == 34 + 48 * n and e.rb(T.TB + ln - 2) == q and e.rb(T.TB + ln - 1) == q ^ 255, 'the ends of the table'
        t = dict(pg=e.rb(T.TB + 3), kind=e.rb(T.TB + 6), chosen=e.rb(T.TB + 8), more=e.rb(T.TB + 9), ans=(e.rb(T.TB + 14), e.rb(T.TB + 15)), title=text(T.TB + 16), set=[])
        for k in range(n):
            a = T.TB + 32 + 48 * k; t['set'].append([e.rb(a), e.rb(a + 3)] + [e.rl(a + 4 * j) for j in (1, 2, 3)] + [text(a + 16), text(a + 32)])
        return t
    def run(n=1):
        for _ in range(n):
            keep = [0x11111111 * (j + 1) for j in range(7)]; e.er[:7] = list(keep); e.steps = 0; e.call(T.BASE); most[0] = max(most[0], e.steps); assert e.er[1:7] == keep[1:], 'registers'
    def cc(*pairs):
        at = int.from_bytes(img[B.MIDI_CC_SLOT - 0x100000:][:4], 'big')
        for c, v in pairs: e.wb(B.MIDI_NOTE, c); e.wb(B.MIDI_VEL, v); e.er[:7] = [7] * 7; e.er[0] = 15; e.steps = 0; e.call(at)
    def order(cmd, k, v, pg, tag, bad=0):
        r = [v >> 21 - 7 * j & 127 for j in range(4)] + [k, pg, tag]; s1 = s2 = 0
        for b in r + [cmd]: s1 += b; s2 += s1
        cc(*((20 + j, b) for j, b in enumerate(r)), (27, s2 + 0x15 + bad & 127), (30, cmd))
    def key(k): e.ww(B.KEY_EVENT, k); ticks[0] = 1; sim.call('menu', 9); ticks[0] = 0; clock[0] = 1000
    def page(no, tab=None, t=0, cur=None, c=0, menu=0):
        e.wb(B.PAGE, no); e.wb(B.KDMENU, menu); e.wb(B.MSG, 0)
        if tab: e.wb(tab, t)
        if cur: e.wb(cur, c)
    def drawn(cur, n):                                                   # the words of every row, as the OS writes them
        got = {}
        def see(e):
            if e.pc == L['dd_rval']: got[e.rb(B.KDTOP) + (e.rb(B.KDY) - 9) // 8] = bytes(e.rb(B.KROW + i) for i in range(40)).split(b'\0')[0].decode('latin1')
        old, e.on_step = e.on_step, see
        for c in range(n): e.wb(cur, c); sim.call('draw')
        e.on_step = old; e.wb(cur, 0); return got

    nrow = nset = ntab = no = nall = 0; cc((30, 4)); ram0 = bytes(e.ram)
    for P in B.MAC_PAGES:
        for ti, (desc, items) in enumerate(P['tabs']):
            no += 1; mine = no % PARTS == PART
            e.ram[:] = ram0; where = P['name'] + ': ' + desc; rows = [] if isinstance(items, str) else [k for k in range(min(len(items), T.MAXN)) if (nall + k) % PARTS == PART]; nall += 0 if isinstance(items, str) else len(items)
            if not mine and not rows: continue
            page(PNO[P['pid']], P['tab'], ti, P['cur']); run(3); t = look(); ntab += mine
            check(t['kind'] == 2 and t['title'] == desc[:15] and t['ans'] == (0, 0), where, t)
            if isinstance(items, str): check(not t['set'], where, 'has rows'); continue
            n = min(len(items), T.MAXN); check(len(t['set']) == n and t['more'] == (len(items) > n) and t['chosen'] == 0, where, 'rows', t); got = drawn(P['cur'], len(items)) if mine else {}
            for k, ((lbl, var, lo, hi, ap, disp), s) in enumerate(zip(items, t['set'])):
                if var == B.MON: hi = 2                                  # ENGINE: effect files are not for the glass (v2.49)
                if not mine: break
                nrow += 1; name = lbl if isinstance(lbl, str) else lbl[2][e.rb(lbl[1])]; ro = ap == 'ro' or ap in NOT_BY_GLASS
                check(s == [0x80 + k, 0x40 if ap == 'ro' else 8 if ro else 0, e.rb(var), lo, hi, name[:15], got[k][:15]], where, name, s, got.get(k))
            e.ram[:] = ram0; page(PNO[P['pid']], P['tab'], ti, P['cur'], len(items) - 1); run(2); u = look(); check(u['pg'] == t['pg'] and u['chosen'] == len(items) - 1, where, 'the cursor is no new page')
            base = bytes(e.ram)
            for k, (lbl, var, lo, hi, ap, disp) in enumerate(items[:n]):
                if var == B.MON: hi = 2                                  # ENGINE: effect files are not for the glass (v2.49)
                if k not in rows: continue
                name = '%s %d %s' % (where, k, lbl if isinstance(lbl, str) else lbl[2][0])
                if ap == 'ro' or ap in NOT_BY_GLASS:
                    e.ram[:] = base; was = e.rb(var); order(5, k, was ^ 1, t['pg'], 40); run(); q = look(); check(q['ans'] == (40, 0x82) and e.rb(var) == was and q['chosen'] == len(items) - 1, name, 'may not be set', q['ans'])
                    order(6, k, 0, t['pg'], 41); run(); q = look(); check(q['ans'] == (41, 0x80) and q['chosen'] == k and e.rb(var) == was, name, 'may be chosen'); continue
                for v in sorted({lo - 1, lo, (lo + hi) // 2, hi, hi + 1}):
                    want = min(max(v, lo), hi); v0 = want - 1 if want > lo else want + 1; res = []
                    try:
                        for glass in (1, 0):
                            e.ram[:] = base; e.wb(var, v0); sim.dsp_log.clear(); sim.routing.clear(); prog = list(sim.prog)
                            if glass: run(2); order(5, k, v, t['pg'], 42); ticks[0] = 1; run(); ticks[0] = 0; clock[0] = 1000; q = look(); e.wb(T.RK, k - 1 & 255 if k else n - 1); run(); q2 = look()
                            else: e.wb(P['cur'], k); key(B.K_RIGHT if want > v0 else B.K_LEFT)
                            m = bytearray(e.ram[:0x40000])
                            for at, c in OWN: m[at - 0x400000:at - 0x400000 + c] = bytes(c)
                            res.append((m, [x[1:] for x in sim.dsp_log], [x[1:] for x in sim.routing], list(sim.prog))); sim.prog[:] = prog
                    except (RuntimeError, AssertionError) as x: gone[name] = repr(x)[:80]; ticks[0] = 0; clock[0] = 1000; break
                    nset += 1; a, b = res; check(q['ans'] == (42, 0x80) and q['chosen'] == k, name, v, 'answer', q['ans'], q['chosen'])
                    if a[0] != b[0]: check(False, name, v, 'the glass left other bytes than the key', [hex(0x400000 + j) for j in range(0x40000) if a[0][j] != b[0][j]][:8])
                    check(a[1:] == b[1:], name, v, 'the DSP got something else'); check(q2['set'][k][2] == e.rb(var), name, v, 'the table does not follow', q2['set'][k], e.rb(var))
    if PART < PARTS: print('%d tabs, %d rows, %d set from the glass, not possible here: %s' % (ntab, nrow, nset, gone)); return fails

    # the tab lists: a list to choose from, ENTER opens what was chosen
    for P in B.MAC_PAGES:
        if not P.get('menu', True): continue
        e.ram[:] = ram0; page(PNO[P['pid']], P['tab'], 0, P['cur']); run(2); t = look(); key(B.K_ENTER); run(2); q = look()
        check(q['kind'] == 3 and q['pg'] != t['pg'] and q['title'] == P['name'] and [s[5] for s in q['set']] == [d[:15] for d, _ in P['tabs']][:T.MAXN] and all(s[1] == 0x20 for s in q['set']), P['name'], 'tab list', q)
        k = len(q['set']) - 1; order(5, k, 1, q['pg'], 50); run(); check(look()['ans'] == (50, 0x83), P['name'], 'a tab has no value')
        order(6, k, 0, q['pg'], 51); run(); r = look(); check(r['ans'] == (51, 0x80) and r['chosen'] == k and r['pg'] == q['pg'], P['name'], 'choose a tab', r); key(B.K_ENTER); run(2); r = look()
        check(r['kind'] == 2 and r['title'] == P['tabs'][k][0][:15], P['name'], 'open it', r)
    # home
    e.ram[:] = ram0; page(B.P_HOME); e.wb(B.CUR, 0); run(2); t = look(); check(t['kind'] == 3 and [s[5] for s in t['set']] == [n for _, n in B.TILES] and t['title'] == 'ROSETTA', 'home', t)
    for k, (ic, nm) in enumerate(B.TILES):
        e.ram[:] = ram0; page(B.P_HOME); e.wb(B.CUR, 0); run(2); q = look(); order(6, k, 0, q['pg'], k); run(); r = look(); check(r['ans'] == (k, 0x80) and r['chosen'] == k and e.rb(B.CUR) == k, 'tile', nm, r)
        if ic in ('mpc', 'loop', 'keys', 'sys'): continue
        key(B.K_ENTER); run(2); r = look(); check(r['pg'] != q['pg'] and r['kind'] in (2, 3), nm, 'opens', r)
    # pages without rows; another page's number, no such row
    for no, nm in ((B.P_MPC, 'MPC'), (B.P_LOOP, 'LOOP'), (B.P_KEYS, 'KEYS'), (B.P_TUNE, 'TUNER')):
        e.ram[:] = ram0; page(no); run(3); t = look(); check((t['kind'], t['title'], t['set']) == (2, nm, []), nm, t); order(5, 0, 1, t['pg'], 60); run(); check(look()['ans'] == (60, 0x83), nm, 'no row')
    e.ram[:] = ram0; page(B.P_DDS, B.KDTAB, 0, B.KDCUR); run(2); t = look(); page(B.P_DDS, B.KDTAB, 2, B.KDCUR); order(5, 0, 9, t['pg'], 61); m = e.rb(B.KATT); run(); check(look()['ans'] == (61, 0x81) and e.rb(B.KATT) == m, 'an order for the page before')
    for k in (6, 24, 127): order(5, k, 1, look()['pg'], 62); run(); check(look()['ans'] == (62, 0x83), 'no row %d' % k)
    # a name that hangs on a value: TYPE changes, the names of the rows below follow
    e.ram[:] = ram0; page(B.P_MFX, B.MTAB, 1, B.MFCUR); run(12); seen = []
    for ty in range(B.MF_NT): e.wb(B.MTYPE, ty); run(12); seen.append([s[5] for s in look()['set'][1:4]])
    check(seen == [list(x) for x in B.MF_PNAMES], 'names by TYPE', seen)
    # nobody there
    clock[0] += 3100; run(); e.steps = 0; e.call(T.BASE); idle = e.steps; check(look()['kind'] == 0 and idle < 10, 'gone', idle)
    check(not e.odd, 'odd accesses', list(e.odd)[:4]); clock[0] = 1000; cost = []
    for no, tab, t in ((B.P_LOOP, None, 0), (B.P_LSET, B.LSTAB, 0), (B.P_MFX, B.MTAB, 5)):
        e.ram[:] = ram0; page(no, tab, t); most[0] = 0; run(); a = most[0]; run(); most[0] = 0; run(30); cost.append((a, most[0]))
    print('steps in a pass, a new page / after that: LOOP %d / %d, LOOP SETUP %d / %d, NARRATOR %d / %d; %d without a glass' % (*cost[0], *cost[1], *cost[2], idle)); return fails


if __name__ == '__main__': sys.exit(bool(part(sys.argv[1], int(sys.argv[2])))) if len(sys.argv) > 2 and sys.argv[2].isdigit() else main(sys.argv[1])
