"""v2.44: the loops keep their sound while a take is stored (a tester: "when recording ends the other loops do stutter").

usage: python -I tools/test_loop_save.py work/build_v244/sp808_v10.bin [engine:N | disk]
engine: the looper with Roland's voices, disk service and recorder (loop_engine.py), and Roland's own code for the free blocks and the FAT, which takes time here:
so many instructions per ms (the real number is not known; with four stereo voices the audio interrupt takes half of the time). The last case has the hooks taken out
and has to stutter. disk (needs the boot ROM dump): a card formatted by Roland's code; the FAT, the free blocks and the result must be the same,
byte for byte, with the voices' reads in between."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loop_engine as E
bm = E.bm
FAT1, FAT2, STORE_AT = 6000000, 6000128, 0x13CEF0


class S(E.M):
    def __init__(s, image, L, kb, seek, mono, ips):
        super().__init__(image, L, kb, seek, mono, 2.0, True); e = s.e; s.L, s.ips, s.inside, s.k, s.gaps, s.saves, s.last = L, ips, 0, 0, [], [], 0; s.fatw = 0
        e.native += [(0x137BC4, 0x137BF4), (0x10AEDA, 0x10AF42), (0x10A038, 0x10A0E4), (0x109C5E, 0x109E1A), (0x109E72, 0x109EF0), (0x109F7E, 0x10A038), (0x10A282, 0x10A342), (0x106142, 0x106340)]
        v = 0x40F426                                                        # the disk: FAT16, 128 sectors of it, twice
        for i in range(36): e.wb(v + i, 0)
        e.wb(v + 10, 1); e.wb(v + 11, 1); e.ww(v + 12, 0x80); e.wl(v + 2, 0x7FFF * 64 + 500); e.wl(v + 14, FAT1); e.wl(v + 18, FAT2)
        e.wb(0x40F936, 1); e.wb(0x40F938, 0); e.ww(0x40F93A, 0x7FFF); e.wl(0x40F93C, 0); e.wb(0x426BE1, 0)
        e.stubs[0x400220] = lambda e: s.wait(e.rl(e.er[7]) * 2 / s.ips); e.stubs[0x137B66] = e.stubs[0x10BA9A] = lambda e: None; e.stubs[0x4002C8] = lambda e: s.wait(e.g16(0))
        e.stubs[bm.PAD_REFRESH] = s.refresh; s.old, e.on_step = e.on_step, s.step
    def refresh(s, e):
        keep, a, u, t, g, r, f = list(e.er), e.g16(0), s.under, s.t, len(s.gaps), s.reads, s.fatw
        s.inside, s.last = 1, s.t; s.nest(bm.PAD_REFRESH, er0=a); s.gap(); s.inside = 0
        s.saves.append((round(t), round(s.t - t), max(s.gaps[g:]), s.under - u, s.reads - r, s.fatw - f, e.g16(0))); assert keep[2:7] == list(e.er)[2:7], 'registers'
    def write(s, e):
        s.fatw += e.g32(0) >= FAT1; super().write(e)
    def gap(s): s.gaps.append(s.t - s.last); s.last = s.t
    def step(s, e):
        if not s.inside: return s.old(e)
        s.k += 1; e.steps = 0
        if e.pc == bm.DISK_SERVICE: s.gap()
        if not s.k % 40: s.wait(40 / s.ips)
    def stock23(s, e):
        super().stock23(e)
        if s.took_pad(e): 
            n = e.rb(STORE_AT); e.s16(0, 1)                                     # Roland's store ends with "pads to the disk", r0 = 1: the FAT, too
            if n == 0x5E: s.nest_r0(s.L['sv_once'])
            s.refresh(e)
    def nest_r0(s, a): e = s.e; keep, pc = e.er[7], e.pc; e.er[7] -= 64; e.call(a, sp=e.er[7]); e.er[7], e.pc = keep, pc
    def took_pad(s, e): return s.ev23 == 2
    ev23 = None


def hook23(s):                                                                 # which event the store was called with
    real = s.stock23
    def f(e): s.ev23 = e.g16(0); real(e)
    s.e.stubs[bm.STOCK_SCR23] = f


# first loop ms, card KB per ms, seek ms, mono, instructions per ms, loops, hooks
ENGINE = [(2500, 1.5, 2, 0, 1000, 4, 1), (2100, .8, 12, 0, 1500, 3, 1), (3100, 1.5, 2, 0, 3000, 4, 1), (2500, 1.5, 2, 1, 1000, 3, 1), (2500, 1.5, 2, 0, 1500, 3, 0)]


def engine(image, check, k):
    first, kb, seek, mono, ips, loops, hooks = ENGINE[k]; L = bm.build()[1]
    if not hooks:
        image = bytearray(image)
        for a, old, _, _ in bm.SV_HOOKS: image[a - 0x100000:a - 0x100000 + len(old) // 2] = bytes.fromhex(old)
        image = bytes(image)
    s = S(image, L, kb, seek, bool(mono), ips); e = s.e; hook23(s); e.wb(bm.SONG_44K, 1); e.ww(bm.VARI_PM, 1000); rate = s.units_per_ms()
    e.wb(bm.PAGE, bm.P_LOOP); s.call('menu', 5); s.tap(); s.run(first); s.tap()
    def ready(n):
        for _ in range(4000):
            if e.rb(bm.NLAYER) == n and e.rb(bm.LSTATE) == bm.LS_PLAY and not (e.rb(bm.LPEND) or e.rb(bm.LJQ)): break
            s.run(5)
        s.run(300)
    ready(1); ms = e.rl(bm.LLEN) / rate
    for n in range(1, loops): s.run(ms * .3); s.tap(); s.run(ms); ready(n + 1)
    s.run(1.2 * ms); name = '%s, %d instructions per ms, card %.1f KB/ms' % ('mono' if mono else 'stereo', ips, kb)
    for t, d, g, u, r, f, res in s.saves: print('     store at %d: %d ms, longest wait of the voices %d ms, %d late, %d reads in between, %d FAT writes, result %d' % (t, d, g, u, r, f, res))
    if not hooks: check(s.under > 3, 'without the hooks the same case stutters: %d blocks late' % s.under); return
    check(e.rb(bm.NLAYER) == loops and s.under == 0, '%s: %d loops, %d blocks late' % (name, e.rb(bm.NLAYER), s.under)); check(max(x[2] for x in s.saves if x[0] > first + 3000) < 200, 'the voices never wait long')
    check([x[5] for x in s.saves] == [0, 2] * loops and all(x[6] == 1 for x in s.saves[1::2]), 'the FAT is written once per take (both copies) %s' % [x[5] for x in s.saves])
    n = sum(x[4] for x in s.saves); check(n >= loops and e.rb(bm.SVON) == 0, '%d blocks were read in between, and it is off again' % n); check(not s.lostb and not s.bad and not e.odd, 'nothing lost, no odd accesses %s' % s.bad[:2])


def disk(path, check):
    import cf_patch, tempfile, test_cf, test_cf_format as tf
    if not os.path.exists(os.path.join(test_cf.DUMP, 'BOOTROM.BIN')): print('     (no boot ROM dump: the disk part is left out)'); return
    image = open(path, 'rb').read(); res = []
    try: image = cf_patch.patch(image)[0]                                        # the card build (a plain one talks to a Zip)
    except Exception as x: print('     taken as it is: %s' % x)
    with tempfile.TemporaryDirectory() as tmp:
        f = os.path.join(tmp, 'os.bin'); open(f, 'wb').write(image); img, how = tf.fmt((f, 1.2)); print('     %s' % how)
    for on in (0, 1):
        c = tf.Sparse(img.n); c.d = dict(img.d); e = tf.boot(image, tf.Card(c)); st = tf.check(e)
        e.on_step = lambda e: e.pc == 0x10617A and e.s16(5, 0x7FFF)                     # the file code's wait: its pauses take no time here, so it would give up on 128 sectors
        for v in range(0x43CA00, 0x43CA40): e.wb(v, 0)
        def go(a, r0, er1=0): e.er[0], e.er[1] = r0, er1; e.call(a, limit=10 ** 9); x = e.g16(0), list(e.er)[2:7]; e.call(test_cf.IDLE, limit=10 ** 9); return x
        ld = go(0x109998, 0, 0x411B7E)[0]; e.wb(0x40F431, 1); ld = ld, go(0x109F7E, 0)[0], e.rw(0x411B6E)     # Roland loads and unpacks the FAT and counts what is free
        head = e.rw(0x411B6A); chain = [head + k for k in range(300)]                 # a wave of 300 blocks, taken from the head of the free ones
        e.ww(0x411B6A, e.rw(0x411B7E + 2 * chain[-1])); e.ww(0x411B6E, e.rw(0x411B6E) - 300); e.ww(0x411B7E + 2 * chain[-1], 0xFFFF)
        n = [0, 0]; real = e.rb(bm.CH_PLAY)
        def service(e):
            n[0] += 1; e.s32(0, 0xDEADBEEF); e.s32(1, 0x12345678)
            if n[0] % 3 == 0 or e.rb(bm.DISK_CMD): return
            n[1] += 1; keep, pc, er = e.er[7], e.pc, list(e.er); e.er[7] -= 64; e.push32(0x440000 + 0x8000 * (n[1] & 15)); e.er[0] = 100 + 64 * n[1]; e.s8(9, 64); e.call(0x4003A8, sp=e.er[7], limit=10 ** 9); e.er[:] = er; e.er[7], e.pc = keep, pc
            e.ww(0x40101E, 0)
        e.stubs[bm.DISK_SERVICE] = service
        if on: e.wb(bm.SVON, bm.SV_YES); e.wb(bm.CH_PLAY, 7); e.wb(bm.REC_ON, 0)
        e.wb(0xFFF0DF, 0)                                                      # (the model has no audio interrupt that would start the transfers)
        e.ww(0x40101E, 0); e.er[2:7] = [0x22222222, 0x33333333, 0x44444444, 0x55555555, 0x66666666]
        ok = go(0x10AEDA, 0)
        res.append((ok, dict(c.d), bytes(e.rb(a) for a in range(0x411B6A, 0x421B7E)), e.rw(0x40101E))); print('     %s: opened %s, FAT loaded, blocks free %s, result %s, %d looks at the voices, %d reads' % ('voices' if on else 'quiet', st, ld, ok[0], *n)); check(not e.odd, 'no odd accesses'); cnt = n
    a, b = res; check(a[0][0] == 1 and a[1] != img.d, 'the FAT was written'); check(a == b, 'the same card, free blocks, registers and result with %d reads in between' % cnt[1]); check(cnt[1] > 40, 'reads in between')


def main(path, what='all'):
    if what.endswith('.png'): what = 'all'
    bad = []
    def check(ok, w):
        print('%s %s' % ('ok  ' if ok else 'FAIL', w), flush=True)
        if not ok: bad.append(w)
    if what == 'all':
        import subprocess; from concurrent.futures import ThreadPoolExecutor
        def part(k): return k, subprocess.run([sys.executable, '-I', os.path.abspath(__file__), path, k], capture_output=True, text=True)
        with ThreadPoolExecutor(3) as pool:
            for k, r in pool.map(part, ['engine:%d' % k for k in range(len(ENGINE))] + ['disk']):
                print('--', k); print(r.stdout.rstrip())
                if r.returncode: print(r.stderr[-900:]); bad.append(k)
    elif what == 'disk': disk(path, check)
    else: engine(open(path, 'rb').read(), check, int(what[7:]))
    print('FAILED: %s' % bad if bad else 'all ok'); return bool(bad)


if __name__ == '__main__': sys.exit(main(*sys.argv[1:]))
