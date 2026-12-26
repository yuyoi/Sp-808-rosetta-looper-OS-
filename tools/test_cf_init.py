"""CF beta: the drive init fallback (cf_patch.py) against cards that Roland's boot ROM init drops, in the emulator.
Cases run in parallel. The two ROM timeout loops (0xFFFF0 rounds) are cut to 0xFF0 for the dead / absent drive only.
Runs the OS disk check twice (first = full detection, second = what every later check costs) with the old behaviour
(the init calls left on 0x400380) and the new one. `wait` = boot ROM delay units asked for
(750 loops each, well under 1 ms; ~13400 of them are the OS polling for the emulated sector bursts).
usage: python -I tools/test_cf_init.py disk.img raw_os.bin [raw_os.bin ...]     (1.05, EX 1.001 or an unpatched Rosetta image)"""
import collections, concurrent.futures as cf, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_patch, ide_model, test_cf

CHECK = {0x24: (0x10570C, 0x40F937), 0: (0x105420, 0x40FA8B)}          # disk check, state byte: 1.05 / Rosetta, EX


class Card(ide_model.CFCard):
    """a CF card with odd answers: power = sector count after E5, reject = commands it aborts, dead = no INTRQ ever,
    absent = nothing on the bus (reads 0x7F: D7 pulled down)"""
    def __init__(self, image, profile, power=0xFF, reject=(), dead=False, absent=False):
        self.power, self.rej, self.dead, self.absent = power, reject, dead, absent
        super().__init__(image, profile)
    def read_reg(self, r): return 0x7F if self.absent else super().read_reg(r)
    def command(self, c):
        if self.absent: return
        if c in self.rej: self.log.append((c, 0, 0)); self.abort()
        elif c in (0xE5, 0x98): self.log.append((c, 0, 0)); self.count = self.power; self.ok()
        else: super().command(c)
        if self.dead: self.irq = False


CASES = [('normal card', {}, 1), ('power 80 (idle)', dict(power=0x80), 1), ('power 00 (standby)', dict(power=0), 1),
         ('rejects E5', dict(reject=(0xE5,)), 1), ('rejects E1', dict(reject=(0xE1,)), 1),
         ('rejects 10 (recal)', dict(reject=(0x10,)), 1), ('rejects EF, 10, E1, E5', dict(reject=(0xEF, 0x10, 0xE1, 0xE5)), 1),
         ('rejects EC (no identify)', dict(reject=(0xEC,)), 0), ('dead (no interrupts)', dict(dead=True), 0),
         ('no drive', dict(absent=True), 0)]


def run(image, disk, kw, addr, state):
    e, _ = test_cf.make(image, disk[:0], 'generic-2gb', swap=True)
    e.card = card = Card(bytearray(disk), ide_model.PROFILES['generic-2gb'], **kw)
    if card.absent:
        rb = e.rb; e.rb = lambda a: 0x7F if (a & 0xFFFFFF) == 0x60001C else rb(a)
    if card.dead or card.absent:
        b = bytearray(e.boot)
        for o in (0x207A, 0x2100):
            assert b[o + 2:o + 6] == b'\x00\x0F\xFF\xF0'; b[o + 2:o + 6] = b'\x00\x00\x0F\xF0'
        e.boot = bytes(b)
    wait, who = [0], collections.Counter()
    def delay(e): wait[0] += e.g16(0); who[e.rl(e.er[7]) & 0xFFFFFF] += e.g16(0)
    e.stubs[0x946C] = delay
    out = []
    for _ in range(2):
        wait[0] = 0; del card.log[:]
        for r in range(2, 7): e.er[r] = 0xA5000000 | r
        try: e.call(addr, limit=8_000_000); r = 'ok'
        except RuntimeError as x: r = 'STOPPED %s' % x
        keep = all(e.er[r] == 0xA5000000 | r for r in range(3, 7))
        out.append((r, e.rb(state), e.rw(0x40101E), e.rb(0x401001), e.rl(0x40100A), wait[0], keep))
    if out[-1][0] == 'ok' and out[-1][3]:                                                       # present: read through Roland's driver
        buf = 0x4C0000
        e.er[7] = 0x43F000; e.push32(buf); e.er[0] = 1000; e.s8(9, 8)
        e.call(0x16E8, sp=e.er[7], limit=5_000_000); e.call(test_cf.IDLE, limit=5_000_000)
        out.append(bytes(e.ram[buf - 0x400000:buf - 0x400000 + 4096]) == disk[512000:516096])
    return out


def one(job):
    os_path, disk_path, i, tag = job
    raw, disk = open(os_path, 'rb').read(), open(disk_path, 'rb').read()
    image, found = cf_patch.patch(raw)
    if tag == 'old':
        image = bytearray(image)
        for s in found[cf_patch.INIT]: image[s - 0x100000 + 1:s - 0x100000 + 4] = cf_patch.INIT.to_bytes(3, 'big')
        image = bytes(image)
    name, kw, want = CASES[i]
    o = run(image, disk, kw, *CHECK[0 if cf_patch.version(raw) == 1001 else 0x24])
    txt = ' | '.join('%s state %d err %04X present %d wait %5d%s' % (r, st, er, pr, w, '' if k else ' REGS LOST')
                     for r, st, er, pr, cap, w, k in o[:2])
    good = all(x[0] == 'ok' and x[3] == want and (x[1] == 2) == bool(want) and x[6] for x in o[:2]) and (not want or o[2] is True)
    return good, '%-26s %s %s | read %s' % (name, tag, txt, o[2] if len(o) > 2 else '-')


def zip_case(os_path, disk_path):
    """a Zip (type 1): the stub must hand Roland's result through and send nothing itself, present or not"""
    image, _ = cf_patch.patch(open(os_path, 'rb').read()); ok = True
    for err, present in ((0, 1), (1, 1), (0xFFFF, 1), (1, 0)):
        for flag in (0x8080, cf_patch.MAGIC):
            e, card = test_cf.make(image, bytes(512 * 64), 'generic-2gb', swap=True)
            calls = []
            def rom(e):
                calls.append(1); e.wb(0x401014, 1); e.wb(0x401001, present); e.ww(0x40101E, err)
            e.stubs[0xF30] = rom
            e.wb(0x401014, 1); e.wb(0x401001, 1); e.ww(cf_patch.FLAG, flag)
            e.call(cf_patch.stub()[1]['z%X' % cf_patch.INIT])
            ok &= len(calls) == 1 and (e.rw(0x40101E), e.rb(0x401001), e.rb(0x401014)) == (err, present, 1) and not card.log
    return ok


def main(disk_path, *oses):
    bad = 0
    for p in oses:
        ok = zip_case(p, disk_path); bad += not ok
        print('Zip handed through on %s: %s' % (os.path.basename(p), 'OK' if ok else 'FAIL'))
    jobs = [(p, disk_path, i, tag) for p in oses for i in range(len(CASES)) for tag in ('old', 'new')]
    with cf.ProcessPoolExecutor(8) as ex:
        for job, (good, txt) in zip(jobs, ex.map(one, jobs)):
            if job[2] == 0 and job[3] == 'old': print('==', os.path.basename(job[0]))
            if job[3] == 'new': bad += not good
            print(txt, '' if job[3] == 'old' else 'OK' if good else 'FAIL')
    print('ALL OK' if not bad else '%d FAILED' % bad)
    return not bad


if __name__ == '__main__':
    sys.exit(0 if main(*sys.argv[1:]) else 1)
