"""Partitions on Roland's stock OS (1.05 / SP-808EX 1.001) with a CF or SD card: four new rows at the end of the System Edit Menu,
"Open Partition 1?" to "4?" (EX: items 12-15, 1.05: items 11-14), and a fifth, "Change the Card?" (EX: 16, 1.05: 15): save, close the disk, wait for YES, then look for
the drive from the start, as at power-on. Same way as LAB > PARTITIONS in Rosetta: Roland's own eject screen asks about the
song and saves it, but its last step opens the other partition instead of ejecting. Used by cf_patch.stock(); needs the mount code of cf_patch.

The menu list (6 bytes a row: number of the screen, text) moves to free flash. Our rows carry a number no screen has (0E01-0E05) and Roland's flag 40h, which
sends the choice to the menu's own handler: the hook there takes ours and leaves the rest to Roland."""
import struct
from h8asm import Asm

BASE, ROOM, ROWS = 0x1B8000, 0x600, 5
ROW_TEXT = ['Open Partition %d?' % n for n in (1, 2, 3, 4)] + ['Change the Card?']
CHANGE = 5                                 # that row; PEND 5204h
CLEAR, AT, STR = 0x4003D4, 0x400434, 0x400440              # boot ROM: clear the screen, r0 = row / column, text
ARM, PEND = 0x401070, 0x401072             # words, 5200h + 0-4: chosen in the menu / the eject screen on show is for a switch (Zip IDENTIFY space: free on a card)
TYPE, PNOW, PCNT, PSEL = 0x401014, 0x40106E, 0x40106F, 0x40106A         # as in cf_patch
OS = {
    1050: dict(list_ptr=0x167316, list=0x1625D0, rows=10, menu=(0x12C27C, '69607920004c'), sel=0x4278DE, sel_reg=0, menu_out=0x12C2EA,
               goto=0x13FC0E, popup=0x14D1F4, conf=(0x148528, '6a280043b3f3'), eject=(0x1484D2, '6b200042740c55bc'), flag=0x42740C, save_eject=0x148496,
               save=0x14845A, wait=0x106142, off=0x12F476, disk=0x40F937, state=0x42790C, lamp=None, forget=0x13405E, mount=0x10570C,
               entry=0x40F426, make=0x1482EA, make_push=(4, 5), yesno=0x1485DE),
    1001: dict(list_ptr=0x178C32, list=0x1739CA, rows=11, menu=(0x132C1C, '6b2600427c5c7926004c'), sel=0x427C5C, sel_reg=6, menu_out=0x132C88,
               goto=0x1470B4, popup=0x1543B4, conf=(0x14F994, '6a280043b7c7'), eject=(0x14F93C, '6b200042762855c2'), flag=0x427628, save_eject=0x14F906,
               save=0x14F8CA, wait=0x105E80, off=0x13605A, disk=0x40FA8B, state=0x427C8A, lamp=0x427C5A, forget=0x13ADAC, mount=0x105420,
               entry=0x40F57A, make=0x14F74C, make_push=(4, 5, 6), yesno=0x14FA4A),
}


def code(o, items):
    a = Asm(BASE); conf = int(o['conf'][1][4:], 16)
    # ---- the menu's handler: a row was chosen
    a.label('menu')
    a.mov_w_from_abs(o['sel'], o['sel_reg']); r = 'r%d' % o['sel_reg']
    a.cmp_b_imm(0x0E, r + 'h'); a.beq('ours')
    a.cmp_w_imm(0x4C, o['sel_reg']); a.rts()                        # Roland's compare; the branch after it follows
    a.label('ours'); a.adds4(7)                                     # not back into the handler: to its end
    a.push_l(2); a.push_l(3)
    a.mov_b_rr(r + 'l', 'r2l')                                      # 1-4
    a.mov_l_imm('m_zip', 3); a.mov_b_from_abs(TYPE, 'r0l'); a.bne16('say')
    a.mov_l_imm('m_disk', 3); a.mov_b_from_abs(o['disk'], 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne16('say')
    a.mov_w_from_abs(o['state'], 0); a.btst_imm(7, 'r0l'); a.beq16('say')      # without it the eject screen ejects at once
    a.cmp_b_imm(CHANGE, 'r2l'); a.beq('arm')
    a.mov_l_imm('m_none', 3); a.mov_b_from_abs(PCNT, 'r0l'); a.cmp_b_rr('r2l', 'r0l'); a.bcs16('say')      # the card has less
    a.mov_l_imm('m_open', 3); a.mov_b_from_abs(PNOW, 'r0l'); a.cmp_b_rr('r2l', 'r0l'); a.beq16('say')
    a.label('arm'); a.add_b_imm(0xFF, 'r2l'); a.mov_b_imm(0x52, 'r2h'); a.mov_w_to_abs(2, ARM)
    a.mov_w_imm(2, 0); a.jsr(o['goto'])                             # the eject screen, as the drive's button asks for it
    a.mov_w_rr(0, 0); a.bne('mx'); a.mov_w_to_abs(0, ARM)           # refused: nothing under way
    a.bra('mx')
    a.label('say'); a.mov_l_rr(3, 0); a.jsr(o['popup'])
    a.label('mx'); a.pop_l(3); a.pop_l(2); a.jmp(o['menu_out'])
    # ---- the eject screen comes up: is it for us? A switch always asks about the song, also with SongSave Confirm off
    a.label('conf')
    a.push_l(1)
    a.mov_w_from_abs(ARM, 1); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, ARM)
    a.cmp_b_imm(0x52, 'r1h'); a.beq('cf_on')
    a.mov_w_to_abs(0, PEND); a.mov_b_from_abs(conf, 'r0l'); a.bra('cf_x')
    a.label('cf_on'); a.mov_w_to_abs(1, PEND); a.mov_b_imm(1, 'r0l')
    a.label('cf_x'); a.pop_l(1); a.rts()
    # ---- its last step: save + eject, or save + open the other one
    a.label('eject')
    a.mov_w_from_abs(PEND, 0); a.cmp_b_imm(0x52, 'r0h'); a.beq('ej_sw')
    a.mov_w_from_abs(o['flag'], 0); a.jmp(o['save_eject'])
    a.label('ej_sw')
    a.mov_b_imm(0xB1, 'r0h'); a.push_w(0); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, PEND)
    a.mov_w_from_abs(o['flag'], 0); a.jsr(o['save'])                # PSEL is still the old one
    a.pop_w(0); a.mov_w_to_abs(0, PSEL)
    a.jsr(o['wait'])                                                # the drive is done writing
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', 0x401000); a.jsr(o['off'])                  # as Roland's eject, without the eject command
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', o['disk'])
    a.mov_w_from_abs(o['state'], 0); a.and_b_imm(0xFE, 'r0h'); a.and_b_imm(0x7F, 'r0l'); a.mov_w_to_abs(0, o['state'])
    if o['lamp']: a.bclr_abs(6, o['lamp'])
    a.jsr(o['forget'])                                              # the song list in the buffer is the old partition's
    a.mov_b_from_abs(PSEL + 1, 'r0l'); a.cmp_b_imm(CHANGE - 1, 'r0l'); a.beq('change')
    a.jsr(o['mount'])                                               # Roland's code goes on by the result (load screen)
    a.mov_b_from_abs(o['disk'], 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('ej_x')
    a.bsr16('empty'); a.mov_b_rr('r0l', 'r0l'); a.beq('ej_x'); a.bsr16('make')
    a.label('ej_x'); a.rts()
    a.label('change')                                               # everything is saved and closed: nothing touches the drive until YES
    a.mov_w_imm(0xB100, 0); a.mov_w_to_abs(0, PSEL)                 # the new card opens on its first partition
    a.jsr(CLEAR)
    for i in range(3): a.mov_w_imm(i << 8 | 2, 0); a.jsr(AT); a.mov_l_imm('c%d' % i, 0); a.jsr(STR)
    a.label('ch_w'); a.jsr(o['yesno']); a.mov_w_rr(0, 0); a.beq('ch_w')      # Roland's: waits until both keys are up, then for one; 1 = YES
    a.jsr(CLEAR)
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', 0x401001)          # no drive known: the boot ROM resets the bus and looks what is there
    a.jmp(o['mount'])                                               # no card: Roland's Insert screen, it goes on looking. Files are never made here
    a.label('make')                                                 # FORMAT's second half: it makes the song list and song 0 on the first partition only
    for n in o['make_push']: a.push_l(n)
    a.mov_b_imm(0, 'r%dl' % o['make_push'][-1] if len(o['make_push']) == 3 else 'r4l'); a.mov_w_imm(0, 5); a.jmp(o['make'])       # it pops them and returns
    a.label('empty')                                                # r0l = 1: the whole root directory could be read and no name starts with SONG
    a.push_l(2); a.push_l(3); a.push_l(4)
    a.mov_l_from_abs(o['entry'] + 22, 3); a.mov_l_from_abs(o['entry'] + 28, 4)
    a.label('em_s'); a.cmp_l_rr(4, 3); a.bcc('em_yes')
    a.mov_l_imm(0x5E0000, 2); a.push_l(2); a.mov_l_rr(3, 0); a.mov_b_imm(1, 'r1l'); a.jsr(0x4003A8); a.adds4(7)
    a.jsr(o['wait'])
    a.mov_b_from_abs(0x401000, 'r0l'); a.bne('em_no'); a.mov_w_from_abs(0x40101E, 0); a.bne('em_no')
    a.mov_l_imm(0x5E0000, 2)
    a.label('em_e'); a.mov_l_ld(2, 0); a.cmp_l_imm(0x534F4E47, 0); a.beq('em_no')
    a.add_l_imm(32, 2); a.cmp_l_imm(0x5E0200, 2); a.bcs('em_e')
    a.add_l_imm(1, 3); a.bra('em_s')
    a.label('em_yes'); a.mov_b_imm(1, 'r0l'); a.bra('em_x')
    a.label('em_no'); a.mov_b_imm(0, 'r0l')
    a.label('em_x'); a.pop_l(4); a.pop_l(3); a.pop_l(2); a.rts()
    # ---- data
    a.align2(); a.label('list'); a.raw(items)
    for i in range(ROWS): a.raw(struct.pack('>H', 0x4E01 + i)); a.dc_l('t%d' % i)
    a.raw(bytes.fromhex('ffff00000000'))
    texts = dict(m_zip=("Can't Execute.", '(CF/SD Card Only)'), m_disk=('No Disk is Open.',), m_none=('Not on this Card.',), m_open=('Already Open.',))
    for k, t in texts.items():                                      # Roland's message box: x, y, text
        a.align2(); a.label(k); a.raw(bytes.fromhex('5808000500780016'))
        for i, s in enumerate(t):
            a.raw(struct.pack('>HH', 14 + (18 - len(s)) * 4, (0x48 + 8 * i) if len(t) > 1 else 0x4C)); a.dc_l('%s%d' % (k, i))
        a.raw(bytes.fromhex('f800000000000000'))
    for i, s in enumerate(ROW_TEXT): a.label('t%d' % i); a.string(s)
    for i, s in enumerate(('TAKE THE CARD OUT', 'PUT THE NEW ONE IN', 'THEN PRESS YES')): a.label('c%d' % i); a.string(s)
    for k, t in texts.items():
        for i, s in enumerate(t): a.label('%s%d' % (k, i)); a.string(s)
    return a.assemble(), a.labels


def patch(img, ver):
    """stock image (bytearray, already CF patched) -> labels; raises if anything is not where it should be"""
    o = OS[ver]; at = lambda x: x - 0x100000
    n = 6 * (o['rows'] + 1); items = bytes(img[at(o['list']):at(o['list']) + n])
    if items[:2] != b'\xff\xfe' or img[at(o['list']) + n:at(o['list']) + n + 2] != b'\xff\xff' or img[at(o['list_ptr']):at(o['list_ptr']) + 4] != struct.pack('>I', o['list']):
        raise ValueError('System Edit Menu not found: unknown OS')
    c, labels = code(o, items)
    if len(c) > ROOM: raise ValueError('partition menu is too long: %d bytes' % len(c))
    if any(img[at(BASE):at(BASE) + ROOM]): raise ValueError('area %06X is not free in this image' % BASE)
    for k in ('menu', 'conf', 'eject'):
        s, old = o[k]; old = bytes.fromhex(old)
        if img[at(s):at(s) + len(old)] != old: raise ValueError('%s code not found at %06X: unknown OS' % (k, s))
        img[at(s):at(s) + len(old)] = b'\x5e' + labels[k].to_bytes(3, 'big') + bytes(len(old) - 4)
    img[at(BASE):at(BASE) + len(c)] = c
    img[at(o['list_ptr']):at(o['list_ptr']) + 4] = struct.pack('>I', labels['list'])
    return labels
