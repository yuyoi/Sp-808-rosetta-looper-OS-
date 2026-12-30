"""LAB > CARD > SWAP CARD (v2.20): another card with the power on. Our code, Roland's disk check and the boot ROM's drive code run for real, against a model
of the ZuluIDE written after its source, a real Zip drive and a plain card. Only the song save, voices off (sound chip) and the screens are Python.
usage: python -I tools/test_swap.py work/build_v220/sp808_v10.bin [zip_disk.img]        (a ZIP100 image with an SP-808 disk)"""
import concurrent.futures as cf, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_v10 as bm, cf_patch, ide_model, test_cf, test_cf_change, test_cf_format as tf
PASS_MS, STEPS_MS = 25, 1500


class Rig:
    def __init__(self, image, drive, labels):
        self.t, self.n, self.L = 5000.0, 0, labels
        self.e = e = tf.boot(image, None); e.card = self.d = drive(self.ms)
        e.on_step = self.step
        self.calls, self.msgs, self.home = [], [], False
        for a, n in ((0x14845A, 'save'), (0x12F476, 'off'), (0x13405E, 'forget')): e.stubs[a] = lambda e, n=n: self.calls.append(n)
        e.stubs[bm.DISK_GO] = lambda e: self.calls.append('go %d' % e.rb(bm.DISK_STATE)); e.stubs[bm.FORCE_SCREEN] = lambda e: self.calls.append('screen %d' % e.g16(0))
        e.stubs[labels['draw']] = lambda e: None; e.stubs[0x4005A0] = lambda e: None
        for v in range(bm.RAM_BASE, bm.RAM_BASE + 0x900): e.wb(v, 0)
        e.wb(bm.PAGE, bm.P_HOME); e.wb(bm.CDOLD, 0xFF); e.ww(0x401078, 0); self.busy = 0
    def step(self, e):
        self.n += 1
        if not self.n % STEPS_MS: e.wl(bm.TICK_MS, bm.ticks(self.ms()))                       # the clock runs while our code waits
    def ms(self): return self.t + self.n / STEPS_MS
    def call(self, a, *r0):
        e = self.e; e.steps = 0; e.wl(bm.TICK_MS, bm.ticks(self.ms())); n = self.n
        if r0: e.set16(0, r0[0])
        e.call(self.L.get(a, a), limit=20_000_000); self.took = (self.n - n) / STEPS_MS
    def mount(self): self.call(bm.DISK_CHECK); return self.e.rb(bm.DISK_STATE)
    def run(self, ms, until=None):
        """the main loop on the home menu; the longest pass that did not open a disk is kept"""
        end = self.ms() + ms
        while self.ms() < end:
            self.t += PASS_MS; k = len(self.calls); self.call('sw_watch')
            m = self.e.rb(bm.MSG)
            if not self.msgs or self.msgs[-1] != m: self.msgs.append(m)
            if len(self.calls) == k and not self.opening(): self.busy = max(self.busy, self.took)
            if until and until(): return True
        return False
    def opening(self): return self.took > 20
    def swap_row(self): self.e.wb(bm.PAGE, bm.P_LAB); self.e.wb(bm.SWGO, 1); self.call('sw_go')
    def close(self):
        """the row, then the stock eject screen's last step (its save question was answered) and what the caller goes on to: no disk, our home menu"""
        self.swap_row(); w = self.e.rw(bm.CDSW); self.call('cd_eject'); s = self.e.rb(bm.DISK_STATE)
        self.e.wb(bm.MSG_INDEX, 0); self.call('scr_msg', 0); return w, s


def disk(img, name):
    """a copy of the disk with its own volume serial, to tell the two apart"""
    b = bytearray(img); o = b.index(b'\xeb', 0) if b[0] == 0xEB else int.from_bytes(b[0x1C6:0x1CA], 'little') * 512
    b[o + 0x27:o + 0x2B] = name; return b


AWAY = ('out before the row', 'out at the question', 'other at the question', 'other at the question, polled', 'same name at the question, polled',
        'one file differs at the question, polled', 'back at the question', 'back at the question, polled')
def fat1(e): return int.from_bytes(bytes(e.rb(bm.VOL0 + 14 + i) for i in range(4)), 'big') * 512


def zulu(image, L, A, B, case):
    r = Rig(image, lambda ms: ide_model.ZuluZip(A, ms, real=case.startswith('zip')), L); e, d = r.e, r.d; out = []
    def ok(c, t): out.append((bool(c), '%s: %s' % (case, t)))
    a0 = bytes(A); st = r.mount(); ok(st == 2 and d.lock, 'the first card opens (%s), drive locked' % st)
    k = len(d.log)
    if case == 'refused':
        for v in (bm.MSTATE, bm.LRUN, bm.KACTIVE):
            e.wb(v, 1); r.swap_row(); ok(e.rb(bm.MSG) == 10 and e.rw(bm.CDSW) == 0 and e.rb(bm.DISK_STATE) == 2, 'refused while playing / recording'); e.wb(v, 0)
        return out
    if case in AWAY:                          # pulled before TAKE THE CARD OUT
        def away():
            d.swap(None); r.t += 7000; d.loop()
            if case.startswith('out'): return
            C = A if 'back' in case else bytearray(A) if 'same name' in case or 'one file' in case else B
            if 'same name' in case: o = fat1(e); C[o + 0x13FF] ^= 0xFF                             # one byte of the FAT is all that differs
            if 'one file' in case: o = int.from_bytes(bytes(e.rb(bm.VOL0 + 22 + i) for i in range(4)), 'big') * 512; C[o + 0x5C] ^= 1        # the size of a file in the root directory
            d.swap(C); r.t += 5000; d.loop(); r.t += 5000; d.loop(); return C
        def polls():                                                                               # Roland's main loop keeps asking the drive and uses up "changed"
            for i in range(4): r.t += 300; e.stubs.pop(0x1483EE, 0); r.call(0x4003B4); e.call(0x106142, limit=3_000_000)
        C = None
        if 'row' in case: C = away(); r.swap_row(); asked = 'screen 2' in r.calls
        else:
            r.swap_row(); asked = 'screen 2' in r.calls; C = away()
            if 'polled' in case: polls()
            r.call('cd_eject')
        ok(asked == ('row' not in case), 'asked' if asked else 'not asked')
        if 'back' in case:
            ok(r.calls.count('save') == 1 and e.rb(bm.MSG) == 7, 'the same card again: saved %s (%.0f ms)' % (r.calls, r.took)); ok(not e.odd, 'no odd accesses'); return out
        ok('save' not in r.calls and e.rb(bm.DISK_STATE) == 0, 'not the card of the question: not saved, disk closed %s' % r.calls)
        ok(e.rb(bm.MSG) == 11 and e.rb(bm.SWST) == bm.SW_SHUT and r.took < 5000, 'SONG NOT SAVED (%.0f ms)' % r.took); e.wb(bm.MSG_INDEX, 0); r.call('scr_msg', 0); del r.calls[:]
        if d.slot is None: r.run(3000); ok(e.rb(bm.MSG) == 11, 'the message stays'); r.run(2500); ok(e.rb(bm.MSG) == 8 and not d.lock and not r.calls, 'then PUT THE NEW ONE IN, unlocked'); C = B; d.swap(B)
        t0 = r.ms(); hit = r.run(25000, lambda: 'go 2' in r.calls); ok(r.ms() - t0 > 3500, 'not before the message could be read (%.1f s)' % ((r.ms() - t0) / 1000)); ok(hit and d.lock and d.img is C and e.rb(bm.MSG) == 0, 'the card that is in now opens by itself')
        ok(not d.writes and bytes(A) == a0 and not e.odd, 'nothing written, no odd accesses'); return out
    w, s = r.close(); n0 = len(d.log); ok(w == 0x5304 and s == 0 and r.calls[:4] == ['screen 2', 'save', 'off', 'forget'] and r.calls[-1] == 'screen 5', 'song asked for + saved, disk closed %s' % r.calls)
    ok(e.rb(bm.MSG) == 7 and e.rb(bm.PAGE) == bm.P_HOME and e.rb(bm.DWN) == 0, 'home menu, TAKE THE CARD OUT'); del r.calls[:]
    r.run(3000); ok(not d.lock and e.rb(bm.SWST) == bm.SW_OUT and not r.calls, 'drive unlocked, waits, does not open the old card again')
    if case == 'never':                                                 # changed his mind: the row again opens the card that is still in
        r.run(20000); ok(not r.calls, 'the card stays in: nothing happens'); r.swap_row(); r.run(3000, lambda: 'go 2' in r.calls); ok('go 2' in r.calls and not any(c.startswith('screen') for c in r.calls), 'the row again: opened again, our screen not left in between')
    elif case == 'leaves':                                              # goes sampling without a disk
        d.swap(None); r.run(8000); e.wb(bm.PAGE, bm.P_MPC); r.run(500); d.swap(B); r.run(9000); e.wb(bm.PAGE, bm.P_HOME); r.run(5000)
        ok(not any(c.startswith('go') for c in r.calls) and e.rb(bm.SWST) == 0 and e.rb(bm.DISK_CMD) == 0, 'left the home menu: nothing is loaded over it')
        r.swap_row(); r.run(4000, lambda: 'go 2' in r.calls); ok('go 2' in r.calls, 'the row again: opened')
    else:
        gap = dict(quick=700, slow=30000, empty=15000, same=9000).get(case.split()[-1], 9000)
        ok(d.swap(None), 'the card comes out'); r.run(gap); 
        if case.split()[-1] != 'quick': ok(e.rb(bm.MSG) == 8, 'PUT THE NEW ONE IN'); ok(not any(c.startswith('go') for c in r.calls), 'nothing opened without a card')
        new = A if case == 'same' else bytearray(len(A)) if case == 'empty' else B
        d.swap(new); t = r.ms(); hit = r.run(25000, lambda: any(c.startswith('go') for c in r.calls)); want = 1 if case == 'empty' else 2
        ok(hit and 'go %d' % want in r.calls, 'the new one opens by itself after %.1f s %s' % ((r.ms() - t) / 1000, r.calls))
        ok(d.lock and e.rb(bm.SWST) == 0 and e.rb(bm.DISKLESS) == 0 and e.rb(bm.MSG) == 0, 'locked again, swap over')
        if want == 2:
            e.er[7] = 0x43F000; lba = next(i for i in range(200) if B[i * 512:i * 512 + 512] != a0[i * 512:i * 512 + 512]); e.push32(0x4C0000); e.er[0] = lba; e.s8(9, 1); e.steps = 0
            e.call(0x4003A8, sp=e.er[7], limit=5_000_000); e.steps = 0; e.call(test_cf.IDLE, limit=5_000_000)
            ok(bytes(e.ram[0xC0000:0xC0200]) == bytes(new[lba * 512:lba * 512 + 512]), 'Roland\'s read gives the new card\'s sectors')
    ops = [x[1:] for x in d.log[k:]]; ok(('1B', 2) not in ops and not d.writes, 'no eject command, nothing written %s' % [x[0] for x in ops][:8])
    ok(not e.odd, 'no odd accesses'); ok(r.busy < 5, 'longest wait in the main loop %.1f ms, messages %s' % (r.busy, r.msgs)); return out


def plain(image, L, case):
    a, b = SMALL
    r = Rig(image, lambda ms: tf.Card(a), L); e = r.e; out = []; old = e.card
    def ok(c, t): out.append((bool(c), 'plain card, %s: %s' % (case, t)))
    ok(r.mount() == 2, 'the first card opens')
    if case.endswith('question'):
        r.swap_row(); ok('screen 2' in r.calls, 'asked'); e.card = test_cf_change.NoCard(0x7F) if case.startswith('out') else tf.Card(b); n = len(e.card.log) if hasattr(e.card, 'log') else 0
        r.call('cd_eject'); ok('save' not in r.calls and e.rb(bm.DISK_STATE) == 0 and e.rb(bm.MSG) == 11, 'the card was out: not saved, closed %s' % r.calls)
        e.wb(bm.MSG_INDEX, 0); r.call('scr_msg', 0); del r.calls[:]; r.run(3000); ok(e.rb(bm.MSG) == 11 and not r.calls, 'SONG NOT SAVED stays')
        if case.startswith('out'): r.run(3000); ok(e.rb(bm.MSG) == 9 and not r.calls, 'then SWAP THE CARD NOW'); e.card = tf.Card(b)
        ok(r.run(8000, lambda: 'go 2' in r.calls) and e.rb(bm.DISK_STATE) == 2, 'the card that is in now opens by itself')
        ok(not e.odd, 'no odd accesses'); ok(not n and not [x for x in getattr(e.card, 'log', []) if x[0] in (0x30, 0xC5)], 'nothing written to it'); return out
    w, s = r.close(); n = len(old.log)
    ok(w == 0x5304 and s == 0 and e.rb(bm.MSG) == 9 and e.rb(0x401001) == 0, 'closed, SWAP THE CARD NOW'); del r.calls[:]
    r.run(4000); ok(len(old.log) == n and not r.calls, 'the old card is not touched any more')
    e.card = test_cf_change.NoCard(0x7F); r.run(3000); ok(not r.calls, 'nothing in: nothing happens')
    if case == 'keeps its registers':                                   # an SD adapter that does not notice: the row again looks for it from the start
        c = tf.Card(b); c.count = 0; c.cyl_lo = 3; e.card = c; r.run(5000); ok(not r.calls and not c.log, 'not seen by itself'); r.swap_row()
    else: c = e.card = tf.Card(b); r.run(6000, lambda: 'go 2' in r.calls)
    ok('go 2' in r.calls and e.rb(cf_patch.PCNT) == b.listed(), 'the new one is open, %d partitions' % e.rb(cf_patch.PCNT))
    ok(not e.odd, 'no odd accesses'); ok(not [x for x in c.log if x[0] in (0x30, 0xC5)], 'nothing written to it'); return out


def screens(path):
    """the page and the four messages as they are drawn"""
    import test_v10
    sim = test_v10.KeysSim(open(path, 'rb').read(), bm.build()[1]); e = sim.e; bad = 0; calls = []
    L = bm.build()[1]; e.stubs[L['sw_here']] = e.stubs[L['sw_sum']] = lambda e: setattr(e, 'Z', 1)                    # (the card is in: no drive here)
    e.stubs[bm.FORCE_SCREEN] = lambda e: calls.append(e.g16(0)); pic = lambda: [''.join('#' if v else '.' for v in r) for r in sim.shot().px]
    def chk(ok, t):
        nonlocal bad; bad += not ok; print('ok  ' if ok else 'FAIL', t)
    card, syst, last = [t for t, _ in bm.TILES].index('card'), [t for t, _ in bm.TILES].index('sys'), len(bm.TILES) - 1           # v2.24: the CARD tile
    e.wb(bm.PAGE, bm.P_HOME); sim.call('menu', 0); sim.run(5); e.wb(bm.CUR, 0)
    sim.key(bm.K_UP); sim.run(3); chk(e.rb(bm.CUR) == 0, 'home: UP (and the dial) stop at the first tile')
    sim.key(bm.K_LEFT); sim.run(3); chk(e.rb(bm.CUR) == last and bm.TILES[last][0] == 'tuner', 'home: LEFT from MPC = the last tile, TUNER'); print('\n'.join(pic()))
    sim.key(bm.K_DOWN); sim.run(3); chk(e.rb(bm.CUR) == last, 'home: DOWN stops at the last tile')
    sim.key(bm.K_LEFT); sim.run(3); chk(e.rb(bm.CUR) == card, 'home: LEFT again = CARD')
    sim.key(bm.K_ENTER); sim.run(5); chk((e.rb(bm.PAGE), bm.LAB_TABS[e.rb(bm.LTAB)][0], e.rb(bm.LCURX), e.rb(bm.SWGO)) == (bm.P_LAB, 'CARD', 0, 0), 'home: CARD opens LAB > CARD, nothing started')
    for i in range(2): sim.key(bm.K_EXIT); sim.run(3)                # the first EXIT = LAB's list of pages
    chk((e.rb(bm.PAGE), e.rb(bm.CUR)) == (bm.P_HOME, card), 'EXIT, EXIT: back on the CARD tile')
    for i in range(last - card + 1): sim.key(bm.K_RIGHT); sim.run(3)
    chk(e.rb(bm.CUR) == 0, 'home: RIGHT from the last tile = MPC')
    for i in range(syst): sim.key(bm.K_RIGHT); sim.run(2)
    old = e.stubs.get(bm.GOTO_SCREEN); went = []; e.stubs[bm.GOTO_SCREEN] = lambda e: went.append(e.g16(0)); sim.key(bm.K_ENTER); sim.run(2)
    chk(e.rb(bm.CUR) == syst and went == [bm.SCR_SYSTEM], 'home: SYS is still the stock system menu %s' % went)
    e.stubs.pop(bm.GOTO_SCREEN) if old is None else e.stubs.__setitem__(bm.GOTO_SCREEN, old)
    e.wb(bm.PAGE, bm.P_HOME); sim.call('menu', 0); sim.run(5); e.wb(bm.CUR, [t for t, _ in bm.TILES].index('lab')); e.wb(bm.LTAB, 0); sim.key(bm.K_ENTER); sim.run(10)
    chk((e.rb(bm.PAGE), e.rb(bm.LTAB)) == (bm.P_LAB, 0), 'home: LAB opens LAB'); [(sim.key(bm.K_EXIT), sim.run(3)) for i in range(2)]
    chk((e.rb(bm.PAGE), bm.TILES[e.rb(bm.CUR)][0]) == (bm.P_HOME, 'lab'), 'EXIT, EXIT from another LAB page: the LAB tile'); sim.key(bm.K_ENTER); sim.run(10)
    e.wb(bm.LTAB, [d for d, _ in bm.LAB_TABS].index('CARD')); e.wb(bm.LCURX, 0); e.wb(bm.KDMENU, 0); sim.call('draw'); sim.run(3); print('\n'.join(pic()))
    e.wb(0x401014, 1); e.wb(bm.DRIVE_PRESENT, 1); e.wb(bm.DISK_STATE, 2); sim.key(bm.K_RIGHT); sim.run(3)
    ok = calls == [2] and e.rw(bm.CDSW) == 0x5304; bad += not ok; print('ok  ' if ok else 'FAIL', 'YES: the stock eject screen', calls)
    e.ww(bm.CDSW, 0); e.wb(bm.DISK_STATE, 0); e.wb(bm.SWGO, 1); sim.call('sw_go'); ok = calls == [2] and e.rb(bm.SWST) == bm.SW_IN and e.rb(bm.PAGE) == bm.P_HOME
    bad += not ok; print('ok  ' if ok else 'FAIL', 'without a disk: home menu, waits for one'); e.wb(bm.SWST, 0)
    for m in (0, 7, 8, 9, 10, 11):
        e.wb(bm.MSG, m); sim.call('draw'); sim.run(1); p = pic()
        if m == 0: base = p; continue
        diff = [(x, y) for y, r in enumerate(p) for x, v in enumerate(r) if v != base[y][x]]; xs = [x for x, _ in diff]; ok = diff and min(xs) > 0 and max(xs) < len(p[0]) - 1
        bad += not ok; print('ok  ' if ok else 'FAIL', 'message %d %r, columns %d-%d' % (m, bm.POPUPS[m - 1][1], min(xs), max(xs)))
        if m == 7: print('\n'.join(p))
    img = open(path, 'rb').read(); text = lambda p: img[p - 0x100000:img.index(0, p - 0x100000)].decode(); site = int.from_bytes(img[0x4855B:0x4855E], 'big'); tabs = []
    for v in (0, 0x5301, 0x5304):                                      # the save question: Roland's for an eject and a partition switch, ours for the swap
        e.ww(bm.CDSW, v); e.er[0] = 0x1234; e.steps = 0; e.call(site); t = e.er[1] & 0xFFFFFF; tabs.append(t); ptr = lambda o: int.from_bytes(img[t - 0x100000 + o:t - 0x100000 + o + 4], 'big')
        lines = (text(ptr(12)), text(ptr(20))); same = img[t - 0x100000:t - 0x100000 + 40][:12] == img[0x6A468:0x6A474] and img[t - 0x100000 + 24:t - 0x100000 + 40] == img[0x6A480:0x6A490]
        ok = same and not t & 1 and e.g16(0) == 0x1234 and lines == ('Save Current Song?', 'LEAVE THE CARD IN!' if v == 0x5304 else '(Overwrite Only.)') and (t == bm.SONG_Q) == (v != 0x5304)
        bad += not ok; print('ok  ' if ok else 'FAIL', 'question with %04X: %s' % (v, lines))
    e.ww(bm.CDSW, 0)
    ok = not e.odd; bad += not ok; print('ok  ' if ok else 'FAIL', 'no odd accesses'); return bad


SMALL = None
def setup(x):
    global SMALL; SMALL = x
def job(a):
    path, img, kind, case = a; image = open(path, 'rb').read(); L = bm.build()[1]
    try:
        if kind == 'plain':
            return plain(cf_patch.patch(image)[0], L, case)
        z = open(img, 'rb').read(); return zulu(image, L, disk(z, b'AAAA'), disk(z, b'BBBB'), case)
    except Exception as x: return [(False, '%s %s: %r' % (kind, case, x))]


def main(path, img=''):
    import subprocess, tempfile
    if __name__ != '__main__': sys.exit(subprocess.run([sys.executable, '-I', os.path.abspath(__file__), path, img]).returncode)      # from run_all: helpers need a real main module
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'); img = img if img.endswith('.img') else os.path.join(root, 'work', 'v198.img')
    with cf.ProcessPoolExecutor(7) as ex, tempfile.TemporaryDirectory() as d:
        p0 = os.path.join(d, 'formatter.bin'); raw = os.path.join(root, 'sp808_v1050_raw.bin')
        open(p0, 'wb').write(bytes(cf_patch.stock(open(raw, 'rb').read())[0])); cards = [x[0] for x in ex.map(tf.fmt, [(p0, g) for g in (0.5, 4)])]
    bad = screens(path)
    with cf.ProcessPoolExecutor(8, initializer=setup, initargs=(cards,)) as ex:
        jobs = [(path, img, 'zulu', c) for c in ('swap', 'quick', 'slow', 'same', 'empty', 'never', 'leaves', 'refused', 'zip', 'zip slow',
                                                   *AWAY)] + [(path, img, 'plain', c) for c in ('a CF card', 'keeps its registers', 'out at the question', 'other at the question')]
        for res in ex.map(job, jobs):
            for ok, t in res: bad += not ok; print('ok  ' if ok else 'FAIL', t, flush=True)
    print('%d checks failed' % bad if bad else 'ALL OK'); sys.exit(bad != 0)


if __name__ == '__main__': main(*sys.argv[1:3])
