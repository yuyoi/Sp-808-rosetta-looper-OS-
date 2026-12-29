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
        e.on_step = lambda e: setattr(self, 'n', self.n + 1)
        self.calls, self.msgs, self.home = [], [], False
        for a, n in ((0x14845A, 'save'), (0x12F476, 'off'), (0x13405E, 'forget')): e.stubs[a] = lambda e, n=n: self.calls.append(n)
        e.stubs[bm.DISK_GO] = lambda e: self.calls.append('go %d' % e.rb(bm.DISK_STATE)); e.stubs[bm.FORCE_SCREEN] = lambda e: self.calls.append('screen %d' % e.g16(0))
        e.stubs[labels['draw']] = lambda e: None; e.stubs[0x4005A0] = lambda e: None
        for v in range(bm.RAM_BASE, bm.RAM_BASE + 0x900): e.wb(v, 0)
        e.wb(bm.PAGE, bm.P_HOME); e.wb(bm.CDOLD, 0xFF); e.ww(0x401078, 0); self.busy = 0
    def ms(self): return self.t + self.n / STEPS_MS
    def call(self, a, *r0):
        e = self.e; e.steps = 0; e.wl(bm.TICK_MS, bm.ticks(self.ms())); n = self.n
        if r0: e.set16(0, r0[0])
        e.call(self.L.get(a, a), limit=60_000_000); self.took = (self.n - n) / STEPS_MS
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


def zulu(image, L, A, B, case):
    r = Rig(image, lambda ms: ide_model.ZuluZip(A, ms, real=case.startswith('zip')), L); e, d = r.e, r.d; out = []
    def ok(c, t): out.append((bool(c), '%s: %s' % (case, t)))
    a0 = bytes(A); st = r.mount(); ok(st == 2 and d.lock, 'the first card opens (%s), drive locked' % st)
    k = len(d.log)
    if case == 'refused':
        for v in (bm.MSTATE, bm.LRUN, bm.KACTIVE):
            e.wb(v, 1); r.swap_row(); ok(e.rb(bm.MSG) == 10 and e.rw(bm.CDSW) == 0 and e.rb(bm.DISK_STATE) == 2, 'refused while playing / recording'); e.wb(v, 0)
        return out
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
    ok(r.mount() == 2, 'the first card opens'); w, s = r.close(); n = len(old.log)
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
    e.stubs[bm.FORCE_SCREEN] = lambda e: calls.append(e.g16(0)); pic = lambda: [''.join('#' if v else '.' for v in r) for r in sim.shot().px]
    e.wb(bm.PAGE, bm.P_HOME); sim.call('menu', 0); sim.run(5); e.wb(bm.CUR, [t for t, _ in bm.TILES].index('lab')); sim.key(bm.K_ENTER); sim.run(10)
    e.wb(bm.LTAB, [d for d, _ in bm.LAB_TABS].index('CARD')); e.wb(bm.LCURX, 0); e.wb(bm.KDMENU, 0); sim.call('draw'); sim.run(3); print('\n'.join(pic()))
    e.wb(0x401014, 1); e.wb(bm.DRIVE_PRESENT, 1); e.wb(bm.DISK_STATE, 2); sim.key(bm.K_RIGHT); sim.run(3)
    ok = calls == [2] and e.rw(bm.CDSW) == 0x5304; bad += not ok; print('ok  ' if ok else 'FAIL', 'YES: the stock eject screen', calls)
    e.ww(bm.CDSW, 0); e.wb(bm.DISK_STATE, 0); e.wb(bm.SWGO, 1); sim.call('sw_go'); ok = calls == [2] and e.rb(bm.SWST) == bm.SW_IN and e.rb(bm.PAGE) == bm.P_HOME
    bad += not ok; print('ok  ' if ok else 'FAIL', 'without a disk: home menu, waits for one'); e.wb(bm.SWST, 0)
    for m in (0, 7, 8, 9, 10):
        e.wb(bm.MSG, m); sim.call('draw'); sim.run(1); p = pic()
        if m == 0: base = p; continue
        diff = [(x, y) for y, r in enumerate(p) for x, v in enumerate(r) if v != base[y][x]]; xs = [x for x, _ in diff]; ok = diff and min(xs) > 0 and max(xs) < len(p[0]) - 1
        bad += not ok; print('ok  ' if ok else 'FAIL', 'message %d %r, columns %d-%d' % (m, bm.POPUPS[m - 1][1], min(xs), max(xs)))
        if m == 7: print('\n'.join(p))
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
    with cf.ProcessPoolExecutor(7, initializer=setup, initargs=(cards,)) as ex:
        jobs = [(path, img, 'zulu', c) for c in ('swap', 'quick', 'slow', 'same', 'empty', 'never', 'leaves', 'refused', 'zip', 'zip slow')] + [(path, img, 'plain', c) for c in ('a CF card', 'keeps its registers')]
        for res in ex.map(job, jobs):
            for ok, t in res: bad += not ok; print('ok  ' if ok else 'FAIL', t, flush=True)
    print('%d checks failed' % bad if bad else 'ALL OK'); sys.exit(bad != 0)


if __name__ == '__main__': main(*sys.argv[1:3])
