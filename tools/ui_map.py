"""Every screen of Roland's OS 1.05 and its settings, read from your own OS file (nothing of Roland's is in here).
python -I tools/ui_map.py sp808_v1050_raw.bin [screen, hex] [--check]      (a Rosetta image works, too)
--check: runs Roland's own code in the emulator on every list: same number of settings, same limits, and a value set through Roland's function arrives.

Screen table 0x166D74, 0x6C records of 22 bytes: flags (long), handler (long: r0 = event), settings (long, 0 = the default list, -1 = none), display list (long),
strip (long), screen EXIT goes to (word). The open screen's number is at 0x4278FC, its record is copied to 0x4278E0, the list in use is at 0x426D7C.
A setting, 22 bytes, the list ends with FFFF:
  +0  word flags: 0001 shown one higher, 0002 a plain number (the engine prints it itself), 0004 signed, 0018 size (00 byte, 08 word, 10 long), 0010 or 0800 limits by pointers, 0020 bit field,
      0040 / 0080 + the pad's (0x426D44) / the track's (0x426D48) offset, 0100 / 0200 / 0400 can be locked (0x426D4C, 0x426D4E, while the song plays), 4000 the list may change
      when it changes (Roland counts it again), 8000 the handler gives the address (event 8)
  +2  column, +3 row (80: in the part that scrolls, 60: a box with a frame), +4 width in letters, +5 a number for the handler
  +6  long address of the value
  +10 lowest, highest (words; pointers to longs; or in a bit field: shift, width, lowest, highest as bytes)
  +14 long handler (r0 = event, er1 = value): 0 chosen, 1 left, 2 draw, 3 changed, 4 / 5 was at the lowest / highest, 6 cursor at the edge, 8 address
  +18 up, down, left, right: another setting, FE the one before, FD the next one, FC / FB the screen before / after, FF nothing"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
BASE, SCREENS, N, DEFAULT = 0x100000, 0x166D74, 0x6C, 0x166B08
VALUE, SET, COUNT_, TABLE, COUNT, ENTRY, LIMITS = 0x128FDE, 0x12909E, 0x128D1C, 0x426D7C, 0x426D38, 0x128CBC, 0x128EC2


class Setting:
    def __init__(s, raw, at):
        s.at, s.raw = at, raw; s.flags, s.x, s.y, s.w, s.sub, s.addr = struct.unpack('>HBBBBI', raw[:10]); s.handler = int.from_bytes(raw[14:18], 'big'); s.near = tuple(raw[18:22])
        s.size = {0: 1, 8: 2, 16: 4}.get(s.flags & 0x18, 1); s.signed = bool(s.flags & 4); s.bits = s.shift = None; s.ptr = None
        if s.flags & 0x20: s.shift, s.bits, s.lo, s.hi = raw[10:14]
        elif s.flags & 0x810: s.ptr = struct.unpack('>I', raw[10:14])[0]; s.lo = s.hi = None
        else: s.lo, s.hi = struct.unpack('>hh' if s.signed else '>HH', raw[10:14])
    def text(s):
        kind = ('bits %d-%d of %d' % (s.shift, s.shift + s.bits - 1, 8 * s.size)) if s.bits else '%s%d' % ('s' if s.signed else 'u', 8 * s.size)
        return '%06X  flags %04X  col %2d row %2d%s%s width %2d  at %06X %-14s %s  handler %06X  %s' % (s.at, s.flags, s.x, s.y & 0x1F, ' list' if s.y & 0x80 else '', ' box' if s.y & 0x60 else '', s.w, s.addr, kind,
               'limits at %06X' % s.ptr if s.ptr is not None else '%d..%d' % (s.lo, s.hi), s.handler, ' '.join('%02X' % v for v in s.near))


def rd(img, a, n): return bytes(img[a - BASE:a - BASE + n])


def settings(img, at):
    out = []
    while rd(img, at, 2) != b'\xFF\xFF' and len(out) < 200: out.append(Setting(rd(img, at, 22), at)); at += 22
    return out


def screens(img):
    """[(number, flags, handler, address of the list or None, display list, EXIT goes to)]"""
    out = []
    for i in range(N):
        fl, h, p, d, _, up = struct.unpack('>IIIIIH', rd(img, SCREENS + 22 * i, 22)); out.append((i, fl, h, None if p == 0xFFFFFFFF else p or DEFAULT, d, up))
    return out


def check(img):
    import h8emu
    bad = total = done = 0; seen = {}
    for i, _, _, p, _, _ in screens(img):
        if p and p not in seen: seen[p] = i
    for p, i in seen.items():
        e = h8emu.Emu(bytes(img)); e.native += [(BASE, BASE + 0x6B000)]; L = settings(img, p); e.wl(TABLE, p); calls = []
        # only the lists are asked here: what a page draws or does with a value is stubbed
        e.stubs[0x128DA8] = lambda e: None; e.stubs[0x128D90] = lambda e: None; e.stubs[0x13F120] = lambda e: None
        for s in L: e.stubs[s.handler] = lambda e: calls.append((e.g16(0), e.g32(1)))
        e.call(COUNT_); n = e.rw(COUNT); total += len(L)
        if n != len(L): print('screen %02X: %d settings, Roland counts %d' % (i, len(L), n)); bad += 1; continue
        for k, s in enumerate(L):
            if s.flags & 0x8000 or not 0x400000 <= s.addr < 0x440000: continue
            e.s16(0, k); e.call(ENTRY); at = e.g32(0); lo, hi = s.lo, s.hi
            if at != s.at: print('screen %02X setting %d: entry %06X' % (i, k, at)); bad += 1
            if s.ptr is not None:
                if rd(img, s.ptr, 8) and BASE <= s.ptr < BASE + 0xC0000:
                    a, b = struct.unpack('>II', rd(img, s.ptr, 8))
                    lo, hi = struct.unpack('>ii', rd(img, s.ptr, 8)) if s.signed else (a, b)
                else: continue
            if hi < lo: continue
            for v in sorted({lo, hi, (lo + hi) // 2, lo + 1 if hi > lo else lo}):
                calls.clear(); e.s16(0, k); e.er[1] = v & 0xFFFFFFFF; e.call(SET); e.s16(0, k); e.call(VALUE); got = e.g32(0); got -= (got >> 31) << 32 if s.signed or s.ptr is not None and lo < 0 else 0; done += 1
                if got != v: print('screen %02X setting %d: set %d, got %d (%s)' % (i, k, v, got, s.text())); bad += 1; break
            for v, want, ev in ((hi + 1, hi, 5), (lo - 1, lo, 4)):
                if v < 0 and not s.signed and s.ptr is None or v > 0x7FFFFFFF: continue
                calls.clear(); e.s16(0, k); e.er[1] = v & 0xFFFFFFFF; e.call(SET); e.s16(0, k); e.call(VALUE); got = e.g32(0); got -= (got >> 31) << 32 if s.signed else 0
                if got != want or not calls or calls[-1][0] != ev: print('screen %02X setting %d: %d is past the limit: got %d, events %s' % (i, k, v, got, calls)); bad += 1
    print('%d lists, %d settings, %d values set and read back, %s' % (len(seen), total, done, '%d WRONG' % bad if bad else 'all as in the lists')); return bad


if __name__ == '__main__':
    img = open(sys.argv[1], 'rb').read()
    if '--check' in sys.argv: sys.exit(bool(check(img)))
    one = [int(a, 16) for a in sys.argv[2:] if not a.startswith('-')]
    for i, fl, h, p, d, up in screens(img):
        if one and i not in one: continue
        L = settings(img, p) if p else []; print('%02X  flags %04X  handler %06X  display %06X  EXIT to %04X  %s' % (i, fl & 0xFFFF, h, d, up, 'no list' if p is None else '%d settings at %06X%s' % (len(L), p, ' (the default list)' if p == DEFAULT else '')))
        if one:
            for k, s in enumerate(L): print('  %2d  %s' % (k, s.text()))
