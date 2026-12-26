"""CF beta: let Roland's SP-808 OS run on a plain ATA drive (a CF card on an IDE adapter) instead of the Iomega Zip.
Works on stock OS 1.05, stock SP-808EX OS 1.001 and Rosetta OS images (call sites are found by pattern).

Why it is needed (found in the emulator with ide_model.CFCard, see NOTES.md):
  The boot ROM's IDE driver already handles ATA: it detects a CF card (type 0 at 0x401014), reads its IDENTIFY and
  reads / writes its sectors. The OS disk check accepts an SP-808 image on it. But the OS also calls two boot ROM
  services that only exist for the Zip (ATAPI) and send an ATAPI PACKET whatever the drive is:
    0x4005A0  MODE SELECT (ROM 0x29C8), in every disk check (1.05: 0x105810, EX: 0x105524)
    0x4003BC  Iomega vendor command 0x0D (ROM 0x279E), twice, after many disk operations (1.05: 0x14840E/14)
  A CF card rejects the PACKET, the driver waits ~1M loops for an interrupt that never comes (about a second each on
  hardware), then leaves error 0002 in 0x40101E and clears 0x401081. That is the "boots but slow, won't sample" report.

The patch points those calls at a stub in free flash: on an ATA drive it returns success at once, on a Zip it jumps
to the real service, so Zip users see no change.

Second problem, the drive init (0x400380, ROM 0xF30): on ATA it wants IDLE IMMEDIATE (E1), then CHECK POWER MODE (E5)
reading exactly FFh, then RECALIBRATE (10h). A card that says 80h / 00h, or rejects one of them, is dropped as "no disk"
after a few seconds of retries, although it reads and writes fine. The init calls go through `init` in the stub: Roland's init
first; if it gave up on an ATA drive that did answer, IDENTIFY alone decides. Such a card is remembered (FLAG), so later
disk checks skip the retries. Cards that pass Roland's init, a Zip and "no drive" keep Roland's path and result.

Third problem, the mount: the disk check reads the partition table once, and any failed read ends in the same result as an
empty card, "not formatted", so the screen offers FORMAT on a good card (or a partition goes missing). The mount call goes
through `mount` in a second stub: on ATA, read sector 0 until it comes back without an error and with its 55 AA mark
(TRIES times, with a pause), then mount, and mount again (REMOUNT times) while fewer partitions came up than the table lists:
the OS works on the FIRST partition that mounts, so a lost one also means recording to the wrong place (tester photo 2026-12-26:
four partitions, the songs on the last). If the card still answers with errors: "no disk", never "format".

usage: python -I tools/cf_patch.py in_raw.bin out_raw.bin       (Rosetta Patcher uses stock() / patch_prg())
"""
import os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h8asm import Asm

FLASH = 0x100000
STUB = 0x1BF000                        # zero in 1.05, EX 1.001 and Rosetta (Rosetta code ends well below)
DRIVE_TYPE = 0x401014                  # boot ROM: 0 = ATA (CF / HD), 1 = ATAPI (Zip)
ZIP_ONLY = {0x4003BC: 2, 0x4005A0: 1}  # RAM vector -> expected jsr count in the OS
INIT = 0x400380                         # RAM vectors of the boot ROM: drive init,
IRQ_OFF, IRQ_ON, POWER_MODE, IDENTIFY = 0x400384, 0x400388, 0x40038C, 0x4003A4
BUSY, PRESENT, ERROR, MEDIA, STATUS = 0x401000, 0x401001, 0x40101E, 0x401078, 0x40107A
FLAG, MAGIC = 0x401020, 0xCF5A         # IDENTIFY word 0 of a Zip; the ATA code never touches it
SITES = {**ZIP_ONLY, INIT: 4}
STUB2, READ, DELAY, BUF = 0x1BF100, 0x4003A8, 0x4002C8, 0x5E0000        # ROM sector read, delay; the mount's own buffer
TRIES, PAUSE, REMOUNT = 10, 800, 4
MOUNT = re.compile(re.escape(bytes.fromhex('5e400380')) + b'(?:.{12})?' + re.escape(bytes.fromhex('6b200040101e460c')) +
                   b'(' + re.escape(b'\x5c\x00') + b'..|' + re.escape(b'\x5e\x10') + b'..)', re.S)      # init, error?, mount
TAG = b'CF beta'


def sites(img):
    return {v: [FLASH + m.start() for m in re.finditer(re.escape(b'\x5e' + v.to_bytes(3, 'big')), img[:0xC0000])]
            for v in SITES}


def stub():
    a = Asm(STUB)
    for v in ZIP_ONLY:
        a.label('z%X' % v)
        a.mov_b_from_abs(DRIVE_TYPE, 'r1l')                      # r1 is scratch here: the ROM services clobber it too
        a.beq('a%X' % v)
        a.jmp(v)                                                 # Zip: the real service
        a.label('a%X' % v)
        a.mov_w_imm(1, 0)                                        # ATA: nothing to do, report success
        a.rts()
    a.label('z%X' % INIT)
    a.mov_w_from_abs(FLAG, 0); a.cmp_w_imm(MAGIC, 0); a.bne('rom')
    a.mov_b_from_abs(DRIVE_TYPE, 'r0l'); a.bne('rom')
    a.mov_b_from_abs(PRESENT, 'r0l'); a.beq('rom')
    a.jsr(POWER_MODE)                                            # known odd card: any answer = still there
    a.mov_b_from_abs(BUSY, 'r0l'); a.beq('ident')                # (a timeout leaves the command byte in BUSY)
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', PRESENT)        # gone: full detection
    a.label('rom')
    a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, STATUS)            # every drive command clears this first
    a.jsr(INIT)
    a.mov_w_from_abs(ERROR, 0); a.beq('out')                     # Roland's init is happy
    a.mov_b_from_abs(DRIVE_TYPE, 'r0l'); a.bne('out')            # Zip
    a.mov_w_from_abs(STATUS, 0); a.cmp_w_imm(0xFFFF, 0); a.beq('none')     # no command sent = no drive found
    a.mov_b_from_abs(BUSY, 'r0l'); a.bne('out')                  # a command timed out: dead, not just picky
    a.mov_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', PRESENT)
    a.jsr(IRQ_ON)
    a.label('ident')
    a.jsr(IDENTIFY)                                              # geometry, capacity; r0 = 0: failed
    a.mov_w_rr(0, 0); a.beq('drop')
    a.mov_w_imm(MAGIC, 0); a.mov_w_to_abs(0, FLAG)
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, ERROR); a.mov_b_to_abs('r0l', MEDIA)       # as Roland's init ends
    a.label('out'); a.rts()
    a.label('none')
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, STATUS); a.rts()
    a.label('drop')
    a.jsr(IRQ_OFF)
    a.mov_w_imm(1, 0); a.mov_w_to_abs(0, ERROR); a.mov_b_to_abs('r0h', PRESENT); a.rts()
    a.label('tag'); a.string(TAG.decode())
    return a.assemble(), a.labels


def mount_stub(mount, entries):
    a = Asm(STUB2)
    a.mov_b_from_abs(DRIVE_TYPE, 'r0l'); a.beq('ata'); a.jmp(mount)      # Zip: Roland's way
    a.label('ata')
    a.push_l(2); a.mov_b_imm(TRIES, 'r2l')
    a.label('try')
    a.push_l(2); a.mov_l_imm(BUF, 0); a.push_l(0)
    a.mov_l_imm(0, 0); a.mov_b_imm(1, 'r1l'); a.jsr(READ); a.adds4(7)
    a.mov_w_imm(2000, 2)                                         # wait like the OS does (0x106142), but shorter
    a.label('w'); a.mov_b_from_abs(BUSY, 'r0l'); a.beq('done')
    a.push_l(2); a.mov_w_imm(5, 0); a.jsr(DELAY); a.pop_l(2)
    a.dec_w1(2); a.bne('w')
    a.pop_l(2); a.bra('leave')                                   # hangs: the OS's own timeout deals with it
    a.label('done'); a.pop_l(2)
    a.mov_w_from_abs(ERROR, 0); a.bne('again')
    a.mov_b_from_abs(BUF + 510, 'r0l'); a.mov_b_from_abs(BUF + 511, 'r0h'); a.add_b_rr('r0h', 'r0l')
    a.cmp_b_imm(0xFF, 'r0l'); a.beq('leave')                     # 55 + AA, in either byte order
    a.label('again')
    a.push_l(2); a.mov_w_imm(PAUSE, 0); a.jsr(DELAY); a.pop_l(2)
    a.dec_b('r2l'); a.bne('try')
    a.mov_w_from_abs(ERROR, 0); a.beq('leave')                   # readable but empty: a new card, FORMAT is right
    a.pop_l(2); a.mov_w_imm(0, 0); a.rts()                       # 0 partitions, no disk
    a.label('leave')                                             # BUF = the partition table: how many should come up?
    a.mov_b_imm(0, 'r2h')
    for i in range(4):
        a.mov_w_from_abs(BUF + 0x1CA + 16 * i, 0); a.mov_w_from_abs(BUF + 0x1CC + 16 * i, 1); a.or_w_rr(1, 0)
        a.beq('p%d' % i); a.inc_b('r2h'); a.label('p%d' % i)
    a.mov_b_imm(REMOUNT, 'r2l')
    a.label('mnt')
    a.push_l(2); a.jsr(mount); a.pop_l(2)
    a.mov_b_from_abs(entries, 'r0h'); a.cmp_b_imm(0xF0, 'r0h'); a.beq('less')      # F0 = not one mounted
    a.cmp_b_rr('r2h', 'r0l'); a.bcc('ok')                        # count >= listed
    a.label('less')
    a.dec_b('r2l'); a.beq('last')
    a.push_l(2); a.mov_w_imm(PAUSE, 0); a.jsr(DELAY); a.pop_l(2)
    a.bra('mnt')
    a.label('last')                                              # nothing mounted and the reads still fail: no disk,
    a.cmp_b_imm(0xF0, 'r0h'); a.bne('ok')                        # not "format"
    a.mov_w_from_abs(ERROR, 1); a.beq('ok')
    a.btst_imm(7, 'r1h'); a.bne('ok')                            # 80xx = the OS's own "not formatted": FORMAT is right
    a.mov_w_imm(0, 0)
    a.label('ok'); a.pop_l(2); a.rts()                           # r0l = the count, as Roland's
    return a.assemble()


def patch(img):
    img = bytearray(img)
    mounts = list(MOUNT.finditer(img[:0xC0000]))
    found = sites(img)
    if all(not s for s in found.values()) and img[STUB - FLASH:STUB - FLASH + 4] != bytes(4):
        raise ValueError('already CF patched')
    for v, n in SITES.items():
        if len(found[v]) != n:
            raise ValueError('expected %d calls to %06X, found %s: unknown OS' % (n, v, [hex(s) for s in found[v]]))
    if len(mounts) != 1: raise ValueError('expected 1 mount call, found %d: unknown OS' % len(mounts))
    s, c = mounts[0].start(1), mounts[0].group(1)                 # bsr (1.05) or jsr (EX)
    mount = FLASH + s + 4 + struct.unpack('>h', c[2:])[0] if c[0] == 0x5C else int.from_bytes(c[1:], 'big')
    code, labels = stub()
    e = re.search(rb'\x7a\x05\x00...', bytes(img[mount - FLASH:mount - FLASH + 16]), re.S)   # mov.l #entries,er5: the partition list
    if not e: raise ValueError("unknown mount code")
    code2 = mount_stub(mount, int.from_bytes(e.group()[2:], "big"))
    for at, c, room in ((STUB, code, 0x100), (STUB2, code2, 0x200)):
        o = at - FLASH
        if any(img[o:o + room]): raise ValueError('stub area %06X is not free in this image' % at)
        if len(c) > room: raise ValueError('stub %06X is too long: %d bytes' % (at, len(c)))
        img[o:o + len(c)] = c
    img[s:s + 4] = b'\x5e' + STUB2.to_bytes(3, 'big')
    for v, ss in found.items():
        for s in ss:
            img[s - FLASH + 1:s - FLASH + 4] = labels['z%X' % v].to_bytes(3, 'big')
    return bytes(img), found


def is_patched(img):
    return TAG in img[STUB - FLASH:STUB - FLASH + 0x100]


# ---- stock Roland OS + CF, as SP808.PRG (layout and accept rules: make_prg.py) ----
SIZE = 0xC0000
VER_HDR = (0x0E, 0xBFFEE)                                         # version word in the header + its trailer copy
STOCK = {1050: ('SP-808 OS 1.05', 0x26670, 1051),                # running-version immediate (mov.w #ver,r0), new version
         1001: ('SP-808EX OS 1.001', 0x2CCAE, 1002)}


def version(img):
    return struct.unpack('>H', img[0x0E:0x10])[0]


def stock(img):
    """stock Roland image -> (CF-patched image with a bumped version, OS name, old version, new version)"""
    img = bytearray(img[:SIZE])
    ver = version(img)
    if ver not in STOCK: raise ValueError('OS version %d: CF beta knows 1.05 (1050) and EX 1.001 (1001)' % ver)
    name, code, new = STOCK[ver]
    if img[0] != 0x5A or img[4:12] != b'TS25ESYS' or img[:32] != img[SIZE - 32:] or \
            img[code:code + 2] != struct.pack('>H', ver):
        raise ValueError('not a clean Roland %s image' % name)
    out = bytearray(patch(img)[0])
    for off in VER_HDR + (code,): out[off:off + 2] = struct.pack('>H', new)
    assert out[:32] == out[SIZE - 32:]
    return bytes(out), name, ver, new


def prg(img):
    return struct.pack('>II', 0x100000, 0x1C0000) + bytes(img[:SIZE])


def patch_prg(path):
    """CF-patch an existing SP808.PRG in place (Rosetta builds)"""
    d = open(path, 'rb').read()
    out = prg(patch(d[8:8 + SIZE])[0])
    open(path + '.tmp', 'wb').write(out); os.replace(path + '.tmp', path)


def main(src, dst):
    out, found = patch(open(src, 'rb').read())
    open(dst + '.tmp', 'wb').write(out); os.replace(dst + '.tmp', dst)
    print('CF beta patch: %s -> %s, retargeted %s' % (src, dst, {hex(v): [hex(s) for s in ss] for v, ss in found.items()}))


if __name__ == '__main__':
    main(*sys.argv[1:])
