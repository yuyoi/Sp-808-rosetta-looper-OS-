"""Draws the wiring pictures: wiring_1_board.png, wiring_2_screen.png, wiring_3_audio.png. usage: python wiring.py [outdir]"""
import sys, os
from PIL import Image, ImageDraw, ImageFont
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
C = dict(black='#111111', brown='#7a4a21', red='#e02020', orange='#ff8a00', yellow='#f2cf00', green='#1f9e3d',
         blue='#1f5fe0', violet='#8a35c9', grey='#8d949c', white='#ffffff')
LEFT = '3V3 3V3 RST 4 5 6 7 15 16 17 18 8 3 46 9 10 11 12 13 14 5V GND'.split()
RIGHT = 'GND TX RX 1 2 42 41 40 39 38 37 36 35 0 45 48 47 21 20 19 GND GND'.split()
F = lambda s, b=True: ImageFont.truetype('C:/Windows/Fonts/' + ('segoeuib.ttf' if b else 'segoeui.ttf'), s)


def canvas(w, h, title, sub):
    im = Image.new('RGB', (w, h), '#f7f5ef'); d = ImageDraw.Draw(im)
    d.text((50, 28), title, font=F(58), fill='#111'); d.text((50, 102), sub, font=F(34, False), fill='#333'); return im, d


def wire(d, pts, col, w=13):
    for c, k in (('#f7f5ef', w + 12), ('#333', w + 3), (C[col], w)):
        d.line(pts, fill=c, width=k, joint='curve')
        for x, y in (pts[0], pts[-1]): d.ellipse((x - k / 2, y - k / 2, x + k / 2, y + k / 2), fill=c)


def esp(d, x, y, w, step, used, name):
    h = step * 22 + 40; pos = {}
    d.rounded_rectangle((x, y, x + w, y + h), 18, fill='#22262c')
    d.rounded_rectangle((x + w / 2 - 80, y - 34, x + w / 2 + 80, y + 60), 8, fill='#b9bdc2'); d.text((x + w / 2, y + 14), 'antenna', font=F(26), fill='#222', anchor='mm')
    d.rounded_rectangle((x + w / 2 - 60, y + h - 40, x + w / 2 + 60, y + h + 26), 8, fill='#cfd3d8'); d.text((x + w / 2, y + h - 6), 'USB', font=F(28), fill='#222', anchor='mm')
    for i, t in enumerate(name.split('|')): d.text((x + w / 2, y + h / 2 - 40 + i * 44), t, font=F(36), fill='white', anchor='mm')
    for side, names in (('L', LEFT), ('R', RIGHT)):
        for i, n in enumerate(names):
            px, py = (x if side == 'L' else x + w), y + 38 + i * step; pos[side, i] = (px, py); on = (side, i) in used
            d.ellipse((px - 11, py - 11, px + 11, py + 11), fill='#e8c34a' if on else '#6b7078')
            d.text((px + (24 if side == 'L' else -24), py), n, font=F(32 if on else 25, on), fill='white' if on else '#8b9098', anchor='lm' if side == 'L' else 'rm')
            if not on:
                for a in (-1, 1): d.line((px - 7, py - 7 * a, px + 7, py + 7 * a), fill='#ff4040', width=3)
    return pos


def screen_pic():
    im, d = canvas(1500, 1640, '2. Screen to ESP 1', 'Header C has the same order as the screen. Red X = leave empty. ESP drawn antenna up.')
    step = 50; ex, ey, ew = 560, 250, 380
    L = [('GND', 'black', 21), ('3V3', 'red', 0), ('CS', 'orange', 14), ('RS', 'yellow', 15), ('WR', 'green', 16), ('RD', 'blue', 17), ('RST', 'violet', 18), ('LED', 'grey', 21)]
    R = [('DB0', 'brown', 5), ('DB1', 'red', 6), ('DB2', 'orange', 7), ('DB3', 'yellow', 8), ('DB4', 'green', 9), ('DB5', 'blue', 15), ('DB6', 'violet', 16), ('DB7', 'grey', 3)]
    p = esp(d, ex, ey, ew, step, {('L', a[2]) for a in L} | {('R', a[2]) for a in R}, 'ESP 1|SCREEN|(N16R8)')
    y0 = 500; g = 68
    for x, t in ((40, 'RIBBON 1'), (1250, 'RIBBON 2')): d.text((x, y0 - 160), t, font=F(38), fill='#111'); d.text((x, y0 - 110), 'screen pins', font=F(28, False), fill='#333'); d.text((x, y0 - 76), '1 to 8' if x < 99 else '9 to 16', font=F(28, False), fill='#333')
    for x in (30, 1290): d.rounded_rectangle((x, y0 - 40, x + 180, y0 + 7 * g + 40), 14, fill='#b3202a')
    laneL = {0: 270, 1: 500, 2: 480, 3: 445, 4: 410, 5: 375, 6: 340, 7: 305}
    for i, (n, c, t) in reversed(list(enumerate(L))):
        y = y0 + i * g; d.text((120, y), n, font=F(36), fill='white', anchor='mm'); q = p['L', t]; x = laneL[i]
        wire(d, [(218, y), (x, y), (x, q[1])] + ([] if n == 'LED' else [(q[0] - 10, q[1])]), c)
    gy = p['L', 21][1]; d.ellipse((305 - 17, gy - 17, 305 + 17, gy + 17), fill='#111', outline='white', width=3)
    laneR = {0: 1170, 1: 1135, 2: 1100, 3: 1065, 4: 1030, 5: 1030, 6: 1065, 7: 1225}
    for i, (n, c, t) in enumerate(R):
        y = y0 + i * g; d.text((1380, y), n, font=F(36), fill='white', anchor='mm'); q = p['R', t]; x = laneR[i]
        wire(d, [(1282, y), (x, y), (x, q[1]), (q[0] + 10, q[1])], c)
    for x, t, a, b in ((50, 'Ribbon 1', 'black = GND, red = 3V3. Grey (LED) joins black.', 'Not used: brown, white'),
                       (810, 'Ribbon 2', 'red is DATA here, not power.', 'Not used: white, black')):
        d.text((x, 1470), t, font=F(34), fill='#111'); d.text((x, 1518), a, font=F(29, False), fill='#222'); d.text((x, 1558), b, font=F(29, False), fill='#222')
    im.save(f'{OUT}/wiring_2_screen.png')


def resistor(d, a, b, text):
    (x0, y0), (x1, y1) = a, b; d.line((x0, y0, x1, y1), fill='#555', width=6); v = x0 == x1
    m = ((x0 + x1) / 2, (y0 + y1) / 2); r = (38, 40) if v else (62, 24)
    d.rounded_rectangle((m[0] - r[0], m[1] - r[1], m[0] + r[0], m[1] + r[1]), 12, fill='#8fc4de', outline='#333', width=3); d.text(m, text, font=F(28), fill='#111', anchor='mm')


def audio_pic():
    im, d = canvas(1500, 1750, '3. Grey cable to ESP 2 (audio)', 'Red X = leave empty. Power from USB only. ESP drawn antenna up.')
    step = 50; ex, ey, ew = 1080, 560, 360
    sig = [('39', 'sample clock', 'green', 4), ('41', 'bit clock', 'yellow', 3), ('45', 'audio A', 'blue', 5), ('46', 'audio B', 'violet', 6)]
    p = esp(d, ex, ey, ew, step, {('L', s[3]) for s in sig} | {('L', 21)}, 'ESP 2|AUDIO +|WI-FI')
    # header, parts side up, red wire end on the left (as in picture 1)
    hx, hy, g = 60, 250, 62; col = [1, 3, 5] + [None] + list(range(39, 50, 2)); at = {}
    d.text((60, 175), '50-pin header, parts side up (as in picture 1)', font=F(34), fill='#111')
    d.rounded_rectangle((hx, hy, hx + 60 + len(col) * g * 1.27, hy + 170), 12, fill='#22262c'); d.rectangle((hx - 14, hy, hx + 4, hy + 170), fill='#e02020')
    for i, o in enumerate(col):
        x = hx + 60 + i * g * 1.27
        if o is None: d.text((x, hy + 80), '. . .', font=F(36), fill='white', anchor='mm'); continue
        for n, y in ((o + 1, hy + 45), (o, hy + 125)):
            on = n in (39, 41, 44, 45, 46); at[n] = (x, y)
            if on: cc = {39: 'green', 41: 'yellow', 44: 'black', 45: 'blue', 46: 'violet'}[n]; d.ellipse((x - 33, y - 33, x + 33, y + 33), fill=C[cc], outline='white', width=4)
            d.text((x, y), str(n), font=F(32 if on else 24), fill=('#111' if n == 41 else 'white') if on else '#8b9098', anchor='mm')
            if not on: d.line((x - 18, y - 18, x + 18, y + 18), fill='#ff4040', width=3)
    for i, t in enumerate(('RED edge of the grey cable', 'goes at the pin 1 and 2 end', '(the red bar)')): d.text((950, 270 + i * 44), t, font=F(32), fill='#c01818')
    # one lane per signal: 2.2k in line, 3.3k down to ground
    rail = 1690 - 60; rows = {'41': 620, '39': 815, '45': 1010, '46': 1205}
    d.line((330, rail, 940, rail), fill=C['black'], width=14)
    laneE = {'41': 1000, '39': 890, '45': 940, '46': 990}
    for n, name, c, pin in sig:
        y = rows[n]; q = p['L', pin]
        d.rounded_rectangle((60, y - 42, 300, y + 42), 12, fill=C[c]); tc = '#111' if c == 'yellow' else 'white'
        d.text((180, y - 14), 'pin ' + n, font=F(36), fill=tc, anchor='mm'); d.text((180, y + 22), name, font=F(24), fill=tc, anchor='mm')
        wire(d, [(306, y), (400, y)], c); resistor(d, (400, y), (600, y), '2.2k')
        lx = laneE[n]; wire(d, [(600, y), (lx, y), (lx, q[1]), (q[0] - 10, q[1])], c)
        d.ellipse((590, y - 14, 618, y + 14), fill='#111'); resistor(d, (604, y + 14), (604, y + 125), '3.3k')
        d.line((604, y + 118, 604, y + 135), fill='#111', width=6); d.line((570, y + 135, 638, y + 135), fill='#111', width=8); d.text((655, y + 122), 'GND', font=F(28), fill='#111', anchor='lm')
    d.rounded_rectangle((60, rail - 42, 300, rail + 42), 12, fill=C['black']); d.text((180, rail - 14), 'pin 44', font=F(36), fill='white', anchor='mm'); d.text((180, rail + 22), 'GND', font=F(24), fill='white', anchor='mm')
    q = p['L', 21]; wire(d, [(306, rail), (1020, rail), (1020, q[1]), (q[0] - 10, q[1])], 'black')
    d.text((330, rail - 105), 'all four 3.3k ends join', font=F(28), fill='#111'); d.text((330, rail - 70), 'the black wire here', font=F(28), fill='#111')
    d.text((60, 445), 'Meter check first, SP-808 off: pins 40, 42 and 44 beep to ground,', font=F(29), fill='#111'); d.text((60, 484), 'pins 39, 41, 43 and 45 do not. If not, stop: the cable is turned.', font=F(29), fill='#111')
    im.save(f'{OUT}/wiring_3_audio.png')


def board_pic():
    """His layout (photo 2026-12-28): parts side up, number 55 at the top, USB up, grey cable in from below with the red wire on the left."""
    im, d = canvas(1500, 1790, '1. Your perfboard, as in your photo', 'Parts side up. Numbers go up, letters go right.')
    s = 27; x0, y0 = 95, 215; X = lambda c: x0 + c * s; Y = lambda n: y0 + (55 - n) * s; names = [chr(65 + i) for i in range(26)] + [chr(65 + i) for i in range(11)]
    d.rounded_rectangle((25, 175, X(36) + 40, Y(1) + 70), 10, fill='#0f7d68')
    for c in range(37):
        for n in range(1, 56): d.ellipse((X(c) - 4, Y(n) - 4, X(c) + 4, Y(n) + 4), fill='#0a4c40')
        d.text((X(c), Y(1) + 42), names[c], font=F(20), fill='white', anchor='mm')
    for n in range(1, 56):
        if n == 1 or n % 5 == 0: d.text((57, Y(n)), str(n), font=F(22), fill='white', anchor='mm')

    def tag(x, y, n):
        d.ellipse((x - 27, y - 27, x + 27, y + 27), fill='#ffffff', outline='#111', width=4); d.text((x, y - 1), n, font=F(34), fill='#111', anchor='mm')
    for c0, t in ((4, ('ESP 1', 'SCREEN')), (22, ('ESP 2', 'AUDIO +', 'WI-FI'))):
        cx = X(c0 + 5); d.rectangle((cx - 95, Y(24) - 10, cx + 95, Y(22) + 6), fill='#4a4f56'); d.text((cx, Y(23) + 4), 'antenna', font=F(24), fill='white', anchor='mm')
        d.rounded_rectangle((X(c0) - 16, Y(46) - 22, X(c0 + 10) + 16, Y(25) + 22), 10, fill='#22262c')
        for u in (-50, 50): d.rounded_rectangle((cx + u - 40, Y(46) - 32, cx + u + 40, Y(44)), 8, fill='#cfd3d8'); d.text((cx + u, Y(45) - 4), 'USB', font=F(24), fill='#111', anchor='mm')
        for k in (0, 10):
            for n in range(25, 47): d.rectangle((X(c0 + k) - 9, Y(n) - 9, X(c0 + k) + 9, Y(n) + 9), fill='#e8c34a')
        for k, l in enumerate(t): d.text((cx, Y(39) + k * 46), l, font=F(38), fill='white', anchor='mm')
        for n, l in ((46, 'GND'), (28, '4'), (29, '5'), (30, '6'), (31, '7'), (25, '3V3')): d.text((X(c0 + 10) + 22, Y(n)), l, font=F(22), fill='#ffe9a8', anchor='lm')
        tag(cx, Y(33), 'B')
    pins = {39: 'green', 41: 'yellow', 44: 'black', 45: 'blue', 46: 'violet'}
    d.rounded_rectangle((X(6) - 22, Y(5) - 22, X(30) + 22, Y(4) + 22), 8, fill='#22262c'); d.rectangle((X(6) - 34, Y(5) - 22, X(6) - 18, Y(4) + 22), fill='#e02020')
    for n in range(1, 51):
        c, h = 6 + (n - 1) // 2, (4 if n % 2 else 5); q = C[pins[n]] if n in pins else '#e8c34a'
        d.ellipse((X(c) - 10, Y(h) - 10, X(c) + 10, Y(h) + 10), fill=q, outline='white', width=2 if n in pins else 0)
    tag(X(3), Y(4.5), 'A'); d.text((X(5), Y(6.5)), 'RED wire end, pin 1', font=F(26), fill='#ffd0d0', anchor='lm'); d.text((X(18), Y(2.6)), 'holes G4-G5 to E4-E5 (second E)', font=F(24), fill='white', anchor='mm')
    d.rounded_rectangle((X(20), Y(18), X(35), Y(8)), 12, outline='white', width=4)
    for k, t in enumerate(('8 resistors', 'for the audio lines')): d.text((X(27.5), Y(13.6) + k * 46), t, font=F(34 if k == 0 else 26, k == 0), fill='white', anchor='mm')
    d.rounded_rectangle((X(1) - 18, Y(18) - 18, X(16) + 18, Y(18) + 18), 8, fill='#22262c')
    for c in range(1, 17): d.ellipse((X(c) - 10, Y(18) - 10, X(c) + 10, Y(18) + 10), fill='#e8c34a')
    d.text((X(1) - 12, Y(19.4)), 'GND', font=F(22), fill='white', anchor='lm'); d.text((X(16) + 12, Y(19.4)), 'DB7', font=F(22), fill='white', anchor='rm'); tag(X(18), Y(18), 'C')
    d.rounded_rectangle((X(1), Y(15.5), X(17), Y(8)), 12, outline='#9fd8cb', width=3); d.rounded_rectangle((X(1), Y(54.5), X(35), Y(49.5)), 12, outline='#9fd8cb', width=3)
    for k, t in enumerate(('keep free:', 'old LCD resistors')): d.text((X(9), Y(12.7) + k * 40), t, font=F(27 - k, k == 0), fill='#c9efe6', anchor='mm')
    d.text((X(18), Y(52)), 'free space', font=F(27), fill='#c9efe6', anchor='mm')
    lx = X(36) + 65
    for k, (n, a) in enumerate((('A', ('Grey cable', '2 x 25', 'MALE pins')), ('B', ('Each ESP', '2 x (1 x 22)', 'FEMALE', '4 strips in all')), ('C', ('Screen', '1 x 16', 'MALE pins', 'same order as', 'the screen')))):
        y = 260 + k * 330; tag(lx + 28, y, n)
        for m, t in enumerate(a): d.text((lx + 72, y + m * 44), t, font=F(34 if m < 3 else 28, m < 3), fill='#111', anchor='lm')
    for m, t in enumerate(('ESP pin rows:', '10 holes apart', 'ESP 1: E and O', 'ESP 2: W and G', '(second G)', 'numbers 25 to 46')): d.text((lx + 2, 1270 + m * 42), t, font=F(30, m == 0), fill='#111', anchor='lm')
    im.save(f'{OUT}/wiring_1_board.png')


HOLES = [chr(65 + i) for i in range(26)] + [chr(65 + i) * 2 for i in range(11)]       # AA = the second A on the board
hole = lambda c, n: f'{HOLES[c]}{n}'
# number, colour, name, from (letter 0-36, number 1-55), to. Header C = row 18 from B on; ESP 1 = E and O, ESP 2 = W and GG, 25 = the antenna end
SCREEN = [('GND', 'black', 'L', 21), ('3V3', 'red', 'L', 0), ('CS', 'orange', 'L', 14), ('RS', 'yellow', 'L', 15), ('WR', 'green', 'L', 16), ('RD', 'blue', 'L', 17), ('RST', 'violet', 'L', 18), ('LED', 'grey', None, 0),
          ('DB0', 'brown', 'R', 5), ('DB1', 'red', 'R', 6), ('DB2', 'orange', 'R', 7), ('DB3', 'yellow', 'R', 8), ('DB4', 'green', 'R', 9), ('DB5', 'blue', 'R', 15), ('DB6', 'violet', 'R', 16), ('DB7', 'grey', 'R', 3)]
WIRES = [(k + 1, c, n, (1 + k, 18), (1, 18) if side is None else (14 if side == 'L' else 4, 25 + i), 'GND pin of C' if side is None else (LEFT if side == 'L' else RIGHT)[i]) for k, (n, c, side, i) in enumerate(SCREEN)]
RCOL = {17: 22, 18: 25, 19: 28, 20: 31}                # the column of each resistor pair: 2.2k from 8 to 12, 3.3k from 13 to 17, 12 and 13 joined
AUDIO = [(17, 'green', 39, 4), (18, 'yellow', 41, 3), (19, 'blue', 45, 5), (20, 'violet', 46, 6)]
pin50 = lambda n: (6 + (n - 1) // 2, 4 if n % 2 else 5)


def map_pic(back):
    im, d = canvas(1500, 2420, '5. Wire map, SOLDER side (mirrored)' if back else '4. Wire map, parts side', 'Same number + same colour = one wire. AA to KK = the second A to K.')
    s = 36; x0, y0 = 120, 205; X = lambda c: x0 + (36 - c if back else c) * s; Y = lambda n: y0 + (47 - n) * s
    d.rounded_rectangle((30, 165, X(0 if back else 36) + 50, Y(1) + 70), 10, fill='#c9b27a' if back else '#0f7d68'); ink = '#222' if back else 'white'
    for c in range(37):
        for n in range(1, 48): d.ellipse((X(c) - 5, Y(n) - 5, X(c) + 5, Y(n) + 5), fill='#a8743a' if back else '#0a4c40')
        d.text((X(c), Y(1) + 42), HOLES[c], font=F(20), fill=ink, anchor='mm')
    for n in range(1, 48):
        if n == 1 or n % 5 == 0: d.text((66, Y(n)), str(n), font=F(26), fill=ink, anchor='mm')

    def box(c0, c1, n0, n1, t, pad=20):
        a, b = sorted((X(c0), X(c1))); r = (a - pad, Y(n1) - pad, b + pad, Y(n0) + pad)
        d.rounded_rectangle(r, 10, fill=None if back else '#22262c', outline='#555' if back else '#22262c', width=3)
        if t: d.text(((a + b) / 2, (Y(n0) + Y(n1)) / 2), t, font=F(36), fill=ink, anchor='mm')
    box(4, 14, 25, 46, 'ESP 1'); box(22, 32, 25, 46, 'ESP 2'); box(1, 16, 18, 18, ''); box(6, 30, 4, 5, '')
    for c0 in (4, 22): d.text((X(c0 + 5), Y(44.5)), 'USB end', font=F(26), fill=ink, anchor='mm'); d.text((X(c0 + 5), Y(26)), 'antenna end', font=F(26), fill=ink, anchor='mm')
    for c in (4, 14, 22, 32):
        for n in range(25, 47): d.ellipse((X(c) - 8, Y(n) - 8, X(c) + 8, Y(n) + 8), fill='#b9a24e')
    for c in range(1, 17): d.ellipse((X(c) - 8, Y(18) - 8, X(c) + 8, Y(18) + 8), fill='#b9a24e')
    for n in range(1, 51): c, h = pin50(n); d.ellipse((X(c) - 8, Y(h) - 8, X(c) + 8, Y(h) + 8), fill='#b9a24e')
    d.text((X(8.5), Y(16.4)), 'C: screen', font=F(28), fill=ink, anchor='mm'); d.text((X(17), Y(2.6)), 'A: grey cable', font=F(28), fill=ink, anchor='mm')
    a = X(6) + (26 if back else -26); d.rectangle((a - 7, Y(5) - 20, a + 7, Y(4) + 20), fill='#e02020')
    # resistors and their ground row
    d.line((X(22), Y(17), X(31), Y(17)), fill='#111', width=9)
    for c in RCOL.values():
        d.line((X(c), Y(8), X(c), Y(17)), fill='#666', width=5)
        for n0, n1, t in ((9, 11, '2.2k'), (14, 16, '3.3k')): d.rounded_rectangle((X(c) - 30, Y(n1) - 4, X(c) + 30, Y(n0) + 4), 10, fill='#8fc4de', outline='#333', width=3); d.text((X(c), (Y(n0) + Y(n1)) / 2), t, font=F(24), fill='#111', anchor='mm')
        d.ellipse((X(c) - 9, Y(12.5) - 9, X(c) + 9, Y(12.5) + 9), fill='#111')

    def dot(pos, n, c, dx=0):
        x, y = X(pos[0]) + dx, Y(pos[1]); d.ellipse((x - 18, y - 18, x + 18, y + 18), fill=C[c], outline='white' if c != 'white' else '#111', width=2)
        d.text((x, y - 1), str(n), font=F(22), fill='#111' if c in ('yellow', 'orange', 'white', 'grey') else 'white', anchor='mm')
    for k, c, n, a, b, t in WIRES:
        dot(a, k, c)
        if n != 'LED': dot(b, k, c)
    for k, c, pin, i in AUDIO:
        dot(pin50(pin), k, c); dot((RCOL[k], 8), k, c); dot((RCOL[k], 12), k, c, 34 * (-1 if back else 1)); dot((32, 25 + i), k, c)
    dot(pin50(44), 21, 'black'); dot((31, 17), 21, 'black'); dot((32, 46), 21, 'black')
    # the list
    y = Y(1) + 110; d.text((50, y), 'SCREEN: header C to ESP 1', font=F(32), fill='#111'); d.text((960, y), 'AUDIO: header A to ESP 2', font=F(32), fill='#111')

    def row(x, y, n, c, t):
        d.ellipse((x, y, x + 40, y + 40), fill=C[c], outline='#111', width=2); d.text((x + 20, y + 19), str(n), font=F(23), fill='#111' if c in ('yellow', 'orange', 'white', 'grey') else 'white', anchor='mm'); d.text((x + 52, y + 20), t, font=F(26, False), fill='#111', anchor='lm')
    for k, c, n, a, b, t in WIRES:
        row(50 + (k > 8) * 440, y + 50 + ((k - 1) % 8) * 46, k, c, f'{n}: {hole(*a)} to ' + (f'{hole(*b)} (GND)' if n == 'LED' else f'{hole(*b)} (pin {t})'))
    for m, (k, c, pin, i) in enumerate(AUDIO): row(960, y + 50 + m * 46, k, c, f'pin {pin} {hole(*pin50(pin))} to {hole(RCOL[k], 8)}, {hole(RCOL[k], 12)} to {hole(32, 25 + i)} (pin {LEFT[i]})')
    row(960, y + 50 + 4 * 46, 21, 'black', f'pin 44 {hole(*pin50(44))} to {hole(31, 17)}, on to {hole(32, 46)} (GND)')
    for m, t in enumerate(('2.2k: row 8 to 12. 3.3k: row 13 to 17.', 'Join 12 and 13, the wire goes there.', 'Join all four in row 17 = ground.')): d.text((960, y + 285 + m * 38), t, font=F(26), fill='#111')
    im.save(f'{OUT}/wiring_{5 if back else 4}_map_{"solder" if back else "parts"}.png')


def check():
    """the map must say the same as the two programs"""
    import re; here = os.path.dirname(os.path.abspath(__file__)); g = lambda f: open(os.path.join(here, 'firmware', f), encoding='utf-8').read()
    cfg, tap = g('sp808_panel/config.h'), g('audio_tap/audio_tap.ino'); at = {n: t for _, _, n, _, _, t in WIRES}
    for n in ('CS', 'RS', 'WR', 'RD', 'RST'): assert at[n] == re.search(rf'PIN_TFT_{n}\s+(\d+)', cfg)[1], n
    db = re.search(r'PIN_TFT_DB\[8\] = \{([^}]*)', cfg)[1].split(','); assert [at[f'DB{i}'] for i in range(8)] == [v.strip() for v in db]
    want = {41: 'BCK', 39: 'WS', 45: 'A', 46: 'B'}
    for _, _, pin, i in AUDIO: assert LEFT[i] == re.search(rf'PIN_{want[pin]} = GPIO_NUM_(\d+)', tap)[1], pin
    used = [w[3] for w in WIRES] + [w[4] for w in WIRES if w[2] != 'LED'] + [pin50(a[2]) for a in AUDIO] + [(32, 25 + a[3]) for a in AUDIO] + [(RCOL[a[0]], r) for a in AUDIO for r in (8, 12, 13, 17)] + [pin50(44), (32, 46)]
    assert len(used) == len(set(used)), 'a hole is used twice'; print('map = firmware, no hole used twice')


check(); board_pic(); screen_pic(); audio_pic(); map_pic(False); map_pic(True)
