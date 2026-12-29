"""CF / SD adapters: Roland's own FORMAT DISK on an empty card in the emulator, then a cold start (fresh RAM, same card):
does the OS disk check accept the card, or offer to format it? The 2026-12-26 report: SD adapter SD35VC0, Rosetta 1.99,
records and plays, after a power cycle "asks to format disk".
State byte: 0 = no disk, 1 = not formatted (the screen offers FORMAT), 2 = OK.
usage: python -I tools/test_cf_format.py os_image.bin [...]"""
import concurrent.futures as cf, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ide_model, test_cf
CHECK, STATE = 0x10570C, 0x40F937


class Sparse:
    """a card of any size: only written sectors take memory"""
    def __init__(self, sectors): self.n, self.d = sectors, {}
    def __len__(self): return self.n * 512
    def listed(self): t = self[0:512]; return sum(any(t[0x1CA + 16 * i:0x1CE + 16 * i]) for i in range(4))
    def __getitem__(self, s): return b''.join(self.d.get(i, bytes(512)) for i in range(s.start // 512, s.stop // 512))
    def __setitem__(self, s, v):
        for k in range(len(v) // 512): self.d[s.start // 512 + k] = bytes(v[512 * k:512 * k + 512])


class Card(ide_model.CFCard):
    """bad_first = the first n sector reads after power-on fail: 'abort' (ERR bit) or 'zeros' (reads as empty).
    Not ready yet, but no error: 'id0' / 'id1mb' / 'idchs' = the first n IDENTIFYs give zeros / 1 MB / no LBA and a wrong
    geometry; 'reset' = sectors read as empty until the card has been reset n times.
    An adapter that hands out its old ID block instead of the sector, without an error (tester's CARD LOG 2026-12-27: 5A..AD):
    'olddtc' = whenever the ROM's interrupt + DTC read is used, 'oldmix' = the same for the first n reads only,
    'oldall' = whoever reads. The old block until ...: 'uneject' = EDh came after the last reset, 'unmedia' = DAh or EDh did,
    'uninit' = an init (IDENTIFY) without a reset right before it, 'untime' = n reads later, 'unplain' = no E1 / EC came after
    the last reset, 'un40' 'un91' 'unC4' 'unE7' 'un70' = that command came, 'unmany' = a read of several sectors, 'unactive' = a FAT16 / 32 partition is
    marked active at a reset (FC1307A) or a sector was written, 'unwrite' = a sector was written (WAKE's one write), 'unwinit' = a sector was written and an init came after it, 'unw0' = sector 0 was written (RETAB)"""
    def __init__(self, img, bad_first=0, how='abort'):
        self.bad, self.how = bad_first, how
        super().__init__(img, ide_model.PROFILES['generic-2gb'])
        self.cyls = min(16383, self.sectors // (16 * 63))
    def reset(self):
        self.healed = self.tired = False; self.ids = 0
        if self.how[:3] == 'unt' and self.how != 'untime':              # 'unt:06,07' = FC1307A: these types in entry 1 are the bug
            t = self.img[0:512]; self.healed = t[510:] == b'\x55\xaa' and '%02x' % t[0x1C2] not in self.how
        if self.how == 'unactive':
            t = self.img[0:512]; self.healed = t[510:] == b'\x55\xaa' and any(t[0x1BE + 16 * i] == 0x80 and t[0x1C2 + 16 * i] in (4, 6, 0x0B, 0x0C, 0x0E) for i in range(4))
        if getattr(self, 'lba_ok', 0) and self.how == 'reset' and self.bad: self.bad -= 1
        self.lba_ok = 1; super().reset()
    def identify(self):
        d = bytearray(super().identify())
        if self.how[:2] != 'id' or not self.bad: return bytes(d)
        self.bad -= 1
        if self.how == 'id0': return bytes(512)
        if self.how == 'id1mb': d[2:4] = b'\x02\x00'
        else: d[98:100] = b'\x00\x00'; d[6] = 4; d[12] = 32
        return bytes(d)
    def command(self, c):
        if self.how == 'unwinit':
            if c == 0x30: self.tired = True
            if c == 0xE1 and self.tired: self.healed = True
        if self.how[:2] == 'un':
            self.ids += c == 0xEC
            if {'uneject': c == 0xED, 'unmedia': c in (0xED, 0xDA), 'uninit': self.ids > 1, 'untime': False, 'unwrite': c == 0x30, 'unwinit': False, 'unw0': c == 0x30 and self.lba() == 0, 'unactive': c == 0x30, 'unt': c == 0x30,
                'unmany': c == 0x20 and self.nsec() > 1, 'unplain': False}.get('unt' if self.how[:4] == 'unt:' else self.how, '%02X' % c == self.how[2:]): self.healed = True
            if self.how == 'unplain': self.healed = not self.tired; self.tired |= c in (0xE1, 0xEC); self.healed &= not self.tired
            super().command(c)
            if c in (0x20, 0xC4) and self.buf and not self.healed:
                if self.how == 'untime':
                    self.bad -= 1
                    if self.bad < 0: return
                d = bytearray(self.identify())
                if self.how[:3] != 'unt' and self.how[:3] != 'unw' or self.how == 'untime': d[0:2] = b'\x5a\x04'; d[510] = 0xDD
                self.buf = bytes(d) * (len(self.buf) // 512)
            return
        if self.how[:3] == 'old':
            super().command(c)
            if c == 0x20 and self.buf and (self.how == 'oldall' or not self.nien and (self.how == 'olddtc' or self.bad)):
                self.bad -= self.how == 'oldmix'; d = bytearray(self.identify()); d[0:2] = b'\x5a\x04'; d[510] = 0xAD
                self.buf = bytes(d) * (len(self.buf) // 512)
            return
        if self.how[:2] == 'id': super().command(c); return
        if self.how == 'reset':
            super().command(c)
            if c == 0x20 and self.bad: self.buf = bytes(len(self.buf))
            return
        big = self.how == 'big'                                          # 'big': only reads of many sectors fail
        if c == 0x20 and self.bad and (not big or self.nsec() > 1):
            self.bad -= 1
            if self.how in ('abort', 'big'): self.log.append((c, self.lba(), self.nsec())); self.abort(); return
            super().command(c); self.buf = bytes(len(self.buf)); return
        super().command(c)


def mark(img, parts, bits=0x80):
    """a copy of the card with the PC's marks: FAT entry 1 without its clean (80h) / no error (40h) bit, boot sector byte 25h = 1"""
    c = Sparse(img.n); c.d = dict(img.d); t = c[0:512]
    for i in parts:
        lba = int.from_bytes(t[0x1C6 + 16 * i:0x1CA + 16 * i], 'little'); b = bytearray(c[lba * 512:lba * 512 + 512])
        for k in range(b[16]):
            a = (lba + int.from_bytes(b[14:16], 'little') + k * int.from_bytes(b[22:24], 'little')) * 512
            s = bytearray(c[a:a + 512]); assert s[:4] == b'\xf8\xff\xff\xff'; s[3] &= ~bits & 0xFF; c[a:a + 512] = bytes(s)
        b[0x25] = 1; c[lba * 512:lba * 512 + 512] = bytes(b)
    return c


def boot(image, card):
    i = image.index(bytes.fromhex('79050bb8'), 0x5000, 0x7000)           # 0x106152 (1.05): the OS polls the drive 3000 times with
    image = image[:i] + bytes.fromhex('79057fff') + image[i + 4:]        # a delay between; delays cost no emulated time
    e, _ = test_cf.make(image, bytes(512), 'generic-2gb', swap=True); e.card = card; return e


def check(e):
    try: e.call(CHECK, limit=30_000_000); return e.rb(STATE), e.rw(0x40101E)
    except RuntimeError as x: return 'STOPPED %s' % x, e.rw(0x40101E)


def fmt(a):                                                             # Roland's format on an empty card
    path, gb = a
    image = open(path, 'rb').read(); img = Sparse(int(gb * 1e9) // 512)
    e = boot(image, Card(img)); first = check(e)
    big = image[0x482C8:0x482CA] == b'\xf0\x01'                        # the size the format screen asks for: v2.10 1 GB, Roland 512 MB
    e.s8(8, 0); e.er[0] = e.er[0] & 0xFFFF00FF | big << 8              # r0l = drive 0, r0h = 1 GB partitions
    e.call(0x105BA8, limit=60_000_000); f = e.g16(0); e.call(test_cf.IDLE, limit=5_000_000)
    return img, 'blank %s  format %s  warm %s' % (first, f, check(e))


def cold(a):
    path, img, bad, how = a
    image = open(path, 'rb').read(); ex = 1001 <= int.from_bytes(image[0x0E:0x10], 'big') < 1050
    global CHECK, STATE
    CHECK, STATE = (0x105420, 0x40FA8B) if ex else (0x10570C, 0x40F937)
    e = boot(image, Card(img, bad, how)); r = check(e); n = e.rb(STATE - 1)
    def current():                                                     # the partition the OS works on, 1-4
        i = e.rb(0x40FA8C if ex else 0x40F938); return (e.rb((0x40F57A if ex else 0x40F426) + 36 * i) >> 4) + 1 if i < 4 else None
    cur = current(); return r, n, cur, check(e), current()


BAD = ((0, ''), (1, 'abort'), (2, 'abort'), (6, 'abort'), (1, 'zeros'), (3, 'zeros'), (3, 'abort'), (1, 'big'), (3, 'big'), (4, 'big'), (60, 'big'), (60, 'abort'),
       (1, 'id0'), (1, 'id1mb'), (1, 'idchs'), (2, 'idchs'), (99, 'id0'), (2, 'reset'), (3, 'reset'), (1, 'olddtc'), (3, 'oldmix'), (1, 'oldall'), (5, 'untime'), (1, 'unplain'), (1, 'un91'), (1, 'un40'), (1, 'unC4'), (1, 'unmany'), (1, 'unE7'), (1, 'un70'), (1, 'unwrite'), (1, 'unwinit'), (1, 'unw0'))


def want(gb, bad, how):                                                # state, partition: a good card is never offered FORMAT
    if gb == 'empty' or how in ('oldall', 'unwinit'): return 1, None       # 'unwinit': v2.09 only, the real adapter is not like that
    if how in ('big', 'abort') and bad == 60 or (bad, how) == (99, 'id0'): return 0, None
    return 2, 1


if __name__ == '__main__':                                             # first image = the OS that formats (1.05 / Rosetta)
    fails = 0
    with cf.ProcessPoolExecutor(8) as ex:
        sizes = (0.1, 0.5, 2, 4, 8, 32)
        cards = dict(zip(sizes, ex.map(fmt, [(sys.argv[1], gb) for gb in sizes])))
        for gb, (img, txt) in cards.items(): print('%5.1f GB: %s' % (gb, txt), flush=True)
        jobs = [(p, gb, bad, how) for p in sys.argv[1:] for gb, bad, how in
                [(gb, 0, '') for gb in sizes] + [(0.5, 60, 'big'), (4, 60, 'big')] + [(2, b, h) for b, h in BAD[1:]] + [('empty', 0, ''), ('m1', 0, ''), ('m123', 0, ''), ('m1234', 0, ''), ('merr', 0, '')]]
        cards['empty'] = (Sparse(4_000_000), '')
        for k, p, b in (('m1', (0,), 0x80), ('m123', (0, 1, 2), 0x80), ('m1234', range(4), 0x80), ('merr', range(4), 0xC0)):
            cards[k] = (mark(cards[8][0], p, b), '')
        for (p, gb, bad, how), (r, n, cur, again, cur2) in zip(jobs, ex.map(cold, [(p, cards[gb][0], b, h) for p, gb, b, h in jobs])):
            w = want(gb, bad, how); good = r[0] == w[0] and (w[0] != 2 or cur == w[1] and n == cards[gb][0].listed()); fails += not good
            print('%-4s %-22s %5s GB, first %2d %-5s: COLD state %s, partitions %d, works on %s | again %s, on %s' % (
                'OK' if good else 'FAIL', os.path.basename(p), gb, bad, how, r, n, cur, again, cur2), flush=True)
    print('ALL OK' if not fails else '%d FAILED' % fails); sys.exit(1 if fails else 0)
