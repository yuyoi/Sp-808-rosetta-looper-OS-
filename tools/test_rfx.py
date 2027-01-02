"""Effect files (.RFX) through the firmware in the H8S emulator: a made-up disk, ENGINE moved past VOICE, the DSP words against fxfile.model, the sound
against rfx.preview, KEYS / OFF / a pulled file / playing / no such file, and broken files: the OS has to say the same as rfx.check.
usage: python -I tools/test_rfx.py work/build_v10/sp808_v10.bin [menu | sound | broken:N]   (default: all, side by side)"""
import math, os, random, struct, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_v10, rfx, fxfile, esp
bm = test_v10.bm; FX = bm.FXF; F = 0x800000
ROOT, DATA = 300, 332
TEXT = {'WARM': "name = 'Warm'\ny = tanh(x * 1.5 + 0.1)\nlow = prev(low) + 0.25 * (y - prev(low))\nout = 0.3 * x + 0.7 * low",
        'TANH15': "name = 'Tanh 1.5'\nout = tanh(x * 1.5)", 'HALF': "name = 'Half_x'.replace('_', '-')\nout = x * 0.5",
        'LONG': "name = 'A rather long name here'\n" + ''.join('y%d = tanh(%s * 1.5)\n' % (i, 'y%d' % (i - 1) if i else 'x') for i in range(5)) + 'out = y4'}
TEXT['HALF'] = "name = 'Half-x'\nout = x * 0.5"
def make(n): return rfx.pack(*rfx.compile_fx(TEXT[n]))
FAILS = []
def ok(c, what):
    print('%s %s' % ('ok  ' if c else 'FAIL', what), flush=True)
    if not c: FAILS.append(what)


class Disk:
    def __init__(self, files): self.reads = 0; self.bad = False; self.set(files)
    def set(self, files):
        """files = [(8.3 name, attribute, bytes)]"""
        self.sec = {}; d = b''; cl = 5
        for name, at, b in files:
            n, x = (name.split('.') + [''])[:2]; d += (n.ljust(8) + x.ljust(3)).encode('latin1') + bytes([at]) + bytes(14) + struct.pack('<HI', cl, len(b))
            for i in range(0, len(b), 512): self.sec[DATA + (cl - 2) * 64 + i // 512] = b[i:i + 512].ljust(512, b'\xAA')
            cl += 7
        d = d.ljust(32 * 512, b'\0')
        for i in range(32): self.sec[ROOT + i] = d[512 * i:512 * i + 512]
    def read(self, e):
        lba, n, dst = e.g32(0), e.g8(9), e.rl(e.er[7]); self.reads += 1
        assert 0 < n <= 64 and 0x5E0000 <= dst and dst + 512 * n <= 0x5F0000, (lba, n, hex(dst))
        for i in range(n):
            b = self.sec.get(lba + i, b'\xE5' * 512)
            for k in range(0, 512, 4): e.wl(dst + 512 * i + k, int.from_bytes(b[k:k + 4], 'big'))
        e.ww(0x40101E, int(self.bad))


def start(image, files):
    sim = test_v10.KeysSim(open(image, 'rb').read(), bm.build()[1]); e = sim.e; d = Disk(files); sim.loads = []
    e.stubs[bm.FX_LOC_APPLY] = lambda e: None; e.stubs[bm.FX_LOAD_PATCH] = lambda e: sim.loads.append(e.g32(0))
    lab = bm.build()[1]['own_load']; load = e.stubs[lab]
    def own_load(e):                                        # the chip runs on while the OS waits after a load: 7 of its 10 ms
        load(e)
        for _ in range(300): sim.core.run_sample(); sim.eram.tick_sample()
    e.stubs[lab] = own_load
    e.stubs[bm.VEC_READ] = d.read; e.stubs[0x106142] = lambda e: None
    e.wb(0x426D98, 2); e.wb(bm.MIXER_LOC_IDX, 14); e.wb(bm.MIXER_LOC_FLAGS, 0); e.ww(bm.FX_PATCH_BUF, 7); e.wb(bm.DISK_STATE, 2); e.wb(bm.DISK_CMD, 0)
    e.wl(fxfile.DATA + 22, ROOT); e.wl(fxfile.DATA + 28, DATA); e.wb(bm.CH_PLAY, 0)
    for v, x in ((bm.KSTEP, 1), (bm.KTHRU, 1), (bm.KMXS, 16), (bm.KSUS, 16), (bm.MSLOT, 12), (bm.MLVL, 64), (bm.MLVL + 1, 64), (bm.MLVL + 2, 64)): e.wb(v, x)
    for i in range(6): e.wb(bm.MCLAST + i, 0xFF)
    for v, x in bm.INIT_MFX: e.wb(v, x)
    e.wb(bm.PAGE, bm.P_HOME); sim.call('menu', 0); sim.run(5)
    for _ in range([t for t, _ in bm.TILES].index('mfx')): sim.key(bm.K_RIGHT)
    sim.key(bm.K_ENTER); sim.run(10)
    return sim, e, d


def name(e): return bytes(e.rb(FX['name'] + i) for i in range(13)).split(b'\0')[0].decode().rstrip()
def words(sim, b, level=64):
    """what is wrong in the DSP after loading b (None = a refused one)"""
    want, lev = fxfile.model(rfx.check(b) if b else []); bad = []
    for w in range(0x3C, 0x2F1):
        x = want.get(w, 0)
        if w in lev: x = x & ~0xFF | level
        if sim.prog[w] & 0xFFFFFFF != x: bad.append('%03X %07X %07X' % (w, sim.prog[w], x))
    return bad


def play(sim, sig, skip=300):
    c = sim.core; out = []
    for l, r in [(0, 0)] * skip + sig:
        c.wg(0x71, l); c.wg(0x75, r); c.run_sample(); sim.eram.tick_sample(); out.append((c.rg(0x73), c.rg(0x77)))
    return out[skip:]


def examples():
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rfx'); ts = sorted(f for f in os.listdir(d) if f.endswith('.fx')); old = []; rnd = random.Random(2)
    sig = [(int(F * .9 * math.sin(i * .05)), int(F * rnd.uniform(-.9, .9))) for i in range(600)]; worst = 0
    for f in ts:
        t = open(os.path.join(d, f)).read(); b = rfx.pack(*rfx.compile_fx(t)); o = rfx.dsp_run(rfx.check(b), sig); run = rfx.preview(t)
        if open(os.path.join(d, f[:-3].upper() + '.RFX'), 'rb').read() != b: old.append(f)
        worst = max(worst, max(abs(x[c] / F - y) for c in (0, 1) for x, y in zip(o, run([s[c] / F for s in sig]))))
    ok(ts and not old, '%d examples in rfx/ are what their text makes %s' % (len(ts), old)); ok(worst < .01, 'and sound as the preview: off by %.4f at most' % worst)


def menu(image):
    examples()
    try: rfx.compile_fx("name = 'a'\nout = 16 * clip(x * 2) + 16 * clip(x * 3) + 16 * clip(x * 4) + 16 * clip(x * 5)"); ok(False, 'a line past 64 x full scale is refused')
    except rfx.Bad as x: ok('full scale' in str(x), 'a line past 64 x full scale is refused')
    W, T, H, L = (make(n) for n in ('WARM', 'TANH15', 'HALF', 'LONG'))
    junk = [('SP-808.', 8, b''), ('SONG0000.DAT', 0x20, b'x' * 900), ('\xe5LD.RFX', 0x20, T), ('FOLDER.RFX', 0x10, b''), ('LFN.RFX', 0x0F, T)]
    sim, e, d = start(image, junk); R, Lf = (lambda: (sim.key(bm.K_RIGHT), sim.run(30))), (lambda: (sim.key(bm.K_LEFT), sim.run(30)))
    R(); R(); ok(e.rb(bm.MON) == 2 and e.rb(bm.VLOADED) == 1, 'OFF, MFX, VOICE as before')
    n, v = len(sim.dsp_log), list(sim.prog); R(); R()
    ok(e.rb(bm.MON) == 2 and len(sim.dsp_log) == n and sim.prog == v and not e.rb(bm.MSG), 'no such file: the row ends at VOICE, the DSP is left alone, nothing is said')
    d.set(junk + [('WARM.RFX', 0x20, W), ('BAD.RFX', 0x20, T[:100] + b'\x11' + T[101:]), ('LONG.RFX', 0x21, L)])
    R(); ok(e.rb(bm.MON) == 3 and name(e) == 'WARM' and e.rb(FX['count']) == 3, 'the first file: %s, %d on the disk' % (name(e), e.rb(FX['count'])))
    ok(not words(sim, W) and e.rb(bm.FX_CUR) == 0xFF and e.rb(bm.KGATE) & 2 and not e.rb(bm.VLOADED), 'its words are in the DSP, VOICE is out, Roland writes nothing')
    ok([r[1:] for r in sim.routing if r[1:3] in ((7, 1), (7, 2))][-2:] == [(7, 1, 0), (7, 2, 0)], 'slots 2 and 3 are out of the way')
    R(); ok(e.rb(bm.MON) == 4 and name(e) == 'DAMAGED' and not words(sim, None), 'a damaged one: says %s, the sound goes straight through' % name(e))
    R(); ok(e.rb(bm.MON) == 5 and name(e) == 'A RATHER LON' and not words(sim, L), 'a long one (%d words, over the gap at F1): %s' % (struct.unpack('>H', L[6:8])[0], name(e)))
    n = len(sim.dsp_log); R(); ok(e.rb(bm.MON) == 5 and len(sim.dsp_log) == n, 'past the last: stays')
    sim.key(bm.K_DOWN); sim.key(bm.K_DOWN); sim.key(bm.K_LEFT); sim.run(10); ok(e.rb(bm.MLVL) == 63 and not words(sim, L, 63), 'SLOT 1 LEVEL is its level')
    sim.key(bm.K_RIGHT); sim.run(10); sim.key(bm.K_UP); sim.key(bm.K_UP)
    e.wb(bm.CH_PLAY, 2); n = len(sim.dsp_log); Lf(); ok(e.rb(bm.MON) == 5 and e.rb(bm.MSG) == 10 and len(sim.dsp_log) == n, 'a pad plays: STOP PLAYING FIRST'); e.wb(bm.CH_PLAY, 0); e.wb(bm.MSG, 0)
    d.bad = True; Lf(); ok(e.rb(bm.MON) == 2 and e.rb(bm.VLOADED) == 1 and not e.rb(FX['on']), 'the disk can not be read: VOICE'); d.bad = False
    R(); ok(e.rb(bm.MON) == 3 and not words(sim, W), 'and again'); d.set(junk); R(); ok(e.rb(bm.MON) == 2 and e.rb(bm.VLOADED) == 1, 'another disk without files: VOICE')
    d.set([('HALF.RFX', 0x20, H)]); R(); n = len(sim.loads); Lf(); ok(e.rb(bm.MON) == 2 and not e.rb(FX['on']), 'back to VOICE'); Lf(); ok(e.rb(bm.MLOADED) == 1, 'to MFX')
    Lf(); ok(e.rb(bm.MON) == 0 and not e.rb(bm.KGATE) & 2 and len(sim.loads) == n + 1, "OFF: Roland's effect is loaded again")
    R(); R(); R(); ok(e.rb(bm.MON) == 3 and not words(sim, H) and name(e) == 'HALF-X', 'HALF is in'); n = len(sim.loads)
    sim.call('keys_load'); sim.run(30); ok(e.rb(bm.MON) == 0 and not e.rb(bm.KGATE) & 2 and len(sim.loads) == n + 1 and not e.rb(FX['on']), "KEYS took the DSP: the file is out, Roland's effect is back")
    R(); R(); R(); e.wb(bm.DISK_STATE, 0); R(); ok(e.rb(bm.MON) == 2, 'no disk: VOICE')


def sound(image):
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rfx'); T = {n: TEXT[n] for n in ('HALF', 'LONG')}            # and every example in rfx/
    T.update({f[:-3].upper(): open(os.path.join(here, f)).read() for f in sorted(os.listdir(here)) if f.endswith('.fx')}); names = list(T); assert len(names) <= fxfile.MAXF, 'two runs are needed'
    sim, e, d = start(image, [(n + '.RFX', 0x20, rfx.pack(*rfx.compile_fx(t))) for n, t in T.items()]); rnd = random.Random(4)
    sig = [(int(F * .9 * math.sin(i * .05)), int(F * rnd.uniform(-.9, .9))) for i in range(500)]
    for _ in range(2): sim.key(bm.K_RIGHT); sim.run(5)
    for n in names:                                         # 600: the 300 samples the chip runs after the load and the 300 of play()
        sim.key(bm.K_RIGHT); sim.run(5); o = play(sim, sig); run = rfx.preview(T[n]); worst = 9
        for lag in range(5): worst = min(worst, max(abs(o[i + lag][c] / F - y) for c in (0, 1) for i, y in enumerate(run([0.] * 600 + [s[c] / F for s in sig])[600:1090])))
        ok(worst < .008, '%-8s in the whole DSP program against the PC preview: %.5f (%.0f dB)' % (n, worst, 20 * math.log10(worst)))


def broken(image, k):
    """the same verdict as rfx.check, and for the ones both take the same words"""
    rnd = random.Random(100 + k); sim, e, d = start(image, []); base = [make('TANH15'), make('HALF')]; n = taken = 0; diff = []
    fix = lambda b: b[:44] + struct.pack('>I', rfx.crc(b)) + b[48:]
    for i in range(110):
        b = bytearray(base[0 if i % 8 == 0 else 1]); kind = i % 5
        if kind == 0: b[rnd.randrange(len(b))] ^= 1 << rnd.randrange(8)
        elif kind == 1: b[rnd.randrange(len(b))] ^= 1 << rnd.randrange(8); b = fix(bytes(b))
        elif kind == 2:
            for _ in range(rnd.randrange(1, 4)):
                j = 48 + 4 * rnd.randrange((len(b) - 48) // 4); b[j:j + 4] = struct.pack('>I', rnd.getrandbits(rnd.choice((23, 23, 32))))
            b = fix(bytes(b))
        elif kind == 3:                                     # an allowed-looking word: every operation, cells near the edges
            j = 48 + 4 * rnd.randrange((len(b) - 48) // 4); mem = rnd.choice((0, 1, 4, 5, 15, 16, 16 + b[9] - 1, 16 + b[9], 0xA0, 0xA5, 0xA6, 0xC6, 0xC7, 0xD6, 0xE6, 0xF6, 255))
            b[j:j + 4] = struct.pack('>I', esp.encode(4 * rnd.randrange(32), mem, 7, rnd.randrange(256))); b = fix(bytes(b))
        else: b = bytes(b[:rnd.choice((0, 3, 47, 48, 52, len(b) - 1, len(b) - 4))]) if i % 2 else fix(bytes(b) + bytes(4 * rnd.randrange(700)))
        b = bytes(b); d.set([('X.RFX', 0x20, b)]); e.wb(bm.MON, 3); e.wb(bm.MPREV, 2); e.wb(FX['ready'], 0)
        try: ws = rfx.check(b); want = None
        except rfx.Bad as x: want = str(x); ws = []
        sim.call('ff_pick'); got = name(e); n += 1; taken += want is None
        if (got if got in fxfile.ERRS else None) != want: diff.append((i, want, got)); continue
        m, lev = fxfile.model(ws)
        for w in range(0x3C, 0x300):
            p = fxfile.TABB + 3 * (w - 0x3C); v = esp.rom_to_dsp(e.rb(p) << 16 | e.rb(p + 1) << 8 | e.rb(p + 2))
            if v != m.get(w, 0): diff.append((i, 'word %03X' % w, hex(v), hex(m.get(w, 0)))); break
    ok(not diff, 'broken files, part %d: %d files, %d taken, the OS and the PC tool agree %s' % (k, n, taken, diff[:4]))


def main(image):                                            # from run_all: one after another
    menu(image); sound(image); broken(image, 0)
    print('ALL OK' if not FAILS else 'FAILED')


if __name__ == '__main__':
    image = sys.argv[1]; what = sys.argv[2] if len(sys.argv) > 2 and ':' in sys.argv[2] or sys.argv[2:] in (['menu'], ['sound']) else 'all'
    if what == 'all':
        ps = [subprocess.Popen([sys.executable, '-I', os.path.abspath(__file__), image, p], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for p in ('menu', 'sound', 'broken:0', 'broken:1', 'broken:2', 'broken:3')]
        bad = 0
        for p in ps: print(p.communicate()[0], end=''); bad |= p.returncode
        print('ALL OK' if not bad else 'FAILED'); sys.exit(bad)
    k, _, n = what.partition(':'); {'menu': menu, 'sound': sound}[k](image) if k != 'broken' else broken(image, int(n))
    sys.exit(bool(FAILS))
