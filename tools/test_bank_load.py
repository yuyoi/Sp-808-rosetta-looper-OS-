"""KEYS bank load (v2.13): Roland's "switch bank and wait" (0x137B5A) waits forever when the disk can't answer. Ours must not.

usage: python -I tools/test_bank_load.py work/build_v213/sp808_v10.bin out.png
Roland's request (0x137AFA) and state routine (0x137D9E) run for real; the disk work (0x120C30) is faked, 1 ms per call.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_timing                                 # points test_v09 at build_v10
import test_v09, ui_gfx
bm = test_v09.bm


def main(image_path, out):
    bad, shots = [], []
    def check(ok, what):
        print('%s %s' % ('ok  ' if ok else 'FAIL', what))
        if not ok: bad.append(what)
    def case(bank, volume=0x3C67, ready_at=None, exit_at=None, cur=0):
        """-> (r0, ms waited, bank, message)"""
        sim = test_v09.Sim(open(image_path, 'rb').read(), bm.build()[1]); e = sim.e; ms = [0]
        def service(e):
            ms[0] += 1; sim.t += 1; e.wl(bm.TICK_MS, bm.ticks(sim.t))
            if ready_at is not None and ms[0] >= ready_at: e.wb(bm.DISK_REQ, e.rb(bm.DISK_REQ) & ~2)
            if ms[0] > 20000: raise RuntimeError('still waiting after 20 s')
        def key(e): e.s16(0, bm.K_EXIT if exit_at is not None and ms[0] >= exit_at else 0)
        e.stubs[bm.DISK_SERVICE] = service; e.stubs[bm.GETKEY] = key
        for a_ in (0x13F120, 0x1376A4, 0x1372F4): e.stubs[a_] = lambda e: e.s16(0, 0)        # voices / LEDs
        e.wb(bm.PAGE, bm.P_KEYS); e.wb(bm.MSG, 0); e.wb(bm.CUR_BANK, cur); e.ww(bm.VOL_CLUSTERS, volume)
        e.wl(bm.BANK_STATE, bm.BANK_ST_IDLE); e.ww(bm.BANK_FLAGS, 0); e.wb(bm.DISK_REQ, 0)
        def ask_read(e): e.wb(bm.DISK_REQ, e.rb(bm.DISK_REQ) | 2); e.s16(0, 1)               # 0x1220FC: "read this bank"
        e.stubs[0x1220FC] = ask_read
        lo, e.code_lo = e.code_lo, 0x137000                 # (the sim skips stock calls below code_lo: let these two run)
        e.wl(bm.TICK_MS, bm.ticks(sim.t)); t0 = sim.t; r = sim.call('bank_load', bank) & 0xFFFF; e.code_lo = lo; waited = round(sim.t - t0)
        idle = e.rl(bm.BANK_STATE) == bm.BANK_ST_IDLE and not e.rb(bm.BANK_FLAGS + 1) & 0x80 and not e.rb(bm.DISK_REQ) & 2
        sim.call('draw'); shots.append(('bank %d: r0 %d, %d ms' % (bank, r, waited), sim.shot()))
        return r, waited, e.rb(bm.CUR_BANK), e.rb(bm.MSG), idle
    r = case(2, volume=0, cur=0xFF); print('   ', r)
    check(r == (0, 0, 0xFF, 4, True), 'no disk: back at once with NO DISK, nothing asked')
    r = case(2, ready_at=12); print('   ', r)
    check(r[0] == 1 and r[1] < 100 and r[2:] == (2, 0, True), 'a disk that answers in 12 ms: loaded, no message')
    r = case(2, ready_at=1500); print('   ', r)
    check(r[0] == 1 and r[1] < 1700 and r[2:] == (2, 0, True), 'a slow disk (1.5 s): loaded, LOADING BANK is gone again')
    r = case(2); print('   ', r)
    check(r[0] == 0 and abs(r[1] - bm.BANK_LIMIT_MS) < 20 and r[2:] == (0xFF, 5, True), 'a disk that never answers: out after 4 s, BANK NOT LOADED, request taken back')
    r = case(2, exit_at=700); print('   ', r)
    check(r[0] == 0 and r[1] < 1200 and r[2:] == (0xFF, 0, True), 'EXIT leaves the wait')
    print(ui_gfx.render(shots, out))
    print('%d checks failed' % len(bad) if bad else 'ALL OK')
    if bad: sys.exit(1)


if __name__ == '__main__':
    main(*sys.argv[1:3])
