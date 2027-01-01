"""v2.46: a song whose pads were never given a pan (pan 0 and FX send 0) plays them in the middle. Roland's own code runs: "send all seven strips to the mixer"
(0x1357CC, after a song load) and "a pad plays on channel n" (0x135806 for strip 5); only the writes to the DSP are logged instead.
usage: python -I tools/test_padpan.py work/build_v246/sp808_v10.bin"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h8emu
STRIPS, ALL, APPLY, LEVEL_PAN, PLAYS, MIX = 0x426DDE, 0x1357CC, 0x135806, 0x120790, 0x43B627, 0x422018


def strip(level, pan, fx, aux=0): return bytes([0x12, 0x34, level, 4, level, pan, 1, aux, 1, fx, 0x12, 0x40, 0x12, 0x40, 0, 4, 0x40, 0])


def load(image, pads, tracks=(64, 64, 64, 64), playing=0):
    """the strips as a song load leaves them -> (RAM afterwards, {channel: pan sent for it})"""
    e = h8emu.Emu(image); sent = {}; e.native += [(ALL, 0x1357CC + 0x3A), (APPLY, 0x1358E8), (0x1358E8, 0x135910), (0x13593E, 0x135A44), (0x14E476, 0x14E492), (0x14E83A, 0x14E85E)]
    e.stubs[LEVEL_PAN] = lambda e: sent.__setitem__(e.er[0] & 0xFFFF, e.er[1] & 0xFFFF)
    for a in (0x1207D6, 0x135B10, 0x135910, 0x1384BC, 0x1361FE, 0x1360FE, 0x120946, 0x135ED8, 0x11F2AE, 0x14E706, 0x10088A, 0x135BB8, 0x135C66, 0x135CAA, 0x135D0A, 0x135D4E, 0x135D9A, 0x135E4C, 0x135ED8, 0x135B10): e.stubs[a] = lambda e: None
    song = b''.join(strip(100, p, 80) for p in tracks) + strip(100, 64, 80) + strip(96, *pads) + strip(127, 64, 80, 100)
    for i, b in enumerate(song): e.wb(STRIPS + i, b)
    e.wb(PLAYS, playing)
    for n in range(4): e.wb(0x43B629 + n, 127); e.wb(0x43B645 + n, 0)
    e.ww(0x43B654, 1)
    e.er[4], e.er[5] = 0x11112222, 0x33334444; e.call(ALL, limit=3_000_000)
    return song, bytes(e.rb(STRIPS + i) for i in range(len(song))), sent, (e.er[4], e.er[5]) == (0x11112222, 0x33334444), e


def main(path):
    image = open(path, 'rb').read(); bad = 0
    def ok(c, t):
        nonlocal bad
        bad += not c; print('OK  ' if c else 'FAIL', t)
    for name, pads, want in (('pan 0, FX 0 (never set)', (0, 0), 64), ('a normal song, pan 64, FX 80', (64, 80), 64), ('pan 0 with an FX send: chosen by hand', (0, 80), 0), ('pan 1, FX 0', (1, 0), 1),
                             ('hard right', (127, 0), 127), ('pan 64, FX 0', (64, 0), 64)):
        song, ram, sent, regs, e = load(image, pads)
        exp = bytearray(song); exp[90 + 5] = want
        for k in range(7): exp[18 * k:18 * k + 2] = b'\x1f\xff'
        ok(ram == bytes(exp), '%s: pads at %d, no other byte of the seven strips changed' % (name, ram[95])); ok(regs, '%s: registers back' % name)
        ok(all(sent.get(n) == 64 for n in range(4)), '%s: the tracks stay in the middle %s' % (name, sent))
        for n in range(4):                                  # a pad plays on channel n
            sent.clear(); e.wb(PLAYS, 1 << n); e.er[0] = 5; e.er[0] |= 0x1000 << 16; e.call(APPLY, limit=1_000_000)
            ok(sent == {n: want}, '%s: a pad on channel %d is sent pan %d %s' % (name, n, want, sent))
    _, ram, sent, _, _ = load(image, (0, 0), playing=15); ok(sent and set(sent.values()) == {64}, 'pads playing on all channels while the song is set up: %s' % sent)
    _, ram, sent, _, _ = load(image, (64, 80), tracks=(0, 127, 1, 64)); ok([sent.get(n) for n in range(4)] == [0, 127, 1, 64], 'track pans are never touched, a track hard left stays there')
    print('ALL OK' if not bad else '%d FAILED' % bad); assert not bad


if __name__ == '__main__': main(sys.argv[1])
