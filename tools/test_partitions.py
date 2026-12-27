"""v2.11 LAB > PARTITIONS in the H8S emulator: the page, when SWITCH is refused, and what the stock eject popup's last step does.
usage: python -I tools/test_partitions.py work/v211/ros.bin        (the image WITH the CF patch)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_patch, test_v10
bm = test_v10.bm


def main(path):
    img = open(path, 'rb').read(); sim = test_v10.KeysSim(img, bm.build()[1]); e, bad = sim.e, 0
    assert (bm.CF_PSEL, bm.CF_PNOW, bm.CF_STUB2) == (cf_patch.PSEL, cf_patch.PNOW, cf_patch.STUB2) and cf_patch.PCNT == cf_patch.PNOW + 1
    calls = []
    def log(name, f=None):
        def g(e): calls.append((name, e.g16(0))); f and f(e)
        return g
    e.stubs[bm.FORCE_SCREEN] = log('screen')
    def state(now=1, cnt=4, want=2, typ=0, disk=2):
        e.wb(bm.CF_PNOW, now); e.wb(bm.CF_PNOW + 1, cnt); e.wb(bm.CDWANT, want); e.wb(0x401014, typ); e.wb(0x40F937, disk); e.ww(bm.CDSW, 0)
    e.wb(bm.PAGE, bm.P_HOME); sim.call('menu', 0); sim.run(5); state()
    e.wb(bm.CUR, [t for t, _ in bm.TILES].index('lab')); sim.key(bm.K_ENTER); sim.run(10)
    e.wb(bm.LTAB, [d for d, _ in bm.LAB_TABS].index('PARTITIONS')); e.wb(bm.LCURX, 2); e.wb(bm.KDMENU, 0); sim.call('draw'); sim.run(10)
    for r in sim.shot().px: print('  ' + ''.join('#' if v else '.' for v in r))
    sim.key(bm.K_RIGHT); sim.run(3); ok = e.rb(bm.CDWANT) == 3 and not calls; bad += not ok; print('OK  ' if ok else 'FAIL', 'GO TO: dial right -> 3, nothing opened yet')
    e.wb(bm.LCURX, 3); e.wb(bm.SONGCONF, 0); sim.key(bm.K_RIGHT); sim.run(3)
    ok = calls == [('screen', 2)] and e.rw(bm.CDSW) == 0x5302 and e.rb(bm.CDGO) == 0 and e.rb(bm.SONGCONF) == 1 and e.rb(bm.CDOLD) == 0; bad += not ok
    print('OK  ' if ok else 'FAIL', 'SWITCH -> the stock eject screen', calls, '%04X' % e.rw(bm.CDSW))
    for name, kw in (('open already', dict(want=1)), ('the card has only 2', dict(want=3, cnt=2)), ('a Zip', dict(typ=1)), ('no disk', dict(disk=0)), ('not formatted', dict(disk=1))):
        del calls[:]; state(**kw); e.wb(bm.CDGO, 1); sim.call('cd_go'); ok = not calls and e.rw(bm.CDSW) == 0 and e.rb(bm.CDGO) == 0
        bad += not ok; print('OK  ' if ok else 'FAIL', 'refused:', name)
    # the popup's last step
    for a, n in ((0x14845A, 'save'), (0x106142, 'wait'), (0x12F476, '12F476'), (bm.CD_SAVE_EJECT, 'save+eject')): e.stubs[a] = log(n)
    sel = []; e.stubs[0x14845A] = log('save', lambda e: sel.append(e.rw(bm.CF_PSEL))); e.stubs[0x13405E] = log('forget list', lambda e: e.wb(0x427426, 0xFF)); e.stubs[0x10570C] = log('mount', lambda e: (sel.append(e.rw(bm.CF_PSEL)), e.wb(0x40F937, 1)))
    for sw, flag, want in ((0x5302, 1, ['save', 'wait', '12F476', 'forget list', 'mount']), (0x5301, 0, ['save', 'wait', '12F476', 'forget list', 'mount']), (0, 1, ['save+eject']), (0, 0, ['save+eject'])):
        del calls[:], sel[:]; state(); e.ww(bm.CDSW, sw); e.ww(bm.CD_FLAG, flag); e.ww(bm.CF_PSEL, 0); e.ww(0x42790C, 0xFFFF); e.wb(0x427426, 0); sim.call('cd_eject')
        ok = [c[0] for c in calls] == want and calls[0][1] == flag and e.rw(bm.CDSW) == 0
        if sw: ok &= sel == [0, 0xB100 | sw & 3] and e.rw(0x42790C) == 0xFE7F and e.rb(0x427426) == 0xFF        # the song list is read again
        else: ok &= e.rw(bm.CF_PSEL) == 0 and e.rb(0x427426) == 0
        bad += not ok; print('OK  ' if ok else 'FAIL', 'popup, switch %04X, save song %d ->' % (sw, flag), calls, ['%04X' % x for x in sel])
    # after the mount: files are made only on a partition without a song, and only if its whole directory could be read
    root = {}; err = [0]
    def read(e):
        n = e.er[0]; calls.append(('read', n)); d = root.get(n, bytes(512)); q = e.rl(e.er[7]) & 0xFFFFFF
        for i in range(512): e.wb(q + i, d[i])
        e.wb(0x401000, 0); e.ww(0x40101E, 0x10 if n == err[0] else 0)
    ent = lambda n, a=0x20: n.ljust(11).encode() + bytes([a]) + bytes(20)
    lab = ent('SP-808TS25E', 8); e.stubs[0x4003A8] = read; e.stubs[0x106142] = lambda e: None; e.stubs[0x14845A] = e.stubs[0x12F476] = lambda e: None
    e.stubs[0x10570C] = lambda e: e.wb(0x40F937, 2); e.stubs[0x1482EA] = lambda e: (calls.append(('make', e.er[4] & 0xFF, e.g16(5))), e.er.__setitem__(7, e.er[7] + 8)) and None
    for i in range(4): e.wb(0x40F426 + 22 + i, (1000 >> 8 * (3 - i)) & 255); e.wb(0x40F426 + 28 + i, (1032 >> 8 * (3 - i)) & 255)
    for name, dirs, bad_sector, make in (('empty', {1000: lab}, 0, 1), ('empty, Windows was here', {1000: lab + ent('SYSTEM~1', 0x16)}, 0, 1), ('a song list', {1000: lab + ent('SONGLISTVS2')}, 0, 0),
                                         ('a song far down', {1000: lab, 1031: bytes(480) + ent('SONG0003VS2', 0x10)}, 0, 0), ('one sector unreadable', {1000: lab}, 1007, 0)):
        root.clear(); root.update({k: v.ljust(512, b'\0') for k, v in dirs.items()}); err[0] = bad_sector; del calls[:]; state(); e.ww(bm.CDSW, 0x5301); sp = e.er[7]; sim.call('cd_eject')
        mk = [c for c in calls if c[0] == 'make']; ok = len(mk) == make and (not mk or mk[0] == ('make', 0, 0)); bad += not ok
        print('OK  ' if ok else 'FAIL', 'after the switch:', name, '->', 'files made' if mk else 'nothing written', '| sectors looked at', sum(c[0] == 'read' for c in calls))
    for old in (0, 1):
        for how in ('cd_eject', 'menu'):
            state(); e.wb(bm.SONGCONF, old); e.wb(bm.CDOLD, 0xFF); e.wb(bm.CDGO, 1); sim.call('cd_go'); asks = e.rb(bm.SONGCONF); sim.call(how, 0); sim.call(how, 0)
            ok = asks == 1 and e.rb(bm.SONGCONF) == old and e.rb(bm.CDOLD) == 0xFF; bad += not ok
            print('OK  ' if ok else 'FAIL', 'SongSave Confirm %d: asks, and is %d again after' % (old, old), 'the switch' if how == 'cd_eject' else 'a cancel')
    e.ww(bm.CDSW, 0x5301); sim.call('menu', 0); ok = e.rw(bm.CDSW) == 0; bad += not ok; print('OK  ' if ok else 'FAIL', 'cancelled (back on our home): a later eject ejects')
    print('odd word/long accesses:', ['pc %06X @%06X' % x for x in sorted(e.odd)] or 'none'); print('ALL OK' if not bad and not e.odd else 'FAILED')


if __name__ == '__main__': main(*sys.argv[1:])
