"""Effect files (.RFX) for Rosetta OS: a few lines of arithmetic in a text file become one small file the SP-808 can load.
The format is a draft until it has been heard on a real machine. No Roland code in it.

    name = 'Warm'
    y = tanh(x * 1.5 + 0.1)
    low = prev(low) + 0.25 * (y - prev(low))
    out = 0.3 * x + 0.7 * low

x = input, out = output, both once per sample and channel (44100 a second), 1.0 = full scale. + - * with numbers and names,
prev(name) = that value one sample ago, tanh(...) = soft saturation, clip(...) = hard. A number may be 16 at most.

    python -I tools/rfx.py warm.fx                      -> WARM.RFX
    python -I tools/rfx.py warm.fx --wav in.wav out.wav    and plays a 16 bit WAV through it, to listen first
    python -I tools/rfx.py --check WARM.RFX                what the SP-808 would say about a file

Put the .RFX files in the main folder of the SP-808 disk (Windows 8.3 names: 8 letters at most). The OS then offers them
after VOICE in MFX > FX CHAIN > ENGINE. Without such a file nothing in the OS looks different.
"""
import argparse, array, ast, math, os, random, re, struct, sys, wave, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import esp, mfxdsp
E = esp.encode
SH = (7, 6, 5, 3)
LOC = 0x10                                   # a file's own memory cells start here (1-4 are the chip's constants)
IN, OUT = (LOC, LOC + 2), (LOC + 4, LOC + 6) # L, R: the OS fills IN and takes OUT
CELLS, WORDS = 0xB0, 640                     # what an SP-808 takes
MAGIC, HEAD = b'RFX1', 48
NAME_OK = re.compile(r'[A-Za-z0-9 +\-./]{1,24}$')


class Bad(Exception): pass


# ---------------------------------------------------------------- text -> DSP words
def split(k):
    """k -> (shift, hi, lo): k ~ (hi * 128 + lo) / 2^(sh + 7), 15 bit."""
    for s in SH:
        v = int(round(k * (1 << (s + 7))))
        if -128 * 128 <= v <= 127 * 128 + 127: return s, v >> 7, v & 127
    raise Bad('a number is too big for the DSP (16 at most): %g' % k)


def odd_poly(f, lim, n):
    """least-squares odd polynomial of f on [0, lim] in t = x / lim at Chebyshev points -> coefficients c1, c3, c5 .."""
    pts = [math.cos(math.pi * (i + .5) / 400) for i in range(200)]
    A = [[t ** (2 * j + 1) for j in range(n)] for t in pts]; b = [f(t * lim) for t in pts]
    M = [[sum(r[i] * r[j] for r in A) for j in range(n)] + [sum(r[i] * y for r, y in zip(A, b))] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i])); M[i], M[p] = M[p], M[i]
        for r in range(n):
            if r != i:
                q = M[r][i] / M[i][i]; M[r] = [a - q * c for a, c in zip(M[r], M[i])]
    return [M[i][n] / M[i][i] for i in range(n)]


class Comp:
    def __init__(self, start): self.q = mfxdsp.Seq([0] * 0x1000, {}, start); self.next = LOC + 8
    def cell(self):
        self.next += 2
        if self.next > LOC + CELLS: raise Bad('too many values: the DSP has no memory cells left')
        return self.next - 2
    def term(self, ch, mem, k, first):
        s, hi, lo = split(k)
        w1 = E((0x14 if ch else 0x04) if first else (0x10 if ch else 0x00), mem, s, hi & 0xFF)
        if lo: self.q.pair(w1, E(0x34, 0xE6 if ch else 0xC6, s, lo), 'B' if ch else 'A', 'k%d' % len(self.q.ins))      # (named: with an upper half of 0 the scheduler would take it for an empty word and move it)
        else: self.q.mac(w1, 'B' if ch else 'A')
    def const(self, ch, v, first):           # + v (1.0 = full scale), from the chip's constants
        if abs(v) > 16: raise Bad('a number is too big for the DSP (16 at most): %g' % v)
        n = int(round(v * 0x800000)); op = lambda f: (0x14 if ch else 0x04) if f else (0x10 if ch else 0x00)
        if n == 0x800000: n -= 1 << 13
        for mem, unit in ((4, 0x80000), (3, 0x2000), (2, 0x80)):
            c = int(n / unit)
            while c:
                d = max(-128, min(127, c)); self.q.mac(E(op(first), mem, 3, d & 0xFF), 'B' if ch else 'A')
                first = False; c -= d; n -= d * unit
        return first
    def zero(self, ch, mem): self.q.mac(E(0x14 if ch else 0x04, mem, 7, 0), 'B' if ch else 'A')
    def save(self, ch, mem): self.q.put(E(0x5C if ch else 0x58, mem, 7, 0))
    def tomc(self, ch, k): self.q.put(E(0x34, 0xA0 | k << 1 | ch, 7, 0))
    def mulmc(self, ch, mem, k, first, sh=7):   # acc (=|+=) cell * mc[k] (15 bit)
        w = mfxdsp.op30(k, acc_b=bool(ch), clear=first, mem=mem, sh=SH.index(sh))
        self.q.pair(w, E(0x34, 0xE6 if ch else 0xC6, sh, 0), 'B' if ch else 'A')


class Chan:
    """one channel's side of the program: names -> memory cells"""
    def __init__(self, c, ch): self.c, self.ch, self.cells = c, ch, {'x': IN[ch], 'out': OUT[ch]}
    def name(self, n):
        if n not in self.cells: raise Bad("'%s' is used before it has a value" % n)
        return self.cells[n]
    def put(self, d, mem):
        first = True
        if sum(map(abs, d.values())) > 60: raise Bad('this adds up to more than the DSP can hold on the way (60 x full scale)')      # 30 bit: 64 x, then it wraps round
        if None in d: first = self.c.const(self.ch, d[None], first)
        for k, v in d.items():
            if k is not None: self.c.term(self.ch, k, v, first); first = False
        if first: self.c.zero(self.ch, IN[self.ch])
        self.c.save(self.ch, mem)
    def one(self, d):
        if len(d) == 1 and None not in d and list(d.values()) == [1.0]: return list(d)[0]
        m = self.c.cell(); self.put(d, m); return m
    def product(self, a, b):
        a, b = self.one(a), self.one(b); m = self.c.cell(); self.c.term(self.ch, a, 1.0, True); self.c.tomc(self.ch, self.ch)
        self.c.mulmc(self.ch, b, self.ch, True); self.c.save(self.ch, m); return m
    def state(self, n):
        if n not in self.cells: self.cells[n] = self.c.cell()
        return self.cells[n] + 1                                             # cells move on by one each sample
    def clip(self, d): m = self.c.cell(); self.put(d, m); return {m: 1.0}    # storing stops at full scale
    def tanh(self, d):
        """tanh(g * v): odd polynomial in v = the argument without its overall gain. Above 2 the argument stops at 2.5 (0.987)"""
        ch, c = self.ch, self.c; g = tanh_range(max(abs(v) for k, v in d.items() if k is not None) + abs(d.get(None, 0))); v = self.one({k: x / g for k, x in d.items()})
        co, scale = tanh_poly(g); sq = c.cell(); p = c.cell(); k = ch        # mc0 = L, mc1 = R
        c.term(ch, v, 1.0, True); c.tomc(ch, k); c.mulmc(ch, v, k, True); c.save(ch, sq)   # v * v
        c.term(ch, sq, 1.0, True); c.tomc(ch, k)
        c.const(ch, co[-1] / scale, True); c.save(ch, p)
        for x in reversed(co[:-1]): c.mulmc(ch, p, k, True); c.const(ch, x / scale, False); c.save(ch, p)
        c.term(ch, p, 1.0, True); c.tomc(ch, k); m = c.cell()
        c.mulmc(ch, v, k, True, {1: 7, 2: 6, 4: 5, 16: 3}[scale]); c.save(ch, m)
        return {m: 1.0}


def tanh_range(g): return g if g <= 2 else 2.5


def tanh_poly(g, _memo={}):
    if g in _memo: return _memo[g]
    for n in range(2, 9):                                                    # as short as the error allows
        co = odd_poly(math.tanh, g, n)
        if max(abs(sum(x * (i / 200) ** (2 * j + 1) for j, x in enumerate(co)) - math.tanh(g * i / 200)) for i in range(201)) < (1e-4 if g <= 2 else 1e-3): break
    for scale in (1, 2, 4, 16):                                              # no partial sum may pass full scale
        peak = 0
        for i in range(201):
            u = (i / 200) ** 2; p = 0
            for x in reversed(co): p = p * u + x / scale; peak = max(peak, abs(p))
        if peak < .999: break
    else: raise Bad('tanh: this gain does not fit')
    _memo[g] = co, scale
    return co, scale


def lin(node, env):
    """expression -> {cell: factor} (None = a plain number); products, tanh and clip become cells of their own"""
    f = lambda n: lin(n, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool): return {None: float(node.value)}
    if isinstance(node, ast.Name): return {env.name(node.id): 1.0}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub): return {k: -v for k, v in f(node.operand).items()}
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        a, b = f(node.left), f(node.right); s = 1 if isinstance(node.op, ast.Add) else -1
        for k, v in b.items(): a[k] = a.get(k, 0) + s * v
        return a
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        a, b = f(node.left), f(node.right)
        if set(a) == {None}: a, b = b, a
        if set(b) == {None}: return {k: v * b[None] for k, v in a.items()}
        return {env.product(a, b): 1.0}
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1 and not node.keywords:
        arg, fn = node.args[0], node.func.id
        if fn == 'prev' and isinstance(arg, ast.Name): return {env.state(arg.id): 1.0}
        if fn in ('tanh', 'clip'):
            d = f(arg)
            if set(d) == {None} or not any(d.values()): raise Bad('%s() needs something that changes inside' % fn)
            return getattr(env, fn)(d)
    raise Bad('not in the effect language: ' + ast.unparse(node))


def parse(text):
    """-> (name, [(what, expression)]); nothing in the file is ever run as Python"""
    try: tree = ast.parse(text)
    except SyntaxError as e: raise Bad('line %s: %s' % (e.lineno, e.msg))
    name, lines = None, []
    for st in tree.body:
        if not isinstance(st, ast.Assign) or len(st.targets) != 1 or not isinstance(st.targets[0], ast.Name): raise Bad('line %d: only lines like  y = ...' % st.lineno)
        n = st.targets[0].id
        if n == 'name':
            name = getattr(st.value, 'value', None)
            if not isinstance(name, str) or not NAME_OK.match(name): raise Bad("name: 1-24 letters, digits, space + - . /")
        elif n in ('x', 'prev', 'tanh', 'clip'): raise Bad("line %d: '%s' can't be changed" % (st.lineno, n))
        else: lines.append((n, st.value, st.lineno))
    if not name: raise Bad("the line  name = '...'  is missing")
    if 'out' not in [n for n, _, _ in lines]: raise Bad('the line  out = ...  is missing')
    return name, lines


def compile_fx(text, start=0x100, chans=2):
    """-> (name, DSP words, memory cells)"""
    name, lines = parse(text); c = Comp(start); env = [Chan(c, 0), Chan(c, 1)][:chans]
    for n, node, no in lines:                     # line by line for both channels: the scheduler interleaves them
        try:
            for e in env:
                d = lin(node, e)
                if n not in e.cells: e.cells[n] = c.cell()
                e.put(d, e.cells[n])
        except Bad as x: raise Bad('line %d: %s' % (no, x))
    for node in ast.walk(ast.Module([n for _, n, _ in lines], [])):
        if isinstance(node, ast.Call) and node.func.id == 'prev' and node.args[0].id not in [n for n, _, _ in lines] + ['x']: raise Bad("prev(%s): '%s' never gets a value" % ((node.args[0].id,) * 2))
    old, mfxdsp.END = mfxdsp.END, 0x1000          # (longer than a machine takes: say so below, not in the scheduler)
    try: c.q.finish()
    finally: mfxdsp.END = old
    words = c.q.prog[start:c.q.end]
    if len(words) > WORDS: raise Bad('too long: %d DSP words, an SP-808 takes %d' % (len(words), WORDS))
    return name, words, c.next - LOC


# ---------------------------------------------------------------- the file
def crc(b): return zlib.crc32(b[:44] + b[HEAD:])


def pack(name, words, cells, eram=0, rate=44100):
    """48 bytes, big-endian: magic, version, flags, words, cells, delay words / 1024, rate, name[24], 4 x 0, CRC-32 of all the rest; then 4 bytes a word"""
    body = b''.join(struct.pack('>I', w) for w in words)
    b = struct.pack('>4sBBHHHI', MAGIC, 1, 0, len(words), cells, eram, rate) + name.encode('ascii')[:24].ljust(24) + bytes(8) + body
    return b[:44] + struct.pack('>I', crc(b)) + body


ACC_OPS = {0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x18, 0x1C, 0x30, 0x40, 0x44, 0x48, 0x4C, 0x58, 0x5C, 0x60, 0x64, 0x68, 0x6C, 0x70, 0x74, 0x78, 0x7C}
CONST_OPS = {0x00, 0x04, 0x10, 0x14, 0x60, 0x64, 0x70, 0x74}          # these only read: the chip's constants are fine


def check(b):
    """-> the words, or Bad with what the SP-808 shows. The same rules as in fxfile.py: one look at each word. No jumps, so a file that passes always ends in time."""
    if len(b) < HEAD: raise Bad('NOT AN RFX')
    if len(b) > HEAD + 4 * WORDS: raise Bad('TOO BIG')
    if b[:4] != MAGIC or b[4] != 1: raise Bad('NOT AN RFX')
    n, c, eram = struct.unpack('>HHH', b[6:12])
    if n > WORDS or c > CELLS or eram: raise Bad('TOO BIG')
    if len(b) != HEAD + 4 * n or not n: raise Bad('DAMAGED')
    if crc(b) != struct.unpack('>I', b[44:48])[0]: raise Bad('DAMAGED')
    ws = struct.unpack('>%dI' % n, b[HEAD:])
    for w in ws:
        op, mem, sh, coef, _ = esp.fields(w)
        if w >> 23: raise Bad('NOT ALLOWED')                                 # delay memory
        if w == 0: continue
        if op == 0x34:                                                       # mc0-mc2, or the low bits of a multiply; the rest are jumps and control words
            if 0xA0 <= mem <= 0xA5 or mem in (0xC6, 0xD6, 0xE6, 0xF6): continue
            raise Bad('NOT ALLOWED')
        if op not in ACC_OPS or op == 0x30 and coef >> 5 > 2: raise Bad('NOT ALLOWED')
        if 1 <= mem <= 4 and (op in CONST_OPS or op == 0x30 and not coef & 4): continue
        if not LOC <= mem < LOC + c: raise Bad('NOT ALLOWED')
    return list(ws)


# ---------------------------------------------------------------- listening on the PC
def dsp_run(words, sig):
    """the words themselves in the DSP model: [(l, r)] -> [(l, r)], 24 bit"""
    core = esp.Core(list(words), [0] * 256); steps = range(len(words) + 4); out = []
    for l, r in sig:                                                         # = core.run_sample() without the empty words behind the program
        core.wi(IN[0], l); core.wi(IN[1], r)
        for pc in steps: core.step(pc)
        core.pos = (core.pos - 1) & 0xFF; out.append((core.ri(OUT[0] + 1), core.ri(OUT[1] + 1)))
    return out


def preview(text):
    """the same arithmetic in floating point, quick enough for a song: -> f(samples) for one channel"""
    _, lines = parse(text); names = {n for n, _, _ in lines} | {'x'}; sat = '(1. if %s > 1. else -1. if %s < -1. else %s)'
    def tr(node):
        if isinstance(node, ast.Constant): return repr(float(node.value))
        if isinstance(node, ast.Name): return 'v_' + node.id
        if isinstance(node, ast.UnaryOp): return '(-%s)' % tr(node.operand)
        if isinstance(node, ast.BinOp): return '(%s %s %s)' % (tr(node.left), {ast.Add: '+', ast.Sub: '-', ast.Mult: '*'}[type(node.op)], tr(node.right))
        if node.func.id == 'prev': return 'p_' + node.args[0].id
        return ('tanh(%s)' if node.func.id == 'tanh' else 'max(-1., min(1., %s))') % tr(node.args[0])
    src = ['def run(xs):', '  out = []', '  ' + ' = '.join('p_' + n for n in names) + ' = 0.', '  for v_x in xs:']
    for n, node, _ in lines: src += ['    t = ' + tr(node), '    v_%s = %s' % (n, sat % ('t', 't', 't'))]
    src += ['    p_%s = v_%s' % (n, n) for n in names] + ['    out.append(v_out)', '  return out']
    env = {'tanh': math.tanh, 'max': max, 'min': min, '__builtins__': {}}; exec('\n'.join(src), env)     # built only from the checked tree above
    return env['run']


def judge(words):
    """things to know before it goes near a speaker: -> [warnings]"""
    rnd = random.Random(1); notes = []; full = 0x7FFFFF
    sig = [(int(full * .5 * math.sin(i * .03)), int(full * rnd.uniform(-.5, .5))) for i in range(3000)] + [(0, 0)] * 6000
    o = dsp_run(words, sig); tail = max(abs(v) for s in o[-500:] for v in s) / full; mean = [sum(s[c] for s in o[500:3000]) / 2500 / full for c in (0, 1)]
    peak = max(abs(v) for s in o[:3000] for v in s) / full
    if tail > .01: notes.append('it still makes a sound of %.0f %% after the input has gone silent' % (100 * tail))
    if peak > .999: notes.append('it reaches full scale with a half-scale input: loud')
    if max(map(abs, mean)) > .05: notes.append('its output is off centre (DC) by %.0f %%: clicks when it is switched' % (100 * max(map(abs, mean))))
    if peak < .001: notes.append('nothing comes out')
    return notes


def wav_through(text, src, dst):
    with wave.open(src, 'rb') as w:
        if w.getsampwidth() != 2 or w.getnchannels() > 2: raise Bad('the WAV has to be 16 bit, mono or stereo')
        ch, rate, pcm = w.getnchannels(), w.getframerate(), array.array('h', w.readframes(w.getnframes()))
    if sys.byteorder == 'big': pcm.byteswap()
    out = array.array('h', bytes(2 * len(pcm)))
    for c in range(ch): out[c::ch] = array.array('h', [max(-32768, min(32767, round(v * 32767))) for v in preview(text)([s / 32768 for s in pcm[c::ch]])])
    if sys.byteorder == 'big': out.byteswap()
    with wave.open(dst, 'wb') as w: w.setnchannels(ch); w.setsampwidth(2); w.setframerate(rate); w.writeframes(out.tobytes())
    return rate


def main():
    ap = argparse.ArgumentParser(description='text effect -> .RFX for SP-808 Rosetta OS')
    ap.add_argument('file', nargs='+'); ap.add_argument('--check', action='store_true', help='look at .RFX files instead')
    ap.add_argument('--out', help='folder for the .RFX files (default: next to the text)'); ap.add_argument('--wav', nargs=2, metavar=('IN', 'OUT'), help='play a 16 bit WAV through it')
    o = ap.parse_args(); bad = 0
    for p in o.file:
        try:
            if o.check:
                b = open(p, 'rb').read(); ws = check(b); print('%s: fine, "%s", %d words' % (p, b[16:40].decode('ascii', 'replace').rstrip(), len(ws)))
                for n in judge(ws): print('   note: ' + n)
                continue
            text = open(p, encoding='utf-8').read(); name, ws, cells = compile_fx(text); b = pack(name, ws, cells); check(b)
            stem = re.sub('[^A-Z0-9_-]', '', os.path.splitext(os.path.basename(p))[0].upper())[:8] or 'EFFECT'
            q = os.path.join(o.out or os.path.dirname(p), stem + '.RFX'); open(q, 'wb').write(b)
            print('%s: "%s", %d of %d words, %d bytes -> %s' % (p, name, len(ws), WORDS, len(b), q))
            for n in judge(ws): print('   note: ' + n)
            if o.wav:
                rate = wav_through(text, *o.wav); print('   %s -> %s%s' % (*o.wav, '' if rate == 44100 else '   (the WAV is %d Hz: filters sound different on the SP-808 at 44100)' % rate))
        except (Bad, OSError, wave.Error) as x: print('%s: %s' % (p, x)); bad = 1
    return bad


if __name__ == '__main__': sys.exit(main())
