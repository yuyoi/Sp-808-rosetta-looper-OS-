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
through `mount` in a second stub. On ATA it runs up to ROUNDS rounds of: read sector 0 (no error, 55 AA mark), mount, compare
with the number of partitions the table lists (the OS works on the FIRST one that mounts, so a lost one also means recording
to the wrong place). After a bad round it waits, and before every other round it resets the card and runs the whole init again:
a card that is not ready can answer without an error but with empty data or a wrong size, and Roland's init only resets a
drive once per power-on (v2.01 never did it again: tester report 2026-12-27, FORMAT offered at every power-on). If the card
still only gives errors: "no disk", never "format". The first bad round is kept for LAB > CARD LOG.
After two bad rounds the CPU reads by itself (PREAD: no interrupt, no DTC), for all of the OS: READ is a jump in RAM. Reason: a
tester's log (2026-12-27) shows sector 0 arriving without an error but with other data, 5A..AD, maybe the adapter's old ID block.

Fourth problem, the PC's "not cleanly ejected" mark: on FAT16 partitions (more than 4085 clusters, about 130-260 MB and up) the mount
wants byte 3 of both FATs to be FFh (1.05: 0x10A194, EX: 0x10A164). That byte holds the clean-shutdown (80h) and no-disk-error
(40h) bits that a PC clears, so a good card then ends as "not formatted" at every power-on, or the unit works on the first
partition without the mark. The check of that byte is skipped (F8 FF FF before it is still checked), on a Zip too.

Fifth problem, SD adapters with the FC1307A chip (SD35VC0): after a power-on they answer every read with their own ID block until
sector 0 is written (found on a tester's unit, 2026-12-27: nine kinds of read, an active flag, another partition type, a write to
another sector: no help; sector 0 written: everything reads right until the next power-off, v2.09). So RETAB writes the partition table
back, as FORMAT makes it for a card of this size, reads it, and corrects it from the sizes in the partitions' boot sectors. A card
partitioned elsewhere (first partition not at 63) loses its table. Only if "sector 0" is the drive's own ID block (250 of 256 words) three
times: the ROM's read, a CPU read, and a CPU read after a reset + init. No working drive does that, so no other card gets a write.
FORMAT makes partitions of 1 GB instead of 512 MB (four at most, so 4 GB of a card instead of 2). Roland's table code has both sizes
(r0h = 1: 1 GB, used by two other callers); only the FORMAT DISK screen asks for 512 MB. Cards formatted before stay as they are.
FORMAT dropped bits 8-9 of the cylinder in the table (a 483 MB card: end cylinder 214 instead of 982; a 100 MB Zip never gets
past 255). They belong in the top two bits of the sector byte; past 1023 the field stays at 1023, as on a PC.

Sixth problem, a card that is slow to take a write (v2.31): after the write command the boot ROM looks 65535 times (a few tenths of a second)
whether the card wants the data, then gives up with error 0002. The recorder (1.05: 0x1216A0, 0x121964) never looks at the error and links
the block into the take: half a second of the take is then whatever was on the card before, which can be very loud noise. SD cards may be
busy that long. WRITE is a jump in RAM too: on an ATA drive it goes to PWRITE, which waits many times as long, asks again (three times in all) when the card reports an error,
then goes on in the ROM's own code. WLOG counts what Roland's limit would have lost (LAB > CARD WRITES).

usage: python -I tools/cf_patch.py in_raw.bin out_raw.bin       (Rosetta Patcher uses stock() / patch_prg())
"""
import os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h8asm import Asm
import cf_menu

FLASH = 0x100000
STUB = 0x1BF000                        # zero in 1.05, EX 1.001 and Rosetta (Rosetta code ends well below)
DRIVE_TYPE = 0x401014                  # boot ROM: 0 = ATA (CF / HD), 1 = ATAPI (Zip)
ZIP_ONLY = {0x4003BC: 2, 0x4005A0: 1}  # RAM vector -> expected jsr count in the OS
INIT = 0x400380                         # RAM vectors of the boot ROM: drive init,
IRQ_OFF, IRQ_ON, POWER_MODE, IDENTIFY = 0x400384, 0x400388, 0x40038C, 0x4003A4
BUSY, PRESENT, ERROR, MEDIA, STATUS = 0x401000, 0x401001, 0x40101E, 0x401078, 0x40107A
FLAG, MAGIC = 0x401020, 0xCF5A         # IDENTIFY word 0 of a Zip; the ATA code never touches it
SITES = {**ZIP_ONLY, INIT: 4}
STUB2, READ, DELAY, BUF = 0x1BE800, 0x4003A8, 0x4002C8, 0x5E0000        # ROM sector read, delay; the mount's own buffer
ROUNDS, PAUSE, CAPACITY = 7, 800, 0x40100A        # rounds of read + mount; the card is reset before every other one
LOG, LOG_ID, LOG_MAGIC = 0x401022, 0x40102E, 0xCF10       # also Zip IDENTIFY space: +0 first fault (1-4), +1 bad rounds, +2 ERROR,
                                                         # +4 size, +8 bytes 0 and 510 of sector 0, +10 mounted, +11 listed
WAKE = 0x1B9B00                                          # other kinds of read, for an adapter that answers with old data
WOKE, WAYS, SAME = 0x401048, 0x40104A, 0x40105C                          # log, part 3: the way that worked (0 = none), what each
                                                         # gave, words equal to the ID block (RETAB)
RETAB = 0x1B9F00                                         # write the partition table back, from the size of the card
RERR = 0x40105E                                          # 1 = a read of ours failed during this mount
PSEL, PNOW, PCNT = 0x40106A, 0x40106E, 0x40106F           # word B1 + 0-3 = the partition to open (else the first), byte 1-4 = the one
                                                         # that is open, 0 = none, byte = how many the card has. RAM: power off = the first
TSTAT, TREAD = 0x401066, 0x401068                        # log: status + error after that write, bytes 0 + 510 of sector 0 after it
SPT, HEADS, DIVU, PART_MAX = 0x401008, 0x401006, 0xC4E0, 0x1FFF7A       # geometry; ROM er0 / er1 -> er0, rest er1; FORMAT's largest
PREAD, ROM_READ = 0x1BE600, 0x16E8                       # our own READ; READ is a `jmp ROM_READ` in RAM that can be turned
PWRITE, ROM_WRITE, WRITE = 0x1BE400, 0x1940, 0x4003AC    # our own start of a write; the rest is the ROM's, from WR_GO on
WR_GO, WR_CHECK, WR_OUT = 0x1B4C, 0x5C000370, 0x1B64     # there: the first sector goes out (bsr 0x1EC0); its way out (pops er4-er6, r3)
WLOG = 0x401070                                          # word: the longest wait, in 256 looks; bytes +2: writes beyond Roland's limit, +3: given
                                                         # up (block not written), +4: an error was left when the next write came
WR_LOOKS, WR_ROM, WR_TRIES = 0x200000, 0x15000, 3        # looks per try; about what the ROM's 65535 (slower) looks are
IDE, DEVCTL, LBA_MODE, IDBUF = 0x600000, 0x60001C, 0x401002, 0x5C0000                    # IDBUF: where the ROM leaves IDENTIFY
ROWS, NOW, IDW, BY = 0x401032, 0x401040, 0x401042, 0x401046        # log, part 2: bytes 0 + 510 per round, ID words 0 + 255, reader
MOUNT = re.compile(re.escape(bytes.fromhex('5e400380')) + b'(?:.{12})?' + re.escape(bytes.fromhex('6b200040101e460c')) +
                   b'(' + re.escape(b'\x5c\x00') + b'..|' + re.escape(b'\x5e\x10') + b'..)', re.S)      # init, error?, mount
TAG = b'CF beta'
DIRTY = bytes.fromhex('6e6e0003aeff470e')                    # mov.b @(3,er6),r6l; cmp.b #FF,r6l; beq ok -> bra ok


RGUARD = 0x1BE200                                         # the pads' and loops' reads: did the data really arrive? (v2.33)
RG_LBA, RG_BUF, RG_N, RG_TRY, RG_ON, RG_READS, RG_AGAIN, RG_LOST, WR_ON, WR_COUNT = (0x4010D0, 0x4010D4, 0x4010D8, 0x4010D9, 0x4010DA,
                                                         0x4010DC, 0x4010DE, 0x4010DF, 0x4010E0, 0x4010E2)
RG_MARK, RG_MAGIC, RG_TRIES, LOADED = 0x9B3C5A00, 0x52A7, 3, 0x403320
READER = re.compile(rb'\x01\x00\x6d\xf1\x0c\x59(\x5e\x40\x03\xa8)\x0b\x97\x79\x00\x00\x01', re.S)      # the block reader of 1.05 / Rosetta (0x104756)
DONE1 = re.compile(rb'\x5c\x00..\x79\x20\x00\x01\x46\x04\x7d\x50\x72\x70(\x6a\x28\x00\x40\x10\x00)', re.S)   # the disk service: is the card done?
DONE2 = re.compile(rb'\x5e...\x0b\x97\x0d\x00\x47.(\x6a\x28\x00\x40\x10\x00)', re.S)                          # a pad's first two blocks: same question
WGUARD = 0x1BDE00                                         # the recorder's writes: did the whole block really land on the card? (v2.34)
WG_LBA, WG_BUF, WG_SIG, WG_ON, WG_N, WG_TRY = 0x4010E4, 0x4010E8, 0x4010EC, 0x4010F0, 0x4010F2, 0x4010F3
WG_AGAIN, WG_BAD, WG_GAVE, WG_AT, WG_CODE, WG_CHECKED = 0x4010F4, 0x4010F5, 0x4010F6, 0x4010F7, 0x4010F8, 0x4010FA
WG_NOREAD, WG_LATE, WG_END = 0x4010FC, 0x4010FD, 0x401100          # v2.36: blocks nobody compared: could not be read back in WG_TRIES tries; the buffer was in use again
LEFT, WG_MAGIC, WG_TRIES = 0x401003, 0x6B1D, 3            # LEFT = the boot ROM's count of sectors still to go
WRITER = re.compile(rb'\xf9\x40\x01\x00\x6f\x70\x00\x04(\x5e\x40\x03\xac)\x0b\x97\x79\x00\x00\x01', re.S)      # the block writer of 1.05 / Rosetta (0x104856)
WAITS = re.compile(rb'\x68\x68\x46\xda(\x6a\x28\x00\x42\x6b\xe1)\x46\xd2', re.S)                              # the file code's wait for the card (0x106142)
WAIT2 = 0x426BE1
CYL = 0x1BEE40                                           # FORMAT: the cylinder fields of the partition table, start and end
CYL_105 = {'c3': bytes.fromhex('6ebd00037a130000000c'), 'c7': bytes.fromhex('6ebd00070fb1')}      # mov.b r5l,@(3 / 7,er3)
CYL_EX = {'x3': bytes.fromhex('0ae0688b01006f7000867a100000000c'), 'x7': bytes.fromhex('0ae0688b01006f710086')}   # add.l er6,er0; mov.b r3l,@er0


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


def cyl_stub():
    a = Asm(CYL)
    a.label('c3'); a.mov_l_rr(3, 0); a.add_l_imm(3, 0); a.mov_l_rr(5, 1); a.bra('cyl')
    a.label('c7'); a.mov_l_rr(3, 0); a.add_l_imm(7, 0); a.mov_l_rr(5, 1); a.bra('cyl')
    a.label('x3'); a.label('x7'); a.add_l_rr(6, 0); a.mov_l_rr(3, 1)
    a.label('cyl')                                               # er0 -> the low byte, er1 = the cylinder
    a.push_l(2); a.mov_b_st('r1l', 0)                            # Roland's store
    a.sub_l(2, 2); a.mov_w_to_abs(2, PSEL)                       # a new table: back to the first partition (its files are made there)
    a.mov_b_from_abs(DRIVE_TYPE, 'r2l'); a.bne('out')            # a Zip: as Roland made it
    a.cmp_l_imm(1023, 1); a.bls('fits'); a.mov_l_imm(1023, 1); a.mov_b_st('r1l', 0)
    a.label('fits')
    for _ in range(6): a.shll_b('r1h')
    a.subs1(0); a.mov_b_ld(0, 'r2l'); a.and_b_imm(0x3F, 'r2l'); a.or_b_rr('r1h', 'r2l'); a.mov_b_st('r2l', 0)
    a.label('out'); a.pop_l(2); a.rts()
    return a.assemble(), a.labels


def pread_stub():
    """READ without the drive interrupt and the DTC: the CPU polls the status and moves each word itself. Same arguments as the
    ROM's READ (er0 = sector, r1l = count, buffer pointer on the stack), but the data is there when it returns."""
    a = Asm(PREAD)
    a.push_l(2); a.mov_b_from_abs(DRIVE_TYPE, 'r2l'); a.bne('rom')
    a.mov_b_from_abs(PRESENT, 'r2l'); a.beq('rom')
    a.mov_b_from_abs(LBA_MODE, 'r2l'); a.beq('rom')              # a drive without LBA: Roland's way
    a.mov_b_rr('r1l', 'r2l'); a.extu_w(2); a.extu_l(2); a.add_l_rr(0, 2)
    a.push_l(3); a.mov_l_from_abs(CAPACITY, 3); a.cmp_l_rr(2, 3); a.pop_l(3); a.bcc('go')
    a.label('rom'); a.pop_l(2); a.jmp(ROM_READ)                  # also past the end: the ROM sets 800E
    a.label('go')
    for n in (3, 4, 5, 6): a.push_l(n)
    a.mov_l_ld_disp(24, 7, 5)                                    # er5 = buffer (5 pushes + the return address)
    a.mov_l_rr(0, 6); a.mov_b_rr('r1l', 'r4h')                   # er6 = sector, r4h = sectors left
    a.jsr(IRQ_OFF)
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, ERROR); a.mov_b_to_abs('r0l', BUSY)
    a.mov_w_imm(0x0A00, 0); a.mov_w_to_abs(0, DEVCTL)            # nIEN: no interrupt from the drive
    a.mov_w_imm(0xE000, 0); a.mov_w_to_abs(0, IDE + 12)          # drive 0, LBA
    a.bsr16('ready'); a.bcs16('time')
    a.mov_b_rr('r4h', 'r0h'); a.mov_b_imm(0, 'r0l'); a.mov_w_to_abs(0, IDE + 4)
    a.mov_l_rr(6, 2)
    for r in (6, 8, 10):                                         # LBA 7-0, 15-8, 23-16
        a.mov_b_rr('r2l', 'r0h'); a.mov_w_to_abs(0, IDE + r); a.shr32(2, 8)
    a.mov_b_rr('r2l', 'r0h'); a.and_b_imm(0x0F, 'r0h'); a.or_b_imm(0xE0, 'r0h'); a.mov_w_to_abs(0, IDE + 12)
    a.mov_w_imm(0x2000, 0); a.mov_w_to_abs(0, IDE + 14)
    a.label('sector')
    a.mov_b_imm(16, 'r1l')                                       # the status is valid 400 ns after the command / last word
    a.label('d'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.dec_b('r1l'); a.bne('d')
    a.bsr16('offer'); a.bcs('time')                              # (v2.33: a card may pause between BSY = 0 and the data)
    a.mov_b_from_abs(IDE + 14, 'r0l')                            # the status register itself: also drops INTRQ
    a.btst_imm(0, 'r0l'); a.bne('err')
    a.btst_imm(3, 'r0l'); a.beq('time')                          # no data offered
    a.mov_l_imm(IDE, 3); a.mov_w_imm(256, 1)
    a.label('w'); a.mov_w_ld(3, 0); a.mov_w_st(0, 5); a.add_l_imm(2, 5); a.dec_w1(1); a.bne('w')
    a.dec_b('r4h'); a.bne('sector')
    a.label('end')
    a.mov_b_imm(8, 'r1l'); a.label('d2'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.dec_b('r1l'); a.bne('d2')
    a.mov_b_from_abs(IDE + 14, 'r0l'); a.mov_w_imm(0x0800, 0); a.mov_w_to_abs(0, DEVCTL)
    a.raw(bytes.fromhex('7f2f7220'))                             # bclr #2,@0xFFFF2F: as the ISR, no old request left
    a.jsr(IRQ_ON)
    for n in (6, 5, 4, 3, 2): a.pop_l(n)
    a.rts()
    a.label('err'); a.mov_b_from_abs(IDE + 2, 'r0l'); a.extu_w(0); a.bra('fail')
    a.label('time'); a.mov_w_imm(2, 0)
    a.label('fail'); a.mov_w_to_abs(0, ERROR); a.mov_b_imm(1, 'r1l'); a.mov_b_to_abs('r1l', RERR); a.bra16('end')
    a.label('offer'); a.mov_l_imm(0x80000, 1)                    # wait for BSY = 0 and data or an error
    a.label('o'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.btst_imm(7, 'r0l'); a.bne('o1')
    a.and_b_imm(9, 'r0l'); a.bne('rdy')
    a.label('o1'); a.add_l_imm(0xFFFFFFFF, 1); a.bne('o'); a.bra('never')
    a.label('ready'); a.mov_l_imm(0x80000, 1)                    # wait for BSY = 0; C set = never
    a.label('r'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.btst_imm(7, 'r0l'); a.beq('rdy')
    a.add_l_imm(0xFFFFFFFF, 1); a.bne('r')
    a.label('never'); a.mov_b_imm(0, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.rts()        # 0 - 1: C = 1
    a.label('rdy'); a.mov_b_imm(1, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.rts()
    return a.assemble()


def pwrite_stub():
    """WRITE with a longer wait. Same arguments as the ROM's (er0 = sector, r1l = count, buffer pointer on the stack); returns when
    the first sector is on its way, the rest runs in the ROM's interrupts."""
    a = Asm(PWRITE)
    a.push_l(2); a.mov_b_from_abs(DRIVE_TYPE, 'r2l'); a.bne('rom')
    a.mov_b_from_abs(PRESENT, 'r2l'); a.beq('rom')
    a.mov_b_from_abs(LBA_MODE, 'r2l'); a.beq('rom')
    a.mov_b_rr('r1l', 'r2l'); a.extu_w(2); a.extu_l(2); a.add_l_rr(0, 2)
    a.push_l(3); a.mov_l_from_abs(CAPACITY, 3); a.cmp_l_rr(2, 3); a.pop_l(3); a.bcc('go')
    a.label('rom'); a.pop_l(2); a.jmp(ROM_WRITE)                 # also past the end: the ROM sets 800E
    a.label('go'); a.pop_l(2)
    a.push_w(0); a.mov_w_from_abs(WR_COUNT, 0); a.inc_w1(0); a.mov_w_to_abs(0, WR_COUNT); a.pop_w(0)
    a.raw(bytes.fromhex('6df301206df4'))                         # push r3, er4-er6: the ROM's frame, its code takes over
    a.mov_l_rr(0, 6); a.mov_b_rr('r1l', 'r5l'); a.mov_b_imm(WR_TRIES, 'r5h')
    a.mov_w_from_abs(ERROR, 0); a.beq('try'); a.mov_l_imm(WLOG + 4, 0); a.bsr16('count')
    a.label('try')
    a.mov_l_ld_disp(18, 7, 0); a.mov_l_to_abs(0, 0x40100E); a.mov_b_to_abs('r5l', 0x401003)
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, STATUS); a.mov_w_to_abs(0, ERROR)
    a.mov_w_imm(0xE000, 0); a.mov_w_to_abs(0, IDE + 12)
    a.bsr16('wait'); a.bne16('dead')                             # free? (a card that says nothing gets one long wait, not three)
    a.mov_b_rr('r5l', 'r0h'); a.mov_b_imm(0, 'r0l'); a.mov_w_to_abs(0, IDE + 4)
    a.mov_l_rr(6, 4)
    for r in (6, 8, 10): a.mov_b_rr('r4l', 'r0h'); a.mov_w_to_abs(0, IDE + r); a.shr32(4, 8)
    a.mov_b_rr('r4l', 'r0h'); a.and_b_imm(0x0F, 'r0h'); a.or_b_imm(0xE0, 'r0h'); a.mov_w_to_abs(0, IDE + 12)
    a.mov_b_imm(0x30, 'r0h'); a.mov_b_to_abs('r0h', BUSY); a.mov_w_to_abs(0, IDE + 14)
    a.mov_b_imm(0, 'r4h'); a.bsr16('settle'); a.sub_l(1, 1)       # er1 = looks it takes; r4h = 1: it wants the data
    a.label('q'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.btst_imm(7, 'r0l'); a.bne('q1')
    a.btst_imm(0, 'r0l'); a.bne('q2'); a.btst_imm(3, 'r0l'); a.beq('q1'); a.mov_b_imm(1, 'r4h'); a.bra('q2')
    a.label('q1'); a.adds1(1); a.cmp_l_imm(WR_LOOKS, 1); a.bne('q')
    a.label('q2'); a.push_l(1); a.shr32(1, 8); a.mov_w_from_abs(WLOG, 0); a.cmp_w_rr(0, 1); a.bls('short'); a.mov_w_to_abs(1, WLOG)
    a.label('short'); a.pop_l(1)
    a.cmp_l_imm(WR_ROM, 1); a.bcs('soon'); a.mov_l_imm(WLOG + 2, 0); a.bsr16('count')
    a.label('soon')
    a.mov_b_rr('r4h', 'r4h'); a.beq('no'); a.mov_l_imm(DEVCTL, 4); a.jmp(WR_GO)
    a.label('no'); a.cmp_l_imm(WR_LOOKS, 1); a.beq('dead'); a.dec_b('r5h'); a.bne16('try')
    a.label('dead'); a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', BUSY)
    a.mov_l_imm(WLOG + 3, 0); a.bsr16('count'); a.mov_w_imm(2, 0); a.mov_w_to_abs(0, ERROR); a.jmp(WR_OUT)
    a.label('settle'); a.mov_b_imm(16, 'r1l'); a.label('s'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.dec_b('r1l'); a.bne('s'); a.rts()     # 400 ns
    a.label('wait'); a.bsr16('settle'); a.sub_l(1, 1)            # until BSY = 0, not forever
    a.label('w'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.btst_imm(7, 'r0l'); a.beq('wx')
    a.adds1(1); a.cmp_l_imm(WR_LOOKS, 1); a.bne('w'); a.mov_b_imm(1, 'r0l'); a.rts()
    a.label('wx'); a.mov_b_imm(0, 'r0l'); a.rts()
    a.label('count'); a.mov_b_ld(0, 'r1l'); a.inc_b('r1l'); a.beq('cx'); a.mov_b_st('r1l', 0); a.label('cx'); a.rts()
    return a.assemble()


# WAKE's table. 'S' = reset the card (SRST) and nothing else. Else: what to do with the data (N = none, D = read it and drop it,
# R = read it + log it: is it sector 0?, L = only log it, V = as R, not logged), then feature, count, sector, cylinder low + high,
# device, command. R or V ends a way. An odd read (L) that is right proves nothing for the OS: the plain read after it (V) must be.
# No writes in here, ever. Roland's init always sends E1 E5 EC EF 10 between a reset and the first read: ways 1-4 do not.
RD = ('R', 0, 1, 0, 0, 0, 0xE0, 0x20)                    # READ sector 0, LBA
RV = ('V',) + RD[1:]
RC = ('L', 0, 1, 1, 0, 0, 0xA0, 0x20)                    # the same sector in CHS
WAY = [['S', RD],                                                                 # 1 reset, read at once
       ['S', ('N', 0, 63, 0, 0, 0, 0xAF, 0x91), RC, RV],                           # 2 reset, geometry 16 x 63, CHS read
       ['S', ('D', 0, 0, 0, 0, 0, 0xA0, 0xEC), RD],                               # 3 reset, only IDENTIFY, read
       ['S', ('N', 3, 0, 0, 0, 0, 0xA0, 0xEF), RD],                               # 4 reset, default PIO mode, read
       [('N', 0, 1, 0, 0, 0, 0xE0, 0x40), RD],                                    # 5 READ VERIFY first
       [('N', 0, 1, 0, 0, 0, 0xA0, 0xC6), ('L', 0, 1, 0, 0, 0, 0xE0, 0xC4), RV],   # 6 READ MULTIPLE
       [('L', 0, 8, 0, 0, 0, 0xE0, 0x20), RV],                                    # 7 eight sectors at once
       [('N', 0, 0, 0, 0, 0, 0xE0, 0xE7), RD],                                    # 8 FLUSH CACHE first
       [('N', 0, 1, 64, 0, 0, 0xE0, 0x70), RD]]                                   # 9 SEEK first



def rguard_stub():
    """The block reader of the pads and loops notes a block as loaded before it reads it and never looks at the error; the boot ROM's READ does not
    even set one when the card stays busy. Then the buffer keeps the sound that was in it: half a second of an older take in a new loop.
    rguard = its READ: a mark goes in the last long of the buffer first. done = its "is the card done?": the mark is still there = the data never
    came = read again (RG_TRIES in all), then silence. Everything but r0l (and rguard's er0, er1) is kept."""
    a = Asm(RGUARD)
    a.label('rguard')
    a.push_l(2); a.push_l(3); a.push_l(0); a.push_l(1)
    a.mov_w_from_abs(RG_ON, 0); a.cmp_w_imm(RG_MAGIC, 0); a.bne('new')      # the one before never came and nobody asked: not "loaded"
    a.bsr16('there'); a.bne('new')
    a.mov_l_from_abs(RG_BUF, 0); a.sub_l_imm(0x440000, 0); a.shr32(0, 15); a.shll_l(0); a.add_l_imm(LOADED, 0); a.mov_w_imm(0xFFFF, 1); a.mov_w_st(1, 0)
    a.label('new')
    a.pop_l(1); a.pop_l(0)
    a.mov_l_to_abs(0, RG_LBA); a.mov_b_to_abs('r1l', RG_N); a.mov_l_ld_disp(12, 7, 0); a.mov_l_to_abs(0, RG_BUF)
    a.mov_b_imm(RG_TRIES, 'r0l'); a.mov_b_to_abs('r0l', RG_TRY)
    a.mov_w_from_abs(RG_READS, 0); a.inc_w1(0); a.mov_w_to_abs(0, RG_READS)
    a.bsr16('issue')
    a.label('sync'); a.mov_b_from_abs(BUSY, 'r0l'); a.bne('out')            # on its way
    a.mov_w_from_abs(RG_ON, 0); a.cmp_w_imm(RG_MAGIC, 0); a.bne('out'); a.bsr16('look'); a.bra('sync')
    a.label('out'); a.pop_l(3); a.pop_l(2); a.rts()

    a.label('done')
    a.mov_b_from_abs(BUSY, 'r0l'); a.bne('dx')
    a.push_l(0); a.mov_w_from_abs(RG_ON, 0); a.cmp_w_imm(RG_MAGIC, 0); a.bne('d1')
    a.push_l(1); a.push_l(2); a.push_l(3); a.bsr16('look'); a.pop_l(3); a.pop_l(2); a.pop_l(1)
    a.label('d1'); a.pop_l(0); a.mov_b_from_abs(BUSY, 'r0l')
    a.label('dx'); a.rts()

    a.label('there')                                             # er2 = the last long of the buffer, Z = the mark is still in it
    a.sub_l(2, 2); a.mov_b_from_abs(RG_N, 'r2l')
    for _ in range(9): a.shll_l(2)
    a.mov_l_from_abs(RG_BUF, 1); a.add_l_rr(1, 2); a.add_l_imm(0xFFFFFFFC, 2)
    a.mov_l_imm(RG_MARK, 1); a.mov_b_from_abs(RG_TRY, 'r1l'); a.mov_l_ld(2, 0); a.cmp_l_rr(1, 0); a.rts()

    a.label('look')
    a.bsr16('there'); a.bne('came')
    a.mov_b_from_abs(RG_TRY, 'r0l'); a.dec_b('r0l'); a.mov_b_to_abs('r0l', RG_TRY); a.beq('lost')
    a.mov_l_imm(RG_AGAIN, 0); a.bsr16('count')
    a.label('issue')
    a.bsr16('there'); a.mov_l_st(1, 2)
    a.mov_w_imm(RG_MAGIC, 0); a.mov_w_to_abs(0, RG_ON)
    a.mov_l_from_abs(RG_BUF, 0); a.push_l(0); a.mov_l_from_abs(RG_LBA, 0); a.mov_b_from_abs(RG_N, 'r1l'); a.jsr(READ); a.adds4(7); a.rts()
    a.label('lost'); a.mov_l_imm(RG_LOST, 0); a.bsr16('count')
    a.mov_l_from_abs(RG_BUF, 1); a.sub_l(0, 0)                   # silence, not the sound that was there before
    a.label('z'); a.mov_l_st(0, 1); a.add_l_imm(4, 1); a.cmp_l_rr(1, 2); a.bcc('z')
    a.label('came'); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, RG_ON); a.rts()
    a.label('count'); a.mov_b_ld(0, 'r1l'); a.inc_b('r1l'); a.beq('cx'); a.mov_b_st('r1l', 0); a.label('cx'); a.rts()
    return a.assemble(), a.labels


def wguard_stub():
    """The recorder starts a block of 64 sectors and never looks how it ended. PWRITE takes care of the start; the other 63 sectors run in the boot
    ROM's interrupt, which can stop half way with an error that the next read wipes away. wguard = the block writer's WRITE: it notes the block.
    Before the next command: sectors left (LEFT)? Then it is written again. All taken: read back and compared with the buffer (vfy), written again
    if it differs. WG_TRIES in all, and never once the recorder has begun to fill the buffer anew (WG_SIG)."""
    a = Asm(WGUARD)
    a.label('wguard')
    a.push_l(2); a.push_l(3); a.push_l(0); a.push_l(1); a.bsr16('settle'); a.pop_l(1); a.pop_l(0)
    a.mov_b_from_abs(DRIVE_TYPE, 'r2l'); a.bne('plain'); a.mov_b_from_abs(LBA_MODE, 'r2l'); a.beq('plain')
    a.mov_l_to_abs(0, WG_LBA); a.mov_b_to_abs('r1l', WG_N); a.mov_l_ld_disp(12, 7, 0); a.mov_l_to_abs(0, WG_BUF)
    a.bsr16('sig'); a.mov_l_to_abs(1, WG_SIG)
    a.mov_b_imm(WG_TRIES, 'r0l'); a.mov_b_to_abs('r0l', WG_TRY); a.mov_w_imm(WG_MAGIC, 0); a.mov_w_to_abs(0, WG_ON)
    a.bsr16('issue'); a.pop_l(3); a.pop_l(2); a.rts()
    a.label('plain'); a.pop_l(3); a.pop_l(2); a.jmp(WRITE)

    a.label('wread'); a.push_l(0); a.push_l(1); a.push_l(2); a.push_l(3); a.bsr16('settle')     # the voices' reader
    a.pop_l(3); a.pop_l(2); a.pop_l(1); a.pop_l(0); a.jmp(rguard_stub()[1]['rguard'])

    a.label('wdone'); a.mov_b_from_abs(BUSY, 'r0l'); a.bne('wx')                # the voices' "is the card done?"
    a.bsr16('look1'); a.mov_b_from_abs(BUSY, 'r0l'); a.bne('wx'); a.jmp(rguard_stub()[1]['done'])
    a.label('wx'); a.rts()

    a.label('wfile'); a.bsr16('look1'); a.mov_b_from_abs(BUSY, 'r0l'); a.bne('wx'); a.mov_b_from_abs(WAIT2, 'r0l'); a.rts()      # the file code's

    a.label('look1'); a.push_l(0)                                # keeps everything
    a.mov_w_from_abs(WG_ON, 0); a.cmp_w_imm(WG_MAGIC, 0); a.bne('l1x')
    a.push_l(1); a.push_l(2); a.push_l(3); a.bsr16('look'); a.pop_l(3); a.pop_l(2); a.pop_l(1)
    a.label('l1x'); a.pop_l(0); a.rts()

    a.label('settle'); a.mov_l_imm(0x200000, 3)                  # a new command comes: the one before has to be over
    a.label('s1'); a.mov_w_from_abs(WG_ON, 0); a.cmp_w_imm(WG_MAGIC, 0); a.bne('sx')
    a.mov_b_from_abs(BUSY, 'r0l'); a.bne('s2'); a.push_l(3); a.bsr16('look'); a.pop_l(3); a.bra('s1')
    a.label('s2'); a.add_l_imm(0xFFFFFFFF, 3); a.bne('s1')
    a.label('sx'); a.rts()

    a.label('look')                                              # the card is done with it (BUSY = 0): how did it end?
    a.bsr16('sig'); a.mov_l_from_abs(WG_SIG, 0); a.cmp_l_rr(0, 1); a.bne16('late')
    a.mov_b_from_abs(LEFT, 'r0l'); a.beq('all')
    a.mov_b_from_abs(WG_N, 'r1l'); a.sub_b_rr('r0l', 'r1l'); a.mov_b_to_abs('r1l', WG_AT); a.mov_w_from_abs(ERROR, 0); a.mov_w_to_abs(0, WG_CODE); a.bra('more')
    a.label('all')
    a.mov_b_imm(WG_TRIES, 'r1l')                                 # v2.36: a read-back that fails is tried again, then counted (was: taken as good)
    a.label('cmp'); a.push_l(1); a.bsr16('vfy'); a.pop_l(1); a.mov_b_rr('r0l', 'r0l'); a.beq16('good'); a.cmp_b_imm(1, 'r0l'); a.beq('bad')
    a.dec_b('r1l'); a.bne('cmp'); a.mov_l_imm(WG_NOREAD, 0); a.bsr16('count'); a.bra16('good')
    a.label('bad'); a.mov_l_imm(WG_BAD, 0); a.bsr16('count')
    a.label('more')
    a.mov_b_from_abs(WG_TRY, 'r0l'); a.dec_b('r0l'); a.mov_b_to_abs('r0l', WG_TRY); a.beq('gave')
    a.mov_l_imm(WG_AGAIN, 0); a.bsr16('count')
    a.label('issue')
    a.mov_l_from_abs(WG_BUF, 0); a.push_l(0); a.mov_l_from_abs(WG_LBA, 0); a.mov_b_from_abs(WG_N, 'r1l'); a.jsr(WRITE); a.adds4(7); a.rts()
    a.label('late'); a.mov_l_imm(WG_LATE, 0); a.bsr16('count'); a.mov_b_from_abs(LEFT, 'r0l'); a.beq('good')        # the buffer is in use again: nothing to compare or write any more
    a.label('gave'); a.mov_l_imm(WG_GAVE, 0); a.bsr16('count')
    a.label('good'); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, WG_ON); a.rts()
    a.label('count'); a.mov_b_ld(0, 'r1l'); a.inc_b('r1l'); a.beq('cx'); a.mov_b_st('r1l', 0); a.label('cx'); a.rts()

    a.label('sig')                                               # er1 = the first frames of the buffer; the recorder writes them first
    a.mov_l_from_abs(WG_BUF, 2); a.sub_l(1, 1); a.mov_b_imm(8, 'r3l')
    a.label('g'); a.mov_l_ld(2, 0); a.add_l_rr(0, 1); a.shll_l(1); a.add_l_imm(4, 2); a.dec_b('r3l'); a.bne('g'); a.rts()

    a.label('vfy')                                               # r0l = 0 the card has what the buffer has, 1 it differs, 2 it can not be read now
    for n in (4, 5, 6): a.push_l(n)
    a.mov_l_from_abs(WG_BUF, 5); a.mov_l_from_abs(WG_LBA, 6); a.mov_b_from_abs(WG_N, 'r4h'); a.mov_b_imm(0, 'r4l')
    a.jsr(IRQ_OFF); a.mov_w_imm(0x0A00, 0); a.mov_w_to_abs(0, DEVCTL); a.mov_w_imm(0xE000, 0); a.mov_w_to_abs(0, IDE + 12)
    a.mov_b_imm(0x80, 'r3h'); a.bsr16('wait'); a.bne16('unsure')
    a.mov_b_rr('r4h', 'r0h'); a.mov_b_imm(0, 'r0l'); a.mov_w_to_abs(0, IDE + 4)
    for r in (6, 8, 10): a.mov_b_rr('r6l', 'r0h'); a.mov_w_to_abs(0, IDE + r); a.shr32(6, 8)
    a.mov_b_rr('r6l', 'r0h'); a.and_b_imm(0x0F, 'r0h'); a.or_b_imm(0xE0, 'r0h'); a.mov_w_to_abs(0, IDE + 12)
    a.mov_w_imm(0x2000, 0); a.mov_w_to_abs(0, IDE + 14)
    a.label('v1'); a.mov_b_imm(0x89, 'r3h'); a.bsr16('wait'); a.bne('unsure')
    a.mov_b_from_abs(IDE + 14, 'r0l'); a.btst_imm(0, 'r0l'); a.bne('unsure')
    a.mov_l_imm(IDE, 3); a.mov_w_imm(256, 2)
    a.label('v2'); a.mov_w_ld(3, 0); a.mov_w_ld(5, 1); a.cmp_w_rr(0, 1); a.beq('v3'); a.mov_b_imm(1, 'r4l')
    a.label('v3'); a.adds2(5); a.dec_w1(2); a.bne('v2')
    a.dec_b('r4h'); a.bne('v1')
    a.mov_w_from_abs(WG_CHECKED, 0); a.inc_w1(0); a.mov_w_to_abs(0, WG_CHECKED); a.bra('vend')
    a.label('unsure'); a.mov_b_imm(2, 'r4l')
    a.label('vend'); a.mov_b_imm(0x80, 'r3h'); a.bsr16('wait')
    a.mov_b_from_abs(IDE + 14, 'r0l'); a.mov_w_imm(0x0800, 0); a.mov_w_to_abs(0, DEVCTL)
    a.raw(bytes.fromhex('7f2f7220')); a.jsr(IRQ_ON); a.mov_b_rr('r4l', 'r0l')
    for n in (6, 5, 4): a.pop_l(n)
    a.rts()
    a.label('wait')                                              # r3h = 80: not busy; 89: not busy and data or an error. Z = yes
    a.mov_b_imm(16, 'r1l'); a.label('w0'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.dec_b('r1l'); a.bne('w0')
    a.mov_l_imm(0x80000, 1)
    a.label('w1'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.btst_imm(7, 'r0l'); a.bne('w2')
    a.btst_imm(0, 'r3h'); a.beq('w3'); a.and_b_imm(9, 'r0l'); a.bne('w3')
    a.label('w2'); a.add_l_imm(0xFFFFFFFF, 1); a.bne('w1'); a.mov_b_imm(1, 'r0l'); a.rts()
    a.label('w3'); a.mov_b_imm(0, 'r0l'); a.rts()
    return a.assemble(), a.labels


def wguard_sites(img):
    """(the writer's WRITE, the file code's look) or None (EX)"""
    w, f = (list(p.finditer(bytes(img[:0xC0000]))) for p in (WRITER, WAITS))
    return (w[0].start(1), f[0].start(1)) if (len(w), len(f)) == (1, 1) else None


def rguard_sites(img):
    """(the reader's READ, its three "done?" looks) or None: EX has another reader, it stays as it is."""
    r, d1, d2 = (list(p.finditer(bytes(img[:0xC0000]))) for p in (READER, DONE1, DONE2))
    return (r[0].start(1), [m.start(1) for m in d1 + d2]) if (len(r), len(d1), len(d2)) == (1, 1, 2) else None


def wake_stub():
    """r0l = 1: sector 0 came out right, the card is left as that way left it. 0: none of the ways did it. Changes er0, er1"""
    a = Asm(WAKE)
    for n in (2, 3, 4, 5, 6): a.push_l(n)
    a.jsr(IRQ_OFF)
    a.mov_w_imm(0x0A00, 0); a.mov_w_to_abs(0, DEVCTL)            # nIEN: no interrupt from the drive
    a.mov_l_imm('table', 5); a.mov_l_imm(WAYS, 6); a.mov_b_imm(1, 'r4l')          # r4l = the way
    a.label('op')
    a.mov_b_ldinc(5, 'r4h'); a.beq16('none')
    a.cmp_b_imm(ord('S'), 'r4h'); a.bne('cmd')
    a.mov_w_imm(0x0E00, 0); a.mov_w_to_abs(0, DEVCTL); a.mov_w_imm(5, 0); a.jsr(DELAY)
    a.mov_w_imm(0x0A00, 0); a.mov_w_to_abs(0, DEVCTL); a.mov_w_imm(PAUSE, 0); a.jsr(DELAY)
    a.bsr16('ready'); a.bra('op')
    a.label('cmd')
    a.bsr16('ready'); a.mov_l_imm(IDE + 2, 3); a.mov_b_imm(7, 'r1l'); a.mov_b_imm(0, 'r0l')
    a.label('reg'); a.mov_b_ldinc(5, 'r0h'); a.mov_w_st(0, 3); a.add_l_imm(2, 3); a.dec_b('r1l'); a.bne('reg')
    a.bsr16('settle')
    a.cmp_b_imm(ord('N'), 'r4h'); a.bne('data'); a.mov_b_from_abs(IDE + 14, 'r0l'); a.bra('op')
    a.label('data')
    a.mov_b_from_abs(IDE + 14, 'r0l')
    a.btst_imm(3, 'r0l'); a.bne('get')
    a.mov_b_from_abs(IDE + 2, 'r0l'); a.mov_b_imm(0xEE, 'r0h'); a.bra('res')     # no data: EE + the error register
    a.label('get')
    a.mov_l_imm(BUF, 2); a.mov_l_imm(IDE, 3); a.mov_w_imm(256, 1)
    a.label('w'); a.mov_w_ld(3, 0); a.mov_w_st(0, 2); a.add_l_imm(2, 2); a.dec_w1(1); a.bne('w')
    a.mov_b_imm(16, 'r2l')                                       # more sectors on offer: take and drop them
    a.label('more'); a.push_l(2); a.bsr16('settle'); a.pop_l(2)
    a.mov_b_from_abs(IDE + 14, 'r0l'); a.btst_imm(3, 'r0l'); a.beq('all')
    a.mov_w_imm(256, 1); a.label('dr'); a.mov_w_ld(3, 0); a.dec_w1(1); a.bne('dr')
    a.dec_b('r2l'); a.bne('more')
    a.label('all')
    a.cmp_b_imm(ord('D'), 'r4h'); a.beq16('op')
    a.mov_b_from_abs(BUF, 'r0h'); a.mov_b_from_abs(BUF + 510, 'r0l')
    a.label('res')
    a.cmp_b_imm(ord('V'), 'r4h'); a.beq('nolog'); a.mov_w_st(0, 6); a.add_l_imm(2, 6); a.label('nolog')
    a.cmp_b_imm(ord('L'), 'r4h'); a.beq16('op')
    a.cmp_b_imm(0xEE, 'r0h'); a.beq('next')
    a.mov_b_from_abs(BUF + 511, 'r0h'); a.add_b_rr('r0h', 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('yes')      # 55 + AA
    a.label('next'); a.inc_b('r4l'); a.bra16('op')
    a.label('yes'); a.extu_w(4); a.mov_w_to_abs(4, WOKE); a.mov_b_imm(1, 'r2l'); a.bra('end')
    a.label('none'); a.mov_b_imm(0, 'r2l')
    a.label('end')
    a.mov_b_from_abs(IDE + 14, 'r0l'); a.mov_w_imm(0x0800, 0); a.mov_w_to_abs(0, DEVCTL)
    a.raw(bytes.fromhex('7f2f7220'))                             # bclr #2,@0xFFFF2F: no old interrupt request left
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, ERROR); a.mov_b_to_abs('r0l', BUSY)
    a.jsr(IRQ_ON); a.mov_b_rr('r2l', 'r0l')
    for n in (6, 5, 4, 3, 2): a.pop_l(n)
    a.rts()
    a.label('settle')                                            # the status is valid 400 ns after a command / the last word
    a.mov_b_imm(16, 'r1l'); a.label('s'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.dec_b('r1l'); a.bne('s')
    a.label('ready'); a.mov_l_imm(0x80000, 1)                    # wait for BSY = 0, not forever
    a.label('r'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.btst_imm(7, 'r0l'); a.beq('rdy')
    a.add_l_imm(0xFFFFFFFF, 1); a.bne('r')
    a.label('rdy'); a.rts()
    a.label('table')
    t = b''.join(b'S' if o == 'S' else o[0].encode() + bytes(o[1:]) for way in WAY for o in way) + bytes(1)
    assert not any(o != 'S' and o[7] not in (0x91, 0x20, 0xEC, 0xEF, 0x40, 0xC6, 0xC4, 0xE7, 0x70) for way in WAY for o in way)
    a.raw(t + bytes(len(t) & 1))
    return a.assemble()


def retab_stub(init):
    """BUF = what the ROM read as sector 0. r0l = 1: sector 0 is written again and reads right. 0: not this fault, or no help.
    r1l = how many of the 256 words must equal the ID block, less 1: 255 after the first round, 249 as the last resort. Changes er0, er1"""
    a = Asm(RETAB)
    for n in (2, 3, 4, 5, 6): a.push_l(n)
    a.sub_l_imm(20, 7); a.mov_l_rr(7, 6)                         # er6 -> the sizes of the four partitions; +16 = the limit
    a.mov_b_imm(0, 'r1h'); a._b(0x6F, 0xE1, 0, 16)               # mov.w r1,@(16,er6)
    a.bsr16('fault'); a.bcc16('no')
    a.mov_l_imm(0, 0); a.bsr16('read'); a.bsr16('fault'); a.bcc16('no')            # the CPU reads: the same?
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', PRESENT); a.jsr(init); a.mov_b_from_abs(PRESENT, 'r0l'); a.beq16('no')
    a.mov_w_imm(PAUSE // 4, 0); a.jsr(DELAY)
    a.mov_l_imm(0, 0); a.bsr16('read'); a.bsr16('fault'); a.bcc16('no')            # reset + init: still the same?
    a.mov_b_from_abs(LBA_MODE, 'r0l'); a.beq16('no')
    a.mov_l_from_abs(CAPACITY, 5); a.cmp_l_imm(0x10000, 5); a.bcs16('no')
    a.sub_l_imm(63, 5); a.mov_l_rr(6, 3); a.mov_b_imm(4, 'r4l')  # as FORMAT: PART_MAX each, the rest in the last one
    a.label('sz'); a.mov_l_rr(5, 0); a.cmp_l_imm(PART_MAX, 0); a.bls('szf'); a.mov_l_imm(PART_MAX, 0)
    a.label('szf'); a.mov_l_st(0, 3); a.sub_l(0, 5); a.add_l_imm(4, 3); a.dec_b('r4l'); a.bne('sz')
    a.bsr16('write')
    a.mov_l_imm(0, 0); a.bsr16('read')
    a.mov_b_from_abs(BUF, 'r0h'); a.mov_b_from_abs(BUF + 510, 'r0l'); a.mov_w_to_abs(0, TREAD); a.cmp_w_imm(0xFA55, 0); a.bne16('no')
    a.mov_l_imm(63, 4); a.mov_l_rr(6, 3); a.mov_w_imm(4, 2)      # awake. er4 = where a partition should start; r2h = the sizes differ
    a.label('walk')
    a.sub_l(5, 5); a.mov_l_from_abs(CAPACITY, 0); a.cmp_l_rr(4, 0); a.bls('end')          # the card ends here
    a.mov_l_rr(4, 0); a.bsr16('read')
    a.mov_b_from_abs(BUF, 'r0l'); a.cmp_b_imm(0xE9, 'r0l'); a.bne('end')
    a.mov_b_from_abs(BUF + 510, 'r0h'); a.mov_b_from_abs(BUF + 511, 'r0l'); a.cmp_w_imm(0x55AA, 0); a.bne('end')
    a.mov_b_from_abs(BUF + 0x14, 'r5h'); a.mov_b_from_abs(BUF + 0x13, 'r5l'); a.mov_w_rr(5, 5); a.bne('end')          # 16-bit size
    a.mov_b_from_abs(BUF + 0x23, 'r0h'); a.mov_b_from_abs(BUF + 0x22, 'r0l'); a.mov_w_rr(0, 13)
    a.mov_b_from_abs(BUF + 0x21, 'r5h'); a.mov_b_from_abs(BUF + 0x20, 'r5l')
    a.label('end')
    a.mov_l_rr(5, 5); a.bne('some')
    a.cmp_l_rr(3, 6); a.beq('yes')                               # not even one partition: a new card, FORMAT is right
    a.label('some')
    a.mov_l_ld_disp(0, 3, 0); a.cmp_l_rr(0, 5); a.beq('same'); a.mov_b_imm(1, 'r2h')
    a.label('same'); a.mov_l_st(5, 3); a.add_l_imm(4, 3); a.add_l_rr(5, 4); a.mov_l_rr(5, 5); a.beq('gap')
    a.dec_b('r2l'); a.bne16('walk'); a.bra('sum')
    a.label('gap'); a.dec_b('r2l'); a.beq('sum')                 # after the last one: no more
    a.mov_l_ld_disp(0, 3, 0); a.beq('g0'); a.mov_b_imm(1, 'r2h'); a.label('g0'); a.mov_l_st(5, 3); a.add_l_imm(4, 3); a.bra('gap')
    a.label('sum'); a.mov_b_rr('r2h', 'r2h'); a.beq('yes'); a.bsr16('write')
    a.label('yes'); a.mov_w_imm(10, 0); a.mov_w_to_abs(0, WOKE); a.mov_b_imm(1, 'r0l'); a.bra('out')
    a.label('no'); a.mov_b_imm(0, 'r0l')
    a.label('out'); a.add_l_imm(20, 7)
    for n in (6, 5, 4, 3, 2): a.pop_l(n)
    a.rts()
    # C set = BUF is the drive's own ID block (the ROM swaps the bytes of that one)
    a.label('fault')
    a.mov_l_imm(BUF, 2); a.mov_l_imm(IDBUF, 3); a.sub_l(4, 4); a.mov_w_imm(256, 1)      # the ROM swaps the bytes of the ID block
    a.label('c'); a.mov_w_ld(2, 0); a.mov_w_ld(3, 5); a.cmp_b_rr('r0h', 'r5l'); a.bne('c1'); a.cmp_b_rr('r0l', 'r5h'); a.bne('c1')
    a.adds1(4)
    a.label('c1'); a.add_l_imm(2, 2); a.add_l_imm(2, 3); a.dec_w1(1); a.bne('c')
    a.mov_w_to_abs(4, SAME)
    a.mov_w_disp(16, 6, 0); a.cmp_w_rr(4, 0); a.rts()          # C = more than the limit are equal
    # one sector, er0 -> BUF
    a.label('read'); a.mov_b_imm(0, 'r1l'); a.mov_b_to_abs('r1l', BUF); a.mov_b_to_abs('r1l', BUF + 510); a.mov_l_imm(BUF, 1); a.push_l(1); a.mov_b_imm(1, 'r1l'); a.jsr(PREAD); a.adds4(7); a.rts()
    # the sizes at er6 -> a table in BUF -> sector 0
    a.label('write')
    for n in (2, 3, 4, 5): a.push_l(n)
    a.mov_l_imm(BUF, 3); a.mov_w_imm(256, 1); a.mov_w_imm(0, 0)
    a.label('z'); a.mov_w_st(0, 3); a.add_l_imm(2, 3); a.dec_w1(1); a.bne('z')
    for o, v in ((0, 0xFA), (510, 0x55), (511, 0xAA)): a.mov_b_imm(v, 'r0l'); a.mov_b_to_abs('r0l', BUF + o)
    a.mov_l_imm(BUF + 0x1BE, 3); a.mov_l_imm(63, 4)
    for i in range(4): a.mov_l_ld_disp(4 * i, 6, 5); a.bsr16('entry')
    a.jsr(IRQ_OFF); a.mov_w_imm(0x0A00, 0); a.mov_w_to_abs(0, DEVCTL)              # nIEN
    a.bsr16('ready')
    for r, v in ((2, 0), (4, 1), (6, 0), (8, 0), (10, 0), (12, 0xE0), (14, 0x30)):
        a.mov_w_imm(v << 8, 0); a.mov_w_to_abs(0, IDE + r)
    a.bsr16('settle'); a.mov_b_from_abs(IDE + 14, 'r0l'); a.btst_imm(3, 'r0l'); a.beq('wx')
    a.mov_l_imm(BUF, 2); a.mov_l_imm(IDE, 3); a.mov_w_imm(256, 1)
    a.label('w'); a.mov_w_ld(2, 0); a.mov_w_st(0, 3); a.add_l_imm(2, 2); a.dec_w1(1); a.bne('w')
    a.bsr16('settle')
    a.label('wx'); a.mov_b_from_abs(IDE + 14, 'r0h'); a.mov_b_from_abs(IDE + 2, 'r0l'); a.mov_w_to_abs(0, TSTAT)
    a.mov_w_imm(0x0800, 0); a.mov_w_to_abs(0, DEVCTL); a.raw(bytes.fromhex('7f2f7220')); a.jsr(IRQ_ON)
    for n in (5, 4, 3, 2): a.pop_l(n)
    a.rts()
    # one entry at er3 (moves on): start er4 (moves on), size er5
    a.label('entry'); a.mov_l_rr(5, 5); a.beq16('e0')
    a.mov_b_imm(6, 'r0l'); a.cmp_l_imm(0xFFFF, 5); a.bhi('ty'); a.mov_b_imm(4, 'r0l'); a.cmp_l_imm(0x7FFF, 5); a.bhi('ty'); a.mov_b_imm(1, 'r0l')
    a.label('ty'); a.mov_b_st_disp('r0l', 4, 3)
    for o, n in ((8, 4), (12, 5)):                               # little endian
        a.mov_b_st_disp('r%dl' % n, o, 3); a.mov_b_st_disp('r%dh' % n, o + 1, 3)
        a.mov_w_rr(8 + n, 0); a.mov_b_st_disp('r0l', o + 2, 3); a.mov_b_st_disp('r0h', o + 3, 3)
    a.mov_l_rr(4, 0); a.bsr16('chs')
    a.add_l_rr(5, 4); a.add_l_imm(4, 3); a.mov_l_rr(4, 0); a.sub_l_imm(1, 0); a.bsr16('chs'); a.sub_l_imm(4, 3)
    a.label('e0'); a.add_l_imm(16, 3); a.rts()
    a.label('chs')                                               # sector er0 -> head, sector + cylinder bits 8-9, cylinder at er3 + 1
    a.mov_w_from_abs(SPT, 1); a.extu_l(1); a.jsr(DIVU); a.inc_b('r1l'); a.mov_b_rr('r1l', 'r2l'); a.push_l(2)
    a.mov_w_from_abs(HEADS, 1); a.extu_l(1); a.jsr(DIVU); a.pop_l(2); a.mov_b_st_disp('r1l', 1, 3)
    a.cmp_l_imm(1023, 0); a.bls('cy'); a.mov_l_imm(1023, 0)
    a.label('cy'); a.mov_b_st_disp('r0l', 3, 3)
    for _ in range(6): a.shll_b('r0h')
    a.or_b_rr('r0h', 'r2l'); a.mov_b_st_disp('r2l', 2, 3); a.rts()
    a.label('settle')                                            # as in WAKE
    a.mov_b_imm(16, 'r1l'); a.label('s'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.dec_b('r1l'); a.bne('s')
    a.label('ready'); a.mov_l_imm(0x80000, 1)
    a.label('r'); a.mov_b_from_abs(DEVCTL, 'r0l'); a.btst_imm(7, 'r0l'); a.beq('rdy'); a.add_l_imm(0xFFFFFFFF, 1); a.bne('r')
    a.label('rdy'); a.rts()
    return a.assemble()


def mount_stub(mount, entries, init):
    a = Asm(STUB2)
    a.mov_b_from_abs(DRIVE_TYPE, 'r0l'); a.beq('ata'); a.jmp(mount)      # Zip: Roland's way
    a.label('ata')
    a.mov_w_from_abs(LOG_ID, 0); a.cmp_w_imm(LOG_MAGIC, 0); a.beq16('go')
    a.sub_l(0, 0)
    for i in range(3): a.mov_l_to_abs(0, LOG + 4 * i)
    a.mov_l_to_abs(0, WLOG); a.mov_b_to_abs('r0l', WLOG + 4)
    for o in range(RG_LBA, WG_END, 4): a.mov_l_to_abs(0, o)
    a.mov_w_imm(LOG_MAGIC, 0); a.mov_w_to_abs(0, LOG_ID); a.bsr16('clear')
    a.label('go')
    a.mov_l_from_abs(WRITE, 0); a.cmp_l_imm(0x5A000000 | ROM_WRITE, 0); a.bne('wrok')      # only on the boot ROM we know
    a.mov_l_from_abs(WR_GO, 0); a.cmp_l_imm(WR_CHECK, 0); a.bne('wrok')
    a.mov_l_imm(0x5A000000 | PWRITE, 0); a.mov_l_to_abs(0, WRITE); a.mov_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', WR_ON)
    a.label('wrok')
    a.mov_w_from_abs(IDBUF, 0); a.mov_w_to_abs(0, IDW)           # first + last word of the drive's IDENTIFY block
    a.mov_w_from_abs(IDBUF + 510, 0); a.mov_w_to_abs(0, IDW + 2)
    a.push_l(2); a.mov_w_imm(ROUNDS, 2)                          # r2l = rounds left, r2h = partitions the table lists
    a.label('round')
    a.mov_l_imm(0, 0); a.bsr16('read')
    a.mov_b_from_abs(BUF, 'r0h'); a.mov_b_from_abs(BUF + 510, 'r0l'); a.mov_w_to_abs(0, NOW)
    a.mov_b_rr('r1h', 'r1h'); a.bne16('bad')
    a.mov_b_imm(0, 'r2h')
    for i in range(4):
        a.mov_w_from_abs(BUF + 0x1CA + 16 * i, 0); a.mov_w_from_abs(BUF + 0x1CC + 16 * i, 1); a.or_w_rr(1, 0)
        a.beq('p%d' % i); a.inc_b('r2h'); a.label('p%d' % i)
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', RERR)
    a.push_l(2); a.jsr(mount); a.pop_l(2)
    a.mov_b_to_abs('r0l', LOG + 10)
    a.mov_b_from_abs(entries, 'r0h'); a.cmp_b_imm(0xF0, 'r0h'); a.beq('less')      # F0 = not one mounted
    a.cmp_b_rr('r2h', 'r0l'); a.bcc16('good')                    # count >= listed
    a.label('less'); a.mov_b_imm(4, 'r1h')                       # 4: partitions missing
    a.label('bad')
    a.cmp_b_imm(ROUNDS, 'r2l'); a.bne16('logged')                # the first bad round goes in the log (LAB > CARD LOG)
    a.mov_b_to_abs('r1h', LOG); a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', LOG + 1)
    a.mov_w_from_abs(ERROR, 0); a.mov_w_to_abs(0, LOG + 2)
    a.mov_l_from_abs(CAPACITY, 0); a.mov_l_to_abs(0, LOG + 4)
    a.mov_w_from_abs(NOW, 0); a.mov_w_to_abs(0, LOG + 8)
    a.mov_b_to_abs('r2h', LOG + 11); a.bsr16('clear')
    a.label('logged')
    a.bsr16('row')
    a.mov_b_from_abs(LOG + 1, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', LOG + 1)
    a.dec_b('r2l'); a.beq16('last')
    a.cmp_b_imm(2, 'r2l'); a.bne('same')                         # five bad rounds: from now on the CPU reads (PREAD)
    a.mov_l_from_abs(READ, 0); a.cmp_l_imm(0x5A000000 | ROM_READ, 0); a.bne('same')
    a.mov_l_imm(0x5A000000 | PREAD, 0); a.mov_l_to_abs(0, READ); a.mov_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', BY)
    a.label('same')
    # before the next round (r2l = rounds left). Before the last one, if sector 0 has data but no 55 AA (tester: every sector gives
    # the same wrong data, v2.05): WAKE tries other kinds of read. Else: reset the card before every other round
    a.push_l(2)
    a.cmp_b_imm(3, 'r1h'); a.bne('plain'); a.mov_b_from_abs(NOW, 'r0l'); a.beq('plain')
    a.cmp_b_imm(ROUNDS - 1, 'r2l'); a.bne('later')               # after the first round: the FC1307A's fault?
    a.push_w(1); a.mov_b_imm(255, 'r1l'); a.jsr(RETAB); a.pop_w(1); a.mov_b_rr('r0l', 'r0l'); a.bne('woke'); a.bra('plain')
    a.label('later'); a.cmp_b_imm(1, 'r2l'); a.bne('plain')
    a.jsr(WAKE); a.mov_b_rr('r0l', 'r0l'); a.bne('woke')
    a.push_w(1); a.mov_b_imm(249, 'r1l'); a.jsr(RETAB); a.pop_w(1); a.mov_b_rr('r0l', 'r0l'); a.bne('woke')      # no kind of read helped
    a.bsr16('reset'); a.beq('gone'); a.bra('pause')              # nothing helped: back to the state Roland's init leaves
    a.label('woke'); a.pop_l(2); a.jmp('round')
    a.label('plain')
    a.cmp_b_imm(1, 'r1h'); a.beq('again'); a.btst_imm(0, 'r2l'); a.bne('pause')
    a.label('again'); a.bsr16('reset'); a.bne('pause')
    a.label('gone'); a.pop_l(2); a.bra16('none')
    a.label('pause'); a.mov_w_imm(PAUSE, 0); a.jsr(DELAY); a.pop_l(2)
    a.jmp('round')
    a.label('last')
    a.cmp_b_imm(3, 'r1h'); a.beq('empty'); a.bcs('none')         # it hangs / only errors: no disk, never "format"
    a.mov_b_from_abs(LOG + 10, 'r0l')
    a.mov_b_from_abs(entries, 'r0h'); a.cmp_b_imm(0xF0, 'r0h'); a.bne('good')
    a.mov_w_from_abs(ERROR, 1); a.beq('ok')
    a.btst_imm(7, 'r1h'); a.beq('none')                          # 80xx = the OS's own "not formatted": FORMAT is right,
    a.mov_b_from_abs(RERR, 'r0h'); a.beq('ok')                   # unless a read failed: with less than 4 partitions 8017 hides that
    a.label('none')
    a.mov_w_imm(0, 0); a.mov_b_to_abs('r0l', BUSY); a.bra('ok')
    a.label('empty'); a.push_l(2); a.jsr(mount); a.pop_l(2)      # a new card: Roland's result, FORMAT
    a.label('ok'); a.pop_l(2)                                    # r0l = the count, as Roland's
    a.bra16('swap')
    # mounted. If PREAD did it: is the ROM's read right by now? Asked with a sector it has not just seen (the first partition's
    # boot sector). If not, PREAD stays: the OS must never load a file table through a read that lies, it writes it back later
    a.label('good')
    a.cmp_b_imm(ROUNDS, 'r2l'); a.beq('g1'); a.push_l(0); a.bsr16('row'); a.pop_l(0)      # log the try that worked: FA55
    a.label('g1')
    a.mov_l_from_abs(READ, 1); a.cmp_l_imm(0x5A000000 | PREAD, 1); a.bne('ok')
    a.push_l(0); a.mov_w_from_abs(ERROR, 0); a.push_w(0)
    a.mov_l_imm(0, 0); a.bsr16('read'); a.mov_b_rr('r1h', 'r1h'); a.bne('keep')
    a.mov_b_from_abs(BUF + 0x1C9, 'r0h'); a.mov_b_from_abs(BUF + 0x1C8, 'r0l'); a.mov_w_rr(0, 8)
    a.mov_b_from_abs(BUF + 0x1C7, 'r0h'); a.mov_b_from_abs(BUF + 0x1C6, 'r0l'); a.cmp_l_imm(0, 0); a.beq('keep')
    a.mov_l_imm(0x5A000000 | ROM_READ, 1); a.mov_l_to_abs(1, READ)
    a.bsr16('read'); a.mov_b_rr('r1h', 'r1h'); a.bne('back')
    a.mov_b_from_abs(BUF, 'r0l'); a.cmp_b_imm(0xE9, 'r0l'); a.beq('keep')
    a.label('back'); a.mov_l_imm(0x5A000000 | PREAD, 1); a.mov_l_to_abs(1, READ)
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', BUSY)
    a.label('keep')
    a.pop_w(0); a.mov_w_to_abs(0, ERROR); a.mov_l_from_abs(READ, 1); a.mov_b_imm(1, 'r0l')
    a.cmp_l_imm(0x5A000000 | PREAD, 1); a.beq('cpu'); a.mov_b_imm(2, 'r0l')
    a.label('cpu'); a.mov_b_to_abs('r0l', BY)                    # 1 = the CPU reads from now on, 2 = back to the ROM's read
    a.pop_l(0); a.bra16('ok')
    # one sector (er0) to BUF; r1h = 0 good, 1 it hangs, 2 a read error (800E: the size it gave is wrong), 3 no 55 AA mark.
    # EEh first, so "nothing arrived" (EEEE in the log) and wrong data are not the same thing
    a.label('read')
    a.push_l(2); a.push_l(0)
    a.mov_b_imm(0xEE, 'r0l')
    for o in (0, 510, 511): a.mov_b_to_abs('r0l', BUF + o)
    a.pop_l(0); a.mov_l_imm(BUF, 2); a.push_l(2); a.mov_b_imm(1, 'r1l'); a.jsr(READ); a.adds4(7)
    a.mov_w_imm(2000, 2)                                         # wait like the OS does (0x106142), but shorter
    a.label('w'); a.mov_b_from_abs(BUSY, 'r0l'); a.beq('done')
    a.push_l(2); a.mov_w_imm(5, 0); a.jsr(DELAY); a.pop_l(2)
    a.dec_w1(2); a.bne('w')
    a.pop_l(2); a.mov_b_imm(1, 'r1h'); a.rts()
    a.label('done'); a.pop_l(2)
    a.mov_b_imm(2, 'r1h'); a.mov_w_from_abs(ERROR, 0); a.bne('rx')
    a.mov_b_imm(3, 'r1h')
    a.mov_b_from_abs(BUF + 510, 'r0l'); a.mov_b_from_abs(BUF + 511, 'r0h'); a.add_b_rr('r0h', 'r0l')
    a.cmp_b_imm(0xFF, 'r0l'); a.bne('rx')                        # 55 + AA, in either byte order
    a.mov_b_imm(0, 'r1h')
    a.label('rx'); a.rts()
    a.label('reset')                                             # reset the card and ask who it is once more; Z set = it is gone
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', PRESENT); a.jsr(init); a.mov_b_from_abs(PRESENT, 'r0l'); a.rts()
    a.label('row')                                               # what this round read -> its row in the log
    a.mov_b_imm(ROUNDS, 'r0l'); a.sub_b_rr('r2l', 'r0l'); a.extu_w(0); a.extu_l(0); a.shll_l(0); a.add_l_imm(ROWS, 0)
    a.push_l(2); a.mov_w_from_abs(NOW, 2); a.mov_w_st(2, 0); a.pop_l(2); a.rts()
    # the OS works on list entry 0 only: the partition asked for (PSEL) trades places with it
    a.label('swap')
    a.push_l(0); a.push_l(1); a.push_l(2); a.push_l(3)
    a.mov_b_rr('r0l', 'r0h'); a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', PNOW); a.mov_b_to_abs('r0h', PCNT)
    a.mov_b_rr('r0h', 'r0h'); a.beq16('swx')
    a.mov_l_imm(entries, 3); a.mov_w_from_abs(PSEL, 2); a.cmp_b_imm(0xB1, 'r2h'); a.bne('swn')
    a.mov_b_rr('r2l', 'r2l'); a.beq('swn'); a.cmp_b_rr('r0h', 'r2l'); a.bcc('swn')       # not the first, and the list has it
    a.mov_b_rr('r2l', 'r1l'); a.mov_l_rr(3, 2)
    a.label('sw1'); a.add_l_imm(36, 2); a.dec_b('r1l'); a.bne('sw1')
    a.mov_b_ld(2, 'r1l'); a.and_b_imm(0xF0, 'r1l'); a.cmp_b_imm(0xF0, 'r1l'); a.beq('swn')      # F0 = it did not mount
    a.push_l(3); a.push_l(4); a.mov_b_imm(9, 'r4l')
    a.label('sw2'); a.mov_l_ld(2, 0); a.mov_l_ld(3, 1); a.mov_l_st(1, 2); a.mov_l_st(0, 3); a.add_l_imm(4, 2); a.add_l_imm(4, 3)
    a.dec_b('r4l'); a.bne('sw2'); a.pop_l(4); a.pop_l(3)
    a.label('swn'); a.mov_b_ld(3, 'r0l')
    for _ in range(4): a.shlr_b('r0l')
    a.inc_b('r0l'); a.mov_b_to_abs('r0l', PNOW)
    a.label('swx'); a.pop_l(3); a.pop_l(2); a.pop_l(1); a.pop_l(0); a.rts()
    a.label('clear'); a.sub_l(0, 0)
    for i in range(3): a.mov_l_to_abs(0, ROWS + 4 * i)
    a.mov_w_to_abs(0, ROWS + 12); a.mov_b_to_abs('r0l', BY); 
    for o in range(WOKE, TREAD + 2, 2): a.mov_w_to_abs(0, o)
    a.rts()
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
    code2 = mount_stub(mount, int.from_bytes(e.group()[2:], "big"), labels['z%X' % INIT])
    for at, c, room in ((STUB, code, 0x100), (PREAD, pread_stub(), 0x200), (STUB2, code2, 0x600), (WAKE, wake_stub(), 0x400), (RETAB, retab_stub(labels['z%X' % INIT]), 0x480),
                        (CYL, cyl_stub()[0], 0x80), (PWRITE, pwrite_stub(), 0x200)) + (((RGUARD, rguard_stub()[0], 0x200), (WGUARD, wguard_stub()[0], 0x400)) if rguard_sites(img) and wguard_sites(img) else ()):
        o = at - FLASH
        if any(img[o:o + room]): raise ValueError('stub area %06X is not free in this image' % at)
        if len(c) > room: raise ValueError('stub %06X is too long: %d bytes' % (at, len(c)))
        img[o:o + len(c)] = c
    img[s:s + 4] = b'\x5e' + STUB2.to_bytes(3, 'big')
    rs, ws = rguard_sites(img), wguard_sites(img)
    if rs and ws:
        wl = wguard_stub()[1]; put = lambda o, l: img.__setitem__(slice(o, o + 4), b'\x5e' + wl[l].to_bytes(3, 'big'))
        put(rs[0], 'wread'); put(ws[0], 'wguard')
        for o, l in [(o, 'wdone') for o in rs[1]] + [(ws[1], 'wfile')]: put(o, l); img[o + 4:o + 6] = bytes(2)
    if img.count(DIRTY) != 1: raise ValueError('expected 1 FAT mark check, found %d: unknown OS' % img.count(DIRTY))
    img[img.index(DIRTY) + 6] = 0x40
    kind = [t for t in (CYL_105, CYL_EX) if all(img.count(p) == 1 for p in t.values())]
    if len(kind) != 1: raise ValueError('partition table code not found: unknown OS')
    for k, p in kind[0].items(): o = img.index(p); img[o:o + 4] = b'\x5e' + cyl_stub()[1][k].to_bytes(3, 'big')
    big = list(re.finditer(rb'\x18\x00\x0c.\x5e(\x10\x5b\xa8|\x10\x58\xcc)\x0c.\x47', bytes(img), re.S))       # FORMAT DISK: r0h = 0 -> 1
    if len(big) != 1: raise ValueError('expected 1 FORMAT call, found %d: unknown OS' % len(big))
    img[big[0].start():big[0].start() + 2] = b'\xf0\x01'
    for v, ss in found.items():
        for s in ss:
            img[s - FLASH + 1:s - FLASH + 4] = labels['z%X' % v].to_bytes(3, 'big')
    return bytes(img), found


def is_patched(img):
    return TAG in img[STUB - FLASH:STUB - FLASH + 0x100]


# ---- stock Roland OS + CF, as SP808.PRG (layout and accept rules: make_prg.py) ----
SIZE = 0xC0000
VER_HDR = (0x0E, 0xBFFEE)                                         # version word in the header + its trailer copy
STOCK = {1050: ('SP-808 OS 1.05', 0x26670, 1053),                # running-version immediate (mov.w #ver,r0), new version (+1 = before cf_menu)
         1001: ('SP-808EX OS 1.001', 0x2CCAE, 1004)}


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
    cf_menu.patch(out, ver)                                        # partitions in the System Edit Menu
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
