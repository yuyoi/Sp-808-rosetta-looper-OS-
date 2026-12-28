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
    im, d = canvas(1500, 1640, '2. Screen to ESP 1', 'Two 10-wire ribbons. Red X = leave empty.')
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
    im, d = canvas(1500, 1750, '3. Grey cable to ESP 2 (audio)', 'Red X = leave empty. ESP 2 gets power from USB only for this test.')
    step = 50; ex, ey, ew = 1080, 560, 360
    sig = [('39', 'sample clock', 'green', 4), ('41', 'bit clock', 'yellow', 3), ('45', 'audio A', 'blue', 5), ('46', 'audio B', 'violet', 6)]
    p = esp(d, ex, ey, ew, step, {('L', s[3]) for s in sig} | {('L', 21)}, 'ESP 2|AUDIO +|WI-FI')
    # header, seen from above, red wire end on the left
    hx, hy, g = 60, 250, 62; col = [1, 3, 5] + [None] + list(range(39, 50, 2)); at = {}
    d.text((60, 175), '50-pin header on the perfboard, seen from above', font=F(34), fill='#111')
    d.rounded_rectangle((hx, hy, hx + 60 + len(col) * g * 1.27, hy + 170), 12, fill='#22262c'); d.rectangle((hx - 14, hy, hx + 4, hy + 170), fill='#e02020')
    for i, o in enumerate(col):
        x = hx + 60 + i * g * 1.27
        if o is None: d.text((x, hy + 80), '. . .', font=F(36), fill='white', anchor='mm'); continue
        for n, y in ((o + 1, hy + 45), (o, hy + 125)):
            on = n in (39, 41, 44, 45, 46); at[n] = (x, y)
            if on: cc = {39: 'green', 41: 'yellow', 44: 'black', 45: 'blue', 46: 'violet'}[n]; d.ellipse((x - 33, y - 33, x + 33, y + 33), fill=C[cc], outline='white', width=4)
            d.text((x, y), str(n), font=F(32 if on else 24), fill=('#111' if n == 41 else 'white') if on else '#8b9098', anchor='mm')
            if not on: d.line((x - 18, y - 18, x + 18, y + 18), fill='#ff4040', width=3)
    for i, t in enumerate(('RED edge of the grey cable', 'goes at the pin 1 and 2 end', '(the red bar, left)')): d.text((950, 270 + i * 44), t, font=F(32), fill='#c01818')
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
    im, d = canvas(1500, 1210, '1. Your perfboard, 55 x 37 holes', 'Seen from the side with the letters. Same way round as your photo.')
    s = 25; x0, y0 = 95, 235; X = lambda c: x0 + (c - 1) * s; Y = lambda r: y0 + r * s; names = [chr(65 + i) for i in range(26)] + [chr(65 + i) for i in range(11)]
    d.rounded_rectangle((25, 170, 1480, Y(36) + 40), 10, fill='#0f7d68')
    for c in range(1, 56):
        for r in range(37): d.ellipse((X(c) - 4, Y(r) - 4, X(c) + 4, Y(r) + 4), fill='#0a4c40')
        if c == 1 or c % 5 == 0: d.text((X(c), 198), str(c), font=F(22), fill='white', anchor='mm')
    for r in range(37): d.text((55, Y(r)), names[r], font=F(18), fill='white', anchor='mm')
    for r, t, u in ((2, 'ESP 1  SCREEN', 'colour screen + old LCD lines'), (20, 'ESP 2  AUDIO + WI-FI', 'grey cable')):
        d.rounded_rectangle((X(3), Y(r) - 22, X(27), Y(r + 9) + 22), 12, fill='#22262c')
        for k in (0, 9):
            for c in range(4, 26): d.rectangle((X(c) - 8, Y(r + k) - 8, X(c) + 8, Y(r + k) + 8), fill='#e8c34a')
        d.rounded_rectangle((X(2) - 8, Y(r + 3), X(4), Y(r + 6)), 6, fill='#cfd3d8'); d.text((X(3) - 6, Y(r + 4.5)), 'USB', font=F(22), fill='#111', anchor='mm')
        d.text((X(15), Y(r + 3.6)), t, font=F(38), fill='white', anchor='mm'); d.text((X(15), Y(r + 5.6)), u, font=F(26, False), fill='white', anchor='mm')
    for r in (2, 20):
        d.text((X(4) - 6, Y(r + 1.2)), 'GND', font=F(22), fill='#ffd76a', anchor='lm'); d.text((X(25) + 8, Y(r + 1.2)), '3V3', font=F(22), fill='#ffd76a', anchor='rm'); d.text((X(14.5), Y(r + 1.2)), 'side with 4, 5, 6, 7', font=F(22, False), fill='#ffd76a', anchor='mm')
    d.rounded_rectangle((X(51), Y(5), X(54), Y(31)), 8, fill='#22262c'); d.rectangle((X(51), Y(5) - 14, X(54), Y(5) + 4), fill='#e02020')
    pins = {39: 'green', 41: 'yellow', 44: 'black', 45: 'blue', 46: 'violet'}
    for n in range(1, 51):
        c, r = (52 if n % 2 else 53), 6 + (n - 1) // 2; q = C[pins[n]] if n in pins else '#e8c34a'
        d.ellipse((X(c) - 10, Y(r) - 10, X(c) + 10, Y(r) + 10), fill=q, outline='white', width=2 if n in pins else 0)
    d.text((X(50) - 8, Y(4.6)), 'red wire end, pin 1', font=F(28), fill='#ffd0d0', anchor='rm'); d.text((X(50) - 8, Y(8)), '50-pin header', font=F(30), fill='white', anchor='rm'); d.text((X(50) - 8, Y(9.6)), 'for the grey cable', font=F(26, False), fill='white', anchor='rm')
    d.rounded_rectangle((X(30), Y(21), X(46), Y(29)), 12, outline='white', width=4); d.text((X(38), Y(24)), '8 resistors', font=F(34), fill='white', anchor='mm'); d.text((X(38), Y(26)), 'for the audio lines', font=F(26, False), fill='white', anchor='mm')
    d.rounded_rectangle((X(29), Y(11), X(48), Y(18.5)), 12, outline='#9fd8cb', width=3); d.text((X(38.5), Y(14)), 'keep free for later:', font=F(28), fill='#c9efe6', anchor='mm'); d.text((X(38.5), Y(15.8)), 'LCD resistors, file transfer chips', font=F(24, False), fill='#c9efe6', anchor='mm')
    im.save(f'{OUT}/wiring_1_board.png')


board_pic(); screen_pic(); audio_pic()
