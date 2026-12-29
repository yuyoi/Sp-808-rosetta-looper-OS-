"""Disk watch (v2.14, v2.16): no drive at power-on -> the home menu looks for it for a minute, without holding the main loop.

usage: python -I tools/test_disk_watch.py work/build_v214/sp808_v10.bin
The drive's registers are faked here; Roland's disk check and load screen are only counted (they ran for real in the
emulator with a card model, see NOTES v2.14).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_v10
bm = test_v10.bm


def main(image_path):
    img, labels, bad = open(image_path, 'rb').read(), bm.build()[1], []
    def check(ok, what):
        print('%s %s' % ('ok  ' if ok else 'FAIL', what))
        if not ok: bad.append(what)
    def case(regs, secs=70, needs_reset=False, wake=0, mounts=True, away=None, present=0, before=None, hears='bus'):
        """regs = what the drive shows from `wake` ms on -> dict(checks, loads, resets, first = ms of the first check)"""
        sim = test_v10.KeysSim(img, labels); e = sim.e; o = dict(checks=0, loads=0, resets=0, first=None); st = dict(need=needs_reset, t0=0)
        now = lambda: bm.tick_ms(e.rl(bm.TICK_MS)) - st['t0']; rb, ww = e.rb, e.ww
        def reg(a):
            if now() < wake: return 0x80
            assert a != 0x60000E, 'a read of 60000E takes the drive\'s interrupt away'
            return (before or {}).get(a, 0) if st['need'] else regs.get(a, 0)
        st['mode'] = 0x41F1                                          # the gate array's mode register: bit 3 of its high byte = ATAPI (v2.21)
        e.rb = lambda a: reg(a & 0xFFFFFF) if 0x600000 <= a & 0xFFFFFF < 0x600020 else st['mode'] >> (0 if a & 1 else 8) & 255 if a & 0xFFFFFE == 0x200010 else rb(a)
        def w(a, v):
            a &= 0xFFFFFF
            if a == 0x200010: st['mode'] = v; return
            if a == 0x60000C: st['dev'] = v; return
            if a == 0x60000E:                                        # a command: DEVICE RESET, only to drive 0 and never while busy
                assert v == 0x0800 and st.get('dev') == 0xA000 and not reg(0x60001C) & 0x80 and st['mode'] == 0x49F1; o['dev'] = o.get('dev', 0) + 1
                if hears == 'dev': st['need'] = False
                return
            if a != 0x60001C: return ww(a, v)
            if v & 0x0400:
                o['modes'] = o.get('modes', set()) | {st['mode']}; o['resets'] += 1
                if now() >= wake and hears == 'bus': st['need'] = False
        e.ww = w
        def chk(e):
            o['checks'] += 1; o['first'] = o['first'] or now(); e.wb(bm.DISK_STATE, 2 if mounts else 0)
        e.stubs[bm.DISK_CHECK] = chk; e.stubs[bm.DISK_GO] = lambda e: o.__setitem__('loads', o['loads'] + 1)
        e.stubs[bm.FORCE_SCREEN] = lambda e: None
        e.wb(bm.DRIVE_PRESENT, present); e.wb(bm.DISK_STATE, 0); e.wb(bm.PAGE, bm.P_HOME); e.wb(bm.MSG_INDEX, 0)
        t = 1000; e.wl(bm.TICK_MS, bm.ticks(t)); st['t0'] = t; sim.call('scr_msg', 0)          # "Please Insert Zip Disk" -> home
        for i in range(secs * 10):
            t += 100
            if away and away[1] <= i * 100 < away[2]:
                if away[0] == 'stock': continue
                e.wb(bm.PAGE, bm.P_MPC)
            else: e.wb(bm.PAGE, bm.P_HOME)
            sim.t = t; e.wl(bm.TICK_MS, bm.ticks(t)); sim.call('disk_watch')
        assert st['mode'] == 0x41F1; o['left'] = e.rb(bm.DWN); print('    ', o); return o
    ZIP = {0x60001C: 0, 0x600004: 1, 0x600006: 1, 0x600008: 0x14, 0x60000A: 0xEB}
    CARD = {0x60001C: 0x50, 0x600004: 1, 0x600006: 1}
    o = case(ZIP, wake=5000); check(o['checks'] == o['loads'] == 1 and 5000 <= o['first'] < 7200 and not o['left'], 'a Zip that comes up after 5 s is loaded once')
    o = case(CARD, wake=5000); check(o['checks'] == o['loads'] == 1 and o['first'] < 7200, 'a card too')
    o = case(ZIP, wake=17000, needs_reset=True); check(o['loads'] == 1 and o['first'] < 28000, 'a drive stuck busy for 17 s that needs a reset is found')
    STALE = {0x60001C: 0x50, 0x600004: 3, 0x600006: 1, 0x600008: 0xFE, 0x60000A: 0xFF}                  # read on the unit after an update
    o = case(ZIP, needs_reset=True, before=STALE, hears='dev'); check(o['loads'] == 1 and o['first'] < 5000, 'ready with old registers, hears only DEVICE RESET: found')
    o = case(ZIP, needs_reset=True, before=STALE); check(o['loads'] == 1 and o['first'] < 9000, 'the same, hears only a bus reset: found')
    o = case(ZIP, needs_reset=True, before=STALE, hears=''); check(o['checks'] == 0 and o['dev'] >= 3 and o['resets'] >= 3 and o['modes'] == {0x41F1, 0x49F1} and not o['left'], 'hears nothing: over after a minute')
    o = case(CARD, needs_reset=True, before={0x60001C: 0x51, 0x600004: 1, 0x600006: 1}); check(o['loads'] == 1 and o['first'] < 9000, 'a card that refuses DEVICE RESET (status 51): found after the bus reset')
    o = case(ZIP, mounts=False); check(o['loads'] == 0 and 1 < o['checks'] <= bm.DW_LOOKS and not o['left'], 'a drive that does not mount: tried again, not for ever')
    o = case({0x60001C: 0x7F, 0x600004: 0x7F, 0x600006: 0x7F, 0x600008: 0x7F, 0x60000A: 0x7F}); check(o['checks'] == 0 and o['resets'] < 9 and o.get('dev', 0) < 9 and not o['left'], 'no drive at all: no disk check, over after a minute')
    o = case({}); check(o['checks'] == 0 and not o['left'], 'a bus that reads 0: no disk check')
    o = case(ZIP, wake=20000, away=('page', 8000, 9000)); check(o['checks'] == 0, 'the user opened another page: the disk is not loaded over his pads')
    o = case(ZIP, wake=20000, away=('stock', 8000, 15000)); check(o['checks'] == 0, 'the same after a visit to a stock screen')
    o = case(ZIP, present=1); check(o['checks'] == 0 and o['resets'] == 0, 'a drive that was found (Zip without a disk) is left alone')
    print('%d checks failed' % len(bad) if bad else 'ALL OK')
    if bad: sys.exit(1)


if __name__ == '__main__':
    main(sys.argv[1])
