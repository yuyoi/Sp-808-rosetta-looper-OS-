"""What a looper take records (v2.35). While sampling, Roland puts every pad that starts on the REC bus (0x14E706 / 0x135ED8: so pads can be resampled).
Our loops are pads, so every new layer had the older ones in it. In a looper take they stay on the MIX bus now; a normal pad take still resamples.
Roland's own code (0x13659A sampling on, 0x14E85E pad channel setup, 0x136534 sampling off) runs; read is Roland's own mixer table, output of channel A-D and the input.

usage: python -I tools/test_loop_bus.py image_raw.bin"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mixmap, build_v10 as bm

ON, OFF, PAD_SETUP, KIND_PAD, KIND_REL = 0x13659A, 0x136534, 0x14E85E, 8, 9
bus = lambda e, g: e.rw(0x422018 + 0x2A * g + 38)


def main(path):
    image = open(path, 'rb').read(); fails = []; stock = image[bm.PADBUS_SITE - 0x100000] != 0x5E
    def check(ok, text): print(('  ok   ' if ok else '  FAIL ') + text); ok or fails.append(text)
    def machine(looper):
        e = mixmap.make_emu(image); e.ww(0x422018 + 38, 0)
        e.stubs[0x1417CA] = lambda e: e.s32(0, 1000)             # the ms clock (it waits for the timer)
        e.wb(bm.LOOPTAKE, looper); return e
    def go(e, a, **r):
        for k, v in r.items(): e.er[int(k[1])] = v
        e.steps = 0; e.call(a, limit=2_000_000)
    def pad(e, ch, kind=KIND_PAD): go(e, PAD_SETUP, r0=0x00010500 | ch, r1=kind)
    for looper in (0, 1):
        name = 'a looper take' if looper else 'a normal pad take'; want = int(not looper or stock)
        e = machine(looper); go(e, OFF); go(e, ON)
        check(bus(e, 4) == 1, '%s: the input goes to the REC bus' % name)
        for kind in (KIND_PAD, KIND_REL):
            for ch in range(3): pad(e, ch, kind)
            got = [bus(e, g) for g in range(3)]; check(got == [want] * 3, '%s: pads that start (kind %d) are on the %s bus (%s)' % (name, kind, 'REC' if want else 'MIX', got))
        go(e, OFF)
        for ch in range(3): pad(e, ch)
        check([bus(e, g) for g in range(5)] == [0] * 5, '%s, after it: everything on the MIX bus' % name)
    e = machine(1); go(e, ON); keep = [0x01010101 * i for i in range(1, 7)]
    if not stock:
        lab = 0x100000 | int.from_bytes(image[bm.PADBUS_SITE - 0x100000 + 1:bm.PADBUS_SITE - 0x100000 + 4], 'big')
        for i, v in enumerate(keep): e.er[i + 1] = v
        e.call(lab); check(e.er[1:7] == keep, 'the hook keeps every register')
    print('FAILED: %d' % len(fails) if fails else 'all OK'); return len(fails)


if __name__ == '__main__': sys.exit(main(sys.argv[1]))
