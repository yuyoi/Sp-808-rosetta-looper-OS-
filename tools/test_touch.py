"""The OS and the touch screen (touch_os.py), in the emulator with Roland's code and your own boot ROM:
python -I tools/test_touch.py work/build/sp808_v10.bin dump/BOOTROM.BIN dump/BOOTRAM.BIN

On every page that has settings: what the table says against Roland's own list, the picture on the LCD with and without the glass byte by byte, and every setting set from the glass:
lowest, highest, the middle and one too much, against what Roland's function for the dial leaves behind. Then: locked, another page, a window, gone after 3 s, garbage."""
import os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h8emu, ui_map, touch_os as T
PARTS = 8
if len(sys.argv) not in (4, 5): sys.exit(__doc__)
if len(sys.argv) < 5:                                                     # eight at once: every eighth page, the single cases are number 8
    import subprocess
    P = [subprocess.Popen([sys.executable, '-I', __file__, *sys.argv[1:4], str(n)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for n in range(PARTS + 1)]
    for q in P: print(q.communicate()[0], end='')
    bad = sum(q.returncode != 0 for q in P); print('%d of %d parts FAIL' % (bad, len(P)) if bad else 'ALL OK'); sys.exit(bool(bad))
PART = int(sys.argv[4])
img, boot, bram = (open(f, 'rb').read() for f in sys.argv[1:4]); bram = bram[8:]
import build_v10 as B
REG, fails = B.RM_REG, []; LCD, LCDN = 0x4018AA, 24 * 72
clock = [1000]
# what may differ between the glass and the dial: our registers and table, the last entry drawn, the boot ROM's place on the LCD, the emulator's stack
OWN = ((REG, 16), (T.TB, 0x700), (B.MIDI_NOTE, 2), (0x426D40, 4), (0x401EC0, 0x80), (0x43E800, 0x900))


def check(ok, *what):
    if not ok: fails.append(what); print('FAIL', *what)


def emu():
    e = h8emu.Emu(img); e.boot = boot; e.native = [(0, 0x1C0000), (0x400000, 0x400600)]; e.ram[:len(bram)] = bram
    for a, v in T.INIT: e.wb(a, v)
    e.wl(0x427966, 0x141D14)                                             # the song stands still (0x141C14)
    return e


def clk(e): e.er[0] = clock[0]


def start(i):                                                            # page i open, drawn by Roland
    e = emu(); e.stubs[NOWAT] = clk; r = ui_map.rd(img, ui_map.SCREENS + 22 * i, 22); p = int.from_bytes(r[8:12], 'big')
    for k, b in enumerate(r): e.wb(0x4278E0 + k, b)
    e.ww(T.SCR, i); e.ww(T.PENDING, i); e.wl(T.RECORD, 0x4278E0); e.wl(T.TABLE, 0 if p == 0xFFFFFFFF else p or ui_map.DEFAULT); e.ww(T.CHOSEN, 0xFFFF)
    return e


def run(e, n=1, t=0):
    for _ in range(n):
        clock[0] += t; e.steps = 0; keep = [0x11111111 * (j + 1) for j in range(7)]; e.er[:7] = list(keep); e.call(T.BASE, limit=400000); assert e.er[1:7] == keep[1:], 'registers'
        look(e)


def text(e, a, n=16): return bytes(e.rb(a + i) for i in range(n)).split(b'\0')[0].decode('latin1')


def look(e):                                                             # the table, as the glass reads it
    n, L, q = e.rb(T.TB + 7), e.rw(T.TB + 12), e.rb(T.TB + 2)
    assert L == 34 + 48 * n and e.rb(T.TB + L - 2) == q and e.rb(T.TB + L - 1) == q ^ 255, 'table ends'
    t = dict(pg=e.rb(T.TB + 3), scr=e.rw(T.TB + 4), kind=e.rb(T.TB + 6), chosen=e.rb(T.TB + 8), more=e.rb(T.TB + 9), ans=(e.rb(T.TB + 14), e.rb(T.TB + 15)), title=text(e, T.TB + 16), set=[])
    for k in range(n):
        a = T.TB + 32 + 48 * k; v = [e.rl(a + 4 * j) for j in (1, 2, 3)]; t['set'].append([e.rb(a + j) for j in range(4)] + [x - (x >> 31 << 32) for x in v] + [text(e, a + 16), text(e, a + 32)])
    return t


def cc(e, *pairs):                                                       # controllers on channel 16, through the real handler
    for c, v in pairs: e.wb(B.MIDI_NOTE, c); e.wb(B.MIDI_VEL, v); e.er[:7] = [7] * 7; e.er[0] = 15; e.call(CCAT); assert e.er[1:7] == [7] * 6


def order(e, cmd, k, v, pg, tag, bad=0):
    r = [v >> 21 - 7 * j & 127 for j in range(4)] + [k, pg, tag]; s1 = s2 = 0
    for b in r + [cmd]: s1 += b; s2 += s1
    cc(e, *((20 + j, b) for j, b in enumerate(r)), (27, s2 + 0x15 + bad & 127), (30, cmd))


CCAT = int.from_bytes(img[B.MIDI_CC_SLOT - 0x100000:][:4], 'big')
lab = T.code(dict(now=0x123456, screen=5, reg=REG, pages=0x123456, page=0x43C004, menu=0x43C004, menusel=0x43C004, draw=0x123456, rkr=0x43C801, rkw=0x43C802, rkq=0x43C810, busy=(0x43C008, 0x401000), remkey=0x43C004, msg=0x43C004)); lab.assemble(); o = lab.labels['p_go'] - 0x100000 + 4 * 6; assert img[o] == 0x5E; NOWAT = int.from_bytes(img[o + 1:o + 4], 'big')
t0 = time.time(); pages = nset = words = names = cmds = 0; fake = {}
for i, _, _, p, _, _ in ui_map.screens(img):
    if p in (None, ui_map.DEFAULT) or i == 5 or i % PARTS != PART: continue
    L = ui_map.settings(img, p)
    if not L: continue
    menu = L[0].handler == T.MENU
    plain = start(i)
    try: plain.call(0x128D1C, limit=500000)
    except RuntimeError as x: fake[i] = str(x); continue                 # needs more of a running unit than there is here
    # the glass is there first, then the page opens: the same picture, and the words are there at once
    e = start(i); e.wb(0x426D7C, 0); cc(e, (30, 4)); run(e); e.er[:7] = [0] * 7; e.wl(T.TABLE, p)
    e.call(0x128D1C, limit=900000); pages += 1
    check(e.ram[LCD - 0x400000:][:LCDN] == plain.ram[LCD - 0x400000:][:LCDN], '%02X the picture changed' % i)
    check([e.rl(a) for a in (T.CUR1, T.CUR2, T.CHARFN)] == [plain.rl(a) for a in (T.CUR1, T.CUR2, T.CHARFN)], '%02X the boot ROM jumps are not back' % i)
    first = look(e); run(e, 30); t = look(e); check(t['scr'] == i and t['kind'] == (3 if menu else 1) and not t['more'], '%02X' % i, t)
    # the page opens first, then the glass comes: the same table
    cc(plain, (30, 4)); run(plain, 30); u = look(plain); check([s[:7] + s[7:] for s in u['set']] == t['set'] and u['title'] == t['title'], '%02X another table when the glass comes later' % i)
    if menu: check(len(t['set']) > 1 and all(s[3] == 0x20 and s[7] for s in t['set']), '%02X questions' % i, t); continue
    check(len(t['set']) == len(L), '%02X %d settings, not %d' % (i, len(t['set']), len(L)))
    for k, (s, r) in enumerate(zip(t['set'], L)):
        nset += 1; words += bool(s[8]); names += bool(s[7]); check(s[:3] == [r.y, r.x, r.w], '%02X %d place' % (i, k))
        if r.lo is not None: check(s[5:7] == [r.lo, r.hi], '%02X %d limits' % (i, k), s, r.lo, r.hi)
        lo, hi = s[5:7]
        if s[3] & 8 or hi <= lo: continue
        for v in sorted({lo, hi, (lo + hi) // 2, hi + 1}):
            if not -1 << 27 <= v < 1 << 27: continue
            a, b = start(i), start(i); res = []                          # a = the glass, b = Roland's way with the dial
            try:
                b.call(0x128D1C, limit=500000); b.er[0] = k; b.call(T.CHOOSE, limit=500000); b.er[0] = v & 0xFFFFFFFF; b.call(T.SETVAL, limit=500000); b.er[0] = k; b.call(0x128FDE); want = b.g32(0)
            except RuntimeError as x: fake[(i, k)] = str(x); break
            a.call(0x128D1C, limit=500000); cc(a, (30, 4)); run(a, len(L) + 1); q = look(a); order(a, 5, k, v, q['pg'], 33); run(a); q = look(a); cmds += 1
            a.er[0] = k; a.call(0x128FDE); check(a.g32(0) == want and q['ans'] == (33, 0x80) and q['chosen'] == k, '%02X %d set %d: %d, Roland %d' % (i, k, v, a.g32(0), want), q['ans'])
            run(a, len(L) + 1); check(look(a)['set'][k][4] & 0xFFFFFFFF == want, '%02X %d the table does not follow' % (i, k))
            x, y = bytearray(a.ram[:0x40000]), bytearray(b.ram[:0x40000])
            for at, n in OWN: x[at - 0x400000:at - 0x400000 + n] = y[at - 0x400000:at - 0x400000 + n] = bytes(n)
            if x != y: check(False, '%02X %d the glass left other bytes than the dial' % (i, k), [hex(0x400000 + j) for j in range(0x40000) if x[j] != y[j]][:8])
print('%d pages, %d settings (%d with words, %d with a name), %d set from the glass, %d not reachable here, %.0f s' % (pages, nset, words, names, cmds, len(fake), time.time() - t0))
if PART < PARTS: print('not reachable here:', fake); print('%d FAIL' % len(fails) if fails else 'ok'); sys.exit(bool(fails))

# ---- SYSTEM COMMON (42): setting 3 = the metronome's level 0-100, 6 = OFF / ON
def fresh42():
    e = start(0x42); e.call(0x128D1C, limit=500000); cc(e, (30, 4)); run(e, 16); return e
val = lambda e, k: look(e)['set'][k][4]
e = fresh42(); t = look(e); order(e, 5, 3, 55, t['pg'], 9); run(e); t = look(e); check(t['ans'] == (9, 0x80) and t['chosen'] == 3 and t['set'][3][7:] == ['Metro.Level', '55'], 'level 55', t)
order(e, 5, 6, 1, t['pg'], 10); run(e, 16); t = look(e); check(t['set'][6][4] == 1 and t['set'][6][7:] == ['SongSave Confir', 'ON'] and t['set'][3][4] == 55, 'ON', t)
order(e, 6, 1, 0, t['pg'], 11); run(e); t = look(e); check(t['ans'] == (11, 0x80) and t['chosen'] == 1, 'choose', t)
# two at once: the last one counts. One that waits while "I am here" comes in is not lost
order(e, 5, 3, 11, t['pg'], 12); order(e, 5, 3, 22, t['pg'], 13); cc(e, (30, 4)); run(e, 16); check(val(e, 3) == 22 and look(e)['ans'] == (13, 0x80), 'two at once')
run(e, 20); check(look(e)['ans'] == (13, 0x80), 'once is enough')
order(e, 5, 3, 99, t['pg'] % 127 + 1, 14); run(e, 16); check(val(e, 3) == 22 and look(e)['ans'] == (14, 0x81), 'another page')
e.ww(T.PENDING, 0x43); order(e, 5, 3, 99, t['pg'], 15); run(e, 16); check(val(e, 3) == 22 and look(e)['ans'] == (15, 0x81), 'on its way'); e.ww(T.PENDING, 0x42)
for k in (13, 24, 127): order(e, 5, k, 1, t['pg'], 16); run(e, 16); check(look(e)['ans'] == (16, 0x83), 'no setting %d' % k)
def locks(i, L, on, bit):
    e = start(i); e.call(0x128D1C, limit=500000); cc(e, (30, 4)); run(e, 16); q = look(e); check(not any(s_[3] & 8 for s_ in q['set']), 'free', q); on(e, 1); run(e, 16); q = look(e)
    check(all(bool(s_[3] & 8) == bool(r.flags & bit) for s_, r in zip(q['set'], L)) and any(s_[3] & 8 for s_ in q['set']), 'lock %X' % bit, q)
    for k, r in enumerate(L):
        if r.flags & bit: order(e, 5, k, 1, q['pg'], 17); run(e); check(look(e)['ans'] == (17, 0x82) and look(e)['chosen'] == 0xFF, 'locked %d' % k)
    on(e, 0); run(e, 16); check(not any(s_[3] & 8 for s_ in look(e)['set']), 'free again')
locks(0x53, ui_map.settings(img, 0x1657FE), lambda e, v: e.ww(T.LOCK1, v), 0x100); locks(0x53, ui_map.settings(img, 0x1657FE), lambda e, v: e.ww(T.LOCK2, v), 0x200)
locks(0x1A, ui_map.settings(img, 0x167FFA), lambda e, v: e.wl(0x427966, 0x141D14 + 2 * v), 0x400)
# an order with a wrong check is none; the same number twice is done once
order(e, 5, 3, 77, t['pg'], 20, bad=1); run(e, 16); check(val(e, 3) == 22 and look(e)['ans'][0] != 20, 'wrong check'); order(e, 5, 3, 22, t['pg'], 21); run(e, 16);
e.wb(T.LTAG, 21); order(e, 5, 3, 44, t['pg'], 21); run(e, 16); check(val(e, 3) == 22 and look(e)['ans'] == (21, 0x80), 'the same number again'); order(e, 7, 0, 1, t['pg'], 22); run(e, 2); check(look(e)['ans'] == (22, 0x83) and e.rb(B.RKW) == e.rb(B.RKR), 'YES without a window')
# a window asks something: another PG, its words, nothing can be set or chosen, whatever the glass sends. YES and NO only while that one is open
at = e.rl(T.RECORD)
def window(lst, man=0x16A2E2, bits=8): e.wl(T.RECORD, T.WINDOW); e.wl(T.WINMAN, man); e.wl(T.MSGLIST, lst); e.wb(T.UIFLAGS, bits); e.wb(B.RKR, 0); e.wb(B.RKW, 0); run(e, 16); return look(e)
words_ = lambda q: [text(e, T.TB + 48 + 48 * k, 32) for k in range(len(q['set']))]
q = window(0x1694A8); check(q['kind'] == 0xC4 and q['pg'] != t['pg'] and sorted(words_(q)) == ['ARE YOU SURE?', 'You CANNOT Undo.'] and q['chosen'] == 255, 'window', q); n = 30
for cmd in (5, 6): n += 1; order(e, cmd, 0, 1, q['pg'], n); run(e, 16); check(look(e)['ans'] == (n, 0x84), 'window %d' % cmd)
order(e, 7, 0, 1, t['pg'], 40); run(e); check(look(e)['ans'] == (40, 0x81) and e.rb(B.RKW) == 0, 'YES for something that is gone')
q2 = window(0x16A602); check(q2['pg'] != q['pg'] and q2['kind'] == 0xC4 and words_(q2) == ['PADs are Full.', 'Use Next Bank?'], 'the next window', q2); order(e, 7, 0, 1, q['pg'], 41); run(e); check(look(e)['ans'] == (41, 0x81) and e.rb(B.RKW) == 0, 'YES for the window before')
for v, code in ((1, B.K_ENTER), (0, B.K_EXIT)):
    e.wb(B.RKR, 0); e.wb(B.RKW, 0); order(e, 7, 0, v, q2['pg'], 42 + v); run(e); check(look(e)['ans'] == (42 + v, 0x80) and e.rb(B.RKW) == 2 and [e.rw(B.RKQ), e.rw(B.RKQ + 2)] == [code, code | 0x4000], 'answer %d' % v)
    order(e, 7, 0, v, q2['pg'], 42 + v); run(e); check(e.rb(B.RKW) == 2, 'once is enough')
order(e, 7, 0, 1, q2['pg'], 45); run(e); check(look(e)['ans'] == (45, 0x83) and e.rb(B.RKW) == 2, 'keys are waiting')
q = window(0x167F00); check(q['kind'] == 0x84 and words_(q) == ['Hit Pad', 'to REC start.'], 'tells, does not ask', q); order(e, 7, 0, 0, q['pg'], 47); run(e); check(e.rb(B.RKW) == 2, 'but NO')
q = window(0, 0x1683CC); check(q['kind'] == 0xC4 and words_(q) == ['Format     k:[     ]', 'ARE YOU SURE?'], 'a window with a picture of its own', q)
q = window(0, 0x1611AE); check(q['kind'] == 0x84 and words_(q) == ['Auto Setup Sens?'], 'no YES asked by its light', q)
e.wl(T.RECORD, at); e.wb(T.UIFLAGS, 0); e.wb(B.RKR, 0); e.wb(B.RKW, 0); run(e, 16); check(val(e, 3) == 22, 'window: set'); run(e, 16); check(look(e)['kind'] == 1, 'window gone')
# gone: 2.9 s of nothing is fine, 3 s is not. Then nothing of the glass's works, and the boot ROM's jumps are as they were
cc(e, (30, 4)); run(e); run(e, 1, 2900); check(look(e)['kind'] == 1, '2.9 s'); run(e, 1, 200); q = look(e); check(q['kind'] == 0 and not q['set'], '3 s', q)
order(e, 5, 3, 88, t['pg'], 19); run(e, 16); e.er[0] = 3; e.call(0x128FDE); check(e.g32(0) == 22, 'gone: set')
e.steps = 0; e.call(T.BASE); check(e.steps < 10, 'gone: %d steps a pass' % e.steps)
cc(e, (30, 4)); run(e, 16); q = look(e); check(q['kind'] == 1 and q['ans'] == (0, 0) and val(e, 3) == 22, 'back: an old order is not done', q)
# a reading interrupt at any moment: a copy whose three marks fit is never a mix
e = fresh42(); import random; rnd = random.Random(1); good = bad = 0; seen = set()
def copy(): L_ = 34 + 48 * 13; return bytes(e.ram[T.TB - 0x400000:][:L_])
def snap(e):
    global good, bad
    if rnd.random() < .02:
        c = copy(); n = c[7]; L_ = c[12] << 8 | c[13]
        if L_ == 34 + 48 * n and L_ <= len(c) and c[L_ - 2] == c[2] and c[L_ - 1] == c[2] ^ 255: good += 1; seen.add((c[2], c[:L_]))
        else: bad += 1
e.on_step = snap
for v in range(60): order(e, 5, 3, v, look(e)['pg'], v); run(e)
e.on_step = None; by = {}
for q, c in seen: by.setdefault(q, set()).add(c)
check(all(len(v) == 1 for v in by.values()) and good > 100 and bad > 10, 'mixed copies', good, bad, {k: len(v) for k, v in by.items() if len(v) > 1})
# the block for the patch of the glass: its LCD interrupt takes a line of 4 bytes at any moment, one line in a hundred arrives damaged
def glass(e, sets=None, noise=.01):                                      # -> what the glass knows after each block
    s = dict(line=0, wait=1, buf=b'', head=None, sets={} if sets is None else sets, blocks=0, bad=[0, 0])
    def fits(b): s1, s2 = 0x5A, 0; [(s1 := s1 + c & 255, s2 := s2 + s1 & 255) for c in b[:-2]]; return bytes((s1, s2)) == b[-2:]
    def step(e):
        s['wait'] -= 1
        if s['wait']: return
        s['wait'] = rnd.randrange(20, 300)
        if s['line'] == 0: e.wb(T.TAKEN, e.rb(T.READY)); s['buf'] = b''; s['hit'] = False
        a = T.BLOCKS + T.BLK * e.rb(T.TAKEN) + 4 * s['line']; b = bytes(e.rb(a + i) for i in range(4))
        if rnd.random() < noise: b = bytes((b[0] ^ 1 << rnd.randrange(8),)) + b[1:]; s['hit'] = True
        s['buf'] += b; s['line'] = (s['line'] + 1) % 34
        if s['line']: return
        h, parts = s['buf'][:32], (s['buf'][32:84], s['buf'][84:]); s['blocks'] += 1
        for p in (h, *parts):
            if not fits(p) and p[0]: s['bad'][not s['hit']] += 1
        if fits(h) and h[0] == 1:
            if s['head'] and s['head'][3] != h[3]: s['sets'].clear()
            s['head'] = h
        for p in parts:
            if fits(p) and s['head'] and p[0] == s['head'][3]: s['sets'][p[1]] = p[2:50]
    e.on_step = step; return s
e = fresh42(); g = glass(e); run(e, 300); tab = lambda e: {k: bytes(e.ram[T.TB - 0x400000 + 32 + 48 * k:][:48]) for k in range(e.rb(T.TB + 7))}
check(g['sets'] == tab(e) and len(g['sets']) == 13 and g['head'][7] == 13 and g['head'][14:30] == bytes(e.ram[T.TB - 0x400000 + 16:][:16]), 'the glass has the page', g)
late = []
for v in range(60):
    order(e, 5, 3, v, look(e)['pg'], v + 60 & 127); run(e); n0 = g['blocks']
    while g['sets'][3] != tab(e)[3] and g['blocks'] < n0 + 20: run(e)
    late.append(g['blocks'] - n0)
run(e, 200); check(g['sets'] == tab(e) and max(late) < 14 and sum(late) < 150, 'every change arrives', late)          # all three copies damaged (one in 600): it comes with the next round, 7 blocks later; check(g['bad'][1] == 0 and g['bad'][0] > 0, 'a half-written part', g['bad'])
e.on_step = None; print('block: %d sent, %d parts thrown away (1 %% of the lines damaged), a change is there after %.1f blocks, at most %d' % (g['blocks'], g['bad'][0], sum(late) / len(late), max(late)))
# command 8: open a screen
e = fresh42(); n = 50; PG = lambda: look(e)['pg']
def opened(v, want, why, pend=None):
    global n
    n = n % 127 + 1; e.ww(T.PENDING, e.rw(T.SCR)); order(e, 8, 0, v, 0, n); run(e); got = look(e)['ans'], e.rw(T.PENDING) & 0x7FFF; check(got == ((n, want), v if want == 0x80 else e.rw(T.SCR)), 'open %02X: %s' % (v, why), [hex(x) for x in got[0]], hex(got[1])); e.ww(T.PENDING, e.rw(T.SCR))
for v in range(-1, 0x70): opened(v, 0x80 if v in T.OPEN else 0x83, 'free')
opened(0x10A, 0x83, 'no such screen')
for v in (B.MSTATE, B.DISK_CMD): e.wb(v, 1); opened(0x0A, 0x82, 'busy'); e.wb(v, 0)
for v in T.STAY: e.ww(T.SCR, v); opened(0x0A, 0x82, 'from %02X' % v)
e.ww(T.SCR, 0x42); e.wb(T.UIFLAGS, 2); opened(0x0A, 0x82, 'pads are being sampled'); e.wb(T.UIFLAGS, 0); opened(0x0A, 0x80, 'free again')
e.wl(T.RECORD, T.WINDOW); e.wl(T.WINMAN, 0x1683CC); e.wb(T.UIFLAGS, 8); opened(0x0A, 0x84, 'a window'); e.wb(T.UIFLAGS, 0)
for i, near in ((0x0F, 0x10), (0x10, 0x0F), (0x18, 0x17), (0x18, 0x19), (0x19, 0x18), (0x20, 0x21), (0x21, 0x20), (0x27, 0x26), (0x2C, 0x2D), (0x2D, 0x2C), (0x2E, 0x2D)):       # the page next door
    e = start(i); e.stubs[T.DRAW1] = lambda e: None; cc(e, (30, 4)); run(e, 3); check(near in (e.rb(T.TB + 10), e.rb(T.TB + 11)), '%02X next to %02X' % (near, i)); opened(near, 0x80, 'next to %02X' % i); opened(0, 0x83, 'none'); opened(0x35, 0x83, 'not next door')
e = start(0x22); e.stubs[T.DRAW1] = lambda e: None; cc(e, (30, 4)); run(e, 3); opened(0x21, 0x82, 'waits for the signal')
# a controller gets lost: no order, whatever it was before. The next try is good
for old, new in ((0, 1 << 25), (55, 55 + (16 << 21)), (22, 86), (7, 7)):
    for lost in range(8):
        e = fresh42(); p = look(e)['pg']; order(e, 5, 3, old, p, 64); run(e, 16); was = val(e, 3); a0 = look(e)['ans']
        r = [new >> 21 - 7 * j & 127 for j in range(4)] + [3 + 32 * (new == 7), p, 1]; s1 = s2 = 0
        for b in r + [5]: s1 += b; s2 += s1
        cc(e, *((20 + j, b) for j, b in enumerate(r + [s2 + 0x15 & 127]) if j != lost), (30, 5)); run(e, 16); check(look(e)['ans'] == a0 and val(e, 3) == was, 'controller %d lost' % (20 + lost))
        order(e, 5, 3, 33, p, 2); run(e); check(look(e)['ans'] == (2, 0x80) and val(e, 3) == 33, 'the next one, and its value with the answer', look(e)['ans'], val(e, 3))
# names: set a letter, go right. The value is the letter under the cursor at once, the words are the name
for i, k, w in ((0x0B, 0, 12), (0x0F, 0, 12), (0x33, 0, 12), (0x4D, 0, 10), (0x68, 1, 10)):
    e = start(i); e.wl(0x40323E, 0x1653E8); e.stubs[0x13F120] = lambda e: None; wb = e.wb; e.wb = lambda a, v, wb=wb: None if a & 0xFFFF00 == 0xE00000 else wb(a, v)          # the pads' usual job, key click, lights
    def right(d): e.er[:7] = [0] * 7; e.er[0] = d; e.steps = 0; e.call(0x128BA8, limit=500000); run(e)
    e.call(0x128D1C, limit=500000); cc(e, (30, 4)); run(e, 20); n = 0; s_ = 'KICK 7'
    for j, ch in enumerate(s_):
        n += 1; order(e, 5, k, ord(ch), look(e)['pg'], n); run(e); q = look(e); check(q['ans'] == (n, 0x80) and q['set'][k][4] == ord(ch) and q['set'][k][3] & 0x10 and q['set'][k][8] == s_[:j + 1].strip(), '%02X letter' % i, ch, q['set'][k])
        right(3); q = look(e); check(q['set'][k][4] in (0, 32) and q['set'][k][8] == s_[:j + 1].strip(), '%02X right' % i, q['set'][k])
    right(2); check(look(e)['set'][k][4] == ord('7'), '%02X left' % i); order(e, 5, k, 32, look(e)['pg'], 99); run(e); check(look(e)['set'][k][8] == 'KICK', '%02X delete' % i, look(e)['set'][k])
    for _ in range(20): right(3)
    check(e.rb(0x4032D2) == w - 1, '%02X the last letter' % i)
# a page of questions: choose one
e = start(0x52); e.call(0x128D1C, limit=500000); cc(e, (30, 4)); run(e, 3); t = look(e); check(t['kind'] == 3 and t['set'][1][7] == 'Divide?' and t['set'][1][4] == 0x54, 'questions', t)
order(e, 6, 4, 0, t['pg'], 1); run(e, 2); t = look(e); check(t['chosen'] == 4 and e.rb(T.MENU_AT) == 4 and t['ans'] == (1, 0x80), 'choose a question', t)
order(e, 5, 4, 1, t['pg'], 2); run(e, 2); check(look(e)['ans'] == (2, 0x83), 'a question has no value')
# the older remote commands still work next to it
e = fresh42(); cc(e, (20, 1), (30, 2)); check(e.rb(B.RM_CMD) == 2, 'POKE is still ours')
print('copies read at any moment: %d good, %d thrown away' % (good, bad))
print('%d FAIL' % len(fails) if fails else 'ok'); sys.exit(bool(fails))
