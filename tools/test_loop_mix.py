"""LOOP page, v2.38: with 4 loops the next tap records one round of everything that is heard + the input, and that take becomes loop 1.

usage: python -I tools/test_loop_mix.py work/build_v238/sp808_v10.bin [cases | cases:N | engine | engine:N]
cases: the looper's side, with a model of Roland's 4 voices (a stopped pad fades for 8 ms before its voice is free, a 5th pad steals the oldest voice).
engine: Roland's recorder, voices, fades and disk code run for real; the take comes in through the record stream without a voice (loop_engine.py).
"""
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_timing                                                # (sets test_v09 up for this build)
import test_v09
bm = test_v09.bm
FADE = 0x14F436


class Mix(test_v09.Sim):
    """The looper sim with 4 voices."""
    def __init__(self, image, labels, fade=8):
        super().__init__(image, labels); e, s = self.e, self.e.stubs; self.fade, self.ends, self.age, self.stolen, self.air, self.cue_ms, self.starts = fade, {}, {}, [], {}, 60, {}
        e.native += [(0x14F56E, 0x14F5A0)]; s[bm.STRIP_PUSH] = lambda e: None; s[bm.V_SERVICE] = lambda e: self.service()
        s[bm.PAD_NOTE_ON] = self.voice_on; s[bm.STOP_PAD] = self.voice_off; s[bm.ALL_PADS_OFF] = self.all_off; s[bm.COEF_MAKE] = lambda e: e.s32(0, e.g16(1) & 0xFF); self.coef = {}
        s[bm.COEF_PUT] = lambda e: self.coef.__setitem__(e.g16(0), e.g32(1)); s23 = self.stock23
        def stock23(ev):
            w = ev.g16(0) == 2; s23(ev)
            if w and not self.lost: p = self.pads[ev.rb(bm.SMP_PAD)]; p[16:24] = p[0:8]
        s[bm.STOCK_SCR23] = stock23
        for v in range(4): e.wl(bm.V_CB + 4 * v, bm.V_CB_NONE)
        for p in range(16): e.wb(bm.V_OF_PAD + p, 0xFF)
        e.wb(bm.PAGE, bm.P_LOOP); e.wb(bm.BOOTSND, 1); self.call('menu', 5)      # (the boot sound was played long ago)
    def owner(self, v): return self.e.rb(bm.V_OWNER + v) - 0x10
    def stock22(self, e):                                              # the recorder of a mix take: only its bus switches here (the rest: engine)
        ev = e.g16(0); super().stock22(e)
        if ev == 0 and e.rb(bm.LMIXT) & 1: keep, pc = e.er[7], e.pc; e.s16(0, 1); e.er[7] -= 64; e.call(self.L['mx_bus'], sp=e.er[7]); e.er[7], e.pc = keep, pc
    def voice_on(self, e):
        p = e.g16(0) & 15; ent = bytes(e.rb(bm.PAD_TAB + 32 * p + i) for i in range(16)); super().note_on(e); self.starts[p] = (self.t, ent if any(ent) else bytes(self.pads[p][:16])); v = next((v for v in range(4) if self.owner(v) == p), None)
        if v is None: v = next((v for v in range(4) if self.owner(v) < 0), None)
        if v is None: v = min(self.age, key=self.age.get); self.stolen.append((round(self.t), self.owner(v), p)); self.end(v)
        e.wb(bm.V_OWNER + v, 0x10 + p); e.wb(bm.V_OF_PAD + p, v); e.wl(bm.V_CB + 4 * v, bm.V_CB_NONE); e.wb(bm.V_MULT + v, 0x80); self.age[v] = self.t; self.air.setdefault(p, []).append([self.t, None]); self.ends.pop(v, None)
    def end(self, v): p = self.owner(v); self.e.wb(bm.V_OWNER + v, 0); self.e.wl(bm.V_CB + 4 * v, bm.V_CB_NONE); self.age.pop(v, None); self.ends.pop(v, None); self.air[p][-1][1] = self.t
    def voice_off(self, e):
        p = e.g16(0) & 15; self.log.append((round(self.t, 1), 'stop', p))
        for v in range(4):
            if self.owner(v) == p and v not in self.ends: self.ends[v] = self.t + self.fade; e.wl(bm.V_CB + 4 * v, FADE); e.wb(bm.V_MULT + v, 0)
    def all_off(self, e):
        self.log.append((round(self.t, 1), 'alloff', 0))
        for v in range(4):
            if self.owner(v) >= 0: self.end(v)
    def service(self):
        for v, t in list(self.ends.items()):
            if self.t >= t: self.end(v)
    def run(self, ms, step=5):
        end = self.t + ms
        while self.t < end: super().run(step); self.service()
    # ---- what the user does / sees ----
    def b(self, v): return self.e.rb(v)
    def on(self): return {self.owner(v) for v in range(4) if self.owner(v) >= 0 and v not in self.ends}
    def loops(self): return [self.b(bm.LAYPAD + i) for i in range(self.b(bm.NLAYER))]
    def used(self): return {p for p in range(16) if self.pads[p][:2] != b'\xff\xff'}
    def press(self, k): self.e.ww(bm.KEY_EVENT, k); self.call('menu', 9); self.commit()
    def tkey(self, k, g='g3'):
        for c in (k, k | 0x4000): self.e.ww(bm.KEY_EVENT, c); self.call(g); self.commit()
    def mute(self, i): self.tkey(bm.K_STATUS + i, 'g6')
    def first(self, ms): self.tap(); self.run(ms); self.tap(); self.run(ms * .5 + 700)
    def dub(self, wait=.37): L = self.e.rw(bm.LLEN_MS); self.run(L * wait); self.tap(); self.run(L + 300)
    def four(self, ms):
        self.first(ms)
        for k in range(3): self.dub(.37 + .11 * k)
        self.run(1.2 * self.e.rw(bm.LLEN_MS) + 900); assert len(self.on()) == 4 and self.b(bm.NLAYER) == 4 and not self.b(bm.LPEND), (self.on(), self.b(bm.LPEND))
    def off_ms(self, p):                                               # how far pad p's sound is from the clock (its last start), in ms
        e = self.e; i = self.loops().index(p); t, ent = self.starts[p]; s, en, lp, w, fl, _ = struct.unpack('>IIIHBB', ent); keep = bytes(self.pads[p]); L = e.rl(bm.LLEN)
        real = self.units(p)[2] if fl & 3 == 2 or i == 0 else self.units(p)[0]
        self.pads[p][:4] = s.to_bytes(4, 'big'); a = self.units(p)[0]; self.pads[p][:] = keep
        ph = e.rl(bm.LROT) if i == 0 else e.rl(bm.LAYPH + 4 * i); want = (e.rl(bm.LPHASE) + (t - e.rl(bm.LCLK_LAST)) * test_v09.UNITS_PER_MS - ph) % L
        return ((a - real - want + L / 2) % L - L / 2) / test_v09.UNITS_PER_MS


CASE_N = 9


def cases(image, check, only):
    L_ = bm.build()[1]; new = lambda *a: Mix(image, L_, *a)
    ok4 = lambda s: all(abs(s.off_ms(p)) < 3 for p in s.loops() if p in s.on())
    if only == 0:
        s = new(); s.four(3000); old = s.loops(); L = s.e.rw(bm.LLEN_MS); s.run(700); s.tap(); t = s.t
        check(s.b(bm.LSTATE) == bm.LS_DUB and s.b(bm.LMIXT) & 1 and s.on() == set(old), 'tap with 4 loops: a take starts and all 4 loops go on')
        check(s.coef.get(bm.MIXW_IN) and all(s.coef.get(w) for w in bm.RECW), 'the loops are on the REC bus and the input can be heard')
        s.run(L * .8); check(s.on() == set(old) and s.b(bm.LSTATE) == bm.LS_DUB, 'they sound all the way through')
        while s.b(bm.LSTATE) != bm.LS_PLAY: s.run(5)
        check(L < s.t - t < L + 700 and s.b(bm.NLAYER) == 1 and not any(s.coef[w] for w in bm.RECW), 'after one round there is 1 loop and the REC bus is clean (%d ms)' % (s.t - t))
        m = s.loops()[0]; a, b, c = s.units(m); u = s.e.rl(bm.LLEN); rot = s.e.rl(bm.LROT)
        check(s.pads[m][14] & 0xF == 6 and b - c == u and a - c == u - rot and 0 < rot < u, 'its pad: the whole round, starting at the top of the loop (%d of %d units in)' % (a - c, u))
        check(s.on() == set(old), 'the old loops sound until it comes in'); s.run(1500)
        n = s.air[m][0][0]; ends = [s.air[p][-1][1] for p in old]
        check(s.on() == {m} and ok4(s) and not s.stolen, 'then only the mix sounds, in its place (%.1f ms off)' % s.off_ms(m))
        check(-14 <= min(ends) - n <= 0 and max(ends) - n < 40, 'no hole: the old loops end %d..%d ms around its start' % (min(ends) - n, max(ends) - n))
        check(s.used() == set(old) | {m}, 'the old loops are kept for undo'); s.run(2 * L); check(len(s.air[m]) == 1 and not s.b(bm.LHAND), 'it just goes on')
    if only == 1:
        s = new(); s.four(3000); old = s.loops(); s.dub(.2); s.run(1200); m = s.loops()[0]; s.press(bm.K_LEFT)
        check(s.loops() == old and m in s.on(), 'undo: the 4 loops are back in the list, the mix sounds until the first one is in'); s.run(3500)
        check(s.on() == set(old) and ok4(s) and not s.stolen, 'all 4 sound again, each in its place (%s ms off)' % ', '.join('%.1f' % s.off_ms(p) for p in old))
        s.press(bm.K_RIGHT); check(s.loops() == [m] and s.on() == set(old), 'redo'); s.run(1500); check(s.on() == {m} and ok4(s) and not s.stolen, 'the mix is back in place')
        s.press(bm.K_LEFT); s.press(bm.K_RIGHT); s.press(bm.K_LEFT); s.run(4500); check(s.on() == set(old) and ok4(s) and not s.stolen and not s.b(bm.LPEND) and not s.b(bm.LJQ), 'undo, redo, undo at once: 4 loops in place')
        s.press(bm.K_LEFT); s.run(600); check(s.loops() == old[:3] and s.on() == set(old[:3]), 'undo goes on with loop 4'); s.press(bm.K_RIGHT); s.run(1200); check(s.on() == set(old), 'redo: loop 4 first')
        s.press(bm.K_RIGHT); s.run(1500); check(s.on() == {m}, 'redo: then the mix')
    if only == 2:
        s = new(); s.four(3000); old = s.loops(); s.mute(1); s.mute(3); s.run(300); s.dub(.3); s.run(1300); l = s.loops()
        check(len(l) == 3 and l[1:] == [old[1], old[3]] and s.b(bm.LMUTE) == 6, 'two muted loops: not in the mix, now loops 2 and 3, still muted')
        check(s.on() == set(l) and all(len(s.air[p]) == 1 for p in l) and ok4(s) and not s.stolen, 'they never stopped')
        s.mute(1); s.run(50); check(s.b(bm.V_MULT + s.b(bm.V_OF_PAD + l[1])) == 0x80 and s.b(bm.V_MULT + s.b(bm.V_OF_PAD + l[2])) == 0, 'unmute: that one is heard')
        s.press(bm.K_LEFT); s.run(3500); check(s.loops() == old and s.on() == set(old) and s.b(bm.LMUTE) == 10 and ok4(s) and not s.stolen, 'undo: as before the mix, mutes too')
        for i in (0, 2): s.mute(i)
        s.tap(); check(s.b(bm.LMSG) == 7 and s.b(bm.LSTATE) == bm.LS_PLAY, 'all 4 muted: a message, no take')
    if only == 3:                                                      # endless
        s = new(); s.four(2050); seen = []
        for k in range(3):
            s.dub(.15 + .13 * k); s.run(1200); check(s.b(bm.NLAYER) == 1 and s.on() == set(s.loops()) and ok4(s), 'mix %d (%.1f ms off)' % (k + 1, s.off_ms(s.loops()[0])))
            for j in range(3): s.dub(.2 + .1 * j)
            s.run(2.2 * 2050); seen.append(len(s.used())); check(s.b(bm.NLAYER) == 4 and len(s.on()) == 4 and ok4(s), '3 more on top')
        check(max(seen) <= 8 and not s.stolen, 'pads in use never pile up (%s)' % seen)
        s.tkey(bm.K_STOP); s.press(bm.K_DOWN); check(not s.used() and s.b(bm.NLAYER) == 0 and s.b(bm.LSNAP) == 0, 'STOP, DOWN: every pad of the looper is free again')
        s.first(2500); check(s.b(bm.NLAYER) == 1 and s.e.rl(bm.LROT) == 0 and ok4(s), 'and a new first loop is an ordinary one')
    if only == 4:                                                      # stop, play
        s = new(); s.four(3000); old = s.loops(); s.dub(.55); s.run(1300); m = s.loops()[0]; s.dub(.1); s.run(4000); s.tkey(bm.K_STOP); s.run(300); check(not s.on(), 'STOP'); t = s.t; s.tkey(bm.K_PLAY); s.run(60)
        check(s.on() == {m} and s.air[m][-1][0] - t < 40 and abs(s.off_ms(m)) < 3 and struct.unpack('>I', s.starts[m][1][:4])[0] == struct.unpack('>I', s.pads[m][:4])[0], 'PLAY: the mix starts at once, at the top of the loop'); s.run(3300); check(len(s.on()) == 2 and ok4(s), 'the loop on top of it in its place')
        s.tkey(bm.K_STOP); s.press(bm.K_LEFT); s.press(bm.K_LEFT); check(s.loops() == old and not s.on(), 'undo twice while stopped: the 4 loops, silent'); s.tkey(bm.K_PLAY); s.run(6500); check(s.on() == set(old) and ok4(s), 'PLAY: all 4')
        s = new(); s.four(3000); old = s.loops(); s.run(500); s.tap(); s.run(900); s.e.ww(bm.KEY_EVENT, bm.K_EXIT); s.call(s.handlers[s.screen], 9); s.commit(); s.run(300)
        check(s.loops() == old and s.on() == set(old) and s.b(bm.LSTATE) == bm.LS_PLAY and not s.b(bm.LMIXT) & 1 and not any(s.coef[w] for w in bm.RECW) and s.used() == set(old), 'EXIT in the mix take: nothing changed')
        s.tap(); s.run(900); s.tkey(bm.K_STOP); s.run(200); check(s.loops() == old and not s.on() and s.b(bm.LSTATE) == bm.LS_STOP and not s.b(bm.LMIXT) & 1, 'STOP in the mix take: stopped, nothing changed')
        s.tap(); check(s.b(bm.LMIXQ) == 1 and s.b(bm.LMSG) == 8, 'tap while stopped: the loops start, the mix waits for all of them'); s.run(2500); s.run(5500); check(s.b(bm.NLAYER) == 1 and s.on() == set(s.loops()) and ok4(s), 'and is made then')
    if only == 5:                                                      # short loops, no join
        s = new(); s.four(1100); old = s.loops(); s.tap(); s.run(1100 + 300); s.run(2600); m = s.loops()[0]; check(s.b(bm.NLAYER) == 1 and s.on() == {m} and ok4(s) and not s.stolen, 'loops of 1.1 s: the mix comes in at its start')
        n = s.air[m][0][0]; ends = [s.air[p][-1][1] for p in old]; check(-15 <= min(ends) - n <= 0 and max(ends) - n < 40, 'no hole there (%d..%d ms)' % (min(ends) - n, max(ends) - n))
        s.press(bm.K_LEFT); s.run(3000); check(s.on() == set(old) and ok4(s) and not s.stolen, 'undo')
    if only == 6:                                                      # taps in a row, loops still on their way
        s = new(); s.first(2500)
        for k in range(3):
            s.run(100); s.tap(); s.run(2000)
            while s.b(bm.LSTATE) != bm.LS_PLAY: s.run(2)
        early = s.b(bm.LPEND); s.tap(); check(early and s.b(bm.LMIXQ) == 1, 'loop 4 is not in yet: the tap waits'); s.run(1000); check(s.b(bm.LMIXT) & 1 and len(s.on()) == 4, 'then the mix take runs with all 4'); s.run(3400); m = s.loops()
        check(len(m) == 1 and s.on() == set(m) and ok4(s) and not s.stolen, 'one loop, in place')
        s.dub(.1); s.run(900); s.run(100); s.press(bm.K_LEFT); s.run(100); check(s.loops() == m, 'undo of the loop on top'); s.press(bm.K_RIGHT); s.run(1000); check(len(s.loops()) == 2, 'redo of it'); s.press(bm.K_LEFT); s.press(bm.K_LEFT); s.run(3000)
        check(len(s.loops()) == 4 and len(s.on()) == 4, 'undo twice: the 4 old loops'); s.press(bm.K_RIGHT); s.run(1200); s.press(bm.K_RIGHT); s.run(1200); check(len(s.loops()) == 2 and len(s.on()) == 2 and ok4(s), 'redo twice: the mix and the loop on top')
    if only == 7:                                                      # decay, faders
        s = new(); s.four(3000); old = s.loops(); s.mute(2); s.e.wb(bm.LDEC, 3); s.run(200); s.dub(.3); s.run(1200)
        want = round(32 * .7); check([s.b(bm.LGAIN + i) for i in range(2)] == [0x80, int(0x80 * .7)], 'decay 30 %%: the muted loop goes down, the mix is full (%s)' % [s.b(bm.LGAIN + i) for i in range(2)])
        s.press(bm.K_LEFT); s.run(3500); check([s.b(bm.LGAIN + i) for i in range(4)] == [0x80] * 4, 'undo: all at their old levels')
        s.tap(); s.run(100); check({s.coef[w] for w in bm.RECW} == {want}, 'the loops go into the mix 30 %% down (%d of 32)' % want); s.run(5000); check(s.b(bm.NLAYER) == 2, 'mix again after undo'); check(len(s.used()) == 5, 'the undone mix is gone, its pad is free (%d pads)' % len(s.used()))
    if only == 8:                                                      # another bank, no pad left, short take
        s = new(); s.four(3000); old = s.loops(); s.dub(.3); s.run(1200); keep = {p: bytes(s.pads[p]) for p in range(16)}; s.e.wb(bm.CUR_BANK, 5); s.press(bm.K_LEFT); check(s.b(bm.LMSG) == 6 and len(s.loops()) == 1, 'another bank: undo says so'); s.tkey(bm.K_STOP); s.press(bm.K_DOWN)
        check(keep == {p: bytes(s.pads[p]) for p in range(16)}, 'and clear touches no pad there')
        s = new(); s.four(3000); s.dub(.3); s.run(1200)
        for j in range(3): s.dub(.2)
        s.run(3500)
        for p in range(16):
            if p not in s.used(): s.pads[p][:16] = bytes.fromhex('00900000009100000090000000370564')
        s.dub(.3); s.run(1300); check(s.b(bm.NLAYER) == 1 and s.on() == set(s.loops()) and not s.b(bm.LMSG), 'all pads full: the loops from before the last mix make room')
        s = new(); s.four(3000); old = s.loops(); s.run(400); s.tap(); s.run(1000); s.e.ww(bm.KEY_EVENT, 0); s.e.stubs[bm.MEM_CHECK] = lambda e: e.s16(0, 0); s.run(600); s.e.stubs[bm.MEM_CHECK] = lambda e: e.s16(0, 1); s.run(300)
        check(s.loops() == old and s.on() == set(old) and s.b(bm.LSTATE) == bm.LS_PLAY and s.used() == set(old) and not s.b(bm.LMIXT) & 1, 'disk full in the middle: the 4 loops stay')
    if 's' in locals(): check(not s.e.odd, 'no odd accesses')


# engine cases: first loop ms, card KB per ms, seek ms, mono, tap at (part of the round), mute loop 2, then
ENGINE = [(2100, 1.5, 2, 0, .45, 0, 'undo'), (2100, .8, 12, 0, .45, 1, 'play'), (2100, 1.5, 2, 0, .004, 0, 'play'), (2100, 1.5, 2, 1, .985, 0, 'play'), (2050, 1.5, 4, 0, .3, 0, 'again'),
          (3300, 1.5, 4, 1, .1, 0, 'play'), (900, 1.5, 2, 1, .4, 0, 'play'), (900, 1.5, 2, 0, .1, 0, 'undo'), (3900, 1.5, 2, 1, 0, 0, 'redo')]


def engine(image, check, k):
    import loop_engine as E; first, kb, seek, mono, at, mute, then = ENGINE[k]; s = E.X(image, bm.build()[1], float(kb), float(seek), bool(mono), 2.0, True); e = s.e; b = e.rb; V = bm.V_OWNER
    e.wb(bm.SONG_44K, 1); e.ww(bm.VARI_PM, 1000); e.wb(bm.PAGE, bm.P_LOOP); s.call('menu', 5)
    def key(g, c):
        for x in (c, c | 0x4000): e.ww(bm.KEY_EVENT, x); s.call(g); s.commit()
    def press(c): e.ww(bm.KEY_EVENT, c); s.call('menu', 9); s.commit()
    s.tap(); s.run(first); s.tap(); s.run(1300); rate = s.units_per_ms(); ms = e.rl(bm.LLEN) / rate; per = 0x8000 // (12 if mono else 24); pads = lambda: [b(bm.LAYPAD + i) for i in range(b(bm.NLAYER))]
    on = lambda: {b(V + c) - 0x10 for c in range(4) if b(V + c) >= 0x10 and e.rl(bm.V_CB + 4 * c) == 0x14F432}
    def settle():
        for _ in range(80):
            if not (b(bm.LPEND) or b(bm.LHAND) or b(bm.LJQ)): break
            s.run(50)
        s.run(120)
    def dub(w=.2): s.run(ms * w); s.tap(); s.run(ms + 500); wait_play(); settle()
    def wait_play():
        while b(bm.LSTATE) != bm.LS_PLAY: s.run(5)
    def late(p, since=0):                                              # when a unit was recorded, when it is heard: how far from whole rounds?
        out = []
        for t, x in s.heard[p][since::53]:
            if x is None: return 999
            r = s.rect.get(x >> 24 & 0x7F); n = (x >> 16 & 0xFF) * per + (x & 0xFFFF) // (12 if mono else 24)
            if r and n < len(r): out.append(abs((t - r[n] + ms / 2) % ms - ms / 2))
        return max(out) if out else 999
    def mix(at):
        left = lambda: (at * ms - e.rl(bm.LPHASE) / rate - s.t + e.rl(bm.LCLK_LAST)) % ms
        while left() > 60: s.run(4)
        while 1.5 < left() < 100: s.wait(1)
        n0 = {p: len(s.heard[p]) for p in range(16)}; s.tap(); s.run(ms + 100); wait_play(); m = b(bm.LAYPAD); settle(); return m, n0
    if then == 'redo':                                                 # v2.28: a loop that joins in the last block of its take
        dub(); p = b(bm.LAYPAD + 1); a, z, _ = s.units(p); ends = []
        for tail in (700, 1900):                                   # ms left in the loop when it would come in (300 ms after the key)
            press(bm.K_LEFT); s.run(200); goal = (e.rl(bm.LAYPH + 4) / rate + ms - tail - 300) % ms
            left = lambda: (goal - e.rl(bm.LPHASE) / rate - s.t + e.rl(bm.LCLK_LAST)) % ms
            while left() > 60: s.run(4)
            while 1.5 < left() < 100: s.wait(1)
            n = len(s.heard[p]); press(bm.K_RIGHT); s.run(2.2 * ms); h = s.heard[p][n:]; pos = [None if x is None else (x >> 16 & 0xFF) * per + (x & 0xFFFF) // 12 for _, x in h]
            jumps = [(p1, q1) for p1, q1 in zip(pos, pos[1:]) if p1 is None or q1 is None or (q1 - p1) % (z - a) != 1]; ends.append(z - pos[0])
            check(len(h) > ms * rate and not jumps and late(p, n) < 3 and (pos[0] - a < 9) == (tail < 990), 'redo with %d ms left: comes in at %d of %d, no wrong sound %s' % (tail, pos[0], z, jumps[:3]))
        check(s.under == 0 and not e.odd, 'no late reads, no odd accesses'); return
    for _ in range(3): dub()
    old = pads(); check(len(old) == 4 and on() == set(old), '4 loops run')
    if mute: key('g6', bm.K_STATUS + 1)
    u0 = s.under; m, n0 = mix(at); a, z, l = s.units(m); u = e.rl(bm.LLEN); rot = e.rl(bm.LROT); note = [x for x in s.note if str(x).startswith('MIX')][-1]
    check('record mask 10' in note and not s.lostb and not s.bad, 'the take: %s' % note[note.index('record'):]); blk = lambda k: s.pads[m][k:k + 2]; check(z - l == u and (a - l == u - rot or rot == 0 and a == l) and (a == l or z - a > per) and l >= bm.BL_X and (l > bm.BL_X) == (at * u < per), 'its pad: %d..%d, loop %d, it was started %.0f ms into the round' % (a, z, l, rot / rate)); check(e.boot is None or (b(bm.BLDONE), b(bm.BLNOT)) == (5, 0), 'all 5 takes got their blend (%d, %d not)' % (b(bm.BLDONE), b(bm.BLNOT)))
    keep = [old[1]] if mute else []; check(pads() == [m] + keep and on() == {m, *keep}, 'the mix sounds%s, the others have stopped' % (' and the muted loop runs on' if mute else ''))
    h0 = s.heard[m][0][0]; check(all(len(s.heard[p]) - n0[p] > (ms - 50) * rate for p in old), 'the old loops sounded during the whole take')
    check(late(m) < 3 and all(late(p, n0[p]) < 3 for p in old), 'mix in its place: %.1f ms (the loops: %s)' % (late(m), ', '.join('%.1f' % late(p, n0[p]) for p in old)))
    quiet = [max(t for t, c, v, o in s.ev if o == '%02X' % (0x10 + p) and v == 0 and t < h0 + 90) - h0 for p in old if p not in keep]; check(-20 < min(quiet) and max(quiet) < 6, 'the old loops go quiet %.1f..%.1f ms around its start' % (min(quiet), max(quiet)))
    check(s.under == u0 and not e.odd, 'no late reads, no odd accesses')
    if then == 'undo':
        s.run(600); n1 = {p: len(s.heard[p]) for p in range(16)}; press(bm.K_LEFT); s.run(300); settle(); s.run(.4 * ms); check(pads() == old and on() == set(old) and all(late(p, n1[p]) < 3 for p in old), 'undo: all 4 back in place (%s ms)' % ', '.join('%.1f' % late(p, n1[p]) for p in old))
    if then == 'play':
        s.run(300); key('g3', bm.K_STOP); s.run(200); check(not on(), 'STOP'); n1 = len(s.heard[m]); t = s.t; key('g3', bm.K_PLAY); s.run(1.5 * ms); h = s.heard[m][n1:]; pos = [None if x is None else (x >> 16 & 0xFF) * per + (x & 0xFFFF) // (12 if mono else 24) for _, x in h]
        size = z - l; jumps = [(i, p, q) for i, (p, q) in enumerate(zip(pos, pos[1:])) if p is None or q is None or (q - p) % size != 1]
        check(pos and pos[0] is not None and abs(pos[0] - a) <= 1 and not jumps, 'PLAY: from the top of the loop (%s of %d), round without a hole %s' % (pos[:1], a, jumps[:3])); check(h[0][0] - t < 80 and s.under == u0, 'it starts after %d ms' % (h[0][0] - t))
    if then == 'again':
        for _ in range(3): dub(.12)
        old = pads(); check(len(old) == 4 and on() == set(old), '3 more on top'); m2, n0 = mix(.6); check(pads() == [m2] and on() == {m2} and late(m2) < 3 and not s.lostb and not s.bad and s.under == u0, 'the second mix: %.1f ms' % late(m2)); check(len({p for p in range(16) if s.pads[p][:2] != b'\xff\xff'}) <= 5, 'the loops from before the first mix are gone')


def main(image_path, what='all'):
    if what.endswith('.png'): what = 'all'                             # (run_all gives every test a picture name)
    image = open(image_path, 'rb').read(); bad = []
    def check(ok, w):
        print('%s %s' % ('ok  ' if ok else 'FAIL', w), flush=True)
        if not ok: bad.append(w)
    parts = ['engine:%d' % k for k in range(len(ENGINE)) if what in ('all', 'engine')] + ['cases:%d' % k for k in range(CASE_N) if what in ('all', 'cases')]
    if parts:
        import subprocess; from concurrent.futures import ThreadPoolExecutor
        def part(k): return k, subprocess.run([sys.executable, '-I', os.path.abspath(__file__), image_path, k], capture_output=True, text=True)
        with ThreadPoolExecutor(3) as pool:
            for k, r in pool.map(part, parts):
                print('--', k); print(r.stdout.rstrip())
                if r.returncode: print(r.stderr[-900:]); bad.append(k)
    elif what.startswith('cases:'): cases(image, check, int(what[6:]))
    elif what.startswith('engine:'): engine(image, check, int(what[7:]))
    print('FAILED: %s' % bad if bad else 'all ok'); return bool(bad)


if __name__ == '__main__': sys.exit(main(*sys.argv[1:]))
