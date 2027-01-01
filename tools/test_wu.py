"""OS update without the card (v2.17): our receiver runs in the CPU emulator, against wu_pack.py's sender and reference receiver.

usage: python -I tools/test_wu.py work/build_v217/sp808_v10.bin [new.bin with --part] [--part full|crc|nobase|cases|ops]       (no --part = all at once)
full = one update with every byte copied for real; crc = the CRC-32 for real, over one image; nobase = an update that needs no old file; cases = questions, lost and wrong blocks, timeouts, busy, bad files
(there CRC-32 and copies are done by Python); ops = 1500 random blocks, right and wrong ones, compared with the reference receiver.
Roland's parts (screens, disk, flash write) are stubs that are only counted: tools of the full emulator test those."""
import os, random, struct, subprocess, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_v10, wu_pack as wp, wu_os as wu
bm = test_v10.bm
bad = []


def check(ok, what):
    print('%s %s' % ('ok  ' if ok else 'FAIL', what), flush=True)
    if not ok: bad.append(what)


class Rig:
    def __init__(self, img, fast=True, slowcopy=False, disk=2, answer='yes'):
        self.sim = test_v10.KeysSim(img, bm.build()[1]); e = self.e = self.sim.e; e.on_step = None; self.img = bytes(img[:wp.SIZE])
        self.L = wu.code(self.x())[1]; self.t = 1000; self.q = []; self.out = bytearray(); self.stats = []; self.log = []; self.answer = answer; self.sender = None; self.shown = 0
        e.wl(bm.TICK_MS, bm.ticks(self.t)); rb, wb = e.rb, e.wb
        def r(a):
            a &= 0xFFFFFF
            if a == wu.KEYS: return self.keys()
            return 0x80 if a == wu.SSR else rb(a)
        def w(a, v):
            if a & 0xFFFFFF == wu.TDR: return self.tx(v & 0xFF)
            wb(a, v)
        e.rb, e.wb = r, w; s = e.stubs
        s[wu.MIDI_READ] = self.read; s[wu.MIDI_RESET] = lambda e: (self.q.clear(), self.log.append('reset'))
        for n, a in dict(clear=wu.CLEAR, show=wu.SHOW, at=wu.AT, str=wu.STR, save=wu.SAVE, force=bm.FORCE_SCREEN, go=bm.DISK_GO).items(): s[a] = lambda e, n=n: self.junk(n)
        s[wu.SAVE] = lambda e: self.junk('save' if e.g16(0) == 1 else 'save %d' % e.g16(0))
        s[wu.DISK_DONE] = lambda e: (self.junk('done'), e.ww(wu.DISK_ERR, self.save_err & 0xFFFF), e.wb(0x401000, self.save_err >> 16)); self.save_err = 0
        s[wu.STR] = lambda e: (self.lines.append(bytes(self.mem(e.er[0], 24)).split(b'\0')[0].decode()), self.junk('str')); self.lines = []
        s[wu.NUM] = lambda e: (self.junk('num %d' % e.g16(1)))
        for a in wu.NOTES_OFF + (0x4002E0, 0x14169E, 0x1356AE, 0x13089C): s[a] = lambda e, a=a: self.junk('%X' % a)
        def mount(e): e.wb(bm.DISK_STATE, 2); self.junk('mount')
        s[bm.DISK_CHECK] = mount
        if fast:
            def crc(e): a = e.er[2]; v = zlib.crc32(self.mem(a, wp.SIZE)); self.junk('crc'); e.er[0] = v; e.er[2:6] = [0xDEADBEE1 + i for i in range(4)]
            s[self.L['crc32']] = crc
            def copy(e):
                a, n, d = e.er[0], e.er[5], e.er[6]
                if a + n <= d or a >= d + n or a > d: e.ram[d - 0x400000:d - 0x400000 + n] = self.mem(a, n)
                else:
                    for i in range(n): e.wb(d + i, e.rb(a + i))
                e.er[6] = d + n; e.er[5] = 0
            if not slowcopy: s[self.L['copy']] = copy
        for a, v in wu.INIT: e.wb(a, v)
        e.wb(wu.TRANSPORT, 2); e.ww(bm.CUR_SCREEN, bm.SCREEN); e.wb(bm.PAGE, bm.P_HOME); e.wb(bm.DISK_STATE, disk); e.ww(wu.V_RUN, struct.unpack('>H', img[14:16])[0])
        for a in (bm.MSTATE, bm.LRUN, bm.KACTIVE, 0x401000, wu.AUTO, wu.SECS, wu.AUTOST): e.wb(a, 0)
        e.wb(wu.SONG, 0x80)                                              # a song is open
        e.ww(bm.VOL_CLUSTERS, 0x0C7E if disk else 0); e.wb(0x401000, 0 if disk else 0xA0); e.wb(bm.DRIVE_PRESENT, 1)      # read on the unit: a mounted Zip, idle / the drive without a card
        def now(e): self.tick(1); e.er[0] = self.t                          # time goes on in the loops that only wait (the real one: test_loop_len)
        s[bm.build()[1]['now_ms0']] = now
        self.flash = None
    @staticmethod
    def x():
        L = bm.build()[1]
        return dict(now=L['now_ms0'], page=bm.PAGE, home=bm.P_HOME, cur=bm.CUR_SCREEN, screen=bm.SCREEN, busy=(bm.MSTATE, bm.LRUN, bm.KACTIVE), cmd=0x401000, force=bm.FORCE_SCREEN,
                    state=bm.DISK_STATE, check=bm.DISK_CHECK, go=bm.DISK_GO, sig=bm.build()[1]['drive_sig'], late=bm.DLATE)
    def junk(self, n):                                               # Roland's routines keep er2-er6 only
        self.log.append(n); self.e.er[0], self.e.er[1] = 0xDEADBEE1, 0xBADC0DE3
    def mem(self, a, n): return bytes(self.e.flash[a - 0x100000:a - 0x100000 + n]) if a < 0x400000 else bytes(self.e.ram[a - 0x400000:a - 0x400000 + n])
    def status(self): return struct.unpack('>BBHII', self.mem(wp.STATUS, 12))
    def tx(self, v):
        self.out.append(v)
        if v == 0xF7:
            i = self.out.rindex(0xF0); f = bytes(self.out[i:]); assert f[:4] == b'\xF0\x7D\x08\x11' and len(f) == 19, f.hex()
            self.stats.append(struct.unpack('>BBHII', wp.from7(f[4:-1]))); assert self.stats[-1] == self.status(), 'reply and RAM differ'
    def tick(self, ms=1): self.t += ms; self.e.wl(bm.TICK_MS, bm.ticks(self.t))
    def keys(self):
        if self.status()[0] == wp.ASK:
            self.shown += 1; self.tick(20)
            if self.shown < 3: return 0x08                               # still held from before: must not count
            if self.shown > (50 if self.answer in ('yes', 'no') else 400): return {'yes': 8, 'no': 2}.get(self.answer, 0)
        return 0
    def read(self, e):
        if not self.q and self.sender: self.sender(self)
        if self.q: v = self.q.pop(0); self.tick(0)
        else: v = 0xFFFF; self.tick(5)
        e.er[1] = 0xBADC0DE1; e.s16(0, v)
    def run(self, first, limit=4_000_000):
        """first = the START frame, picked up by the OS's own MIDI read; the rest comes from self.sender"""
        e = self.e; hold, self.sender = self.sender, None; self.q += list(first)
        while self.q: e.steps = 0; e.call(self.L['midi'], limit=limit)
        self.sender = hold; keep = [0x11111111 * (i + 1) for i in range(7)]; e.er[:7] = keep[:]; e.steps = 0
        class Done(Exception): pass
        def flash(e): self.flash = self.mem(wu.IMG, wp.SIZE); raise Done
        n = len(self.stats)
        if e.rb(wu.RDY):
            sites = e.stubs; e.stubs[0x4005BC] = flash
            step = e.step
            def st():
                if e.pc == 0x4005BC: flash(e)
                step()
            if hasattr(e, 'step'): e.step = st
            try: e.call(wu.BASE, limit=limit); assert e.er[:7] == keep, 'registers changed'; assert e.rb(wu.RDY) == 0
            except Done: pass
            e.step = step
        return self.status()


class Sender:
    """one block at a time; lose = part of the frames that miss a byte, spoil = that get a wrong bit"""
    def __init__(self, fs, lose=0.0, spoil=0.0, seed=3, stop_at=None, skip=None, clock=False):
        self.fs, self.lose, self.spoil, self.r, self.t, self.sent, self.stop_at, self.clock = fs, lose, spoil, random.Random(seed), 0, 0, stop_at, clock; self.last = None
    def __call__(self, rig):
        st, _, nxt, _, _ = rig.status()
        if st != wp.RECV or self.stop_at is not None and nxt >= self.stop_at: return
        if self.last == nxt and rig.t - self.t < 60: return
        self.last, self.t = nxt, rig.t; d = bytearray(self.fs[nxt + 1]); self.sent += 1
        if self.r.random() < self.spoil: d[self.r.randrange(len(d))] ^= 1 << self.r.randrange(8)
        if self.r.random() < self.lose: del d[self.r.randrange(len(d))]
        if self.clock: d = bytearray(x for b in d for x in (0xF8, b))
        rig.q += list(d)


def full(old, new):
    fs = wp.frames(old[:wp.SIZE], new); r = Rig(old, slowcopy=True); r.sender = Sender(fs); st = r.run(fs[0], 60_000_000)
    check(st[0] == wp.WRITE and r.flash == new and st[3] == zlib.crc32(old[:wp.SIZE]), 'full update, every byte copied for real: the image for the flash is the new one (%d frames)' % len(fs))
    check(r.log[-4:] == ['4002E0', '14169E', '1356AE', '13089C'] and r.log.count('save') == 1, 'the song is saved once, then Roland\'s steps in his order')
    check(not r.e.odd, 'no odd accesses')


def crc(old, new):
    r = Rig(old, fast=False); e = r.e; e.er[2] = wu.FLASH; e.er[6] = 0x12345678; e.steps = 0; e.call(r.L['crc32'], limit=60_000_000)
    check(e.er[0] == zlib.crc32(old[:wp.SIZE]) and e.er[6] == 0x12345678 and not e.odd, 'CRC-32 over the running image, every instruction run: %08X' % e.er[0])


def nobase(old, new):
    w = bytearray(wp.SIZE); w[:0x1000] = new[:0x1000]; w[-32:] = new[:32]; w = bytes(w)                      # a small one: a whole OS is thousands of blocks
    n = wp.frames(old[:wp.SIZE], w, nobase=True); r = Rig(old); r.sender = Sender(n); r.run(n[0], 20_000_000)
    check(r.flash == w and r.status()[3] == zlib.crc32(old[:wp.SIZE]), 'without a base: %d frames' % len(n))
    r = Rig(old); r.sender = Sender([n[0]] + wp.frames(old[:wp.SIZE], w)[1:]); r.run(n[0]); check(r.status()[1] == wp.E_DATA and r.flash is None, 'without a base, but a block that copies from it: refused')


def cases(old, new):
    o = old[:wp.SIZE]; fs = wp.frames(o, new); N = len(fs)
    def go(first=None, **k):
        s = {a: k.pop(a) for a in ('lose', 'spoil', 'stop_at', 'clock', 'fs') if a in k}; pre = k.pop('pre', None); r = Rig(old, **k); r.sender = Sender(s.pop('fs', fs), **s)
        if pre: pre(r)
        r.end = r.run(first or fs[0]); return r
    r = go(); check(r.flash == new and [s[0] for s in r.stats[:3]] == [1, 2, 3] and r.stats[-1][0] == 5, 'an update: states 1, 2, 3 ... 5, the new image')
    v = struct.unpack('>H', new[14:16])[0]; check('num %d' % ((v - 1000) * 10) in r.log and v > 1110, 'the question shows the new version (%d as %.2f)' % (v, (v - 1000) / 100))
    r = go(lose=.2, spoil=.2); check(r.flash == new, '20 %% of the blocks miss a byte, 20 %% have a wrong bit: right all the same (%d frames for %d)' % (r.sender.sent, N))
    r = go(clock=True); check(r.flash == new, 'MIDI clock in between')
    r = go(disk=0); check(r.flash == new and 'save' not in r.log, 'no disk in: works, nothing is saved')
    check(r.flash == new, 'and without a song to save'); r = go(); check('save' in r.log, 'YES saves the song with its changes'); r = go(pre=lambda r: r.e.wb(wu.SONG, 0x84)); check('save 0' in r.log and 'save' not in r.log, 'a protected song is left alone')
    def auto(r): r.e.wb(wu.AUTO, 1); r.t0 = r.t
    asks = lambda r: [s[2] for s in r.stats if s[0] == wp.ASK]
    r = go(pre=auto, answer='-'); check(r.flash == new and asks(r) == list(range(10, 0, -1)) and 'save' in r.log and r.stats[-1][0] == 5, 'AUTO: nobody at the unit, counts 10 ... 1, saves the song, new image %s' % asks(r))
    check(r.lines[:10] == ['YES IN %2d S, NO=STOP' % i for i in range(10, 0, -1)] and [s[2] for s in r.stats if s[0] == wp.RECV][0] == 0, 'what the screen says: %s ...; the blocks start at 0' % r.lines[:2])
    r = go(pre=auto); check(r.flash == new and len(asks(r)) < 10, 'AUTO, and YES pressed: at once')
    for err, n in ((0x0001, 'an error'), (0xA00000, 'the drive hangs')):
        r = go(pre=lambda r: (auto(r), setattr(r, 'save_err', err)), answer='-'); check(r.end[:2] == (0x80, wp.E_SAVE) and r.flash is None and 'mount' not in r.log and r.log[-1] == 'force' and wp.RECV not in [s[0] for s in r.stats], 'AUTO, the save fails (%s): stopped, samples untouched, menu back' % n)
        r = go(pre=lambda r: (auto(r), setattr(r, 'save_err', err))); check(r.flash == new and r.e.rw(wu.SAVED) != 0, 'the same with a finger on YES: goes on, word kept: %04X' % r.e.rw(wu.SAVED))
    r = Rig(old, answer='-'); auto(r); r.sender = lambda r: r.q.extend(wp.frame(wp.ABORT, 0)) if r.status()[0] == wp.ASK and r.status()[2] == 4 else None; r.run(fs[0]); check(r.status()[:2] == (0x80, wp.E_ABORT) and 'save' not in r.log and r.log[-1] == 'force' and r.e.rb(wu.AUTOST) == 0x80 and r.status()[2] == 0, 'ABORT with 4 s left: the countdown stops')
    r = go(pre=auto, answer='no'); check(r.end[:2] == (0x80, wp.E_NO) and r.flash is None and 'save' not in r.log, 'AUTO, and NO pressed: stopped')
    def late(r): auto(r); r.e.wb(bm.DLATE, 1)
    r = go(pre=late, answer='-', disk=0); check(r.flash == new and asks(r) == list(range(10, 0, -1)) and 'save' not in r.log, 'AUTO, disk not loaded since power-on (v2.45): counts, nothing to save, new image')
    for n, p2 in (('protected song', lambda r: r.e.wb(wu.SONG, 0x84)), ('no disk', None), ('a disk was looked for and not found', lambda r: (r.e.wb(bm.DLATE, 3), r.e.wb(bm.DISK_STATE, 0))), ('AUTO off', lambda r: r.e.wb(wu.AUTO, 0)), ('AUTO = FFh (not our value)', lambda r: r.e.wb(wu.AUTO, 0xFF))):
        def pre(r): auto(r); p2 and p2(r)
        r = Rig(old, answer='-', disk=2 if p2 else 0); pre(r); r.sender = lambda r: r.q.extend(wp.frame(wp.ABORT, 0)) if r.status()[0] == wp.ASK and r.shown > 1500 else None; r.run(fs[0])
        check(r.end if False else r.status()[:2] == (0x80, wp.E_ABORT) and set(asks(r)) == {0} and r.t - r.t0 > 20000 and 'save' not in r.log and r.flash is None, '%s: asks, for %.0f s, no countdown' % (n, (r.t - r.t0) / 1000))
    r = go(answer='no'); check(r.end[:2] == (0x80, wp.E_NO) and r.flash is None and 'save' not in r.log and r.log[-1] == 'force' and 'mount' not in r.log, 'NO: back to the menu, samples untouched')
    r = go(stop_at=N // 2); check(r.end[:2] == (0x80, wp.E_TIME) and r.flash is None and r.log[-2:] == ['mount', 'go'] and 30000 < r.t < 60000, 'the link is lost half way: over after 30 s, the disk is loaded again')
    r2 = r; r2.shown = 0; r2.sender = Sender(fs); r2.e.wb(bm.DISK_STATE, 2); r2.run(fs[0]); check(r2.flash == new, 'the same unit, second try: works')
    r = go(stop_at=N // 2, disk=0); check(r.end[1] == wp.E_TIME and r.log[-1] == 'force' and 'mount' not in r.log, 'the same without a disk')
    r = go(fs=[fs[0]] + fs[1:4] + [wp.frame(wp.ABORT, 0)] * N); check(r.end[:2] == (0x80, wp.E_ABORT) and r.flash is None, 'ABORT while receiving')
    r = Rig(old, answer='-'); r.sender = lambda r: r.q.extend(wp.frame(wp.ABORT, 0)) if r.status()[0] == wp.ASK and r.shown > 20 else None; r.run(fs[0]); check(r.status()[:2] == (0x80, wp.E_ABORT) and r.log[-1] == 'force', 'ABORT while the question is up')
    w = bytearray(new); w[0x51234] ^= 4; r = go(fs=[fs[0]] + wp.frames(o, bytes(w))[1:]); check(r.end[1] == wp.E_IMAGE and r.flash is None, 'one wrong bit in the finished image: not written')
    w = bytearray(new); w[wp.SIZE - 3] ^= 1; f = wp.frames(o, bytes(w)); r = go(f[0], fs=f); check(r.end[1] == wp.E_IMAGE and r.flash is None, 'CRC-32 right, but not an OS image (its end): not written')
    w = bytearray(new); w[4:8] = b'XXXX'; w[-28:-24] = b'XXXX'; f = wp.frames(o, bytes(w)); r = go(f[0], fs=f); check(r.end[1] == wp.E_IMAGE and r.flash is None, 'the same, its signature')
    p = bytearray(wp.from7(fs[0][4:-1])[3:-2]); p[7] ^= 1; r = go(wp.frame(wp.START, 0, bytes(p))); check(r.end[:2] == (0x80, wp.E_BASE) and r.end[3] == zlib.crc32(o) and not r.shown, 'for another running OS: refused, and it says which one runs')
    r = go(wp.frame(wp.START, 0, b'\x02' + bytes(15))); check(r.end[1] == wp.E_FORMAT, 'unknown format')
    r = go(wp.frame(wp.START, 0, bytes(3))); check(r.end[1] == wp.E_FORMAT, 'START too short')
    for n, a, v in (('playing', wu.TRANSPORT, 3), ('recording', bm.MSTATE, 1), ('loops run', bm.LRUN, 1), ('KEYS on', bm.KACTIVE, 1), ('a disk command runs', 0x401000, 0xA0), ('another page', bm.PAGE, bm.P_MPC)):
        r = go(pre=lambda r: r.e.wb(a, v)); check(r.end[:2] == (0x80, wp.E_BUSY) and not r.log, 'busy: ' + n)
    r = go(pre=lambda r: r.e.ww(bm.CUR_SCREEN, 9)); check(r.end[1] == wp.E_BUSY, 'busy: a stock screen')
    over = [0]
    def flood(r, s=Sender(fs)):
        if r.status()[:1] == (wp.RECV,) and r.status()[2] == 5 and not over[0]: over[0] = 1; r.q += [0xF0, 0x7D, 0xFFFE]; return
        s(r)
    r = Rig(old); r.sender = flood; r.run(fs[0]); check(r.flash == new and 'reset' in r.log, 'the MIDI queue runs over once: goes on')
    r = Rig(old); rnd = random.Random(8); st0 = r.status(); r.q = [b for _ in range(300) for b in [0xF0, 0x7D, 8, 0x10][:rnd.choice((1, 2, 3, 4, 4, 4))] + [rnd.randrange(128 if rnd.random() < .97 else 256) for _ in range(rnd.randrange(40))] + [0xF7] * rnd.randrange(2)]
    k = 0
    while r.q:
        r.e.steps = 0; r.e.call(r.L['midi'])
        if r.e.rb(wu.RDY): k += 1; r.e.steps = 0; r.e.call(wu.BASE)
    check(r.status() == st0 and not r.log and k > 30, 'random MIDI, %d frames that only look like ours: nothing happens' % k)
    s = list(b'\x90\x24\x64') + [0xF8] + list(b'\xF0\x41\x10\x42\xF7'); r = Rig(old); r.q = s[:]; got = []
    for _ in s: r.e.steps = 0; r.e.call(r.L['midi']); got.append(r.e.g16(0))
    check(got == s and not r.e.rb(wu.RDY), 'other MIDI passes unchanged')
    check(not r2.e.odd and not r.e.odd, 'no odd accesses')


def random_ops(old, new):
    o = old[:wp.SIZE]; r = Rig(old); e, rnd = r.e, random.Random(11); n = dict(ok=0, no=0); wrong = 0
    num = lambda v: (v & 0xFFFFFF).to_bytes(3, 'big')
    for k in range(1500):
        u = wp.Unit(o); made = rnd.choice((0, 1, 77, 5000, wp.SIZE - 70, wp.SIZE - 1, wp.SIZE)); u.new = bytearray(new[:made]); u.dist = rnd.choice((0, 0, 9, -9, 4000, -made, wp.SIZE - made)); nb = int(rnd.random() < .1)
        u.info = (1, nb); p = b''
        for _ in range(rnd.randrange(1, 9)):
            kind = rnd.randrange(4); ln = rnd.choice((1, 2, 7, 63, 64, 65, 300, 0)) if kind else rnd.randrange(1, 65); here = rnd.choice((0, made - 1, made, made // 2, wp.SIZE - 1, wp.SIZE - ln, wp.SIZE, rnd.randrange(1 << 24)))
            q = bytes((kind << 6 | (ln - 1 if 0 < ln < 64 or not kind else 63),)) + (num(ln) if kind and not 0 < ln < 64 else b'') + (num(max(here, 0)) if kind > 1 else b'') + (rnd.randbytes(ln) if not kind else b'')
            if len(p) + len(q) > wp.MAX: break
            p += q
        if rnd.random() < .15: p = p[:rnd.randrange(len(p) + 1)]
        e.ram[wu.IMG - 0x400000:wu.IMG - 0x400000 + made] = u.new; e.wl(wu.MADE, made); e.wl(wu.DIST, u.dist & 0xFFFFFFFF); e.wb(wu.FLAGS, nb); e.ww(wu.PLEN, len(p)); e.wl(wu.IMG + wp.SIZE, 0x5AA5C33C)
        for i, b in enumerate(p): e.wb(wu.DEC + 3 + i, b)
        ok = u.unpack(p); e.steps = 0; e.call(r.L['unpack'], limit=400000); got = e.g16(0) & 0xFF == 0
        same = got == ok and (not ok or e.rl(wu.MADE) == len(u.new) and r.mem(wu.IMG, len(u.new)) == bytes(u.new) and e.rl(wu.DIST) == u.dist & 0xFFFFFFFF) and e.rl(wu.IMG + wp.SIZE) == 0x5AA5C33C
        n['ok' if ok else 'no'] += 1; wrong += not same
        if not same and wrong < 4: print('     differs:', k, made, u.dist, nb, p.hex()[:80], ok, got)
    check(not wrong and min(n.values()) > 200, '1500 random blocks as the reference: %d taken, %d refused, nothing written past the image' % (n['ok'], n['no']))


def unit(old, new, boot, ram0):
    """the whole way with Roland's own code: the boot ROM (MIDI queue, text, flash routine), a booted unit's RAM and a model of the flash. No disk, so nothing is saved"""
    import h8emu
    fs = wp.frames(old[:wp.SIZE], new); L = wu.code(Rig.x())[1]
    class Restart(Exception): pass
    class U(h8emu.Emu):
        def __init__(self, power_cut=None):
            super().__init__(old); self.boot = boot; self.ram[:0x40000] = ram0[:0x40000]; self.fl = bytearray(old[:wp.SIZE]) + b'\xff' * 0x40000; self.mode, self.busy, self.last, self.latch = 'read', 0, None, 0
            self.code_lo, self.code_hi = 0, 0x1000000; self.n = 0; self.sent = 0; self.at = 0; self.hist = []; self.wrote = 0; self.cut = power_cut
            self.ide = {4: 3, 6: 1, 8: 0xFE, 10: 0xFF, 0x1C: 0x50}; self.mode_hi = 0x49; self.before = None      # a ZuluIDE after a command, the gate array in ATAPI mode
        def rb(self, a):
            a &= 0xFFFFFF
            if 0x100000 <= a < 0x200000:
                if self.mode == 'read': return self.fl[a - 0x100000]
                if a & 1 and self.busy: self.busy -= 1; return 0
                return 0x80 if a & 1 else 0
            if a < 0x100000: return boot[a]
            if 0x600000 <= a < 0x600020: return self.ide.get(a - 0x600000, 0)
            if 0x400000 <= a < 0x800000: return self.ram[a - 0x400000] if a - 0x400000 < len(self.ram) else 0
            if a == wu.KEYS: self.held = getattr(self, 'held', 0) + 1; return 8 if self.st() == wp.ASK and self.held > 400 else 0
            if a == wu.SSR: return 0x84
            return self.onchip[a - 0xFFF000] if a >= 0xFFF000 else 0
        def wb(self, a, v):
            a &= 0xFFFFFF; v &= 255
            if a == 0x60000E and v == 8 and self.mode_hi & 8: self.ide = {4: 1, 6: 1, 8: 0x14, 10: 0xEB, 0x1C: 0}; self.before = self.wrote
            if 0x100000 <= a < 0x200000:
                if a & 1: self.cmd(a - 1, self.latch << 8 | v)
                else: self.latch = v
            elif 0x400000 <= a < 0x400000 + len(self.ram): self.ram[a - 0x400000] = v
            elif a >= 0xFFF000: self.onchip[a - 0xFFF000] = v
        def cmd(self, a, v):                                              # as the flash chip: 20 D0 = erase 64 KB, 40 + word = write (1 -> 0 only)
            o = a - 0x100000; self.wrote += 1
            if self.cut and self.wrote > self.cut: raise Restart
            if self.last == 'w': self.fl[o] &= v >> 8; self.fl[o + 1] &= v & 255; self.last = None; self.mode = 'status'; self.busy = 1
            elif self.last == 'e' and v == 0xD0: o &= ~0xFFFF; self.fl[o:o + 0x10000] = b'\xff' * 0x10000; self.last = None; self.mode = 'status'; self.busy = 3
            elif v == 0xFF: self.mode, self.last = 'read', None
            elif v == 0x20: self.last = 'e'
            elif v in (0x40, 0x10): self.last = 'w'
            elif v == 0x50: self.last = None
        def st(self): return self.ram[wp.STATUS - 0x400000]
        def put(self, d):                                                 # what the serial interrupt does: into the ROM's queue
            for b in d: i = (self.ram[0x17EE] + 1) & 255; self.ram[0x12EE + i] = b; self.ram[0x17EE] = i
        def tick(self):
            self.n += 1
            if self.n % 400 == 0: self.wl(bm.TICK_MS, (self.rl(bm.TICK_MS) + 1) & 0xFFFFFFFF)
            if self.n % 300 == 0:
                s = self.st()
                if not self.hist or self.hist[-1] != s: self.hist.append(s)
                nxt = self.ram[wp.STATUS - 0x400000 + 2] << 8 | self.ram[wp.STATUS - 0x400000 + 3]
                if s == wp.RECV and self.ram[0x17EE] == self.ram[0x17EF] and nxt + 1 != self.at: self.at = nxt + 1; self.put(fs[self.at])
    def go(cut=None):
        u = U(cut); u.on_step = lambda e: e.tick()
        def crc(e): a = e.er[2]; e.er[0] = zlib.crc32(bytes(e.fl[:wp.SIZE]) if a == wu.FLASH else bytes(e.ram[a - 0x400000:a - 0x400000 + wp.SIZE])); e.er[1] = 0xBADC0DE1
        def copy(e):
            a, n, d = e.er[0], e.er[5], e.er[6]
            for i in range(n): e.ram[d - 0x400000 + i] = e.fl[a - 0x100000 + i] if a < 0x400000 else e.ram[a - 0x400000 + i]
            e.er[6] = d + n; e.er[5] = 0
        u.stubs[L['crc32']] = crc; u.stubs[L['copy']] = copy
        for a, v in wu.INIT: u.wb(a, v)
        for a in (0x4017EE, 0x4017EF, 0x401F33, bm.DISK_STATE): u.wb(a, 0)                 # all else as the booted unit left it, with its disk mounted
        u.wb(0x401000, 0xA0); u.wb(bm.DRIVE_PRESENT, 1); u.wb(bm.DRIVE_ATAPI, 1); u.ww(bm.VOL_CLUSTERS, 0)            # no card in the drive, as read on the unit
        u.ww(bm.CUR_SCREEN, bm.SCREEN); u.wb(bm.PAGE, bm.P_HOME); u.put(fs[0])
        while u.rw(0x4017EE) >> 8 != u.rw(0x4017EE) & 255: u.steps = 0; u.call(L['midi'])
        step = u.step
        def st():
            if u.pc == 0x8DF6: raise Restart
            if u.pc == 0x946C: u.pc = u.pop32() & 0xFFFFFF; return                # a plain wait
            if u.pc < 0x100000 and boot[u.pc:u.pc + 4] == b'\x7B\xD4\x59\x8F':    # eepmov.w, not in h8emu
                while u.er[4] & 0xFFFF: u.wb(u.er[6], u.rb(u.er[5])); u.er[5] += 1; u.er[6] += 1; u.er[4] -= 1
                u.pc += 4; return
            if u.pc >= 0x100000 and u.mode != 'read' and u.pc < 0x200000: raise RuntimeError('code at %06X while the flash is busy' % u.pc)
            step()
        u.step = st; u.steps = 0
        try: u.call(wu.BASE, limit=30_000_000)
        except Restart: pass
        return u
    u = go(); check(bytes(u.fl[:wp.SIZE]) == new and u.hist[-1] == wp.WRITE, 'a whole unit with Roland\'s own code: question, YES, blocks, flash written, restart (states %s, %.0f M steps)' % (u.hist, u.n / 1e6))
    check(u.ide[8] == 0x14 and u.before == 0, 'the drive is back at its power-on registers before the first write to the flash')
    ok = lambda f: f[0] == 0x5A and f[4:12] == b'TS25ESYS' and f[:32] == f[wp.SIZE - 32:wp.SIZE]
    total = u.wrote; r = []
    for part in (.002, .3, .999):
        v = go(int(total * part)); f = bytes(v.fl[:wp.SIZE]); r.append((part, f == new, ok(f)))
    check(all(whole or not looks for _, whole, looks in r), 'power cut while the flash is written, at %s: the boot ROM sees that it is broken and does not start it' % ', '.join('%.1f %%' % (100 * p) for p, _, _ in r))


PARTS = dict(full=full, crc=crc, nobase=nobase, cases=cases, ops=random_ops, unit=unit)
def main(image):
    """all parts at once"""
    ps = [subprocess.Popen([sys.executable, '-I', os.path.abspath(__file__), image] + ['--part', p], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for p in PARTS]
    for p in ps: print(p.communicate()[0], end='')
    rc = any(p.returncode for p in ps); print('FAILED' if rc else 'ALL OK')
    if rc: sys.exit(1)


if __name__ == '__main__':
    a = sys.argv[1:]; part = a.pop(a.index('--part') + 1) if '--part' in a else None
    if '--part' in a: a.remove('--part')
    if not part: main(a[0]); sys.exit(0)
    old = open(a[0], 'rb').read()
    if len(a) > 1: new = open(a[1], 'rb').read()[:wp.SIZE]
    else:                                                                    # no other OS at hand: this one with some changes, moved code too
        w = bytearray(old[:wp.SIZE]); w[0x70000:0x74000] = w[0x70006:0x74006]; rn = random.Random(1)
        for i in range(40): w[0x30000 + i * 700:0x30000 + i * 700 + 60] = rn.randbytes(60)                 # some 15 blocks
        w[14:16] = w[wp.SIZE - 18:wp.SIZE - 16] = b'\x04\xE7'; new = bytes(w)
    if part == 'unit':                                                       # Roland's boot ROM and a RAM dump: only on a PC that has them
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'); p = [os.path.join(d, 'work', 'cmp_main', 'dump', 'BOOTROM.BIN'), os.path.join(d, '.wt', 'colour', 'work', 'colour', 'ram.pkl')]
        if not all(map(os.path.exists, p)): print('--   whole unit: skipped, no boot ROM dump here'); sys.exit(0)
        import pickle
        unit(old, new, open(p[0], 'rb').read(), pickle.load(open(p[1], 'rb'))); sys.exit(bool(bad))
    PARTS[part](old, new); sys.exit(bool(bad))
