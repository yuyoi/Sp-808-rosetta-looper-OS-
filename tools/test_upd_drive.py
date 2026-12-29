"""The disk after an update (v2.21). Roland's boot ROM drive code, his disk check and our code run for real, against the ZuluIDE model of ide_model.py.
The theory it tests: with bit 3 of the gate array's mode register (0x200010) clear, what is written to the drive arrives as 0. The ROM clears that bit at
every start and sets it only once it has SEEN an ATAPI drive. `mute=False` = the theory is wrong, writes always arrive.
usage: python -I tools/test_upd_drive.py work/build_v221/sp808_v10.bin [zip_disk.img]"""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_v10 as bm, ide_model, test_swap
SIG, LEFT = (1, 1, 0x14, 0xEB), (3, 1, 0xFE, 0xFF)


class Drive(ide_model.ZuluZip):
    e, mute, dead = None, True, ()
    def v(self, v): return v if not self.mute or self.e.latch[0x10] & 8 else 0
    def write_reg(self, r, v):
        if not (r == 7 and v in self.dead): super().write_reg(r, self.v(v))
    def devctl(self, v):
        if 'bus' not in self.dead: super().devctl(self.v(v))
    def command(self, c):
        super().command(c)
        if c == 0: self.st = 0x41                                      # as read on the unit
    def regs(self): return self.count, self.sector, self.cyl_lo, self.cyl_hi


PARTS = ('first', 'yes 0', 'yes 1', 'yes 2', 'yes 3', 'no 0', 'no 1', 'no 2', 'no 3', 'rest')          # all at once, a process each


def case(image, img, part):
    L, bad = bm.build()[1], []
    def ok(c, t):
        print('ok  ' if c else 'FAIL', t)
        if not c: bad.append(t)
    def rig(mute=True, dead=()):
        r = test_swap.Rig(image, lambda ms: Drive(img, ms), L); r.d.e, r.d.mute, r.d.dead = r.e, mute, dead; r.e.latch[0x10:0x12] = b'\x41\xF1'; return r
    def restart(r):
        """what the ROM's start does to the drive's side: the mode register, the drive's variables, detection"""
        e = r.e; e.latch[0x10:0x12] = b'\x41\xF1'
        for a in (0x401000, 0x401001, 0x401014, 0x40101E, 0x40101F, bm.DISK_STATE): e.wb(a, 0)
        r.call(0xF30); return e.rb(0x401001), e.rb(0x401014), e.rw(0x40101E)
    def watch(r, secs=70):
        """the home menu after a start without a disk"""
        e = r.e; e.wb(bm.PAGE, bm.P_HOME); e.wb(bm.MSG_INDEX, 0); r.call('scr_msg', 0); del r.calls[:]; t0 = r.ms()
        while r.ms() - t0 < secs * 1000:
            r.t += 100; r.call('disk_watch')
            if 'go 2' in r.calls: return (r.ms() - t0) / 1000
    st = lambda r: bytes(r.e.latch[0x10:0x12]).hex()
    if part == 'first':
        for mute in (True, False):
            w = 'writes need bit 3' if mute else 'writes always arrive'
            r = rig(mute); s = r.mount(); ok(s == 2 and r.e.latch[0x10] & 8, '%s: cold start, the disk opens, ATAPI mode on' % w)
            ok(r.d.regs() == LEFT, '   the registers the last command leaves: %s' % (r.d.regs(),))
            if not mute: continue                                      # v2.20 and before: nothing is done to the drive before the restart
            got = restart(r); ok(got == (0, 0, 1) and r.d.regs() == LEFT and r.d.status == 0x50, '   the fault as on the unit: present %d type %d error %d, status 50, 03 01 FE FF' % got)
            r.e.ww(0x60000C, 0xA000); r.e.ww(0x60000E, 0x0800); ok(r.d.status == 0x41 and r.d.regs() == LEFT, '   and 08h gives status 41, nothing else')
            for i in range(64): r.e.wb(bm.DWLOG + i, 0)
            t = watch(r); ok(t and t < 10, '   v2.21 after an update from an older version: found %s s after the home menu' % (t and round(t, 1))); ok(r.e.rb(0x401014) == 1, '   as ATAPI')
            log = [bytes(r.e.rb(bm.DWLOG + 8 * k + i) for i in range(8)).hex() for k in range(bm.DWLOG_N)]
            ok(log[0] == '1d41000301feff41' and log[1].startswith('1c00') and log[1].endswith('0114eb41') and log[2] == '0' * 16, '   the log of the looks: %s' % log[:3])
            ok(r.mount() == 2, '   and it reads')
    elif part != 'rest':
        mute, dead = part.startswith('yes'), ((), (8,), ('bus',), (8, 'bus'))[int(part[-1])]; w = '%s, drive deaf to %s:' % ('writes need bit 3' if mute else 'writes always arrive', dead or 'nothing')
        r = rig(mute, dead); r.mount(); n = len(r.d.log); r.call('drive_sig'); ms = r.took
        if len(dead) == 2: ok(ms < 8000, '%s goes on after %.0f ms (emulator)' % (w, ms))
        else:
            ok(r.d.regs() == SIG and not r.d.status & 0x80, '%s signature there before the restart, after %.1f ms' % (w, ms))
            got = restart(r); ok(got[:2] == (1, 1), '   after it the ROM finds the drive: present %d type %d error %d' % got); ok(r.mount() == 2, '   and the disk opens')
        ej = [x for x in r.d.log[n:] if x[1] == '1B' and x[2] & 2]; ok(not ej and not r.d.writes and not r.e.odd, '   no eject, nothing written, no odd accesses')
    if part != 'rest': return bool(bad)
    r = rig(); r.mount(); r.e.wb(0x401014, 0); n = len(r.d.log); r.call('drive_sig'); ok(len(r.d.log) == n and r.d.regs() == LEFT, 'a plain card: left alone')
    r = rig(); r.mount(); r.e.wb(0x401001, 0); r.call('drive_sig'); ok(r.d.regs() == LEFT, 'no drive: left alone')
    r = rig(); r.mount(); restart(r); m = st(r); r.e.wb(0x401001, 0); seen = set()
    r.e.stubs[bm.DISK_CHECK] = lambda e: None; r.e.stubs[bm.DISK_GO] = lambda e: None; e = r.e; e.wb(bm.PAGE, bm.P_HOME); e.wb(bm.MSG_INDEX, 0); r.call('scr_msg', 0)
    for i in range(200): r.t += 100; r.call('disk_watch'); seen.add(st(r))
    ok(seen == {m}, 'the mode register is as before after every look: %s' % seen)
    return bool(bad)


IMG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'work', 'v198.img')
def main(image, img=''):
    img = img if img.endswith('.img') else IMG
    if not os.path.exists(img): print('skipped: needs a ZIP100 image with an SP-808 disk'); return
    ps = [subprocess.Popen([sys.executable, '-I', os.path.abspath(__file__), image, img, '--part', x], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for x in PARTS]
    for x in ps: print(x.communicate()[0], end='')
    rc = any(x.returncode for x in ps); print('FAILED' if rc else 'ALL OK')
    if rc: sys.exit(1)


if __name__ == '__main__':
    if '--part' in sys.argv: sys.exit(case(open(sys.argv[1], 'rb').read(), open(sys.argv[2], 'rb').read(), sys.argv[4]))
    main(*sys.argv[1:3])
