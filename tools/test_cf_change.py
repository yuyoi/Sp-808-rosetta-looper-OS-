"""Change the Card? (cf_menu.py) with two card models: the boot ROM's and Roland's own code looks for the drive, reads and mounts. Only the song save, voices off (sound chip) and the keys are Python.
The card is swapped while the unit waits for YES.     usage: python -I tools/test_cf_change.py sp808_v1050_raw.bin sp808ex_v1001_raw.bin"""
import concurrent.futures as cf, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_menu, cf_patch, test_cf, test_cf_format as tf


class NoCard:
    """an empty adapter: the bus reads as 7Fh (or 0), nothing answers"""
    def __init__(self, v): self.v = v; self.log = []; self.irq = False; self.nien = False; self.buf = b''; self.status = v; self.err = v
    def read_reg(self, r): return self.v
    def write_reg(self, r, v): pass
    def devctl(self, v): pass
    def read_data(self): return self.v << 8 | self.v
    def write_data(self, v): pass


def one(a):
    path, name, first, second = a; raw = open(path, 'rb').read(); ver = cf_patch.version(raw); img = bytes(cf_patch.stock(raw)[0]); o = cf_menu.OS[ver]
    ex = ver == 1001; tf.CHECK, tf.STATE = o['mount'], o['disk']
    L = cf_menu.code(o, img[o['list'] - 0x100000 - 0:o['list'] - 0x100000 + 6 * (o['rows'] + 1)])[1]
    e = tf.boot(img, tf.Card(first)); r = tf.check(e); n1 = e.rb(cf_menu.PCNT); old = e.card; seen = []
    e.ww(cf_menu.PEND, 0x5204); e.ww(o['state'], 0x0180); e.wb(0x43B7C7 if ex else 0x43B3F3, 1)
    for x in (cf_menu.CLEAR, cf_menu.AT, cf_menu.STR, o['save'], o['off']): e.stubs[x] = lambda e: None
    def yes(e): seen.append(len(old.log)); e.card = tf.Card(second) if second is not None else NoCard(0x7F if 'nothing' in name else 0); e.set16(0, 1)
    e.stubs[o['yesno']] = yes; before = len(old.log)
    try: e.call(L['eject'], limit=120_000_000)
    except RuntimeError as x: return path, name, False, 'STOPPED %s' % x
    st = e.rb(o['disk']), e.rb(cf_menu.PNOW), e.rb(cf_menu.PCNT), e.rb(0x401001)
    want = (2, 1, second.listed(), 1) if second is not None and second.d else (1,) if second is not None else (0,)
    ok = r[0] == 2 and n1 == first.listed() and st[:len(want)] == want and len(old.log) == seen[0]
    writes = [c for c in getattr(e.card, 'log', []) if c[0] in (0x30, 0xC5)]
    return path, name, ok and not writes, 'first card %s, %d partitions; then disk %d, works on %d of %d, drive there %d; writes to the new card %d' % ((r[0], n1) + st + (len(writes),))


if __name__ == '__main__':
    with cf.ProcessPoolExecutor(8) as ex, tempfile.TemporaryDirectory() as d:
        p0 = os.path.join(d, 'formatter.bin'); open(p0, 'wb').write(bytes(cf_patch.stock(open(sys.argv[1], 'rb').read())[0]))      # 1.05 with the card code formats both cards
        a, b = [x[0] for x in ex.map(tf.fmt, [(p0, g) for g in (0.5, 4)])]
        jobs = [(p,) + c for p in sys.argv[1:3] for c in (('small -> big', a, b), ('big -> small', b, a), ('the same one again', a, a), ('a blank one', a, tf.Sparse(4_000_000)), ('nothing in (7F)', a, None), ('bus reads 0', a, None))]
        bad = 0
        for p, n, ok, t in ex.map(one, jobs): bad += not ok; print('OK  ' if ok else 'FAIL', os.path.basename(p), n + ':', t, flush=True)
    print('ALL OK' if not bad else '%d FAILED' % bad); sys.exit(bad != 0)
