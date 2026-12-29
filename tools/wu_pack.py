"""OS update without the card ("WU"): the format, the packer and a reference receiver. The receiver in the OS (from v2.17) does what class Unit does here.

An update = the new 768 KB image, packed against the image that runs now. v2.15 -> v2.16 is about 10 KB. It is sent as SysEx blocks: from the screen board over
Wi-Fi (its bytes go into the boot ROM's MIDI queue), or from any MIDI cable.

FRAME   F0 7D 08 10 | 7-bit data | F7          any byte F8-FF in between is ignored (MIDI clock), F0 starts over
  the 7-bit data is groups of 1 + up to 7 bytes: first the top bits (bit 0 = byte 1 ... bit 6 = byte 7), then the bytes without theirs. Unpacked:
  type (1) | seq (2) | payload (0-192) | CRC-16 (2)        numbers are big endian; CRC-16/CCITT-FALSE (poly 1021, start FFFF) over type, seq and payload
  The longest frame is 231 bytes: it fits in the ROM's queue (256) while the unit is busy with the one before.
TYPES
  1 START  seq 0, payload = format (1 byte, 1) | flags (1 byte, bit 0 = no base: only literals and copies from the new image) | version of the running OS (2)
           | version of the new one (2) | CRC-32 of the running image (4) | CRC-32 of the new image (4) | number of DATA blocks (2)
  2 DATA   seq 0, 1, 2 ...: whole ops, an op is never split over two blocks
  3 END    seq = number of DATA blocks, no payload
  4 ABORT  seq 0, no payload
OPS     op byte: bits 7-6 = kind, bits 5-0 = length - 1; 3F with kinds 1-3 = the length follows in 3 bytes
  0 = that many literal bytes follow (1-64)
  1 = copy from the running image, same distance as the last copy from it (at the start 0: the same place)
  2 = copy from the running image, its offset follows (3 bytes, 0-BFFFF); sets that distance
  3 = copy from the new image made so far, its offset follows (3 bytes, below the write position; may overlap: byte by byte)
SENDING one block at a time: send, wait until NEXT (below) has moved on, else send the same block again. A block with a wrong CRC or a wrong seq changes nothing;
  the block before the wanted one is taken as heard (its answer was lost).
STATUS  12 bytes in the unit's RAM at 0x43DFE0: state (1) | error (1) | NEXT, the DATA block it wants (2) | CRC-32 of the running image (4, valid from state 2 on or with
  error BASE) | bytes of the new image made (4). Over a MIDI cable the same 12 bytes come back after every frame: F0 7D 08 11 | 7-bit data | F7.
STATES  0 idle, 1 checks the running image, 2 the question is on the screen (YES on the unit; only then samples in RAM are given up. v2.23 with AUTO on: NEXT = seconds until it goes on by itself, 0 = it waits), 3 receives, 4 checks the new image,
  5 writes the flash (no more answers; the unit restarts by itself), 80h = stopped, see error
ERRORS  1 BASE another OS is running, 2 NO said on the unit, 3 TIME 30 s without a good block, 4 DATA an op outside the image, 5 IMAGE wrong CRC-32 or header,
  6 ABORT, 7 BUSY recording, playing or not on the home menu, 8 FORMAT unknown format, 9 SAVE the song could not be saved (AUTO only, v2.23)
Nothing is written to flash before state 5.

usage: python -I tools/wu_pack.py running.PRG new.PRG out.wup      (.PRG or raw .bin; out = the frames one after the other, ready to send)
       python -I tools/wu_pack.py --test running.PRG new.PRG"""
import random, struct, sys, zlib

SIZE, MAX, STATUS = 0xC0000, 192, 0x43DFE0
START, DATA, END, ABORT = 1, 2, 3, 4
HEAD = bytes((0xF0, 0x7D, 0x08, 0x10))
IDLE, CHECK, ASK, RECV, VERIFY, WRITE, STOPPED = 0, 1, 2, 3, 4, 5, 0x80
E_BASE, E_NO, E_TIME, E_DATA, E_IMAGE, E_ABORT, E_BUSY, E_FORMAT, E_SAVE = range(1, 10)


def image(path):
    d = open(path, 'rb').read()
    if d[:8] == struct.pack('>II', 0x100000, 0x100000 + SIZE): d = d[8:]
    if len(d) < SIZE or d[4:12] != b'TS25ESYS' or d[:32] != d[SIZE - 32:SIZE]: raise ValueError('%s is not an SP-808 OS image' % path)
    return d[:SIZE]


def crc16(d):
    c = 0xFFFF
    for b in d:
        c ^= b << 8
        for _ in range(8): c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return c


def to7(d):
    o = bytearray()
    for i in range(0, len(d), 7):
        g = d[i:i + 7]; o.append(sum((b >> 7) << k for k, b in enumerate(g))); o += bytes(b & 0x7F for b in g)
    return bytes(o)


def from7(d):
    o = bytearray()
    for i in range(0, len(d), 8): o += bytes(b | (d[i] >> k & 1) << 7 for k, b in enumerate(d[i + 1:i + 8]))
    return bytes(o)


def frame(kind, seq, payload=b''):
    m = struct.pack('>BH', kind, seq) + payload
    return HEAD + to7(m + struct.pack('>H', crc16(m))) + b'\xF7'


def ops(base, new):
    """-> list of ops (bytes); base = None: no base"""
    K = 4; a = base or b''; ia, ib, out, lit = {}, {}, [], bytearray(); dist = i = 0
    for q in range(len(a) - K + 1):
        l = ia.setdefault(a[q:q + K], [])
        if len(l) < 24: l.append(q)
    def run(s, j):
        n, m = 0, min(len(s) - j, len(new) - i)
        while n + 256 <= m and s[j + n:j + n + 256] == new[i + n:i + n + 256]: n += 256
        while n < m and s[j + n] == new[i + n]: n += 1
        return n
    def flush():
        for q in range(0, len(lit), 64): out.append(bytes((len(lit[q:q + 64]) - 1,)) + lit[q:q + 64])
        lit.clear()
    def num(v): return v.to_bytes(3, 'big')
    while i < len(new):
        k, gain, pick = new[i:i + K], 0, None
        c = [(1, i + dist)] if base and 0 <= i + dist < len(a) else []
        c += [(2, j) for j in ([i] if base else []) + ia.get(k, [])] + [(3, j) for j in ib.get(k, ())] + ([(3, i - 1)] if i else [])
        for kind, j in c:
            n = run(new if kind == 3 else a, j); cost = (1 if kind == 1 else 4) + (3 if n > 63 else 0)
            if n - cost > gain: gain, pick = n - cost, (kind, j, n)
        if pick is None: lit.append(new[i]); n = 1
        else:
            kind, j, n = pick; flush()
            out.append(bytes((kind << 6 | (n - 1 if n < 64 else 63),)) + (num(n) if n > 63 else b'') + (num(j) if kind > 1 else b''))
            if kind < 3: dist = j - i
        for q in range(i, min(i + n, i + 64)):
            l = ib.setdefault(new[q:q + K], []); l.append(q)
            if len(l) > 24: del l[0]                                     # the newest places
        i += n
    flush(); return out


def frames(base, new, nobase=False):
    blocks, cur = [], b''
    for o in ops(None if nobase else base, new):
        if len(cur) + len(o) > MAX: blocks.append(cur); cur = b''
        cur += o
    if cur: blocks.append(cur)
    ver = lambda d: struct.unpack('>H', d[14:16])[0]
    st = struct.pack('>BBHHIIH', 1, int(nobase), 0 if nobase else ver(base), ver(new), 0 if nobase else zlib.crc32(base), zlib.crc32(new), len(blocks))
    return [frame(START, 0, st)] + [frame(DATA, i, b) for i, b in enumerate(blocks)] + [frame(END, len(blocks))]


class Unit:
    """the receiver, as the OS does it"""
    def __init__(self, flash, yes=True):
        self.flash, self.yes, self.st, self.err, self.next, self.crc, self.new = bytes(flash), yes, IDLE, 0, 0, 0, bytearray(); self.rx = None; self.written = None
    def status(self): return struct.pack('>BBHII', self.st, self.err, self.next, self.crc, len(self.new))
    def stop(self, e): self.st, self.err = STOPPED, e
    def byte(self, b):
        if b == 0xF0: self.rx = bytearray((b,)); return
        if b >= 0xF8 or self.rx is None: return
        self.rx.append(b)
        if b == 0xF7: r, self.rx = bytes(self.rx), None; self.got(r)
        elif b >= 0x80 or len(self.rx) > 240: self.rx = None
    def got(self, r):
        if r[:4] != HEAD: return
        m = from7(r[4:-1])
        if len(m) < 5 or crc16(m[:-2]) != struct.unpack('>H', m[-2:])[0]: return
        kind, seq = struct.unpack('>BH', m[:3]); p = m[3:-2]
        if kind == ABORT and self.st in (ASK, RECV): return self.stop(E_ABORT)
        if kind == START and self.st in (IDLE, STOPPED):
            if len(p) != 16 or p[0] != 1: return self.stop(E_FORMAT)
            self.info = struct.unpack('>BBHHIIH', p); self.err = self.next = 0; self.new = bytearray(); self.dist = 0; self.crc = zlib.crc32(self.flash)
            if not self.info[1] & 1 and self.info[4] != self.crc: return self.stop(E_BASE)
            if not self.yes: return self.stop(E_NO)
            self.st = RECV
        elif kind == DATA and self.st == RECV and seq == self.next < self.info[6]:
            if not self.unpack(p): return self.stop(E_DATA)
            self.next += 1
        elif kind == END and self.st == RECV and seq == self.next == self.info[6]:
            n = bytes(self.new)
            if len(n) != SIZE or zlib.crc32(n) != self.info[5] or n[:32] != n[-32:] or n[4:12] != b'TS25ESYS': return self.stop(E_IMAGE)
            self.st = WRITE; self.written = n
    def unpack(self, p):
        i, n = 0, self.new
        def num():
            nonlocal i
            if i + 3 > len(p): raise IndexError
            i += 3; return int.from_bytes(p[i - 3:i], 'big')
        try:
            while i < len(p):
                kind, ln = p[i] >> 6, (p[i] & 63) + 1; i += 1
                if kind and ln == 64: ln = num()
                if not ln or len(n) + ln > SIZE: return False
                if not kind:
                    if i + ln > len(p): return False
                    n += p[i:i + ln]; i += ln; continue
                if kind != 3 and self.info[1] & 1: return False
                src = len(n) + self.dist if kind == 1 else num()
                if kind == 3:
                    if src >= len(n): return False
                    for q in range(ln): n.append(n[src + q])
                    continue
                if src < 0 or src + ln > SIZE: return False
                self.dist = src - len(n); n += self.flash[src:src + ln]
        except IndexError: return False
        return True


def send(unit, fs, lose=0.0, spoil=0.0, seed=1, limit=60):
    """a sender as described above -> frames sent"""
    r, sent, want = random.Random(seed), 0, {}
    for k, f in enumerate(fs):
        for _ in range(limit):
            sent += 1; d = bytearray(f)
            if r.random() < spoil: d[r.randrange(len(d))] ^= 1 << r.randrange(8)
            if r.random() < lose: del d[r.randrange(len(d))]
            for b in d: unit.byte(b)
            if unit.st == STOPPED: return sent
            if k == 0 and unit.st == RECV or 0 < k < len(fs) - 1 and unit.next == k or unit.st == WRITE: break
        else: raise RuntimeError('block %d never arrived' % k)
    return sent


def test(a, b):
    bad = 0
    def check(ok, *t):
        nonlocal bad; bad += not ok; print('OK  ' if ok else 'FAIL', *t, flush=True)
    check(crc16(b'123456789') == 0x29B1 and from7(to7(bytes(range(256)))) == bytes(range(256)), 'CRC-16 and 7-bit packing')
    fs = frames(a, b); size = sum(map(len, fs)); check(max(map(len, fs)) <= 231, 'longest frame %d bytes, %d frames, %d bytes in all (%.0f s over a MIDI cable)' % (max(map(len, fs)), len(fs), size, size / 3125))
    u = Unit(a); send(u, fs); check(u.st == WRITE and u.written == b, 'comes out as the new image')
    u = Unit(a); n = send(u, fs, 0.2, 0.2); check(u.written == b, 'the same with 20 %% of the blocks missing a byte and 20 %% with a wrong bit: %d frames sent' % n)
    u = Unit(a)
    for f in fs[:3] + [fs[2]] + fs[4:]: [u.byte(x) for x in f]
    check(u.st == RECV and u.next == 2 and u.written is None, 'a block left out: it waits for it and writes nothing')
    u = Unit(b); send(u, fs); check((u.st, u.err, u.crc) == (STOPPED, E_BASE, zlib.crc32(b)), 'another OS is running: refused, it says which')
    u = Unit(a, False); send(u, fs); check((u.st, u.err) == (STOPPED, E_NO), 'NO on the unit')
    w = bytearray(b); w[0x50000] ^= 1; ws = frames(a, bytes(w)); ws[0] = fs[0]; ws = ws if len(ws) == len(fs) else None
    if ws: u = Unit(a); send(u, ws); check((u.st, u.err, u.written) == (STOPPED, E_IMAGE, None), 'one wrong bit in the finished image: not written')
    for name, p in (('literal past the block', b'\x05\x00'), ('source past the running image', b'\x80\x0c\x00\x00'), ('copy of what is not there yet', b'\xc0\x00\x00\x00'), ('longer than the image', b'\x7f\x0c\x00\x01'), ('length 0', b'\x7f\x00\x00\x00'), ('number cut off', b'\x80\x00')):
        u = Unit(a); [u.byte(x) for x in fs[0] + frame(DATA, 0, p)]; check((u.st, u.err) == (STOPPED, E_DATA), 'refused:', name)
    r = random.Random(5); u = Unit(a); [u.byte(x) for x in fs[0]]
    for _ in range(3000): u.byte(r.randrange(256))
    check(u.next == 0 and u.written is None, '3000 random bytes: nothing taken')
    print('ALL OK' if not bad else '%d FAILED' % bad); return bad


if __name__ == '__main__':
    if sys.argv[1] == '--test': sys.exit(test(image(sys.argv[2]), image(sys.argv[3])) != 0)
    a, b = image(sys.argv[1]), image(sys.argv[2]); fs = frames(a, b); open(sys.argv[3], 'wb').write(b''.join(fs)); print('%s: %d frames, %d bytes' % (sys.argv[3], len(fs), sum(map(len, fs))))
