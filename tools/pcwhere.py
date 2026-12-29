"""Where is the CPU standing? Names a sampled PC and finds the callers in a piece of the stack.

usage: python -I tools/pcwhere.py image.bin PC [STACKHEX]                (hex; image = the 786432-byte OS image that runs)
       python -I tools/pcwhere.py image.bin --frame HEX                  (first bytes an interrupt saved + the stack after it; stops at the first '?' = not known)
Interrupt frame on this unit (SYSCR = 0x31, EXR in use): EXR, reserved, CCR, PC (3 bytes). Then the stack goes on.
A stack word pair counts as a caller only when a call instruction stands right before that address (old values can stay
on the stack, so read the list as "probably").
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
BASE = 0x100000
KNOWN = [(0x109886, 0x1098AB, 'A: DSP busy wait with a limit'), (0x10985A, 0x109886, 'DSP write: before the busy wait'),
         (0x1089CE, 0x1089D8, 'C: DSP busy wait, NO limit (0x1089C6)'), (0x108A92, 0x108A98, 'C: DSP busy wait, NO limit (pair write)'),
         (0x108B36, 0x108B3C, 'C: DSP busy wait, NO limit (pair write, end)'), (0x108B9C, 0x108BA2, 'C: DSP busy wait, NO limit (delay RAM write)'),
         (0x108760, 0x10985A, 'Roland DSP port code'), (0x14193E, 0x1419FC, 'B: stream service loop'),
         (0x120C30, 0x120F80, 'disk service'), (0x137B66, 0x137E08, 'bank switch: wait / state routines'),
         (0x1221A6, 0x122210, 'disk service: read the bank'), (0x122B26, 0x122B68, 'disk read, one try'), (0x104640, 0x1046C0, 'read clusters'),
         (0x1417CA, 0x141800, 'clock read (1417CA)'), (0x13F2F0, 0x13F39A, 'key dispatcher')]


def main(argv):
    img = open(argv[0], 'rb').read()
    if len(img) == 0xC0008: img = img[8:]                    # SP808.PRG
    import build_v10 as bm
    ver = int.from_bytes(img[0x0E:0x10], 'big')
    if ver != bm.VERSION: print('WARNING: image %d, labels %d: names in our code are wrong' % (ver, bm.VERSION))
    labs = sorted((v, k) for k, v in bm.build()[1].items() if isinstance(v, int) and BASE <= v < BASE + len(img))

    def name(pc):
        for lo, hi, n in KNOWN:
            if lo <= pc < hi: return n
        if pc < 0x40000 or 0x400000 <= pc: return 'boot ROM / outside the OS'
        near = [(v, k) for v, k in labs if v <= pc and not k.rstrip('0123456789').endswith('_')]
        if near and pc >= 0x160000: return 'ours: %s + 0x%X' % (near[-1][1], pc - near[-1][0])
        return 'Roland code'

    def is_call(ret):
        o = ret - BASE
        if ret & 1 or not 4 <= o < len(img): return None
        w = img[o - 4:o]
        if w[0] == 0x5E: return int.from_bytes(w[1:4], 'big')                              # jsr @aa:24
        if w[0] == 0x5C and w[1] == 0: return ret + int.from_bytes(w[2:4], 'big', signed=True)   # bsr d:16
        if w[2] == 0x55: return ret + int.from_bytes(w[3:4], 'big', signed=True)             # bsr d:8
        if w[2] == 0x5D: return -1                                                          # jsr @ern
        return None

    if argv[1] == '--frame': raw = bytes.fromhex(argv[2].split('?')[0]); pc = int.from_bytes(raw[3:6], 'big'); st = raw[6:]
    else: pc = int(argv[1], 16); st = bytes.fromhex(argv[2]) if len(argv) > 2 else b''
    print('PC %06X  %s' % (pc, name(pc)))
    for i in range(0, len(st) - 3, 2):
        r = int.from_bytes(st[i:i + 4], 'big') & 0xFFFFFF; t = is_call(r)
        if t is not None: print('  +%02X called from %06X  %-38s%s' % (i, r, name(r), '' if t < 0 else ' -> %06X %s' % (t, name(t))))


if __name__ == '__main__': main(sys.argv[1:])
