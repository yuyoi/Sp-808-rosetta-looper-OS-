"""Partition rows in the System Edit Menu of Roland's stock OSes (cf_menu.py), in the H8S emulator: Roland's own menu and eject screen code runs, only the
drive, the screen output and the song save are Python.     usage: python -I tools/test_cf_menu.py sp808_v1050_raw.bin sp808ex_v1001_raw.bin"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_menu, cf_patch
from h8emu import Emu

# per OS: menu handler, list code (events / drawing), eject screen + its popup, key word, cursor, record pointer, and what is replaced
K = {1050: dict(handler=0x12C25C, native=[(0x12C25C, 0x12C2F0), (0x13FDAE, 0x13FFD8), (0x1484A6, 0x1485DE), (0x148496, 0x1484A6)], draw=0x13FE56, key=0x4278BA, cur=0x427902, rec=0x4278F6,
                screen=0x16730A, send=0x13F120, ej=0x1484E4, cb=0x1484A6, strlen=0x14FC94, load=0x14807E, conf=0x43B3F3,
                quiet=[0x148106, 0x13F2DA, 0x4003D4, 0x13F2C2, 0x14D078, 0x13089C, 0x137D9E], text=0x13177C, ask=0x1330CE, eject=0x14841A),
     1001: dict(handler=0x132C06, native=[(0x132C06, 0x132C8C), (0x14725A, 0x14749F), (0x14F906, 0x14F94C), (0x14F94C, 0x14FA4A)], draw=0x147300, key=0x427C38, cur=0x427C80, rec=0x427C74,
                screen=0x178C26, send=0x1465CE, ej=0x14F94C, cb=0x14F912, strlen=0x15732A, load=0x14F43C, conf=0x43B7C7,
                quiet=[0x14F4CC, 0x146772, 0x4003D4, 0x14675A, 0x15423E, 0x1376F8, 0x13F2B2], text=0x138560, ask=0x139E1A, eject=0x14F87A)}
bad = 0


def check(ok, *t):
    global bad; bad += not ok; print('OK  ' if ok else 'FAIL', *t)


def cstr(e, a):
    s = b''
    while e.rb(a): s += bytes([e.rb(a)]); a += 1
    return s.decode('latin1')


def run(path):
    raw = open(path, 'rb').read(); ver = cf_patch.version(raw); img, name, old, new = cf_patch.stock(raw); o, k = cf_menu.OS[ver], K[ver]; first = o['rows'] + 1
    print('==', name, '->', new); e = Emu(img); e.code_lo, e.code_hi = cf_menu.BASE, cf_menu.BASE + cf_menu.ROOM; e.native = k['native']; calls = []
    log = lambda n, f=None: lambda e: (calls.append((n, e.g16(0))), f and f(e))
    for a in k['quiet']: e.stubs[a] = lambda e: e.set16(0, 0)
    e.stubs[k['send']] = lambda e: e.native and calls.append(('send', e.g16(0)))
    e.stubs[o['goto']] = log('goto', lambda e: e.set16(0, 1)); e.stubs[o['popup']] = lambda e: calls.append(('popup', [cstr(e, e.rl(e.g32(0) + 12 + 8 * i)) for i in range(4) if all(e.rw(e.g32(0) + 8 + 8 * j) != 0xF800 for j in range(i + 1))]))
    e.stubs[k['ask']] = lambda e: calls.append(('ask', e.g16(0), e.g32(1))); e.stubs[k['text']] = log('text'); e.stubs[k['load']] = log('go on'); e.stubs[k['eject']] = log('EJECT')
    e.stubs[o['save']] = log('save', lambda e: psel.append(e.rw(cf_menu.PSEL))); e.stubs[o['wait']] = log('wait'); e.stubs[o['off']] = log('off'); e.stubs[o['forget']] = log('forget')
    after = [1]; psel = []; e.stubs[o['mount']] = log('mount', lambda e: (psel.append(e.rw(cf_menu.PSEL)), e.wb(o['disk'], after[0])))
    e.wl(k['rec'], k['screen'])
    # the list as Roland draws it
    lines = []
    for a in (0x400410, 0x400418, 0x40042C, 0x400434, 0x40043C): e.stubs[a] = lambda e: None
    e.stubs[0x400414] = lambda e: e.set16(0, 0); e.stubs[0x400440] = lambda e: lines.append(cstr(e, e.g32(0))); e.stubs[k['strlen']] = lambda e: e.set16(0, len(cstr(e, e.g32(0))))
    e.set16(0, 0); e.call(k['native'][1][0]); check(e.rb(k['cur'] + 1) == first + 3, 'menu has', e.rb(k['cur'] + 1) + 1, 'rows')
    e.set16(0, 2); e.call(k['draw']); check(lines[-5:] == cf_menu.ROW_TEXT and len(lines) == o['rows'] + 5, 'drawn:', lines)
    widest = max(len(x) for x in lines[:-5]); check(all(len(x) <= widest for x in lines[-5:]), 'not wider than Roland\'s widest row (%d)' % widest)

    def state(now=1, cnt=4, typ=0, disk=2, conf=1, loaded=0x80, flags=0):
        e.wb(cf_menu.PNOW, now); e.wb(cf_menu.PCNT, cnt); e.wb(cf_menu.TYPE, typ); e.wb(o['disk'], disk); e.wb(k['conf'], conf); e.ww(o['state'], 0x0100 | loaded | flags)
        e.ww(cf_menu.ARM, 0); e.ww(cf_menu.PEND, 0); e.ww(cf_menu.PSEL, 0); del calls[:], psel[:]

    def choose(row):                                     # ENTER on a row: Roland's list code, then the event it sends to the handler
        e.wb(k['cur'], row); e.ww(k['key'], 0xB1); e.set16(0, 9); e.call(k['native'][1][0])
        if ('send', 0x14) in calls: calls.remove(('send', 0x14)); e.set16(0, 0x14); r6 = e.er[6] = 0x12345678; keep = e.er[2:7]; e.call(k['handler']); check(e.er[2:6] == keep[:4] and e.g16(6) == r6 & 0xFFFF, 'registers kept, stack level %X' % e.er[7])
    e.stubs[0x12C232] = e.stubs[0x132BDC] = lambda e: None
    # Roland's rows do what they did in the untouched OS
    clean = Emu(raw[:0xC0000]); clean.native = k['native']; clean.code_lo = clean.code_hi = 0; clean.stubs = e.stubs
    e.wb(0x426BFC, 1); e.wb(0x426BE0, 1); same = True
    for row in range(o['rows']):
        res = []
        for em in (clean, e):
            del calls[:]; em.wl(k['rec'], k['screen']); em.wb(0x426BFC, 1); em.wb(0x426BE0, 1); em.wb(k['cur'], row); em.ww(k['key'], 0xB1); em.set16(0, 9); em.call(k['native'][1][0])
            if ('send', 0x14) in calls: em.set16(0, 0x14); em.call(k['handler'])
            res.append(list(calls))
        same &= res[0] == res[1] and bool(res[0])
    check(same, "Roland's own %d rows open the same screens as before" % o['rows'])
    # refused
    for name, row, kw, text in (('open already', 0, {}, 'Already Open.'), ('card has 2', 2, dict(cnt=2), 'Not on this Card.'), ('a Zip', 1, dict(typ=1), "Can't Execute."), ('no disk', 1, dict(disk=0), 'No Disk is Open.'),
                                ('disk not loaded', 1, dict(loaded=0), 'No Disk is Open.')):
        state(**kw); choose(first - 1 + row); check(len(calls) == 1 and calls[0][0] == 'popup' and calls[0][1][0] == text and e.rw(cf_menu.ARM) == 0, 'refused, %s:' % name, calls)
    state(); e.stubs[o['goto']] = log('goto', lambda e: e.set16(0, 0)); choose(first); check(e.rw(cf_menu.ARM) == 0, 'the OS is busy: nothing stays under way'); e.stubs[o['goto']] = log('goto', lambda e: e.set16(0, 1))
    # chosen: the eject screen, its question, its last step
    for conf in (1, 0):
        for n in (2, 3, 4):
            state(conf=conf); choose(first - 1 + n - 1); ok = calls == [('goto', 2)]; del calls[:]
            e.set16(0, 2); e.call(k['ej']); ok &= not calls and e.rw(o['flag']) == 1 and e.rw(cf_menu.ARM) == 0        # it waits for the answer
            e.set16(0, 5); e.call(k['ej']); ok &= [c[0] for c in calls] == ['text']; del calls[:]
            e.set16(0, 9); e.ww(k['key'], 0xB1); e.call(k['ej']); ok &= [c[0] for c in calls] == ['ask'] and calls[0][2] == k['cb']; del calls[:]
            e.set16(0, 6); e.call(k['cb']); ok &= [c[0] for c in calls] == ['save', 'wait', 'off', 'forget', 'mount', 'go on'] and calls[0][1] == 1 and psel == [0, 0xB100 | n - 1]
            ok &= e.rw(o['state']) == 0 and e.rw(cf_menu.PEND) == 0 and e.rb(k['conf']) == conf
            check(ok, 'SongSave Confirm %d, partition %d: asks, saves, opens it' % (conf, n), ['%04X' % x for x in psel])
    # Change the Card?: asks, saves, closes, waits for YES (NO does nothing), and only then looks for a drive, from the start
    e.stubs[0x4003D4] = log('clear'); e.stubs[o['yesno']] = lambda e: (calls.append(('key', keys[0], e.rb(0x401001))), e.set16(0, keys.pop(0)))
    for conf, cnt, now in ((1, 4, 1), (0, 1, 1), (1, 0, 0)):
        keys = [0, 0, 1]; state(conf=conf, cnt=cnt, now=now); e.wb(0x401001, 1); choose(first - 1 + 4); ok = calls == [('goto', 2)]; del calls[:], lines[:]
        e.set16(0, 2); e.call(k['ej']); ok &= not calls and e.rw(o['flag']) == 1; e.set16(0, 9); e.ww(k['key'], 0xB1); e.call(k['ej']); ok &= [c[0] for c in calls if c[0] != 'clear'] == ['ask']; del calls[:]
        e.set16(0, 6); e.call(k['cb']); names = [c[0] for c in calls]
        ok &= names == ['save', 'wait', 'off', 'forget', 'clear', 'key', 'key', 'key', 'clear', 'mount', 'go on'] and psel == [0, 0xB100] and all(c[2] for c in calls if c[0] == 'key') and e.rb(0x401001) == 0 and e.rw(cf_menu.PEND) == 0
        check(ok and lines == ['TAKE THE CARD OUT', 'PUT THE NEW ONE IN', 'THEN PRESS YES'], 'change the card, SongSave Confirm %d, card with %d partitions:' % (conf, cnt), names if not ok else 'saves, closes, waits for YES')
    for name, kw, text in (('a Zip', dict(typ=1), "Can't Execute."), ('no disk', dict(disk=0), 'No Disk is Open.')):
        state(**kw); choose(first - 1 + 4); check(calls[0][0] == 'popup' and calls[0][1][0] == text and e.rw(cf_menu.ARM) == 0, 'change the card refused, %s' % name)
    e.stubs[0x4003D4] = lambda e: e.set16(0, 0); e.wb(0x401001, 0)
    # cancelled, then a real eject
    state(); choose(first); e.set16(0, 2); e.call(k['ej']); check(e.rw(cf_menu.PEND) == 0x5201, 'on show for partition 2, then left')
    del calls[:]; e.set16(0, 2); e.call(k['ej']); e.set16(0, 6); e.call(k['cb']); check([c[0] for c in calls][:2] == ['save', 'EJECT'] and 'mount' not in [c[0] for c in calls], 'a later eject ejects', calls)
    state(conf=0); e.set16(0, 2); e.call(k['ej']); check([c[0] for c in calls] == ['ask'] and e.rw(o['flag']) == 0, 'a real eject with SongSave Confirm off asks nothing, as before')
    # files are made only on a partition without a song, and only if its whole directory could be read
    root, err = {}, [0]
    def read(e):
        n = e.g32(0); d = root.get(n, bytes(512)); q = e.rl(e.er[7]) & 0xFFFFFF; calls.append(('read', n))
        for i in range(512): e.wb(q + i, d[i])
        e.wb(0x401000, 0); e.ww(0x40101E, 0x10 if n == err[0] else 0)
    ent = lambda n, a=0x20: n.ljust(11).encode() + bytes([a]) + bytes(20); lab = ent('SP-808TS25E', 8); e.stubs[0x4003A8] = read; after[0] = 2
    def make(e):                                         # its end pops what its start pushed
        calls.append(('make', e.g16(5), e.g8(8 + (4 if ver == 1050 else 6))))
        for n in reversed(o['make_push']): e.er[n] = e.pop32()
    e.stubs[o['make']] = make; e.wl(o['entry'] + 22, 1000); e.wl(o['entry'] + 28, 1032); jmp = o['make']
    for name, dirs, unread, want in (('empty', {1000: lab}, 0, 1), ('a song list', {1000: lab + ent('SONGLISTVS2')}, 0, 0), ('a song far down', {1000: lab, 1031: bytes(480) + ent('SONG0003VS2', 0x10)}, 0, 0),
                                     ('one sector unreadable', {1000: lab}, 1007, 0)):
        root.clear(); root.update({a: d.ljust(512, b'\0') for a, d in dirs.items()}); err[0] = unread; state(); e.ww(cf_menu.PEND, 0x5201); regs = [0x11110000 + i for i in range(7)]; e.er[:7] = regs; e.set16(0, 6); e.call(k['cb'])
        mk = [c for c in calls if c[0] == 'make']; check(mk == [('make', 0, 0)] * want and e.er[4:6] == regs[4:6] and e.er[7] == 0x43F000, name, '->', 'files made' if mk else 'nothing written', '| sectors read', sum(c[0] == 'read' for c in calls))
    check(not e.odd, 'odd word/long accesses:', sorted(e.odd) or 'none')
    if ver in OLD: check(img[:0xB8000] != raw[:0xB8000] and cf_patch.version(img) == new and img[:32] == img[-32:], 'version', new, 'in both places')


OLD = (1050, 1001)
if __name__ == '__main__':
    for p in sys.argv[1:]: run(p)
    print('ALL OK' if not bad else '%d FAILED' % bad); sys.exit(bad != 0)
