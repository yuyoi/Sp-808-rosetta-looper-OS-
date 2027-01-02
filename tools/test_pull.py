"""v2.45: the start does not wait for the disk, a key ends the start animation, and a card pulled without SWAP CARD. Our code, Roland's disk check and drive poll and the boot ROM's
drive code run for real, against the models of test_swap (a ZuluIDE written after its source, a real Zip, a plain card). Screens, voices and the disk load are only counted.
usage: python -I tools/test_pull.py work/build_v245/sp808_v10.bin [zip_disk.img]"""
import concurrent.futures as cf, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_v10 as bm, bootanim, cf_patch, ide_model, test_cf, test_cf_change, test_cf_format as tf, test_swap as ts
PASS = 25


class Rig(ts.Rig):
    def __init__(self, image, drive, labels):
        super().__init__(image, drive, labels); e = self.e; self.drawn = 0
        e.stubs[labels['draw']] = self.draw; e.ww(bm.CUR_SCREEN, bm.SCREEN); e.stubs[bm.ALL_PADS_OFF] = lambda e: self.calls.append('quiet')
        e.stubs[0x1483EE] = e.stubs[0x1464F8] = lambda e: self.calls.append('roland')
        for a, n in ((bm.SMPL_UNLOCK, 'unlock'), (labels['lp_cancel'], 'cancel')): e.stubs[a] = lambda e, n=n: self.calls.append(n)
        for a in range(0xFFF0D8, 0xFFF0DD): e.wb(a, 0)
    def draw(self, e): self.drawn += 1
    def vec(self): v = self.e.rl(bm.VEC_IDE); self.e.isr = v & 0xFFFFFF if v >> 24 == 0x5A else bm.ROM_IDE        # the boot ROM's jump table decides where the drive's interrupt goes
    def call(self, a, *r0): self.vec(); super().call(a, *r0)
    def step(self, e):
        """a failed stream command: the ROM asks for the sense data inside its interrupt and then counts to FFFF0h for an interrupt that cannot come in there. The count is skipped here, as 1.5 s"""
        super().step(e)
        if e.pc == 0x2100 and e.in_isr and e.er[1] < 0xFFF00 and not e.rw(0x40107A) & 0x100: e.er[1] = 0xFFFE0; self.n += 1500 * ts.STEPS_MS; self.froze = getattr(self, 'froze', 0) + 1
    def watch(self, ms, until=None, each=None):
        """the main loop: the screen's idle part, then what 0x11F154 calls"""
        end = self.ms() + ms
        while self.ms() < end:
            self.t += PASS
            if hasattr(self.d, 'loop'): self.d.loop()                       # the drive goes on by itself
            if self.e.rw(bm.CUR_SCREEN) == bm.SCREEN: self.call('disk_watch'); self.call('sw_watch')
            self.e.wl(0x40185E, int(self.ms())); self.call(0x11F154 and int.from_bytes(self.image[0x1F155:0x1F158], 'big'))
            if 'go 2' in self.calls: self.e.wb(bm.PAGE, self.e.rb(bm.PAGE))
            if each: each()
            if until and until(): return True
        return False
    def msg(self): return self.e.rb(bm.MSG)
    def io(self, vec, lba, n=1, buf=0x4C0000):
        """a read or write as Roland's block code does it; True = the drive got the command"""
        e = self.e; self.vec(); e.er[7] = 0x43F000; e.push32(buf); e.er[0] = lba; e.s8(9, n); k = len(self.d.log); e.steps = 0; m = self.n; e.call(vec, sp=e.er[7], limit=20_000_000)
        if e.rb(bm.DISK_CMD): e.call(test_cf.IDLE, limit=20_000_000)           # (the step counter must not go back while a burst is on its way)
        self.io_ms = max(getattr(self, 'io_ms', 0), (self.n - m) / ts.STEPS_MS)
        return len(self.d.log) > k


def zulu(image, L, A, B, case):
    have = None if case.startswith('empty') else A
    r = Rig(image, lambda ms: ide_model.ZuluZip(have, ms, real=case.startswith('zip')), L); r.image = image; e, d = r.e, r.d; out = []; a0, b0 = bytes(A), bytes(B)
    def ok(c, t): out.append((bool(c), '%s: %s' % (case, t)))
    def start():
        for v in (bm.DISK_STATE, bm.DRIVE_PRESENT, bm.DRIVE_ATAPI, 0x40F938, 0x40F944): e.wb(v, 0 if case == 'held' else 0x5A)
        r.call(int.from_bytes(image[0x1F0E7:0x1F0EA], 'big')); e.wb(bm.MSG_INDEX, 0)
        if not e.rb(bm.DISK_STATE): r.call('scr_msg', 0)
    if case in ('start', 'empty start', 'zip start'):
        d.log.clear(); start(); ok(not d.log and r.took < 1, 'the start does not talk to the drive (%.2f ms)' % r.took)
        ok((e.rb(bm.DISK_STATE), e.rb(bm.DRIVE_PRESENT), e.rb(bm.DLATE), e.rb(bm.DWN), e.rb(0x40F938)) == (0, 0, 1, 0, 0xFF) and r.calls == ['screen 5'], 'no disk, home menu'); del r.calls[:]
        r.watch(70000); ok(not d.log and not r.calls and not r.msg(), 'nothing happens by itself')
        if case == 'zip start':                                          # SONG or another stock page that wants a disk: Roland's message screen is entered again
            r.call('scr_msg', 0); t = r.ms(); ok(r.msg() == 12 and r.calls == ['screen 5'], 'a stock page wants the disk: LOADING DISK'); del r.calls[:]
            ok(r.watch(9000, lambda: 'go 2' in r.calls), 'and it is loaded'); ok(not e.odd, 'no odd accesses'); return out
        for p in (bm.P_ROUTE, bm.P_MFX, bm.P_KEYS): e.wb(bm.PAGE, p); e.ww(bm.KEY_EVENT, 0x10); r.call('late_key'); ok(e.Z and not r.msg(), 'page %d: pads are as ever' % p)
        e.wb(bm.PAGE, bm.P_LOOP); e.ww(bm.KEY_EVENT, 0x4022); r.call('late_key'); ok(e.Z, 'letting a key go: nothing')
        e.ww(bm.KEY_EVENT, 0x22); r.call('late_key'); ok(not e.Z and r.msg() == 12 and r.drawn, 'PAD SAMPLING on the LOOP page: LOADING DISK'); t = r.ms()
        if case == 'empty start':
            r.watch(20000, lambda: r.msg() == 13); ok(r.msg() == 13 and not r.calls, 'no card: PUT A DISK IN after %.1f s' % ((r.ms() - t) / 1000)); d.swap(A); t = r.ms()
        hit = r.watch(20000, lambda: 'go 2' in r.calls); ok(hit and r.calls == ['go 2'] and e.rb(bm.PAGE) == bm.P_LOOP and not r.msg(), 'loaded after %.2f s, same page %s' % ((r.ms() - t) / 1000, r.calls))
        r.watch(1000); ok(e.rb(bm.DLATE) == 0 and e.rb(bm.CPARM) == 1, 'and watched')
    elif case == 'held':
        e.wb(bm.BOOTHELD, 1); start(); ok(e.rb(bm.DISK_STATE) == 2 and not e.rb(bm.DLATE) and not r.calls, 'a key held at power-on: the disk is opened at once, as Roland does it')
    elif case == 'another page':
        start(); del r.calls[:]; d.sig(0x80); d.todo = None; e.wb(bm.PAGE, bm.P_LOOP); r.call('late_open'); r.watch(1000); e.wb(bm.PAGE, bm.P_MFX); e.wb(bm.MSG, 0); r.watch(3000)
        d.sig(0); r.watch(9000); ok(not r.calls and not r.msg() and e.rb(bm.DLATE) == 1, 'gone to another page: nothing is loaded over it')
        e.wb(bm.PAGE, bm.P_MPC); r.call('late_open'); ok(r.watch(5000, lambda: 'go 2' in r.calls), 'the next page that needs it loads it')
    elif case.startswith('pull') or case.startswith('zip pull'):
        ok(r.mount() == 2, 'a disk is open'); e.wb(bm.PAGE, bm.P_LOOP); r.watch(1000); ok(e.rb(bm.CPARM) == 1 and not r.calls and not r.msg(), 'watched, all quiet')
        r.watch(8000); ok(not r.calls and e.rb(bm.DISK_STATE) == 2, 'left in: nothing in 8 s')
        for v in (bm.NLAYER, bm.LRUN, bm.LPEND): e.wb(v, 2)
        e.wb(bm.LSTATE, bm.LS_PLAY); busy = 'playing' in case or 'writing' in case; lba = 3000; got = []
        if 'recording' in case: e.ww(bm.CUR_SCREEN, bm.SCR_RECORD); e.wb(bm.MSTATE, bm.MS_REC)
        if 'stock' in case: e.ww(bm.CUR_SCREEN, 0x0B)
        if busy: e.wb(0xFFF0D8, 1)                                        # a pad plays: Roland's poll is off, only the reads can notice
        tick = [0]
        def each():
            tick[0] += 1
            if tick[0] % 4: return                                          # a block every 100 ms
            if e.rb(bm.DISK_STATE) == 2 and busy: r.io(bm.VEC_READ, lba)
            if e.rb(bm.DISK_STATE) == 2 and 'writing' in case and d.slot is not A: got.append(r.io(bm.VEC_WRITE, lba))
        r.watch(500, each=each); t = r.ms(); n = len(d.log)
        if case.startswith('zip'): d.lock = False
        d.swap(None); quick = 'quick' in case
        if quick: r.watch(600, each=each); d.swap(B)
        hit = r.watch(15000, lambda: e.rb(bm.DISK_STATE) != 2, each); ok(hit, 'noticed after %.1f s' % ((r.ms() - t) / 1000))
        ok('quiet' in r.calls and 'off' in r.calls and 'save' not in r.calls, 'sounds stopped, nothing saved %s' % r.calls)
        ok(r.msg() == 14 and e.rb(bm.PAGE) == bm.P_LOOP and (('screen 5' in r.calls) == ('recording' in case or 'stock' in case)), 'DISK IS OUT, same page')
        ok((e.rb(bm.LRUN), e.rb(bm.NLAYER), e.rb(bm.LSTATE), e.rb(bm.MSTATE), e.rb(bm.DLATE)) == (0, 0, bm.LS_EMPTY, 0, 1), 'looper empty, no take running'); e.ww(bm.CUR_SCREEN, bm.SCREEN); del r.calls[:]
        if not quick: r.watch(12000); ok(not r.calls and r.msg() == 14, 'waits'); d.swap(A if 'back' in case else B)
        if 'synth' in case: e.wb(bm.KACTIVE, 1); r.watch(9000); ok(not r.calls, 'not loaded while KEYS plays'); e.wb(bm.KACTIVE, 0)
        t = r.ms(); hit = r.watch(25000, lambda: 'go 2' in r.calls); ok(hit and not r.msg() and e.rb(bm.PAGE) == bm.P_LOOP, 'the card that is in is loaded after %.1f s %s' % ((r.ms() - t) / 1000, r.calls))
        ok(not getattr(r, 'froze', 0), 'the ROM never waited for its own interrupt')
        ok(bytes(A) == a0 and bytes(B) == b0 and not d.writes, 'nothing written to either card (writes that reached the drive: %d of %d)' % (sum(got), len(got)))
        w = [x for x in d.log[n:] if x[1] in ('2A', 'AA')]; ok(not [x for x in w if quick and x[0] > t + 99999], 'writes sent: %d' % len(w))
        del r.calls[:]; e.wb(0xFFF0D8, 0); r.watch(8000); ok(not r.calls and e.rb(bm.DISK_STATE) == 2 and e.rb(bm.CPARM) == 1, 'and watched again')
        ok(r.io(bm.VEC_READ, 2000) and e.rw(0x40101E) == 0 and bytes(e.ram[0xC0000:0xC0200]) == bytes(d.img[2000 * 512:2001 * 512]), 'reads work')
    elif 'changed card' in case:                                          # a read gets "changed", then a write: refused. The control is the hole as it was: Roland's code alone
        arm = 'control' not in case; ok(r.mount() == 2, 'open')
        if arm: r.watch(300); ok(e.rb(bm.CPARM) == 1, 'watched')
        d.slot = B; d.open_card(); e.wb(0xFFF0D8, 1); e.stubs[test_cf.IDLE] = lambda e: None; r.io(bm.VEC_READ, 3000); e.stubs.pop(test_cf.IDLE)
        r.call(0x106142); d.loop(); e.wb(0xFFF0DF, 0); r.io(bm.VEC_WRITE, 3001); w = [x for x in d.log[-3:] if x[1] in ('2A', 'AA')]
        ok(bool(w) == (not arm) and (bytes(B) == b0) == arm, 'the write is %s' % ('refused' if arm else 'sent to the other card: the old fault'))
    elif case == 'swap row':                                              # SWAP CARD with the watch running: its own checks count
        r.mount(); r.watch(1000); r.swap_row(); d.swap(None); r.watch(6500, lambda: 'roland' in r.calls); r.watch(300); ok(e.rb(bm.DISK_STATE) == 2 and 'screen 2' in r.calls and 'quiet' not in r.calls, 'pulled at the question: the watch keeps out of it %s' % r.calls)
    ok(not e.odd, 'no odd accesses'); return out


def plain(image, L, case):
    a, b = ts.SMALL; r = Rig(image, lambda ms: tf.Card(a), L); r.image = image; e = r.e; out = []
    def ok(c, t): out.append((bool(c), 'plain card, %s: %s' % (case, t)))
    if case == 'nothing on the cable':
        e.card = r.d = test_cf_change.NoCard(0x7F); r.call('boot_disk'); e.wb(bm.PAGE, bm.P_MPC); r.call('late_open'); r.watch(3000)
        ok(r.msg() == 4 and not r.calls and e.rb(bm.DLATE) == 3 and r.ms() < 9000, 'NO DISK at once'); e.ww(bm.KEY_EVENT, 0x22); r.call('late_key'); ok(e.Z, 'then the keys work as without a disk'); return out
    if case == 'start':
        r.call('boot_disk'); ok(not e.card.log and e.rb(bm.DISK_STATE) == 0, 'the start does not talk to the card'); e.wb(bm.PAGE, bm.P_MPC); r.call('late_open'); t = r.ms()
        ok(r.watch(9000, lambda: 'go 2' in r.calls), 'opening MPC loads it (%.2f s)' % ((r.ms() - t) / 1000)); return out
    ok(r.mount() == 2, 'open'); e.wb(bm.PAGE, bm.P_MPC); r.watch(8000); ok(not r.calls and e.rb(bm.CPARM) == 1, 'left in: nothing in 8 s')
    r.d = e.card
    for lba in (0, 1, 63, 64, 126, 1008, 1071): r.io(bm.VEC_READ, lba); r.watch(600)
    ok(not r.calls and e.rb(bm.DISK_STATE) == 2, 'reads of first sectors are not taken for a new card')
    if case == 'keeps nothing':                                          # an adapter whose registers always read as after power-on
        q = type(e.card).read_reg; e.wb(bm.CPARM, 0); e.card.read_reg = lambda k: {2: 1, 3: 1, 4: 0, 5: 0, 6: 0xA0}.get(k) if k in (2, 3, 4, 5, 6) else q(e.card, k)
        r.watch(8000); ok(not r.calls and e.rb(bm.DISK_STATE) == 2, 'an adapter that keeps no marks is not taken for a new card'); return out
    if case == 'while playing':                                          # the reader asks an adapter that is empty
        e.wb(0xFFF0D8, 1); e.card = test_cf_change.NoCard(0x7F); t = r.ms(); r.io_ms = 0; e.stubs[test_cf.IDLE] = lambda e: None; r.watch(8000, lambda: e.rb(bm.DISK_STATE) != 2, lambda: e.rb(bm.DISK_STATE) == 2 and r.io(bm.VEC_READ, 3000))
        ok(e.rb(bm.DISK_STATE) != 2 and r.ms() - t < 1500, 'noticed after %.2f s, longest read %.0f ms' % ((r.ms() - t) / 1000, r.io_ms)); ok(r.took < 300, 'closed in %.0f ms' % r.took); return out
    e.card = tf.Card(b) if case == 'quick' else test_cf_change.NoCard(0x7F); e.wb(bm.DISK_CMD, 0x20 if case == 'in a read' else 0)
    t = r.ms(); ok(r.watch(5000, lambda: e.rb(bm.DISK_STATE) != 2) and r.took < 500, 'noticed after %.2f s, %.0f ms busy' % ((r.ms() - t) / 1000, r.took)); ok('quiet' in r.calls and 'save' not in r.calls and r.msg() == 14 and e.rb(bm.PAGE) == bm.P_MPC, 'quiet, DISK IS OUT, same page'); del r.calls[:]
    if case != 'quick': r.watch(4000); ok(not r.calls, 'waits'); e.card = tf.Card(b)
    ok(r.watch(9000, lambda: 'go 2' in r.calls) and e.rb(cf_patch.PCNT) == b.listed(), 'the new one is open'); ok(not [x for x in e.card.log if x[0] in (0x30, 0xC5)], 'nothing written to it'); ok(not e.odd, 'no odd accesses'); return out


def anim(image, L, case):
    """the start animation with the keys as the boot ROM sees them: switch numbers that are down, by time in ms"""
    out = []; e = tf.boot(image, test_cf_change.NoCard(0x7F)); t = [0.0]; end = []
    down = {'none': lambda t: [], 'PLAY at 2 s': lambda t: [62] if t > 2000 else [], 'EXIT held from the start': lambda t: [30], 'EXIT held, then PLAY': lambda t: [30] + ([62] if t > 3000 else []),
            'YES at 1 s': lambda t: [75] if 1000 < t < 1060 else [], 'pad 5 for 30 ms': lambda t: [4] if 1500 < t < 1530 else [], 'unused lines': lambda t: [64, 65, 67, 72] if t > 900 else []}[case]
    want = {'none': (None, 0), 'PLAY at 2 s': (2000, 0), 'EXIT held from the start': (None, 1), 'EXIT held, then PLAY': (3000, 1), 'YES at 1 s': (1000, 0), 'pad 5 for 30 ms': (1500, 0), 'unused lines': (None, 0)}[case]
    def bits(): 
        v = bytearray(10)
        for k in down(t[0]): v[k >> 3] |= 1 << (k & 7)
        return v
    rb = e.rb
    def read(a):
        a &= 0xFFFFFF
        if 0xE00040 <= a < 0xE00048: return bits()[a - 0xE00040]
        if a in (0xFFFF54, 0xFFFF5F): return ~bits()[8 + (a == 0xFFFF5F)] & 0xFF
        return rb(a)
    e.rb = read; rl, rw = e.rl, e.rw
    e.rl = lambda a: int.from_bytes(bytes(read(a + i) for i in range(4)), 'big') if 0xE00040 <= a & 0xFFFFFF < 0xE00048 else rl(a)
    e.wl(0x401EC4, 0x4C0000); frames = []
    e.stubs[bootanim.DELAY] = lambda e: t.__setitem__(0, t[0] + e.er[0] / 1000); e.stubs[bootanim.EPILOGUE] = lambda e: end.append(t[0])
    for v in range(bm.RAM_BASE, bm.RAM_BASE + 0xA00): e.wb(v, 0xA5)
    e.call(int.from_bytes(image[bootanim.PATCH_AT - 0x100000 + 1:][:3], 'big'), limit=60_000_000)
    full = sum(n for _, n in bootanim.frames()) * 50; stop = want[0] or full
    out.append((len(end) == 1 and stop <= end[0] <= stop + 25, 'animation, %s: over after %.2f s (all of it %.2f)' % (case, end[0] / 1000, full / 1000)))
    out.append((bool(e.rb(bm.BOOTHELD)) == bool(want[1]), 'animation, %s: %s' % (case, 'held at power-on: Roland\'s way' if want[1] else 'not held at power-on')))
    out.append((e.rb(bm.DLATE) == 0 and e.rb(bm.CPARM) == 0 and not e.odd, 'animation, %s: our RAM is set up, no odd accesses' % case)); return out


def screens(path):
    import test_v10
    sim = test_v10.KeysSim(open(path, 'rb').read(), labels()); e = sim.e; bad = 0; tiles = [t for t, _ in bm.TILES]
    def chk(ok, t):
        nonlocal bad; bad += not ok; print('ok  ' if ok else 'FAIL', t)
    e.stubs[sim.L['disk_watch']] = lambda e: None
    def home(tile): e.wb(bm.PAGE, bm.P_HOME); sim.call('menu', 0); sim.run(3); e.wb(bm.DWN, 0); e.wb(bm.SWST, 0); e.wb(bm.MSG, 0); e.wb(bm.CUR, tiles.index(tile)); sim.key(bm.K_ENTER); sim.run(3); return e.rb(bm.PAGE), e.rb(bm.MSG), e.rb(bm.DWN)
    e.wb(bm.DISK_STATE, 0); e.wb(bm.DRIVE_PRESENT, 0)
    for late, want in ((1, {'mpc': (bm.P_MPC, 1), 'loop': (bm.P_LOOP, 1), 'card': (bm.P_LAB, 1), 'route': (bm.P_ROUTE, 0), 'mfx': (bm.P_MFX, 0), 'lab': (bm.P_LAB, 0)}),
                       (3, {'mpc': (bm.P_MPC, 0), 'loop': (bm.P_LOOP, 0), 'card': (bm.P_LAB, 1)}), (0, {'mpc': (bm.P_MPC, 0), 'loop': (bm.P_LOOP, 0), 'card': (bm.P_LAB, 0)})):
        for tile, (page, load) in want.items():
            e.wb(bm.DLATE, late); p, m, n = home(tile); chk((p, m, n) == (page, 12 * load, bm.LATE_LOOKS * load), 'DLATE %d, tile %s: page %d, %s' % (late, tile, p, 'LOADING DISK' if load else 'nothing loaded'))
    def pic(): sim.call('draw'); sim.run(1); return [''.join('#' if v else '.' for v in r) for r in sim.shot().px]
    def clean(page, tr=0, lmsg=0):
        for v, x in ((bm.KDMENU, 0), (bm.LMSG, lmsg), (bm.LDEBUG, tr), (bm.PAGE, page)): e.wb(v, x)
    boxes = {}                                                              # every page shows the disk messages, the LOOP page and its trace pages too
    for name, page, tr in [('home', bm.P_HOME, 0), ('MPC', bm.P_MPC, 0), ('LOOP', bm.P_LOOP, 0)] + [('LOOP trace %d' % k, bm.P_LOOP, k) for k in (1, 2, 3)] + [
            ('KEYS', bm.P_KEYS, 0), ('ROUTING', bm.P_ROUTE, 0), ('LAB', bm.P_LAB, 0), ('MFX', bm.P_MFX, 0), ('LOOP SETUP', bm.P_LSET, 0)]:
        clean(page, tr); e.wb(bm.MSG, 0); base = pic()
        for m in range(4, len(bm.POPUPS) + 1):
            if m >= bm.MSG_SLD: sim.call('now_ms0'); e.wl(bm.SLDT, e.er[0])                # the slider's two go by themselves: it moved just now
            e.wb(bm.MSG, m); p = pic()
            d = [(x, y) for y, r in enumerate(p) for x, v in enumerate(r) if v != base[y][x]]; xs = [x for x, _ in d]
            if name == 'home': boxes[m] = (min(xs), max(xs), min(y for _, y in d), max(y for _, y in d)) if d else None
            x0, x1, y0, y1 = boxes[m] or (0, 0, 0, 0); same = [r[x0:x1 + 1] for r in p[y0:y1 + 1]]
            if name == 'home': ref = boxes.setdefault('px', {}); ref[m] = same
            good = d and min(xs) > 0 and max(xs) < len(p[0]) - 1 and same == ref[m]
            if not good or m >= 12: chk(good, '%s: message %d %r is on the screen, as on the home menu' % (name, m, bm.POPUPS[m - 1][1]))
    clean(bm.P_LOOP, 0, 6); e.wb(bm.MSG, 12); p = pic(); clean(bm.P_LOOP); q = pic(); chk(p == q, 'LOOP: a disk message goes before the looper\'s own'); e.wb(bm.MSG, 0)
    ram = tf.boot(open(path, 'rb').read(), None)
    for v, rom, n in ((bm.VEC_IDE, bm.ROM_IDE, 'interrupt'), (bm.VEC_INIT, bm.ROM_INIT, 'init'), (bm.VEC_EJECT, bm.ROM_EJECT, 'eject'), (bm.VEC_READ, bm.ROM_READ, 'read'), (bm.VEC_WRITE, bm.ROM_WRITE, 'write')):
        chk(ram.rl(v) == 0x5A000000 | rom, 'the boot ROM\'s table: %s at %06X' % (n, v))
    chk(not e.odd, 'no odd accesses'); return bad


LABELS = None
def labels():
    global LABELS; LABELS = LABELS or bm.build()[1]; return LABELS
def setup(cards, lab):
    global LABELS; LABELS = lab; ts.setup(cards)
def job(a):
    path, img, kind, case = a; image = open(path, 'rb').read(); L = LABELS or labels()
    try:
        if kind == 'anim': return anim(image, L, case)
        if kind == 'plain': return plain(cf_patch.patch(image)[0], L, case)
        z = open(img, 'rb').read(); return zulu(image, L, ts.disk(z, b'AAAA'), ts.disk(z, b'BBBB'), case)
    except Exception as x:
        import traceback; return [(False, '%s %s: %r %s' % (kind, case, x, traceback.format_exc().splitlines()[-3:-1]))]


def main(path, img='', only=''):
    import subprocess, tempfile
    if __name__ != '__main__': sys.exit(subprocess.run([sys.executable, '-I', os.path.abspath(__file__), path, img]).returncode)
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'); img = img if img.endswith('.img') else os.path.join(root, 'work', 'v198.img')
    with cf.ProcessPoolExecutor(2) as ex, tempfile.TemporaryDirectory() as d:
        p0 = os.path.join(d, 'formatter.bin'); raw = os.path.join(root, 'sp808_v1050_raw.bin')
        open(p0, 'wb').write(bytes(cf_patch.stock(open(raw, 'rb').read())[0])); cards = [x[0] for x in ex.map(tf.fmt, [(p0, g) for g in (0.5, 4)])]
    bad = screens(path)
    jobs = [(path, img, 'anim', c) for c in ('none', 'PLAY at 2 s', 'EXIT held from the start', 'EXIT held, then PLAY', 'YES at 1 s', 'pad 5 for 30 ms', 'unused lines')]
    jobs += [(path, img, 'zulu', c) for c in ('start', 'empty start', 'zip start', 'held', 'another page', 'pull', 'pull, back', 'pull, quick', 'pull, playing', 'pull, playing, quick', 'pull, writing',
                                              'pull, writing, quick', 'pull, recording', 'pull, stock screen', 'pull, synth', 'zip pull', 'zip pull, quick', 'changed card, write', 'control: changed card, write', 'swap row')]
    jobs += [(path, img, 'plain', c) for c in ('start', 'nothing on the cable', 'slow', 'quick', 'in a read', 'keeps nothing', 'while playing')]
    with cf.ProcessPoolExecutor(6, initializer=setup, initargs=(cards, labels())) as ex:
        for res in ex.map(job, [j for j in jobs if only in j[2] + ' ' + j[3]]):
            for ok, t in res: bad += not ok; print('ok  ' if ok else 'FAIL', t, flush=True)
    print('%d checks failed' % bad if bad else 'ALL OK'); sys.exit(bad != 0)


if __name__ == '__main__': main(*sys.argv[1:4])
