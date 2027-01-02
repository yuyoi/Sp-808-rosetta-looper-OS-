"""JSW v0.9b = v0.9 + looper fixes after the first hw test + a debug trace.

User, v0.9 on hw: layer 1 fine; when layer 2 ended it landed on Roland's SAMPLING setup (0x20), loop 1
stopped, "Finished." popped up, and things felt slow ("loading").
Found:
- 0x13FC0E (go to screen) does nothing while 0x42790E bit 1 is set (the sampling lock: 0x13F2D0 sets it,
  0x13F2C2 sets bits 1-2, 0x13F2DA clears them). Stock uses 0x13FC8A to force it (unlock, switch, relock).
  Our looper cancel (double tap / hold / EXIT on 0x22) used the plain call: the jump was ignored, our state
  was already reset, so stock carried on (its record screen, "Finished.", SAMPLING setup, pads off).
  Now: unlock (0x13F2DA) before every looper jump back to screen 5.
- The commit (0x13F9C2) loops while current != pending (so a jump from event 0 is followed at once) and
  sends events 5 and 2 after that loop. Clearing MSTATE inside 0x23 event 2 let stock's own redraw draw
  "Finished.". Now event 2 only marks the take written; the layer is processed on the next 0x23 idle.
- w22/w23 test LOOPTAKE before MSTATE; screen 5 enter clears a stale LOOPTAKE.
- LOOP page / looper record frames: 4 per second (lp_draw is ~44k instructions).
Debug: ENTER on the LOOP page toggles a trace (last 15 looper events, letter + 4 hex digits):
  A arm (0 first, 1 overdub, FFFF no free pad)   S stop asked (1 tap, 2 auto)   E 0x23 enter: take wave
  P pending screen after 0x23 enter   W take written   D layer done: length units   F take failed
  C cancel (state)   X stop all   G jump back (go-to result, 1 = ok)   R tap (state)   H hold (state)
  plus a live line: M mstate, T looptake, S lstate, N layers, L lock byte 0x42790E.

v0.9 notes follow.
JSW v0.9 = v0.8 + LOOPER v1 (pad layers), all on the PAD SAMPLING button (= the user's footswitch).

Controls on the LOOP page (and while a looper take runs):
  tap            EMPTY -> REC (layer 1) -> tap closes the loop -> PLAY; PLAY -> DUB (a new layer, exactly
                 one loop long, ends by itself) -> PLAY; STOP -> PLAY (restart).
  double tap     (2nd press < 400 ms) stop all (cancels the take the 1st tap started); during REC: cancel.
  hold >= 1.2 s  (on release) UNDO the last layer (cancels the take the press started); if it was
                 stopped: CLEAR all layers. EXIT while recording cancels the take.
Engine:
- Layers = up to 4 free pads of the current bank, recorded with the stock sampler forced to Pad Play TRIG
  (0x4277CB = 1), Loop ON(S-E) (0x4277CC = 1), no auto trim/divide (0x4277CD/CE), overdubs INSTANT
  (0x4277C9 = 0); the user's settings are restored after each take.
- Pad entry (32 bytes, 0x4225B4 + 32 * pad): +0 start, +4 end, +8 loop point (longs, packed disk positions:
  32 KB block << 16 | byte offset, 24 bytes stereo / 12 mono per 16-sample unit; 0x14D584 / 0x14D498), +12 wave, +14 flags
  (bits 0-1 loop OFF/S-E/L-E, bits 2-3 pad play GATE 0 / TRIG 4 / DRUM 8, bit 7 mono; table 0x166012),
  +15 level, +16/+20 the recorded start/end. 0x122642 empties an entry, 0x122C1A frees a wave.
- Layer 1 sets the loop length LLEN (units). Every overdub is trimmed to exactly LLEN, so all layers loop
  sample-locked. The loop clock is LPHASE in units, advanced from the time in ms (now_ms) at the song's sample rate and VARI (the
  remainder carried). An overdub starts at once (phase S) and later starts playing when the clock passes S
  again (spin-wait on the 1 ms counter for the last <= 60 ms). Restart: layer 1 at phase 0, the others at S.
- Pads keep playing while a looper take records: the stock "all pads off" (0x1371F4 @0x13C9D6) and the pad
  vtable switches (0x13704A @0x13C99E, 0x13CE62, 0x13CDFE; a switch stops all pads) are skipped while
  LOOPTAKE is set. The sampling vtable 0x1662D6 is the normal one plus "pad press starts an armed take".
- Single pad stop: 0x137448(r0 pad, r1l 0) (r1l 0xFF = by pad play mode: TRIG/DRUM ignore note-off).
- The take is written into its pad by stock 0x23 event 2; then we trim it and go back to the LOOP page.
v1.0: KEYS mode (SYSTEM / the KEYS tile): the pads play one sample from DSP1's delay RAM, 8 voices, pad 8 = root.
Not yet: MIDI control (the MIDI input path is table driven, still to find).

v0.8 notes follow.
JSW v0.8 = v0.7f + our own record / take-done screens + the 7-segment line as a ticker.

Record screen (0x22, our take flow only; SHIFT+PAD SAMPLING keeps the stock screens):
- Event 5 (redraw) is ours alone. Event 6 (idle) re-does the stock logic without its drawing:
  disk full (0x14D91E(0) == 0) -> stock event 0x19, which stops the take and goes to 0x23;
  "Waiting Signal" -> "Now Sampling" when 0x4277D0 bit 2 is set and 0xFFF0DC bit 0 is clear
  (clear bit 2, text pointer 0x427910 = 0x166298). Then our redraw, at most every 100 ms.
- Timer: the boot ROM's 1 ms counter 0x40185E (8-bit timer 1 IRQ 0x93F0, which also drives the OS's
  10 ms tick 0x4278B4), started when the signal arrives. Big "MM:SS.T".
- Meter: max of the input meter records 0x427838 (L) / 0x42783E (R), byte +0 = level 0-127 (the high byte
  of the DSP peak word, written every main-loop pass by 0x13D0DE). 42 segments, 1 dB each (-42..0 dBFS),
  peak hold 1.5 s then falls 1 segment per frame.
- Remaining: free 32 KB blocks = @0x411B6E - @0x42741A - 3 (as stock 0x14D90E/0x14D948).
  Stereo 44.1 kHz = 0x8000 * 16 / 24 frames per block = 0.4953 s; mono (0x426E29 bit 1) twice that.
- Level history: the max level per frame, 128 slots; when full, pairs merge and the step doubles.
Take-done screen (0x23): event 2 stays stock (writes the take into the pad), then ours; 5 = ours; 6 = no meter.
  Shows the length, the pad and the take's level envelope.
7-segment line (LCD RAM rows 0-1): digits 0-11 are the stock time counter ("HH-MM-SS-FF", 0x1441FE).
  Boot ROM APIs: 0x4003DC set digit (r0l), 0x4003E4 write pattern er0 under mask er1 (digit++).
  Pattern = row 0 word << 16 | row 1 word, type-0 bits: row 0 a 0x2000 g 0x1000 c 0x0800 b 0x0400,
  row 1 f 0x2000 e 0x1000 d 0x0800 dp 0x0400 (other digit types are shifted by the ROM, tables 0xA226/0xA23F).
  Pages every 2.5 s on our screens: "ROSETTA OS", "VER 0.8", "<n> MB LEFT".
LOOP page: the LCD test page and the boot ROM dump are gone ("coming soon" until the looper lands).

v0.7f notes follow.
JSW v0.7f = v0.7e + pixel-exact LCD output (writes the boot ROM's LCD RAM directly) + boot sound.

The boot ROM dump (v0.7e, dump/BOOTROM.BIN) explains every LCD symptom: the blit API reads its source as
7 pixels per byte (bit 0 ignored), and the LCD RAM image at 0x40187A (34 rows x 24 bytes, 6 px per byte) is
streamed to the LCD by an interrupt. See gfxlib's docstring.
- gfx_flush packs the 128 px framebuffer into the LCD RAM (6 px per byte) at LCD x 4: no blit, exact pixels.
- Roland-chan's frames are stored in that format and copied straight in (bootanim): no more lost columns.
- Boot sound: the first idle event on screen 5 after power-on plays pad 16 (note-on 0x13735E, velocity 127),
  so whatever is recorded on pad 16 is the boot sound.
- Test page (SONG): T0 probe sheet through gfx_flush only; ENTER still saves the boot ROM dump.

v0.7e notes follow.
JSW v0.7e = v0.7d + boot ROM dump to disk (ENTER on the test page).

User, v0.7d on hw (photos 2026-10-13):
- T0 probe through the 24 px flush: every LCD pixel at x = 7 mod 8 (the last bit of each LCD byte) is missing,
  and at every strip seam 3 stray dots appear where the strip's 4th ("spill") byte lands shifted right by 5.
- T1 (22 px strips at x = 2 + 22s): the solid band breaks at every seam.
- T2: flag 0x80 is not a raw format (all six encodings garbage) - the OS's own bitmaps are compressed
  (0x1684BA: header 45 8E = 69 x 14 | 0x80, then run codes).
To stop guessing, dump the boot ROM (blit, LCD driver, every API) with Roland's own file save:
  stock "Saving..." for SP808.PRG (0x127670, from the boot combo at 0x11F264, drive 0): header at 0x440000,
  memcpy API 0x400224(er0 src, er1 dst, n on stack), then 0x10B61A(r0h 0x13, e0 0xFFFF, r0l drive,
  er1 = 11-char 8.3 name, stack: buffer, size).
ENTER on the test page saves BOOTROM.BIN (0x000000-0x0FFFFF) and BOOTRAM.BIN (0x400000-0x402FFF: the API jump
table at 0x400200 and the boot ROM's RAM), each with an 8-byte header (start, size), then prints both results.
It overwrites sample RAM at 0x440000-0x540008 like the stock PRG save does: power-cycle afterwards.

v0.7d notes follow.
JSW v0.7d = v0.7c + LCD probe test page (diagnostic).

User, v0.7c on hw (photos 2026-10-13): HOME clean. MPC page ~95%: a few strokes lost, all on the last pixel of
an LCD byte (LCD x 31, 47, 79: the final T stems of START / INSTANT, the L stem of CLASSIC). The OS only ever
calls the blit with flag 0x80 in the rows byte (0x132474: e0 = 0x14A0) on bitmaps from boot-ROM resources;
the flag-clear row format we use is only used by the boot logo (which has a seam gap too).
Test page (LOOP, dial):
  T0  probe sheet through gfx_flush (24 px strips): rows 0-7 sawtooth (pixel at (x, x mod 8)), rows 9-10 solid,
      rows 12-19 a 1 px line on every 3rd column, rows 22-31 ticks every 8 px (tall every 24) + labels
  T1  the same sheet as 22 px strips at x = 2 + 22*s (the old way)
  T2  flag-0x80 format probe: six 24x32 boxes at x = 0, 24 .. 120 (e0 = 0x18A0), digit n in box n, each in a
      different encoding: 1 page-major LSB-top, 2 page-major MSB-top, 3 column-major LSB-top,
      4 column-major MSB-top, 5 rows 3 bytes, 6 rows 4 bytes (our format)

v0.7c notes follow.
JSW v0.7c = v0.7b + LCD flush in 24 px strips at byte-aligned x (fix for the broken screens).

User, v0.7b on hw (photos 2026-10-13):
- Test page V0 (22 px strips from flash, the boot animation's format) draws right, except 1-2 dead columns
  at the strip seams x = 24, 46, 68, 90 (the boot logo has the same gap through the "O" of ROSETTA).
- The MPC page (32 px strips from RAM) is sheared diagonally: for w = 32 the boot ROM steps a longer row
  than 4 bytes. Fits "bytes per row = w/8 + 1, rounded up to even" (22 -> 4, 56 -> 8 as stock, 32 -> 6).
- Bottom line "SP FFF914 B FFF924": the stack is in on-chip RAM (0xFFFxxx), not near our RAM.
Fix (gfxlib.gfx_flush): convert the 128 px framebuffer into 6 strips of 24 px (4-byte rows) blitted at
LCD x = 0, 24 .. 120: every seam lands on a multiple of 6 and 8, so no strip shares an LCD byte with the next.
Canvas at LCD x 4-131.
Test page (LOOP, dial): V0 = 22 px strips from flash (reference), V1 = 24 px strips from flash,
V2 = the same 24 px strips copied to RAM first. Framebuffer stays at 0x43E000, staging at 0x43E200.

v0.7b notes follow.
JSW v0.7b = v0.7 + framebuffer moved to RAM 0x43E000 + LCD test page on LOOP (diagnostic build).

User, v0.7 on hw (photos 2026-10-13): HOME/MPC shapes in the right places, but thin lines and text broken
into dots everywhere ("less black stuff"). The emulator draws them right and h8sdis agrees with every engine
instruction, so the LCD path or the RAM at FB (0x43C100) misbehaves on the real unit.
- Normal pages: FB moved to 0x43E000 (guess: 0x43C100 is used by the stack or the boot ROM).
- LOOP page = test page. The dial / </> picks a variant (0-5). Each one clears the LCD (API 0x4003D4), blits
  the MPC page pre-rendered in Python (rows 0-23), then prints with Roland's text API on row 3:
  "V<n> SP<er7 now> B<er7 at boot>".
    V0  22-px strips (as the boot animation) from flash
    V1  32-px strips from flash
    V2  32-px strips from flash, blitted twice (does the blit combine with the screen?)
    V3  32-px strips copied to RAM 0x43C100 (old FB), blitted from there
    V4  same via RAM 0x43E000 (new FB)
    V5  same via RAM 0x43D000

v0.7 notes follow.
JSW v0.7 = v0.6j + our own graphics engine: new HOME and MPC page (no Roland text API on screen 5).

User, 2026-10-13: "with looper I want a fully new interface ... same for MPC mode, Roland did shitty graphics".
Mockups art/ui_mock_v1.png approved ("looks dope").
- tools/gfxlib.py: RAM framebuffer (FB, 512 bytes at RAM +0x100) drawn with our routines (put8 / fill / text /
  bitmap, modes set/clear/invert) and our fonts (tiny 3x5, 5x7, 7-segment digits) and icons (tools/ui_gfx.py),
  pushed to the LCD with the boot animation's blit call, 4 strips of 32 px at x = 2..129.
- HOME: 4 icon tiles (MPC / LOOP / KEYS / SYS), dial or arrows (LEFT/RIGHT too) move, ENTER opens.
- MPC page: PAD / REC / START rows (5x7), selected row inverted, 4x4 pad map (filled = has a sample,
  outline = empty, framed + inverted centre = selected; pad 1 bottom left), messages as pop-ups.
- The stock record / result screens (0x22 / 0x23) still draw Roland's graphics: next build.
- draw saves er2/er3 itself (the engine uses er0-er3), so every caller sees them kept.

v0.6j notes follow.
JSW v0.6j = v0.6i + EXIT cancels a take.

User, v0.6i on hw (2026-10-13): "works as expected". Then: EXIT while sampling must just stop, not save,
and go back to the menu.
- EXIT on the record screen 0x22 (recording or waiting for signal): our flow ends at once (MSTATE idle,
  "take canceled") and we go to screen 5. Stock 0x22 leave (event 1, 0x13CAB6) stops the recording
  (0x13CB54) and unlocks; 0x23 is never entered, so its event 2 never writes the take into a pad.
- EXIT on the result screen 0x23 (was RETRY): stop the take preview like stock EXIT does (0x14D136,
  0x14D078; stock then shows "Try Again."), put the take pad back to its entry from before the take,
  then home with "take canceled".
- The take pad's entry is now saved in start_rec for every mode (was CLASSIC only).

v0.6i notes follow.
JSW v0.6i = v0.6h + encoder in our menu + CLASSIC records into the pad you selected.

User, v0.6h on hw (2026-10-13): "it seems to sample now", but "ENTER can't start a random sample in
CLASSIC, it's got to show you what sample you've selected or say pick a sample as a start point".
Also "make the encoder also work in the menu".
- Encoder: the main loop stores the per-pass VALUE dial delta at 0x427058 (0x13139A, boot API 0x400490)
  before sending event 6 (idle, every pass with no screen change, 0x13FA32) to the screen.
  Screen 5 on event 6: delta > 0 acts as RIGHT (HOME page: DOWN), delta < 0 as LEFT (HOME: UP).
- MPC page rows: "Pad: 05 used" / "Rec: CLASSIC MPC" / "Start: INSTANT" / help or debug.
  UP/DOWN picks the row, </> or the dial changes it (Pad row: steps pad 1-16).
  Hitting a pad on the MPC page selects it (and plays it, stock). Power-on: no pad selected ("--").
- CLASSIC: ENTER / SAMPLE / PAD SAMPLING record into the selected pad S (its entry saved first).
  No pad selected -> "hit a pad first!". Result screen: ENTER = keep on S, pad P = P gets the take and
  S gets its saved entry back, then P becomes the selected pad. No more temp pad / first free pad.

v0.6h notes follow.
JSW v0.6h = v0.6g + MPC page rework + CLASSIC "replace" + pad-pick fix attempt + debug line.

User, v0.6g on hw (2026-10-13):
- CLASSIC: "recorded in slot 1 when I pressed 13": the take stayed on the take pad T, no swap.
- "after 1 sample it says full": the bank was already full of old test takes (BANK FULL = all 16 used).
- Menu: no ENTER -> mode list. Change Rec with </> like Start. ENTER and SAMPLE start sampling.
Changes:
- MPC page: UP/DOWN picks the Rec or Start line, </> changes it, ENTER = take (same as PAD SAMPLING).
  SAMPLE opens the MPC page from anywhere; on the MPC page it starts a take. The mode-list page is gone.
- CLASSIC = replace (user: "Replace"): the take records into the first free pad T, or pad 16 if the bank
  is full. T's 32-byte entry is saved before the take. Pad P on the result screen: P <- take,
  T <- its saved entry. P's old sample is dropped from the pad (its data stays on disk). P == T: stays on T.
  (Recording over a used pad does not delete its data: event 2 of 0x23 only rewrites the pad entry.)
- The pad hit on the result screen is caught twice over: key group 1 (g1) and the screen wrapper w23.
  The key dispatcher 0x13F2F0 skips a group handler when its bit is set in the mask 0x427906 (set by
  0x13F2E8; bit 1 = pads, set to 0x0002 at 0x13AC1C) and then sends the key to the screen as event 9.
- Debug line on the MPC page after a take: "<path> T<t0>/<t> P<p> <res>", pads 1-based.
  path G = g1, W = w23, E = ENTER. t0 = take pad when the take started, t = 0x4277C8 at the hit,
  p = pad hit. res K = done, k = done but T not restored, S = same pad, F = pad read failed,
  N = not CLASSIC, C = not on screen 0x23, - = ENTER.
- Fixes: our 4 mode keys and PAD SAMPLING are ignored while our take runs (PAD SAMPLING still reaches
  the record screen, where stock stops the take; before, it could start a second take), and
  PAD SAMPLING goes to stock on the stock sampling screens 0x1F-0x24.

Earlier notes: build_v06g.py and the docstring chain before it.
usage: python -I build_v08.py raw.bin outdir
"""
import math, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h8asm import Asm
from make_prg import check, SIZE, VER_HDR, VER_CODE
import bootanim
import gfxlib

VERSION, VER_TXT = 1250, '2.50'              # 2.50 = an effect file starts with empty cells; 2.49 = effect files (.RFX) after VOICE in MFX > ENGINE, only if the disk has any; 2.48 = count-in and click for loop 1, the 5th slider says what it moves (and ROUTING switches it), LED SHOW: all on; 2.47 = FX RETURN moves the effect's real return, MFX off / tuner exit bring back what was on; 2.46 = a song with the pads panned hard left by mistake plays them in the middle (pads_mid); 2.45 = starts without the disk, a pulled card is noticed (boot_disk, cp_main); 2.44 = the loops get their sound while a take is saved (SV_HOOKS); 2.43 = the OS knows a touch screen (touch_os); 2.42 = no click where a loop starts again (blend); 2.41 = PLAY: every loop sounds from the start; 2.40 = LOOP SETUP, loop 1 by BPM and bars; 2.39 = looper: a tap with 4 loops mixes them and the new playing into loop 1; 2.37 = a recorded block makes every older copy of it in RAM invalid: a new loop on a cleared pad played half a second of the old one; 2.36 = looper: a mute is sent to the DSP again five times a second, ENTER > VOICES shows what the voice of every loop does; 2.35 = looper: a new layer records the input only, not the loops that play (Roland puts playing pads on the REC bus while sampling); 2.34 = card builds: every recorded block is compared with the card and written again if it did not land (a write could stop half way without a word); LAB > CARD CHECK; 2.33 = card builds: a read that never arrived is read again (it left half a second of an older take in a new loop); LAB > CARD READS; 2.32 = tuner: PLAY A STRING shows the input level and what the tuner hears; 2.31 = card builds: a card that is slow to take a write no longer leaves a hole in a take; LAB > CARD WRITES; 2.30 = tuner: the DSP's number comes in as a level meter; a joined loop's pad starts at its start on every screen; 2.29 = tuner: looks for the DSP's number in all 8 host bytes; 2.28 = LOOP page: a new loop comes in at once, in time; KEYS after MFX; 2.27 = LOOP page: RIGHT = redo; undo / clear never touch a pad that is not the loop's any more; 2.26 = LOOP page: overdub decay on the VALUE dial; 2.25 = guitar tuner page (tuner.py, tundsp.py); 2.24 = CARD tile on the home menu, LEFT / RIGHT go round; 2.23 = LAB > UPDATE: ASK / AUTO, an update saves the song; 2.22 = SWAP CARD saves only to the card that was in at the question; 2.21 = the disk after an update: commands to a Zip type drive need bit 3 of the gate array's mode register; 2.20 = card swap; 2.19 = updates over Wi-Fi / MIDI with and without a disk; 2.18 = with one; 2.17 = OS update over Wi-Fi or MIDI (wu_os.py); 2.16 = an update no longer ejects the disk, the disk watch also tries ATAPI DEVICE RESET; 2.15 = loop length right (pad positions are packed), real ms everywhere (the clock ran 31 % fast), song rate + VARI; 2.14 = a disk that comes up late is found from the home menu; 2.13 = KEYS never hangs on a bank that can't load; 2.12 = LOOP page: PLAY / STOP keys, STATUS A-D = mute, faders A-D = loop levels, EXIT = home; 2.11 = LAB > PARTITIONS: open partition 2-4 of a card; 2.10 = CF: SD adapters with an FC1307A chip wake after one bad read; 2.09 = CF: writing the partition table back at power-on wakes them; 2.08 = CF: FORMAT writes the whole cylinder number; 2.06 = CF: an adapter that gives the same wrong data for every sector: nine other kinds of read, WAY 1-9 in the CARD LOG; 2.03 = CF: a card with the PC's "not ejected" mark is not taken for unformatted; wrong data without an error: the CPU reads by itself, longer CARD LOG; 2.02 = CF: the card is reset and asked again when it is not ready, LAB > CARD LOG; 2.01 = MFX slots 2 / 3 audible + in series, DUB never waits for a signal, CF mount retry (cf_patch); 2.00 = VOICE (Narrator + vocoder), diskless boot, EXIT one level up, talk-back, VOCODER routing; 1.99 = Rosetta menu style (D-70 / HR-GP5), CHORUS / FLANGER / PHASER as MOD modes + rows P4-P6; 1.98 = KEYS synth only (SAMPLE 0 plays at once), MPC / MFX cursors split; 1.97 = MFX effects: FILTER / DRIVE+CRUSH / DELAY / MOD per slot; 1.96 BUTTONS
LOCK_BYTE = 0x42790E                        # bit 1: sampling lock (go-to-screen refused while set)
LP_FRAME_MS = 250                           # LOOP page refresh
# looper
PAD_PLAY_SET, LOOP_SET, AUTO_TRIM_SET, AUTO_DIV_SET = 0x4277CB, 0x4277CC, 0x4277CD, 0x4277CE
VT_SWITCH, ALL_PADS_OFF, STOP_PAD = 0x13704A, 0x1371F4, 0x137448
WAVE_FREE, ENTRY_EMPTY = 0x122C1A, 0x122642
TAKE_ENTRY, TAKE_WAVE = 0x4277D8, 0x4277E4
PATCH_VT, PATCH_OFF = (0x13C99E, 0x13CE62, 0x13CDFE), (0x13C9D6,)     # jsr 0x13704A / jsr 0x1371F4 sites
MAX_LAYERS, DTAP_MS, HOLD_MS, DUB_MARGIN_MS = 4, 400, 1200, 150
TRIG_WIN = 165                              # units (60 ms): spin-wait window for a layer start
# v2.15: a pad entry's start / end / loop point in RAM are packed disk positions (32 KB block << 16 | byte offset), not units
POS2UNITS, UNITS2POS = 0x14D584, 0x14D498   # (r0 wave, stack: position) -> er0 units from the take's start, -1 = none / the way back
SONG_44K, VARI_PM = 0x4225B2, 0x403312      # byte 1 = 44.1 kHz song, else 32; word: sample clock in per mille (1000 = VARI off)
LRATE_44, LRATE_32 = (round(fs / 16000 * 8192) for fs in (44100, 32000))            # units per ms << 13
MIN_MS, MAX_MS2 = 100, 30000                                                        # loop length: 100 ms .. 2 x 30 s
LS_EMPTY, LS_REC1, LS_BUSY, LS_PLAY, LS_DUB, LS_STOP = range(6)
PAD_NOTE_ON, BOOT_PAD = 0x13735E, 15        # note-on (r0 = pad 0-15, r1l = velocity); pad 16 = boot sound
CODE_BASE = 0x16B000
TICK_MS = 0x40185E                          # boot ROM counter (32-bit). NOT ms: timer 1 at 20 MHz / 64 / 239 = 1 per 0.7648 ms
MS_TICK = 50122                             # (measured on the unit: 45.88 s where 60 were expected). now_msN = the time in real ms
def ticks(ms): return -(-(int(ms) << 16) // MS_TICK)            # for the tests: the counter at which now_ms gives ms
def tick_ms(t): return t * MS_TICK >> 16
SEG_POS, SEG_PUT, SEG_MASK = 0x4003DC, 0x4003E4, 0x3C003C00   # 7-seg: set digit r0l / write er0 under mask er1
SEG_DIGITS, SEG_PAGE_MS = 12, 2500          # the stock time counter digits 0-11
LVL_L, LVL_R = 0x427838, 0x42783E           # input meter records, byte +0 = level 0-127
FREE_BLK, RSV_BLK, MONO_FLAG = 0x411B6E, 0x42741A, 0x426E29     # disk blocks (32 KB), mono = bit 1
SIG_WAIT_LO, SIG_STAT = 0x4277D1, 0xFFF0DC  # 0x4277D0 bit 2 = waiting for the signal; 0xFFF0DC bit 0 = no signal yet
REC_TXT_PTR, TXT_NOW_SAMPLING = 0x427910, 0x166298
EV_STOCK_FINISH = 0x19                      # stock 0x22 event that returns 1 (stop the take, go to 0x23)
FRAME_MS, PEAK_HOLD_FR, METER_SEGS = 100, 15, 42
PAD_GET, PAD_SET, PAD_SET_POST, PAD_REFRESH = 0x122946, 0x1229C2, 0x10B8DC, 0x137BC4
SMP_BANK, SMP_PAD, CUR_BANK = 0x4277C7, 0x4277C8, 0x40323C
BANK_SWITCH = 0x137B5A                      # (r0l = bank) 0x137AFA switch + wait until the pads are loaded (disk, blocking)
BANK_START, BANK_STEP, DISK_SERVICE = 0x137AFA, 0x137D9E, 0x120C30         # its parts: ask, run the state (0 = done), disk work
BANK_STATE, BANK_ST_IDLE, BANK_ST_LOAD = 0x4275A6, 0x137BF4, 0x137CC0      # state routine
BANK_FLAGS, DISK_REQ, VOL_CLUSTERS = 0x427578, 0x422138, 0x40F446          # bit 7 = switch asked; bit 1 = read a bank; 0 = no disk
BANK_LIMIT_MS = 4000
SMP_FLAGS_LO = 0x4277D1                     # low byte of the sampling flags word 0x4277D0 (word bit 6 = take done)
ANIM_BASE = 0x1A0000                        # moved from 0x170000: our code area grew past 20 KB
PAD_NORMAL = 0x137042                       # pad vtable -> normal play (0x1653E8)
# 0x148812: jsr 0x4003D4 (clear) / mov.l #0x1687E6,er0 / jsr 0x13177C (first 2 bytes) ...
SPLASH2_AT, SPLASH2_WAS = 0x148812, bytes.fromhex('5e4003d4' '7a00001687e6' '5e13')
SPLASH2_NEW = bytes.fromhex('5e11f15c' '5e4003cc' '5a148886')   # jsr 0x11F15C, jsr 0x4003CC, jmp epilogue
SCREEN_TABLE, SCREEN = 0x166D74, 5
KEYGROUP_TABLE = 0x166BE4
API_CLS, API_CURSOR, API_PUTS = 0x4003D4, 0x400434, 0x400440
GOTO_SCREEN, SMPL_LOCK, SMPL_UNLOCK = 0x13FC0E, 0x13F2D0, 0x13F2DA
KEY_EVENT, SCREEN_FLAGS, HOME_SCREEN, CUR_SCREEN, PENDING_SCREEN = 0x4278BA, 0x4278E2, 0x403256, 0x4278FC, 0x4278FE
STOCK_G1, STOCK_G2, STOCK_G8 = 0x13F3B6, 0x13F5C4, 0x13F44E
STOCK_G3, STOCK_G6 = 0x13F65E, 0x13F8A0                    # group = key code >> 4: transport, STATUS A-D
STOCK_SCR22, STOCK_SCR23 = 0x13C938, 0x13CE1C
FIRST_FREE_PAD, SELECT_PAD, ARM_TRIGGER, MEM_CHECK = 0x14D8EC, 0x13C426, 0x13C30E, 0x14D91E
PREVIEW_STOP_A, PREVIEW_STOP_B = 0x14D136, 0x14D078   # what stock 0x23 EXIT calls first (take preview object 0x43B5A6)
SEL_PAD, TRIG_MODE = 0x4277D4, 0x4277C9
SCR_SELECT_PAD, SCR_PARAMS, SCR_RECORD, SCR_DONE, SCR_AUTOTRIM, SCR_SYSTEM = 0x1F, 0x20, 0x22, 0x23, 0x24, 0x41
K_UP, K_DOWN, K_LEFT, K_RIGHT, K_EXIT, K_ENTER = 0x70, 0x71, 0x72, 0x73, 0xB0, 0xB1
K_SH_EXIT = K_EXIT | 0x100                   # SHIFT = +0x100 in the key word (like SHIFT+SYSTEM 0x181)
K_SONG, K_SYSTEM, K_SAMPLE, K_SH_SYSTEM = 0x80, 0x81, 0x82, 0x181
K_PADSMPL, K_SH_PADSMPL = 0x22, 0x122
K_PLAY, K_STOP, K_STATUS = 0x31, 0x32, 0x60  # STATUS A-D = 0x60-0x63
K_PADBANK = 0x20                             # PAD BANK (SHIFT = 0x120); stock: bank screen 0x0B via 0x13797A
WAIT_LEVEL = 3
ENC_DELTA = 0x427058                        # VALUE dial delta of this main-loop pass (signed word)
PAD_USED = 0x14D8AA                         # (r0 = pad) -> r0 = 1 if the pad holds a sample (current bank)
NO_PAD = 0xFF
# ---- KEYS: our 8-voice sampler program in DSP1 (built by keysdsp.py, loaded with the OS's own DSP routines) ----
import keysdsp
DSP_BASE = 0x1B8000                         # the DSP1 program table (3 bytes per word) in free flash
DSP_LOAD, DSP_COEF, DSP_ERAM = 0x1096D2, 0x108936, 0x108B64      # load program / coef+shift field / ERAM group
MIXER_PARAM, FX_CUR, FX_ROUTE_CODE = 0x11F2AE, 0x403000, 0x4031B6  # param 7 = FX insert point; 0x0C = master insert
FX_MUTE_WORDS = (0x1D, 0x2B)                # base words the OS mutes (0xF800) while swapping programs
DSP_READBACK = 0xC00004                     # 4 readback bytes written by the DSP (hostreg)
KS_IDLE, KS_WAIT, KS_REC0, KS_REC, KS_PLAY = range(5)
KEYS_LEVEL, KEYS_MAX_MS, KEYS_ROOT = 48, 1440, 7                  # level target; 1440 + 40 ms = 65268 < 65536 samples; pad 8 = root
THRU = 64                                                          # dry master through DSP1 while on the KEYS page (1.0)
KNOB_READ = 0x1277E8                         # (r0 = ADC channel) -> r0 = 0..127; PARA-A/B/C = channels 6/7/8
# Roland's DSP writers; while KEYS owns DSP1 their chip-1 writes are dropped (knob/FX code would hit our program).
GATES = [(0x108936, '01206df4', 'gate_coef', 'adr'), (0x1088C0, '01206df4', 'gate_raw', 'adr'),
         (0x108A5C, '01106df2', 'gate_pair', 'adr'), (0x108B64, '01106df2', 'gate_eram', 'adr'),
         (0x1096D2, '01106df2', 'gate_load', 'chip')]
CUT_HZ = [round(keysdsp.cutoff_hz(k)) for k in range(127)] + [0]       # knob A: 127 = filter off
F_HI = [keysdsp.filt_f(k)[0] for k in range(127)] + [0]
F_LO = [keysdsp.filt_f(k)[1] for k in range(127)] + [0]
Q_HI = [keysdsp.filt_q(k)[0] for k in range(128)]
Q_LO = [keysdsp.filt_q(k)[1] for k in range(128)]
ATT_MS = (0, 5, 10, 20, 35, 50, 75, 100, 150, 200, 300, 450, 600, 900, 1300, 2000)   # knob C / 8
ATT_PER = bytes(1 if ms and ms < KEYS_LEVEL else (ms // KEYS_LEVEL if ms else 0) for ms in ATT_MS)   # ms per step
ATT_INC = bytes(-(-KEYS_LEVEL // ms) if ms and ms < KEYS_LEVEL else (1 if ms else 0) for ms in ATT_MS)  # levels per step
NV = keysdsp.NVOICES
DSP_PROG, DSP_PARAMS = keysdsp.build()
import mfxdsp
MFX_PROG, MFX_PARAMS = mfxdsp.build()
MFX_BASE = DSP_BASE + 0x900                   # the MFX DSP1 program table, after the KEYS one
def dsp_addr(name): return 0x1000 | (DSP_PARAMS[name][1] << 2)
NKEYS, KEY_LO, MIDI_ROOT = 61, 24, 60                               # key ids 0..60 = root-24 .. root+36 semitones; MIDI C4 = root
PAD2KEY, MIDI2KEY = KEY_LO - KEYS_ROOT, MIDI_ROOT - KEY_LO           # pad p -> key p + 17; MIDI note n -> key n - 36
RATIOS = [keysdsp.delta_fields(2 ** ((k - KEY_LO) / 12))[:3] for k in range(NKEYS)]
INV_RATIO = [round(4096 / 2 ** ((k - KEY_LO) / 12)) for k in range(NKEYS)]   # ms of sample per ms of note, x4096
VEL_TAB = bytes(max(1, round(v * KEYS_LEVEL / 127)) if v else 0 for v in range(128))   # velocity -> level target
REL_MS = (0, 50, 100, 200, 300, 500, 750, 1000, 1500, 2000)         # release setting 0-9 -> total ms
REL_STEP = bytes(max(1, ms // KEYS_LEVEL) if ms else 0 for ms in REL_MS)   # ms per level step (KEYS_LEVEL steps)
KREL_DEFAULT = 3
MIDI_NOTE, MIDI_VEL = 0x42743B, 0x42743C                            # the stock MIDI parser's data bytes
MIDI_TABLE, STOCK_M_OFF, STOCK_M_ON = 0x164B88, 0x134D0C, 0x134D46  # handler table: note-off, note-on, ...

RAM_BASE = 0x43C000                         # unused RAM after the OS's last variable (0x43BAFE), see v0.6f
CANARY, PAGE, CUR, SMODE, WARN = RAM_BASE, RAM_BASE + 4, RAM_BASE + 5, RAM_BASE + 6, RAM_BASE + 7
MSTATE, REC_PAD, REC_HOLD, MSG = RAM_BASE + 8, RAM_BASE + 9, RAM_BASE + 10, RAM_BASE + 11
MCUR, D_PATH, D_T0, D_T, D_P, D_RES, SAVED_OK, SELPAD = (RAM_BASE + i for i in range(12, 20))
SAVED, DBGSTR, PADSTR = RAM_BASE + 0x20, RAM_BASE + 0x40, RAM_BASE + 0x50   # pad entry, debug text, "05"
GMODE, FB = RAM_BASE + 0x14, 0x43E000                                    # gfx draw mode, framebuffer
BOOTSND = RAM_BASE + 0x16                                                # 1 once the boot sound has played
REC_T0, REC_MS, LAST_DRAW, SEG_T = (RAM_BASE + 0x80 + 4 * i for i in range(4))   # longs: ms ticks
SEG_PG, PEAK, PEAK_HOLD, HIST_N, HIST_DIV, HIST_CNT, HIST_MAX, METER_N = (RAM_BASE + 0x90 + i for i in range(8))
TXT, SEGTXT, NUMBUF, HIST = RAM_BASE + 0xA0, RAM_BASE + 0xC0, RAM_BASE + 0xD8, RAM_BASE + 0x100  # 24, 16, 8, 128 B
HIST_LEN = 128
# looper (bytes, then longs)
(LSTATE, LOOPTAKE, NLAYER, LP_DISCARD, LPEND, LRUN, LMSG, LPRESSED, LST_AT_PRESS) = (RAM_BASE + 0x180 + i for i in range(9))
LSAVE = RAM_BASE + 0x18A                    # 5 bytes: pad play, loop, auto trim, auto divide, trigger
LAYPAD = RAM_BASE + 0x190                   # 4 bytes
LLEN_MS, LACC = RAM_BASE + 0x194, RAM_BASE + 0x196                  # words
LLEN, LPHASE, LCLK_LAST, LPRESS_T, LTAKE_PH, LDRAW_T = (RAM_BASE + 0x198 + 4 * i for i in range(6))
LAYPH = RAM_BASE + 0x1B0                    # 4 longs: the phase each layer starts at
LP_WRITTEN, LDEBUG, TR_POS = RAM_BASE + 0x1C0, RAM_BASE + 0x1C1, RAM_BASE + 0x1C2   # bytes
TRACE, TR_N = RAM_BASE + 0x1D0, 16          # 16 x (char, word)
DBGTXT = RAM_BASE + 0x200                   # 40 bytes
# KEYS (bytes at +0x240, longs at +0x260)
KSTATE, KSRC, KLOADED, KROUTE, KNEXT, KBANK = (RAM_BASE + 0x240 + i for i in range(6))   # KBANK = bank on the pick screen
BANKSTR = RAM_BASE + 0x2BC                                          # bank digits for the pick screen
KDIRTY = RAM_BASE + 0x246                                           # KEYS page needs a redraw (notes don't draw)
KACTIVE = RAM_BASE + 0x247                                          # KEYS owns DSP1 + the master routing right now
VPAD, VSTATE = RAM_BASE + 0x248, RAM_BASE + 0x250                   # per voice: pad (0xFF free), state 0-3
KREC_T0, KREC_MS, KTICK = (RAM_BASE + 0x260 + 4 * i for i in range(3))
KDRAW_T, KDIAG = RAM_BASE + 0x26C, RAM_BASE + 0x270                 # last periodic redraw (ms); 24-byte monitor text
VLVL = RAM_BASE + 0x258                                             # per voice: level target (velocity, release ramp)
KREL, KREL_T = RAM_BASE + 0x288, RAM_BASE + 0x28C                   # release setting 0-9; last ramp step (ms)
VEND = RAM_BASE + 0x2C0                                             # per voice: TICK_MS when its sample runs out (8 x 4)
VTGT = RAM_BASE + 0x2E0                                             # per voice: level target (velocity); VLVL = current
KATT, KREV, KSCUR, KAEP = (RAM_BASE + 0x2E8 + i for i in range(4))  # attack index 0-15, reverse, EDIT cursor, AGE_E pending
KATT_T, KNOB, KGATE, KAE_T, KNOB_T = RAM_BASE + 0x2EC, RAM_BASE + 0x2F0, RAM_BASE + 0x2F3, RAM_BASE + 0x2F4, RAM_BASE + 0x2F8
KROW = RAM_BASE + 0x300                                             # 32-byte text row for the EDIT page
KTHRU = RAM_BASE + 0x2FC                                            # 1 = pads/tracks pass through KEYS in PLAY
KBSEL = RAM_BASE + 0x2FD                                            # 1 = PAD BANK pressed: the next pad picks the bank
VMUTE = RAM_BASE + 0x3A0                                            # per voice: 1 = idle voice hard-muted in the DSP
KMXS, KMXSAW, KMXPUL, KPW, KMXTRI, KMXUNI, KDET, KOCT, KDCUR = (RAM_BASE + 0x3A8 + i for i in range(9))   # DDS-DSP page
# DDS-DSP items in screen order (2 columns x 4 rows): RAM, min, max, DSP field, kind (lvl: x4, pw: x16 - 128)
DDS_UI = [(KMXS, 0, 16, 'mxs', 'lvl'), (KMXSAW, 0, 16, 'mxsaw', 'lvl'), (KMXPUL, 0, 16, 'mxpul', 'lvl'), (KPW, 1, 15, 'pw', 'pw'),
          (KMXTRI, 0, 16, 'mxtri', 'lvl'), (KMXUNI, 0, 16, 'mxuni', 'lvl'), (KDET, 0, 15, None, None), (KOCT, 0, 4, None, None)]
# v1.9: DDS-DSP tabs (ENTER = next tab), LA (sampled attack, the oscillators carry the note), ENV (ADSR, filter env)
KDTAB, KDEC, KSUS, KFENV, KFDEC, KLAA, KLAF = (RAM_BASE + 0x3B1 + i for i in range(7))
VSUS, VLAS, VLAC = RAM_BASE + 0x3B8, RAM_BASE + 0x3C0, RAM_BASE + 0x3C8   # per voice: sustain level; LA state (0 none,
                                                                         # 1 sample fading, 2 sample out); last mxs coef
KFE_CUR, KFE_LAST = RAM_BASE + 0x3D0, RAM_BASE + 0x3D1                  # filter env (cutoff knob units), last cutoff written
KDEC_T, KFE_T = RAM_BASE + 0x3D4, RAM_BASE + 0x3D8                      # decay / filter env ramp clocks (ms)
VLAT, VSEND = RAM_BASE + 0x3E0, RAM_BASE + 0x400                        # per voice (longs): LA fade start, sample end
DEC_MS = (0, 50, 100, 150, 200, 300, 400, 500, 700, 1000, 1500, 2000, 3000, 4000, 6000, 8000)   # full-scale; 0 = off
DEC_PER = bytes(max(1, ms // KEYS_LEVEL) if ms else 0 for ms in DEC_MS)  # decay: ms per level step
FDEC_PER = bytes(max(1, ms // 64) if ms else 0 for ms in DEC_MS)         # filter env: ms per 2-unit step (128 units)
LA_MS = (0, 10, 20, 30, 50, 75, 100, 150, 200, 300, 400, 500, 700, 1000, 1500, 2000)    # sample time; 0 = LA off
LAF_MS = (1, 10, 20, 30, 50, 75, 100, 150, 200, 300, 400, 500, 700, 1000, 1500, 2000)   # sample fade-out
# items: (label, RAM, min, max, apply routine, display: ('n',) number, ('t', table, suffix), ('o', table, suffix) = OFF at
# 0, ('oct',)). Columns: even index left (x 5, max 13 characters), odd right.
# LFO (v1.92): one global LFO (like a JP-8000's LFO1) on the host, 15 ms updates: PITCH = vibrato on the oscillators
# (1/16-semitone osc table) and the sample (fine ratio table, 16 steps a semitone), LEVEL = tremolo (scales every
# voice's level target), FILTER = added to the cutoff (knob A + filter env). DELAY fades it in after each note-on.
KLFW, KLFR, KLFP, KLFF, KLFL, KLFD = (RAM_BASE + 0x4A0 + i for i in range(6))
LFO_V, LFO_LA, TREMF, FLFO, LFO_SH, LFO_PP, LFO_OFF = (RAM_BASE + 0x4A6 + i for i in range(7))
LFO_PH, LFO_RND, LFO_T, LFO_NT, LFO_U = RAM_BASE + 0x4AE, RAM_BASE + 0x4B0, RAM_BASE + 0x4B4, RAM_BASE + 0x4B8, RAM_BASE + 0x4BC
LFO_HZ = (0.2, 0.3, 0.5, 0.7, 1, 1.5, 2, 3, 4, 5, 6, 7, 8, 10, 12, 15)
LFO_INC = [round(65536 * hz / 1000) for hz in LFO_HZ]                 # phase (16 bit) per ms
LFO_WAVES = ['TRIANGLE', 'SQUARE', 'SAW', 'RANDOM']
VIB_CT = [round(d * 100 / 16) for d in range(17)]                     # PITCH depth -> cents (16 = a semitone)
RATIO_FINE = [keysdsp.delta_fields(2 ** ((k - KEY_LO + f / 16) / 12))[:3] for k in range(NKEYS) for f in range(16)]
# ARP (v1.93): pads / MIDI notes go to a held list (sorted, up to 8) instead of sounding; a step clock (1/16 notes at
# TEMPO) plays them one at a time through keys_note_on / keys_note_off, over OCTAVES, with GATE.
KARP, KARR, KARG, KARO = (RAM_BASE + 0x4C0 + i for i in range(4))     # mode, tempo, gate, octaves
AHELD, AN, ACUR, AIDX, ADIR, ALVL, AOFF = RAM_BASE + 0x4C8, RAM_BASE + 0x4D0, RAM_BASE + 0x4D1, RAM_BASE + 0x4D2, \
    RAM_BASE + 0x4D3, RAM_BASE + 0x4D4, RAM_BASE + 0x4D5
AT, ARND = RAM_BASE + 0x4D8, RAM_BASE + 0x4DC
ARP_MODES = ['OFF', 'UP', 'DOWN', 'UP+DOWN', 'RANDOM']
ARP_BPM = (60, 70, 80, 90, 100, 110, 120, 125, 130, 140, 150, 160, 175, 190, 210, 240)
ARP_STEP = [round(15000 / b) for b in ARP_BPM]                         # ms per 1/16 note
ARP_GATE = (25, 50, 75, 100)
# VOICE (v1.94): POLY / MONO (legato, last-note priority, GLIDE) / UNISON (4 detuned voices a note). Every pitch write
# adds LFO_OFF + GOFF (glide, MONO) + VDET[voice] (unison detune), in 1/16 semitones.
KVM, KGL, KUS, MV, MHN = (RAM_BASE + 0x4E0 + i for i in range(5))
MHELD, GOFF, GSTART, GT, VDET = RAM_BASE + 0x4E8, RAM_BASE + 0x4F0, RAM_BASE + 0x4F2, RAM_BASE + 0x4F4, RAM_BASE + 0x4F8
VM_NAMES = ['POLY', 'MONO', 'UNISON']
UNI_K = (-3, -1, 1, 3)
US_TAB = [round(k * sp / 4) for sp in range(16) for k in UNI_K]        # spread -> 4 detunes (1/16 semitones)
DDS_TABS = [
    ('OSC', [('SAMPLE', KMXS, 0, 16, 'dds_ap0', ('n',)), ('SAW', KMXSAW, 0, 16, 'dds_ap1', ('n',)),
             ('SQUARE', KMXPUL, 0, 16, 'dds_ap2', ('n',)), ('WIDTH', KPW, 1, 15, 'dds_ap3', ('t', 'pw_pct', '%')),
             ('TRI', KMXTRI, 0, 16, 'dds_ap4', ('n',)), ('SAW2', KMXUNI, 0, 16, 'dds_ap5', ('n',)),
             ('DETUNE', KDET, 0, 15, None, ('t', 'det_ct', 'C')), ('OCT', KOCT, 0, 4, None, ('oct',))]),
    ('LA', [('TIME', KLAA, 0, 15, None, ('o', 'la_ms', 'MS')), ('FADE', KLAF, 0, 15, None, ('t', 'laf_ms', 'MS')),
            ('SAMPLE', KMXS, 0, 16, 'dds_ap0', ('n',))]),
    ('ENV', [('ATTACK', KATT, 0, 15, None, ('t', 'att_ms', 'MS')), ('DECAY', KDEC, 0, 15, None, ('o', 'dec_ms', 'MS')),
             ('SUSTAIN', KSUS, 0, 16, None, ('n',)), ('RELEASE', KREL, 0, len(REL_MS) - 1, None, ('t', 'rel_ms', 'MS')),
             ('FLT ENV', KFENV, 0, 16, None, ('n',)), ('FLT DEC', KFDEC, 0, 15, None, ('o', 'dec_ms', 'MS'))]),
    ('LFO', [('WAVE', KLFW, 0, 3, None, ('s', 'lfo_wn', 4)), ('RATE', KLFR, 0, 15, None, ('s', 'lfo_rn', 16)),
             ('PITCH', KLFP, 0, 16, None, ('t', 'vib_ct', 'C')), ('FILTER', KLFF, 0, 16, None, ('n',)),
             ('LEVEL', KLFL, 0, 16, None, ('n',)), ('DELAY', KLFD, 0, 15, None, ('o', 'dec_ms', 'MS'))]),
    ('ARP', [('MODE', KARP, 0, len(ARP_MODES) - 1, 'arp_mode', ('s', 'arp_mn', len(ARP_MODES))),
             ('TEMPO', KARR, 0, len(ARP_BPM) - 1, None, ('t', 'arp_bpm', 'BPM')),
             ('GATE', KARG, 0, len(ARP_GATE) - 1, None, ('t', 'arp_gt', '%')), ('OCTAVES', KARO, 1, 3, None, ('n',))]),
    ('VOICE', [('MODE', KVM, 0, 2, 'vm_mode', ('s', 'vm_nm', 3)), ('GLIDE', KGL, 0, 15, None, ('o', 'la_ms', 'MS')),
               ('SPREAD', KUS, 0, 15, None, ('n',))])]
DDS_DESC = ['OSCILLATORS', 'SAMPLE ATTACK', 'ENVELOPES', 'MODULATION', 'ARPEGGIATOR', 'VOICE MODE']
# Classic Mac style pages (user's pick): window, pinstriped title bar, 3-row scrolling list, values right-aligned;
# ENTER = the full-screen submode menu
KDMENU, KDMSEL, KDTOP, KDY = (RAM_BASE + 0x3DC + i for i in range(4))   # menu open, menu cursor, first row shown, row y
# ROUTING (v1.91): Roland's own mixer (API 0x11F2AE(group, index, value), values in the tables 0x422018 + 0x2A * group,
# 0x4220EA, 0x4220F0, 0x422108; NOTES "DSP0 mixer map") and the stock FX LOCATION setting (index 0x426DD1 into the
# 16-entry table at 0x164D38, used while bit 7 of 0x426DD0 is set; 0x1361CE re-applies it like the stock menu does).
RTAB, RCUR, RPRE, KSTEP = (RAM_BASE + 0x420 + i for i in range(4))   # routing tab / row / preset, dial step size
MIXER_LOC_IDX, MIXER_LOC_FLAGS, FX_LOC_APPLY = 0x426DD1, 0x426DD0, 0x1361CE
def mx(g, i): return (0x422018 + 0x2A * g if g < 5 else {5: 0x4220EA, 6: 0x4220F0, 7: 0x422108}[g]) + 2 * i + 1
RT_LOC_NAMES = ['SEND/RETURN', 'INS MASTER', 'INS RECORD', 'INS AUX-OUT', 'MIC/LINE PRE-EQ', 'MIC/LINE POST',
                'TR.A PRE-EQ', 'TR.A POST-EQ', 'TR.B PRE-EQ', 'TR.B POST-EQ', 'TR.C PRE-EQ', 'TR.C POST-EQ',
                'TR.D PRE-EQ', 'TR.D POST-EQ', 'FX PATCH', 'OFF']
RT_LOC_CODES = [1, 12, 13, 14, 10, 11, 2, 3, 4, 5, 6, 7, 8, 9, None, 0]        # mixer code per index (None: the patch's)
RT_PRESETS = [('CUSTOM', None), ('DRY', 15), ('INPUT FX', 5), ('LOOP FX', 0), ('MASTER FX', 1), ('REC FX', 2),
              ('FX PATCH', 14), ('VOCODER', 0)]                              # (name, FX LOCATION index)
# VOCODER (v1.99b, for the MFX lane's VOICE page): FX send/return, the input channel's FX send panned hard L (the voice /
# modulator), the 4 pad tracks' FX sends hard R (the carrier). Mixer index 17 = send-2 level, 18 = send-2 pan (0 L, 127 R).
RT_TRK = ['TRACK A', 'TRACK B', 'TRACK C', 'TRACK D', 'INPUT']
def mxi(label, g, i, disp=('n',)): return (label, mx(g, i), 0, 127, 'mx_%d_%d' % (g, i), disp)
RSLD = 0x43CA71                                                                  # = SLDSEL (below)
ROUTE_TABS = [
    ('QUICK SETUP', [('PRESET', RPRE, 0, len(RT_PRESETS) - 1, 'rt_preset', ('s', 'rt_pren', len(RT_PRESETS))),
                     ('FX AT', MIXER_LOC_IDX, 0, 15, 'rt_loc', ('s', 'rt_locn', 16)),
                     mxi('FX RETURN', 6, 8), mxi('MASTER', 6, 0), ('MIC SLIDER MOVES', RSLD, 0, 1, 'rt_sld', ('s', 'rt_sldn', 2))]),
    ('LEVELS', [mxi(RT_TRK[g], g, 11) for g in range(5)] + [mxi('REC BUS', 6, 2), mxi('ESP RETURN', 5, 0)]),     # group 5: a spare input of Roland's mixer, the Neo board's effects come in there
    ('PAN', [mxi(RT_TRK[g], g, 12, ('pan',)) for g in range(5)]),
    ('FX SENDS', [mxi(RT_TRK[g], g, 17) for g in range(5)] + [mxi('FX SEND MASTER', 6, 6)]),
    ('AUX SENDS', [mxi(RT_TRK[g], g, 14) for g in range(5)] + [mxi('AUX MASTER', 6, 4)])]
MX_ROUTINES = sorted({(int(it[4].split('_')[1]), int(it[4].split('_')[2])) for _, items in ROUTE_TABS for it in items
                      if it[4].startswith('mx_')})
# LAB (v1.91): hidden-hardware pages. ADC values: 14 raw bytes at 0x426CBE (stock 0x1277E8 returns them >> 1; the
# factory BEAM CHECK reads channels 9 / 10 through curve tables, PARA-A/B/C = 6/7/8). Key names: the factory SW CHECK
# table (9-byte entries: 5 chars, 0, LCD x/y, ?) at 0x15F9E8, aligned with the logical codes (words) at 0x16414C.
LTAB, LCURX, LCH = RAM_BASE + 0x424, RAM_BASE + 0x425, RAM_BASE + 0x426
LKEYW, LABT = RAM_BASE + 0x428, RAM_BASE + 0x42C
ADC_TAB, ADC_N, SWNAMES, SWCODES, SW_N = 0x426CBE, 14, 0x15F9E8, 0x16414C, 67
LAB_CH_NAMES = ['FADER A', 'FADER B', 'FADER C', 'FADER D', 'FADER 5?', 'FADER 6?', 'PARA-A', 'PARA-B', 'PARA-C',
                'BEAM L', 'BEAM R', 'FOOT SW', '', '']                    # (CONTROLS.md; 4/5/12/13 to confirm on hw)
CF_LOG, CF_FAULTS = 0x401022, ['NONE', 'HANGS', 'READ ERROR', 'EMPTY', 'PARTITIONS']          # = cf_patch.LOG
CF_PSEL, CF_PNOW, CF_STUB2 = 0x40106A, 0x40106E, 0x1BE800                                    # = cf_patch.PSEL, PNOW, STUB2
CDWANT, CDGO, CDSW = (RAM_BASE + 0x800 + 0x31, RAM_BASE + 0x800 + 0x33, RAM_BASE + 0x800 + 0x34)     # lead lane: GO TO, SWITCH, word 53 + 0-3 = under way
SWGO, SWST, SWPH, SWCNT, SWT, SWQ = (RAM_BASE + 0x800 + o for o in (0x40, 0x41, 0x42, 0x43, 0x44, 0x48))     # v2.20 card swap: the row; state; command under way; count; last look, command sent (long)
SW_OFF, SW_SHUT, SW_OUT, SW_IN, SW_PLAIN, SW_ASK = range(6)          # letting go of the drive, waits for the card to go, for the new one, plain card adapter
SW_MS, SW_LIMIT = 400, 10000
CDOLD, SONGCONF = RAM_BASE + 0x800 + 0x36, 0x43B3F3        # the user's SongSave Confirm setting during a switch (FF = none kept): always ask then
SONG_Q, SONG_Q_SITE = 0x16A468, 0x14855A                       # the save question's layout, and where the eject screen takes it
UPROW = RAM_BASE + 0x8D8                                        # what the row shows; what counts is wu_os.AUTO
CD_SITE, CD_SAVE_EJECT, CD_FLAG = 0x1484D2, 0x148496, 0x42740C          # the eject popup: save (flag 1 = the song too) + eject
CF_READERS = ['ROM', 'CPU', 'ROM AGAIN']                                                     # = cf_patch.BY
LAB_TABS = [('ANALOG INPUTS', 'lab_an'), ('BUTTONS', 'lab_bt'), ('LED SHOW', 'lab_ld'), ('LCD ICONS', 'lab_sg'),
            ('PAD VU METER', 'lab_vu'),
            # v2.11 PARTITIONS: the OS only ever opens the first one. SWITCH = the stock eject screen (its save question and
            # all), but instead of ejecting it opens partition GO TO (cd_eject). OPEN NOW / ON CARD come from the CF mount stub.
            ('PARTITIONS', [('OPEN NOW', CF_PNOW, 0, 0, 'ro', ('n',)), ('ON CARD', CF_PNOW + 1, 0, 0, 'ro', ('n',)),
                            ('GO TO', CDWANT, 1, 4, None, ('n',)), ('SWITCH', CDGO, 0, 1, 'cd_go', ('s', 'cd_ny', 2))]),
            # v2.20 CARD: another card with the power on (ZuluIDE, a real Zip, a plain CF / SD adapter); without a disk: look for one now
            ('CARD', [('SWAP CARD', SWGO, 0, 1, 'sw_go', ('s', 'cd_ny', 2))]),
            # v2.23 UPDATE: AUTO = an update over MIDI / Wi-Fi answers its question itself after 10 s. Only the unit's own buttons can change it
            ('UPDATE', [('OVER WI-FI', UPROW, 0, 1, 'up_row', ('s', 'up_aa', 2))]),
            # v2.00b DISK INFO (CF support research): what the boot ROM detected on the IDE port. Drive struct 0x401000:
            # +0x14 type (0 = ATA disk: a CF card / hard disk, 1 = ATAPI: the Zip), +1 present, +6 heads, +8 sectors,
            # +0x0A capacity in sectors, +0x1E error word. Testers photograph this with a CF adapter fitted.
            ('DISK INFO', [('TYPE', 0x401014, 0, 0, 'ro', ('s', 'lb_dtyp', 2)), ('PRESENT', 0x401001, 0, 0, 'ro', ('n',)),
                           ('SIZE', 0x40100A, 0, 0, 'ro', ('cap',)), ('HEADS', 0x401007, 0, 0, 'ro', ('n',)),
                           ('SECTORS/TRK', 0x401009, 0, 0, 'ro', ('n',)), ('ERROR', 0x40101F, 0, 0, 'ro', ('n',)),
                           ('BUSY', 0x401000, 0, 0, 'ro', ('n',))]),
            # v2.31 CARD WRITES (cf_patch.py WLOG; card builds only): writes Roland's own limit would have lost, the ones that failed even so
            ('CARD WRITES', [('GUARD', CF_LOG + 0xBE, 0, 0, 'ro', ('s', 'lb_onof', 2)), ('WRITES', CF_LOG + 0xC0, 0, 0, 'ro', ('hxw',)), ('SLOW', CF_LOG + 0x50, 0, 0, 'ro', ('n',)), ('LOST', CF_LOG + 0x51, 0, 0, 'ro', ('n',)),
                             ('BROKEN OFF', CF_LOG + 0x52, 0, 0, 'ro', ('n',)), ('LONGEST', CF_LOG + 0x4E, 0, 0, 'ro', ('hxw',))]),
            # v2.34 CARD CHECK (cf_patch.py WGUARD): recorded blocks read back and compared; written again; of those: the card said yes but had something else;
            # given up; the sector and the error where the last write stopped
            ('CARD CHECK', [('CHECKED', CF_LOG + 0xD8, 0, 0, 'ro', ('hxw',)), ('AGAIN', CF_LOG + 0xD2, 0, 0, 'ro', ('n',)), ('DIFFERENT', CF_LOG + 0xD3, 0, 0, 'ro', ('n',)),
                            ('GAVE UP', CF_LOG + 0xD4, 0, 0, 'ro', ('n',)), ('NOT READ', CF_LOG + 0xDA, 0, 0, 'ro', ('n',)), ('TOO LATE', CF_LOG + 0xDB, 0, 0, 'ro', ('n',)), ('STOPPED AT', CF_LOG + 0xD5, 0, 0, 'ro', ('n',)), ('CODE', CF_LOG + 0xD6, 0, 0, 'ro', ('hxw',))]),
            # v2.33 CARD READS (cf_patch.py RGUARD): what the pads and loops read, blocks that did not arrive and were asked for again, given up (silence)
            ('CARD READS', [('READS', CF_LOG + 0xBA, 0, 0, 'ro', ('hxw',)), ('AGAIN', CF_LOG + 0xBC, 0, 0, 'ro', ('n',)), ('LOST', CF_LOG + 0xBD, 0, 0, 'ro', ('n',))]),
            # v2.02 CARD LOG: the last trouble the CF mount stub had (cf_patch.py LOG; CF builds with an ATA card only)
            ('CARD LOG', [('FAULT', CF_LOG, 0, 0, 'ro', ('s', 'lb_cflt', 5)), ('TRIES', CF_LOG + 1, 0, 0, 'ro', ('n',)),
                          ('CODE', CF_LOG + 2, 0, 0, 'ro', ('hxw',)), ('SIZE THEN', CF_LOG + 4, 0, 0, 'ro', ('cap',)),
                          ('BYTES', CF_LOG + 8, 0, 0, 'ro', ('hxw',)), ('LISTED', CF_LOG + 11, 0, 0, 'ro', ('n',)),
                          ('MOUNTED', CF_LOG + 10, 0, 0, 'ro', ('n',)),
                          ('READ BY', CF_LOG + 0x24, 0, 0, 'ro', ('s', 'lb_crby', 3)),
                          ('TABLE', CF_LOG + 0x44, 0, 0, 'ro', ('hxw',)), ('THEN', CF_LOG + 0x46, 0, 0, 'ro', ('hxw',))] +
                         [('TRY %d' % (i + 1), CF_LOG + 0x10 + 2 * i, 0, 0, 'ro', ('hxw',)) for i in range(7)] +
                         [('WOKE BY WAY', CF_LOG + 0x27, 0, 0, 'ro', ('n',))] +
                         [('WAY %d' % (i + 1), CF_LOG + 0x28 + 2 * i, 0, 0, 'ro', ('hxw',)) for i in range(9)] +
                         [('SAME AS ID', CF_LOG + 0x3A, 0, 0, 'ro', ('hxw',))])]
# LCD ICONS: the 7-segment line = 2 rows x 12 words in the boot ROM's LCD RAM (row 0 at 0x40187A, row 1 at 0x401892,
# streamed by the LCD interrupt). 25 digits use 4-bit groups (type 0 bits 13-10, type 1 bits 9-8 + 5-4, type 2 bits
# 3-0; boot ROM tables 0xA226 types / 0xA23F word offsets); the other 184 bits are never written by a digit: hidden
# icons, if the glass has any. The tab lights them one at a time (or all), the line is put back on leaving.
SEG_ROW0, SEG_ROW1 = 0x40187A, 0x401892
_SEG_TYPES = [0, 1, 1, 2, 0, 1, 1, 2, 0, 1, 1, 2, 0, 1, 2, 0, 1, 2, 2, 0, 1, 2, 0, 1, 2]
_SEG_OFFS = [0, 0, 2, 2, 4, 4, 6, 6, 8, 8, 10, 10, 12, 12, 12, 14, 14, 14, 16, 18, 18, 18, 20, 20, 20]
_used = {}
for _t, _o in zip(_SEG_TYPES, _SEG_OFFS): _used[_o] = _used.get(_o, 0) | {0: 0x3C00, 1: 0x0330, 2: 0x000F}[_t]
SEG_FREE = [(row, w, ~_used.get(2 * w, 0) & 0xFFFF) for row in (0, 1) for w in range(12)]          # per word
SEG_FREEBITS = [(row, w, b) for row, w, f in SEG_FREE for b in range(15, -1, -1) if f >> b & 1]     # 184 bits
SGI, SGMODE, SGLIT, SGTMP, SGSNAP = RAM_BASE + 0x456, RAM_BASE + 0x457, RAM_BASE + 0x458, RAM_BASE + 0x459, RAM_BASE + 0x460
# LEDs: Roland's API 0x132866(code) on / 0x132880(code) off; state bits at 0x427390 + 2 * (code >> 4), mask from the
# word table 0x16464E[code & 15]. The factory LED CHECK's list (0x15F91E) without its zero entries = every LED.
LED_ON, LED_OFF, LED_ROWS, LED_MASKS = 0x132866, 0x132880, 0x427390, 0x16464E
LED_CODES = [0xF4, 0x40, 0x41, 0x42, 0x43, 0x60, 0x62, 0x64, 0x66, 0x61, 0x63, 0x65, 0x67, 0xA0, 0xA1, 0x50, 0x51, 0x52,
             0x53, 0x54, 0xF2, 0xF3, 0x80, 0x81, 0x82, 0xF0, 0x91, 0x92, 0xC9, 0xB0, 0xB1, 0xF1, 0x31, 0x30, 0xD0, 0xD1,
             0xD2, 0xC0, 0xC4, 0xC5, 0xC2, 0xC3, 0xC6, 0xC7, 0xC8, 0xC1, 0x1C, 0x1D, 0x1E, 0x1F, 0x20, 0x18, 0x19, 0x1A,
             0x1B, 0x21, 0x14, 0x15, 0x16, 0x17, 0x22, 0x10, 0x11, 0x12, 0x13]
LEDIX, LEDON, LEDWAS, LEDAUTO, LEDT = RAM_BASE + 0x448, RAM_BASE + 0x449, RAM_BASE + 0x44A, RAM_BASE + 0x44B, RAM_BASE + 0x44C
KPLED, KPSAVE, KPNEW = RAM_BASE + 0x450, RAM_BASE + 0x452, RAM_BASE + 0x454   # pad LEDs: shown, the stock's, wanted
BLSTEP, BLT = RAM_BASE + 0x45D, RAM_BASE + 0x494                             # boot light sweep: step, last frame
VULIT, VUT = RAM_BASE + 0x45B, RAM_BASE + 0x490                                # LAB PAD VU: pads taken, last frame
# MFX (v1.91, interface + hooks; the sound blocks come later): our DSP1 program (mfxdsp.py) serves DSP0's three FX
# insert slots (mixer group 7 index 0/1/2). Slot 1 goes through the stock FX LOCATION (so the EFFECTS button and the
# OS's own re-apply on pad playback agree with it), slots 2/3 are written straight (the OS never touches them).
MON, MLOADED, MTAB, MFCUR = (RAM_BASE + 0x430 + i for i in range(4))   # v1.98: MFCUR (was MCUR = the MPC cursor too)
MSLOT, MLVL, MCTRL, MCLAST = RAM_BASE + 0x434, RAM_BASE + 0x437, RAM_BASE + 0x43A, RAM_BASE + 0x440   # 3, 3, 6, 6 bytes
MSAVEIDX, MSAVEFLG = RAM_BASE + 0x446, RAM_BASE + 0x447   # the stock FX LOCATION before MFX went on
MPADS, MBYP, MPLIT = RAM_BASE + 0x500, RAM_BASE + 0x501, RAM_BASE + 0x502   # pads 1-3 = slot switches; bypassed bits
# MFX effects (v1.97, mfxdsp.py): per slot a TYPE (OFF / FILTER / DRIVE / DELAY / MOD, v1.98 + CHORUS / FLANGER /
# PHASER) and three params. mfx_vals turns them into the value vector MVAL (mfxdsp.values does the same in Python),
# mfx_write sends the program words that changed (MSHAD = what each slot's words hold). MREGM = mfxdsp.regmask: bit k =
# slot k is DELAY, bit 3 + k = CHORUS / FLANGER (delay RAM split by it). v1.98: MVAL / MSHAD in the MFX lane block.
MTYPE, MREGM, MP, MAPS = RAM_BASE + 0x510, RAM_BASE + 0x513, RAM_BASE + 0x514, RAM_BASE + 0x51D   # 3, 1, 9, 1 bytes
MEFT, MEFL, MVAL = RAM_BASE + 0x51E, RAM_BASE + 0x51F, RAM_BASE + 0xD60     # effective type / level, values (48)
MPP, MDRY, MWET, MDLY, MRB, MRE = (RAM_BASE + 0x5F0, RAM_BASE + 0x5F3, RAM_BASE + 0x5F4, RAM_BASE + 0x5F6,
                                   RAM_BASE + 0x5F8, RAM_BASE + 0x5FA)   # p1-p3, dry, wet, delay (w), region (w, w)
MSHAD = RAM_BASE + 0xC00                                                    # 3 x len(ENTRIES) x (coef, shift)
MF_NENT = len(mfxdsp.ENTRIES)
# v1.99: MOD modes CHORUS / FLANGER / PHASER with extra rows P4-P6 (a row per real param, the Rosetta way): MPX = 3
# per slot, ML4 = their label set (mode - 2, mfxdsp.PX_NAMES), MLM = the MODE apply saw last (a MODE change on the tab
# loads that mode's RATE / DEPTH / P4-P6), MPPX = P4-P6 of the slot being applied
MPX, ML4, MLM, MPPX = RAM_BASE + 0xDA0, RAM_BASE + 0xDA9, RAM_BASE + 0xDAC, RAM_BASE + 0xDAF   # 9, 3, 3, 3 bytes
MCHN, MRC = RAM_BASE + 0xDB4, RAM_BASE + 0xDB7           # v2.01 mfxdsp.chain(): 3 results, insert codes of slots 2 / 3
assert MSHAD + 6 * MF_NENT <= MVAL and MVAL + len(mfxdsp.VIDS) <= MPX and MPPX + 3 <= RAM_BASE + 0x1000, 'MFX lane RAM'
# LAB BUTTONS (v1.95): the OS key groups eat most keys before the screen sees them; while BUTTONS is shown every
# group is masked (0x427906 = FFFF), so each key comes to our screen as event 9. BTMASK = the mask before, BTON = set.
KEYMASK = 0x427906
BTMASK, BTON = RAM_BASE + 0x504, RAM_BASE + 0x506
# ---- parallel lanes (2026-10-15, PARALLEL.md): RAM 0x000-0x7FF is taken; each lane allocates only inside its block,
# and puts its power-on values / strings in its own list (one line each, so merges don't collide).
LANE_RAM = dict(lead=(RAM_BASE + 0x800, RAM_BASE + 0xC00), mfx=(RAM_BASE + 0xC00, RAM_BASE + 0x1000),
                loop=(RAM_BASE + 0x1000, RAM_BASE + 0x1800))                 # 0x1800-0x1FEF spare, 0x1FF0-0x1FFF = Neo's patch, FB at 0x2000
INIT_LEAD = []                                  # (address, byte) set at power-on, lead lane (KEYS / synth)
INIT_MFX = [(MPX + i, mfxdsp.PX_DEFAULT[i % 3]) for i in range(9)]   # MFX lane (v1.99: P4-P6 per slot)
# ---- VOICE (v2.0, MFX lane): vocdsp.py = Narrator voice chain + vocoder in DSP1, ENGINE row = OFF / MFX / VOICE ----
import vocdsp
VOX_PROG, VOX_PARAMS = vocdsp.build()
VOX_BASE = MFX_BASE + 0x900                     # 0x1B9200: the VOICE program table (ledger: free flash, lead asked)
VHB_SLOTS = ['lv', 'kr', 'ka'] + [p_ + t_ for p_ in 'mc' for t_ in ('f', 'fl', 'g', 'gl', 'a', 'al', 'n', 'nl', 'b', 'bl')]
VCHAIN = sorted((n_ for n_ in VOX_PARAMS if not (n_[:3] == 'v_h' and n_[3].isdigit())), key=lambda n_: VOX_PARAMS[n_][1])
VHB0 = len(VCHAIN)                              # VVAL: the chain's values, then a 23-slot block per half-band
VVI = {n_: i for i, n_ in enumerate(VCHAIN)}    #  (fixed layout for the band routine; absent slots are scratch)
VVI.update({'v_h%d_%s' % (h_, t_): VHB0 + len(VHB_SLOTS) * h_ + j for h_ in range(vocdsp.NHB)
            for j, t_ in enumerate(VHB_SLOTS)})
VOX_NAMES = sorted(VOX_PARAMS, key=lambda n_: VOX_PARAMS[n_][1])      # the words written (word order)
VVSIZE = VHB0 + len(VHB_SLOTS) * vocdsp.NHB
VVAL = RAM_BASE + 0xC00                         # a coefficient per VOICE word (= MFX's MSHAD: never both loaded,
VUI = RAM_BASE + 0xDC0                          #  mfx_load rewrites it); VUI = the UI bytes (vocdsp.UI_KEYS order)
VLOADED, MPREV, VN, VKR, VKAR = (RAM_BASE + 0xDFA + i for i in range(5))
VQ = RAM_BASE + 0xE00                           # (word) band q
assert VVAL + VVSIZE <= MPX and MPPX + 3 <= MCHN and MRC + 2 <= VUI and VUI + len(vocdsp.UI_KEYS) <= VLOADED   # (also over MVAL:
import fxfile                                    # v2.49 effect files: after VOICE in ENGINE, only if the disk has any
FXF = {n_: RAM_BASE + 0xE10 + o_ for n_, o_ in dict(on=0, count=1, ready=2, lim=3, lev=4, clus=8, left=10, t=12, size=16, name=20).items()}      # name = 13 bytes, to 0xE30
FLOADED = FXF['on']
VB_, VF_ = RAM_BASE + 0xE02, RAM_BASE + 0xE03   # MFX scratch, rebuilt by every mfx_apply); band routine args
INIT_MFX += [(VUI + i, r_[3]) for i, r_ in enumerate(vocdsp.UI_ROWS)] + [(VLOADED, 0), (MPREV, 0), (FLOADED, 0), (FXF['count'], 0), (FXF['ready'], 0), (FXF['name'], 0)]
def VX(k): return VUI + vocdsp.UI_KEYS.index(k)
INIT_LOOP = []                                  # Looper v2 lane
STRS_LEAD = []                                  # (label, text): lead lane
STRS_MFX = []                                   # MFX lane
STRS_LOOP = [('s_lv_dbg1', 'TRACE  ENTER=SETUP'), ('s_lv_dbg2', 'MS SINCE PRESS  ENTER=SETUP')]   # Looper v2 lane
LV_TRT = LANE_RAM['loop'][0]                    # 16 words: ms since the last looper press, per trace entry
LV_T0 = LANE_RAM['loop'][0] + 0x20              # long: tick of the last looper press
LV_IDLE1 = LANE_RAM['loop'][0] + 0x24           # byte: 1 = the looper take's first record idle not traced yet
LMUTE = LANE_RAM['loop'][0] + 0x25              # v2.12: bit n = loop n + 1 is muted
INIT_LOOP.append((LMUTE, 0))
# v2.12 loop levels: Roland's voice service has a multiplier per voice (0x43B6C4 + slot, 0x80 = full; its click-free stop
# uses it). Fader n / mute n of the looper drive that, so a muted loop keeps running and stays in time. A fader counts
# only after it moved (LFLIVE bit), or a new loop could come up silent.
LFREF, LFLIVE = LANE_RAM['loop'][0] + 0x26, LANE_RAM['loop'][0] + 0x2A          # 4 bytes: fader when the loop was made; bits
INIT_LOOP.append((LFLIVE, 0))
# v2.26 overdub decay: every overdub turns the loops under it down by LDEC x 10 %. Each loop remembers the setting it was made
# with (LDSTP), the levels are worked out from those (lp_gains), so undo brings the older loops back up.
LDEC, LDSTP, LGAIN = (LANE_RAM['loop'][0] + o for o in (0x30, 0x31, 0x35))      # 0-9; 4 bytes each: 0-9 / 0-0x80
LDEC_MAX = 9
# v2.27: what a loop's pad held when the loop was made: wave, recorded end (pad entry +20), bank. Another bank or song in between = not ours:
# lp_undo / lp_clear used to empty whatever sample was on that pad by then. LRED = undone loops kept for redo (they follow the live ones).
LWAVE, LEND, LBNK, LRED = (LANE_RAM['loop'][0] + o for o in (0x3A, 0x44, 0x54, 0x58))      # 4 words, 4 longs, 4 bytes, byte
INIT_LOOP.append((LRED, 0))
# v2.28 join: a new loop used to stay silent until its own start came round again. Roland's engine can start a pad in the middle and loop
# from another point (loop mode L-E), so a loop now starts a little ahead of where the clock is, then runs from its real start. The pad
# itself never changes: only its cue (the first two 32 KB blocks Roland keeps in RAM per pad, 0x4C0000 + pad * 64 KB) and the 16 bytes
# the voice copies at note-on. The real cue goes back as soon as the voice has left those two blocks (LHEAD).
_lj = LANE_RAM['loop'][0]
LJPH, LCLOSE, LJENT, LJCUE = _lj + 0x5C, _lj + 0x60, _lj + 0x64, _lj + 0x74      # long: the phase it starts at; long: time of the closing tap;
LJLAY, LJTRY, LHEAD, LCLOSED, LJOFF = (_lj + 0x78 + i for i in range(5))         # 16 bytes: the voice's entry; long: its two blocks. Bytes: loop
INIT_LOOP += [(v, 0) for v in (LJLAY, LJTRY, LHEAD, LCLOSED, LJOFF)]             # + 1 that joins, tries, bits: cue is not the real one, tap time ok, 1 = off
JOIN_MIN_MS, JOIN_TAIL_MS, JOIN_LEADS = 2000, 500, (300, 700, 1500)              # shorter loops wait for their start as before
JOIN_LOST = 4300                              # units: more than this to go = the moment went by
# v2.36: on a real unit muted loops came back with MUTE still on the screen. The mute was sent only when it changed; now also every LMUTE_MS.
LMSENT, LMAGAIN, LMSLIP = _lj + 0x80, _lj + 0x84, _lj + 0x85                     # long: when; bit 0 = send again in this pass; count: muted, but the
LMUTE_MS = 200                                                                   # level Roland has for that voice was not 0
INIT_LOOP += [(LMAGAIN, 0), (LMSLIP, 0)]
# v2.38 MIX: with 4 loops the next tap records one round of the loops that are heard + the input, and that take becomes loop 1. Roland's recorder has a
# stream of its own in the audio interrupt (mask 0xFFF0D9: only "not 0" counts), but Roland always gives it one of the 4 voices. Here it runs as channel 4:
# no voice is taken, the ring of 4 x 32 KB is the pair of pages that channels 1 and 2 never use for pads. The mixer has separate switches for the MIX and
# the REC bus per strip, so for this take the loops and the input are on both. The four old loops are kept (SNAP) until the next mix: undo brings them back.
_mx = _lj + 0x86
LMIXT, LHAND, LJQ, LSNAP, LMIXN, LMIXQ = (_mx + i for i in range(6))             # bits: 0 = this take is a mix, 1 = its recorder runs; 1 = the pads of the
# other set stop when a loop of this one starts; bits: loops to join, one after the other; SNAP: 0 empty, 1 = the loops before the mix, 2 = the undone mix;
# loops right after the mix; 1 = a tap waits until every loop runs
LROT, LBASE, LLVL = _lj + 0x8C, _lj + 0x90, _lj + 0x94                           # long: phase where the take of loop 1 starts (its pad starts at phase 0);
SNAP = _lj + 0x98                                                                # 4 bytes: level a muted loop was mixed down with; level without the mute
MIX_SET = [(LAYPAD, 4), (LAYPH, 16), (LFREF, 5), (LDSTP, 4), (LWAVE, 8), (LEND, 16), (LBNK, 4), (LRED, 1), (NLAYER, 1), (LMUTE, 1), (LROT, 4), (LBASE, 4)]
SNAPOF = {v: SNAP + sum(n for _, n in MIX_SET[:i]) for i, (v, _) in enumerate(MIX_SET)}
assert SNAP + sum(n for _, n in MIX_SET) <= _lj + 0x100 and LFLIVE == LFREF + 4
LMIXX = SNAP + 68                                                                # long, units: a mix records this much longer. Roland's voice plays the wrong block after the
MIXX_KEEP = 32                                                                   # end of an L-E pad that starts and ends in the same 32 KB block, so the start of the
assert LMIXX == SNAP + sum(n for _, n in MIX_SET) and LMIXX + 4 <= _lj + 0x100   # round has to be more than a block before the pad's end (loops shorter than that: plain S-E)
INIT_LOOP += [(v, 0) for v in (LMIXT, LHAND, LJQ, LSNAP, LMIXN, LMIXQ)] + [(LROT + i, 0) for i in range(4)] + [(LBASE + i, 0x80) for i in range(4)]
# v2.39 a tester's idea: with TOP on (UP on the LOOP page) a tap for loops 2-4 or a mix waits for the start of loop 1. The take starts TOP_LEAD_MS early and
# is cut to the top afterwards (LMIXX, as in a mix), so nothing at the top gets lost and every pad starts there.
LTOP, LTOPW = _lj + 0xE0, _lj + 0xE1                                             # 1 = on; 1 = a tap waits, 2 = this take was started for the top
TOP_LEAD_MS, TOP_MAX_MS = 150, 400                                               # later than TOP_MAX_MS before the top = it came too late: an ordinary take
INIT_LOOP += [(LTOP, 0), (LTOPW, 0)]
# v2.40 LOOP SETUP (ENTER on the LOOP page) and loop 1 by BPM and bars (lvk's idea): the take ends by itself DUB_MARGIN_MS after the last bar and is cut to
# LTGT units, and the loop's clock counts from the end of the last bar. A tap during the take = the nearest bar line becomes the end.
LSYNC, LBPM, LBARS, LSCUR, LSTAB, LBARN = (_lj + 0xE2 + i for i in range(6))     # 1 = by bars; 40-240; 1-8 (4/4: 48 s at most); page: row, tab; bars of this take
LTGT, LTGMS = _lj + 0xE8, _lj + 0xEC                                             # long: length of this loop 1 in units, 0 = by taps; long: the same in ms
BPM_LO, BPM_HI, BARS_MAX = 40, 240, 8
INIT_LOOP += [(LSYNC, 0), (LBPM, 120), (LBARS, 4), (LSCUR, 0), (LSTAB, 0), (LBARN, 0)] + [(LTGT + i, 0) for i in range(8)]
# v2.42 the blend (found by a tester: every loop clicked where its end jumps to its start). A take starts BL_X units before the loop does (or, for the same thing,
# runs that much longer), and the last BL_X units of the loop go over into what was recorded right before its start: the sound runs on through the jump.
# Roland's R-DAC routines in the boot ROM unpack and pack the frames; another boot ROM (BL_SIG) = no blend.
BL_X, BL_SIG = 32, ((0x309C, 0x11926F0A), (0x30A4, 0x6F05000C), (0x55B2, 0x1AD5690B), (0x55B8, 0x680D6F03))      # 512 samples = 11.6 ms at 44.1 kHz
RDAC_PACK, RDAC_UNPACK, IS_MONO, DISK_IDLE, BLK_READ, BLK_WRITE = 0x309C, 0x55B2, 0x14D632, 0x106142, 0x104756, 0x104856
_bl = 0x43CA00                                                                   # lead lane, free up to 0x43CBFF
BLW, BLK, BLN, BLDIRTY, BLU, BLPG, BLBK, BLST, BLPOS, BLFR = _bl, _bl + 2, _bl + 4, _bl + 6, _bl + 8, _bl + 0x10, _bl + 0x18, _bl + 0x1C, _bl + 0x28, _bl + 0x2C
LXT, LXMS, BLDONE, BLNOT = _bl + 0x34, _bl + 0x36, _bl + 0x38, _bl + 0x39        # 1 = the closing tap came, a little more is recorded; word: how much (ms); counters
BLENC, BLDEC = _bl + 0x80, _bl + 0x100                                           # 16 samples L R L R; 16 x (end L, before L, end R, before R) + 8 bytes between
INIT_LOOP += [(LXT, 0), (LXMS, 0), (LXMS + 1, 0), (BLDONE, 0), (BLNOT, 0)]
# v2.48 count-in and click for loop 1: Roland's metronome. Two ringing filters in the fixed part of the DSP1 program, one write makes one click; it joins the sound after
# the master level, on the way to MASTER OUT and PHONES only (never the REC bus). Its level: Roland's System > Metro.Level, CLK_LEVEL brings it to the DSP.
# The take starts TOP_LEAD_MS before the "1" and its first LLEAD units are cut off; REC_T0 is the time of the "1".
CLK_HI, CLK_LO, CLK_LEVEL, CLK_VOL = 0x120404, 0x120430, 0x142D38, 0x43B3DE
CNTST, LCLICK, CNT0, LLEAD, CNK, CNT1 = _bl + 0x3B, _bl + 0x3C, _bl + 0x40, _bl + 0x44, _bl + 0x48, _bl + 0x4C      # 1 = counting, 2 = its take is about to start; 0 off, 1 count-in, 2 + while loop 1 records;
CNT_BEATS, CNT_SPIN, CNT_LATE, CNT_QUIET = 4, 12, 300, 60                                      # long: time of the first click; long: units before the "1"; word: next beat; long: time of the "1"
INIT_LOOP += [(CNTST, 0), (LCLICK, 0), (CNK, 0), (CNK + 1, 0)] + [(LLEAD + i, 0) for i in range(4)]
# v2.48 the 5th slider moves MIC/LINE or the PADS (song byte 0x426D98 bit 2, Roland's SHIFT + SCRUB): it says so, and ROUTING has a row for it
SLD_SONG, SLD_SWAP = 0x426D98, 0x1364D2
LEDALL, LEDSV, SLDV, SLDSEL, SLDT = _bl + 0x3D, _bl + 0x50, _bl + 0x70, _bl + 0x71, _bl + 0x74      # LED SHOW: 1 = all on, 16 words: as they were; slider: last value (FF = none yet), 1 = PADS, when it moved
MSG_SLD, SLD_STEP, SLD_MS = 15, 3, 1500
assert SLDSEL == RSLD
assert (CNTST, CNK) == (0x43CA3B, 0x43CA48)                                      # the Neo screen reads these two: keep them here
INIT_LOOP += [(LEDALL, 0), (SLDV, 0xFF), (SLDSEL, 0)]
V_SERVICE, HAND_MS = 0x14F16C, 12                                                # Roland's voice task (runs the fades); one old loop goes this much earlier
MIX_HOOKS = [(0x14E6A6, '6df60d06', 'mx_busy'), (0x14EF92, '01006df3', 'mx_mon'), (0x14F0C6, '01006df6', 'mx_rec'), (0x14F12A, '01006df6', 'mx_stop')]
# v2.44 (found by a tester: the other loops stutter when a recording ends). Storing a take = the pad, the free blocks counted anew, the whole FAT packed and written: 2 to 3 million
# instructions without one look at the voices, and Roland does it once, we once more. Now the voices' disk work runs in between: before every command of Roland's file
# code, and all SV_N rounds of its long loops. Only while lp_store / Roland's own store of a looper take runs (SVON = SV_YES), voices sound and nothing is recorded.
SVON, SV_YES, SV_N, SV_MAX = _bl + 0x3A, 0x5A, 0x400, 8
INIT_LOOP += [(SVON, 0)]
SV_HOOKS = [(0x10A0C8, '6f600004', 'sv_free', 0x5E), (0x109D52, '0b5c792c8000', 'sv_pack', 0x5E), (0x10A022, '0b5679267fff', 'sv_count', 0x5E), (0x10A334, '6f40000c', 'sv_swap', 0x5E),
            (0x10620E, '01106df4', 'sv_read', 0x5A), (0x1062E2, '01106df4', 'sv_write', 0x5A),
            (0x13CEF0, '79000001', 'sv_once', 0x5E)]                # jsr (flags as the old code left them) / jmp. The last one: Roland's own store leaves the FAT to ours, which follows at once
REC_ON, REC_NEW, CH_NEW, CH_CTL, CH_MONO, REC_SH = 0xFFF0D9, 0xFFF0DB, 0xFFF0DE, 0xFFF0DC, 0xFFF0DD, 0xFFEFF4
COEF_MAKE, COEF_PUT, MIXW_IN, RECW = 0x108FE8, 0x108A5C, 0x080C, (0x0884, 0x088C, 0x0894, 0x089C)      # the input's MIX switch, the strips' REC switches
PAD_CUE, CUE_DIRTY, CUE_TAB, CUE_LOADED, CUE_MASK = 0x122000, 0x422130, 0x422176, 0x403340, 0x16A19A
PAD_TAB, PAD_STATE, CH_PLAY, CH_STATE = 0x4225B4, 0x4275AE, 0xFFF0D8, 0xFFEF34
INIT_LOOP += [(LDEC, 0)] + [(LGAIN + i, 0x80) for i in range(4)]
V_OWNER, V_OF_PAD, V_STRIP, V_MULT, V_CB = 0x43B631, 0x43B635, 0x43B649, 0x43B6C4, 0x43B6DC
V_CB_NONE, V_CALC, STRIP_PUSH = 0x14F432, 0x14F56E, 0x135882
V_EFF, MIX_LEVEL, MIX_STEP = 0x43B629, 0x42202E, 0x2A              # level x multiplier; the level word of mixer group 0 (= voice 0), next group
FX_LOAD_PATCH, FX_PATCH_BUF, FX_FIL_BUF, FX_WHICH = 0x1081D6, 0x42225E, 0x42235E, 0x426FEC   # stock: load the patch at er0 (algorithm word first); the effect patch, FILTER & ISOLATOR (up to v2.46 taken for the effect patch), word: 0 = the first is on, 1 = the second


def fx_stock(a, out):
    """loads what Roland has on now, the effect patch or FILTER & ISOLATOR; to `out` without a load if its algorithm number can't be right"""
    a.mov_l_imm(FX_PATCH_BUF, 0); a.mov_w_from_abs(FX_WHICH, 1); a.beq(out + '_f'); a.mov_l_imm(FX_FIL_BUF, 0)
    a.label(out + '_f'); a.mov_w_disp(0, 0, 1); a.cmp_w_imm(20, 1); a.bcc(out); a.jsr(FX_LOAD_PATCH)


MF_CODE_NAMES = ['OFF', 'SEND/RETURN', 'TR.A PRE-EQ', 'TR.A POST-EQ', 'TR.B PRE-EQ', 'TR.B POST-EQ', 'TR.C PRE-EQ',
                 'TR.C POST-EQ', 'TR.D PRE-EQ', 'TR.D POST-EQ', 'MIC/LINE PRE-EQ', 'MIC/LINE POST', 'MASTER', 'RECORD',
                 'AUX-OUT']                                          # by mixer code 0..14
MF_C2I = [15, 0, 6, 7, 8, 9, 10, 11, 12, 13, 4, 5, 1, 2, 3]       # mixer code -> stock FX LOCATION index
MF_SRC = [('KNOB A', 6), ('KNOB B', 7), ('KNOB C', 8), ('BEAM L', 9), ('BEAM R', 10), ('FOOT SW', 11)]   # (name, ADC)
MF_TGTS = ['OFF', 'SLOT 1 LEVEL', 'SLOT 2 LEVEL', 'SLOT 3 LEVEL'] + ['SLOT %d P%d' % (k + 1, j + 1)
                                                                  for k in range(3) for j in range(3)] + \
          ['SLOT %d P%d' % (k + 1, n + 4) for k in range(3) for n in range(3)]   # v1.99: 13-21 = MPX[3 k + n]
MF_PNAMES = [('-', '-', '-'), ('MODE', 'CUTOFF', 'RESONANCE'), ('GAIN', 'TONE', 'CRUSH'), ('TIME', 'FEEDBACK', 'MIX'),
             ('MODE', 'RATE', 'DEPTH')]                              # per TYPE (mfxdsp.TYPES order)
MF_PDISP = [(('n',), ('n',), ('n',)), (('s', 'mf_fm', 3), ('t', 'mf_hz', 'HZ'), ('n',)),
            (('t', 'mf_db', 'DB'), ('n',), ('s', 'mf_cr', 7)), (('t', 'mf_ms', 'MS'), ('n',), ('n',)),
            (('s', 'mf_mm', len(mfxdsp.MOD_MODES)), ('n',), ('n',))]
MF_NT = mfxdsp.NTYPES
assert len(MF_PNAMES) == len(MF_PDISP) == MF_NT
def mf_slot_tab(k):
    return ('SLOT %d' % (k + 1), [('TYPE', MTYPE + k, 0, MF_NT - 1, 'mfx_type%d' % k, ('s', 'mf_ty', MF_NT))] +
            [(('dyn', MTYPE + k, [MF_PNAMES[t][j] for t in range(MF_NT)]), MP + 3 * k + j, 0, 127, 'mfx_par%d' % k,
              ('dyn', MTYPE + k, [MF_PDISP[t][j] for t in range(MF_NT)])) for j in range(3)] +
            [(('dyn', ML4 + k, mfxdsp.PX_NAMES[n]), MPX + 3 * k + n, 0, 127, 'mfx_par%d' % k, ('n',))
             for n in range(mfxdsp.NPX)])                       # v1.99: P4-P6, labels by MOD mode
MFX_TABS = [
    ('FX CHAIN', [('ENGINE', MON, 0, 2 + fxfile.MAXF, 'mfx_onoff', ('s', 'mf_eng', 3 + fxfile.MAXF))] +
                 [x for k in range(3) for x in (('SLOT %d AT' % (k + 1), MSLOT + k, 0, 14, 'mfx_route', ('s', 'mf_codes', 15)),
                                                ('SLOT %d LEVEL' % (k + 1), MLVL + k, 0, 127, 'mfx_levels', ('n',)))]),
    mf_slot_tab(0), mf_slot_tab(1), mf_slot_tab(2),
    ('CONTROLS', [(nm, MCTRL + i, 0, len(MF_TGTS) - 1, 'mfx_ctrl_reset', ('s', 'mf_tgts', len(MF_TGTS)))
                  for i, (nm, ch) in enumerate(MF_SRC)] + [('PADS 1-3', MPADS, 0, 1, None, ('s', 'mf_padm', 2))])]
def vrow(lbl, key, disp=('n',), hook='mx2_apply'):              # v2.0: a VOICE row (vocdsp.UI_ROWS range)
    lo_, hi_ = [(r_[1], r_[2]) for r_ in vocdsp.UI_ROWS if r_[0] == key][0]
    return (lbl, VX(key), lo_, hi_, hook, disp)
MF_OO = ('s', 'mf_offon', 2)
MFX_TABS += [
    ('NARRATOR', [vrow('NS', 'ns_sw', MF_OO), vrow('NS THRESH', 'ns_thr'), vrow('NS RELEASE', 'ns_rel'),
                  vrow('LIMITER', 'lm_sw', MF_OO), vrow('LMT LEVEL', 'lm_level', ('sgn', 60, 'DB')),
                  vrow('LMT THRESH', 'lm_thr', ('sgn', 60, 'DB')), vrow('LMT RELEASE', 'lm_rel'),
                  vrow('DE-ESS SENS', 'ds_sens'), vrow('DE-ESS FREQ', 'ds_freq', ('t', 'mx2_hz100', 'HZ')),
                  vrow('ENHANCER', 'en_sw', MF_OO), vrow('ENH SENS', 'en_sens'), vrow('ENH MIX', 'en_mix'),
                  vrow('EQ', 'eq_sw', MF_OO), vrow('LOW GAIN', 'eq_lg', ('sgn', 12, 'DB')),
                  vrow('LOW FREQ', 'eq_lf', ('t', 'mx2_hz10', 'HZ')), vrow('MID GAIN', 'eq_mg', ('sgn', 12, 'DB')),
                  vrow('MID FREQ', 'eq_mf', ('t', 'mx2_mfhz', 'HZ')), vrow('MID Q', 'eq_mq'),
                  vrow('HIGH GAIN', 'eq_hg', ('sgn', 12, 'DB')), vrow('HIGH FREQ', 'eq_hf', ('t', 'mx2_hz100', 'HZ')),
                  vrow('EQ OUT', 'eq_out', ('sgn', 12, 'DB'))]),
    ('VOCODER', [vrow('PRESET', 'preset', ('s', 'mx2_pre', len(vocdsp.PRESET_NAMES)), 'mx2_preset'),
                 vrow('FILTER', 'filt', ('s', 'mx2_flt', 2)), vrow('BANDS', 'bands'),
                 vrow('FORMANT', 'formant', ('sgn', 24, '')), vrow('RESO', 'reso'), vrow('ATTACK', 'attack'),
                 vrow('RELEASE', 'release'), vrow('HOLD', 'hold', MF_OO), vrow('MIC SENS', 'mic_sens'),
                 vrow('SYNTH IN', 'synth_in'), vrow('MICMIX LEV', 'mm_lev'), vrow('MICMIX PAN', 'mm_pan', ('pan',)),
                 vrow('MICMIX HPF', 'mm_hpf'), vrow('OUT MODE', 'out_mode', ('s', 'mx2_out', 2)), vrow('LEVEL', 'level')]),
    ('BANDS', [vrow('BAND %d' % (i + 1), 'vchar%d' % i) for i in range(vocdsp.NHB)])]
KLOOP, LP_FIRST, LP_LL, LP_XF, LTMP = RAM_BASE + 0x320, RAM_BASE + 0x322, RAM_BASE + 0x324, RAM_BASE + 0x326, RAM_BASE + 0x39C
# S-EDIT (v1.91 on the Mac engine): rows in the old order (RELEASE, THRU, REVERSE, LOOP: ENTER still toggles), then
# the knob-driven values read-only. One tab, so no submode menu.
# v1.98 synth only: with SAMPLE 0 the KEYS page plays at once, no source pad. Raising SAMPLE then = pick a pad first.
KNOSMP = LANE_RAM['lead'][0]                                            # 1 = playing without a source sample
INIT_LEAD += [(KNOSMP, 0)]
# v1.98 MIDI remote keys (hardware-in-the-loop tests from the PC): a note on MIDI channel 16 = that key code (0x00-0x7F),
# channel 15 = code 0x80 + note; velocity 64+ = with SHIFT, note-off / velocity 0 = the release. They go into a ring that
# the OS's own key dispatcher reads before the key scanner (its jsr 0x1311C6 -> rk_getkey), so they act like real keys.
RKR, RKW = LANE_RAM['lead'][0] + 1, LANE_RAM['lead'][0] + 2                # ring read / write index (0-7)
RKQ = LANE_RAM['lead'][0] + 0x10                                         # 8 raw key words
# v2.37: Roland keeps 32 KB pages of the disk in RAM, each with the number of its block (0x403320, 56 words); a block with the right number is not read
# again. A pad's first two blocks stay there (0x4C0000 + 64 KB * pad). The recorder never told those pages that it writes a block anew. After a clear the
# free list starts from the lowest block (PAD_REFRESH -> 0x109F7E), so the new take got the old take's blocks and the pad kept the old sound for block 2.
PAGE_TAGS, PAGE_TAG_N, BLKWR_SITE = 0x403320, 56, 0x1048AA     # BLKWR_SITE: in the block writer 0x104856, r6 = the block
PADBUS_SITE, SAMPLING = 0x14E7E0, 0x4277D0                                  # stock 0x14E706: pads go to the REC bus while sampling (bit 3 of 0x4277D0)
GETKEY, GETKEY_CALL = 0x1311C6, 0x13F2FC                                  # stock: next key (0 = none); its call site
INIT_LEAD += [(RKR, 0), (RKW, 0)]
# v1.99 MIDI talk-back (hardware-in-the-loop): CCs on channel 16 set registers, CC 30 runs a command in the main loop,
# the reply goes out of MIDI OUT as SysEx F0 7D 08 <cmd> ... F7 (data bytes as two nibbles each):
#   CC 20-23 = address bits 27-21 / 20-14 / 13-7 / 6-0, CC 24-25 = length bits 13-7 / 6-0, CC 26 / 27 = poke value
#   bits 6-0 / 7. CC 30: 1 = PEEK (0x100000 <= a, a + len <= 0x800000, len <= 2048: flash, RAM, the LCD image),
#   2 = POKE one byte (our RAM 0x43C000-0x43DFFF only), 3 = PING (replies the version).
RM_REG = LANE_RAM['lead'][0] + 0x20                                     # 8 x 7-bit registers (CC 20-27)
RM_CMD = LANE_RAM['lead'][0] + 0x28                                     # pending command (CC 30), 0 = none
STOCK_M_CC, MIDI_CC_SLOT = 0x134F7A, MIDI_TABLE + 12                    # stock control-change handler, its slot
SCI0_SSR, SCI0_TDR = 0xFFFF7C, 0xFFFF7B                                 # MIDI out (as the stock THRU echo 0x1356D2)
INIT_LEAD += [(RM_CMD, 0)] + [(RM_REG + i, 0) for i in range(8)]
# v1.99b diskless mode: stock screen 3 ("Please Insert Zip Disk" and other messages, handler 0x1481C2) ignores every
# key, so with no disk the unit was stuck there. EXIT on it now goes to our home menu (stock 0x13FC8A switch).
MSG_SCREEN, MSG_HANDLER, FORCE_SCREEN = 3, 0x1481C2, 0x13FC8A
MSG_INDEX = 0x43B3A7                            # which message (table 0x168340); 0 = "Please Insert / Zip Disk."
DISKLESS = LANE_RAM['lead'][0] + 0x30                                   # 1 = left the disk message with EXIT
# v2.14 disk watch: no drive found at power-on (seen on hw after an update's own restart) = look again from the home menu
DWN, DWT = LANE_RAM['lead'][0] + 0x38, LANE_RAM['lead'][0] + 0x3C       # looks left; time of the last one (long)
IDE_MODE = 0x200010                                                        # gate array, bit 3 of the high byte: the boot ROM sets it for ATAPI (0x1002), clears it for ATA (0x1078) and at every start (0x8E92)
DRIVE_ATAPI = 0x401014                                                     # 1 = the boot ROM found an ATAPI drive
DWLOG, DWLOG_N = RAM_BASE + 0x880, 8                                       # v2.21 what the first looks saw, 8 bytes each, to read over MIDI / Wi-Fi: looks left, status, error, count, sector, cylinder low, high, IDE_MODE's high byte
SWSUM, SWNEW, SWLOST, SWLT, VOL0 = RAM_BASE + 0x8C0, RAM_BASE + 0x8C8, RAM_BASE + 0x8D0, RAM_BASE + 0x8D4, 0x40F426           # v2.22 checksums of the card, 2 longs each: at the question, last taken; 2 = saying SONG NOT SAVED, 1 = said; since when (long). The open volume: +6 boot sector, +14 / +18 FATs, +22 root directory, +28 data
# v2.45: the start does not wait for the disk (DLATE bit 0 = not loaded yet, bit 1 = looked for once and not found: only the CARD tile looks again); and a card that is
# pulled while it is open is noticed (cp_main, called in place of Roland's drive check in the main loop)
DLATE, LWP, CPOUT, CPARM, CPN, CPBAD, BOOTHELD, BKN = (RAM_BASE + 0x8DA + i for i in range(8))      # LWP = the page the disk was asked for on; CPOUT = look for a card on every page; CPARM = watching;
CPT, BKPREV, BKCUR = RAM_BASE + 0x8E4, RAM_BASE + 0x8E8, RAM_BASE + 0x8F2                       # CPN = looks in a row without a card; CPBAD = no more reads / writes; BK* = keys at power-on, 10 bytes each
LATE_LOOKS, CP_MS, CP_LOOKS = 8, 50, 4
KEY_TABLE, KEY_HELD_LOOKS = 0x16414C, 30                                # Roland's key codes by switch number (80 words, 0 = no switch); looks (10 ms) that count as "held at power-on"
CPERR, CPSEEN, CPP = (RAM_BASE + 0x8FD + i for i in range(3))           # reads / writes the drive refused (not: no medium), as handled, pace of the questions then
VEC_IDE, ROM_IDE, CP_ERRS, CP_HOLD = 0x400048, 0xB44, 3, 7000            # IRQ2 (vector 18) in the boot ROM's jump table; so many errors = ask until the drive knows (a ZuluIDE looks at its card every 5 s)
CPMK = RAM_BASE + 0x8FC                                                 # a plain card's registers keep what is written to them
SENSE, CACHED48 = 0x5C0000, 0x403320 + 2 * 48                           # the boot ROM leaves the drive's REQUEST SENSE answer there, on top of a block of sample memory
VEC_INIT, VEC_EJECT, VEC_READ, VEC_WRITE = 0x400380, 0x400398, 0x4003A8, 0x4003AC
ROM_INIT, ROM_EJECT, ROM_READ, ROM_WRITE = 0xF30, 0x1228, 0x16E8, 0x1940
BOOT_SITE, MAIN_SITE, POLL_SITE, MEDIA_STATUS, DRIVE_CHECK = 0x11F0E6, 0x11F154, 0x10611C, 0x4003B4, 0x1060C6
PADS_PAN, PADS_FX, STRIPS_SITE = 0x426E3D, 0x426E41, 0x1357D0              # the pads' own strip (0x426DDE + 18 * 5): pan +5, FX send +9 / mov.w #1FFF,e4 in Roland's "send all seven strips to the mixer" (0x1357CC: after a song load and for a new song)
DW_LOOKS, DW_MS = 30, 2000                                              # one minute, and only while the home menu stays open
ATA_ALT, ATA_REG, DRIVE_PRESENT, DISK_STATE = 0x60001C, 0x600000, 0x401001, 0x40F937
DISK_CMD = 0x401000                                                     # the disk command that is running, 0 = none
import wu_os                                                               # v2.17: OS update without the card, own code at 0x19C000
INIT_LEAD += wu_os.INIT
UPD_EJECT = 0x1486BE                                                       # jsr eject, before the flash write of an update
DISK_CHECK, DISK_GO = 0x10570C, 0x14807E                                # stock: detect + mount; go on by the result (load screen)
INIT_LEAD += [(v_, 0) for v_ in (DLATE, LWP, CPOUT, CPARM, CPN, CPBAD, BOOTHELD, CPMK, CPERR, CPSEEN, CPP)] + [(CPT + i_, 0) for i_ in range(4)]
INIT_LEAD += [(DWN, 0), (DISKLESS, 0), (CDWANT, 2), (CDGO, 0), (CDSW, 0), (CDSW + 1, 0), (CDOLD, 0xFF), (SWLOST, 0), (SWGO, 0), (SWST, 0), (SWPH, 0), (SWCNT, 0)]
STRS_LEAD += [('s_ksynth', 'SYNTH ONLY'), ('s_vtag', 'V' + VER_TXT)]   # v1.99: menu status
KSTAB = RAM_BASE + 0x45C
KSET_TABS = [('KEYS SOUND', [('RELEASE', KREL, 0, len(REL_MS) - 1, None, ('t', 'rel_ms', 'MS')),
                             ('THRU', KTHRU, 0, 1, 'kse_thru', ('s', 'mf_offon', 2)),
                             ('REVERSE', KREV, 0, 1, 'kse_rev', ('s', 'mf_offon', 2)),
                             ('LOOP', KLOOP, 0, 1, 'kse_loop', ('s', 'mf_offon', 2)),
                             ('CUTOFF  (KNOB A)', KNOB, 0, 0, 'ro', ('cut',)),
                             ('RESO  (KNOB B)', KNOB + 1, 0, 0, 'ro', ('n7',)),
                             ('ATTACK  (KNOB C)', KATT, 0, 0, 'ro', ('t', 'att_ms', 'MS'))])]
LSET_TABS = [('LOOP SETUP', [('LOOP 1 LENGTH', LSYNC, 0, 1, 'lse_nop', ('s', 'lse_ln', 2)), ('BPM', LBPM, BPM_LO, BPM_HI, None, ('n',)),
                             ('BARS  (4/4)', LBARS, 1, BARS_MAX, None, ('n',)), ('CLICK', LCLICK, 0, 2, 'cnt_off', ('s', 'lse_ck', 3)), ('CLICK LEVEL', CLK_VOL, 0, 100, 'lse_cl', ('n',)),
                             ('START AT THE TOP', LTOP, 0, 1, 'lse_top', ('s', 'mf_offon', 2)),
                             ('DECAY', LDEC, 0, LDEC_MAX, None, ('t', 'lse_dec', '%')), ('TRACE', LDEBUG, 0, 3, None, ('s', 'lse_tr', 4))])]
# Mac pages: pid, window name, [(submode description, items)], tab / row variables
MAC_PAGES = [dict(pid='lo', name='LOOP', tabs=LSET_TABS, tab=LSTAB, cur=LSCUR, menu=False),
             dict(pid='ks', name='S-EDIT', tabs=KSET_TABS, tab=KSTAB, cur=KSCUR, menu=False),
             dict(pid='dd', name='DDS-DSP', tabs=[(DDS_DESC[ti], items) for ti, (_, items) in enumerate(DDS_TABS)],
                  tab=KDTAB, cur=KDCUR),
             dict(pid='rt', name='ROUTING', tabs=ROUTE_TABS, tab=RTAB, cur=RCUR),
             dict(pid='lb', name='LAB', tabs=LAB_TABS, tab=LTAB, cur=LCURX),
             dict(pid='mf', name='MFX', tabs=MFX_TABS, tab=MTAB, cur=MFCUR)]   # a str instead of items: own body
MAC_STRS = []
for P_ in MAC_PAGES:
    MAC_STRS += [('s_%snm' % P_['pid'], P_['name'])]
    MAC_STRS += [('s_%st%d' % (P_['pid'], ti), P_['name'] + ': ' + d) for ti, (d, _) in enumerate(P_['tabs'])]
    MAC_STRS += [('s_%sd%d' % (P_['pid'], ti), d) for ti, (d, _) in enumerate(P_['tabs'])]
    MAC_STRS += [('s_%si%d_%d' % (P_['pid'], ti, i), it[0]) for ti, (_, items) in enumerate(P_['tabs'])
                 if not isinstance(items, str) for i, it in enumerate(items) if not isinstance(it[0], tuple)]
    MAC_STRS += [('s_%si%d_%d_%d' % (P_['pid'], ti, i, t), nm) for ti, (_, items) in enumerate(P_['tabs'])
                 if not isinstance(items, str) for i, it in enumerate(items) if isinstance(it[0], tuple)
                 for t, nm in enumerate(it[0][2])]
MAC_STRS += [('s_lbc%d' % i, n) for i, n in enumerate(LAB_CH_NAMES)] + [('s_cdn', 'NO'), ('s_cdy', 'YES'), ('s_upask', 'ASK'), ('s_upaut', 'AUTO')] + [('s_dty0', 'ATA (CF/HD)'), ('s_dty1', 'ATAPI (ZIP)')] + [('s_cfl%d' % i, n) for i, n in enumerate(CF_FAULTS)] + [('s_crb%d' % i, n) for i, n in enumerate(CF_READERS)]
MAC_STRS += [('s_lfw%d' % i, n) for i, n in enumerate(LFO_WAVES)] + [('s_arm%d' % i, n) for i, n in enumerate(ARP_MODES)]
MAC_STRS += [('s_lsl0', 'TAP'), ('s_lsl1', 'BARS'), ('s_lck0', 'OFF'), ('s_lck1', 'COUNT IN'), ('s_lck2', 'COUNT+REC'), ('s_sld0', 'MIC/LINE'), ('s_sld1', 'PADS')] + [('s_lsr%d' % i, n) for i, n in enumerate(('OFF', 'VALUES', 'TIMES', 'VOICES'))]
MAC_STRS += [('s_vmn%d' % i, n) for i, n in enumerate(VM_NAMES)]
MAC_STRS += [('s_lfr%d' % i, ('%g' % hz) + 'HZ') for i, hz in enumerate(LFO_HZ)]
MAC_STRS += [('s_mfe%d' % i, n_) for i, n_ in enumerate(('OFF', 'MFX', 'VOICE'))]   # v2.0 ENGINE
MAC_STRS += [('s_mfv%d' % i, n_) for i, n_ in enumerate(vocdsp.PRESET_NAMES)] + [('s_mfk0', '2-POLE'), ('s_mfk1', '4-POLE'),
             ('s_mfu0', 'MONO'), ('s_mfu1', 'STEREO')]
MAC_STRS += [('s_mfo0', 'OFF'), ('s_mfo1', 'ON')] + [('s_mfc%d' % i, n) for i, n in enumerate(MF_CODE_NAMES)]
MAC_STRS += [('s_mfg%d' % i, n) for i, n in enumerate(MF_TGTS)] + [('s_mfp0', 'PLAY'), ('s_mfp1', 'FX SWITCH')]
MAC_STRS += [('s_mfy%d' % i, n) for i, n in enumerate(mfxdsp.TYPES)] + [('s_mff%d' % i, n) for i, n in enumerate(mfxdsp.FLT_MODES)]
MAC_STRS += [('s_mfr%d' % i, n) for i, n in enumerate(mfxdsp.CRUSH_NAMES)] + [('s_mfm%d' % i, n) for i, n in enumerate(mfxdsp.MOD_MODES)]
MAC_STRS += [('s_rtl%d' % i, n) for i, n in enumerate(RT_LOC_NAMES)] + [('s_rtp%d' % i, n) for i, (n, _) in enumerate(RT_PRESETS)]
def sb_thumb(n): return max(3, round(22 * 3 / n))                       # scroll bar thumb height for n rows
OSC_MIDI0, OSC_STEPS = 12, 16                                      # osc table: MIDI 12.. in 1/16 semitones (detune steps)
OSC_TAB = b''.join(bytes(keysdsp.osc_fields(440 * 2 ** ((OSC_MIDI0 + i / OSC_STEPS - 69) / 12))) for i in range(110 * OSC_STEPS))
# loop: a held note hands over to a fresh voice that starts at the loop start, 40 ms crossfade (source time)
VKEY, VLINK, VXF, VXL0 = RAM_BASE + 0x328, RAM_BASE + 0x330, RAM_BASE + 0x338, RAM_BASE + 0x340   # per voice (bytes)
VXD, VLX, VXS = RAM_BASE + 0x348, RAM_BASE + 0x358, RAM_BASE + 0x378   # crossfade ms (words); next handoff, fade start (longs)
# voice states: 0 idle, 1 waiting start, 2 held, 3 releasing, 4 attacking, 5 handing over (fade out),
#               6 taking over (fade in), 7 continuation waiting for its crossfade
MRING, MWR, MRD, KRELSTR = RAM_BASE + 0x290, RAM_BASE + 0x2B0, RAM_BASE + 0x2B1, RAM_BASE + 0x2B4   # MIDI ring 16 x (key, vel); "200MS"
RAM_VARS = (PAGE, CUR, WARN, MSTATE, REC_PAD, REC_HOLD, MSG, MCUR, D_PATH, D_T0, D_T, D_P, D_RES, SAVED_OK, GMODE,
            BOOTSND, SEG_PG, PEAK, PEAK_HOLD, HIST_N, HIST_CNT, HIST_MAX, METER_N,
            LSTATE, LOOPTAKE, NLAYER, LP_DISCARD, LPEND, LRUN, LMSG, LPRESSED, LST_AT_PRESS,
            LP_WRITTEN, LDEBUG, TR_POS, KSTATE, KLOADED, KNEXT)
LP_MSGS = [('s_lm1', 'BANK FULL'), ('s_lm2', '4 LAYERS MAX'), ('s_lm3', 'TAKE CANCELED'), ('s_lm4', 'DISK FULL'),
           ('s_lm5', 'TOO SHORT'), ('s_lm6', 'OTHER BANK / SONG'), ('s_lm7', 'ALL 4 MUTED'), ('s_lm8', 'MIX STARTS SOON')]          # LMSG 1-8
PLAY_ICON = ['X......', 'XXX....', 'XXXXX..', 'XXXXXXX', 'XXXXX..', 'XXX....', 'X......']
STOP_ICON = ['.......', '.XXXXX.', '.XXXXX.', '.XXXXX.', '.XXXXX.', '.XXXXX.', '.......']
MAGIC = 0x4A535721
P_HOME, P_MPC, P_LOOP, P_KEYS, P_KSET, P_DDS, P_ROUTE, P_LAB, P_MFX = 0, 1, 2, 3, 4, 5, 6, 7, 8
P_TUNE = 11                                                               # v2.25 (= the tile's number + 1, like the others)
P_LSET = 0x20                                                            # v2.40: LOOP SETUP, a page of the LOOP page (no tile)
import tuner
INIT_LEAD += tuner.INIT
import touch_os                                                            # v2.43: the OS knows that a touch screen is there, own code at 0x19D000
INIT_LEAD += touch_os.INIT
SM_NEXT, SM_CLASSIC, SM_TAP, SM_HOLD = 0, 1, 2, 3
MS_IDLE, MS_ARMED, MS_REC = 0, 1, 2

TILES = [('mpc', 'MPC'), ('loop', 'LOOP'), ('keys', 'KEYS'), ('edit', 'S-EDIT'), ('dds', 'DDS-DSP'), ('route', 'ROUTING'), ('lab', 'LAB'), ('mfx', 'MFX'), ('sys', 'SYS'),
         ('card', 'CARD'), ('tuner', 'TUNER')]   # 4 shown, scrolls; v2.24 CARD = straight to LAB > CARD; v2.25 TUNER (new ones last, so the others keep their numbers)
SMODE_NAMES = ['NEXT FREE', 'CLASSIC', 'TAP', 'HOLD']
POPUPS = [('s_bankfull', 'BANK FULL'), ('s_pickpad', 'HIT A PAD FIRST'), ('s_canceled', 'TAKE CANCELED'),
          ('s_nodisk', 'NO DISK'), ('s_bankfail', 'BANK NOT LOADED'), ('s_bankload', 'LOADING BANK'),
          ('s_swout', 'TAKE THE CARD OUT'), ('s_swin', 'PUT THE NEW ONE IN'), ('s_swnow', 'SWAP THE CARD NOW'), ('s_swbusy', 'STOP PLAYING FIRST'),
          ('s_swlost', 'SONG NOT SAVED'), ('s_dload', 'LOADING DISK'), ('s_dnone', 'PUT A DISK IN'), ('s_dpull', 'DISK IS OUT'),
          ('s_msld0', 'SLIDER = MIC/LINE'), ('s_msld1', 'SLIDER = PADS')]   # MSG 1-3; 4-16 on every page (d_flush)
GRID_X, GRID_Y = 99, 1                      # 4x4 pad map, 6 px pads, 1 px gaps


# ---- 7-segment font for the top line (our own segment choices), chars 0x20-0x5A ----
SEG_BITS = {'a': 0x2000 << 16, 'g': 0x1000 << 16, 'c': 0x0800 << 16, 'b': 0x0400 << 16,
            'f': 0x2000, 'e': 0x1000, 'd': 0x0800}
SEG_DP = 0x0400
SEG_CHARS = {
    '0': 'abcdef', '1': 'bc', '2': 'abdeg', '3': 'abcdg', '4': 'bcfg', '5': 'acdfg', '6': 'acdefg', '7': 'abc',
    '8': 'abcdefg', '9': 'abcdfg', '-': 'g', '_': 'd', '=': 'dg',
    'A': 'abcefg', 'B': 'cdefg', 'C': 'adef', 'D': 'bcdeg', 'E': 'adefg', 'F': 'aefg', 'G': 'acdef', 'H': 'bcefg',
    'I': 'ef', 'J': 'bcde', 'K': 'bcefg', 'L': 'def', 'M': 'abcef', 'N': 'ceg', 'O': 'abcdef', 'P': 'abefg',
    'Q': 'abcfg', 'R': 'aef', 'S': 'acdfg', 'T': 'defg', 'U': 'bcdef', 'V': 'cde', 'W': 'bcdef', 'X': 'bcefg',
    'Y': 'bcdfg', 'Z': 'abdeg'}


def seg_font():
    out = bytearray()
    for c in range(0x20, 0x5B):
        out += sum(SEG_BITS[s] for s in SEG_CHARS.get(chr(c), '')).to_bytes(4, 'big')
    return bytes(out)


def seg_decode(word):
    """pattern -> char (for tests)"""
    dp = '.' if word & SEG_DP else ''
    word &= ~SEG_DP
    for ch, segs in sorted(SEG_CHARS.items()):
        if sum(SEG_BITS[s] for s in segs) == word: return ch + dp
    return (' ' if word == 0 else '?') + dp


def meter_table():
    """level 0-127 -> lit segments 0-42 (1 dB each, -42..0 dBFS)"""
    import math
    return bytes(0 if v == 0 else max(0, min(METER_SEGS, round(METER_SEGS + 20 * math.log10(v / 127)))) for v in range(128))


def env_table():
    """level 0-127 -> envelope half height 1-6 (-36..0 dBFS)"""
    import math
    return bytes(1 if v == 0 else max(1, min(6, 1 + round((36 + 20 * math.log10(v / 127)) / 36 * 5))) for v in range(128))


def meter_pattern():
    """16-byte row: 2 px segments with 1 px gaps from x 1 (segment i = x 1 + 3i, 2 + 3i)"""
    bits = [1 <= x <= 3 * METER_SEGS and (x - 1) % 3 != 2 for x in range(128)]
    return bytes(sum(bits[8 * j + i] << (7 - i) for i in range(8)) for j in range(16))


def build():
    a = Asm(CODE_BASE)
    n = [0]
    def uniq(p): n[0] += 1; return '%s_%d' % (p, n[0])
    def cursor(row, col=0): a.mov_b_imm(row, 'r0h'); a.mov_b_imm(col, 'r0l'); a.jsr(API_CURSOR)
    def puts(lbl): a.mov_l_imm(lbl, 0); a.jsr(API_PUTS)
    def prow(row, lbl): cursor(row); puts(lbl)
    def set_byte(var, val): a.mov_b_imm(val, 'r0l'); a.mov_b_to_abs('r0l', var)
    def trace(ch, setup):                  # debug trace: (letter, value made in r0 by setup()); keeps registers
        a.push_l(0); a.push_l(1)
        setup()
        a.mov_b_imm(ord(ch), 'r1l'); a.bsr16('tr_add')
        a.pop_l(1); a.pop_l(0)
    def trace_b(ch, var):                  # trace a byte variable
        trace(ch, lambda: (a.mov_b_from_abs(var, 'r0l'), a.extu_w(0)))
    def select_puts(var, lbls):
        done = uniq('sel')
        a.mov_b_from_abs(var, 'r0l')
        for i, l in enumerate(lbls[:-1]):
            nx = uniq('nx'); a.cmp_b_imm(i, 'r0l'); a.bne(nx); a.mov_l_imm(l, 0); a.bra(done); a.label(nx)
        a.mov_l_imm(lbls[-1], 0)
        a.label(done); a.jsr(API_PUTS)
    def arrow(var, i):                     # "> " if var == i, else "  "
        m, p = uniq('m'), uniq('p')
        a.mov_b_from_abs(var, 'r0l'); a.cmp_b_imm(i, 'r0l'); a.bne(m)
        a.mov_l_imm('s_arrow', 0); a.bra(p)
        a.label(m); a.mov_l_imm('s_blank', 0)
        a.label(p); a.jsr(API_PUTS)
    def draw_list(labels):
        for i, l in enumerate(labels): cursor(i); arrow(CUR, i); puts(l)
    def move_cursor(maxv, redraw):
        nd, nu = uniq('nd'), uniq('nu')
        a.cmp_w_imm(K_UP, 5); a.bne(nu)
        a.mov_b_from_abs(CUR, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16(redraw)
        a.add_b_imm(0xFF, 'r0l'); a.mov_b_to_abs('r0l', CUR); a.bra16(redraw)
        a.label(nu)
        a.cmp_w_imm(K_DOWN, 5); a.bne(nd)
        a.mov_b_from_abs(CUR, 'r0l'); a.cmp_b_imm(maxv, 'r0l'); a.beq16(redraw)
        a.add_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', CUR); a.bra16(redraw)
        a.label(nd)
    def show_page():                       # redraw if on screen 5, else go there
        g, d = uniq('go5'), uniq('shown')
        a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne(g)
        a.bsr16('draw'); a.bra(d)
        a.label(g); a.mov_w_imm(SCREEN, 0); a.jsr(GOTO_SCREEN)
        a.label(d)

    # ================= screen 5 handler =================
    a.label('menu')
    a.push_l(6); a.push_l(5)
    a.mov_w_rr(0, 6)
    a.mov_b_rr('r6h', 'r6h'); a.bne16('done')
    a.cmp_b_imm(0x00, 'r6l'); a.beq16('enter')
    a.cmp_b_imm(0x01, 'r6l'); a.beq16('leave')
    a.cmp_b_imm(0x05, 'r6l'); a.beq16('redraw')
    a.cmp_b_imm(0x09, 'r6l'); a.beq16('key')
    a.cmp_b_imm(0x06, 'r6l'); a.beq16('idle')
    a.bra16('done')

    a.label('sld_tick')                                         # SLDSEL follows the song byte; the slider moved: a message for SLD_MS
    a.mov_b_from_abs(SLD_SONG, 'r0l'); a.shlr_b('r0l'); a.shlr_b('r0l'); a.and_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', SLDSEL)
    a.mov_b_from_abs(ADC_TAB + 4, 'r0l'); a.shlr_b('r0l'); a.mov_b_from_abs(SLDV, 'r1l'); a.cmp_b_imm(0xFF, 'r1l'); a.bne('slt_cmp'); a.mov_b_to_abs('r0l', SLDV); a.rts()
    a.label('slt_cmp'); a.mov_b_rr('r0l', 'r0h'); a.sub_b_rr('r1l', 'r0h'); a.add_b_imm(SLD_STEP - 1, 'r0h'); a.cmp_b_imm(2 * SLD_STEP - 1, 'r0h'); a.bcs('slt_still')
    a.mov_b_to_abs('r0l', SLDV); a.mov_b_from_abs(SLDSEL, 'r1l'); a.add_b_imm(MSG_SLD, 'r1l')
    a.mov_b_from_abs(MSG, 'r0l'); a.beq('slt_say'); a.cmp_b_imm(MSG_SLD, 'r0l'); a.bcs('slt_x')              # another message goes first
    a.label('slt_say'); a.push_w(0); a.push_w(1); a.jsr('now_ms0'); a.mov_l_to_abs(0, SLDT); a.pop_w(1); a.pop_w(0)
    a.cmp_b_rr('r1l', 'r0l'); a.beq('slt_x'); a.mov_b_to_abs('r1l', MSG); a.bra16('draw')
    a.label('slt_still'); a.mov_b_from_abs(MSG, 'r0l'); a.cmp_b_imm(MSG_SLD, 'r0l'); a.bcs('slt_x')
    a.jsr('now_ms0'); a.mov_l_from_abs(SLDT, 1); a.sub_l(1, 0); a.cmp_l_imm(SLD_MS, 0); a.bcs('slt_x'); set_byte(MSG, 0); a.bra16('draw')
    a.label('slt_x'); a.rts()
    a.label('leave')                              # to a stock screen: KEYS must not keep the master routed
    a.btst_abs(0, LOOPTAKE); a.bne('lv_rd'); a.bsr16('lp_drop')                  # (redo is for the LOOP page only; a take keeps it)
    a.label('lv_rd')
    set_byte(SWST, SW_OFF); set_byte(CPOUT, 0)    # and no card is opened behind it
    set_byte(SLDV, 0xFF)
    a.jsr(tuner.OFF); a.bsr16('bt_off'); a.bsr16('keys_guard_off'); a.bra16('done')
    a.label('idle')
    a.jsr(tuner.IDLE)                             # v2.25: the tuner runs, or gives the DSP back when its page is gone
    a.bsr16('keys_guard')                         # KEYS on/off follows the page, whatever changed it
    a.bsr16('seg_tick')                           # 7-segment line ticker
    a.bsr16('lp_idle')                            # looper clock, layer starts, LOOP page refresh
    a.bsr16('keys_idle')                          # KEYS: sampling timer / onset, pending note-ons
    a.bsr16('boot_lights')                        # boot: the pad light sweep
    a.bsr16('bt_mask')                            # LAB BUTTONS: every key to our screen while it is shown
    a.bsr16('lab_idle')                           # LAB: live analog bars
    a.bsr16('sld_tick')                           # v2.48: what the 5th slider moves
    a.mov_b_from_abs(tuner.TACT, 'r0l'); a.bne('id_tuner')                       # (the tuner owns the DSP: MFX waits)
    a.bsr16('mfx_guard')                          # MFX: (re)load our DSP1 program while it is on
    a.bsr16('mfx_ctrl')                           # MFX: knobs / D-Beam / footswitch -> slot levels
    a.bsr16('mfx_padleds')                        # MFX: pads 1-3 lit = slots on
    a.label('id_tuner')
    a.mov_b_from_abs(BOOTSND, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('id_bs2')   # boot sound: pad 16, once
    set_byte(BOOTSND, 1)
    a.mov_b_from_abs(DLATE, 'r0l'); a.beq('id_bsp'); set_byte(BOOTSND, 2); a.bra('id_bsl')                     # v2.45: no sounds loaded yet: when they are
    a.label('id_bsp'); a.bsr('id_bsn')
    a.label('id_bsl')
    a.bsr16('pads_take'); set_byte(BLSTEP, 1)                                  # v1.94: a light sweep over the pads
    a.jsr('now_ms0'); a.mov_l_to_abs(0, BLT); a.bra('id_dial')
    a.label('id_bsn'); a.mov_w_imm(BOOT_PAD, 0); a.mov_b_imm(127, 'r1l'); a.jmp(PAD_NOTE_ON)
    a.label('id_bs2'); a.cmp_b_imm(2, 'r0l'); a.bne('id_dial'); a.mov_b_from_abs(DISK_STATE, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('id_dial'); set_byte(BOOTSND, 1)
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_HOME, 'r0l'); a.beq('id_bs3'); a.cmp_b_imm(P_LAB, 'r0l'); a.bne('id_dial')      # not over a page to play or record on
    a.label('id_bs3'); a.bsr('id_bsn')
    a.label('id_dial')                            # VALUE dial: turn it into arrow keys
    a.mov_w_from_abs(ENC_DELTA, 0); a.beq16('done')
    a.mov_b_from_abs(PAGE, 'r1l')
    a.cmp_b_imm(P_MPC, 'r1l'); a.beq('id_mpc')
    a.cmp_b_imm(P_KEYS, 'r1l'); a.beq('id_mpc')
    a.cmp_b_imm(P_KSET, 'r1l'); a.beq('id_mpc')
    a.cmp_b_imm(P_DDS, 'r1l'); a.beq('id_mpc')
    a.cmp_b_imm(P_ROUTE, 'r1l'); a.beq('id_mpc')
    a.cmp_b_imm(P_LAB, 'r1l'); a.beq('id_mpc')
    a.cmp_b_imm(P_MFX, 'r1l'); a.beq('id_mpc')
    a.cmp_b_imm(P_TUNE, 'r1l'); a.beq('id_mpc'); a.cmp_b_imm(P_LSET, 'r1l'); a.beq('id_mpc')
    a.cmp_b_imm(P_LOOP, 'r1l'); a.bne('id_nlp'); a.jmp('lp_dial')
    a.label('id_nlp')
    a.cmp_b_imm(P_HOME, 'r1l'); a.bne16('done')
    a.mov_w_imm(K_DOWN, 5); a.mov_w_rr(0, 0); a.bpl('id_key')
    a.mov_w_imm(K_UP, 5); a.bra('id_key')
    a.label('id_mpc')                             # dial speed = step size for wide values (1..8)
    a.mov_b_rr('r0l', 'r1l'); a.mov_w_rr(0, 0); a.bpl('idm_p')
    a.mov_b_imm(0, 'r1l'); a.sub_b_rr('r0l', 'r1l')
    a.label('idm_p'); a.cmp_b_imm(9, 'r1l'); a.bcs('idm_s'); a.mov_b_imm(8, 'r1l')
    a.label('idm_s'); a.mov_b_to_abs('r1l', KSTEP)
    a.mov_w_imm(K_RIGHT, 5); a.mov_w_rr(0, 0); a.bpl('id_key')
    a.mov_w_imm(K_LEFT, 5)
    a.label('id_key'); a.bra16('key2')

    a.label('enter')
    a.mov_w_imm(SCREEN, 0); a.mov_w_to_abs(0, HOME_SCREEN)
    a.jsr(0x120332)
    a.mov_w_imm(0, 1); a.mov_w_imm(9, 8); a.mov_w_imm(7, 0)
    a.jsr(0x11F2AE)
    a.bsr16('ramcheck')
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, CDSW); a.mov_b_to_abs('r0l', CDGO); a.mov_b_to_abs('r0l', SWGO)      # home again: no partition switch under way
    a.bsr16('cd_rest')
    a.btst_abs(0, LOOPTAKE); a.beq('en_nolt')            # back home with a looper take still marked: drop it
    a.bsr16('lp_end_take'); set_byte(MSTATE, MS_IDLE); set_byte(LP_WRITTEN, 0)
    a.label('en_nolt')
    a.btst_abs(0, LP_DISCARD); a.beq('en_nodisc')        # a cancelled looper take: free its wave
    set_byte(LP_DISCARD, 0)
    a.mov_w_from_abs(TAKE_WAVE, 0); a.cmp_w_imm(0xFFFF, 0); a.beq('en_nowave'); a.jsr(WAVE_FREE)
    a.label('en_nowave')
    a.mov_l_imm(TAKE_ENTRY, 0); a.jsr(ENTRY_EMPTY)
    a.label('en_nodisc')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_REC, 'r0l'); a.bne16('redraw')
    set_byte(MSTATE, MS_IDLE)                     # back home: any take flow is over
    a.bra16('redraw')

    a.label('key')
    set_byte(KSTEP, 1)                                    # buttons step 1
    a.mov_w_from_abs(KEY_EVENT, 5)
    a.label('key2')                                       # r5 = key (real or from the dial)
    set_byte(MSG, 0)
    a.mov_b_from_abs(PAGE, 'r0l')
    a.cmp_b_imm(P_HOME, 'r0l'); a.beq16('k_home')
    a.cmp_b_imm(P_MPC, 'r0l'); a.beq16('k_mpc')
    a.cmp_b_imm(P_KEYS, 'r0l'); a.beq16('k_keys')
    a.cmp_b_imm(P_KSET, 'r0l'); a.beq16('k_ks')
    a.cmp_b_imm(P_DDS, 'r0l'); a.beq16('k_dd')
    a.cmp_b_imm(P_ROUTE, 'r0l'); a.beq16('k_rt')
    a.cmp_b_imm(P_LAB, 'r0l'); a.beq16('k_lb')
    a.cmp_b_imm(P_MFX, 'r0l'); a.beq16('k_mf')
    a.cmp_b_imm(P_TUNE, 'r0l'); a.bne('ky_ntn'); a.jmp(tuner.KEY)
    a.label('ky_ntn'); a.cmp_b_imm(P_LSET, 'r0l'); a.beq16('k_lset')
    a.cmp_b_imm(P_LOOP, 'r0l'); a.bne16('k_other')
    a.cmp_w_imm(K_ENTER, 5); a.bne('kl_nent')                     # LOOP page: ENTER = LOOP SETUP (v2.40; the debug trace is its last row)
    set_byte(PAGE, P_LSET); set_byte(KDMENU, 0); set_byte(LSTAB, 0); a.bra16('redraw')
    a.label('kl_nent')                                            # (Looper v2 gets the ASSIGN menu)
    a.cmp_w_imm(K_EXIT, 5); a.beq16('k_other')                    # v2.12: EXIT = home, the loops keep playing (STOP stops)
    a.cmp_w_imm(K_LEFT, 5); a.bne('kl_nl')                        # LEFT = undo the last layer
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_PLAY, 'r0l'); a.beq('kl_undo')
    a.cmp_b_imm(LS_STOP, 'r0l'); a.bne16('done')
    a.label('kl_undo'); a.bsr16('lp_undo'); a.bsr16('lp_redraw'); a.bra16('done')
    a.label('kl_nl')
    a.cmp_w_imm(K_RIGHT, 5); a.bne('kl_nr'); a.bsr16('lp_redo'); a.bra16('done')      # v2.27: RIGHT = the undone layer again
    a.label('kl_nr')
    a.cmp_w_imm(K_UP, 5); a.bne('kl_nu')                          # v2.39: UP = loops 2-4 start at the tap / at the top
    a.mov_b_from_abs(LTOP, 'r0l'); a.xor_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', LTOP); a.btst_abs(0, LTOPW); a.beq('kl_ud'); set_byte(LTOPW, 0)
    a.label('kl_ud'); a.bsr16('lp_redraw'); a.bra16('done')
    a.label('kl_nu')
    a.cmp_w_imm(K_DOWN, 5); a.bne16('done')                       # DOWN = clear all (only when stopped)
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_STOP, 'r0l'); a.bne16('done')
    a.bsr16('lp_clear'); a.bra16('done')

    a.label('k_lset')                                     # LOOP SETUP: EXIT = back to the LOOP page
    a.cmp_w_imm(K_EXIT, 5); a.bne16('k_lo'); set_byte(PAGE, P_LOOP); a.bra16('redraw')
    a.label('lse_top'); a.btst_abs(0, LTOPW); a.beq('lse_nop'); set_byte(LTOPW, 0)       # off or on: a waiting tap is taken back
    a.label('lse_nop'); a.rts()
    a.label('lse_cl'); a.jsr(CLK_LEVEL); a.jsr(CLK_LO); a.rts()      # v2.48 CLICK LEVEL: you hear it

    a.label('k_home')                                     # tiles: LEFT/RIGHT work like UP/DOWN, and go round at the ends (v2.24)
    a.mov_b_from_abs(CUR, 'r0l')
    a.cmp_w_imm(K_LEFT, 5); a.bne('kh_r'); a.mov_w_imm(K_UP, 5)
    a.cmp_b_imm(0, 'r0l'); a.bne('kh_go'); set_byte(CUR, len(TILES) - 1); a.bra16('redraw')
    a.label('kh_r')
    a.cmp_w_imm(K_RIGHT, 5); a.bne('kh_go'); a.mov_w_imm(K_DOWN, 5)
    a.cmp_b_imm(len(TILES) - 1, 'r0l'); a.bne('kh_go'); set_byte(CUR, 0); a.bra16('redraw')
    a.label('kh_go')
    move_cursor(len(TILES) - 1, 'redraw')
    a.cmp_w_imm(K_ENTER, 5); a.bne16('done')
    a.mov_b_from_abs(CUR, 'r0l'); a.cmp_b_imm([t for t, _ in TILES].index('sys'), 'r0l'); a.beq16('goto_sys')
    a.cmp_b_imm([t for t, _ in TILES].index('card'), 'r0l'); a.bne('kh_page')
    set_byte(LTAB, [t for t, _ in LAB_TABS].index('CARD')); set_byte(LCURX, 0); set_byte(KDMENU, 0); set_byte(PAGE, P_LAB)
    a.bclr_abs(1, DLATE); a.jsr('late_open'); a.bra16('redraw')                                             # v2.45: the disk is loaded now
    a.label('kh_page')
    a.add_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', PAGE)
    a.cmp_b_imm(P_MPC, 'r0l'); a.beq('kh_disk'); a.cmp_b_imm(P_LOOP, 'r0l'); a.bne('kh_nd')
    a.label('kh_disk'); a.jsr('late_open'); a.bra16('redraw')
    a.label('kh_nd')
    a.cmp_b_imm(P_KEYS, 'r0l'); a.beq('kh_keys'); a.cmp_b_imm(P_KSET, 'r0l'); a.beq('kh_keys')
    a.cmp_b_imm(P_DDS, 'r0l'); a.bne16('redraw')
    a.label('kh_keys'); a.bsr16('keys_enter'); a.bra16('redraw')
    a.label('goto_sys'); a.mov_w_imm(SCR_SYSTEM, 0); a.jsr(GOTO_SCREEN); a.bra16('done')

    a.label('k_mpc')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_ARMED, 'r0l'); a.bne('km_norm')
    a.cmp_w_imm(K_EXIT, 5); a.beq('km_disarm')            # armed: EXIT or ENTER cancels
    a.cmp_w_imm(K_ENTER, 5); a.bne16('done')
    a.label('km_disarm')
    set_byte(MSTATE, MS_IDLE); a.bra16('redraw')
    a.label('km_norm')
    a.cmp_w_imm(K_ENTER, 5); a.bne('km_up')
    a.bsr16('take_key'); a.bra16('done')                  # ENTER = PAD SAMPLING
    a.label('km_up')                                      # rows: 0 Pad, 1 Rec, 2 Start
    a.cmp_w_imm(K_UP, 5); a.bne('km_down')
    a.mov_b_from_abs(MCUR, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('redraw')
    a.add_b_imm(0xFF, 'r0l'); a.mov_b_to_abs('r0l', MCUR); a.bra16('redraw')
    a.label('km_down')
    a.cmp_w_imm(K_DOWN, 5); a.bne('km_lr')
    a.mov_b_from_abs(MCUR, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bcc16('redraw')
    a.add_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', MCUR); a.bra16('redraw')
    a.label('km_lr')
    a.cmp_w_imm(K_LEFT, 5); a.beq('km_val')
    a.cmp_w_imm(K_RIGHT, 5); a.bne16('km_exit')
    a.label('km_val')
    a.mov_b_from_abs(MCUR, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('km_rec')
    a.bcc16('km_tog')                                     # row 2 (Start)
    a.mov_b_from_abs(SELPAD, 'r0l')                       # Pad row: step pads 1-16 ("--" -> pad 1)
    a.cmp_b_imm(NO_PAD, 'r0l'); a.bne('km_pstep')
    a.mov_b_imm(0, 'r0l'); a.bra('km_pset')
    a.label('km_pstep')
    a.cmp_w_imm(K_RIGHT, 5); a.bne('km_pprev')
    a.add_b_imm(1, 'r0l'); a.bra('km_pwrap')
    a.label('km_pprev'); a.add_b_imm(0xFF, 'r0l')
    a.label('km_pwrap'); a.and_w_imm(0x000F, 0)
    a.label('km_pset'); a.mov_b_to_abs('r0l', SELPAD); a.bra16('redraw')
    a.label('km_rec')
    a.mov_b_from_abs(SMODE, 'r0l')                        # Rec line: step through the 4 sample modes
    a.cmp_w_imm(K_RIGHT, 5); a.bne('km_prev')
    a.add_b_imm(1, 'r0l'); a.bra('km_wrap')
    a.label('km_prev'); a.add_b_imm(0xFF, 'r0l')
    a.label('km_wrap'); a.and_w_imm(0x0003, 0); a.mov_b_to_abs('r0l', SMODE); a.bra16('redraw')
    a.label('km_tog')                                     # Start line: INSTANT <-> WAIT SIGNAL
    a.mov_b_from_abs(TRIG_MODE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('km_inst')
    a.mov_b_imm(WAIT_LEVEL, 'r0l'); a.bra('km_st')
    a.label('km_inst'); a.mov_b_imm(0, 'r0l')
    a.label('km_st'); a.mov_b_to_abs('r0l', TRIG_MODE); a.bra16('redraw')
    a.label('km_exit')
    a.cmp_w_imm(K_EXIT, 5); a.bne16('done')
    set_byte(PAGE, P_HOME); set_byte(CUR, 0); a.bra16('redraw')

    a.label('k_keys')                                     # KEYS page
    a.cmp_w_imm(K_SH_EXIT, 5); a.bne('kk_ent')            # SHIFT+EXIT while playing: back to picking the sample
    a.bsr16('keys_pick'); a.bra16('redraw')
    a.label('kk_ent')
    a.cmp_w_imm(K_ENTER, 5); a.bne('kk_lr')
    a.bsr16('keys_sample'); a.bra16('redraw')
    a.label('kk_lr')
    a.cmp_w_imm(K_UP, 5); a.beq16('kk_pick'); a.cmp_w_imm(K_DOWN, 5); a.beq16('kk_pick')
    a.cmp_w_imm(K_LEFT, 5); a.beq('kk_val')
    a.cmp_w_imm(K_RIGHT, 5); a.bne16('kk_exit')
    a.label('kk_val')                                               # LEFT/RIGHT (= the dial): bank while picking,
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_IDLE, 'r0l'); a.beq16('kk_bank')   # release time while playing
    a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne16('redraw')
    a.mov_b_from_abs(KREL, 'r0l')
    a.cmp_w_imm(K_RIGHT, 5); a.bne('kk_rdn')
    a.cmp_b_imm(len(REL_MS) - 1, 'r0l'); a.bcs('kk_rup'); a.bra16('redraw')
    a.label('kk_rup'); a.add_b_imm(1, 'r0l'); a.bra('kk_rset')
    a.label('kk_rdn'); a.cmp_b_imm(0, 'r0l'); a.beq16('redraw'); a.add_b_imm(0xFF, 'r0l')
    a.label('kk_rset'); a.mov_b_to_abs('r0l', KREL); a.bra16('redraw')
    a.label('kk_bank')                                              # bank 1-64 (loaded when a pad is hit)
    a.mov_b_from_abs(KBANK, 'r0l')
    a.cmp_w_imm(K_RIGHT, 5); a.bne('kk_bdn')
    a.add_b_imm(1, 'r0l'); a.cmp_b_imm(64, 'r0l'); a.bcs('kk_bset'); a.mov_b_imm(0, 'r0l'); a.bra('kk_bset')
    a.label('kk_bdn'); a.add_b_imm(0xFF, 'r0l'); a.cmp_b_imm(64, 'r0l'); a.bcs('kk_bset'); a.mov_b_imm(63, 'r0l')
    a.label('kk_bset'); a.mov_b_to_abs('r0l', KBANK); a.bra16('redraw')
    a.label('kk_pick')                                              # UP/DOWN: source pad
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_IDLE, 'r0l'); a.beq('kk_pk2')
    a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne16('redraw')
    a.label('kk_pk2')
    a.mov_b_from_abs(KSRC, 'r0l')
    a.cmp_w_imm(K_UP, 5); a.bne('kk_prev')
    a.label('kk_next'); a.add_b_imm(1, 'r0l'); a.bra('kk_wrap')
    a.label('kk_prev'); a.add_b_imm(0xFF, 'r0l')
    a.label('kk_wrap'); a.and_w_imm(0x000F, 0); a.mov_b_to_abs('r0l', KSRC); a.bra16('redraw')
    a.label('kk_exit')
    a.cmp_w_imm(K_EXIT, 5); a.bne16('done')
    a.mov_b_from_abs(KBSEL, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('kk_exit2')
    set_byte(KBSEL, 0); a.bra16('redraw')
    a.label('kk_exit2')
    a.bsr16('keys_exit')

    for P_ in MAC_PAGES:                                  # Mac pages: ENTER = submode menu; UP/DOWN pick, dial changes
        pid, tabs, TAB, CURV = P_['pid'], P_['tabs'], P_['tab'], P_['cur']
        L = lambda x, pid=pid: '%s_%s' % (pid, x)
        a.label('k_' + pid)
        a.mov_b_from_abs(KDMENU, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16(L('kpage'))
        a.mov_b_from_abs(KDMSEL, 'r0l')                   # ---- submode menu: UP/DOWN/dial pick, ENTER opens, EXIT back
        a.cmp_w_imm(K_UP, 5); a.beq(L('kmu')); a.cmp_w_imm(K_LEFT, 5); a.beq(L('kmu'))
        a.cmp_w_imm(K_DOWN, 5); a.beq(L('kmd')); a.cmp_w_imm(K_RIGHT, 5); a.beq(L('kmd'))
        a.cmp_w_imm(K_ENTER, 5); a.beq(L('kmok'))
        a.cmp_w_imm(K_EXIT, 5); a.bne16('done')
        set_byte(KDMENU, 0); a.bra16('k_other')           # v1.99b: EXIT on the tab list = home (one level up)
        a.label(L('kmu')); a.cmp_b_imm(0, 'r0l'); a.beq16('redraw'); a.add_b_imm(0xFF, 'r0l'); a.bra(L('kmst'))
        a.label(L('kmd')); a.cmp_b_imm(len(tabs) - 1, 'r0l'); a.bcc16('redraw'); a.add_b_imm(1, 'r0l')
        a.label(L('kmst')); a.mov_b_to_abs('r0l', KDMSEL); a.bra16('redraw')
        a.label(L('kmok')); a.mov_b_to_abs('r0l', TAB); set_byte(CURV, 0); set_byte(KDMENU, 0); a.bra16('redraw')
        a.label(L('kpage'))                               # ---- parameter page
        if P_.get('menu', True):                          # v1.99b: EXIT on a tab = back to the tab list
            a.cmp_w_imm(K_EXIT, 5); a.bne(L('knx'))
            a.mov_b_from_abs(TAB, 'r0l'); a.mov_b_to_abs('r0l', KDMSEL); set_byte(KDMENU, 1); a.bra16('redraw')
            a.label(L('knx'))
        a.cmp_w_imm(K_ENTER, 5); a.bne(L('kcus'))
        if P_.get('menu', True):
            a.mov_b_from_abs(TAB, 'r0l'); a.mov_b_to_abs('r0l', KDMSEL); set_byte(KDMENU, 1); a.bra16('redraw')
        else:                                             # no menu: ENTER flips the row's 0/1 value
            a.mov_b_from_abs(CURV, 'r0l')
            for i, (lbl, var, lo, hi, ap, disp) in enumerate(tabs[0][1]):
                if (lo, hi) != (0, 1) or ap in (None, 'ro'): continue
                nx = uniq('ket')
                a.cmp_b_imm(i, 'r0l'); a.bne(nx)
                a.mov_b_from_abs(var, 'r1l'); a.xor_b_imm(1, 'r1l'); a.mov_b_to_abs('r1l', var); a.bsr16(ap); a.bra16('redraw')
                a.label(nx)
            a.bra16('redraw')
        a.label(L('kcus'))
        customs = [(ti, it) for ti, (_, it) in enumerate(tabs) if isinstance(it, str)]
        if customs:                                       # own-body tabs: EXIT home, other keys to their handler
            a.mov_b_from_abs(TAB, 'r0l')
            for ti, cl in customs:
                nx = uniq('kct'); a.cmp_b_imm(ti, 'r0l'); a.bne(nx)
                a.cmp_w_imm(K_EXIT, 5); a.beq16('k_other'); a.bra16(cl + '_k')
                a.label(nx)
        a.label(L('kup')); a.cmp_w_imm(K_UP, 5); a.bne(L('kdn'))
        a.mov_b_from_abs(CURV, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('redraw'); a.add_b_imm(0xFF, 'r0l')
        a.mov_b_to_abs('r0l', CURV); a.bra16('redraw')
        a.label(L('kdn')); a.cmp_w_imm(K_DOWN, 5); a.bne16(L('kv'))
        a.mov_b_from_abs(TAB, 'r1l')
        for ti, (_, items) in enumerate(tabs):
            if isinstance(items, str): continue
            nx = uniq('kdt')
            a.cmp_b_imm(ti, 'r1l'); a.bne(nx); a.mov_b_imm(len(items) - 1, 'r1h'); a.bra16(L('kdmax'))
            a.label(nx)
        a.bra16('redraw')
        a.label(L('kdmax'))
        a.mov_b_from_abs(CURV, 'r0l'); a.cmp_b_rr('r1h', 'r0l'); a.bcc16('redraw'); a.add_b_imm(1, 'r0l')
        a.mov_b_to_abs('r0l', CURV); a.bra16('redraw')
        a.label(L('kv')); a.cmp_w_imm(K_LEFT, 5); a.beq(L('klr')); a.cmp_w_imm(K_RIGHT, 5); a.bne16('k_other')
        a.label(L('klr')); a.mov_b_from_abs(TAB, 'r1h'); a.mov_b_from_abs(CURV, 'r0l')
        for ti, (_, items) in enumerate(tabs):
            if isinstance(items, str): continue
            for i, (lbl, var, lo, hi, ap, disp) in enumerate(items):
                if ap == 'ro': continue                   # read-only row: falls through to redraw
                nx, dn, st = uniq('kdi'), uniq('kdd'), uniq('kds')
                a.cmp_b_imm(ti, 'r1h'); a.bne16(nx); a.cmp_b_imm(i, 'r0l'); a.bne16(nx)
                a.mov_b_from_abs(var, 'r1l')
                if hi - lo > 31:                          # wide range: the dial's speed is the step (keys: 1)
                    lo_ = uniq('kdl')
                    a.mov_b_from_abs(KSTEP, 'r0h')
                    a.cmp_w_imm(K_RIGHT, 5); a.bne(dn)
                    a.add_b_rr('r0h', 'r1l'); a.cmp_b_imm(hi + 1, 'r1l'); a.bcs(st); a.mov_b_imm(hi, 'r1l'); a.bra(st)
                    a.label(dn); a.sub_b_rr('r0h', 'r1l'); a.bcs(lo_); a.cmp_b_imm(lo, 'r1l'); a.bcc(st)
                    a.label(lo_); a.mov_b_imm(lo, 'r1l')
                else:
                    a.cmp_w_imm(K_RIGHT, 5); a.bne(dn)
                    a.cmp_b_imm(hi, 'r1l'); a.bcc16('redraw'); a.add_b_imm(1, 'r1l'); a.bra(st)
                    a.label(dn); a.cmp_b_imm(lo, 'r1l'); a.beq16('redraw'); a.add_b_imm(0xFF, 'r1l')
                a.label(st); a.mov_b_to_abs('r1l', var)
                if ap: a.bsr16(ap)
                a.bra16('redraw')
                a.label(nx)
        a.bra16('redraw')

    a.label('k_other')
    a.cmp_w_imm(K_EXIT, 5); a.bne16('done')
    a.mov_b_from_abs(PAGE, 'r0l'); a.add_b_imm(0xFF, 'r0l'); a.mov_b_to_abs('r0l', CUR)
    a.cmp_b_imm(P_LAB - 1, 'r0l'); a.bne('ko_home'); a.mov_b_from_abs(LTAB, 'r0l'); a.cmp_b_imm([t for t, _ in LAB_TABS].index('CARD'), 'r0l'); a.bne('ko_home')
    set_byte(CUR, [t for t, _ in TILES].index('card'))                                                  # v2.24: back on the CARD tile
    a.label('ko_home')
    set_byte(PAGE, P_HOME)

    a.label('redraw')
    a.bsr16('draw')
    a.label('done')
    a.pop_l(5); a.pop_l(6)
    a.rts()

    # ================= draw current page =================
    D = gfxlib.Draw(a, GMODE)
    def fill_r3(dx, dy, w, h):                           # rectangle at (r3l + dx, r3h + dy)
        a.mov_b_rr('r3l', 'r1l'); a.add_b_imm(dx, 'r1l'); a.mov_b_rr('r3h', 'r1h'); a.add_b_imm(dy, 'r1h')
        a.mov_b_imm(w, 'r2l'); a.mov_b_imm(h, 'r2h'); a.bsr16('gfx_fill')
    def select_text(var, lbls, x, y, font='font_57'):
        done = uniq('st')
        a.mov_b_from_abs(var, 'r0l')
        for i, l in enumerate(lbls[:-1]):
            nx = uniq('nx'); a.cmp_b_imm(i, 'r0l'); a.bne(nx); a.mov_l_imm(l, 3); a.bra(done); a.label(nx)
        a.mov_l_imm(lbls[-1], 3)
        a.label(done)
        a.mov_l_rr(3, 0); a.mov_b_imm(x, 'r1l'); a.mov_b_imm(y, 'r1h'); a.mov_l_imm(font, 2); a.bsr16('gfx_text')

    a.label('draw')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LOOP, 'r0l'); a.bne('dr_nolp'); a.jmp('lp_draw')   # (> 32 KB away)
    a.label('dr_nolp')
    a.push_l(2); a.push_l(3)
    a.bsr16('gfx_clear')
    a.mov_b_from_abs(PAGE, 'r0l')
    a.cmp_b_imm(P_MPC, 'r0l'); a.beq16('d_mpc')
    a.cmp_b_imm(P_KEYS, 'r0l'); a.beq16('d_keys')
    a.cmp_b_imm(P_KSET, 'r0l'); a.beq16('d_ks')
    a.cmp_b_imm(P_DDS, 'r0l'); a.beq16('d_dd')
    a.cmp_b_imm(P_ROUTE, 'r0l'); a.beq16('d_rt')
    a.cmp_b_imm(P_LAB, 'r0l'); a.beq16('d_lb')
    a.cmp_b_imm(P_MFX, 'r0l'); a.beq16('d_mf')
    a.cmp_b_imm(P_TUNE, 'r0l'); a.bne('dr_ntn'); a.jmp(tuner.DRAW)
    a.label('dr_ntn'); a.cmp_b_imm(P_LSET, 'r0l'); a.beq16('d_lo')
    # ---- HOME: 4 of the icon tiles; the view scrolls so the cursor's tile is always on screen ----
    a.mov_b_from_abs(CUR, 'r0l')
    for first in range(1, len(TILES) - 3): a.cmp_b_imm(3 + first, 'r0l'); a.beq16('dh_v%d' % first)
    for first in range(len(TILES) - 3):
        a.label('dh_v%d' % first)
        for i, (ic, label) in enumerate(TILES[first:first + 4]):
            D.bitmap(i * 32 + 8, 2, 'icon_' + ic)
            D.text(i * 32 + 16 - (4 * len(label) - 1) // 2, 22, 't_' + ic, 'font_tiny')
        if first + 4 < len(TILES): D.text(125, 12, 's_more', 'font_tiny')                 # more to the right
        a.mov_b_from_abs(CUR, 'r3l')
        if first: a.add_b_imm((-first) & 0xFF, 'r3l')
        a.bra16('dh_box')
    a.label('dh_box'); a.and_b_imm(3, 'r3l')
    for _ in range(5): a.shll_b('r3l')                   # x = CUR * 32
    a.mov_b_imm(0, 'r3h')
    fill_r3(1, 0, 30, 1); fill_r3(1, 31, 30, 1); fill_r3(1, 0, 1, 32); fill_r3(30, 0, 1, 32)
    D.mode(gfxlib.M_INV); fill_r3(2, 20, 28, 9); D.mode(gfxlib.M_SET)
    a.mov_b_from_abs(WARN, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('dw_on'); a.jmp('d_flush')   # (jmp: d_flush may be > 32 KB away)
    a.label('dw_on')
    D.text(112, 27, 's_ramwarn', 'font_tiny')
    a.jmp('d_flush')

    # ---- MPC page ----
    a.label('d_mpc')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_ARMED, 'r0l'); a.bne16('d_mpc_norm')
    D.fill(0, 0, 93, 9); D.mode(gfxlib.M_CLR); D.text(2, 1, 's_armed'); D.mode(gfxlib.M_SET)
    D.text(1, 13, 's_start'); select_text(TRIG_MODE, ['s_instant', 's_wait'], 37, 13)
    D.text(1, 27, 's_cancel', 'font_tiny')
    a.bra16('d_grid')
    a.label('d_mpc_norm')
    D.text(1, 1, 's_pad'); D.text(1, 9, 's_rec'); D.text(1, 17, 's_start')
    a.mov_b_from_abs(SMODE, 'r0l')                        # PAD row: the pad (CLASSIC) or what picks it
    a.cmp_b_imm(SM_NEXT, 'r0l'); a.bne('d_p_tap')
    D.text(37, 1, 's_nextfree'); a.bra16('d_rows')
    a.label('d_p_tap')
    a.cmp_b_imm(SM_CLASSIC, 'r0l'); a.beq('d_p_cls')
    D.text(37, 1, 's_youhit'); a.bra16('d_rows')
    a.label('d_p_cls')
    a.mov_b_from_abs(SELPAD, 'r0l'); a.cmp_b_imm(NO_PAD, 'r0l'); a.bne('d_p_num')
    D.text(37, 1, 's_nopad'); a.bra16('d_rows')
    a.label('d_p_num')
    a.bsr16('dec2')
    a.mov_b_to_abs('r0h', PADSTR); a.mov_b_to_abs('r0l', PADSTR + 1); set_byte(PADSTR + 2, 0)
    D.text(37, 1, PADSTR)
    a.mov_b_rr('r1l', 'r3l')                              # x after "05"
    a.mov_b_from_abs(SELPAD, 'r0l'); a.and_w_imm(0x000F, 0); a.jsr(PAD_USED)
    a.mov_b_rr('r3l', 'r1l'); a.mov_b_imm(1, 'r1h')
    a.mov_w_rr(0, 0); a.bne('d_p_used')
    D.text_at_r1('s_empty'); a.bra('d_rows')
    a.label('d_p_used'); D.text_at_r1('s_used')
    a.label('d_rows')
    select_text(SMODE, ['sm%d' % i for i in range(4)], 37, 9)
    select_text(TRIG_MODE, ['s_instant', 's_wait'], 37, 17)
    a.mov_b_from_abs(MCUR, 'r3h'); a.shll_b('r3h'); a.shll_b('r3h'); a.shll_b('r3h'); a.mov_b_imm(0, 'r3l')
    D.mode(gfxlib.M_INV); fill_r3(0, 0, 93, 9); D.mode(gfxlib.M_SET)       # selected row
    D.fill(0, 26, 13, 6); D.mode(gfxlib.M_CLR); D.text(1, 27, 't_mpc', 'font_tiny'); D.mode(gfxlib.M_SET)
    D.text(16, 27, 's_mpchelp', 'font_tiny')
    # ---- 4x4 pad map (pad 1 bottom left): filled = sample, outline = empty ----
    a.label('d_grid')
    for p in range(16):
        x, y = GRID_X + (p % 4) * 7, GRID_Y + (3 - p // 4) * 7
        emp, nx = uniq('pe'), uniq('pn')
        a.mov_w_imm(p, 0); a.jsr(PAD_USED); a.mov_w_rr(0, 0); a.beq(emp)
        D.fill(x, y, 6, 6); a.bra16(nx)
        a.label(emp); D.frame(x, y, 6, 6)
        a.label(nx)
    a.mov_b_from_abs(SELPAD, 'r0l'); a.cmp_b_imm(NO_PAD, 'r0l'); a.beq16('d_msg')
    a.and_b_imm(0x0F, 'r0l'); a.extu_w(0); a.add_b_rr('r0l', 'r0l'); a.extu_l(0)   # selected: frame + invert centre
    a.mov_l_imm('grid_xy', 3); a.add_l_rr(0, 3)
    a.mov_b_ldinc(3, 'r0l'); a.mov_b_ld(3, 'r3h'); a.mov_b_rr('r0l', 'r3l')
    fill_r3(-1 & 0xFF, -1 & 0xFF, 8, 1); fill_r3(-1 & 0xFF, 6, 8, 1); fill_r3(-1 & 0xFF, -1 & 0xFF, 1, 8); fill_r3(6, -1 & 0xFF, 1, 8)
    D.mode(gfxlib.M_INV); fill_r3(1, 1, 4, 4); D.mode(gfxlib.M_SET)
    # ---- message pop-ups ----
    a.label('d_msg')
    for k, (lbl, s) in enumerate(POPUPS[:3], 1):
        nx = uniq('pm')
        a.mov_b_from_abs(MSG, 'r0l'); a.cmp_b_imm(k, 'r0l'); a.bne16(nx)
        D.popup(lbl, len(s))
        a.label(nx)
    a.jmp('d_flush')

    # ---- KEYS page ----
    a.label('d_keys')
    D.text(1, 1, 's_keys')
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.beq16('dk_play')
    a.cmp_b_imm(KS_IDLE, 'r0l'); a.bne16('dk_rec')
    D.text(1, 11, 's_kbank'); D.text(49, 11, 's_kpad')                               # BANK nn PAD nn
    a.mov_b_from_abs(KBANK, 'r0l'); a.add_b_imm(1, 'r0l'); a.mov_l_imm(BANKSTR, 1); a.bsr16('fmt2')
    a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1); D.text(31, 11, BANKSTR)
    a.mov_b_from_abs(KSRC, 'r0l'); a.add_b_imm(1, 'r0l'); a.mov_l_imm(PADSTR, 1); a.bsr16('fmt2')
    a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1); D.text(73, 11, PADSTR)
    a.mov_b_from_abs(KBSEL, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('dk_bsel')
    D.text(1, 27, 's_khelp', 'font_tiny'); a.bra16('dk_grid')
    a.label('dk_bsel'); D.text(1, 27, 's_kbsel', 'font_tiny'); a.bra16('dk_grid')
    a.label('dk_rec'); D.text(1, 11, 's_ksamp'); D.text(1, 27, 's_kwait', 'font_tiny'); a.bra16('dk_grid')
    a.label('dk_play'); D.text(1, 27, 's_kphelp', 'font_tiny')
    a.mov_b_from_abs(KNOSMP, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('dk_src')
    D.text(1, 11, 's_ksynth'); a.bra16('dk_rel')                                     # v1.98: SYNTH ONLY
    a.label('dk_src'); D.text(1, 11, 's_kplay')
    a.mov_b_from_abs(KSRC, 'r0l'); a.bsr16('dec2')                                     # PLAY SRC nn
    a.mov_b_to_abs('r0h', PADSTR); a.mov_b_to_abs('r0l', PADSTR + 1); set_byte(PADSTR + 2, 0)
    D.text(55, 11, PADSTR)
    a.label('dk_rel')
    a.mov_b_from_abs(KREL, 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0)              # "PLAY REL 200MS"
    a.mov_l_imm('rel_ms', 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 0)
    a.mov_l_imm(KRELSTR, 1); a.bsr16('fmt_u')
    for ch in 'MS': a.mov_b_imm(ord(ch), 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    D.text(1, 20, 's_krel', 'font_tiny'); D.text(17, 20, KRELSTR, 'font_tiny')       # REL 200MS
    a.bra16('dk_map')
    a.label('dk_grid')
    # DSP monitor line (tiny): "S<state> R<fx route> <readback 0..3>" - the first hardware test reads this off the screen
    def kputc(ch): a.mov_b_imm(ord(ch), 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    a.mov_l_imm(KDIAG, 1)
    kputc('S'); a.mov_b_from_abs(KSTATE, 'r0l'); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    kputc(' '); kputc('R'); a.mov_b_from_abs(FX_ROUTE_CODE, 'r0l'); a.bsr16('hex2')
    for k in range(4):
        kputc(' '); a.mov_b_from_abs(DSP_READBACK + k, 'r0l'); a.bsr16('hex2')
    a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    D.text(1, 20, KDIAG, 'font_tiny')
    a.label('dk_map')                                     # 4x4 map: filled = a voice plays that pad / the source
    for p in range(16):
        x, y = GRID_X + (p % 4) * 7, GRID_Y + (3 - p // 4) * 7
        on, nx = uniq('ko'), uniq('kn')
        a.mov_w_imm(p, 0); a.bsr16('keys_pad_on'); a.mov_w_rr(0, 0); a.bne(on)
        D.frame(x, y, 6, 6); a.bra16(nx)
        a.label(on); D.fill(x, y, 6, 6)
        a.label(nx)
    a.jmp('d_flush')

    # (S-EDIT is a Mac page since v1.91; these row helpers are shared)
    def row_put(text):
        for ch in text: a.mov_b_imm(ord(ch), 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    def row_num_word(table, idx_var):                    # decimal of table[idx_var] (16-bit words)
        a.mov_b_from_abs(idx_var, 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0)
        a.mov_l_imm(table, 2); a.add_l_rr(0, 2); a.mov_w_ld(2, 0); a.bsr16('fmt_u')
    def row_end(x, y): a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1); D.text(x, y, KROW, 'font_tiny')

    # ---- Mac pages (DDS-DSP, ROUTING): Classic Mac style window, list, submode menu ----
    def dval(var): a.mov_b_from_abs(var, 'r0l'); a.extu_w(0); a.bsr16('fmt_u')
    def doct():
        neg, zero, out = uniq('dn'), uniq('dz'), uniq('de')
        a.mov_b_from_abs(KOCT, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq(zero); a.bcs(neg)
        a.add_b_imm(0xFE, 'r0l'); a.mov_b_imm(ord('+'), 'r2l'); a.bra(out)
        a.label(neg); a.mov_b_rr('r0l', 'r2h'); a.mov_b_imm(2, 'r0l'); a.sub_b_rr('r2h', 'r0l'); a.mov_b_imm(ord('-'), 'r2l')
        a.label(out); a.mov_b_st('r2l', 1); a.adds1(1)
        a.label(zero); a.add_b_imm(ord('0'), 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    def dshow(var, disp):
        if disp[0] == 'n': dval(var)
        elif disp[0] == 'oct': doct()
        elif disp[0] == 't': row_num_word(disp[1], var); row_put(disp[2])
        elif disp[0] == 's':                                    # a name: table of string pointers, ? when out of range
            ok, end = uniq('dso'), uniq('dse')
            a.mov_b_from_abs(var, 'r0l'); a.cmp_b_imm(disp[2], 'r0l'); a.bcs(ok); row_put('?'); a.bra16(end)
            a.label(ok); a.extu_w(0); a.extu_l(0); a.shll_l2(0); a.mov_l_imm(disp[1], 2); a.add_l_rr(0, 2)
            a.mov_l_ind(2, 2); a.bsr16('row_str')
            a.label(end)
        elif disp[0] == 'cap':                                  # long sectors @var -> MB (>> 11)
            a.push_l(2); a.mov_l_from_abs(var, 2)
            for _ in range(5): a.shlr_l2(2)
            a.shlr_l(2); a.mov_w_rr(2, 0); a.pop_l(2); a.bsr16('fmt_u'); row_put('MB')
        elif disp[0] == 'hxw':                                  # a word as 4 hex digits
            for k in range(4):
                d_ = uniq('dhx')
                a.mov_b_from_abs(var + k // 2, 'r0l')
                if k & 1: a.and_b_imm(0x0F, 'r0l')
                else:
                    for _ in range(4): a.shlr_b('r0l')
                a.cmp_b_imm(10, 'r0l'); a.bcs(d_); a.add_b_imm(7, 'r0l')
                a.label(d_); a.add_b_imm(ord('0'), 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
        elif disp[0] == 'n7': a.mov_b_from_abs(var, 'r0l'); a.and_b_imm(0x7F, 'r0l'); a.extu_w(0); a.bsr16('fmt_u')
        elif disp[0] == 'sgn':                                  # v2.0 (MFX lane): byte - offset, signed, + unit
            ng_, en_ = uniq('dsn'), uniq('dsg')
            a.mov_b_from_abs(var, 'r0l'); a.cmp_b_imm(disp[1], 'r0l'); a.bcs(ng_)
            a.add_b_imm(-disp[1] & 0xFF, 'r0l'); a.extu_w(0); a.bsr16('fmt_u'); a.bra(en_)
            a.label(ng_); row_put('-')
            a.mov_b_from_abs(var, 'r0h'); a.mov_b_imm(disp[1], 'r0l'); a.sub_b_rr('r0h', 'r0l'); a.extu_w(0); a.bsr16('fmt_u')
            a.label(en_); row_put(disp[2])
        elif disp[0] == 'dyn':                                  # the display depends on a TYPE variable
            end = uniq('dye')
            for t_, d_ in enumerate(disp[2]):
                nx_ = uniq('dyn')
                a.mov_b_from_abs(disp[1], 'r0l'); a.cmp_b_imm(t_, 'r0l'); a.bne16(nx_)
                dshow(var, d_); a.bra16(end)
                a.label(nx_)
            a.label(end)
        elif disp[0] == 'cut':                                  # knob A: OFF at 127, else the cutoff in Hz
            o_, e_ = uniq('dco'), uniq('dce')
            a.mov_b_from_abs(var, 'r0l'); a.cmp_b_imm(127, 'r0l'); a.bcc(o_)
            row_num_word('cut_hz', var); row_put('HZ'); a.bra(e_)
            a.label(o_); row_put('OFF')
            a.label(e_)
        elif disp[0] == 'pan':                                  # 0..127: L64 .. C .. R63
            l_, c_, e_ = uniq('dpl'), uniq('dpc'), uniq('dpe')
            a.mov_b_from_abs(var, 'r2h'); a.cmp_b_imm(64, 'r2h'); a.beq(c_); a.bcs(l_)
            row_put('R'); a.mov_b_rr('r2h', 'r0l'); a.add_b_imm(0xC0, 'r0l'); a.extu_w(0); a.bsr16('fmt_u'); a.bra(e_)
            a.label(l_); row_put('L'); a.mov_b_imm(64, 'r0l'); a.sub_b_rr('r2h', 'r0l'); a.extu_w(0); a.bsr16('fmt_u')
            a.bra(e_)
            a.label(c_); row_put('C')
            a.label(e_)
        else:                                                   # 'o': OFF at 0
            off, end = uniq('ddo'), uniq('dde')
            a.mov_b_from_abs(var, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16(off)
            row_num_word(disp[1], var); row_put(disp[2]); a.bra16(end)
            a.label(off); row_put('OFF')
            a.label(end)
    def scroll_bar(table, n):                               # boxed track + thumb (y from table[KDTOP])
        D.frame(123, 8, 5, 24)
        a.mov_b_from_abs(KDTOP, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(table, 1); a.add_l_rr(0, 1)
        a.mov_b_ld(1, 'r1h'); a.mov_b_imm(124, 'r1l'); a.mov_b_imm(3, 'r2l'); a.mov_b_imm(sb_thumb(n), 'r2h')
        a.bsr16('gfx_fill')
    def mac_window(title, nchars, status=None, nstat=0):    # v1.99 Rosetta style (D-70 / HR-GP5): black title tab
        w = 4 * nchars + 3                                  # left, a rule along the top row, status text right
        D.text(2, 1, title, 'font_tiny'); D.fill(0, 0, w, 7, gfxlib.M_INV)
        D.fill(w, 6, 128 - w, 1)
        if status: D.text(128 - 4 * nstat, 1, status, 'font_tiny')
    def set_top(cur, n):                                    # KDTOP = first row shown (cursor kept in the middle)
        z, ok = uniq('dtz'), uniq('dto')
        a.mov_b_from_abs(cur, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq(z); a.add_b_imm(0xFF, 'r0l')
        a.label(z)
        if n > 3: a.cmp_b_imm(n - 2, 'r0l'); a.bcs(ok); a.mov_b_imm(n - 3, 'r0l')
        else: a.mov_b_imm(0, 'r0l')
        a.label(ok); a.mov_b_to_abs('r0l', KDTOP)
    def row_y(i, skip):                                     # row i visible? KDY = its y, else -> skip
        a.mov_b_from_abs(KDTOP, 'r0l'); a.mov_b_imm(i, 'r1l'); a.sub_b_rr('r0l', 'r1l')
        a.cmp_b_imm(3, 'r1l'); a.bcc16(skip)
        a.mov_b_rr('r1l', 'r0l'); a.shll_b('r0l'); a.shll_b('r0l'); a.shll_b('r0l')   # rows 8 px apart from y 9
        a.add_b_imm(9, 'r0l'); a.mov_b_to_abs('r0l', KDY)
    WORDS = {}                                              # v2.43: a value in words = a routine of its own (writes at er1), the touch screen asks for it, too
    def words_of(var, disp): return WORDS.setdefault(repr((var, disp)), ('w_%d' % len(WORDS), var, disp))[0]
    for P_ in MAC_PAGES:
        pid, tabs, TAB, CURV = P_['pid'], P_['tabs'], P_['tab'], P_['cur']
        a.label('d_' + pid)
        a.mov_b_from_abs(KDMENU, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16(pid + '_dpage')
        mac_window('s_%snm' % pid, len(P_['name']), 's_vtag', len('V' + VER_TXT))   # ---- submode menu
        set_top(KDMSEL, len(tabs))
        for ti in range(len(tabs)):
            sk = uniq('dms')
            row_y(ti, sk)
            a.mov_b_imm(2, 'r1l'); a.mov_b_from_abs(KDY, 'r1h'); D.text_at_r1('s_%sd%d' % (pid, ti), 'font_tiny')   # full name
            a.mov_b_imm(118, 'r1l'); a.mov_b_from_abs(KDY, 'r1h'); D.text_at_r1('s_gt', 'font_tiny')   # enterable: arrow
            a.mov_b_from_abs(KDMSEL, 'r0l'); a.cmp_b_imm(ti, 'r0l'); a.bne16(sk)
            a.bsr16('dd_rinv')
            a.label(sk)
        if len(tabs) > 3: scroll_bar('%s_sbm' % pid, len(tabs))
        a.jmp('d_flush')
        a.label(pid + '_dpage')                           # ---- parameter page of the current submode
        for ti, (desc, items) in enumerate(tabs):
            nt = uniq('ddn')
            nit = len(items)
            a.mov_b_from_abs(TAB, 'r0l'); a.cmp_b_imm(ti, 'r0l'); a.bne16(nt)
            mac_window('s_%sd%d' % (pid, ti), len(desc), 's_%snm' % pid, len(P_['name']))   # tab = submode, page right
            if isinstance(items, str):
                a.bsr16(items + '_d'); a.jmp('d_flush'); a.label(nt); continue
            set_top(CURV, nit)
            for i, (lbl, var, lo, hi, ap, disp) in enumerate(items):
                sk = uniq('dvs')
                row_y(i, sk)
                if isinstance(lbl, tuple):                # ('dyn', TYPE variable, [label per value])
                    le_ = uniq('dle')
                    for t_ in range(len(lbl[2])):
                        nx_ = uniq('dln')
                        a.mov_b_from_abs(lbl[1], 'r0l'); a.cmp_b_imm(t_, 'r0l'); a.bne16(nx_)
                        a.mov_b_imm(2, 'r1l'); a.mov_b_from_abs(KDY, 'r1h')
                        D.text_at_r1('s_%si%d_%d_%d' % (pid, ti, i, t_), 'font_tiny'); a.bra16(le_)
                        a.label(nx_)
                    a.label(le_)
                else:
                    a.mov_b_imm(2, 'r1l'); a.mov_b_from_abs(KDY, 'r1h'); D.text_at_r1('s_%si%d_%d' % (pid, ti, i), 'font_tiny')
                a.mov_l_imm(KROW, 1); a.bsr16(words_of(var, disp)); a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
                a.bsr16('dd_rval')
                a.mov_b_from_abs(CURV, 'r0l'); a.cmp_b_imm(i, 'r0l'); a.bne16(sk)
                a.bsr16('dd_rinv')
                a.label(sk)
            if nit > 3: scroll_bar('%s_sb%d' % (pid, ti), nit)
            a.jmp('d_flush')
            a.label(nt)
        a.jmp('d_flush')
    for lbl_, var_, disp_ in list(WORDS.values()): a.label(lbl_); dshow(var_, disp_); a.rts()
    a.label('dd_rval')                                      # KROW right-aligned (ends at x 121) on row KDY
    a.mov_l_imm(KROW, 3); a.mov_b_imm(0, 'r2l')
    a.label('ddr_n'); a.mov_b_ldinc(3, 'r0l'); a.beq('ddr_e'); a.inc_b('r2l'); a.bra('ddr_n')
    a.label('ddr_e'); a.shll_b('r2l'); a.shll_b('r2l'); a.mov_b_imm(123, 'r1l'); a.sub_b_rr('r2l', 'r1l')
    a.mov_b_from_abs(KDY, 'r1h'); D.text_at_r1(KROW, 'font_tiny'); a.rts()
    a.label('dd_rinv')                                      # selection bar on row KDY
    D.mode(gfxlib.M_INV)
    a.mov_b_imm(0, 'r1l'); a.mov_b_from_abs(KDY, 'r1h'); a.add_b_imm(0xFF, 'r1h'); a.mov_b_imm(122, 'r2l'); a.mov_b_imm(7, 'r2h')
    a.bsr16('gfx_fill'); D.mode(gfxlib.M_SET); a.rts()

    a.label('d_flush')
    for k in range(4, len(POPUPS) + 1):                   # bank and disk messages: over whatever page is open
        nx = uniq('pf'); a.mov_b_from_abs(MSG, 'r0l'); a.cmp_b_imm(k, 'r0l'); a.bne16(nx)
        D.popup(POPUPS[k - 1][0], len(POPUPS[k - 1][1])); a.label(nx)
    a.bsr16('gfx_flush')
    a.pop_l(3); a.pop_l(2)
    a.rts()

    # pad index r0l (0-15) -> 1-based decimal: r0h = tens char, r0l = ones char
    a.label('dec2')
    a.add_b_imm(1, 'r0l')
    a.cmp_b_imm(10, 'r0l'); a.bcs('dec2_lo')
    a.add_b_imm(0x100 - 10, 'r0l'); a.mov_b_imm(ord('1'), 'r0h'); a.bra('dec2_o')
    a.label('dec2_lo'); a.mov_b_imm(ord('0'), 'r0h')
    a.label('dec2_o'); a.add_b_imm(ord('0'), 'r0l')
    a.rts()

    # ================= KEYS: the pads play one sample held in DSP1's delay RAM (DSP program: keysdsp.py) ========
    def coef_val(name, c): return keysdsp.coef_value(DSP_PROG, DSP_PARAMS, name, c)
    T_SHSEL = keysdsp.shsel(DSP_PROG, DSP_PARAMS, 'v0_t')
    O_SHSEL = keysdsp.shsel(DSP_PROG, DSP_PARAMS, 'v0_o2a')
    MXS_SHSEL = keysdsp.shsel(DSP_PROG, DSP_PARAMS, 'v0_mxs')
    def dsp_voice_level(v):                    # voice v: level target coefficient := VLVL[v] (x tremolo, v1.92)
        a.mov_b_from_abs(VLVL + v, 'r0l'); a.bsr16('trem_scale')                       # r0h = 2 * level * TREMF / 64
        a.mov_b_imm(T_SHSEL, 'r0l'); a.mov_w_rr(0, 8)
        a.mov_w_imm(dsp_addr('v%d_t' % v), 0); a.jsr('own_coef')
    def ramp_steps(var, inc_table, idx_var, skip):     # elapsed / period steps, so a slow pass (a draw) doesn't slow the ramp
        a.mov_w_rr(2, 2); a.beq16(skip)                                                # period 0: no ramp
        k_since(var); a.cmp_l_rr(2, 0); a.bcs16(skip)
        a.divxu_w(2, 0)                                                                # r0 = steps, e0 = remainder
        a.mov_w_rr(8, 1); a.extu_l(1); a.push_l(0)
        a.jsr('now_ms0'); a.sub_l(1, 0); a.mov_l_to_abs(0, var); a.pop_l(0)  # var = now - remainder
        a.cmp_w_imm(48, 0); a.bcs(skip + '_c1'); a.mov_w_imm(48, 0)
        a.label(skip + '_c1')
        if inc_table:
            a.mov_b_from_abs(idx_var, 'r1l'); a.extu_w(1); a.extu_l(1); a.mov_l_imm(inc_table, 2); a.add_l_rr(1, 2)
            a.mov_b_ld(2, 'r1l'); a.mulxu_b('r1l', 0)                                  # r0 = steps * inc
            a.cmp_w_imm(48, 0); a.bcs(skip + '_c2'); a.mov_w_imm(48, 0)
            a.label(skip + '_c2')
        a.mov_b_rr('r0l', 'r2l')
    def vptr(base, stride=1):                  # er1 = base + stride * voice   (er6 = voice, zero-extended)
        a.mov_l_rr(6, 1)
        if stride >= 2: a.add_l_rr(1, 1)
        if stride == 4: a.add_l_rr(1, 1)
        a.add_l_imm(base, 1)
    def ld_b(base, reg): vptr(base); a.mov_b_ld(1, reg)
    def st_b(reg, base): vptr(base); a.mov_b_st(reg, 1)
    def ld_w(base, n): vptr(base, 2); a.mov_w_ld(1, n)
    def st_w(n, base): vptr(base, 2); a.mov_w_st(n, 1)
    def ld_l(base, n): vptr(base, 4); a.mov_l_ld_disp(0, 1, n)
    def st_l(n, base): vptr(base, 4); a.mov_l_st(n, 1)
    def vlevel_r6():                           # level coefficient of voice r6l := VLVL[voice]
        ld_b(VLVL, 'r0h'); a.add_b_rr('r0h', 'r0h'); a.mov_b_imm(T_SHSEL, 'r0l'); a.mov_w_rr(0, 8); dsp_voice_coef('t')
    def dsp_coef_tab(name, table):             # coefficient of <name> := table[er4] (byte)
        a.mov_l_imm(table, 1); a.add_l_rr(4, 1); a.mov_b_ld(1, 'r0h')
        a.mov_b_imm(keysdsp.shsel(DSP_PROG, DSP_PARAMS, name), 'r0l'); a.mov_w_rr(0, 8)
        a.mov_w_imm(dsp_addr(name), 0); a.jsr('own_coef')
    def dsp_coef(name, c):                     # 0x108936: r0 = word address (chip 1), e0 = coef << 8 | shift sel
        a.mov_w_imm(coef_val(name, c), 8); a.mov_w_imm(dsp_addr(name), 0); a.jsr('own_coef')
    def dsp_eram(name, mode, imm=0):           # 0x108B64: r0 = word address, er1 = packed mode + offset
        a.mov_l_imm(keysdsp.host_image_eram(mode, imm), 1); a.mov_w_imm(dsp_addr(name), 0); a.jsr('own_eram')
    def dsp_voice_coef(tab, c=None):           # voice in r6l: r0 = kt_<tab>[v]; e0 = c, or already set; write
        a.mov_b_rr('r6l', 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_rr(1, 1)         # er1 = 2 * voice
        a.mov_l_imm('kt_' + tab, 2); a.add_l_rr(1, 2); a.mov_w_ld(2, 0)              # r0 = table[v] (e0 untouched)
        if c is not None: a.mov_w_imm(coef_val('v0_' + tab, c), 8)
        a.jsr('own_coef')
    def wait_ms(ms):
        lp = uniq('wt')
        a.jsr('now_ms1'); a.add_l_imm(ms, 1)
        a.label(lp); a.jsr('now_ms0'); a.cmp_l_rr(1, 0); a.bcs(lp)
    def k_since(var): a.jsr('now_ms0'); a.mov_l_from_abs(var, 1); a.sub_l(1, 0)
    def on_keys_page(lbl_no):                  # branch to lbl_no unless the KEYS page is on screen
        a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_KEYS, 'r0l'); a.bne16(lbl_no)
        a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne16(lbl_no)
    def voices_silent():
        for v in range(NV): dsp_coef('v%d_t' % v, 0); set_byte(VSTATE + v, 0); set_byte(VPAD + v, 0xFF); set_byte(VXF + v, 0)

    a.label('keys_enter')                      # KEYS page opened: our program in DSP1, the master through the FX
    a.jsr(tuner.OFF)                           # (SYSTEM pressed on the tuner page)
    a.mov_w_from_abs(FX_CUR, 0); a.cmp_w_imm(0xFFFF, 0); a.beq('ke_ours')           # stock FX reloaded meanwhile?
    set_byte(KLOADED, 0); set_byte(KSTATE, KS_IDLE)                                  # then our program + sample are gone
    a.label('ke_ours')
    set_byte(KACTIVE, 1)
    a.bsr16('vu_release'); a.bsr16('bl_stop'); a.bsr16('pads_take')                  # pad LEDs show the held keys
    a.mov_b_from_abs(KLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('ke_loaded')
    set_byte(KSTATE, KS_IDLE)                                                        # v2.28: MFX / VOICE used the delay RAM: pick again
    a.bsr16('keys_load')
    a.label('ke_loaded')
    a.bsr16('keys_bank_sync')
    a.bsr16('keys_route_on')
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.beq('ke_out')     # a sample is loaded: keep it
    set_byte(KSTATE, KS_IDLE)
    dsp_coef('thru_l', THRU); dsp_coef('thru_r', THRU)                               # hear the pads meanwhile
    a.mov_b_from_abs(KMXS, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('ke_out')
    a.bsr16('keys_synth_only')                                                       # v1.98: SAMPLE 0 = play at once
    a.label('ke_out')
    a.mov_b_imm(0xFF, 'r0l')
    for i in range(3): a.mov_b_to_abs('r0l', KNOB + i)                              # knobs: apply all on the next poll
    a.mov_l_imm(0, 0); a.mov_l_to_abs(0, KNOB_T)
    a.bset_abs(0, KGATE)                                                             # from now Roland can't write DSP1
    a.rts()

    a.label('keys_load')                       # mute, swap the DSP1 algorithm for ours, set it up, unmute
    for w in FX_MUTE_WORDS: a.mov_w_imm(0xF800, 8); a.mov_w_imm(0x1000 | (w << 2), 0); a.jsr('own_coef')
    wait_ms(15)
    a.mov_l_imm(DSP_BASE, 0); a.push_l(0)
    a.mov_w_imm(0x300 - 0x3C, 1); a.mov_w_imm(0x3C, 8); a.mov_w_imm(1, 0); a.jsr('own_load'); a.adds4(7)
    a.mov_b_imm(0, 'r0l')
    for v in range(NV): a.mov_b_to_abs('r0l', VMUTE + v)                             # fresh program: nothing muted
    for v in range(NV): a.mov_b_to_abs('r0l', VLAS + v)                              # (and no LA fades)
    a.bsr16('dds_apply')                                                             # and the DDS-DSP settings
    a.bsr16('mfx_eram_clear')                                                       # (MFX's groups would collide)
    for v in range(NV): dsp_eram('v%d_rdA' % v, 0x18, 0); dsp_eram('v%d_rdB' % v, 0x18, 2)
    dsp_eram('rec_w0', 0); dsp_eram('rec_w1', 0)
    for v in range(NV): dsp_coef('v%d_t' % v, 0); dsp_coef('v%d_g' % v, 64)
    dsp_coef('age_g', 64); dsp_coef('rec_l', 32); dsp_coef('rec_r', 32); dsp_coef('thru_l', 0); dsp_coef('thru_r', 0)
    a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, FX_CUR)         # the stock FX engine must reload its algorithm later
    for w in FX_MUTE_WORDS: a.mov_w_imm(0x0100, 8); a.mov_w_imm(0x1000 | (w << 2), 0); a.jsr('own_coef')
    a.bsr16('keys_rev_apply')                                                       # direction, after a (re)load
    set_byte(KLOADED, 1); set_byte(MLOADED, 0); set_byte(FLOADED, 0)                # (MFX's program is gone)
    a.rts()

    a.label('keys_route_on')                   # FX insert point -> master (0x0C) through the OS mixer routine
    a.mov_b_from_abs(FX_ROUTE_CODE, 'r0l'); a.cmp_b_imm(0x0C, 'r0l'); a.beq('kr_done')
    a.mov_b_to_abs('r0l', KROUTE)
    a.mov_w_imm(0x0C, 1); a.mov_w_imm(0, 8); a.mov_w_imm(7, 0); a.jsr(MIXER_PARAM)
    set_byte(FX_ROUTE_CODE, 0x0C)
    a.label('kr_done'); a.rts()
    a.label('keys_route_off')
    a.mov_b_from_abs(KROUTE, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('kro_done')
    a.mov_b_rr('r0l', 'r1l'); a.mov_b_imm(0, 'r1h'); a.mov_w_imm(0, 8); a.mov_w_imm(7, 0); a.jsr(MIXER_PARAM)
    a.mov_b_from_abs(KROUTE, 'r0l'); a.mov_b_to_abs('r0l', FX_ROUTE_CODE); set_byte(KROUTE, 0xFF)
    a.label('kro_done'); a.rts()

    a.label('keys_guard')                      # every idle pass: KEYS active <=> the KEYS or EDIT page is shown
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_KEYS, 'r0l'); a.beq('kg_on'); a.cmp_b_imm(P_KSET, 'r0l'); a.beq('kg_on')
    a.cmp_b_imm(P_DDS, 'r0l'); a.bne('kg_off')
    a.label('kg_on')
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('kg_out')
    a.bsr16('keys_enter'); a.bsr16('draw'); a.rts()                                 # back from a stock screen
    a.label('keys_guard_off')
    a.label('kg_off')
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('kg_out')
    a.bsr16('keys_exit')                                                             # left by SONG/SAMPLE/... not EXIT
    a.label('kg_out'); a.rts()

    a.label('keys_exit')                       # leaving the page: voices off, recording off, routing back
    a.bclr_abs(0, KGATE); set_byte(KACTIVE, 0); set_byte(KBSEL, 0)
    set_byte(AN, 0); set_byte(ACUR, 0xFF)                                            # the ARP forgets its notes
    set_byte(MV, 0xFF); set_byte(MHN, 0); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, GOFF)   # and MONO its
    a.bsr16('pads_give')                                                             # the stock's pad LEDs back
    voices_silent()
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_IDLE, 'r0l'); a.beq('kx_r'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.beq('kx_r')
    a.bsr16('keys_rec_stop'); set_byte(KSTATE, KS_IDLE)
    a.label('kx_r')
    dsp_coef('thru_l', 0); dsp_coef('thru_r', 0)
    a.bsr16('keys_route_off')
    a.mov_b_from_abs(MWR, 'r0l'); a.mov_b_to_abs('r0l', MRD)                        # drop queued MIDI notes
    a.rts()

    a.label('keys_pick')                       # SHIFT+EXIT in PLAY: voices off, back to IDLE (pads pick, ENTER samples)
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne16('kpk_out')
    voices_silent()
    a.mov_b_from_abs(MWR, 'r0l'); a.mov_b_to_abs('r0l', MRD)
    set_byte(KSTATE, KS_IDLE)
    dsp_coef('thru_l', THRU); dsp_coef('thru_r', THRU)                               # hear the pads while picking
    a.bsr16('keys_bank_sync')
    a.label('kpk_out'); a.rts()
    a.label('keys_osc_note')                   # voice r6l, key r4l: both oscillators' pitch fields (OCT, DETUNE)
    a.push_l(1); a.push_l(2); a.push_l(5)
    a.mov_b_from_abs(KOCT, 'r0l'); a.mov_b_imm(12, 'r1l'); a.mulxu_b('r1l', 0)                 # r0 = 12 * OCT
    a.mov_b_rr('r4l', 'r1l'); a.extu_w(1); a.add_w_rr(1, 0)                                   # + key = MIDI - 12
    for _ in range(4): a.add_w_rr(0, 0)                                                       # x16 (1/16 semitones)
    a.bsr16('pitch_off'); a.add_w_rr(1, 0); a.bpl('kon_p'); a.mov_w_imm(0, 0)        # + vibrato / glide / unison
    a.label('kon_p'); a.cmp_w_imm(len(OSC_TAB) // 3 - 16, 0); a.bcs('kon_c'); a.mov_w_imm(len(OSC_TAB) // 3 - 16, 0)
    a.label('kon_c')
    a.extu_l(0); a.mov_l_rr(0, 5); a.add_l_rr(5, 5); a.add_l_rr(0, 5)                         # er5 = index * 3
    a.mov_l_imm('osc_tab', 1); a.add_l_rr(1, 5)
    for k, tab in enumerate(('o2a', 'o1a', 'o0a')):
        a.mov_b_ld_disp(k, 5, 'r0h'); a.mov_b_imm(O_SHSEL, 'r0l'); a.mov_w_rr(0, 8); dsp_voice_coef(tab)
    a.mov_b_from_abs(KDET, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 1); a.add_l_rr(1, 1); a.add_l_rr(0, 1)
    a.add_l_rr(1, 5)                                                                          # + 3 * DETUNE
    for k, tab in enumerate(('o2b', 'o1b', 'o0b')):
        a.mov_b_ld_disp(k, 5, 'r0h'); a.mov_b_imm(O_SHSEL, 'r0l'); a.mov_w_rr(0, 8); dsp_voice_coef(tab)
    a.pop_l(5); a.pop_l(2); a.pop_l(1); a.rts()
    for i, (var, lo, hi, nm, kind) in enumerate(DDS_UI):    # DDS-DSP value -> that field in all 8 voices
        if not nm: continue
        a.label('dds_ap%d' % i)
        a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('dds_go%d' % i); a.rts()   # only while KEYS owns DSP1
        a.label('dds_go%d' % i)
        if nm == 'mxs':                        # v1.98: SAMPLE above 0 without a source sample -> pick a pad first
            nn = uniq('dns')
            a.mov_b_from_abs(KNOSMP, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq(nn)
            a.mov_b_from_abs(KMXS, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq(nn)
            a.bra16('keys_need_src')
            a.label(nn)
        sh = keysdsp.shsel(DSP_PROG, DSP_PARAMS, 'v0_' + nm)
        for v in range(NV):
            sk = uniq('dsk')
            if nm == 'mxs': a.mov_b_from_abs(VLAS + v, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16(sk)   # LA owns it now
            a.mov_b_from_abs(var, 'r0h')
            if kind == 'lvl': a.shll_b('r0h'); a.shll_b('r0h')
            else:
                for _ in range(4): a.shll_b('r0h')
                a.xor_b_imm(0x80, 'r0h')
            a.mov_b_imm(sh, 'r0l'); a.mov_w_rr(0, 8); a.mov_w_imm(dsp_addr('v%d_%s' % (v, nm)), 0); a.jsr('own_coef')
            a.label(sk)
        a.rts()
    a.label('dds_apply')
    for i, (var, lo, hi, nm, kind) in enumerate(DDS_UI):
        if nm: a.bsr16('dds_ap%d' % i)
    a.rts()
    a.label('keys_bankkey')                    # PAD BANK on KEYS / S-EDIT: playing -> back to picking; picking: the next pad
    a.push_l(4); a.push_l(5); a.push_l(6)      # picks the bank (1-16 of the current 16), PAD BANK again = next 16
    set_byte(PAGE, P_KEYS)
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne('kbk_idle')
    a.bsr16('keys_pick'); set_byte(KBSEL, 1); a.bra16('kbk_draw')
    a.label('kbk_idle'); a.cmp_b_imm(KS_IDLE, 'r0l'); a.bne16('kbk_draw')
    a.mov_b_from_abs(KBSEL, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('kbk_grp')
    set_byte(KBSEL, 1); a.bra16('kbk_draw')
    a.label('kbk_grp'); a.mov_b_from_abs(KBANK, 'r0l'); a.add_b_imm(16, 'r0l'); a.and_b_imm(63, 'r0l')
    a.mov_b_to_abs('r0l', KBANK)
    a.label('kbk_draw'); a.bsr16('draw')
    a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()
    a.label('keys_bank_sync')                  # KBANK := current bank (0 if none loaded)
    a.mov_b_from_abs(CUR_BANK, 'r0l'); a.cmp_b_imm(64, 'r0l'); a.bcs('kbs_ok'); a.mov_b_imm(0, 'r0l')
    a.label('kbs_ok'); a.mov_b_to_abs('r0l', KBANK); a.rts()

    for addr, orig, gl, kind in GATES:         # Roland's DSP writers start here (patched entry: jmp gate_x)
        go = uniq('gg')
        if kind == 'adr': a.label(gl); a.btst_imm(4, 'r0h'); a.beq(go)               # chip 0 (r0 bit 12 clear): pass
        else: a.label(gl); a.mov_w_rr(0, 0); a.beq(go)                               # loader: r0 = chip
        dr = uniq('gd')
        a.btst_abs(0, KGATE); a.bne(dr); a.btst_abs(2, KGATE); a.bne(dr); a.btst_abs(1, KGATE); a.beq(go)             # bit 0 KEYS, bit 1 MFX, bit 2 tuner
        a.label(dr); a.rts()                                                         # ours own DSP1: drop it
        a.label(go); a.raw(bytes.fromhex(orig)); a.jmp(addr + 4)
    for gl, addr, orig in (('own_coef', 0x108936, '01206df4'), ('own_eram', 0x108B64, '01106df2'),
                           ('own_load', 0x1096D2, '01106df2')):
        a.label(gl); a.raw(bytes.fromhex(orig)); a.jmp(addr + 4)                    # ours: straight in

    a.label('keys_loop_setup')                 # loop region from the take length L = KREC_MS:
    a.push_l(2); a.push_l(3); a.push_l(4); a.push_l(5)   # LE = L - L/16, LS = 3L/8, XF = min(40, (LE-LS)/2) ms
    a.mov_l_from_abs(KREC_MS, 0)
    a.mov_w_rr(0, 2); a.mov_w_rr(0, 1); [a.shlr_w(1) for _ in range(4)]; a.sub_w_rr(1, 2)   # r2 = LE
    a.mov_w_imm(3, 1); a.mulxu_w(1, 0); [a.shlr_w(0) for _ in range(3)]; a.mov_w_rr(0, 3)   # r3 = LS
    a.mov_w_rr(2, 4); a.sub_w_rr(3, 4); a.mov_w_to_abs(4, LP_LL)                     # r4 = LL
    a.mov_w_rr(4, 5); a.shlr_w(5); a.cmp_w_imm(40, 5); a.bcs('kls_xf'); a.mov_w_imm(40, 5)
    a.label('kls_xf'); a.mov_w_to_abs(5, LP_XF)                                      # r5 = XF
    a.mov_w_rr(2, 0); a.sub_w_rr(5, 0); a.mov_w_to_abs(0, LP_FIRST)                  # first handoff at LE - XF
    a.mov_w_rr(3, 0); a.sub_w_rr(5, 0); a.mov_w_rr(0, 4)                             # r4 = S = LS - XF (ms)
    a.bsr16('lp_rate'); a.mov_w_rr(4, 5); a.mulxu_w(2, 5)                            # er5 = S in half samples (88.2 per ms
    for _ in range(4): a.shlr_l2(5)                                                  # at 44.1 kHz), at the real sample rate
    for nm, sh, mask in (('soff_a', 12, 0xFF), ('soff_b', 6, 0x3F), ('soff_c', 0, 0x3F)):
        a.mov_l_rr(5, 0); [a.shlr_l(0) for _ in range(sh)]; a.and_w_imm(mask, 0)
        a.mov_b_rr('r0l', 'r0h'); a.mov_b_imm(keysdsp.shsel(DSP_PROG, DSP_PARAMS, nm), 'r0l'); a.mov_w_rr(0, 8)
        a.mov_w_imm(dsp_addr(nm), 0); a.jsr('own_coef')
    a.pop_l(5); a.pop_l(4); a.pop_l(3); a.pop_l(2); a.rts()
    a.label('keys_loop_toggle')
    a.mov_b_from_abs(KLOOP, 'r0l'); a.xor_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', KLOOP)
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('klt_out')
    voices_silent()
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne('klt_out')
    a.bsr16('keys_loop_setup')
    a.label('klt_out'); set_byte(KDIRTY, 1); a.rts()

    a.label('keys_loop')                       # every voice pass: prepare / start continuations, run the crossfades
    a.mov_b_from_abs(KLOOP, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('kl_go'); a.rts()
    a.label('kl_go')
    a.push_l(2); a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_l_imm(0, 6)
    a.label('kl_v')
    ld_b(VSTATE, 'r0l')
    a.cmp_b_imm(7, 'r0l'); a.beq16('kl_s7')
    a.cmp_b_imm(5, 'r0l'); a.beq16('kl_fd'); a.cmp_b_imm(6, 'r0l'); a.beq16('kl_fd')
    a.cmp_b_imm(2, 'r0l'); a.bcs16('kl_next')                                        # 0 idle, 1 waiting
    ld_b(VXF, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('kl_next')                      # already handing over
    ld_l(VLX, 0); a.sub_l_imm(3, 0); a.jsr('now_ms1'); a.cmp_l_rr(0, 1); a.bcs16('kl_next')
    a.bsr16('kl_prep'); a.bra16('kl_next')
    a.label('kl_s7')
    ld_l(VXS, 0); a.jsr('now_ms1'); a.cmp_l_rr(0, 1); a.bcs16('kl_next')
    a.bsr16('kl_start'); a.bra16('kl_next')
    a.label('kl_fd'); a.bsr16('kl_fade')
    a.label('kl_next')
    a.add_b_imm(1, 'r6l'); a.cmp_b_imm(NV, 'r6l'); a.bcs16('kl_v')
    a.pop_l(6); a.pop_l(5); a.pop_l(4); a.pop_l(2); a.rts()

    a.label('kl_prep')                         # voice v = r6l nears the loop end: set up a continuation n
    a.mov_b_rr('r6l', 'r5l')
    a.mov_b_from_abs(KNEXT, 'r0l'); a.cmp_b_rr('r5l', 'r0l'); a.bne('klp_n')
    a.add_b_imm(1, 'r0l'); a.and_b_imm(NV - 1, 'r0l')
    a.label('klp_n'); a.mov_b_rr('r0l', 'r5h')                                      # r5h = n
    a.add_b_imm(1, 'r0l'); a.and_b_imm(NV - 1, 'r0l'); a.mov_b_to_abs('r0l', KNEXT)
    ld_b(VKEY, 'r4l'); ld_b(VPAD, 'r4h'); ld_b(VSUS, 'r2h')
    ld_b(VSTATE, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.bne('klp_tg')
    ld_b(VLVL, 'r2l'); a.bra('klp_tg2')                                              # releasing: carry its level
    a.label('klp_tg'); ld_b(VTGT, 'r2l')
    a.label('klp_tg2')
    a.mov_b_imm(1, 'r0l'); st_b('r0l', VXF)
    ld_l(VLX, 0); a.mov_l_to_abs(0, LTMP)                                            # crossfade start tick
    a.mov_b_rr('r5h', 'r6l')                                                         # ---- voice n ----
    a.mov_l_from_abs(LTMP, 0); st_l(0, VXS)
    a.mov_b_rr('r5l', 'r0l'); st_b('r0l', VLINK)
    st_b('r4l', VKEY); st_b('r4h', VPAD); st_b('r2l', VTGT); st_b('r2h', VSUS)
    a.bsr16('la_reset')
    a.mov_b_imm(0, 'r0l'); st_b('r0l', VLVL); st_b('r0l', VXF)
    a.mov_b_rr('r4l', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0)
    a.mov_l_imm('inv_ratio', 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 1); a.mov_w_rr(1, 13)   # e5 = 4096 / ratio
    a.mov_w_from_abs(LP_XF, 0); a.extu_l(0); a.mulxu_w(13, 0)
    for _ in range(6): a.shlr_l2(0)
    a.mov_w_rr(0, 0); a.bne('klp_d'); a.mov_w_imm(1, 0)
    a.label('klp_d'); st_w(0, VXD); a.mov_w_to_abs(0, LTMP + 2)                      # crossfade length (note ms)
    a.mov_w_from_abs(LP_LL, 0); a.extu_l(0); a.mulxu_w(13, 0)
    for _ in range(6): a.shlr_l2(0)
    ld_l(VXS, 1); a.add_l_rr(1, 0); st_l(0, VLX)                                     # its own handoff, one loop later
    a.mov_l_imm(0xFFFFFFFF, 0); st_l(0, VEND)
    a.mov_b_rr('r4l', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 4); a.add_l_rr(0, 4); a.add_l_rr(0, 4)
    a.add_l_rr(4, 4); a.mov_l_imm('ratio_tab', 1); a.add_l_rr(1, 4)                 # er4 = pitch fields of the key
    for tab in ('d2', 'd1', 'd0'):
        a.mov_w_ld(4, 8); a.adds1(4); a.adds1(4); dsp_voice_coef(tab)
    ld_b(VKEY, 'r4l'); a.bsr16('keys_osc_note')
    a.mov_b_from_abs(KREV, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('klp_rv')
    dsp_voice_coef('sel', 64); a.bra('klp_s')
    a.label('klp_rv'); dsp_voice_coef('sel', -64)
    a.label('klp_s')
    dsp_voice_coef('t', 0); dsp_voice_coef('g', 0)                                   # reset: starts at the loop start
    a.mov_b_imm(7, 'r0l'); st_b('r0l', VSTATE)
    a.mov_b_rr('r5l', 'r6l')                                                         # ---- back to v ----
    a.mov_w_from_abs(LTMP + 2, 0); st_w(0, VXD)
    a.rts()

    a.label('kl_start')                        # continuation n = r6l: go, and its old voice starts fading out
    dsp_voice_coef('g', 64)
    a.mov_b_imm(6, 'r0l'); st_b('r0l', VSTATE)
    a.jsr('now_ms4'); st_l(4, VXS)
    a.mov_b_rr('r6l', 'r5l')
    ld_b(VLINK, 'r0l'); a.mov_b_rr('r0l', 'r6l')
    ld_b(VSTATE, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bcs('kls_back'); a.cmp_b_imm(5, 'r0l'); a.bcc('kls_back')
    ld_b(VXF, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('kls_back')
    a.mov_b_imm(5, 'r0l'); st_b('r0l', VSTATE)
    ld_b(VLVL, 'r0l'); st_b('r0l', VXL0); st_l(4, VXS)
    a.mov_b_imm(0xFF, 'r0l'); st_b('r0l', VPAD)                                      # the key now belongs to n
    a.label('kls_back'); a.mov_b_rr('r5l', 'r6l'); set_byte(KDIRTY, 1); a.rts()

    a.label('kl_fade')                         # r6l in state 5 (out) or 6 (in): level from elapsed / duration
    a.jsr('now_ms0'); ld_l(VXS, 1); a.sub_l(1, 0)                        # er0 = elapsed
    ld_w(VXD, 4); a.extu_l(4)
    a.cmp_l_rr(4, 0); a.bcc16('klf_done')
    ld_b(VSTATE, 'r2l'); a.cmp_b_imm(5, 'r2l'); a.bne('klf_in')
    ld_b(VXL0, 'r1l'); a.bra('klf_mul')
    a.label('klf_in'); ld_b(VTGT, 'r1l')
    a.label('klf_mul'); a.mov_b_rr('r1l', 'r2h'); a.extu_w(1)
    a.mulxu_w(1, 0); a.divxu_w(4, 0)                                                 # r0 = X * e / d
    a.cmp_b_imm(5, 'r2l'); a.bne('klf_set')
    a.mov_b_rr('r2h', 'r1l'); a.sub_b_rr('r0l', 'r1l'); a.mov_b_rr('r1l', 'r0l')      # fading out: X - X e / d
    a.label('klf_set'); st_b('r0l', VLVL); vlevel_r6(); a.rts()
    a.label('klf_done')
    ld_b(VSTATE, 'r0l'); a.cmp_b_imm(5, 'r0l'); a.bne('klf_din')
    a.mov_b_imm(0, 'r0l'); st_b('r0l', VLVL); st_b('r0l', VSTATE); st_b('r0l', VXF)
    a.mov_b_imm(0xFF, 'r0l'); st_b('r0l', VPAD); dsp_voice_coef('t', 0); a.rts()
    a.label('klf_din')
    ld_b(VTGT, 'r0l'); st_b('r0l', VLVL)
    ld_b(VPAD, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('klf_rel'); a.mov_b_imm(2, 'r0l'); a.bra('klf_st')
    a.label('klf_rel'); a.mov_b_imm(3, 'r0l')
    a.label('klf_st'); st_b('r0l', VSTATE); vlevel_r6(); a.rts()

    for lb_, var_, tg_ in (('kse_thru', KTHRU, 'keys_thru_toggle'), ('kse_rev', KREV, 'keys_rev_toggle'),
                           ('kse_loop', KLOOP, 'keys_loop_toggle')):       # S-EDIT rows: back to the old value, toggle
        a.label(lb_); a.mov_b_from_abs(var_, 'r0l'); a.xor_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', var_); a.bra16(tg_)
    a.label('keys_thru_toggle'); a.mov_b_from_abs(KTHRU, 'r0l'); a.xor_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', KTHRU)
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('ktt_out')
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne('ktt_out')
    a.bsr16('keys_thru_apply')
    a.label('ktt_out'); a.rts()
    a.label('keys_thru_apply')                 # PLAY: the pads / tracks through DSP1 (THRU) or not (S-EDIT THRU)
    a.mov_b_from_abs(KTHRU, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('kta_on')
    dsp_coef('thru_l', 0); dsp_coef('thru_r', 0); a.rts()
    a.label('kta_on'); dsp_coef('thru_l', THRU); dsp_coef('thru_r', THRU); a.rts()
    a.label('keys_rev_toggle'); a.mov_b_from_abs(KREV, 'r0l'); a.xor_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', KREV)
    a.label('keys_rev_apply')                  # read reference + direction for KREV (only while KEYS owns DSP1)
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('kra_out')
    voices_silent()
    a.mov_b_from_abs(KREV, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('kra_rev')
    dsp_coef('ref_f', 64); dsp_coef('ref_r', 0)
    for v in range(NV): dsp_coef('v%d_dir' % v, 64)
    a.bra16('kra_out')
    a.label('kra_rev')
    dsp_coef('ref_f', 0); dsp_coef('ref_r', 64)
    for v in range(NV): dsp_coef('v%d_dir' % v, -64)
    a.label('kra_out'); set_byte(KDIRTY, 1); a.rts()

    a.label('keys_knobs')                      # PARA-A cutoff, PARA-B resonance, PARA-C attack (every 10 ms)
    k_since(KNOB_T); a.cmp_l_imm(10, 0); a.bcs16('knb_out')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, KNOB_T)
    for i, (ch, fn) in enumerate(((6, 'keys_set_cut'), (7, 'keys_set_res'), (8, 'keys_set_att'))):
        nx = uniq('kn')
        a.mov_w_imm(ch, 0); a.jsr(KNOB_READ)
        a.mov_b_from_abs(KNOB + i, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.beq16(nx)
        a.mov_b_to_abs('r0l', KNOB + i); a.bsr16(fn); set_byte(KDIRTY, 1)
        a.label(nx)
    a.label('knb_out'); a.rts()
    a.label('keys_set_cut')                    # r0l = knob 0..127 (127 = filter off)
    a.push_l(4); a.mov_b_rr('r0l', 'r4l'); a.extu_w(4); a.extu_l(4)
    a.mov_b_to_abs('r0l', KFE_LAST)                                                   # filter env: this is the base now
    a.cmp_b_imm(127, 'r4l'); a.bne('ksc_on')
    dsp_coef('flt_wet', 0); dsp_coef('flt_dry', 64); a.bra16('ksc_out')           # off: voices dry
    a.label('ksc_on')
    for nm, tb in (('flt_f1', 'f_hi'), ('flt_f1l', 'f_lo'), ('flt_f2', 'f_hi'), ('flt_f2l', 'f_lo')): dsp_coef_tab(nm, tb)
    dsp_coef('flt_wet', 64); dsp_coef('flt_dry', 0)                                   # on: filtered only
    a.label('ksc_out'); a.pop_l(4); a.rts()
    a.label('keys_cut_env')                    # r0l = cutoff 0..126: the filter frequency only (the envelope moves it)
    a.push_l(4); a.mov_b_rr('r0l', 'r4l'); a.extu_w(4); a.extu_l(4)
    for nm, tb in (('flt_f1', 'f_hi'), ('flt_f1l', 'f_lo'), ('flt_f2', 'f_hi'), ('flt_f2l', 'f_lo')): dsp_coef_tab(nm, tb)
    a.pop_l(4); a.rts()
    a.label('keys_set_res')
    a.push_l(4); a.mov_b_rr('r0l', 'r4l'); a.and_b_imm(0x7F, 'r4l'); a.extu_w(4); a.extu_l(4)
    dsp_coef_tab('flt_q', 'q_hi'); dsp_coef_tab('flt_ql', 'q_lo')
    a.pop_l(4); a.rts()
    a.label('keys_set_att')
    for _ in range(3): a.shlr_b('r0l')
    a.and_b_imm(15, 'r0l'); a.mov_b_to_abs('r0l', KATT); a.rts()

    a.label('keys_rec_stop')                   # writes off, the source pad stops
    dsp_eram('rec_w0', 0); dsp_eram('rec_w1', 0)
    a.mov_b_from_abs(KSRC, 'r0l'); a.extu_w(0); a.mov_b_imm(0, 'r1l'); a.jsr(STOP_PAD)
    a.rts()

    a.label('keys_synth_only')                 # v1.98, SAMPLE 0: PLAY without a source (the sample layer is muted, voices
    set_byte(KNOSMP, 1)                        # hold while held), as after a take
    a.mov_l_imm(KEYS_MAX_MS, 0); a.mov_l_to_abs(0, KREC_MS)                          # any length: nothing reads it
    voices_silent()
    set_byte(KSTATE, KS_PLAY)
    dsp_coef('age_e_g', 0); set_byte(KAEP, 1); a.jsr('now_ms0'); a.mov_l_to_abs(0, KAE_T)
    a.bsr16('keys_loop_setup')
    a.bsr16('keys_thru_apply')
    a.rts()
    a.label('keys_need_src')                   # SAMPLE raised while synth only: back to picking, the next pad = the source
    set_byte(KNOSMP, 0)
    voices_silent()
    set_byte(KSTATE, KS_IDLE)
    dsp_coef('thru_l', THRU); dsp_coef('thru_r', THRU)
    a.rts()

    # v2.13: Roland's "switch bank and wait" (0x137B5A) waits forever: with no disk, or when the read fails, it tries again
    # and again (hw: dead for minutes). The same steps here, but no disk = out at once, 4 s = out, EXIT = out.
    a.label('bank_load')                       # r0l = bank -> r0 = 1 loaded, 0 not (MSG tells why)
    a.push_l(4)
    a.mov_w_from_abs(VOL_CLUSTERS, 1); a.bne('bkl_go')
    set_byte(MSG, 4); a.mov_w_imm(0, 0); a.pop_l(4); a.rts()
    a.label('bkl_go')
    a.extu_w(0); a.jsr(BANK_START)
    a.jsr('now_ms4')
    a.label('bkl_lp')
    a.jsr(BANK_STEP); a.mov_w_rr(0, 0); a.beq16('bkl_ok')
    a.jsr(DISK_SERVICE)
    a.jsr('now_ms0'); a.sub_l(4, 0)                                      # er0 = ms so far
    a.cmp_l_imm(BANK_LIMIT_MS, 0); a.bcc('bkl_late')
    a.cmp_l_imm(300, 0); a.bcs('bkl_key')
    a.mov_b_from_abs(MSG, 'r0l'); a.cmp_b_imm(6, 'r0l'); a.beq('bkl_key')
    set_byte(MSG, 6); a.bsr16('draw')
    a.label('bkl_key')
    a.bsr16('rk_getkey'); a.cmp_w_imm(K_EXIT, 0); a.bne('bkl_lp')
    set_byte(MSG, 0); a.bra('bkl_drop')
    a.label('bkl_late'); set_byte(MSG, 5)
    a.label('bkl_drop')                        # take the request back, or Roland's code tries it again on every pass
    a.bclr_abs(7, BANK_FLAGS + 1)
    a.mov_l_from_abs(BANK_STATE, 0); a.cmp_l_imm(BANK_ST_LOAD, 0); a.bne('bkl_no')   # (still saving the old bank: leave that)
    a.bclr_abs(1, DISK_REQ); a.mov_l_imm(BANK_ST_IDLE, 0); a.mov_l_to_abs(0, BANK_STATE)
    set_byte(CUR_BANK, 0xFF)                                                         # its pads are empty now: "no bank"
    a.label('bkl_no'); a.mov_w_imm(0, 0); a.pop_l(4); a.rts()
    a.label('bkl_ok')
    a.mov_b_from_abs(MSG, 'r0l'); a.cmp_b_imm(6, 'r0l'); a.bne('bkl_o2'); set_byte(MSG, 0)
    a.label('bkl_o2'); a.mov_w_imm(1, 0); a.pop_l(4); a.rts()

    a.label('keys_sample')                     # ENTER: play the source pad through DSP1 and record it there
    set_byte(KBSEL, 0); set_byte(MSG, 0)
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_IDLE, 'r0l'); a.beq('ks_go')
    a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne16('ks_out')
    a.label('ks_go')
    a.mov_b_from_abs(KBANK, 'r0l'); a.mov_b_from_abs(CUR_BANK, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.beq('ks_bank_ok')
    a.bsr16('bank_load'); a.mov_w_rr(0, 0); a.beq16('ks_out')                        # v2.13: with a time limit
    a.label('ks_bank_ok')
    a.mov_b_from_abs(KSRC, 'r0l'); a.and_w_imm(0x000F, 0); a.jsr(PAD_USED); a.mov_w_rr(0, 0); a.beq16('ks_out')
    a.mov_b_from_abs(KSRC, 'r0h'); a.mov_b_from_abs(CUR_BANK, 'r0l'); a.mov_l_imm(SAVED, 1); a.jsr(PAD_GET)
    a.mov_l_imm(SAVED, 0); a.bsr16('pad_units')                                       # er0 = length in units, 0 = unknown
    a.beq('ks_max'); a.cmp_l_imm(16384, 0); a.bcc('ks_max')                           # (6 s: longer than the buffer anyway)
    a.bsr16('u2ms')
    a.cmp_l_imm(KEYS_MAX_MS, 0); a.bcs('ks_len')
    a.label('ks_max'); a.mov_l_imm(KEYS_MAX_MS, 0)
    a.label('ks_len'); a.add_l_imm(40, 0); a.mov_l_to_abs(0, KREC_MS)
    voices_silent()
    dsp_coef('thru_l', THRU); dsp_coef('thru_r', THRU)
    dsp_eram('rec_w0', 0x10, 0); dsp_eram('rec_w1', 0x10, 0x10000)
    a.jsr('now_ms0'); a.mov_l_to_abs(0, KREC_T0)
    set_byte(KNOSMP, 0)                                                              # a real source from now
    set_byte(KSTATE, KS_WAIT)
    a.mov_b_from_abs(KSRC, 'r0l'); a.extu_w(0); a.mov_b_imm(127, 'r1l'); a.jsr(PAD_NOTE_ON)
    a.label('ks_out'); a.rts()

    a.label('trem_scale')                      # r0l = level -> r0h = 2 * level * TREMF / 64 (r1 kept)
    a.push_w(1); a.add_b_rr('r0l', 'r0l'); a.mov_b_from_abs(TREMF, 'r1l'); a.mulxu_b('r1l', 0)
    a.shll_w(0); a.shll_w(0); a.pop_w(1); a.rts()                                  # (x * 4) >> 8 = x >> 6
    a.label('lfo_tick')                        # v1.92: one LFO for all voices
    a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_b_from_abs(KLFP, 'r0l'); a.mov_b_from_abs(KLFF, 'r0h'); a.or_b_rr('r0h', 'r0l')
    a.mov_b_from_abs(KLFL, 'r0h'); a.or_b_rr('r0h', 'r0l'); a.bne16('lt_on')
    a.mov_b_from_abs(LFO_OFF, 'r0l'); a.mov_b_from_abs(FLFO, 'r0h'); a.or_b_rr('r0h', 'r0l')   # all depths 0:
    a.mov_b_from_abs(TREMF, 'r0h'); a.xor_b_imm(64, 'r0h'); a.or_b_rr('r0h', 'r0l'); a.beq16('lt_x')   # put back once
    set_byte(LFO_V, 0); a.bra16('lt_apply')
    a.label('lt_on')
    a.jsr('now_ms0'); a.mov_l_from_abs(LFO_T, 1); a.sub_l(1, 0)                     # er0 = ms since last
    a.jsr('now_ms1'); a.mov_l_to_abs(1, LFO_T)
    a.cmp_l_imm(200, 0); a.bcs('lt_dt'); a.mov_l_imm(200, 0)
    a.label('lt_dt')
    a.mov_b_from_abs(KLFR, 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_rr(1, 1); a.mov_l_imm('lfo_inc', 2); a.add_l_rr(1, 2)
    a.mov_w_ld(2, 1); a.mulxu_w(1, 0)                                                         # er0 = ms * inc
    a.mov_w_from_abs(LFO_PH, 1); a.add_w_rr(0, 1); a.mov_w_to_abs(1, LFO_PH)                  # phase (wraps)
    a.mov_b_rr('r1h', 'r0l')                                                                  # r0l = p = 0..255
    a.mov_b_from_abs(KLFW, 'r1l')
    a.cmp_b_imm(1, 'r1l'); a.beq('lt_sq'); a.cmp_b_imm(2, 'r1l'); a.beq('lt_saw'); a.cmp_b_imm(3, 'r1l'); a.beq('lt_rnd')
    a.cmp_b_imm(128, 'r0l'); a.bcc('lt_tdn')                                                  # TRIANGLE
    a.add_b_imm(0xC0, 'r0l'); a.bra16('lt_v')                                                 # p - 64
    a.label('lt_tdn'); a.mov_b_rr('r0l', 'r1l'); a.mov_b_imm(191, 'r0l'); a.sub_b_rr('r1l', 'r0l'); a.bra16('lt_v')
    a.label('lt_sq'); a.cmp_b_imm(128, 'r0l'); a.mov_b_imm(63, 'r0l'); a.bcs16('lt_v'); a.mov_b_imm(0xC0, 'r0l'); a.bra16('lt_v')
    a.label('lt_saw'); a.shlr_b('r0l'); a.mov_b_rr('r0l', 'r1l'); a.mov_b_imm(63, 'r0l'); a.sub_b_rr('r1l', 'r0l'); a.bra16('lt_v')
    a.label('lt_rnd')                                                                         # RANDOM: new value each cycle
    a.mov_b_from_abs(LFO_PP, 'r1l'); a.mov_b_to_abs('r0l', LFO_PP); a.cmp_b_rr('r1l', 'r0l'); a.bcc('lt_hold')
    a.mov_w_from_abs(LFO_RND, 0); a.mov_w_imm(75, 1); a.mulxu_w(1, 0); a.add_w_imm(74, 0); a.mov_w_to_abs(0, LFO_RND)
    a.mov_b_rr('r0h', 'r0l'); a.and_b_imm(0x7F, 'r0l'); a.add_b_imm(0xC0, 'r0l'); a.mov_b_to_abs('r0l', LFO_SH)
    a.label('lt_hold'); a.mov_b_from_abs(LFO_SH, 'r0l')
    a.label('lt_v')                                                                           # r0l = v (-64..63)
    a.mov_b_from_abs(KLFD, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.beq16('lt_nd')                    # DELAY: fade in
    a.push_w(0)
    a.mov_b_rr('r1l', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0); a.mov_l_imm('dec_ms', 1); a.add_l_rr(0, 1)
    a.mov_w_ld(1, 1)                                                                          # r1 = delay ms
    a.jsr('now_ms0'); a.mov_l_from_abs(LFO_NT, 2); a.sub_l(2, 0)                  # er0 = ms since note-on
    a.extu_l(1); a.cmp_l_rr(1, 0); a.bcc('lt_full')                                           # past the delay
    a.shll_l(0); a.shll_l(0); a.shll_l(0); a.shll_l(0); a.shll_l(0); a.shll_l(0)               # e * 64
    a.divxu_w(1, 0)                                                                           # r0 = 64 * e / d
    a.mov_b_rr('r0l', 'r2h'); a.pop_w(0)                                                      # r2h = fade 0..64
    a.mov_b_rr('r0l', 'r1l'); a.add_b_imm(64, 'r1l'); a.mulxu_b('r2h', 1)                     # r1 = (v + 64) * f
    for _ in range(2): a.shll_w(1)                                                            # r1h = (v + 64) * f / 64
    a.mov_b_rr('r2h', 'r0l'); a.mov_b_rr('r1h', 'r1l'); a.sub_b_rr('r0l', 'r1l'); a.mov_b_rr('r1l', 'r0l')   # - f
    a.bra('lt_nd')
    a.label('lt_full'); a.pop_w(0)
    a.label('lt_nd'); a.mov_b_to_abs('r0l', LFO_V)
    a.jsr('now_ms0'); a.mov_l_from_abs(LFO_U, 1); a.sub_l(1, 0); a.cmp_l_imm(15, 0); a.bcs16('lt_x')   # 15 ms
    a.label('lt_apply')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LFO_U)
    a.mov_b_from_abs(LFO_V, 'r4l'); a.add_b_imm(64, 'r4l')                                     # r4l = u = v + 64 (0..127)
    def depth(var, shift, sub):                # r0l = ((u * depth) >> shift) - depth * sub   (signed result)
        a.mov_b_rr('r4l', 'r0l'); a.mov_b_from_abs(var, 'r1l'); a.mulxu_b('r1l', 0)
        for _ in range(shift): a.shlr_w(0)
        a.mov_b_from_abs(var, 'r1l')
        if sub == 64: a.mov_b_imm(0, 'r1h'); a.sub_b_rr('r1l', 'r0l')                      # (u*d >> 6) - d
        else:
            for _ in range({4: 2}[sub]): a.shll_b('r1l')
            a.sub_b_rr('r1l', 'r0l')                                                          # (u*d >> 4) - 4 d
    depth(KLFF, 4, 4); a.mov_b_to_abs('r0l', FLFO)                                            # filter: -64..+63
    a.mov_b_rr('r4l', 'r0l'); a.mov_b_from_abs(KLFL, 'r1l'); a.mulxu_b('r1l', 0)
    for _ in range(5): a.shlr_w(0)
    a.mov_b_rr('r0l', 'r1l'); a.mov_b_imm(64, 'r0l'); a.sub_b_rr('r1l', 'r0l')                # TREMF = 64 - (u*L >> 5)
    a.mov_b_from_abs(TREMF, 'r1l'); a.cmp_b_rr('r0l', 'r1l'); a.beq16('lt_nt'); a.mov_b_to_abs('r0l', TREMF)
    for v in range(NV):                                                                       # tremolo: levels again
        nx = uniq('ltl'); a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq(nx); dsp_voice_level(v); a.label(nx)
    a.label('lt_nt')
    depth(KLFP, 6, 64)                                                                        # vibrato: 1/16 semitones
    a.mov_b_from_abs(LFO_OFF, 'r1l'); a.cmp_b_rr('r0l', 'r1l'); a.beq16('lt_x'); a.mov_b_to_abs('r0l', LFO_OFF)
    for v in range(NV):                                                                       # every sounding voice
        nx = uniq('ltp')
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16(nx)
        a.mov_l_imm(v, 6); a.mov_b_from_abs(VKEY + v, 'r4l'); a.bsr16('voice_repitch')        # osc + sample
        a.label(nx)
    a.label('lt_x'); a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()
    # ---- ARP (v1.93) ----
    a.label('arp_on')                          # r0l = key, r1l = level: ARP off -> straight on; else into the list
    a.mov_b_from_abs(KARP, 'r1h'); a.cmp_b_imm(0, 'r1h'); a.beq16('vm_on')
    a.push_l(2); a.push_l(4); a.push_l(5)
    a.mov_b_to_abs('r1l', ALVL)
    a.mov_b_from_abs(AN, 'r4l'); a.mov_b_imm(0, 'r4h')                          # r4h = insert position
    a.label('ao_f'); a.cmp_b_rr('r4l', 'r4h'); a.beq('ao_ins')                  # sorted insert (skip a repeat)
    a.mov_b_rr('r4h', 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_imm(AHELD, 1); a.mov_b_ld(1, 'r2l')
    a.cmp_b_rr('r0l', 'r2l'); a.beq16('ao_x'); a.bcc('ao_ins')                   # held[i] == key: nothing; > key: here
    a.inc_b('r4h'); a.bra('ao_f')
    a.label('ao_ins'); a.cmp_b_imm(8, 'r4l'); a.bcc16('ao_x')                    # full
    a.mov_b_rr('r4l', 'r5l')                                                     # shift [pos .. n-1] up by one
    a.label('ao_sh'); a.cmp_b_rr('r4h', 'r5l'); a.beq('ao_put')
    a.mov_b_rr('r5l', 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_imm(AHELD - 1, 1); a.mov_b_ld(1, 'r2l')   # (er1 =
    a.adds1(1); a.mov_b_st('r2l', 1); a.dec_b('r5l'); a.bra('ao_sh')                                       # pointer)
    a.label('ao_put'); a.mov_b_rr('r4h', 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_imm(AHELD, 1); a.mov_b_st('r0l', 1)
    a.inc_b('r4l'); a.mov_b_to_abs('r4l', AN)
    a.cmp_b_imm(1, 'r4l'); a.bne('ao_x')                                         # the first key: step at once
    a.jsr('now_ms0'); a.sub_l_imm(10000, 0); a.mov_l_to_abs(0, AT)
    set_byte(AIDX, 0xFF); set_byte(ADIR, 0)
    a.label('ao_x'); a.pop_l(5); a.pop_l(4); a.pop_l(2); a.rts()
    a.label('arp_off')                         # r0l = key: ARP off -> straight off; else out of the list
    a.mov_b_from_abs(KARP, 'r1h'); a.cmp_b_imm(0, 'r1h'); a.beq16('vm_off')
    a.push_l(2); a.push_l(4)
    a.mov_b_from_abs(AN, 'r4l'); a.mov_b_imm(0, 'r4h')
    a.label('af_f'); a.cmp_b_rr('r4l', 'r4h'); a.beq16('af_x')
    a.mov_b_rr('r4h', 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_imm(AHELD, 1); a.mov_b_ld(1, 'r2l')
    a.cmp_b_rr('r0l', 'r2l'); a.beq('af_rm'); a.inc_b('r4h'); a.bra('af_f')
    a.label('af_rm')                                                             # shift [pos+1 .. n-1] down
    a.mov_b_rr('r4h', 'r1l'); a.inc_b('r1l'); a.cmp_b_rr('r4l', 'r1l'); a.beq('af_dn')
    a.extu_w(1); a.extu_l(1); a.add_l_imm(AHELD, 1); a.mov_b_ld(1, 'r2l'); a.subs1(1); a.mov_b_st('r2l', 1)
    a.inc_b('r4h'); a.bra('af_rm')
    a.label('af_dn'); a.dec_b('r4l'); a.mov_b_to_abs('r4l', AN); a.bne('af_x')
    a.mov_b_from_abs(ACUR, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('af_x')        # nothing held: the arp note ends
    a.bsr16('keys_note_off'); set_byte(ACUR, 0xFF)
    a.label('af_x'); a.pop_l(4); a.pop_l(2); a.rts()
    a.label('arp_mode')                        # MODE changed: whatever the ARP plays stops, the list starts empty
    a.mov_b_from_abs(ACUR, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('am_x')
    a.bsr16('keys_note_off'); set_byte(ACUR, 0xFF)
    a.label('am_x'); set_byte(AN, 0)
    for v_ in range(NV):                                                         # held notes played directly stop
        nx_ = uniq('amv'); a.mov_b_from_abs(VPAD + v_, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq(nx_)
        a.bsr16('keys_note_off'); a.label(nx_)
    a.rts()
    a.label('arp_tick')                        # every pass while KEYS plays
    a.mov_b_from_abs(KARP, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('at_x')
    a.mov_b_from_abs(AN, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('at_x')
    a.push_l(4); a.push_l(5)
    a.mov_b_from_abs(KARR, 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_rr(1, 1); a.mov_l_imm('arp_step', 2); a.add_l_rr(2, 1)
    a.mov_w_ld(1, 5); a.extu_l(5)                                                # er5 = step ms
    a.jsr('now_ms4'); a.mov_l_from_abs(AT, 0); a.sub_l(0, 4)         # er4 = ms into the step
    a.mov_b_from_abs(AOFF, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('at_ng')         # gate: the note ends early
    a.mov_b_from_abs(KARG, 'r1l'); a.cmp_b_imm(len(ARP_GATE) - 1, 'r1l'); a.beq('at_ng')   # 100 %: legato
    a.extu_w(1); a.extu_l(1); a.add_l_rr(1, 1); a.mov_l_imm('arp_gt', 2); a.add_l_rr(2, 1); a.mov_w_ld(1, 0)   # r0 = gate %
    a.mulxu_w(5, 0); a.mov_w_imm(100, 1); a.divxu_w(1, 0); a.extu_l(0)          # er0 = gate ms
    a.cmp_l_rr(0, 4); a.bcs('at_ng')                                             # not yet
    a.mov_b_from_abs(ACUR, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('at_ng')
    a.bsr16('vm_off'); set_byte(ACUR, 0xFF); set_byte(AOFF, 1)
    a.label('at_ng')
    a.cmp_l_rr(5, 4); a.bcs16('at_out')                                          # step not over yet
    a.mov_l_from_abs(AT, 0); a.add_l_rr(5, 0); a.mov_l_to_abs(0, AT); set_byte(AOFF, 0)   # next step: no drift
    a.sub_l(5, 4); a.cmp_l_rr(5, 4); a.bcs('at_ok')                              # more than a step behind: catch up
    a.jsr('now_ms0'); a.mov_l_to_abs(0, AT)
    a.label('at_ok')
    a.mov_b_from_abs(ACUR, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('at_nx')      # legato: the last one off now
    a.bsr16('vm_off'); set_byte(ACUR, 0xFF)
    a.label('at_nx')
    a.mov_b_from_abs(AN, 'r4l'); a.mov_b_from_abs(KARO, 'r1l'); a.mulxu_b('r1l', 4)   # r4 = steps in the pattern
    a.mov_b_from_abs(AIDX, 'r5l'); a.mov_b_from_abs(KARP, 'r0l')
    a.cmp_b_imm(2, 'r0l'); a.beq('at_dn'); a.cmp_b_imm(3, 'r0l'); a.beq('at_ud'); a.cmp_b_imm(4, 'r0l'); a.beq('at_rn')
    a.label('at_up'); a.inc_b('r5l'); a.cmp_b_rr('r4l', 'r5l'); a.bcs16('at_go'); a.mov_b_imm(0, 'r5l'); a.bra16('at_go')
    a.label('at_dn'); a.cmp_b_imm(0, 'r5l'); a.beq('at_dw'); a.cmp_b_imm(0xFF, 'r5l'); a.beq('at_dw')
    a.cmp_b_rr('r4l', 'r5l'); a.bcc('at_dw'); a.dec_b('r5l'); a.bra16('at_go')
    a.label('at_dw'); a.mov_b_rr('r4l', 'r5l'); a.dec_b('r5l'); a.bra16('at_go')
    a.label('at_ud')                                                             # ping-pong (ends not repeated)
    a.mov_b_from_abs(ADIR, 'r0h'); a.cmp_b_imm(0, 'r0h'); a.bne('at_udd')
    a.inc_b('r5l'); a.cmp_b_rr('r4l', 'r5l'); a.bcs16('at_go')
    set_byte(ADIR, 1); a.mov_b_rr('r4l', 'r5l'); a.add_b_imm(0xFE, 'r5l'); a.bpl('at_go')   # turn at the top
    a.mov_b_imm(0, 'r5l'); a.bra16('at_go')
    a.label('at_udd'); a.cmp_b_imm(0, 'r5l'); a.beq('at_udt'); a.cmp_b_rr('r4l', 'r5l'); a.bcc('at_udt')
    a.dec_b('r5l'); a.bra16('at_go')
    a.label('at_udt'); set_byte(ADIR, 0); a.mov_b_imm(1, 'r5l'); a.cmp_b_rr('r4l', 'r5l'); a.bcs16('at_go')
    a.mov_b_imm(0, 'r5l'); a.bra16('at_go')
    a.label('at_rn')                                                             # RANDOM: a 16-bit LCG
    a.mov_w_from_abs(ARND, 0); a.mov_w_imm(25173, 1); a.mulxu_w(1, 0); a.add_w_imm(13849, 0); a.mov_w_to_abs(0, ARND)
    a.mov_b_rr('r0h', 'r0l'); a.extu_w(0); a.divxu_b('r4l', 0); a.mov_b_rr('r0h', 'r5l')   # r5l = rnd % n
    a.label('at_go'); a.mov_b_to_abs('r5l', AIDX)
    a.mov_b_rr('r5l', 'r0l'); a.extu_w(0); a.mov_b_from_abs(AN, 'r1l'); a.divxu_b('r1l', 0)   # r0l = octave, r0h = index
    a.mov_b_rr('r0l', 'r1h'); a.mov_b_imm(12, 'r1l'); a.mulxu_b('r1h', 1)          # r1 = 12 * octave
    a.mov_b_rr('r0h', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_imm(AHELD, 0); a.push_l(1); a.mov_l_rr(0, 1)
    a.mov_b_ld(1, 'r0l'); a.pop_l(1); a.add_b_rr('r1l', 'r0l')                     # key = held[i] + 12 * octave
    a.cmp_b_imm(NKEYS, 'r0l'); a.bcc('at_out')                                   # above the top: rest this step
    a.mov_b_to_abs('r0l', ACUR); a.mov_b_from_abs(ALVL, 'r1l'); a.bsr16('vm_on')
    a.label('at_out'); a.pop_l(5); a.pop_l(4)
    a.label('at_x'); a.rts()
    # ---- voice modes (v1.94) ----
    a.label('pitch_off')                       # voice r6l -> r1 = LFO_OFF + GOFF + VDET[voice] (signed, 1/16 semitones)
    a.push_w(0)
    a.mov_b_from_abs(LFO_OFF, 'r0l'); a.exts_w(0); a.mov_w_from_abs(GOFF, 1); a.add_w_rr(0, 1)
    a.push_l(2); a.mov_b_rr('r6l', 'r2l'); a.extu_w(2); a.extu_l(2); a.add_l_imm(VDET, 2); a.mov_b_ld(2, 'r0l')
    a.exts_w(0); a.add_w_rr(0, 1); a.pop_l(2)
    a.pop_w(0); a.rts()
    a.label('voice_repitch')                   # voice r6l, key r4l: oscillators + sample fields again (er6 = voice)
    a.push_l(1); a.push_l(5)
    a.bsr16('keys_osc_note')
    a.mov_b_rr('r4l', 'r0l'); a.extu_w(0)
    for _ in range(4): a.add_w_rr(0, 0)                                                     # key * 16
    a.bsr16('pitch_off'); a.add_w_rr(1, 0); a.bpl('vr_p'); a.mov_w_imm(0, 0)
    a.label('vr_p'); a.cmp_w_imm(len(RATIO_FINE), 0); a.bcs('vr_c'); a.mov_w_imm(len(RATIO_FINE) - 1, 0)
    a.label('vr_c'); a.extu_l(0); a.mov_l_rr(0, 5); a.add_l_rr(5, 5); a.add_l_rr(0, 5); a.add_l_rr(5, 5)   # * 6
    a.mov_l_imm('ratio_fine', 1); a.add_l_rr(1, 5)
    for tab in ('d2', 'd1', 'd0'):
        a.mov_w_ld(5, 8); a.adds1(5); a.adds1(5); dsp_voice_coef(tab)
    a.pop_l(5); a.pop_l(1); a.rts()
    a.label('vm_mode')                         # MODE changed: everything held stops, offsets back to 0
    for v_ in range(NV):
        nx_ = uniq('vmv'); a.mov_b_from_abs(VPAD + v_, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq(nx_)
        a.bsr16('keys_note_off'); a.label(nx_)
    a.mov_b_imm(0, 'r0l')
    for v_ in range(NV): a.mov_b_to_abs('r0l', VDET + v_)
    set_byte(MV, 0xFF); set_byte(MHN, 0); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, GOFF); a.rts()
    a.label('vm_on')                           # r0l = key, r1l = level
    a.mov_b_from_abs(KVM, 'r1h'); a.cmp_b_imm(1, 'r1h'); a.beq16('vmo_mono'); a.bcc16('vmo_uni')
    a.mov_b_from_abs(KNEXT, 'r1h'); a.push_l(2); a.mov_b_rr('r1h', 'r2l'); a.extu_w(2); a.extu_l(2)   # POLY:
    a.add_l_imm(VDET, 2); a.mov_b_imm(0, 'r1h'); a.mov_b_st('r1h', 2); a.pop_l(2)                   # no detune
    a.bra16('keys_note_on')
    a.label('vmo_uni')                         # UNISON: 4 voices on the key, detuned by SPREAD, half level each
    a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_b_rr('r0l', 'r4l'); a.mov_b_rr('r1l', 'r4h'); a.shlr_b('r4h')
    a.mov_b_from_abs(KUS, 'r5l'); a.extu_w(5); a.extu_l(5); a.shll_l2(5)
    a.mov_l_imm('us_tab', 0); a.add_l_rr(0, 5)                                               # er5 = the 4 detunes
    for k in range(4):
        a.mov_b_from_abs(KNEXT, 'r6l'); a.extu_w(6); a.extu_l(6)                             # the voice it will get
        a.mov_b_ld_disp(k, 5, 'r0l'); a.mov_l_rr(6, 1); a.add_l_imm(VDET, 1); a.mov_b_st('r0l', 1)
        a.mov_b_rr('r4l', 'r0l'); a.mov_b_rr('r4h', 'r1l'); a.bsr16('keys_note_on')
        a.bsr16('voice_repitch')                                                             # the sample detuned too
    a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()
    a.label('vmo_mono')                        # MONO: legato on the sounding voice, last note wins
    a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_b_rr('r0l', 'r4l'); a.mov_b_rr('r1l', 'r4h')
    a.bsr16('mh_remove'); a.mov_b_from_abs(MHN, 'r0l'); a.cmp_b_imm(8, 'r0l'); a.bcc('vmm_full')   # push the key
    a.extu_w(0); a.extu_l(0); a.add_l_imm(MHELD, 0); a.mov_b_st('r4l', 0); a.mov_b_from_abs(MHN, 'r0l'); a.inc_b('r0l')
    a.mov_b_to_abs('r0l', MHN)
    a.label('vmm_full')
    a.mov_b_from_abs(MV, 'r6l'); a.cmp_b_imm(0xFF, 'r6l'); a.beq('vmm_new')
    a.extu_w(6); a.extu_l(6); a.mov_l_rr(6, 1); a.add_l_imm(VPAD, 1); a.mov_b_ld(1, 'r0l')
    a.cmp_b_imm(0xFF, 'r0l'); a.beq('vmm_new')                                               # released: a new note
    a.bsr16('mono_glide'); a.bra16('vmm_x')
    a.label('vmm_new')
    a.mov_b_from_abs(KNEXT, 'r0l'); a.mov_b_to_abs('r0l', MV)
    a.extu_w(0); a.extu_l(0); a.add_l_imm(VDET, 0); a.mov_b_imm(0, 'r1l'); a.mov_b_st('r1l', 0)
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, GOFF)
    a.mov_b_rr('r4l', 'r0l'); a.mov_b_rr('r4h', 'r1l'); a.bsr16('keys_note_on')
    a.label('vmm_x'); a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()
    a.label('mono_glide')                      # voice er6 (MV) now plays key r4l: from where it is, GLIDE away
    a.mov_l_rr(6, 1); a.add_l_imm(VKEY, 1); a.mov_b_ld(1, 'r0l'); a.mov_b_st('r4l', 1)     # old key, VKEY = new
    a.mov_l_rr(6, 1); a.add_l_imm(VPAD, 1); a.mov_b_st('r4l', 1)                           # VPAD = new (held)
    a.mov_b_from_abs(KGL, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.bne('mg_on')
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, GOFF); a.bra16('voice_repitch')                   # no glide: jump
    a.label('mg_on')
    a.sub_b_rr('r4l', 'r0l'); a.exts_w(0)                                                   # old - new (semitones)
    for _ in range(4): a.add_w_rr(0, 0)                                                     # x16
    a.mov_w_from_abs(GOFF, 1); a.add_w_rr(1, 0)                                             # + where the glide was
    a.mov_w_to_abs(0, GOFF); a.mov_w_to_abs(0, GSTART)
    a.jsr('now_ms0'); a.mov_l_to_abs(0, GT)
    a.bra16('voice_repitch')
    a.label('mh_remove')                       # r4l out of the MONO held list
    a.mov_b_from_abs(MHN, 'r5l'); a.mov_b_imm(0, 'r5h')
    a.label('mhr_f'); a.cmp_b_rr('r5l', 'r5h'); a.beq('mhr_x')
    a.mov_b_rr('r5h', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_imm(MHELD, 0); a.mov_b_ld(0, 'r1l')
    a.cmp_b_rr('r4l', 'r1l'); a.beq('mhr_rm'); a.inc_b('r5h'); a.bra('mhr_f')
    a.label('mhr_rm'); a.mov_b_rr('r5h', 'r0l'); a.inc_b('r0l'); a.cmp_b_rr('r5l', 'r0l'); a.beq('mhr_dn')
    a.extu_w(0); a.extu_l(0); a.add_l_imm(MHELD, 0); a.mov_b_ld(0, 'r1l'); a.subs1(0); a.mov_b_st('r1l', 0)
    a.inc_b('r5h'); a.bra('mhr_rm')
    a.label('mhr_dn'); a.dec_b('r5l'); a.mov_b_to_abs('r5l', MHN)
    a.label('mhr_x'); a.rts()
    a.label('vm_off')                          # r0l = key
    a.mov_b_from_abs(KVM, 'r1h'); a.cmp_b_imm(1, 'r1h'); a.bne16('keys_note_off')         # POLY / UNISON
    a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_b_rr('r0l', 'r4l'); a.bsr16('mh_remove')
    a.mov_b_from_abs(MV, 'r6l'); a.cmp_b_imm(0xFF, 'r6l'); a.beq('vmf_x')
    a.extu_w(6); a.extu_l(6); a.mov_l_rr(6, 1); a.add_l_imm(VPAD, 1); a.mov_b_ld(1, 'r0l')
    a.cmp_b_rr('r4l', 'r0l'); a.bne('vmf_x')                                                # not the sounding key
    a.mov_b_from_abs(MHN, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('vmf_rel')
    a.add_b_imm(0xFF, 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_imm(MHELD, 0); a.mov_b_ld(0, 'r4l')   # the last held
    a.bsr16('mono_glide'); a.bra('vmf_x')
    a.label('vmf_rel'); a.mov_b_rr('r4l', 'r0l'); a.bsr16('keys_note_off'); set_byte(MV, 0xFF)
    a.label('vmf_x'); a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()
    a.label('glide_tick')                      # MONO glide: GOFF goes linearly from GSTART to 0 over GLIDE
    a.mov_w_from_abs(GOFF, 0); a.beq16('gt_x')
    a.mov_b_from_abs(MV, 'r1l'); a.cmp_b_imm(0xFF, 'r1l'); a.bne('gt_on')
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, GOFF); a.rts()
    a.label('gt_on')
    a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_b_from_abs(KGL, 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0); a.mov_l_imm('la_ms', 1); a.add_l_rr(0, 1)
    a.mov_w_ld(1, 5); a.extu_l(5)                                                            # er5 = glide ms
    a.jsr('now_ms4'); a.mov_l_from_abs(GT, 0); a.sub_l(0, 4)                     # er4 = ms gone
    a.mov_w_imm(0, 0); a.cmp_l_rr(5, 4); a.bcc('gt_set')                                    # over (or GLIDE off): 0
    a.mov_l_rr(5, 0); a.sub_l(4, 0)                                                          # er0 = ms left
    a.mov_w_from_abs(GSTART, 1); a.mov_b_imm(0, 'r6h'); a.mov_w_rr(1, 1); a.bpl('gt_pos')
    a.mov_b_imm(1, 'r6h'); a.mov_w_imm(0, 2); a.sub_w_rr(1, 2); a.mov_w_rr(2, 1)           # |GSTART|, sign in r6h
    a.label('gt_pos'); a.mulxu_w(1, 0); a.divxu_w(5, 0)                                     # r0 = |GSTART| * left / g
    a.cmp_b_imm(0, 'r6h'); a.beq('gt_set'); a.mov_w_imm(0, 2); a.sub_w_rr(0, 2); a.mov_w_rr(2, 0)
    a.label('gt_set')
    a.mov_w_from_abs(GOFF, 1); a.cmp_w_rr(0, 1); a.beq('gt_out'); a.mov_w_to_abs(0, GOFF)
    a.mov_b_from_abs(MV, 'r6l'); a.extu_w(6); a.extu_l(6); a.mov_l_rr(6, 1); a.add_l_imm(VKEY, 1); a.mov_b_ld(1, 'r4l')
    a.bsr16('voice_repitch')
    a.label('gt_out'); a.pop_l(6); a.pop_l(5); a.pop_l(4)
    a.label('gt_x'); a.rts()
    a.label('keys_padleds')                    # v1.91: held keys on the pad LEDs (pad p = key id p + 17)
    a.mov_w_imm(0, 2)
    for v in range(NV):
        nx = uniq('kpl')
        a.mov_b_from_abs(VPAD + v, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq(nx)
        a.add_b_imm(0x100 - (KEY_LO - KEYS_ROOT), 'r0l'); a.cmp_b_imm(16, 'r0l'); a.bcc(nx)
        a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0); a.mov_l_imm('bit16', 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 0); a.or_w_rr(0, 2)
        a.label(nx)
    a.mov_w_to_abs(2, KPNEW)
    a.label('pads_apply')                                       # pad LEDs := KPNEW (only the changed ones are written)
    a.mov_w_from_abs(KPNEW, 2); a.mov_w_from_abs(KPLED, 0); a.cmp_w_rr(2, 0); a.beq16('kpl_x')
    for p_ in range(16):
        nx, off = uniq('kpp'), uniq('kpf')
        a.mov_w_from_abs(KPNEW, 0); a.mov_w_from_abs(KPLED, 1); a.xor_w_rr(0, 1)
        if p_ < 8: a.btst_imm(p_, 'r1l')
        else: a.btst_imm(p_ - 8, 'r1h')
        a.beq(nx)
        if p_ < 8: a.btst_imm(p_, 'r0l')
        else: a.btst_imm(p_ - 8, 'r0h')
        a.beq(off)
        a.mov_w_imm(0x10 + p_, 0); a.jsr(LED_ON); a.bra(nx)
        a.label(off); a.mov_w_imm(0x10 + p_, 0); a.jsr(LED_OFF)
        a.label(nx)
    a.mov_w_from_abs(KPNEW, 0); a.mov_w_to_abs(0, KPLED)
    a.label('kpl_x'); a.rts()
    a.label('boot_lights')                                      # a 3-pad comet from pad 1 to 16, 30 ms a step
    a.mov_b_from_abs(BLSTEP, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('bl_x')
    a.mov_b_from_abs(KACTIVE, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.bne('bl_end')      # KEYS took the pads meanwhile
    a.jsr('now_ms1'); a.mov_l_from_abs(BLT, 2); a.sub_l(2, 1); a.cmp_l_imm(30, 1); a.bcs16('bl_x')
    a.jsr('now_ms1'); a.mov_l_to_abs(1, BLT)
    a.cmp_b_imm(19, 'r0l'); a.bcc('bl_done')
    a.inc_b('r0l'); a.mov_b_to_abs('r0l', BLSTEP); a.add_b_imm(0xFE, 'r0l')        # pads n-3 .. n-1 (bits)
    a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0); a.mov_l_imm('bl_tab', 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 0)
    a.mov_w_to_abs(0, KPNEW); a.bra16('pads_apply')
    a.label('bl_done'); set_byte(BLSTEP, 0); a.bra16('pads_give')
    a.label('bl_stop'); a.mov_b_from_abs(BLSTEP, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('bl_x')   # cut short: pads back
    set_byte(BLSTEP, 0); a.bra16('pads_give')
    a.label('bl_end'); set_byte(BLSTEP, 0)
    a.label('bl_x'); a.rts()
    a.label('pads_take')                                        # keep the stock's pad LEDs, then all off (ours now)
    a.mov_w_from_abs(LED_ROWS + 2, 0); a.mov_w_to_abs(0, KPSAVE)
    for p_ in range(16): a.mov_w_imm(0x10 + p_, 0); a.jsr(LED_OFF)
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, KPLED); a.rts()
    a.label('pads_give')                                        # the stock's pad LEDs back
    for p_ in range(16):
        on_, nx_ = uniq('kxo'), uniq('kxn')
        a.mov_w_from_abs(KPSAVE, 0); a.mov_w_from_abs(LED_MASKS + 2 * p_, 1); a.and_w_rr(1, 0); a.bne(on_)
        a.mov_w_imm(0x10 + p_, 0); a.jsr(LED_OFF); a.bra(nx_)
        a.label(on_); a.mov_w_imm(0x10 + p_, 0); a.jsr(LED_ON)
        a.label(nx_)
    a.rts()
    # Roland's "Please Insert Zip Disk" screen checks the drive again and again, dead for up to 16 resets (some 20 s) each time; we skip that screen, so
    # a drive that was not ready at power-on stayed lost until a power cycle. Here: read its registers only, now and then reset it,
    # and call Roland's check once it shows the signature of a drive that is there.
    a.label('disk_watch')
    a.mov_b_from_abs(DWN, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('dwa_x')
    a.mov_b_from_abs(DRIVE_PRESENT, 'r0l'); a.bne16('dwa_off')
    a.mov_b_from_abs(DISK_STATE, 'r0l'); a.bne16('dwa_off')
    a.mov_b_from_abs(PAGE, 'r0l'); a.mov_b_from_abs(DLATE, 'r0h'); a.beq('dwa_h'); a.mov_b_from_abs(LWP, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bne16('dwa_off'); a.bra('dwa_pg')    # v2.45: asked for on this page
    a.label('dwa_h'); a.cmp_b_imm(P_HOME, 'r0l'); a.bne16('dwa_off')                  # left home: maybe sampling without a disk,
    a.label('dwa_pg')
    a.jsr('now_ms0'); a.mov_l_from_abs(DWT, 1); a.sub_l(1, 0); a.cmp_l_imm(DW_MS, 0); a.bcs16('dwa_x')
    a.cmp_l_imm(3 * DW_MS, 0); a.bcc16('dwa_off')                                                  # (or was on a stock screen): never load over that
    a.jsr('now_ms0'); a.mov_l_to_abs(0, DWT)
    a.mov_b_from_abs(DWN, 'r1l'); a.add_b_imm(0xFF, 'r1l'); a.mov_b_to_abs('r1l', DWN)
    a.push_l(1); a.push_l(2); a.extu_w(1); a.extu_l(1); a.shll_l2(1); a.add_l_rr(1, 1); a.mov_l_imm(DWLOG + 8 * (DW_LOOKS - 1), 2); a.sub_l(1, 2)
    a.cmp_l_imm(DWLOG + 8 * DWLOG_N, 2); a.bcc('dwa_nl')
    a.mov_b_from_abs(DWN, 'r0l'); a.mov_b_st('r0l', 2); a.adds1(2)
    for r_ in (ATA_ALT, ATA_REG + 2, ATA_REG + 4, ATA_REG + 6, ATA_REG + 8, ATA_REG + 10, IDE_MODE): a.mov_b_from_abs(r_, 'r0l'); a.mov_b_st('r0l', 2); a.adds1(2)
    a.label('dwa_nl'); a.pop_l(2); a.pop_l(1)
    a.mov_b_from_abs(DLATE, 'r0l'); a.beq('dwa_sig')
    a.mov_b_from_abs(ATA_ALT, 'r0l'); a.cmp_b_imm(0x7F, 'r0l'); a.beq16('dwa_none'); a.cmp_b_imm(0xFF, 'r0l'); a.beq16('dwa_none')      # nothing on the cable
    a.mov_b_rr('r1l', 'r1l'); a.beq16('dwa_go')                                                    # the last look: let Roland try, whatever it shows
    a.label('dwa_sig')
    a.mov_b_from_abs(ATA_ALT, 'r0l'); a.btst_imm(7, 'r0l'); a.bne('dwa_rst')                       # busy
    a.mov_b_from_abs(ATA_REG + 4, 'r0h'); a.cmp_b_imm(1, 'r0h'); a.bne('dwa_rst')                 # after a reset: 1, 1 and
    a.mov_b_from_abs(ATA_REG + 6, 'r0h'); a.cmp_b_imm(1, 'r0h'); a.bne('dwa_rst')
    a.mov_b_from_abs(ATA_REG + 8, 'r0h'); a.cmp_b_imm(0x14, 'r0h'); a.bne('dwa_ata')              # 14 EB = a Zip,
    a.mov_b_from_abs(ATA_REG + 10, 'r0h'); a.cmp_b_imm(0xEB, 'r0h'); a.beq16('dwa_go'); a.bra('dwa_rst')
    a.label('dwa_ata'); a.cmp_b_imm(0, 'r0h'); a.bne('dwa_rst')                                   # 00 00 + status 5x = a card
    a.mov_b_from_abs(ATA_REG + 10, 'r0h'); a.cmp_b_imm(0, 'r0h'); a.bne('dwa_rst')
    a.and_b_imm(0xFD, 'r0l'); a.cmp_b_imm(0x50, 'r0l'); a.beq16('dwa_go')
    a.label('dwa_rst')                         # busy: a bus reset at every 4th look (8 s), read it at the next look
    a.btst_imm(7, 'r0l'); a.beq('dwa_rdy'); a.and_b_imm(3, 'r1l'); a.cmp_b_imm(3, 'r1l'); a.beq('dwa_bus'); a.rts()
    # v2.16: ready, but no signature after the ROM's 16 bus resets (hw: 50 / 03 01 FE FF, what an eject left): at every 2nd look ATAPI DEVICE RESET
    # and a bus reset in turns. A card refuses that command and keeps its registers.
    # v2.21: both with IDE_MODE's ATAPI bit set (hw: without it the ZuluIDE took 08h for command 00h), the bus reset in turns with and without it (a card)
    a.label('dwa_rdy')
    a.btst_imm(0, 'r1l'); a.beq16('dwa_x'); a.btst_imm(1, 'r1l'); a.bne('dwa_bus')
    a.mov_w_from_abs(IDE_MODE, 1); a.push_w(1); a.or_b_imm(0x08, 'r1h'); a.mov_w_to_abs(1, IDE_MODE)
    a.bsr('ds_dev'); a.pop_w(1); a.mov_w_to_abs(1, IDE_MODE); a.rts()
    a.label('dwa_bus')
    a.mov_b_rr('r1l', 'r0l'); a.mov_w_from_abs(IDE_MODE, 1); a.push_w(1)
    a.btst_imm(2, 'r0l'); a.beq('dwa_b0'); a.or_b_imm(0x08, 'r1h'); a.mov_w_to_abs(1, IDE_MODE)
    a.label('dwa_b0'); a.bsr('ds_bus'); a.pop_w(1); a.mov_w_to_abs(1, IDE_MODE)
    a.label('dwa_x'); a.rts()
    a.label('ds_dev')
    a.mov_w_imm(0xA000, 0); a.mov_w_to_abs(0, ATA_REG + 0x0C); a.mov_w_imm(0x0800, 0); a.mov_w_to_abs(0, ATA_REG + 0x0E); a.rts()
    a.label('ds_bus')
    a.mov_w_imm(0x0C00, 0); a.mov_w_to_abs(0, ATA_ALT)
    a.mov_w_imm(500, 0); a.label('dwa_p'); a.dec_w1(0); a.bne('dwa_p')                             # (needs 5 us)
    a.mov_w_imm(0x0800, 0); a.mov_w_to_abs(0, ATA_ALT); a.rts()
    # v2.21, last thing before an update writes the flash: a Zip type drive goes back to its power-on registers (1, 1, 14, EB) while the gate array is still
    # in ATAPI mode. The restart clears that bit, so the ROM's own resets do not reach the drive and it only looks at these registers. Keeps nothing.
    a.label('drive_sig')
    a.mov_b_from_abs(DRIVE_PRESENT, 'r0l'); a.beq('ds_x'); a.mov_b_from_abs(DRIVE_ATAPI, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne('ds_x')
    a.bclr_abs(2, 0xFFFF2E)                                                                        # the drive's interrupt off, as at 0xF2A
    a.mov_l_imm(400000, 1); a.label('ds_b'); a.mov_b_from_abs(ATA_ALT, 'r0l'); a.btst_imm(7, 'r0l'); a.beq('ds_r'); a.subs1(1); a.cmp_l_imm(0, 1); a.bne('ds_b')
    a.label('ds_r'); a.bsr('ds_dev'); a.bsr('ds_wait'); a.beq('ds_x')
    a.bsr('ds_bus'); a.bsr('ds_wait')
    a.label('ds_x'); a.rts()
    a.label('ds_wait')                         # Z set = not busy and the signature is there; gives up after a second or two (no clock here: the OS is being shut down)
    a.mov_l_imm(400000, 1)
    a.label('ds_l'); a.mov_b_from_abs(ATA_ALT, 'r0l'); a.btst_imm(7, 'r0l'); a.bne('ds_n')
    a.mov_b_from_abs(ATA_REG + 8, 'r0l'); a.cmp_b_imm(0x14, 'r0l'); a.bne('ds_n')
    a.mov_b_from_abs(ATA_REG + 10, 'r0l'); a.cmp_b_imm(0xEB, 'r0l'); a.beq('ds_y')
    a.label('ds_n'); a.subs1(1); a.cmp_l_imm(0, 1); a.bne('ds_l'); a.mov_b_imm(1, 'r0l')
    a.label('ds_y'); a.rts()
    a.label('dwa_go')
    a.jsr(DISK_CHECK)
    a.mov_b_from_abs(DISK_STATE, 'r0l'); a.beq('dwa_ny')
    set_byte(DWN, 0); set_byte(DISKLESS, 0); a.mov_b_from_abs(DLATE, 'r0l'); a.beq('dwa_ld'); set_byte(MSG, 0)
    a.label('dwa_ld'); a.jmp(DISK_GO)
    a.label('dwa_ny'); a.mov_b_from_abs(DLATE, 'r0l'); a.beq16('dwa_x')                              # not yet: next look
    a.mov_b_from_abs(DRIVE_PRESENT, 'r0l'); a.bne('dwa_em'); a.mov_b_from_abs(DWN, 'r0l'); a.bne16('dwa_x')
    a.label('dwa_none'); set_byte(DWN, 0); a.bset_abs(1, DLATE); set_byte(MSG, 4); a.jmp('draw')     # NO DISK
    a.label('dwa_em'); set_byte(DWN, 0); a.bsr16('late_in'); a.jmp('draw')                           # a drive, nothing in it
    a.label('dwa_off'); set_byte(DWN, 0); a.rts()

    # ---- v2.46: some songs have pan 0 (hard left) and FX send 0 for the pads, where a normal one has 64 and 80: the pads then play on the left output only. Both at 0 = never set: to the middle.
    a.label('pads_mid'); a.mov_b_from_abs(PADS_PAN, 'r0l'); a.bne('pmi_x'); a.mov_b_from_abs(PADS_FX, 'r0l'); a.bne('pmi_x')
    a.mov_b_imm(64, 'r0l'); a.mov_b_to_abs('r0l', PADS_PAN)
    a.label('pmi_x'); a._b(0x79, 0x0C, 0x1F, 0xFF); a.rts()                                            # mov.w #1FFF,e4 = what stood at the site

    # ---- v2.45: the start does not wait for the disk
    a.label('boot_disk')                       # in place of the disk check at power-on (0x11F0E6)
    a.mov_b_from_abs(BOOTHELD, 'r0l'); a.beq('bd_late'); a.jmp(DISK_CHECK)                            # a key was held at power-on (HOLD = update from the disk, PAD SAMPLING = format): as Roland does it
    a.label('bd_late'); set_byte(DLATE, 1)
    a.mov_b_imm(0, 'r0l'); a.jsr(0x106340)                                                             # what the disk check leaves when there is no drive
    a.mov_b_imm(0, 'r0l')
    for v in (DISK_STATE, 0x40F944, 0x40F936, DISK_CMD, DRIVE_PRESENT, DRIVE_ATAPI): a.mov_b_to_abs('r0l', v)
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, 0x40101E); a.mov_l_imm(0xFFFFFFFF, 0); a.mov_l_to_abs(0, 0x40F940); a.mov_b_to_abs('r0l', 0x40F938)
    a.mov_w_imm(0, 0); a.rts()
    a.label('late_open')                       # a page that needs the disk was opened: look for it, unless it was not found before. The caller draws
    a.mov_b_from_abs(DLATE, 'r0l'); a.and_b_imm(3, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne16('lo_x')
    a.mov_b_from_abs(DWN, 'r0l'); a.bne16('lo_x'); a.mov_b_from_abs(SWST, 'r0l'); a.bne16('lo_x')      # it is looking already
    a.mov_b_from_abs(PAGE, 'r0l'); a.mov_b_to_abs('r0l', LWP); set_byte(MSG, 12)
    a.mov_b_from_abs(DRIVE_PRESENT, 'r0l'); a.beq('lo_look'); a.mov_b_from_abs(DRIVE_ATAPI, 'r0l'); a.beq('lo_pl')
    a.bsr16('late_in'); set_byte(MSG, 12); a.rts()
    a.label('lo_pl'); set_byte(DRIVE_PRESENT, 0)
    a.label('lo_look'); set_byte(DWN, LATE_LOOKS); a.jsr('now_ms0'); a.sub_l_imm(DW_MS, 0); a.mov_l_to_abs(0, DWT)      # the first look at the next pass
    a.label('lo_x'); a.rts()
    a.label('late_in')                         # the drive is there: ask it for a card, a step at a time (sw_watch), on any page
    set_byte(SWCNT, 0); set_byte(SWPH, 0); set_byte(SWLOST, 0); set_byte(CPOUT, 1); set_byte(SWST, SW_IN); set_byte(MSG, 13); a.rts()
    a.label('late_key')                        # a pad, PAD SAMPLING or PLAY on HOME / MPC / LOOP: Z clear = it loads the disk instead
    a.mov_b_from_abs(DLATE, 'r0l'); a.and_b_imm(3, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne('lk2_no')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('lk2_no'); a.mov_b_from_abs(KEY_EVENT, 'r0l'); a.btst_imm(6, 'r0l'); a.bne('lk2_no')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_HOME, 'r0l'); a.beq('lk2_go'); a.cmp_b_imm(P_MPC, 'r0l'); a.beq('lk2_go'); a.cmp_b_imm(P_LOOP, 'r0l'); a.bne('lk2_no')
    a.label('lk2_go'); a.bsr16('late_open'); a.jsr('draw'); a.mov_b_imm(1, 'r0l'); a.rts()
    a.label('lk2_no'); a.cmp_b_rr('r0l', 'r0l'); a.rts()

    a.label('keys_idle')                       # every main-loop pass while on screen 5
    a.bsr16('disk_watch'); a.bsr16('sw_watch')
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('ki_nokn')
    a.bsr16('keys_knobs')
    a.label('ki_nokn')
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne16('ki_np')
    a.bsr16('ki_voices')                       # voices before any drawing: a draw costs milliseconds
    a.bsr16('keys_padleds')
    a.bsr16('lfo_tick')
    a.bsr16('arp_tick')
    a.bsr16('glide_tick')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_KEYS, 'r0l'); a.beq('ki_pg'); a.cmp_b_imm(P_KSET, 'r0l'); a.beq('ki_pg')
    a.cmp_b_imm(P_DDS, 'r0l'); a.bne16('ki_pout')
    a.label('ki_pg')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne16('ki_pout')
    k_since(KDRAW_T); a.cmp_l_imm(250, 0); a.bcc('ki_pdraw')
    a.mov_b_from_abs(KDIRTY, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.beq('ki_pout')
    a.cmp_l_imm(30, 0); a.bcs('ki_pout')
    a.label('ki_pdraw'); set_byte(KDIRTY, 0); a.jsr('now_ms0'); a.mov_l_to_abs(0, KDRAW_T); a.bsr16('draw')
    a.label('ki_pout'); a.rts()
    a.label('ki_np')
    a.mov_b_from_abs(KSTATE, 'r0l')            # monitor line: redraw 4x a second, except while waiting for the onset
    a.cmp_b_imm(KS_WAIT, 'r0l'); a.beq('ki_st'); a.cmp_b_imm(KS_REC0, 'r0l'); a.beq('ki_st')
    on_keys_page('ki_st')
    k_since(KDRAW_T); a.cmp_l_imm(250, 0); a.bcs('ki_st')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, KDRAW_T); a.bsr16('draw')
    a.label('ki_st')
    a.mov_b_from_abs(KSTATE, 'r0l')
    a.cmp_b_imm(KS_WAIT, 'r0l'); a.beq('ki_wait')
    a.cmp_b_imm(KS_REC0, 'r0l'); a.beq16('ki_rec0')
    a.cmp_b_imm(KS_REC, 'r0l'); a.beq16('ki_rec')
    a.cmp_b_imm(KS_PLAY, 'r0l'); a.beq16('ki_voices')
    a.rts()
    a.label('ki_wait')                         # the DSP reports |input| (saturated) in the readback bytes
    a.bsr16('keys_signal'); a.mov_w_rr(0, 0); a.bne('ki_sig')
    k_since(KREC_T0); a.cmp_l_imm(2000, 0); a.bcs16('ki_out')                        # no sound in 2 s: give up
    a.bsr16('keys_rec_stop'); set_byte(KSTATE, KS_IDLE); a.bra16('ki_redraw')
    a.label('ki_sig')
    dsp_coef('age_g', 0)                                                             # age := 0 (held one pass)
    a.jsr('now_ms0'); a.mov_l_to_abs(0, KTICK)
    set_byte(KSTATE, KS_REC0); a.rts()
    a.label('ki_rec0')
    a.jsr('now_ms0'); a.mov_l_from_abs(KTICK, 1); a.cmp_l_rr(1, 0); a.beq16('ki_out')   # next ms
    dsp_coef('age_g', 64)
    a.jsr('now_ms0'); a.mov_l_to_abs(0, KREC_T0)
    set_byte(KSTATE, KS_REC); a.bra16('ki_redraw')
    a.label('ki_rec')
    k_since(KREC_T0); a.mov_l_from_abs(KREC_MS, 1); a.cmp_l_rr(1, 0); a.bcs16('ki_out')
    a.bsr16('keys_rec_stop'); set_byte(KSTATE, KS_PLAY)                              # pads + tracks keep playing:
    dsp_coef('age_e_g', 0); set_byte(KAEP, 1); a.jsr('now_ms0'); a.mov_l_to_abs(0, KAE_T)   # AGE_E := 0 (reverse)
    a.bsr16('keys_loop_setup')
    a.bsr16('keys_thru_apply')                                                       # 4 disk voices + 8 KEYS voices
    a.label('ki_redraw')
    on_keys_page('ki_out')
    a.bsr16('draw')
    a.label('ki_out'); a.rts()
    a.label('ki_voices'); a.push_l(2)
    for v in range(NV):                        # idle voices hard-muted: level smoothing 0 (L = t * 512 = 0 exactly), the
        nx, um = uniq('vm'), uniq('vmu')       # phase held at 0 (reads one fixed word = DC) and (v1.81) both oscillators
                                               # frozen (phase feedback 0: phase = increment = DC; hw droned the last
                                               # notes' saw like v1.71 did the samples); back on as soon as busy
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.mov_b_from_abs(VMUTE + v, 'r0h')
        a.cmp_b_imm(0, 'r0l'); a.bne(um)
        a.cmp_b_imm(0, 'r0h'); a.bne16(nx)
        dsp_coef('v%d_lvlk' % v, 0); dsp_coef('v%d_g' % v, 0)
        dsp_coef('v%d_og' % v, 0); dsp_coef('v%d_og2' % v, 0); set_byte(VMUTE + v, 1); a.bra16(nx)
        a.label(um); a.cmp_b_imm(0, 'r0h'); a.beq16(nx)
        dsp_coef('v%d_lvlk' % v, 63); dsp_coef('v%d_og' % v, 64); dsp_coef('v%d_og2' % v, 64); set_byte(VMUTE + v, 0)
        a.label(nx)
    a.mov_b_from_abs(KAEP, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('kv_drain')        # AGE_E reset held >= 1 ms: release
    k_since(KAE_T); a.cmp_l_imm(2, 0); a.bcs('kv_drain')
    dsp_coef('age_e_g', 64); set_byte(KAEP, 0)
    a.label('kv_drain')                        # MIDI notes queued by the trampolines: (key, velocity) pairs
    a.mov_b_from_abs(MRD, 'r0l'); a.mov_b_from_abs(MWR, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.beq('kv_tick')
    a.mov_b_rr('r0l', 'r1l'); a.add_b_imm(1, 'r1l'); a.and_b_imm(15, 'r1l'); a.mov_b_to_abs('r1l', MRD)
    a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0); a.add_l_imm(MRING, 0); a.mov_l_rr(0, 2)
    a.mov_b_ld_disp(1, 2, 'r1l'); a.extu_w(1); a.extu_l(1); a.mov_l_imm('vel_tab', 0); a.add_l_rr(0, 1)
    a.mov_b_ld(1, 'r1l')                                                             # r1l = level for the velocity
    a.mov_b_ld(2, 'r0l')                                                             # r0l = key
    a.cmp_b_imm(0, 'r1l'); a.beq('kv_off')
    a.bsr16('arp_on'); a.bra('kv_drain')
    a.label('kv_off'); a.bsr16('arp_off'); a.bra('kv_drain')
    a.label('kv_tick')                         # note-ons wrote g = 0 (phase reset); start them once it has held
    k_since(KTICK); a.cmp_l_imm(2, 0); a.bcs16('kv_rel')                             # >= 1 full ms (44 samples)
    for v in range(NV):
        nx = uniq('kv')
        att = uniq('kva')
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne16(nx)
        dsp_coef('v%d_g' % v, 64)
        a.mov_b_from_abs(KATT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16(att)
        a.mov_b_from_abs(VTGT + v, 'r0l'); a.mov_b_to_abs('r0l', VLVL + v); dsp_voice_level(v); set_byte(VSTATE + v, 2)
        a.bra16(nx)
        a.label(att); set_byte(VLVL + v, 0); set_byte(VSTATE + v, 4)                 # attacking (level 0 already)
        a.label(nx)
    a.mov_b_from_abs(KATT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('kv_att_out')    # attack ramp
    a.extu_w(0); a.extu_l(0); a.mov_l_imm('att_per', 2); a.add_l_rr(0, 2); a.mov_b_ld(2, 'r2l'); a.extu_w(2); a.extu_l(2)
    ramp_steps(KATT_T, 'att_inc', KATT, 'kv_att_out')
    for v in range(NV):
        nx, keep = uniq('kat'), uniq('kak')
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(4, 'r0l'); a.bne16(nx)
        a.mov_b_from_abs(VLVL + v, 'r0l'); a.add_b_rr('r2l', 'r0l'); a.mov_b_from_abs(VTGT + v, 'r1l')
        a.cmp_b_rr('r1l', 'r0l'); a.bcs(keep)                                        # still below the target
        a.mov_b_rr('r1l', 'r0l'); a.mov_b_imm(2, 'r1h'); a.mov_b_to_abs('r1h', VSTATE + v)
        a.label(keep); a.mov_b_to_abs('r0l', VLVL + v); dsp_voice_level(v)
        a.label(nx)
    a.label('kv_att_out')
    a.bsr16('keys_loop')
    for v in range(NV):                        # sample ran out: stop (past the end the delay RAM holds old takes)
        nx = uniq('ke')
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bcs16(nx)       # 0 idle, 1 not started yet
        a.jsr('now_ms0'); a.mov_l_from_abs(VEND + 4 * v, 1); a.cmp_l_rr(1, 0); a.bcs16(nx)
        dsp_coef('v%d_t' % v, 0); set_byte(VLVL + v, 0); set_byte(VSTATE + v, 0); set_byte(VPAD + v, 0xFF)
        set_byte(KDIRTY, 1)
        a.label(nx)
    a.label('kv_rel')                          # release ramp: every REL_STEP[KREL] ms a released voice drops one level
    a.mov_b_from_abs(KREL, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('rel_step', 2); a.add_l_rr(0, 2)
    a.mov_b_ld(2, 'r2l'); a.extu_w(2); a.extu_l(2)
    a.mov_w_rr(2, 2); a.bne('kv_rp')                                                 # release 0 ms: all at once
    a.mov_b_imm(48, 'r2l'); a.bra16('kv_rv')                                         # (else state 3 forever)
    a.label('kv_rp')
    ramp_steps(KREL_T, None, None, 'kv_out')                                         # r2l = levels to drop
    a.label('kv_rv')
    for v in range(NV):
        nx, wr, pos = uniq('kr'), uniq('krw'), uniq('krp')
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.bne(nx)
        a.mov_b_from_abs(VLVL + v, 'r0h')                                            # (level 0 already: idle now)
        a.sub_b_rr('r2l', 'r0h'); a.bcc(pos); a.mov_b_imm(0, 'r0h')
        a.label(pos); a.mov_b_to_abs('r0h', VLVL + v); a.cmp_b_imm(0, 'r0h'); a.bne(wr)
        set_byte(VSTATE + v, 0)
        a.label(wr); dsp_voice_level(v)
        a.label(nx)
    a.label('kv_out'); a.bsr16('kv_env'); a.pop_l(2); a.rts()

    a.label('la_reset')                        # voice r6l: if LA faded its sample, the sample level is SAMPLE again
    a.push_l(1); a.push_l(2)
    ld_b(VLAS, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('lar_out')
    a.mov_b_imm(0, 'r0l'); st_b('r0l', VLAS)
    a.mov_b_from_abs(KMXS, 'r0h'); a.shll_b('r0h'); a.shll_b('r0h'); a.mov_b_imm(MXS_SHSEL, 'r0l'); a.mov_w_rr(0, 8)
    dsp_voice_coef('mxs')
    a.label('lar_out'); a.pop_l(2); a.pop_l(1); a.rts()

    a.label('kv_env')                          # v1.9: DECAY to SUSTAIN, LA sample fade, filter envelope (every pass)
    a.mov_b_from_abs(KDEC, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('dec_per', 2); a.add_l_rr(0, 2)
    a.mov_b_ld(2, 'r2l'); a.extu_w(2); a.extu_l(2)
    a.mov_w_rr(2, 2); a.bne('kve_d')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, KDEC_T); a.bra16('kve_la')          # off: keep its clock fresh
    a.label('kve_d')
    ramp_steps(KDEC_T, None, None, 'kve_la')                                           # r2l = levels to drop
    for v in range(NV):                        # held voices step their target down to VSUS (state 6 fades in to it)
        nx, go, cl, st = uniq('kd'), uniq('kdg'), uniq('kdc'), uniq('kds')
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq(go); a.cmp_b_imm(6, 'r0l'); a.bne16(nx)
        a.label(go)
        a.mov_b_from_abs(VTGT + v, 'r0l'); a.mov_b_from_abs(VSUS + v, 'r1l')
        a.cmp_b_rr('r0l', 'r1l'); a.bcc16(nx)                                          # at / below sustain already
        a.sub_b_rr('r2l', 'r0l'); a.bcs(cl)
        a.cmp_b_rr('r1l', 'r0l'); a.bcc(st)
        a.label(cl); a.mov_b_rr('r1l', 'r0l')
        a.label(st); a.mov_b_to_abs('r0l', VTGT + v)
        a.mov_b_from_abs(VSTATE + v, 'r1l'); a.cmp_b_imm(2, 'r1l'); a.bne16(nx)
        a.mov_b_to_abs('r0l', VLVL + v); dsp_voice_level(v)
        a.label(nx)
    a.label('kve_la')                          # LA: LA TIME after the start the sample fades out over FADE (cut at its end)
    for v in range(NV):
        nx, cut, wr = uniq('kl'), uniq('klc'), uniq('klw')
        a.mov_b_from_abs(VLAS + v, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne16(nx)
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16(nx)
        a.jsr('now_ms0'); a.mov_l_from_abs(VSEND + 4 * v, 1); a.cmp_l_rr(1, 0); a.bcc16(cut)
        a.mov_l_from_abs(VLAT + 4 * v, 1); a.cmp_l_rr(1, 0); a.bcs16(nx)               # not yet
        a.sub_l(1, 0)                                                                  # er0 = ms into the fade
        a.mov_b_from_abs(KLAF, 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_rr(1, 1)
        a.mov_l_imm('laf_ms', 2); a.add_l_rr(1, 2); a.mov_w_ld(2, 2); a.extu_l(2)          # er2 = fade length
        a.cmp_l_rr(2, 0); a.bcc16(cut)                                                 # fade over
        a.mov_l_rr(2, 1); a.sub_l(0, 1)                                                # er1 = ms left
        a.mov_b_from_abs(KMXS, 'r0l'); a.extu_w(0); a.add_w_rr(0, 0); a.add_w_rr(0, 0)  # r0 = SAMPLE x 4
        a.mulxu_w(1, 0); a.divxu_w(2, 0); a.bra(wr)                                    # r0 = level * left / fade
        a.label(cut); set_byte(VLAS + v, 2); a.mov_b_imm(0, 'r0l')
        a.label(wr)
        a.mov_b_from_abs(VLAC + v, 'r1l'); a.cmp_b_rr('r0l', 'r1l'); a.beq16(nx)
        a.mov_b_to_abs('r0l', VLAC + v)
        a.mov_b_rr('r0l', 'r0h'); a.mov_b_imm(MXS_SHSEL, 'r0l'); a.mov_w_rr(0, 8)
        a.mov_w_imm(dsp_addr('v%d_mxs' % v), 0); a.jsr('own_coef')
        a.label(nx)
    # filter envelope (one filter on the voice sum: each note-on restarts it): cutoff = knob A + env, env decays
    a.mov_b_from_abs(KNOB, 'r0l'); a.cmp_b_imm(127, 'r0l'); a.beq16('kve_out')         # filter off
    a.mov_b_from_abs(KFE_CUR, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('kve_fw')
    a.mov_b_from_abs(KFDEC, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('fdec_per', 2); a.add_l_rr(0, 2)
    a.mov_b_ld(2, 'r2l'); a.extu_w(2); a.extu_l(2)
    a.mov_w_rr(2, 2); a.bne('kve_fr'); set_byte(KFE_CUR, 0); a.bra16('kve_fw')            # FLT DEC off: back at once
    a.label('kve_fr')
    ramp_steps(KFE_T, None, None, 'kve_fw')                                            # r2l = steps of 2 units
    a.mov_b_from_abs(KFE_CUR, 'r0l'); a.add_b_rr('r2l', 'r2l'); a.sub_b_rr('r2l', 'r0l'); a.bcc('kve_fs')
    a.mov_b_imm(0, 'r0l')
    a.label('kve_fs'); a.mov_b_to_abs('r0l', KFE_CUR)
    a.label('kve_fw')
    a.mov_b_from_abs(KNOB, 'r0l'); a.mov_b_from_abs(KFE_CUR, 'r1l'); a.add_b_rr('r1l', 'r0l'); a.bcs('kve_fc')
    a.cmp_b_imm(127, 'r0l'); a.bcs('kve_fk')
    a.label('kve_fc'); a.mov_b_imm(126, 'r0l')
    a.label('kve_fk')
    a.mov_b_from_abs(FLFO, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.beq('kve_fl'); a.bmi('kve_fn')   # + LFO (v1.92), 0..126
    a.add_b_rr('r1l', 'r0l'); a.cmp_b_imm(127, 'r0l'); a.bcs('kve_fl'); a.mov_b_imm(126, 'r0l'); a.bra('kve_fl')
    a.label('kve_fn'); a.mov_b_imm(0, 'r2l'); a.sub_b_rr('r1l', 'r2l'); a.sub_b_rr('r2l', 'r0l'); a.bcc('kve_fl')
    a.mov_b_imm(0, 'r0l')
    a.label('kve_fl')
    a.mov_b_from_abs(KFE_LAST, 'r1l'); a.cmp_b_rr('r0l', 'r1l'); a.beq('kve_out')
    a.mov_b_to_abs('r0l', KFE_LAST); a.bsr16('keys_cut_env')
    a.label('kve_out'); a.rts()

    # ---- MIDI: the stock note-on / note-off handlers are replaced by these while KEYS plays (table 0x164B88) ----
    a.label('m_on_tr')                         # r0l = channel; note at MIDI_NOTE, velocity at MIDI_VEL
    a.cmp_b_imm(14, 'r0l'); a.bcs('m_on_k'); a.bra16('rk_on')                      # channels 15 / 16: remote keys
    a.label('m_on_k')
    a.mov_b_from_abs(KACTIVE, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.beq('m_on_stock')
    a.mov_b_from_abs(KSTATE, 'r1l'); a.cmp_b_imm(KS_PLAY, 'r1l'); a.bne('m_on_stock')
    a.mov_b_from_abs(MIDI_VEL, 'r1l'); a.bra('m_queue')
    a.label('m_on_stock'); a.jmp(STOCK_M_ON)
    a.label('m_off_tr')
    a.cmp_b_imm(14, 'r0l'); a.bcs('m_off_k'); a.bra16('rk_off')
    a.label('m_off_k')
    a.mov_b_from_abs(KACTIVE, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.beq('m_off_stock')
    a.mov_b_from_abs(KSTATE, 'r1l'); a.cmp_b_imm(KS_PLAY, 'r1l'); a.bne('m_off_stock')
    a.mov_b_imm(0, 'r1l'); a.bra('m_queue')
    a.label('m_off_stock'); a.jmp(STOCK_M_OFF)
    a.label('m_queue')                         # r1l = velocity (0 = off): ring[MWR] = (note - 36, velocity)
    a.mov_b_from_abs(MIDI_NOTE, 'r0l'); a.add_b_imm((-MIDI2KEY) & 0xFF, 'r0l')
    a.cmp_b_imm(NKEYS, 'r0l'); a.bcc('m_out')                                      # outside the 5 octaves: ignore
    a.push_l(2)
    a.mov_b_from_abs(MWR, 'r2l'); a.extu_w(2); a.extu_l(2); a.add_l_rr(2, 2); a.add_l_imm(MRING, 2)
    a.mov_b_st('r0l', 2); a.mov_b_st_disp('r1l', 1, 2)
    a.mov_b_from_abs(MWR, 'r0l'); a.add_b_imm(1, 'r0l'); a.and_b_imm(15, 'r0l'); a.mov_b_to_abs('r0l', MWR)
    a.pop_l(2)
    a.label('m_out'); a.rts()
    # ---- v1.99 MIDI talk-back: channel 16 CCs = registers / command (stock CC handler for every other channel) ----
    a.label('m_cc_tr')                         # r0l = channel, controller @MIDI_NOTE, value @MIDI_VEL
    a.cmp_b_imm(15, 'r0l'); a.beq('rmc_16'); a.jmp(STOCK_M_CC)
    a.label('rmc_16'); a.push_l(1)
    a.mov_b_from_abs(MIDI_NOTE, 'r1l'); a.mov_b_from_abs(MIDI_VEL, 'r1h')
    a.cmp_b_imm(30, 'r1l'); a.bne('rmc_reg'); a.cmp_b_imm(4, 'r1h'); a.bcs('rmc_own'); a.jsr(touch_os.BASE + 4); a.bra('rmc_x')   # v2.43: from the touch screen
    a.label('rmc_own'); a.mov_b_to_abs('r1h', RM_CMD); a.bra('rmc_x')   # run it in the main loop
    a.label('rmc_reg'); a.add_b_imm((-20) & 0xFF, 'r1l'); a.cmp_b_imm(8, 'r1l'); a.bcc('rmc_x')   # CC 20-27
    a.mov_b_rr('r1l', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_imm(RM_REG, 0); a.mov_b_st('r1h', 0)
    a.label('rmc_x'); a.pop_l(1); a.rts()
    a.label('rm_tx')                           # r0l -> MIDI OUT (wait TDRE, write TDR, clear TDRE: as the stock THRU)
    a.btst_abs(7, SCI0_SSR); a.beq('rm_tx'); a.mov_b_to_abs('r0l', SCI0_TDR); a.bclr_abs(7, SCI0_SSR); a.rts()
    a.label('rm_hex')                          # r0l -> two nibbles (high first); keeps er0
    a.push_l(0); a.mov_b_rr('r0l', 'r0h')
    for _ in range(4): a.shlr_b('r0l')
    a.bsr16('rm_tx'); a.mov_b_rr('r0h', 'r0l'); a.and_b_imm(15, 'r0l'); a.bsr16('rm_tx'); a.pop_l(0); a.rts()
    def rm_send(*bs):
        for b_ in bs: a.mov_b_imm(b_, 'r0l'); a.bsr16('rm_tx')
    a.label('rm_exec')                         # main loop (rk_getkey): run RM_CMD, reply, clear it; keeps er1-er3
    a.push_l(1); a.push_l(2); a.push_l(3)
    a.mov_b_from_abs(RM_CMD, 'r3h'); a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', RM_CMD)
    a.mov_l_imm(0, 2)                          # er2 = address from CC 20-23, er1 = length from CC 24-25
    for i in range(4):
        if i: a.shll_l2(2); a.shll_l2(2); a.shll_l2(2); a.shll_l(2)            # << 7
        a.mov_b_from_abs(RM_REG + i, 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 2)
    a.mov_b_from_abs(RM_REG + 4, 'r1l'); a.mov_b_imm(0, 'r1h'); a.shll_w(1)
    for _ in range(6): a.shll_w(1)
    a.mov_b_from_abs(RM_REG + 5, 'r0l'); a.extu_w(0); a.add_w_rr(0, 1); a.extu_l(1)
    a.cmp_b_imm(3, 'r3h'); a.beq16('rme_ping'); a.cmp_b_imm(1, 'r3h'); a.beq16('rme_peek'); a.cmp_b_imm(2, 'r3h'); a.beq16('rme_poke')
    a.label('rme_err'); rm_send(0xF0, 0x7D, 0x08, 0x7F, 0xF7); a.bra16('rme_x')
    a.label('rme_ping'); rm_send(0xF0, 0x7D, 0x08, 0x03)
    a.mov_b_imm(VERSION >> 8, 'r0l'); a.bsr16('rm_hex'); a.mov_b_imm(VERSION & 0xFF, 'r0l'); a.bsr16('rm_hex')
    rm_send(0xF7); a.bra16('rme_x')
    a.label('rme_peek')
    a.cmp_l_imm(0x100000, 2); a.bcs16('rme_err')                                      # below the flash image
    a.mov_l_rr(1, 0); a.add_l_imm(-1 & 0xFFFFFFFF, 0); a.cmp_l_imm(2048, 0); a.bcc16('rme_err')   # len 1..2048
    a.mov_l_rr(2, 0); a.add_l_rr(1, 0); a.cmp_l_imm(0x800001, 0); a.bcc16('rme_err')   # end within flash + RAM
    rm_send(0xF0, 0x7D, 0x08, 0x01)
    for i in range(6): a.mov_b_from_abs(RM_REG + i, 'r0l'); a.bsr16('rm_tx')           # echo address + length
    a.label('rme_pl'); a.mov_b_ldinc(2, 'r0l'); a.bsr16('rm_hex'); a.dec_w1(1); a.bne('rme_pl')
    rm_send(0xF7); a.bra16('rme_x')
    a.label('rme_poke')
    a.cmp_l_imm(RAM_BASE, 2); a.bcs16('rme_err'); a.cmp_l_imm(RAM_BASE + 0x2000, 2); a.bcc16('rme_err')   # our RAM only
    a.mov_b_from_abs(RM_REG + 6, 'r0l'); a.mov_b_from_abs(RM_REG + 7, 'r0h'); a.and_b_imm(1, 'r0h')
    for _ in range(7): a.shll_b('r0h')
    a.or_b_rr('r0h', 'r0l'); a.mov_b_st('r0l', 2)
    rm_send(0xF0, 0x7D, 0x08, 0x02)
    for i in range(4): a.mov_b_from_abs(RM_REG + i, 'r0l'); a.bsr16('rm_tx')
    a.mov_b_ld(2, 'r0l'); a.bsr16('rm_hex'); rm_send(0xF7)
    a.label('rme_x'); a.pop_l(3); a.pop_l(2); a.pop_l(1); a.rts()
    a.label('cd_go')                           # LAB > PARTITIONS > SWITCH = YES
    a.mov_b_from_abs(CDGO, 'r0l'); a.mov_b_rr('r0l', 'r0l'); a.beq('cdg_x'); set_byte(CDGO, 0)
    a.mov_b_from_abs(CF_STUB2, 'r0l'); a.beq('cdg_x')                    # no CF patch in this image
    a.mov_b_from_abs(0x401014, 'r0l'); a.bne('cdg_x')                    # a Zip
    a.mov_b_from_abs(0x40F937, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('cdg_x')                  # no disk open
    a.mov_b_from_abs(CDWANT, 'r0l'); a.mov_b_from_abs(CF_PNOW, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.beq('cdg_x')   # open already
    a.mov_b_from_abs(CF_PNOW + 1, 'r0h'); a.cmp_b_rr('r0l', 'r0h'); a.bcs('cdg_x')            # the card has less
    a.add_b_imm(0xFF, 'r0l'); a.mov_b_imm(0x53, 'r0h'); a.mov_w_to_abs(0, CDSW)
    a.mov_b_from_abs(SONGCONF, 'r0l'); a.mov_b_to_abs('r0l', CDOLD); set_byte(SONGCONF, 1)   # with it off the song's changes would go without a word
    a.mov_w_imm(2, 0); a.jsr(FORCE_SCREEN)                               # the stock eject screen
    a.label('cdg_x'); a.rts()
    # ---- v2.20 card swap with the power on. The song is asked for and saved by the stock eject screen, then the disk is closed WITHOUT the eject command (a
    # ZuluIDE takes that as "next image"). From there on the home menu looks at the drive a step at a time, never waiting for it.
    a.label('up_row')                          # LAB > UPDATE > OVER WI-FI changed
    a.mov_b_from_abs(wu_os.REMKEY, 'r0l'); a.beq('upr_ok'); a.mov_b_from_abs(wu_os.AUTO, 'r0l'); a.mov_b_to_abs('r0l', UPROW); a.rts()       # by a remote key: no
    a.label('upr_ok'); a.mov_b_from_abs(UPROW, 'r0l')
    a.label('up_set'); a.cmp_b_imm(1, 'r0l'); a.beq('upr_1'); a.mov_b_imm(0, 'r0l')
    a.label('upr_1'); a.mov_b_to_abs('r0l', wu_os.AUTO); a.mov_b_to_abs('r0l', UPROW); a.beq('upr_0'); a.mov_b_imm(0x80, 'r0l')
    a.label('upr_0'); a.mov_b_to_abs('r0l', wu_os.AUTOST); a.rts()
    a.label('sw_go')                           # LAB > CARD > SWAP CARD = YES
    a.mov_b_from_abs(SWGO, 'r0l'); a.beq16('swg_x'); set_byte(SWGO, 0)
    for v in (MSTATE, LRUN, KACTIVE): a.mov_b_from_abs(v, 'r0l'); a.bne16('swg_no')
    a.mov_b_from_abs(DISK_STATE, 'r0l'); a.beq16('swg_none'); a.cmp_b_imm(2, 'r0l'); a.beq('swg_ask')
    a.bsr16('sw_shut'); a.bra16('swg_home')                              # not formatted: nothing to save
    a.label('swg_ask'); set_byte(SWCNT, 0)
    a.bsr16('sw_here'); a.bne('swg_out'); a.bsr16('sw_sum'); a.bne('swg_out')
    for o in (0, 4): a.mov_l_from_abs(SWNEW + o, 0); a.mov_l_to_abs(0, SWSUM + o)                      # this is the card the song belongs to
    a.bra('swg_in')
    a.label('swg_out'); a.bsr16('sw_lost'); a.bra16('swg_home')                     # v2.22: the card is out already
    a.label('swg_in')
    a.mov_b_from_abs(0x401014, 'r0l'); a.bne('swg_qu'); a.mov_w_imm(0x5500, 0)                         # a plain card: mark its registers, so that sw_medium can tell
    for r in (4, 6, 8): a.mov_w_to_abs(0, ATA_REG + r)
    set_byte(SWCNT, 0x55); a.label('swg_qu')
    a.mov_w_imm(0x5304, 0); a.mov_w_to_abs(0, CDSW)
    a.mov_b_from_abs(SONGCONF, 'r0l'); a.mov_b_to_abs('r0l', CDOLD); set_byte(SONGCONF, 1)
    a.mov_w_imm(2, 0); a.jmp(FORCE_SCREEN)                               # the stock eject screen
    a.label('swg_none')                        # no disk open: look for one now
    set_byte(SWCNT, 0); set_byte(PAGE, P_HOME); set_byte(DWN, 0); set_byte(SWST, SW_OFF)
    a.mov_b_from_abs(DRIVE_PRESENT, 'r0l'); a.beq('swg_look'); a.mov_b_from_abs(0x401014, 'r0l'); a.beq('swg_look')
    set_byte(SWST, SW_IN); set_byte(MSG, 8); a.bra('swg_home')
    a.label('swg_look'); set_byte(DRIVE_PRESENT, 0); a.bsr16('sw_open'); a.mov_b_from_abs(DISK_STATE, 'r0l'); a.bne('swg_x')
    set_byte(MSG, 4)                                                     # NO DISK
    a.label('swg_home'); a.jmp('draw')                                   # (opening our screen again would be leaving it: swap over)
    a.label('swg_no'); set_byte(MSG, 10); a.jmp('draw')
    a.label('swg_x'); a.rts()
    a.label('sw_eject')                        # the eject screen's last step
    a.mov_w_imm(0, 0); a.mov_w_to_abs(0, CDSW); a.bsr16('cd_rest')
    a.bsr16('sw_here'); a.bne16('sw_lost')                               # v2.22: no card. A save would fail
    a.bsr16('sw_sum'); a.bne16('sw_lost')                                # unreadable, or another card than at the question: it would get the old song
    for o in (0, 4): a.mov_l_from_abs(SWNEW + o, 0); a.mov_l_from_abs(SWSUM + o, 1); a.cmp_l_rr(1, 0); a.bne16('sw_lost')
    a.mov_w_from_abs(CD_FLAG, 0); a.jsr(0x14845A)                        # save as the eject does
    a.label('sw_shut')
    a.jsr(0x106142)                                                      # the drive is done writing
    set_byte(DISK_CMD, 0); a.jsr(0x12F476); set_byte(DISK_STATE, 0)      # as 0x14841A, without the eject command
    a.mov_w_from_abs(0x42790C, 0); a.and_b_imm(0xFE, 'r0h'); a.and_b_imm(0x7F, 'r0l'); a.mov_w_to_abs(0, 0x42790C)
    a.jsr(0x13405E)                                                      # forget the song list: it is the old card's
    set_byte(PAGE, P_HOME); set_byte(DWN, 0); set_byte(SWCNT, 0); set_byte(SWPH, 0); set_byte(SWLOST, 0)
    a.mov_b_from_abs(0x401014, 'r0l'); a.beq('sws_pl')
    set_byte(SWST, SW_SHUT); set_byte(MSG, 7); a.rts()
    a.label('sws_pl')                          # a plain card: spoil its registers. Power-on puts 1 1 0 0 there, so that means another card
    a.mov_w_imm(0x5500, 0)
    for r in (4, 6, 8): a.mov_w_to_abs(0, ATA_REG + r)
    set_byte(DRIVE_PRESENT, 0); set_byte(SWST, SW_PLAIN); set_byte(MSG, 9); a.rts()                    # the caller goes on: no disk, home menu

    a.label('sw_lost')                         # closed without saving; the swap goes on
    a.bsr16('sw_shut'); set_byte(MSG, 11); set_byte(SWLOST, 2); a.jsr('now_ms0'); a.mov_l_to_abs(0, SWLT)          # says so for 4 s, then what to do
    a.mov_b_from_abs(SWST, 'r0l'); a.cmp_b_imm(SW_PLAIN, 'r0l'); a.bne('swl_x')                        # a plain card that is in already is not sw_shut's old one: power-on registers,
    a.mov_w_imm(0x0100, 0)                                                                             # so that the watch opens it
    for r in (4, 6): a.mov_w_to_abs(0, ATA_REG + r)
    a.mov_w_imm(0, 0)
    for r in (8, 10): a.mov_w_to_abs(0, ATA_REG + r)
    a.label('swl_x'); a.rts()

    a.label('sw_said')                         # every main loop pass at home, whatever the drive does: after 4 s the message goes on to what to do now. SWLOST 2 -> 1
    a.mov_b_from_abs(SWLOST, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('swd_x'); a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_HOME, 'r0l'); a.bne('swd_x')
    a.jsr('now_ms0'); a.mov_l_from_abs(SWLT, 1); a.sub_l(1, 0); a.cmp_l_imm(4000, 0); a.bcs('swd_x')
    set_byte(SWLOST, 1); a.mov_b_imm(8, 'r0h'); a.mov_b_from_abs(SWST, 'r0l'); a.cmp_b_imm(SW_PLAIN, 'r0l'); a.bne('swd_m'); a.mov_b_imm(9, 'r0h')
    a.label('swd_m'); a.mov_b_to_abs('r0h', MSG); a.jmp('draw')
    a.label('swd_x'); a.rts()

    a.label('sw_here')                         # Z set = a card is in. "Changed" is asked again: it is given once and Roland's poll (0x1060C6) may have had it, so the contents decide (sw_sum)
    a.bsr16('sw_medium'); a.beq('swh_x'); a.cmp_b_imm(6, 'r0l'); a.bne('swh_x'); a.bsr16('sw_medium')
    a.label('swh_x'); a.rts()

    a.label('sw_sum')                          # Z set = all read; SWNEW = sum and sum of sums over the boot sector, the first FAT and the root directory
    for r in (2, 3, 4, 5, 6): a.push_l(r)
    a.mov_l_imm(0, 5); a.mov_l_imm(0, 6)
    a.mov_l_from_abs(VOL0 + 6, 3); a.mov_l_rr(3, 4); a.add_l_imm(1, 4); a.bsr16('swu_run'); a.bne('swu_x')
    a.mov_l_from_abs(VOL0 + 14, 3); a.mov_l_from_abs(VOL0 + 18, 4); a.bsr16('swu_run'); a.bne('swu_x')
    a.mov_l_from_abs(VOL0 + 22, 3); a.mov_l_from_abs(VOL0 + 28, 4); a.bsr16('swu_run'); a.bne('swu_x')
    a.mov_l_to_abs(5, SWNEW); a.mov_l_to_abs(6, SWNEW + 4)
    a.label('swu_x')
    for r in (6, 5, 4, 3, 2): a.pop_l(r)
    a.cmp_b_imm(0, 'r0l'); a.rts()
    a.label('swu_run')                         # sectors er3 to er4 - 1, 32 KB at a time into the mount's buffer; r0l = 0, Z = fine
    a.mov_l_rr(4, 0); a.sub_l(3, 0); a.beq16('swu_bad'); a.cmp_l_imm(513, 0); a.bcc16('swu_bad')         # not a FAT16 volume's numbers
    a.label('swu_l'); a.mov_l_rr(4, 2); a.sub_l(3, 2); a.beq16('swu_ok')
    a.cmp_l_imm(64, 2); a.bcs('swu_n'); a.mov_l_imm(64, 2)
    a.label('swu_n'); a.mov_b_imm(3, 'r2h')                                                            # tries (er2 = sectors, below 100h)
    a.label('swu_rd'); a.mov_l_imm(0x5E0000, 0); a.push_l(0); a.mov_l_rr(3, 0); a.mov_b_rr('r2l', 'r1l'); a.jsr(0x4003A8); a.adds4(7)
    a.jsr(0x106142)
    a.mov_b_from_abs(DISK_CMD, 'r0l'); a.bne('swu_er'); a.mov_w_from_abs(0x40101E, 0); a.beq('swu_got')
    a.label('swu_er'); a.dec_b('r2h'); a.bne('swu_rd'); a.bra('swu_bad')
    a.label('swu_got'); a.mov_b_imm(0, 'r2h'); a.add_l_rr(2, 3)
    for _ in range(9): a.add_l_rr(2, 2)                                                                # bytes
    a.mov_l_imm(0x5E0000, 1); a.add_l_rr(1, 2)
    a.label('swu_a'); a.mov_l_ld(1, 0); a.add_l_rr(0, 5); a.add_l_rr(5, 6); a.adds4(1); a.cmp_l_rr(2, 1); a.bcs('swu_a')
    a.bra16('swu_l')
    a.label('swu_bad'); a.mov_b_imm(1, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.rts()
    a.label('swu_ok'); a.mov_b_imm(0, 'r0l'); a.rts()

    a.label('sw_medium')                       # Z set = the card is in and was in since the last command. Waits for the answer (ms; 3 s at most)
    a.jsr(0x106142)                                                      # the drive is done
    a.mov_b_from_abs(0x401014, 'r0l'); a.beq16('swm_pl')
    set_byte(SWST, SW_ASK); set_byte(SWPH, 0); set_byte(SWCNT, 0xFF); a.jsr('now_ms0'); a.mov_l_to_abs(0, SWT)
    a.label('swm_l')
    a.mov_b_from_abs(SWPH, 'r0l'); a.bne('swm_run'); a.mov_b_from_abs(SWCNT, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.bne('swm_end')
    a.mov_b_imm(0x25, 'r1h'); a.bsr16('sw_tx'); a.bra('swm_t')
    a.label('swm_run'); a.bsr16('sw_run')
    a.label('swm_t'); a.jsr('now_ms0'); a.mov_l_from_abs(SWT, 1); a.sub_l(1, 0); a.cmp_l_imm(3000, 0); a.bcs('swm_l')
    set_byte(SWPH, 0); set_byte(0x401081, 0); set_byte(0x401015, 0); set_byte(DISK_CMD, 0)
    a.label('swm_end'); set_byte(SWST, SW_OFF); a.mov_l_imm(0, 0); a.mov_l_to_abs(0, SWT)
    a.mov_b_from_abs(SWCNT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.rts()
    a.label('swm_pl')                          # a plain card: gone = not ready; pulled and back = its power-on registers instead of our marks
    a.mov_b_from_abs(ATA_ALT, 'r0l'); a.and_b_imm(0xC8, 'r0l'); a.cmp_b_imm(0x40, 'r0l'); a.bne('swm_x')     # (ERR may be left from a refused command; nothing there reads 7F, FF or 0)
    a.mov_b_from_abs(SWCNT, 'r0l'); a.cmp_b_imm(0x55, 'r0l'); a.bne('swm_ok')                          # not marked yet
    for r, v in ((4, 1), (6, 1), (8, 0), (10, 0)): a.mov_b_from_abs(ATA_REG + r, 'r0h'); a.cmp_b_imm(v, 'r0h'); a.bne('swm_ok')
    a.mov_b_imm(1, 'r0l'); a.label('swm_x'); a.rts()
    a.label('swm_ok'); a.cmp_b_rr('r0l', 'r0l'); a.rts()

    a.label('sw_quest')                        # the text of Roland's save question (0x14855A): ours during a swap
    a.mov_l_imm(SONG_Q, 1); a.push_w(0); a.mov_w_from_abs(CDSW, 0); a.cmp_w_imm(0x5304, 0); a.bne('swq_x'); a.mov_l_imm('sw_qtab', 1)
    a.label('swq_x'); a.pop_w(0); a.rts()

    a.label('sw_watch')                        # every main loop pass on our screen
    a.bsr16('sw_said')
    a.mov_b_from_abs(SWPH, 'r0l'); a.bne16('sw_run')
    a.mov_b_from_abs(SWST, 'r0l'); a.beq16('sww_x')
    a.mov_b_from_abs(CPOUT, 'r0h'); a.bne('sww_1')                        # v2.45
    a.mov_b_from_abs(PAGE, 'r0h'); a.cmp_b_imm(P_HOME, 'r0h'); a.beq('sww_1'); set_byte(SWST, SW_OFF); a.rts()      # left home: he goes on without a disk
    a.label('sww_1')
    a.jsr('now_ms1'); a.mov_l_from_abs(SWT, 2); a.sub_l(2, 1); a.cmp_l_imm(SW_MS, 1); a.bcs16('sww_x')
    a.jsr('now_ms1'); a.mov_l_to_abs(1, SWT)
    a.mov_b_from_abs(SWST, 'r0l'); a.cmp_b_imm(SW_PLAIN, 'r0l'); a.beq('sww_pl')
    a.mov_b_imm(0x25, 'r1h')                                             # READ CAPACITY: says if a medium is in and never makes a ZuluIDE load one
    a.cmp_b_imm(SW_SHUT, 'r0l'); a.bne16('sw_tx'); a.mov_b_from_abs(SWCNT, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.bne16('sw_tx')
    a.mov_b_imm(0x1E, 'r1h'); a.bra16('sw_tx')                           # ALLOW MEDIUM REMOVAL
    a.label('sww_pl'); a.mov_b_from_abs(SWLOST, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bcc16('sww_x')           # still saying SONG NOT SAVED
    a.mov_b_from_abs(ATA_ALT, 'r0l'); a.and_b_imm(0xFC, 'r0l'); a.cmp_b_imm(0x50, 'r0l'); a.bne('sww_not')
    for r, v in ((4, 1), (6, 1), (8, 0), (10, 0)): a.mov_b_from_abs(ATA_REG + r, 'r0h'); a.cmp_b_imm(v, 'r0h'); a.bne('sww_not')
    a.mov_b_from_abs(SWCNT, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', SWCNT); a.cmp_b_imm(3, 'r0l'); a.bcs16('sww_x')     # still so after a second
    a.bsr16('sw_free'); a.bne16('sww_x'); a.bra16('sw_open')
    a.label('sww_not'); set_byte(SWCNT, 0)
    a.label('sww_x'); a.rts()

    a.label('sw_open')                         # a card is there: open it. Several tries, the last one ends in NO DISK
    a.mov_w_imm(0xB100, 0); a.mov_w_to_abs(0, CF_PSEL)                   # its first partition
    a.jsr(DISK_CHECK)
    a.mov_b_from_abs(DISK_STATE, 'r0l'); a.beq('swo_no')
    set_byte(SWST, SW_OFF); set_byte(CPOUT, 0); set_byte(DWN, 0); set_byte(DISKLESS, 0); set_byte(MSG, 0); a.jmp(DISK_GO)
    a.label('swo_no')
    a.mov_b_from_abs(SWST, 'r0l'); a.beq16('sww_x')                        # asked for once
    a.cmp_b_imm(SW_PLAIN, 'r0l'); a.beq('swo_end')
    a.mov_b_from_abs(SWCNT, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', SWCNT); a.cmp_b_imm(5, 'r0l'); a.bcs16('sww_x')
    a.label('swo_end'); set_byte(SWST, SW_OFF); set_byte(CPOUT, 0); set_byte(MSG, 4); a.jmp('draw')

    a.label('sw_tx')                           # r1h = command: hand it to the drive the boot ROM's way (0x2BE0; its interrupt leaves the status in 40107A)
    a.mov_b_from_abs(ATA_ALT, 'r0l'); a.btst_imm(7, 'r0l'); a.bne16('sww_x')                             # busy (a ZuluIDE looking for its card): next time
    a.mov_w_imm(0, 0)
    for i in range(6): a.mov_w_to_abs(0, 0x401082 + 2 * i)
    a.mov_b_to_abs('r1h', 0x401082)
    a.mov_w_to_abs(0, 0x40107A); a.mov_w_to_abs(0, 0x40107C)
    a.mov_w_imm(0xA000, 2); a.mov_w_to_abs(2, ATA_REG + 0x0C)
    a.mov_w_to_abs(0, ATA_REG + 2); a.mov_w_to_abs(0, ATA_REG + 4); a.mov_w_to_abs(0, ATA_REG + 10)
    a.mov_w_imm(0x8000, 0); a.mov_w_to_abs(0, ATA_REG + 8)
    a.mov_b_to_abs('r1h', 0x401015); set_byte(0x401081, 1); set_byte(DISK_CMD, 0xA0)
    a.mov_w_to_abs(2, ATA_REG + 0x0E)
    set_byte(SWPH, 1)
    a.label('sw_stamp'); a.jsr('now_ms0'); a.mov_l_to_abs(0, SWQ); a.rts()

    a.label('sw_run')                          # a command is under way
    a.mov_w_from_abs(0x40107A, 0); a.btst_imm(0, 'r0h'); a.bne('swr_i')
    a.jsr('now_ms0'); a.mov_l_from_abs(SWQ, 1); a.sub_l(1, 0); a.cmp_l_imm(SW_LIMIT, 0); a.bcs16('sww_x')
    a.mov_b_imm(0x0F, 'r1l'); a.bra16('swr_end')                           # no answer
    a.label('swr_i')
    a.btst_imm(0, 'r0l'); a.beq('swr_ok')
    a.mov_b_from_abs(ATA_REG + 2, 'r1l')                                 # error: the sense key is in the error register's upper half
    for _ in range(4): a.shlr_b('r1l')
    a.bne16('swr_end'); a.mov_b_imm(0x0F, 'r1l'); a.bra16('swr_end')
    a.label('swr_ok')
    a.mov_w_imm(0, 1); a.mov_b_from_abs(SWPH, 'r0h'); a.cmp_b_imm(1, 'r0h'); a.bne('swr_2')
    a.mov_b_imm(0x0F, 'r1l'); a.btst_imm(3, 'r0l'); a.beq16('swr_end')     # it does not ask for the packet
    a.mov_w_imm(0, 1); a.mov_w_to_abs(1, 0x40107A)
    for i in range(6): a.mov_w_from_abs(0x401082 + 2 * i, 0); a.mov_w_to_abs(0, ATA_REG)
    set_byte(0x401081, 2); set_byte(SWPH, 2); a.bra16('sw_stamp')
    a.label('swr_2'); a.btst_imm(3, 'r0l'); a.beq16('swr_end')
    a.mov_w_to_abs(1, 0x40107A)                                          # its 8 bytes, then one more interrupt
    for i in range(4): a.mov_w_from_abs(ATA_REG, 0)
    a.bra16('sw_stamp')
    a.label('swr_end')                         # r1l = sense key, 0 = fine
    set_byte(SWPH, 0); set_byte(0x401081, 0); set_byte(0x401015, 0); set_byte(DISK_CMD, 0)
    a.mov_b_from_abs(SWST, 'r0l'); a.cmp_b_imm(SW_IN, 'r0l'); a.beq16('swe_in'); a.cmp_b_imm(SW_OUT, 'r0l'); a.beq('swe_out')
    a.cmp_b_imm(SW_ASK, 'r0l'); a.bne('swe_na'); a.mov_b_to_abs('r1l', SWCNT); a.rts()                 # sw_medium wants to know
    a.label('swe_na')
    a.cmp_b_imm(SW_SHUT, 'r0l'); a.bne16('sww_x')
    a.mov_b_from_abs(SWCNT, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('swe_wait')                        # that was ALLOW MEDIUM REMOVAL
    a.cmp_b_imm(2, 'r1l'); a.beq('swe_all')                              # no medium already: still unlock (v2.22)
    a.inc_b('r0l'); a.cmp_b_imm(5, 'r0l'); a.bcc('swe_all'); a.mov_b_rr('r1l', 'r1l'); a.bne('swe_cnt')                       # an old "medium changed" first
    a.label('swe_all'); a.mov_b_imm(0xFF, 'r0l')
    a.label('swe_cnt'); a.mov_b_to_abs('r0l', SWCNT); a.rts()
    a.label('swe_wait'); a.mov_b_from_abs(SWLOST, 'r0l'); a.bne('swe_wl'); set_byte(SWST, SW_OUT); a.rts()
    a.label('swe_wl'); set_byte(SWST, SW_IN); a.rts()                    # not saved = the card was out: the next one may be in already
    a.label('swe_out'); a.cmp_b_imm(2, 'r1l'); a.beq('swe_gone'); a.cmp_b_imm(6, 'r1l'); a.bne16('sww_x')                    # 6 = changed between two looks
    a.label('swe_gone'); set_byte(SWST, SW_IN); set_byte(SWCNT, 0)
    set_byte(MSG, 8)
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_HOME, 'r0l'); a.bne16('sww_x'); a.jmp('draw')
    a.label('swe_in'); a.mov_b_from_abs(SWLOST, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bcc16('sww_x')           # still saying SONG NOT SAVED
    a.mov_b_rr('r1l', 'r1l'); a.beq('swe_is')
    a.cmp_b_imm(2, 'r1l'); a.bne16('sww_x'); a.mov_b_from_abs(MSG, 'r0l'); a.cmp_b_imm(12, 'r0l'); a.bne16('sww_x'); set_byte(MSG, 13); a.jmp('draw')            # LOADING DISK, but there is none
    a.label('swe_is'); a.bsr16('sw_free'); a.bne16('sww_x')
    a.mov_b_from_abs(CPOUT, 'r0l'); a.bne16('sw_open'); a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_HOME, 'r0l'); a.bne16('sww_x'); a.bra16('sw_open')
    a.label('sw_free')                         # Z set = nothing is played or recorded that loading would cut off
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.bne('swf_x'); a.mov_b_from_abs(MSTATE, 'r0l'); a.bne('swf_x'); a.mov_b_from_abs(LRUN, 'r0l'); a.label('swf_x'); a.rts()
    # ---- v2.45: a card pulled while it is open, without SWAP CARD. Nothing is written any more, the sounds from it stop, the page stays, the next card is loaded.
    a.label('cp_main')                         # every main loop pass, on every screen, in place of Roland's drive check (which it calls)
    a.mov_b_from_abs(DISK_STATE, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq('cpm_open'); set_byte(CPARM, 0); a.jmp(DRIVE_CHECK)
    a.label('cpm_open'); set_byte(DLATE, 0)
    a.mov_b_from_abs(CPARM, 'r0l'); a.bne16('cpm_on')
    a.mov_b_from_abs(DISK_CMD, 'r0l'); a.bne16('cpm_rol'); a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(1, 0); a.beq16('cpm_rol')       # (still loading)
    
    a.mov_b_imm(0, 'r0l')
    for v in (CPBAD, CPN, CPMK, CPERR, CPSEEN): a.mov_b_to_abs('r0l', v)
    a.mov_b_from_abs(DRIVE_ATAPI, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne('cpm_arm')
    for v, l in ((VEC_INIT, 'cp_init'), (VEC_EJECT, 'cp_ejec'), (VEC_READ, 'cp_read'), (VEC_WRITE, 'cp_write'), (VEC_IDE, 'cp_isr')):
        a.mov_l_imm(l, 0); a.add_l_imm(0x5A000000, 0); a.mov_l_to_abs(0, v)
    a.label('cpm_arm'); set_byte(CPARM, 1); a.bra16('cpm_rol')
    a.label('cpm_on')
    a.mov_b_from_abs(DRIVE_ATAPI, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne16('cpm_ata')
    a.mov_b_from_abs(CPBAD, 'r0l'); a.bne16('cp_gone'); a.mov_b_from_abs(CPERR, 'r0l'); a.beq16('cpm_rol')
    a.mov_b_from_abs(CPSEEN, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.beq('cpm_old')                         # a new one
    a.mov_b_to_abs('r0l', CPSEEN); a.cmp_b_imm(CP_ERRS, 'r0l'); a.bcs('cpm_few'); a.jsr(ALL_PADS_OFF)    # no more of the same piece of sound over and over
    a.label('cpm_few'); a.jsr('now_ms0'); a.mov_l_to_abs(0, CPT); a.bra16('cpm_rol')
    a.label('cpm_old'); a.jsr('now_ms0'); a.mov_l_rr(0, 2); a.mov_l_from_abs(CPT, 1); a.sub_l(1, 0); a.cmp_l_imm(CP_HOLD, 0); a.bcs('cpm_ask')
    set_byte(CPERR, 0); set_byte(CPSEEN, 0); a.bra16('cpm_rol')                                          # the card is still the one: it was only a bad spot
    a.label('cpm_ask'); a.mov_b_from_abs(CPP, 'r0l'); a.cmp_b_rr('r2h', 'r0l'); a.beq16('cpm_rol'); a.mov_b_to_abs('r2h', CPP)          # every 256 ms
    a.mov_b_from_abs(DISK_CMD, 'r0l'); a.bne16('cpm_rol'); a.bsr16('cp_ask'); a.mov_b_from_abs(CPBAD, 'r0l'); a.bne16('cp_gone'); a.bra16('cpm_rol')
    a.label('cpm_ata'); a.bsr16('cp_ata'); a.bne16('cp_gone')
    a.label('cpm_rol'); a.jsr(DRIVE_CHECK); a.mov_b_from_abs(CPBAD, 'r0h'); a.bne16('cp_gone'); a.rts()

    a.label('cp_poll')                         # Roland's question to the drive, when it is idle. A ZuluIDE without a card answers it as if all was fine: READ CAPACITY too
    a.mov_b_from_abs(DRIVE_ATAPI, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('cpp_ask'); a.bsr16('cp_bus'); a.beq16('cpp_x'); a.bsr16('cp_mark')      # an empty adapter: the ROM would wait 5 s for an answer
    a.label('cpp_st'); a.jmp(MEDIA_STATUS)
    a.label('cpp_ask'); a.mov_b_from_abs(CPARM, 'r0l'); a.beq('cpp_st')
    # "Changed" (6 / 28h) is said once, to whoever asks first, and the boot ROM throws it away: but the answer to its REQUEST SENSE is still in RAM then
    a.mov_l_from_abs(SENSE, 0); a.push_l(0); a.mov_l_imm(0, 0); a.mov_l_to_abs(0, SENSE); a.jsr(MEDIA_STATUS); a.pop_l(1)
    a.mov_b_from_abs(SENSE, 'r0l'); a.bne('cpp_s'); a.mov_l_to_abs(1, SENSE); a.bra('cp_ask')            # not asked: that piece of sample memory as it was
    a.label('cpp_s'); a.mov_w_imm(0xFFFF, 1); a.mov_w_to_abs(1, CACHED48)
    a.mov_b_from_abs(CDSW, 'r0l'); a.bne16('cpp_x')                                                         # SWAP CARD has its own checks, and the same card may come back
    a.mov_b_from_abs(SENSE + 2, 'r0l'); a.and_b_imm(0x0F, 'r0l'); a.cmp_b_imm(6, 'r0l'); a.beq('cpp_bad'); a.cmp_b_imm(2, 'r0l'); a.beq('cpp_bad')
    a.label('cp_ask')                          # is the card in? CPBAD = 1 if it is not, or is another one
    a.mov_b_from_abs(SWST, 'r0l'); a.bne16('cpp_x'); a.mov_b_from_abs(CDSW, 'r0l'); a.bne16('cpp_x')
    a.push_l(2); a.bsr16('sw_medium'); a.pop_l(2)
    a.cmp_b_imm(2, 'r0l'); a.beq('cpp_bad'); a.cmp_b_imm(6, 'r0l'); a.bne16('cpp_x')
    a.label('cpp_bad'); set_byte(CPBAD, 1)
    a.label('cpp_x'); a.rts()

    # A read or write that fails: the boot ROM asks for the reason inside its interrupt, where no other interrupt can come in, waits a second or two for it and leaves DISK_CMD set for good
    # (Roland's next disk access then waits 15 s). The reason is in the error register too. So failed stream commands end here; all else goes on to the ROM.
    a.label('cp_isr')
    a.push_l(0)
    a.mov_b_from_abs(CPARM, 'r0l'); a.beq('cpi_rom'); a.mov_b_from_abs(DISK_CMD, 'r0l'); a.cmp_b_imm(0xA0, 'r0l'); a.bne('cpi_rom')
    a.mov_b_from_abs(0x401015, 'r0l'); a.and_b_imm(0xFD, 'r0l'); a.cmp_b_imm(0xA8, 'r0l'); a.bne('cpi_rom'); a.mov_b_from_abs(0x401081, 'r0l'); a.btst_imm(0, 'r0l'); a.bne('cpi_rom')
    a.mov_b_from_abs(ATA_ALT, 'r0l'); a.and_b_imm(0x89, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('cpi_err')
    a.label('cpi_rom'); a.pop_l(0); a.jmp(ROM_IDE)
    a.label('cpi_err'); a.mov_b_from_abs(ATA_REG + 2, 'r0h'); a.mov_b_from_abs(ATA_REG + 14, 'r0l'); a.bclr_abs(2, 0xFFFF2F)
    for _ in range(4): a.shlr_b('r0h')
    a.mov_b_imm(0, 'r0l')
    for v in (0x401081, 0x401015, DISK_CMD): a.mov_b_to_abs('r0l', v)
    a.cmp_b_imm(2, 'r0h'); a.beq('cpi_bad'); a.cmp_b_imm(6, 'r0h'); a.beq('cpi_bad')
    a.mov_b_from_abs(CPERR, 'r0l'); a.inc_b('r0l'); a.beq('cpi_full'); a.mov_b_to_abs('r0l', CPERR); a.label('cpi_full'); a.mov_w_imm(0x800C, 0); a.bra('cpi_x')
    a.label('cpi_bad'); set_byte(CPBAD, 1); a.mov_w_imm(2, 0)
    a.label('cpi_x'); a.mov_w_to_abs(0, 0x40101E); a.pop_l(0); a.raw(bytes.fromhex('5670'))               # rte
    a.label('cp_init'); a.push_w(0); set_byte(CPARM, 0); set_byte(CPBAD, 0); set_byte(CPERR, 0); a.pop_w(0); a.jmp(ROM_INIT)                   # Roland starts the drive again (disk copy, another disk): he knows
    a.label('cp_ejec'); a.push_w(0); set_byte(CPARM, 0); a.pop_w(0); a.jmp(ROM_EJECT)
    for l, rom in (('cp_read', ROM_READ), ('cp_write', ROM_WRITE)):                                      # a card that is out, or one that is not ours: nothing goes to it
        a.label(l); a.push_w(0); a.mov_b_from_abs(CPBAD, 'r0l'); a.bne(l + 'n'); a.mov_b_from_abs(CPERR, 'r0l'); a.cmp_b_imm(CP_ERRS, 'r0l'); a.bcs(l + 'o')
        a.label(l + 'n'); a.pop_w(0); a.mov_w_imm(2, 0); a.mov_w_to_abs(0, 0x40101E); a.mov_w_imm(0, 0); a.rts()          # error 2, as the ROM has it for "no medium"
        a.label(l + 'o'); a.pop_w(0); a.jmp(rom)

    a.label('cp_ata')                          # a plain card: nothing on the cable, or its power-on registers (a new one, or back). Z clear = pulled
    a.jsr('now_ms0'); a.mov_l_from_abs(CPT, 1); a.sub_l(1, 0); a.cmp_l_imm(CP_MS, 0); a.bcs16('cpa_no'); a.jsr('now_ms0'); a.mov_l_to_abs(0, CPT)
    a.bsr16('cp_bus'); a.beq16('cpa_hit')
    a.mov_b_from_abs(DISK_CMD, 'r0h'); a.bne16('cpa_in'); a.and_b_imm(0xFC, 'r0l'); a.cmp_b_imm(0x50, 'r0l'); a.bne16('cpa_in')      # (51h: Roland's poll is a command it does not know)
    a.bsr16('cp_mark'); a.bne('cpa_in'); a.mov_b_from_abs(CPMK, 'r0h'); a.beq('cpa_in')               # marks that were never seen to stay say nothing about this adapter
    a.mov_b_from_abs(0x401002, 'r0h'); a.beq('cpa_in')                                                  # (a card without LBA: its reads leave no sign)
    for r, v in ((4, 1), (6, 1), (8, 0), (10, 0)): a.mov_b_from_abs(ATA_REG + r, 'r0h'); a.cmp_b_imm(v, 'r0h'); a.bne('cpa_in')
    a.label('cpa_hit'); a.mov_b_from_abs(CPN, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', CPN); a.cmp_b_imm(CP_LOOKS, 'r0l'); a.bcs16('cpa_no'); set_byte(CPBAD, 1); a.mov_b_rr('r0l', 'r0l'); a.rts()
    a.label('cpa_in'); set_byte(CPN, 0)
    a.label('cpa_no'); a.cmp_b_rr('r0l', 'r0l'); a.rts()
    # A read or write leaves bit 6 in the drive register (LBA), a card that has just got power has it clear. Marks go over the registers of the first kind, so 1 1 0 0 means the second.
    a.label('cp_mark')                         # Z set = not a command of ours that left the registers, and no marks
    a.mov_b_from_abs(ATA_REG + 4, 'r0h'); a.cmp_b_imm(0x55, 'r0h'); a.bne('cpk_n'); set_byte(CPMK, 1); a.rts()                       # (set_byte: Z clear)
    a.label('cpk_n'); a.mov_b_from_abs(ATA_REG + 12, 'r0h'); a.and_b_imm(0x40, 'r0h'); a.beq('cpk_x'); a.mov_w_imm(0x5500, 0)
    for r in (4, 6, 8, 10): a.mov_w_to_abs(0, ATA_REG + r)
    a.label('cpk_x'); a.rts()
    a.label('cp_bus')                          # r0l = the card's status; Z set = nothing answers on the cable
    a.mov_b_from_abs(ATA_ALT, 'r0l'); a.beq('cpb_x'); a.cmp_b_imm(0x7F, 'r0l'); a.beq('cpb_x'); a.cmp_b_imm(0xFF, 'r0l'); a.label('cpb_x'); a.rts()

    a.label('cp_gone')                         # the card is out (or another one is in already)
    a.push_l(2); set_byte(CPARM, 0); set_byte(CPBAD, 1); set_byte(CPN, 0); set_byte(CPERR, 0)
    a.mov_b_from_abs(DRIVE_ATAPI, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('cpg_rec')
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', DISK_CMD); a.mov_b_to_abs('r0l', 0x426BE1); a.mov_b_to_abs('r0l', DRIVE_PRESENT)      # a plain card that is gone never answers: do not wait for it
    a.label('cpg_rec')                         # a take is running: it is over
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCR_RECORD, 0); a.bne('cpg_nr'); a.btst_abs(0, LOOPTAKE); a.beq('cpg_mpc'); a.bsr16('lp_cancel'); a.bra('cpg_nr')
    a.label('cpg_mpc'); a.jsr(SMPL_UNLOCK)
    a.label('cpg_nr'); a.btst_abs(0, LOOPTAKE); a.beq('cpg_nl'); a.bsr16('lp_end_take')
    a.label('cpg_nl'); set_byte(MSTATE, MS_IDLE)
    for v in (LRUN, LPEND, NLAYER, LRED, LSNAP, LHEAD, LJLAY, LMUTE): a.mov_b_to_abs('r0l', v)         # its loops are files on that card (r0l = 0 = MS_IDLE)
    set_byte(LSTATE, LS_EMPTY); a.bsr16('lp_unq')
    a.jsr(ALL_PADS_OFF)
    a.mov_b_from_abs(PAGE, 'r0l'); a.push_w(0); a.bsr16('sw_shut'); a.pop_w(0); a.mov_b_to_abs('r0l', PAGE)
    a.mov_b_from_abs(SWST, 'r0l'); a.cmp_b_imm(SW_PLAIN, 'r0l'); a.bne('cpg_z')
    a.mov_w_imm(0x0100, 0)                     # a plain card that is in by now: its power-on registers back, so that the watch opens it (as sw_lost)
    for r in (4, 6): a.mov_w_to_abs(0, ATA_REG + r)
    a.mov_w_imm(0, 0)
    for r in (8, 10): a.mov_w_to_abs(0, ATA_REG + r)
    a.label('cpg_z'); set_byte(CPBAD, 0); set_byte(DLATE, 1); set_byte(MSG, 14)
    a.mov_b_from_abs(SWST, 'r2l'); a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.beq('cpg_dr'); a.mov_w_imm(SCREEN, 0); a.jsr(FORCE_SCREEN)
    a.label('cpg_dr'); a.mov_b_to_abs('r2l', SWST); set_byte(SWLOST, 1); set_byte(CPOUT, 1); a.pop_l(2); a.jmp('draw')

    a.label('cd_rest')                         # the user's setting back
    a.mov_b_from_abs(CDOLD, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.beq('cdr_x'); a.mov_b_to_abs('r0l', SONGCONF); set_byte(CDOLD, 0xFF)
    a.label('cdr_x'); a.rts()
    a.label('cd_eject')                        # its last step, for save + eject: with a switch under way save, then open the other one
    a.mov_w_from_abs(CDSW, 0); a.cmp_b_imm(0x53, 'r0h'); a.bne16('cde_st'); a.cmp_b_imm(4, 'r0l'); a.beq16('sw_eject')
    a.mov_b_imm(0xB1, 'r0h'); a.push_w(0); a.mov_w_imm(0, 0); a.mov_w_to_abs(0, CDSW); a.bsr16('cd_rest')
    a.mov_w_from_abs(CD_FLAG, 0); a.jsr(0x14845A)                        # save as the eject does (PSEL still the old one)
    a.pop_w(0); a.mov_w_to_abs(0, CF_PSEL)
    a.jsr(0x106142)                                                      # the drive is done writing
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', 0x401000); a.jsr(0x12F476)          # as 0x14841A, without the eject command
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', 0x40F937)
    a.mov_w_from_abs(0x42790C, 0); a.and_b_imm(0xFE, 'r0h'); a.and_b_imm(0x7F, 'r0l'); a.mov_w_to_abs(0, 0x42790C)
    a.jsr(0x13405E)                                                      # forget the old song list: the save has just read it, and cd_make would write what is left in its buffer
    a.jsr(0x10570C)                                                      # mount; the caller goes on by its result (load screen)
    a.mov_b_from_abs(0x40F937, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('cde_x')
    a.bsr16('cd_empty'); a.mov_b_rr('r0l', 'r0l'); a.beq('cde_x'); a.bsr16('cd_make')
    a.label('cde_x'); a.rts()
    a.label('cd_make')                         # FORMAT's second half (0x1482B6 from the mount on): song list, song 0, pad bank ...
    a.push_l(4); a.push_l(5); a.mov_b_imm(0, 'r4l'); a.mov_w_imm(0, 5); a.jmp(0x1482EA)       # it pops er4-er5 and returns
    a.label('cd_empty')                        # r0l = 1: every sector of the root directory could be read and no name starts with SONG.
    a.push_l(2); a.push_l(3); a.push_l(4)      # FORMAT makes the files on partition 1 only; without them takes belong to no song
    a.mov_l_from_abs(0x40F426 + 22, 3); a.mov_l_from_abs(0x40F426 + 28, 4)                    # root directory, first data sector
    a.label('cdm_s'); a.cmp_l_rr(4, 3); a.bcc('cdm_yes')
    a.mov_l_imm(0x5E0000, 2); a.push_l(2); a.mov_l_rr(3, 0); a.mov_b_imm(1, 'r1l'); a.jsr(0x4003A8); a.adds4(7)
    a.jsr(0x106142)
    a.mov_b_from_abs(0x401000, 'r0l'); a.bne('cdm_no'); a.mov_w_from_abs(0x40101E, 0); a.bne('cdm_no')     # hangs / read error
    a.mov_l_imm(0x5E0000, 2)
    a.label('cdm_e'); a.mov_l_ld(2, 0); a.cmp_l_imm(0x534F4E47, 0); a.beq('cdm_no')           # SONG
    a.add_l_imm(32, 2); a.cmp_l_imm(0x5E0200, 2); a.bcs('cdm_e')
    a.add_l_imm(1, 3); a.bra('cdm_s')
    a.label('cdm_yes'); a.mov_b_imm(1, 'r0l'); a.bra('cdm_x')
    a.label('cdm_no'); a.mov_b_imm(0, 'r0l')
    a.label('cdm_x'); a.pop_l(4); a.pop_l(3); a.pop_l(2); a.rts()
    a.label('cde_st'); a.mov_w_from_abs(CD_FLAG, 0); a.jmp(CD_SAVE_EJECT)
    a.label('scr_msg')                         # screen 3 (stock messages, "Please Insert Zip Disk"): keys were ignored
    a.cmp_w_imm(9, 0); a.beq('smsg_k')
    a.cmp_w_imm(0, 0); a.bne('smsg_st')                     # enter: "Please Insert Zip Disk" (message 0) = skip it:
    a.mov_b_from_abs(MSG_INDEX, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.beq('smsg_go')   # boot straight to our home (user)
    a.label('smsg_st'); a.jmp(MSG_HANDLER)
    a.label('smsg_k')
    a.mov_w_from_abs(KEY_EVENT, 0); a.cmp_w_imm(K_EXIT, 0); a.bne('smsg_x')
    a.label('smsg_go'); set_byte(DISKLESS, 1); set_byte(DWN, DW_LOOKS); a.mov_b_from_abs(DLATE, 'r0l'); a.beq('smsg_l'); set_byte(DWN, 0); a.label('smsg_l')      # v2.45: only when asked for
    a.mov_b_from_abs(SWST, 'r0l'); a.beq('smsg_nw'); set_byte(DWN, 0)      # a card swap is under way: it does the looking
    a.label('smsg_nw')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, DWT)
    a.mov_b_from_abs(DLATE, 'r0l'); a.beq('smsg_f'); a.mov_b_from_abs(BOOTHELD, 'r0l'); a.beq('smsg_1'); a.bsr16('late_open'); a.bra('smsg_f')      # v2.45: a stock page wanted a disk: load it.
    a.label('smsg_1'); set_byte(BOOTHELD, 1)                                                          # The first one is the start itself (BOOTHELD has done its work by then)
    a.label('smsg_f')
    a.mov_w_imm(SCREEN, 0); a.jsr(FORCE_SCREEN)            # EXIT = diskless: our home menu
    a.label('smsg_x'); a.mov_w_imm(0, 0); a.rts()
    a.label('rk_on'); a.push_l(1)                                                   # r0l = 14 / 15 (MIDI ch 15 / 16)
    a.mov_b_from_abs(MIDI_VEL, 'r1h'); a.cmp_b_imm(0, 'r1h'); a.beq('rk_rel')       # velocity 0 = note-off
    a.cmp_b_imm(64, 'r1h'); a.bcs('rk_pl'); a.mov_b_imm(0x01, 'r1h'); a.bra('rk_code')   # 64+: SHIFT (0x100)
    a.label('rk_pl'); a.mov_b_imm(0, 'r1h'); a.bra('rk_code')
    a.label('rk_off'); a.push_l(1)
    a.label('rk_rel'); a.mov_b_imm(0x40, 'r1h')                                     # release (0x4000)
    a.label('rk_code'); a.mov_b_from_abs(MIDI_NOTE, 'r1l')
    a.cmp_b_imm(15, 'r0l'); a.beq('rk_put'); a.or_b_imm(0x80, 'r1l')                # channel 15: codes 0x80-0xFF
    a.label('rk_put'); a.push_l(2)                                                  # r1 = raw key -> ring (full: drop)
    a.mov_b_from_abs(RKW, 'r0l'); a.mov_b_rr('r0l', 'r0h'); a.add_b_imm(1, 'r0h'); a.and_b_imm(7, 'r0h')
    a.mov_b_from_abs(RKR, 'r2l'); a.cmp_b_rr('r2l', 'r0h'); a.beq('rk_full')
    a.mov_b_rr('r0l', 'r2l'); a.extu_w(2); a.extu_l(2); a.add_l_rr(2, 2); a.add_l_imm(RKQ, 2); a.mov_w_st(1, 2)
    a.mov_b_to_abs('r0h', RKW)
    a.label('rk_full'); a.pop_l(2); a.pop_l(1); a.rts()
    a.label('rk_getkey')                       # the dispatcher's "next key": a remote key first, else the key scanner
    a.mov_b_from_abs(RM_CMD, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('rkg_k'); a.bsr16('rm_exec')   # v1.99 talk-back
    a.label('rkg_k')
    a.mov_b_from_abs(wu_os.RDY, 'r0l'); a.beq('rkg_u'); a.jsr(wu_os.BASE)                        # v2.17: a frame of an OS update
    a.label('rkg_u'); a.jsr(touch_os.BASE)                                                       # v2.43: the touch screen
    a.mov_b_from_abs(LHEAD, 'r0l'); a.beq('rkg_h'); a.bsr16('lp_away')                 # v2.30: a joined loop's pad gets its real start back on every screen
    a.label('rkg_h')
    a.mov_b_from_abs(RKR, 'r0l'); a.mov_b_from_abs(RKW, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bne('rkg_one')
    set_byte(wu_os.REMKEY, 0); a.jmp(GETKEY)
    a.label('rkg_one'); a.push_l(1); set_byte(wu_os.REMKEY, 1)
    a.mov_b_from_abs(RKR, 'r0l')
    a.mov_b_rr('r0l', 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_rr(1, 1); a.add_l_imm(RKQ, 1); a.mov_w_ld(1, 0)
    a.mov_b_from_abs(RKR, 'r1l'); a.add_b_imm(1, 'r1l'); a.and_b_imm(7, 'r1l'); a.mov_b_to_abs('r1l', RKR)
    a.pop_l(1); a.mov_w_rr(0, 0); a.rts()                                           # Z clear: a key

    a.label('keys_signal')                     # r0 = 1 if any readback byte's low nibble is all ones
    for k in range(4):
        a.mov_b_from_abs(DSP_READBACK + k, 'r0l'); a.and_b_imm(0x0F, 'r0l'); a.cmp_b_imm(0x0F, 'r0l'); a.beq('ksg_yes')
    a.mov_w_imm(0, 0); a.rts()
    a.label('ksg_yes'); a.mov_w_imm(1, 0); a.rts()

    a.label('keys_note_on')                    # r0l = key 0..60 (24 = root), r1l = level: next voice round robin
    a.push_l(2); a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_b_rr('r0l', 'r4l'); a.mov_b_rr('r1l', 'r4h')
    a.cmp_b_imm(NKEYS, 'r4l'); a.bcs('kn_ok'); a.bra16('kn_out')
    a.label('kn_ok')
    a.mov_b_from_abs(KNEXT, 'r6l')
    a.mov_b_rr('r6l', 'r0l'); a.add_b_imm(1, 'r0l'); a.and_b_imm(NV - 1, 'r0l'); a.mov_b_to_abs('r0l', KNEXT)
    a.mov_b_rr('r6l', 'r0l'); a.extu_w(0); a.extu_l(0)
    a.mov_l_imm(VPAD, 1); a.add_l_rr(0, 1); a.mov_b_st('r4l', 1)
    a.mov_l_imm(VTGT, 1); a.add_l_rr(0, 1); a.mov_b_st('r4h', 1)                     # target level (er0 = voice)
    a.push_l(0)                                                                      # VSUS = level * SUSTAIN / 16
    a.mov_b_from_abs(KSUS, 'r1l'); a.mov_b_rr('r4h', 'r0l'); a.mulxu_b('r1l', 0)
    for _ in range(4): a.shlr_w(0)
    a.mov_b_rr('r0l', 'r2l'); a.pop_l(0)
    a.mov_l_imm(VSUS, 1); a.add_l_rr(0, 1); a.mov_b_st('r2l', 1)
    a.mov_l_imm(VSTATE, 1); a.add_l_rr(0, 1); a.mov_b_imm(1, 'r0l'); a.mov_b_st('r0l', 1)
    a.mov_b_rr('r4l', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 5); a.add_l_rr(0, 5); a.add_l_rr(0, 5)
    a.add_l_rr(5, 5)                                                                 # er5 = pad * 6
    a.mov_l_imm('ratio_tab', 1); a.add_l_rr(1, 5)                                    # -> 3 coefficient values
    for tab in ('d2', 'd1', 'd0'):
        a.mov_w_ld(5, 8); a.adds1(5); a.adds1(5)                                     # e0 = value; er5 += 2
        dsp_voice_coef(tab)
    dsp_voice_coef('t', 0); dsp_voice_coef('g', 0)
    a.jsr('now_ms0'); a.mov_l_to_abs(0, KTICK)
    a.mov_b_rr('r4l', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0)            # er0 = 2 * key
    a.mov_l_imm('inv_ratio', 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 1)                  # r1 = 4096 / ratio
    a.mov_l_from_abs(KREC_MS, 0); a.mulxu_w(1, 0)                                    # er0 = ms * r1
    for _ in range(6): a.shlr_l2(0)                                                  # >> 12
    a.jsr('now_ms1'); a.add_l_rr(1, 0); a.add_l_imm(3, 0)                # + now + start delay
    a.mov_b_rr('r6l', 'r1l'); a.extu_w(1); a.extu_l(1); a.shll_l2(1); a.add_l_imm(VEND, 1); a.mov_l_st(0, 1)
    a.add_l_imm(VSEND - VEND, 1); a.mov_l_st(0, 1)                                   # (kept for LA)
    a.mov_b_rr('r6l', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 6)            # er6 = voice (zero-extended)
    st_b('r4l', VKEY); a.mov_b_imm(0, 'r0l'); st_b('r0l', VXF)
    dsp_voice_coef('sel', 0)                                                         # starts at the take's start
    a.bsr16('keys_osc_note')                                                         # DDS oscillators
    a.mov_l_imm(0xFFFFFFFF, 0); st_l(0, VLX)                                         # no handoff (loop off)
    a.bsr16('la_reset')                                                              # its sample level back if LA faded it
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LFO_NT)                          # LFO DELAY counts from here
    a.mov_b_from_abs(KFENV, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('kn_nofe')            # filter env: retrigger (paraphonic)
    a.shll_b('r0l'); a.shll_b('r0l'); a.shll_b('r0l'); a.mov_b_to_abs('r0l', KFE_CUR)   # amount x 8 knob units
    a.jsr('now_ms0'); a.mov_l_to_abs(0, KFE_T)
    a.label('kn_nofe')
    a.mov_b_from_abs(KMXS, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('kn_nola')          # synth only: nothing to fade
    a.mov_b_from_abs(KLAA, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('kn_nola')
    a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0); a.mov_l_imm('la_ms', 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 0)
    a.extu_l(0); a.jsr('now_ms1'); a.add_l_rr(1, 0); a.add_l_imm(3, 0); st_l(0, VLAT)   # fade start
    a.mov_b_imm(1, 'r0l'); st_b('r0l', VLAS)
    a.mov_b_from_abs(KMXS, 'r0l'); a.shll_b('r0l'); a.shll_b('r0l'); st_b('r0l', VLAC)
    a.mov_l_imm(0xFFFFFFFF, 0); st_l(0, VEND); a.bra16('kn_noloop')                 # the oscillators carry it: no end, no loop
    a.label('kn_nola')
    a.mov_b_from_abs(KMXS, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('kn_smp')
    a.mov_l_imm(0xFFFFFFFF, 0); st_l(0, VEND); a.bra16('kn_noloop')                  # synth only: held = sounding
    a.label('kn_smp')
    a.mov_b_from_abs(KLOOP, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('kn_lp')
    a.mov_b_from_abs(KMXSAW, 'r0l')                                                   # v1.91: sample + oscillators:
    for v_ in (KMXPUL, KMXTRI, KMXUNI): a.mov_b_from_abs(v_, 'r0h'); a.or_b_rr('r0h', 'r0l')   # the sample plays once
    a.beq16('kn_noloop')                                                             # (cut at its end, the LA way),
    vptr(VSEND, 4); a.mov_l_ind(1, 0); st_l(0, VLAT)                                 # the oscillators hold the note
    a.mov_b_imm(1, 'r0l'); st_b('r0l', VLAS)
    a.mov_b_from_abs(KMXS, 'r0l'); a.shll_b('r0l'); a.shll_b('r0l'); st_b('r0l', VLAC)
    a.mov_l_imm(0xFFFFFFFF, 0); st_l(0, VEND); a.bra16('kn_noloop')
    a.label('kn_lp')
    a.mov_l_imm(0xFFFFFFFF, 0); st_l(0, VEND)                                        # looping: never runs out
    a.mov_b_rr('r4l', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0)
    a.mov_l_imm('inv_ratio', 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 1)                  # r1 = 4096 / ratio
    a.mov_w_from_abs(LP_FIRST, 0); a.extu_l(0); a.mulxu_w(1, 0)
    for _ in range(6): a.shlr_l2(0)
    a.jsr('now_ms1'); a.add_l_rr(1, 0); a.add_l_imm(3, 0); st_l(0, VLX)  # first handoff (crossfade start)
    a.label('kn_noloop')
    set_byte(KDIRTY, 1)
    a.label('kn_out'); a.pop_l(6); a.pop_l(5); a.pop_l(4); a.pop_l(2); a.rts()

    a.label('keys_note_off')                   # r0l = pad: release every voice playing it
    a.push_l(4); a.push_l(6)
    a.mov_b_rr('r0l', 'r4l')
    for v in range(NV):
        nx, off, slow = uniq('nf'), uniq('nfo'), uniq('nfs')
        a.mov_b_from_abs(VPAD + v, 'r0l'); a.cmp_b_rr('r4l', 'r0l'); a.bne(nx)
        set_byte(VPAD + v, 0xFF)
        cn = uniq('nfc')
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq(off); a.cmp_b_imm(4, 'r0l'); a.beq(off)
        a.cmp_b_imm(6, 'r0l'); a.beq(off); a.cmp_b_imm(7, 'r0l'); a.bne(cn)
        a.mov_b_from_abs(VLINK + v, 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_imm(VXF, 0)   # its old voice: re-prepare
        a.mov_b_imm(0, 'r1l'); a.mov_b_st('r1l', 0)
        a.label(cn); set_byte(VSTATE + v, 0); a.bra16(nx)                            # not started yet: cancel
        a.label(off)                                                                 # release: ramp, or cut if REL = 0
        a.mov_b_from_abs(KREL, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('rel_step', 1); a.add_l_rr(0, 1)
        a.mov_b_ld(1, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne(slow)
        dsp_coef('v%d_t' % v, 0); set_byte(VLVL + v, 0)
        a.label(slow); set_byte(VSTATE + v, 3)
        a.label(nx)
    set_byte(KDIRTY, 1)
    a.label('nf_out'); a.pop_l(6); a.pop_l(4); a.rts()

    a.label('keys_pad_on')                     # r0l = pad -> r0 = 1 if it should be lit on the map
    a.push_l(4); a.mov_b_rr('r0l', 'r4l')
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.beq('kp_play')
    a.mov_b_from_abs(KBSEL, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('kp_src')
    a.mov_b_from_abs(KBANK, 'r0l'); a.and_b_imm(0x0F, 'r0l'); a.cmp_b_rr('r4l', 'r0l'); a.beq16('kp_yes'); a.bra16('kp_no')
    a.label('kp_src')
    a.mov_b_from_abs(KSRC, 'r0l'); a.cmp_b_rr('r4l', 'r0l'); a.beq16('kp_yes'); a.bra16('kp_no')
    a.label('kp_play'); a.add_b_imm(PAD2KEY, 'r4l')                                  # pad -> key id
    for v in range(NV):
        nx = uniq('kp')
        hit = uniq('kph')
        a.mov_b_from_abs(VSTATE + v, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq(hit); a.cmp_b_imm(4, 'r0l'); a.beq(hit)
        a.cmp_b_imm(6, 'r0l'); a.bne(nx)
        a.label(hit)
        a.mov_b_from_abs(VPAD + v, 'r0l'); a.cmp_b_rr('r4l', 'r0l'); a.beq16('kp_yes')
        a.label(nx)
    a.label('kp_no'); a.mov_w_imm(0, 0); a.pop_l(4); a.rts()
    a.label('kp_yes'); a.mov_w_imm(1, 0); a.pop_l(4); a.rts()

    # ================= RAM canary =================
    a.label('ramcheck')
    a.mov_l_from_abs(CANARY, 0); a.cmp_l_imm(MAGIC, 0); a.beq16('rc_ok')
    a.cmp_l_imm(0, 0); a.beq16('rc_init')
    for v in RAM_VARS: set_byte(v, 0)
    set_byte(WARN, 1); set_byte(SMODE, SM_CLASSIC); set_byte(SELPAD, NO_PAD)
    a.label('rc_init')
    a.mov_l_imm(MAGIC, 0); a.mov_l_to_abs(0, CANARY)
    a.label('rc_ok'); a.rts()

    # ================= PAD SAMPLING / ENTER / SAMPLE on the MPC page: start a take =================
    a.label('take_key')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_ARMED, 'r0l'); a.bne('tk_go')
    set_byte(MSTATE, MS_IDLE); set_byte(PAGE, P_MPC)              # second press cancels the arm
    show_page(); a.rts()
    a.label('tk_go')
    a.mov_b_from_abs(SMODE, 'r0l')
    a.cmp_b_imm(SM_NEXT, 'r0l'); a.beq('tk_next')
    a.cmp_b_imm(SM_CLASSIC, 'r0l'); a.beq16('tk_classic')
    set_byte(MSTATE, MS_ARMED); set_byte(PAGE, P_MPC)             # TAP / HOLD: arm, the pad picks
    show_page(); a.rts()
    a.label('tk_next')
    a.jsr(FIRST_FREE_PAD)
    a.cmp_w_imm(0xFFFF, 0); a.beq('tk_full')
    a.bra16('start_rec')
    a.label('tk_full')
    set_byte(MSG, 1); set_byte(PAGE, P_MPC)
    show_page(); a.rts()
    a.label('tk_classic')                                         # record into the selected pad S
    a.mov_b_from_abs(SELPAD, 'r0l'); a.cmp_b_imm(NO_PAD, 'r0l'); a.bne('tk_t')
    set_byte(MSG, 2); set_byte(PAGE, P_MPC); set_byte(MCUR, 0)    # none yet: "hit a pad first!"
    show_page(); a.rts()
    a.label('tk_t')
    a.bra16('start_rec')

    # ================= start recording into pad r0l (our flow) =================
    a.label('start_rec')
    a.push_l(6)
    a.bclr_abs(6, SMP_FLAGS_LO)                                 # clear stale "take done" so mode 3 re-enters sampling
    a.mov_b_rr('r0l', 'r6l')
    set_byte(D_PATH, 0)                                         # new take: hide the last debug line
    a.mov_b_to_abs('r6l', D_T0)
    a.mov_b_rr('r6l', 'r0h'); a.mov_b_from_abs(CUR_BANK, 'r0l')
    a.mov_l_imm(SAVED, 1); a.jsr(PAD_GET)                       # the pad's entry as it is before the take
    a.mov_b_to_abs('r0l', SAVED_OK)
    a.mov_b_to_abs('r6l', REC_PAD); a.mov_b_to_abs('r6l', SEL_PAD)
    a.mov_b_from_abs(SMODE, 'r0l'); a.cmp_b_imm(SM_HOLD, 'r0l'); a.bne('sr_tap')
    a.mov_b_imm(1, 'r0l'); a.bra('sr_h')
    a.label('sr_tap'); a.mov_b_imm(0, 'r0l')
    a.label('sr_h'); a.mov_b_to_abs('r0l', REC_HOLD)
    a.jsr(SELECT_PAD)
    a.jsr(ARM_TRIGGER)
    a.mov_w_imm(1, 0); a.jsr(MEM_CHECK)
    a.mov_w_rr(0, 0); a.beq('sr_fail')
    set_byte(MSTATE, MS_REC)
    a.mov_w_imm(SCR_RECORD, 0); a.jsr(GOTO_SCREEN)
    a.jsr(SMPL_LOCK)
    a.btst_abs(0, LOOPTAKE); a.bne('sr_ok')                     # an MPC take stops all pads (stock):
    set_byte(LRUN, 0); set_byte(LPEND, 0)                       # the looper is stopped too
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_PLAY, 'r0l'); a.bne('sr_ok')
    set_byte(LSTATE, LS_STOP)
    a.label('sr_ok')
    a.pop_l(6); a.rts()
    a.label('sr_fail')
    set_byte(MSTATE, MS_IDLE)
    a.pop_l(6); a.rts()

    # ================= is the current key our stop? -> r0 = 1/0 =================
    a.label('check_stop')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_REC, 'r0l'); a.bne('cs_no')
    a.mov_w_from_abs(KEY_EVENT, 1)
    a.mov_b_from_abs(REC_HOLD, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('cs_tap')
    a.mov_b_from_abs(REC_PAD, 'r0l'); a.add_b_imm(0x10, 'r0l')
    a.cmp_b_rr('r0l', 'r1l'); a.bne('cs_no')
    a.btst_imm(6, 'r1h'); a.beq('cs_no'); a.bra('cs_yes')      # HOLD: release of the held pad stops
    a.label('cs_tap')                                           # TAP / CLASSIC / NEXT FREE: ANY pad press stops
    a.mov_b_rr('r1l', 'r0l'); a.and_w_imm(0x00F0, 0); a.cmp_w_imm(0x0010, 0); a.bne('cs_no')
    a.btst_imm(6, 'r1h'); a.bne('cs_no')
    a.label('cs_yes'); a.mov_w_imm(1, 0); a.rts()
    a.label('cs_no'); a.mov_w_imm(0, 0); a.rts()

    # ================= key group 1: pads =================
    a.label('g1')
    a.jsr('late_key'); a.bne16('ret1')
    a.btst_abs(0, LOOPTAKE); a.beq('g1_ours'); a.jmp(STOCK_G1)    # looper take: pads play as usual
    a.label('g1_ours')
    a.push_l(5)
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_REC, 'r0l'); a.bne16('g1_notrec')
    # our take flow: pads never reach the stock handler
    a.mov_w_from_abs(KEY_EVENT, 5)
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCR_RECORD, 0); a.bne('g1_take')
    a.bsr16('check_stop')
    a.mov_w_rr(0, 0); a.beq('g1_eat')                        # recording: other pads do nothing
    a.mov_w_imm(K_PADSMPL, 0); a.mov_w_to_abs(0, KEY_EVENT)  # becomes PAD SAMPLING for the record screen
    a.mov_w_imm(0, 0); a.pop_l(5); a.rts()                   # 0 = not handled -> event 9 to screen 0x22
    a.label('g1_take')                                       # take done (or any other screen): pad press = pick + KEEP
    a.btst_imm(6, 'r5h'); a.bne('g1_eat')
    a.mov_b_rr('r5l', 'r0l'); a.and_w_imm(0x000F, 0); a.mov_b_imm(ord('G'), 'r0h')
    a.bsr16('pick')
    a.label('g1_eat')
    a.mov_w_imm(1, 0); a.pop_l(5); a.rts()
    a.label('g1_notrec')
    a.mov_w_from_abs(KEY_EVENT, 5)
    a.mov_w_rr(5, 0); a.and_w_imm(0x00F0, 0); a.cmp_w_imm(0x0010, 0); a.bne('g1_nk')      # a pad code?
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('g1_nk')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_KEYS, 'r0l'); a.beq16('g1_keys'); a.cmp_b_imm(P_KSET, 'r0l'); a.beq16('g1_keys')
    a.cmp_b_imm(P_DDS, 'r0l'); a.beq16('g1_keys')
    a.cmp_b_imm(P_MFX, 'r0l'); a.beq16('g1_mfx')
    a.label('g1_nk')
    a.btst_imm(6, 'r5h'); a.bne16('g1_stock')                # releases: stock
    a.mov_w_rr(5, 0); a.and_w_imm(0x00F0, 0); a.cmp_w_imm(0x0010, 0); a.bne16('g1_stock')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_ARMED, 'r0l'); a.beq16('g1_go')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('g1_nosel')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_MPC, 'r0l'); a.bne('g1_nosel')
    a.mov_b_rr('r5l', 'r0l'); a.and_w_imm(0x000F, 0); a.mov_b_to_abs('r0l', SELPAD)   # MPC page: pad = select it
    set_byte(MSG, 0)
    a.bsr16('draw')
    a.mov_w_from_abs(KEY_EVENT, 5)
    a.label('g1_nosel')
    a.btst_imm(0, 'r5h'); a.beq16('g1_stock')                # not SHIFT (stock plays the pad)
    a.mov_b_from_abs(SMODE, 'r0l'); a.cmp_b_imm(SM_TAP, 'r0l'); a.bcs16('g1_stock')   # TAP(2)/HOLD(3) only
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne16('g1_stock')
    a.label('g1_go')
    a.mov_w_rr(5, 0); a.and_w_imm(0x000F, 0)
    a.bsr16('start_rec')
    a.mov_w_imm(1, 0); a.pop_l(5); a.rts()
    a.label('g1_keys')                                       # KEYS page: the pads are the keyboard
    a.mov_b_from_abs(KSTATE, 'r0l'); a.cmp_b_imm(KS_PLAY, 'r0l'); a.bne('g1k_src')
    a.mov_w_rr(5, 0); a.and_w_imm(0x000F, 0); a.add_b_imm(PAD2KEY, 'r0l')          # pad -> key id
    a.btst_imm(6, 'r5h'); a.bne('g1k_off')
    a.mov_b_imm(KEYS_LEVEL, 'r1l'); a.bsr16('arp_on'); a.bra16('g1k_eat')
    a.label('g1k_off'); a.bsr16('arp_off')
    a.label('g1k_eat'); a.mov_w_imm(1, 0); a.pop_l(5); a.rts()
    a.label('g1_mfx')                                        # MFX page, PADS 1-3 = FX SWITCH: pads 1-3 bypass slots 1-3
    a.mov_b_from_abs(MON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('g1_nk')
    a.mov_b_from_abs(MPADS, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('g1_nk')
    a.mov_w_rr(5, 0); a.and_w_imm(0x000F, 0); a.cmp_b_imm(3, 'r0l'); a.bcc16('g1_nk')    # pads 4-16 play as usual
    a.btst_imm(6, 'r5h'); a.bne16('g1k_eat')                                             # releases: eaten
    a.mov_b_imm(1, 'r1l'); a.cmp_b_imm(0, 'r0l'); a.beq('g1m_t'); a.shll_b('r1l'); a.cmp_b_imm(1, 'r0l'); a.beq('g1m_t')
    a.shll_b('r1l')
    a.label('g1m_t'); a.mov_b_from_abs(MBYP, 'r0l'); a.xor_b_rr('r1l', 'r0l'); a.mov_b_to_abs('r0l', MBYP)
    a.bsr16('mfx_levels'); a.bsr16('mfx_padleds'); a.bsr16('draw'); a.bra16('g1k_eat')
    a.label('g1k_src')                                       # picking: a pad hit = that pad onto the keys
    a.btst_imm(6, 'r5h'); a.bne16('g1k_eat')                   # releases eaten (stock would stop a GATE pad mid-capture)
    a.cmp_b_imm(KS_IDLE, 'r0l'); a.bne16('g1k_eat')            # sampling: pads do nothing
    a.mov_b_from_abs(KBSEL, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('g1k_pick')
    a.mov_b_rr('r5l', 'r1l'); a.and_b_imm(0x0F, 'r1l')                              # bank mode: pad = bank
    a.mov_b_from_abs(KBANK, 'r0l'); a.and_b_imm(0x30, 'r0l'); a.add_b_rr('r1l', 'r0l')
    a.mov_b_to_abs('r0l', KBANK); set_byte(KBSEL, 0)
    a.bsr16('draw'); a.bra16('g1k_eat')
    a.label('g1k_pick')
    a.mov_b_rr('r5l', 'r0l'); a.and_w_imm(0x000F, 0); a.mov_b_to_abs('r0l', KSRC)
    a.bsr16('keys_sample'); a.bsr16('draw'); a.bra16('g1k_eat')
    a.label('g1_stock')
    a.pop_l(5); a.jmp(STOCK_G1)

    # ================= pad hit after the take: r0l = pad, r0h = path tag. Pick (CLASSIC), then KEEP =================
    a.label('pick')
    a.push_l(6)
    a.mov_b_rr('r0l', 'r6l'); a.mov_b_rr('r0h', 'r6h')
    a.mov_b_to_abs('r6h', D_PATH); a.mov_b_to_abs('r6l', D_P)
    a.mov_b_from_abs(SMP_PAD, 'r0l'); a.mov_b_to_abs('r0l', D_T)
    a.mov_b_from_abs(SMODE, 'r0l'); a.cmp_b_imm(SM_CLASSIC, 'r0l'); a.bne('pk_n')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCR_DONE, 0); a.bne('pk_c')
    a.mov_b_rr('r6l', 'r0l'); a.bsr16('assign'); a.bra('pk_keep')
    a.label('pk_n'); set_byte(D_RES, ord('N')); a.bra('pk_keep')
    a.label('pk_c'); set_byte(D_RES, ord('C'))
    a.label('pk_keep')
    a.bsr16('keep')
    a.pop_l(6); a.rts()

    # ================= CLASSIC: pad r0l gets the take, the take pad T gets back its saved entry =================
    # stock 0x23 event 2 has already written the take into T: 0x1229C2(T<<8|bank, &0x4277D8)
    a.label('assign')
    a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_b_rr('r0l', 'r6l')                                  # r6l = P
    a.mov_b_from_abs(SMP_PAD, 'r6h')                          # r6h = T
    a.cmp_b_rr('r6l', 'r6h'); a.bne('as_diff')
    set_byte(D_RES, ord('S')); a.bra16('as_out')              # same pad: the take stays where it is
    a.label('as_diff')
    a.mov_b_from_abs(SMP_BANK, 'r5l')                         # r5l = bank
    a.sub_l_imm(32, 7)                                        # sp+0 = the take's pad entry
    a.mov_b_rr('r6h', 'r0h'); a.mov_b_rr('r5l', 'r0l'); a.mov_l_rr(7, 1); a.jsr(PAD_GET)
    a.mov_w_rr(0, 0); a.bne('as_got')
    set_byte(D_RES, ord('F')); a.bra16('as_free')
    a.label('as_got')
    a.mov_b_rr('r6l', 'r0h'); a.mov_b_rr('r5l', 'r0l'); a.mov_l_rr(7, 1); a.jsr(PAD_SET)        # P <- take
    a.mov_b_from_abs(SAVED_OK, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('as_rest')
    a.mov_b_imm(ord('k'), 'r0l'); a.bra('as_res')
    a.label('as_rest')
    a.mov_b_rr('r6h', 'r0h'); a.mov_b_rr('r5l', 'r0l'); a.mov_l_imm(SAVED, 1); a.jsr(PAD_SET)  # T <- before the take
    a.mov_b_imm(ord('K'), 'r0l')
    a.label('as_res'); a.mov_b_to_abs('r0l', D_RES)
    a.mov_b_to_abs('r6l', SELPAD)                                                              # P is now selected
    a.mov_w_imm(0, 8); a.mov_b_imm(0, 'r0l'); a.jsr(PAD_SET_POST)                             # as stock after a set
    a.mov_w_imm(1, 0); a.jsr(PAD_REFRESH)
    a.label('as_free'); a.add_l_imm(32, 7)
    a.label('as_out')
    a.pop_l(6); a.pop_l(5); a.pop_l(4)
    a.rts()

    # ================= screen 0x22 (recording) wrapper =================
    a.label('w22')
    a.push_l(6)
    a.mov_w_rr(0, 6)
    a.btst_abs(0, LOOPTAKE); a.bne('w22_ours')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_REC, 'r0l'); a.bne16('w22_stock')    # stock flows: stock screen
    a.label('w22_ours')
    a.cmp_w_imm(0x0005, 6); a.bne('w22_n5')
    a.bsr16('take_draw'); a.bra16('w22_ret')                    # redraw: ours only
    a.label('w22_n5')
    a.cmp_w_imm(0x0006, 6); a.bne('w22_n6')
    a.bsr16('rec_idle'); a.bra16('w22_ret')                     # idle: stock logic without its drawing
    a.label('w22_n6')
    a.cmp_w_imm(0x0000, 6); a.bne16('w22_n0')
    a.mov_w_rr(6, 0); a.jsr(STOCK_SCR22)                        # enter: stock arms the take, then our state
    a.bsr16('rec_init')
    a.btst_abs(0, LOOPTAKE); a.beq16('w22_ret')
    a.bsr16('lp_clock'); a.mov_l_from_abs(LPHASE, 0); a.mov_l_to_abs(0, LTAKE_PH)   # overdub starts here
    a.bsr16('mx_extra'); a.bsr16('lp_target'); a.bsr16('cnt_lead')
    trace('K', lambda: (a.mov_b_from_abs(SIG_STAT, 'r0h'), a.mov_b_from_abs(LSTATE, 'r0l')))   # looper take armed (0x22 enter)
    set_byte(LV_IDLE1, 1)
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_DUB, 'r0l'); a.bne16('w22_ret')
    a.bclr_abs(0, SIG_STAT); a.bclr_abs(2, SIG_WAIT_LO)         # v2.01: an overdub never waits for a signal. While the wait
                                                                # flag stays set the take never ends by itself (REC_T0 follows
                                                                # the clock) and stock drops the take when it stops (0x13CBB4)
    a.bra16('w22_ret')
    a.label('w22_n0')
    a.cmp_w_imm(0x0009, 6); a.bne16('w22_stock')
    a.mov_w_from_abs(KEY_EVENT, 0); a.cmp_w_imm(K_EXIT, 0); a.bne('w22_pad')
    a.btst_abs(0, LOOPTAKE); a.beq('w22_mpcx')
    a.bsr16('lp_cancel'); set_byte(LMSG, 3); a.bra16('w22_ret') # looper take: EXIT cancels it
    a.label('w22_mpcx')
    set_byte(MSTATE, MS_IDLE); set_byte(MSG, 3); set_byte(D_PATH, 0)   # EXIT: cancel. Leaving 0x22 stops it,
    set_byte(PAGE, P_MPC)                                               # 0x23 never writes the take to a pad
    a.jsr(SMPL_UNLOCK)                                                  # (go-to is refused while locked)
    a.mov_w_imm(SCREEN, 0); a.jsr(GOTO_SCREEN)
    a.pop_l(6); a.rts()
    a.label('w22_pad')
    a.bsr16('check_stop')
    a.mov_w_rr(0, 0); a.beq('w22_stock')
    a.mov_w_imm(K_PADSMPL, 0); a.mov_w_to_abs(0, KEY_EVENT)
    a.label('w22_stock')
    a.mov_w_rr(6, 0); a.pop_l(6); a.jmp(STOCK_SCR22)
    a.label('w22_ret')
    a.pop_l(6); a.rts()

    # ================= screen 0x23 (sample done) wrapper: KEEP / CANCEL / pad pick =================
    a.label('w23')
    a.push_l(6)
    a.mov_w_rr(0, 6)
    a.btst_abs(0, LOOPTAKE); a.bne16('w23_lp')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_REC, 'r0l'); a.bne16('w23_stock')
    a.cmp_w_imm(0x0009, 6); a.bne16('w23_ev')
    a.mov_w_from_abs(KEY_EVENT, 0)
    a.cmp_w_imm(K_ENTER, 0); a.bne('w23_notkeep')
    set_byte(D_PATH, ord('E')); set_byte(D_RES, ord('-'))       # ENTER: keep on the take pad
    a.mov_b_from_abs(SMP_PAD, 'r0l'); a.mov_b_to_abs('r0l', D_T); a.mov_b_to_abs('r0l', D_P)
    a.bsr16('keep')
    a.pop_l(6); a.rts()
    a.label('w23_notkeep')
    a.cmp_w_imm(K_EXIT, 0); a.bne16('w23_pad')
    a.jsr(PREVIEW_STOP_A); a.jsr(PREVIEW_STOP_B)                # EXIT: cancel. Stop the preview like stock EXIT,
    a.mov_b_from_abs(SAVED_OK, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('w23_norest')
    a.mov_b_from_abs(SMP_PAD, 'r0h'); a.mov_b_from_abs(SMP_BANK, 'r0l')
    a.mov_l_imm(SAVED, 1); a.jsr(PAD_SET)                       # put the take pad back as it was before the take,
    a.mov_w_imm(0, 8); a.mov_b_imm(0, 'r0l'); a.jsr(PAD_SET_POST)
    a.mov_w_imm(1, 0); a.jsr(PAD_REFRESH)
    a.label('w23_norest')
    a.bsr16('keep')                                             # then home
    set_byte(MSG, 3); set_byte(D_PATH, 0)
    a.pop_l(6); a.rts()
    a.label('w23_pad')                                          # pads land here if the screen masks key group 1
    a.mov_w_rr(0, 1); a.and_w_imm(0x00F0, 0); a.cmp_w_imm(0x0010, 0); a.bne16('w23_stock')
    a.btst_imm(6, 'r1h'); a.bne('w23_ret')                      # release: swallow
    a.mov_b_rr('r1l', 'r0l'); a.and_w_imm(0x000F, 0); a.mov_b_imm(ord('W'), 'r0h')
    a.bsr16('pick')
    a.label('w23_ret')
    a.pop_l(6); a.rts()
    a.label('w23_ev')
    a.cmp_w_imm(0x0005, 6); a.bne('w23_n5')
    a.bsr16('done_draw'); a.bra16('w23_out')                    # redraw: ours only
    a.label('w23_n5')
    a.cmp_w_imm(0x0006, 6); a.bne('w23_n6')
    a.bsr16('seg_tick'); a.bra16('w23_out')                     # idle: no stock meter
    a.label('w23_n6')
    a.cmp_w_imm(0x0002, 6); a.bne('w23_n2')
    a.mov_w_rr(6, 0); a.jsr(STOCK_SCR23)                        # shown: stock writes the take into the pad
    a.bsr16('done_draw'); a.bra16('w23_out')                    # (and draws "Now Working..."), then ours
    a.label('w23_n2')
    a.cmp_w_imm(0x0000, 6); a.bne16('w23_stock')
    a.mov_w_rr(6, 0); a.jsr(STOCK_SCR23)                        # stock enter, then see where it went
    a.mov_w_from_abs(PENDING_SCREEN, 0); a.and_w_imm(0x7FFF, 0)
    a.cmp_w_imm(SCR_PARAMS, 0); a.beq('w23_cancelled')
    a.cmp_w_imm(SCR_AUTOTRIM, 0); a.bne('w23_out')
    set_byte(MSTATE, MS_IDLE)                                   # auto trim/divide: leave it to stock
    a.bra('w23_out')
    a.label('w23_cancelled')                                    # empty take: home instead of stock params
    set_byte(MSTATE, MS_IDLE)
    a.jsr(SMPL_UNLOCK)
    a.jsr(PAD_NORMAL)
    a.mov_w_imm(SCREEN, 0); a.jsr(GOTO_SCREEN)
    a.label('w23_out')
    a.pop_l(6); a.rts()
    a.label('w23_stock')
    a.mov_w_rr(6, 0); a.pop_l(6); a.jmp(STOCK_SCR23)
    # looper take: no keys, our page, the layer is processed as soon as stock has written it
    a.label('w23_lp')
    a.cmp_w_imm(0x0009, 6); a.beq16('w23_out')
    a.cmp_w_imm(0x0005, 6); a.bne('w23_l5')
    a.bsr16('lp_draw'); a.bra16('w23_out')
    a.label('w23_l5')
    a.cmp_w_imm(0x0006, 6); a.bne('w23_l6')
    a.bsr16('seg_tick'); a.bsr16('lp_clock'); a.bsr16('lp_sched')
    a.btst_abs(0, LP_WRITTEN); a.beq16('w23_out')               # first idle after stock wrote the take:
    set_byte(LP_WRITTEN, 0); a.bsr16('lp_layer_done'); a.bra16('w23_out')     # outside the commit
    a.label('w23_l6')
    a.cmp_w_imm(0x0002, 6); a.bne('w23_l2')
    trace('B', lambda: a.mov_w_imm(0, 0))                        # stock write begins
    set_byte(SVON, SV_YES); a.mov_w_rr(6, 0); a.jsr(STOCK_SCR23); set_byte(SVON, 0)            # stock writes the take into its pad
    set_byte(LP_WRITTEN, 1)
    trace('W', lambda: (a.mov_b_from_abs(SMP_PAD, 'r0l'), a.extu_w(0)))
    a.bsr16('lp_draw'); a.bra16('w23_out')                      # cover stock's "Now Working..."
    a.label('w23_l2')
    a.cmp_w_imm(0x0000, 6); a.bne16('w23_stock')
    trace('E', lambda: a.mov_w_from_abs(TAKE_WAVE, 0))
    a.mov_w_rr(6, 0); a.jsr(STOCK_SCR23)
    trace('P', lambda: a.mov_w_from_abs(PENDING_SCREEN, 0))
    a.mov_w_from_abs(PENDING_SCREEN, 0); a.and_w_imm(0x7FFF, 0)
    a.cmp_w_imm(SCR_PARAMS, 0); a.bne16('w23_out')
    a.bsr16('lp_take_failed'); a.bra16('w23_out')               # empty take

    # ================= KEEP the take: back to the MPC page with normal pad play =================
    a.label('keep')
    a.jsr(SMPL_UNLOCK)
    a.jsr(PAD_NORMAL)
    a.bclr_abs(6, SMP_FLAGS_LO)                                 # take flow over: clear "take done"
    set_byte(MSTATE, MS_IDLE); set_byte(PAGE, P_MPC)
    a.mov_w_imm(SCREEN, 0); a.jsr(GOTO_SCREEN)
    a.rts()

    # ================= key group 8: SONG / SYSTEM / SAMPLE =================
    a.label('g8')
    a.mov_w_from_abs(KEY_EVENT, 0)
    for k in (K_SONG, K_SAMPLE, K_SYSTEM, K_SH_SYSTEM):
        a.cmp_w_imm(k, 0); a.beq('g8_ours')
    a.jmp(STOCK_G8)
    a.label('g8_ours')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_REC, 'r0l'); a.beq16('g8_ret1')   # our take runs: ignore
    a.mov_w_from_abs(KEY_EVENT, 0)
    a.cmp_w_imm(K_SONG, 0); a.beq('g8_loop')
    a.cmp_w_imm(K_SYSTEM, 0); a.beq('g8_keys')
    a.cmp_w_imm(K_SH_SYSTEM, 0); a.beq16('g8_sys')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('g8_mpc')         # SAMPLE ...
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_MPC, 'r0l'); a.bne('g8_mpc')
    a.bsr16('take_key'); a.bra16('g8_ret1')                                          # ... on the MPC page = take
    a.label('g8_loop'); a.mov_b_imm(P_LOOP, 'r0l'); a.bra('g8_set')
    a.label('g8_mpc'); a.mov_b_imm(P_MPC, 'r0l'); a.bra('g8_set')
    a.label('g8_keys'); a.bsr16('keys_enter'); a.mov_b_imm(P_KEYS, 'r0l')
    a.label('g8_set'); a.mov_b_to_abs('r0l', PAGE)
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_ARMED, 'r0l'); a.bne('g8_show')
    set_byte(MSTATE, MS_IDLE)
    a.label('g8_show')
    show_page()
    a.bra('g8_ret1')
    a.label('g8_sys'); a.mov_w_imm(SCR_SYSTEM, 0); a.jsr(GOTO_SCREEN)
    a.label('g8_ret1'); a.mov_w_imm(1, 0); a.rts()

    # ================= key groups 3 + 6 on the LOOP page: PLAY / STOP, STATUS A-D =================
    def loop_page(no):                                            # ours only while the LOOP page (or its take) shows
        ok, st = uniq('lpg'), uniq('lps')
        a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LSET, 'r0l'); a.beq(st); a.cmp_b_imm(P_LOOP, 'r0l'); a.bne16(no)
        a.btst_abs(0, LOOPTAKE); a.bne(ok); a.label(st)
        a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne16(no)
        a.label(ok)
    a.label('g3')
    a.jsr('late_key'); a.bne16('ret1')
    a.mov_w_from_abs(KEY_EVENT, 0); a.and_w_imm(0xBFFF, 0)        # press or release
    a.cmp_w_imm(K_PLAY, 0); a.beq('g3_our'); a.cmp_w_imm(K_STOP, 0); a.beq('g3_our')
    a.label('g3_no'); a.jmp(STOCK_G3)
    a.label('g3_our')
    loop_page('g3_away')
    a.mov_w_from_abs(KEY_EVENT, 0)
    a.cmp_w_imm(K_PLAY, 0); a.bne('g3_stop')
    a.btst_abs(0, LOOPTAKE); a.bne16('ret1')                      # a take runs: PLAY waits
    a.mov_b_from_abs(NLAYER, 'r0l'); a.beq16('ret1')
    set_byte(LMSG, 0); set_byte(MSG, 0); a.bsr16('lp_same'); a.bne16('ret1'); a.bsr16('lp_restart'); a.bra16('ret1')
    a.label('g3_stop')
    a.cmp_w_imm(K_STOP, 0); a.bne16('ret1')
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_BUSY, 'r0l'); a.beq16('ret1')     # the take is being saved
    set_byte(LMSG, 0); set_byte(MSG, 0); set_byte(CNTST, 0); a.bsr16('lp_stop_all'); a.bra16('ret1')
    a.label('g3_away')                                            # another Rosetta page: STOP also stops the loops
    a.mov_w_from_abs(KEY_EVENT, 0); a.cmp_w_imm(K_STOP, 0); a.bne16('g3_no')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne16('g3_no')
    a.btst_abs(0, LRUN); a.beq16('g3_no')
    a.bsr16('lp_stop_all'); a.jmp(STOCK_G3)

    a.label('g6')
    a.mov_w_from_abs(KEY_EVENT, 0); a.and_w_imm(0xBFFC, 0); a.cmp_w_imm(K_STATUS, 0); a.bne16('g6_no')
    loop_page('g6_no')
    a.mov_w_from_abs(KEY_EVENT, 0); a.btst_imm(6, 'r0h'); a.bne16('ret1')             # release
    a.and_b_imm(3, 'r0l'); a.bsr16('lp_mute'); a.bra16('ret1')
    a.label('g6_no'); a.jmp(STOCK_G6)

    # ================= key group 2: PAD SAMPLING =================
    a.label('g2')
    a.jsr('late_key'); a.bne16('ret1')
    a.mov_w_from_abs(KEY_EVENT, 0); a.and_w_imm(0xFEFF, 0); a.cmp_w_imm(K_PADBANK, 0); a.bne('g2_npb')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('g2_npb')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_KEYS, 'r0l'); a.beq('g2_pb'); a.cmp_b_imm(P_KSET, 'r0l'); a.beq('g2_pb')
    a.cmp_b_imm(P_DDS, 'r0l'); a.bne('g2_npb')
    a.label('g2_pb'); a.bsr16('keys_bankkey'); a.bra16('ret1')
    a.label('g2_npb')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LSET, 'r0l'); a.bne('g2_nls')      # LOOP SETUP: the tap counts, on the LOOP page
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('g2_nls'); a.mov_w_from_abs(KEY_EVENT, 0); a.cmp_w_imm(K_PADSMPL, 0); a.bne('g2_nls'); set_byte(PAGE, P_LOOP)
    a.label('g2_nls')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LOOP, 'r0l'); a.bne('g2_nl')      # looper: PAD SAMPLING
    a.btst_abs(0, LOOPTAKE); a.bne('g2_lp')                                         # (= footswitch) is ours
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('g2_nl')
    a.label('g2_lp')
    a.mov_w_from_abs(KEY_EVENT, 0)
    a.cmp_w_imm(K_PADSMPL, 0); a.bne('g2_lr')
    a.bsr16('lp_press'); a.bra16('ret1')
    a.label('g2_lr')
    a.cmp_w_imm(K_PADSMPL | 0x4000, 0); a.bne('g2_nl')
    a.bsr16('lp_release'); a.bra16('ret1')
    a.label('g2_nl')
    a.mov_w_from_abs(KEY_EVENT, 0)
    a.cmp_w_imm(K_PADSMPL, 0); a.beq('ps_plain')
    a.cmp_w_imm(K_SH_PADSMPL, 0); a.beq16('ps_shift')
    a.jmp(STOCK_G2)
    a.label('ps_plain')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_REC, 'r0l'); a.beq16('ret0')     # our take: the screen decides
    a.mov_w_from_abs(SCREEN_FLAGS, 0); a.btst_imm(7, 'r0l'); a.bne16('ret0')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCR_SELECT_PAD, 0); a.bcs('ps_ok')
    a.cmp_w_imm(SCR_AUTOTRIM + 1, 0); a.bcs16('ret0')                                # 0x1F..0x24: stock sampling
    a.label('ps_ok')
    a.bsr16('take_key'); a.bra16('ret1')
    a.label('ps_shift')
    set_byte(MSTATE, MS_IDLE)                                     # stock flow: drop ours
    a.mov_w_from_abs(SCREEN_FLAGS, 0); a.btst_imm(7, 'r0l'); a.bne('ret0')
    a.mov_w_imm(SCR_SELECT_PAD, 0); a.jsr(GOTO_SCREEN)
    a.label('ret1'); a.mov_w_imm(1, 0); a.rts()
    a.label('ret0'); a.mov_w_imm(0, 0); a.rts()

    # ================= record screen (0x22) =================
    def putc(ch, ptr=1):                                        # @er<ptr>+ = ch
        a.mov_b_imm(ord(ch), 'r0l'); a.mov_b_st('r0l', ptr); a.adds1(ptr)
    def puts_ram(s, ptr=1):
        for ch in s: putc(ch, ptr)
    def since(var):                                             # er0 = now - @var (ms)
        a.jsr('now_ms0'); a.mov_l_from_abs(var, 1); a.sub_l(1, 0)
    def emit_meter(y0):                                         # 4 lit rows from y0, baseline, peak mark (uses r3l)
        nx = uniq('mt')
        a.mov_b_from_abs(METER_N, 'r3l'); a.mov_b_rr('r3l', 'r0l'); a.add_b_rr('r0l', 'r3l'); a.add_b_rr('r0l', 'r3l')
        a.inc_b('r3l')                                          # lit width 3n + 1
        for y in range(y0, y0 + 5):
            a.mov_l_imm('meter_pat', 0); a.mov_b_imm(y, 'r1h')
            if y < y0 + 4: a.mov_b_rr('r3l', 'r2l')
            else: a.mov_b_imm(128, 'r2l')                       # baseline under every segment
            a.bsr16('gfx_patrow')
        a.mov_b_from_abs(PEAK, 'r0l'); a.beq(nx)
        a.mov_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r1l'); a.add_b_imm(0x100 - 2, 'r1l')
        a.mov_b_imm(y0 - 1, 'r1h'); a.mov_b_imm(2, 'r2l'); a.mov_b_imm(6, 'r2h'); a.bsr16('gfx_fill')   # peak mark
        a.label(nx)
    def pad_txt(var):                                           # TXT = "PAD 05" for pad index @var
        a.mov_l_imm(TXT, 1); puts_ram('PAD ')
        a.mov_b_from_abs(var, 'r0l'); a.and_b_imm(0x0F, 'r0l'); a.bsr16('dec2')
        a.mov_b_st('r0h', 1); a.adds1(1); a.mov_b_st('r0l', 1); a.adds1(1); putc('\0')

    a.label('rec_init')                                         # after stock enter
    a.jsr('now_ms0'); a.mov_l_to_abs(0, REC_T0); a.mov_l_to_abs(0, LAST_DRAW)
    a.sub_l(0, 0); a.mov_l_to_abs(0, REC_MS)
    for v in (PEAK, PEAK_HOLD, METER_N, HIST_N, HIST_CNT, HIST_MAX, HIST): a.mov_b_to_abs('r0l', v)
    set_byte(HIST_DIV, 1)
    a.rts()

    a.label('rec_idle')
    a.bsr16('seg_tick')
    a.mov_w_imm(0, 0); a.jsr(MEM_CHECK); a.mov_w_rr(0, 0); a.bne('ri_mem')
    a.mov_w_imm(EV_STOCK_FINISH, 0); a.jmp(STOCK_SCR22)         # disk full: stock stops the take -> 0x23
    a.label('ri_mem')
    a.btst_abs(2, SIG_WAIT_LO); a.beq('ri_rec')                 # waiting for the signal?
    a.btst_abs(0, SIG_STAT); a.bne('ri_wait')                   # not yet
    a.bclr_abs(2, SIG_WAIT_LO)                                  # it came: "Now Sampling" (as stock)
    a.mov_l_imm(TXT_NOW_SAMPLING, 0); a.mov_l_to_abs(0, REC_TXT_PTR)
    a.label('ri_wait')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, REC_T0)    # the timer starts with the signal
    a.label('ri_rec')
    a.bsr16('rec_since'); a.mov_l_to_abs(0, REC_MS)
    a.btst_abs(0, LOOPTAKE); a.beq16('ri_frame')
    a.btst_abs(0, LV_IDLE1); a.beq('lv_ri1')                    # first idle: I = waiting-signal byte, trigger mode
    set_byte(LV_IDLE1, 0)
    trace('I', lambda: (a.mov_b_from_abs(SIG_WAIT_LO, 'r0h'), a.mov_b_from_abs(TRIG_MODE, 'r0l')))
    a.label('lv_ri1')
    a.bsr16('lp_clock'); a.bsr16('lp_sched')                    # looper: layers keep starting on time
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_DUB, 'r0l'); a.bne('ri_rec1')
    a.mov_w_from_abs(LLEN_MS, 0); a.extu_l(0); a.add_l_imm(DUB_MARGIN_MS, 0)       # overdub: one loop + margin
    a.push_l(0); a.mov_l_from_abs(LMIXX, 0); a.push_l(2); a.bsr16('u2ms'); a.pop_l(2); a.pop_l(1); a.add_l_rr(1, 0)      # (+ what a mix needs)
    a.bra16('ri_lim')
    a.label('ri_rec1')
    a.btst_abs(0, LXT); a.beq('ri_nxt')
    a.mov_l_imm(BL_X, 0); a.bsr16('u2ms'); a.add_l_imm(4, 0); a.push_l(0); since(LCLOSE); a.pop_l(1); a.cmp_l_rr(1, 0); a.bcs16('ri_frame')
    a.mov_w_to_abs(0, LXMS); a.jsr('now_ms0'); a.mov_l_to_abs(0, LCLOSE); set_byte(LXT, 0)
    a.mov_w_imm(EV_STOCK_FINISH, 0); a.jmp(STOCK_SCR22)
    a.label('ri_nxt'); a.bsr16('rec_click')
    a.mov_l_from_abs(LTGT, 0); a.beq('ri_rec1t'); a.mov_l_from_abs(LTGMS, 0); a.add_l_imm(DUB_MARGIN_MS, 0)      # by bars: ends by itself
    a.mov_l_from_abs(REC_MS, 1); a.cmp_l_rr(0, 1); a.bcs16('ri_frame')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LCLOSE); set_byte(LCLOSED, 1)      # (ld_l1c counts back from here to the last bar's end)
    a.sub_l(0, 0); a.bra16('ri_lim')
    a.label('ri_rec1t')
    a.mov_l_imm(2 * MAX_MS2 + DUB_MARGIN_MS, 0)                                  # first layer: 60 s max
    a.label('ri_lim')
    a.mov_l_from_abs(REC_MS, 1); a.cmp_l_rr(0, 1); a.bcs('ri_frame')
    set_byte(LSTATE, LS_BUSY); trace('S', lambda: a.mov_w_imm(2, 0))
    a.mov_w_imm(EV_STOCK_FINISH, 0); a.jmp(STOCK_SCR22)         # long enough: stock stops the take -> 0x23
    a.label('ri_frame')
    since(LAST_DRAW)
    a.btst_abs(0, LOOPTAKE); a.beq('ri_fr100')
    a.cmp_l_imm(LP_FRAME_MS, 0); a.bcs('ri_out'); a.bra('ri_fr')               # looper page: 4 per second
    a.label('ri_fr100')
    a.cmp_l_imm(FRAME_MS, 0); a.bcs('ri_out')
    a.label('ri_fr')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LAST_DRAW)
    a.bsr16('rec_frame'); a.bsr16('take_draw')
    a.label('ri_out')
    a.mov_w_imm(0, 0); a.rts()
    a.label('take_draw')                                        # our record screen or the LOOP page
    a.btst_abs(0, LOOPTAKE); a.beq16('rec_draw'); a.bra16('lp_draw')

    # one frame: meter segments + peak hold, level history (recording only)
    a.label('rec_frame')
    a.mov_b_from_abs(LVL_L, 'r0l'); a.mov_b_from_abs(LVL_R, 'r0h')
    a.cmp_b_rr('r0h', 'r0l'); a.bcc('rf_lr'); a.mov_b_rr('r0h', 'r0l')   # r0l = max(L, R)
    a.label('rf_lr')
    a.and_b_imm(0x7F, 'r0l')
    a.btst_abs(2, SIG_WAIT_LO); a.bne('rf_meter')
    a.mov_b_from_abs(HIST_MAX, 'r1l'); a.cmp_b_rr('r0l', 'r1l'); a.bcc('rf_hm')
    a.mov_b_to_abs('r0l', HIST_MAX)
    a.label('rf_hm')
    a.mov_b_from_abs(HIST_CNT, 'r1l'); a.inc_b('r1l'); a.mov_b_to_abs('r1l', HIST_CNT)
    a.mov_b_from_abs(HIST_DIV, 'r1h'); a.cmp_b_rr('r1h', 'r1l'); a.bcs('rf_meter')     # cnt < div
    a.push_l(0)
    a.mov_b_imm(0, 'r1l'); a.mov_b_to_abs('r1l', HIST_CNT)
    a.mov_b_from_abs(HIST_MAX, 'r0l'); a.bsr16('hist_push')
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', HIST_MAX)
    a.pop_l(0)
    a.label('rf_meter')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm('meter_tab', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l')
    a.mov_b_to_abs('r0l', METER_N)
    a.mov_b_from_abs(PEAK, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.bcs('rf_fall')          # n < peak
    a.mov_b_to_abs('r0l', PEAK); set_byte(PEAK_HOLD, PEAK_HOLD_FR); a.rts()
    a.label('rf_fall')
    a.mov_b_from_abs(PEAK_HOLD, 'r0l'); a.beq('rf_drop')
    a.dec_b('r0l'); a.mov_b_to_abs('r0l', PEAK_HOLD); a.rts()
    a.label('rf_drop')
    a.dec_b('r1l'); a.mov_b_to_abs('r1l', PEAK); a.rts()

    # r0l -> history; when full, merge pairs (max) and double the step
    a.label('hist_push')
    a.push_l(3)
    a.mov_b_rr('r0l', 'r3h')
    a.mov_b_from_abs(HIST_N, 'r0l'); a.cmp_b_imm(HIST_LEN, 'r0l'); a.bcs('hp_put')
    a.mov_l_imm(HIST, 1); a.mov_l_imm(HIST, 2); a.mov_b_imm(HIST_LEN // 2, 'r3l')
    a.label('hp_merge')
    a.mov_b_ldinc(1, 'r0l'); a.mov_b_ldinc(1, 'r0h')
    a.cmp_b_rr('r0h', 'r0l'); a.bcc('hp_mx'); a.mov_b_rr('r0h', 'r0l')
    a.label('hp_mx')
    a.mov_b_st('r0l', 2); a.adds1(2); a.dec_b('r3l'); a.bne('hp_merge')
    a.mov_b_from_abs(HIST_DIV, 'r0l'); a.cmp_b_imm(128, 'r0l'); a.bcc('hp_n')
    a.add_b_rr('r0l', 'r0l'); a.mov_b_to_abs('r0l', HIST_DIV)
    a.label('hp_n')
    a.mov_b_imm(HIST_LEN // 2, 'r0l'); a.mov_b_to_abs('r0l', HIST_N)
    a.label('hp_put')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm(HIST, 1); a.add_l_rr(0, 1); a.mov_b_st('r3h', 1)
    a.inc_b('r0l'); a.mov_b_to_abs('r0l', HIST_N)
    a.pop_l(3); a.rts()

    a.label('rec_draw')
    a.push_l(2); a.push_l(3)
    a.bsr16('gfx_clear')
    pad_txt(REC_PAD); D.text(1, 10, TXT, 'font_tiny')
    a.btst_abs(2, SIG_WAIT_LO); a.beq('rd_rec')
    D.bitmap(1, 1, 'icon_recring'); D.text(11, 1, 's_wait4')
    D.text(1, 26, 's_waithelp', 'font_tiny'); a.bra16('rd_common')
    a.label('rd_rec')
    a.mov_l_from_abs(REC_MS, 0); a.btst_imm(1, 'r0h'); a.bne('rd_nodot')     # dot blinks (ms bit 9)
    D.bitmap(1, 1, 'icon_recdot')
    a.label('rd_nodot')
    D.text(11, 1, 's_rec'); D.text(1, 26, 's_rechelp', 'font_tiny')
    a.label('rd_common')
    a.mov_l_imm(TXT, 1); a.bsr16('fmt_remain'); D.text(30, 10, TXT, 'font_tiny')
    a.mov_l_from_abs(REC_MS, 0); a.mov_l_imm(TXT, 1); a.bsr16('fmt_time'); D.text(72, 1, TXT, 'font_big')
    emit_meter(18)
    a.bsr16('gfx_flush')
    a.pop_l(3); a.pop_l(2); a.rts()

    # ================= take done screen (0x23) =================
    a.label('done_draw')
    a.push_l(2); a.push_l(3)
    a.bsr16('gfx_clear')
    D.text(1, 1, 's_take')
    a.mov_l_from_abs(REC_MS, 0); a.mov_l_imm(TXT, 1); a.bsr16('fmt_len')       # r0l = 1: append the "S"
    a.mov_b_rr('r0l', 'r3h')
    D.text(30, 0, TXT, 'font_big')
    a.mov_b_rr('r3h', 'r3h'); a.beq('dd_nos')
    a.mov_b_imm(6, 'r1h'); D.text_at_r1('s_S', 'font_tiny')
    a.label('dd_nos')
    D.text(72, 1, 's_gt')
    D.fill(80, 0, 47, 9)
    pad_txt(SMP_PAD); D.mode(gfxlib.M_CLR); D.text(82, 1, TXT); D.mode(gfxlib.M_SET)
    a.mov_b_imm(0, 'r3l')                                       # level envelope, x 0-127
    a.label('dd_env')
    a.mov_b_from_abs(HIST_N, 'r0l'); a.mulxu_b('r3l', 0)
    for _ in range(7): a.shlr_w(0)                              # sample = x * n / 128
    a.extu_l(0); a.mov_l_imm(HIST, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l'); a.and_b_imm(0x7F, 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm('env_tab', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r2h')
    a.mov_b_imm(17, 'r1h'); a.sub_b_rr('r2h', 'r1h'); a.add_b_rr('r2h', 'r2h')
    a.mov_b_rr('r3l', 'r1l'); a.bsr16('gfx_vline')
    a.inc_b('r3l'); a.cmp_b_imm(128, 'r3l'); a.bne('dd_env')
    D.text(1, 26, 's_donehelp', 'font_tiny')
    a.bsr16('gfx_flush')
    a.pop_l(3); a.pop_l(2); a.rts()

    # ================= numbers -> text (er1 = destination, advances) =================
    a.label('fmt2')                                             # r0l 0-99 -> 2 digits
    a.extu_w(0); a.mov_b_imm(10, 'r2l'); a.divxu_b('r2l', 0)
    a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    a.add_b_imm(0x30, 'r0h'); a.mov_b_st('r0h', 1); a.adds1(1)
    a.rts()
    # ---- LAB: ANALOG INPUTS = 14 live bars (raw ADC >> 4), the selected one inverted, its name and value below ----
    a.label('lab_an_d')
    D.fill(1, 25, 126, 1)                                       # baseline
    for ch in range(ADC_N):
        sk = uniq('lan')
        a.mov_b_from_abs(ADC_TAB + ch, 'r0l'); a.shlr_b('r0l'); a.shlr_b('r0l'); a.shlr_b('r0l'); a.shlr_b('r0l')
        a.beq(sk)
        a.mov_b_rr('r0l', 'r2h'); a.mov_b_imm(25, 'r1h'); a.sub_b_rr('r0l', 'r1h')
        a.mov_b_imm(2 + 9 * ch, 'r1l'); a.mov_b_imm(7, 'r2l'); a.bsr16('gfx_fill')
        a.label(sk)
    D.mode(gfxlib.M_INV)                                        # selected channel: its column inverted
    a.mov_b_from_abs(LCH, 'r1l'); a.mov_b_rr('r1l', 'r0l'); a.shll_b('r1l'); a.shll_b('r1l'); a.shll_b('r1l')
    a.add_b_rr('r0l', 'r1l'); a.add_b_imm(1, 'r1l'); a.mov_b_imm(10, 'r1h'); a.mov_b_imm(9, 'r2l'); a.mov_b_imm(15, 'r2h')
    a.bsr16('gfx_fill'); D.mode(gfxlib.M_SET)
    a.mov_l_imm(KROW, 1); row_put('CH ')
    a.mov_b_from_abs(LCH, 'r0l'); a.extu_w(0); a.bsr16('fmt_u'); row_put(' ')
    a.mov_b_from_abs(LCH, 'r0l'); a.extu_w(0); a.extu_l(0); a.shll_l2(0); a.mov_l_imm('lab_chn', 2); a.add_l_rr(0, 2)
    a.mov_l_ind(2, 2); a.bsr16('row_str'); a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    D.text(4, 26, KROW, 'font_tiny')
    a.mov_l_imm(KROW, 1)
    a.mov_b_from_abs(LCH, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(ADC_TAB, 2); a.add_l_rr(0, 2)
    a.mov_b_ld(2, 'r0l'); a.extu_w(0); a.bsr16('fmt_u'); a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    a.mov_b_imm(26, 'r0l'); a.mov_b_to_abs('r0l', KDY); a.bsr16('dd_rval')
    a.rts()
    a.label('lab_an_k')                                         # arrows / dial: pick the channel
    a.mov_b_from_abs(LCH, 'r0l')
    a.cmp_w_imm(K_RIGHT, 5); a.beq('lak_up'); a.cmp_w_imm(K_DOWN, 5); a.beq('lak_up')
    a.cmp_w_imm(K_LEFT, 5); a.beq('lak_dn'); a.cmp_w_imm(K_UP, 5); a.bne('lab_jdone')
    a.label('lak_dn'); a.cmp_b_imm(0, 'r0l'); a.beq('lab_jrd'); a.add_b_imm(0xFF, 'r0l'); a.bra('lak_st')
    a.label('lak_up'); a.cmp_b_imm(ADC_N - 1, 'r0l'); a.bcc('lab_jrd'); a.add_b_imm(1, 'r0l')
    a.label('lak_st'); a.mov_b_to_abs('r0l', LCH)
    a.label('lab_jrd'); a.jmp('redraw')                         # (the key handler's exits are > 32 KB away)
    a.label('lab_jdone'); a.jmp('done')
    # ---- LAB: BUTTONS = the last key event: code, its factory name, press / release ----
    a.label('lab_bt_d')
    a.mov_l_imm(KROW, 1); row_put('LAST KEY  ')
    a.mov_w_from_abs(LKEYW, 0); a.mov_w_rr(0, 0); a.bne('lbd_k'); row_put('-'); a.bra16('lbd_e')
    a.label('lbd_k')
    a.bsr16('key_name'); row_put('  ')
    a.mov_w_from_abs(LKEYW, 0); a.bsr16('hex4w')
    a.mov_w_from_abs(LKEYW, 0); a.btst_imm(6, 'r0h'); a.beq('lbd_e'); row_put(' UP')
    a.label('lbd_e'); a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    D.text(4, 13, KROW, 'font_tiny')
    D.text(4, 23, 's_lbhelp', 'font_tiny')
    a.rts()
    a.label('lab_bt_k'); a.mov_w_to_abs(5, LKEYW); a.jmp('redraw')
    a.label('key_name')                                         # r0l = code -> the factory SW CHECK name at er1 (or ?)
    a.push_l(3); a.push_l(4); a.mov_b_rr('r0l', 'r4l'); a.mov_b_imm(SW_N, 'r4h')    # r4l = code, r4h = entries left
    a.mov_l_imm(SWCODES, 3); a.mov_l_imm(SWNAMES, 2)
    a.label('kname_s'); a.mov_w_ld(3, 0); a.cmp_b_rr('r4l', 'r0l'); a.beq('kname_f')
    a.adds1(3); a.adds1(3); a.add_l_imm(9, 2); a.dec_b('r4h'); a.bne('kname_s')
    row_put('?'); a.bra('kname_x')
    a.label('kname_f'); a.bsr16('row_str')
    a.label('kname_x'); a.pop_l(4); a.pop_l(3); a.rts()
    # ---- LAB: LED SHOW = one LED at a time (its own state restored after), or a chase ----
    a.label('led_code')                                         # r0 = LED_CODES[LEDIX]
    a.mov_b_from_abs(LEDIX, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('led_codes', 2); a.add_l_rr(0, 2)
    a.mov_b_ld(2, 'r0l'); a.extu_w(0); a.rts()                                     # (er2: er1 is the text cursor)
    a.label('led_light')                                        # the current LED on, remembering what it was
    a.mov_b_from_abs(LEDON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('ledl_x')
    a.bsr16('led_code'); a.push_w(0)
    a.mov_w_rr(0, 1); a.and_w_imm(0x00F0, 1); a.shlr_w(1); a.shlr_w(1); a.shlr_w(1); a.extu_l(1)   # er1 = row * 2
    a.add_l_imm(LED_ROWS, 1); a.mov_w_ld(1, 2)                                     # r2 = the row's bits
    a.and_w_imm(0x000F, 0); a.extu_l(0); a.add_l_rr(0, 0); a.add_l_imm(LED_MASKS, 0); a.mov_w_ld(0, 0)
    a.and_w_rr(2, 0); a.mov_b_imm(0, 'r1l'); a.mov_w_rr(0, 0); a.beq('ledl_off'); a.mov_b_imm(1, 'r1l')
    a.label('ledl_off'); a.mov_b_to_abs('r1l', LEDWAS)
    a.pop_w(0); a.jsr(LED_ON); set_byte(LEDON, 1)
    a.label('ledl_x'); a.rts()
    a.label('leda_on')                                          # v2.48: every LED on, as they were is kept in LEDSV
    a.mov_b_from_abs(LEDALL, 'r0l'); a.bne16('leda_x'); a.bsr16('led_restore'); set_byte(LEDALL, 1)
    a.push_l(4); a.push_l(5); a.mov_l_imm(LED_ROWS, 4); a.mov_l_imm(LEDSV, 5)
    for i in range(8): a.mov_l_ld_disp(4 * i, 4, 0); a.mov_l_st_disp(0, 4 * i, 5)
    a.mov_l_imm('led_codes', 4); a.mov_w_imm(len(LED_CODES), 5)
    a.label('leda_l'); a.mov_b_ld(4, 'r0l'); a.extu_w(0); a.jsr(LED_ON); a.adds1(4); a.dec_w1(5); a.bne('leda_l')
    a.pop_l(5); a.pop_l(4)
    a.label('leda_x'); a.rts()
    a.label('leda_off')                                         # ... and back
    set_byte(LEDALL, 0); a.push_l(4); a.push_l(5); a.mov_l_imm('led_codes', 4); a.mov_w_imm(len(LED_CODES), 5)
    a.label('ledo_l'); a.mov_b_ld(4, 'r0l'); a.extu_w(0)
    a.mov_w_rr(0, 1); a.and_w_imm(0x00F0, 1); a.shlr_w(1); a.shlr_w(1); a.shlr_w(1); a.extu_l(1); a.add_l_imm(LEDSV, 1); a.mov_w_ld(1, 2)
    a.mov_w_rr(0, 1); a.and_w_imm(0x000F, 1); a.extu_l(1); a.add_l_rr(1, 1); a.add_l_imm(LED_MASKS, 1); a.mov_w_ld(1, 1)
    a.and_w_rr(2, 1); a.beq('ledo_0'); a.jsr(LED_ON); a.bra('ledo_n')
    a.label('ledo_0'); a.jsr(LED_OFF)
    a.label('ledo_n'); a.adds1(4); a.dec_w1(5); a.bne('ledo_l'); a.pop_l(5); a.pop_l(4); a.rts()
    a.label('led_restore')                                      # the current LED back to what it was
    a.mov_b_from_abs(LEDALL, 'r0l'); a.bne16('leda_off')
    a.mov_b_from_abs(LEDON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('ledr_x')
    set_byte(LEDON, 0)
    a.bsr16('led_code')
    a.mov_b_from_abs(LEDWAS, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.bne('ledr_on')
    a.jsr(LED_OFF); a.rts()
    a.label('ledr_on'); a.jsr(LED_ON)
    a.label('ledr_x'); a.rts()
    a.label('led_step')                                         # r1l = +1 / -1 (wraps)
    a.push_w(1); a.bsr16('led_restore'); a.pop_w(1)
    a.mov_b_from_abs(LEDIX, 'r0l'); a.add_b_rr('r1l', 'r0l')
    a.cmp_b_imm(len(LED_CODES), 'r0l'); a.bcs('leds_ok')
    a.mov_b_imm(0, 'r0l'); a.cmp_b_imm(0xFF, 'r1l'); a.bne('leds_ok'); a.mov_b_imm(len(LED_CODES) - 1, 'r0l')
    a.label('leds_ok'); a.mov_b_to_abs('r0l', LEDIX)
    a.bsr16('led_light'); a.rts()
    a.label('lab_ld_d')
    a.mov_b_from_abs(LEDAUTO, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('ldd_one'); a.bsr16('leda_on'); a.bra('ldd_lit')
    a.label('ldd_one'); a.bsr16('led_light')                    # shown: the LED is lit
    a.label('ldd_lit')
    a.mov_l_imm(KROW, 1); row_put('LED ')
    a.mov_b_from_abs(LEDIX, 'r0l'); a.extu_w(0); a.adds1(0); a.bsr16('fmt_u'); row_put('/%d  ' % len(LED_CODES))
    a.bsr16('led_code'); a.push_w(0); a.bsr16('key_name'); row_put('  '); a.pop_w(0); a.bsr16('hex4w')
    a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    D.text(4, 12, KROW, 'font_tiny')
    a.mov_b_from_abs(LEDAUTO, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('ldd_m'); a.cmp_b_imm(2, 'r0l'); a.beq('ldd_all')
    D.text(4, 19, 's_ledchase', 'font_tiny'); a.bra('ldd_m'); a.label('ldd_all'); D.text(4, 19, 's_ledall', 'font_tiny')
    a.label('ldd_m'); D.text(4, 25, 's_ledhelp', 'font_tiny')
    a.rts()
    a.label('lab_ld_k')
    a.cmp_w_imm(K_RIGHT, 5); a.beq('ldk_st'); a.cmp_w_imm(K_LEFT, 5); a.bne('ldk_ns')
    a.label('ldk_st'); a.mov_b_from_abs(LEDAUTO, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('ldk_ns'); set_byte(LEDAUTO, 0)      # all on: a step goes back to one
    a.label('ldk_ns')
    a.cmp_w_imm(K_RIGHT, 5); a.bne('ldk_l'); a.mov_b_imm(1, 'r1l'); a.bsr16('led_step'); a.jmp('redraw')
    a.label('ldk_l'); a.cmp_w_imm(K_LEFT, 5); a.bne('ldk_u'); a.mov_b_imm(0xFF, 'r1l'); a.bsr16('led_step'); a.jmp('redraw')
    a.label('ldk_u'); a.cmp_w_imm(K_UP, 5); a.bne('ldk_d')                   # v2.48: UP = the running light, UP again = all on
    a.bsr16('led_restore'); a.mov_b_from_abs(LEDAUTO, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne('ldk_u1'); set_byte(LEDAUTO, 2); a.jmp('redraw')
    a.label('ldk_u1'); set_byte(LEDAUTO, 1); a.jmp('redraw')
    a.label('ldk_d'); a.cmp_w_imm(K_DOWN, 5); a.bne('ldk_x'); a.bsr16('led_restore'); set_byte(LEDAUTO, 0); a.jmp('redraw')
    a.label('ldk_x'); a.jmp('done')
    a.label('hex4w')                                            # r0 -> 4 hex digits at er1
    a.push_l(3); a.mov_w_rr(0, 3)
    for sh in (12, 8, 4, 0):
        nx = uniq('hx')
        a.mov_w_rr(3, 0)
        for _ in range(sh): a.shlr_w(0)
        a.and_b_imm(15, 'r0l'); a.add_b_imm(0x30, 'r0l'); a.cmp_b_imm(0x3A, 'r0l'); a.bcs(nx); a.add_b_imm(7, 'r0l')
        a.label(nx); a.mov_b_st('r0l', 1); a.adds1(1)
    a.pop_l(3); a.rts()
    # ---- LAB: LCD ICONS (the 7-segment line's free bits) ----
    def seg_addr(row, w): return (SEG_ROW0 if row == 0 else SEG_ROW1) + 2 * w
    a.label('seg_restore')                                      # free bits back from the snapshot
    a.mov_b_from_abs(SGLIT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('sgr_x')
    set_byte(SGLIT, 0)
    for k, (row, w, f) in enumerate(SEG_FREE):
        a.mov_w_from_abs(seg_addr(row, w), 0); a.and_w_imm(~f & 0xFFFF, 0)
        a.mov_w_from_abs(SGSNAP + 2 * k, 1); a.and_w_imm(f, 1); a.or_w_rr(1, 0); a.mov_w_to_abs(0, seg_addr(row, w))
    a.label('sgr_x'); a.rts()
    a.label('seg_show')                                         # snapshot once, then light the bit (or all of them)
    a.mov_b_from_abs(SGLIT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('sgs_lit')
    for k, (row, w, f) in enumerate(SEG_FREE):
        a.mov_w_from_abs(seg_addr(row, w), 0); a.mov_w_to_abs(0, SGSNAP + 2 * k)
    set_byte(SGLIT, 1)
    a.label('sgs_lit')
    for k, (row, w, f) in enumerate(SEG_FREE):                  # every free bit to the snapshot (or on, in ALL mode)
        all_ = uniq('sga'); nx = uniq('sgn')
        a.mov_w_from_abs(seg_addr(row, w), 0); a.and_w_imm(~f & 0xFFFF, 0)
        a.mov_b_from_abs(SGMODE, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.bne(all_)
        a.mov_w_from_abs(SGSNAP + 2 * k, 1); a.and_w_imm(f, 1); a.or_w_rr(1, 0); a.bra(nx)
        a.label(all_); a.mov_w_imm(f, 1); a.or_w_rr(1, 0)
        a.label(nx); a.mov_w_to_abs(0, seg_addr(row, w))
    a.mov_b_from_abs(SGMODE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('sgs_x')
    a.mov_b_from_abs(SGI, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 1); a.add_l_rr(0, 0); a.add_l_rr(1, 0)
    a.add_l_rr(0, 0)                                            # er0 = 6 * index
    a.mov_l_imm('sg_bits', 1); a.add_l_rr(0, 1); a.mov_l_ind(1, 2); a.adds4(1); a.mov_w_ld(1, 1)   # er2 = addr, r1 = bit
    a.mov_w_ld(2, 0); a.or_w_rr(1, 0); a.mov_w_st(0, 2)
    a.label('sgs_x'); a.rts()
    a.label('lab_sg_d')
    a.bsr16('seg_show')
    a.mov_l_imm(KROW, 1)
    a.mov_b_from_abs(SGMODE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('sgd_one')
    row_put('ALL %d FREE BITS ON' % len(SEG_FREEBITS)); a.bra16('sgd_e')
    a.label('sgd_one'); row_put('BIT ')
    a.mov_b_from_abs(SGI, 'r0l'); a.extu_w(0); a.adds1(0); a.bsr16('fmt_u'); row_put('/%d  ' % len(SEG_FREEBITS))
    a.mov_b_from_abs(SGI, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('sg_info', 2); a.add_l_rr(0, 2); a.add_l_rr(0, 2)
    a.add_l_rr(0, 2); a.mov_b_ld(2, 'r0l'); a.mov_b_to_abs('r0l', SGTMP)   # sg_info: row*16+word, bit (3 bytes)
    a.adds1(2); a.mov_b_ld(2, 'r0l'); a.mov_b_to_abs('r0l', SGTMP + 1)
    row_put('ROW '); a.mov_b_from_abs(SGTMP, 'r0l'); a.shlr_b('r0l'); a.shlr_b('r0l'); a.shlr_b('r0l'); a.shlr_b('r0l')
    a.extu_w(0); a.bsr16('fmt_u')
    row_put(' WORD '); a.mov_b_from_abs(SGTMP, 'r0l'); a.and_b_imm(15, 'r0l'); a.extu_w(0); a.bsr16('fmt_u')
    row_put(' BIT '); a.mov_b_from_abs(SGTMP + 1, 'r0l'); a.extu_w(0); a.bsr16('fmt_u')
    a.label('sgd_e'); a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    D.text(4, 12, KROW, 'font_tiny')
    D.text(4, 19, 's_sghelp1', 'font_tiny'); D.text(4, 25, 's_sghelp2', 'font_tiny')
    a.rts()
    a.label('lab_sg_k')
    a.mov_b_from_abs(SGI, 'r0l')
    a.cmp_w_imm(K_RIGHT, 5); a.bne('sgk_l')
    a.add_b_imm(1, 'r0l'); a.cmp_b_imm(len(SEG_FREEBITS), 'r0l'); a.bcs('sgk_st'); a.mov_b_imm(0, 'r0l'); a.bra('sgk_st')
    a.label('sgk_l'); a.cmp_w_imm(K_LEFT, 5); a.bne('sgk_u')
    a.add_b_imm(0xFF, 'r0l'); a.cmp_b_imm(len(SEG_FREEBITS), 'r0l'); a.bcs('sgk_st'); a.mov_b_imm(len(SEG_FREEBITS) - 1, 'r0l')
    a.label('sgk_st'); a.mov_b_to_abs('r0l', SGI); set_byte(SGMODE, 0); a.jmp('redraw')
    a.label('sgk_u'); a.cmp_w_imm(K_UP, 5); a.bne('sgk_d'); set_byte(SGMODE, 1); a.jmp('redraw')
    a.label('sgk_d'); a.cmp_w_imm(K_DOWN, 5); a.bne('sgk_x'); set_byte(SGMODE, 0); a.jmp('redraw')
    a.label('sgk_x'); a.jmp('done')
    # ---- LAB: PAD VU METER = the input meter on the pad LEDs (1-8 left, 9-16 right, level / 16 each) ----
    a.label('vu_frame')                                         # pads from LVL_L / LVL_R
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('vur_x')           # KEYS owns the pads
    a.mov_b_from_abs(VULIT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('vuf_t'); a.bsr16('pads_take'); set_byte(VULIT, 1)
    a.label('vuf_t')
    a.mov_b_from_abs(LVL_L, 'r0l'); a.and_b_imm(0x7F, 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm('vu_map', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r2l')        # pads 1-8
    a.mov_b_from_abs(LVL_R, 'r0l'); a.and_b_imm(0x7F, 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm('vu_map', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r2h')        # pads 9-16
    a.mov_w_to_abs(2, KPNEW); a.bra16('pads_apply')
    a.label('vu_release')                                       # leaving: the stock's pads back
    a.mov_b_from_abs(VULIT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('vur_x')
    set_byte(VULIT, 0); a.bra16('pads_give')
    a.label('vur_x'); a.rts()
    a.label('lab_vu_d')
    a.mov_l_imm(KROW, 1); row_put('INPUT  L ')
    a.mov_b_from_abs(LVL_L, 'r0l'); a.and_b_imm(0x7F, 'r0l'); a.extu_w(0); a.bsr16('fmt_u'); row_put('   R ')
    a.mov_b_from_abs(LVL_R, 'r0l'); a.and_b_imm(0x7F, 'r0l'); a.extu_w(0); a.bsr16('fmt_u')
    a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    D.text(4, 12, KROW, 'font_tiny')
    D.text(4, 19, 's_vuhelp1', 'font_tiny'); D.text(4, 25, 's_vuhelp2', 'font_tiny')
    a.rts()
    a.label('lab_vu_k'); a.jmp('done')
    a.label('bt_mask')                                          # BUTTONS shown <=> all key groups masked
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LAB, 'r0l'); a.bne('bt_off')
    a.mov_b_from_abs(KDMENU, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('bt_off')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('bt_off')
    a.mov_b_from_abs(LTAB, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne('bt_off')
    a.mov_b_from_abs(BTON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('bt_x')
    a.mov_w_from_abs(KEYMASK, 0); a.mov_w_to_abs(0, BTMASK); set_byte(BTON, 1)
    a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, KEYMASK); a.rts()
    a.label('bt_off')                                           # anything else: the mask as it was
    a.mov_b_from_abs(BTON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('bt_x')
    a.mov_w_from_abs(BTMASK, 0); a.mov_w_to_abs(0, KEYMASK); set_byte(BTON, 0)
    a.label('bt_x'); a.rts()
    a.label('lab_idle')                                         # ANALOG INPUTS shown: redraw every 40 ms
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LAB, 'r0l'); a.bne('lbi_off')
    a.mov_b_from_abs(KDMENU, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('lbi_off')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('lbi_off')
    a.mov_b_from_abs(LTAB, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('lbi_nl')
    a.mov_b_from_abs(LEDAUTO, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne16('lbi_x')          # LED SHOW: the chase
    a.jsr('now_ms0'); a.mov_l_from_abs(LEDT, 1); a.sub_l(1, 0); a.cmp_l_imm(90, 0); a.bcs16('lbi_x')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LEDT)
    a.mov_b_imm(1, 'r1l'); a.bsr16('led_step'); a.bra16('draw')
    a.label('lbi_off'); a.bsr16('seg_restore'); a.bsr16('vu_release'); a.bra16('led_restore')   # off: all back
    a.label('lbi_nl'); a.bsr16('led_restore')
    a.mov_b_from_abs(LTAB, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.beq16('lbi_x'); a.bsr16('seg_restore')   # off ICONS
    a.mov_b_from_abs(LTAB, 'r0l'); a.cmp_b_imm(4, 'r0l'); a.beq16('lbi_vu'); a.bsr16('vu_release')  # off PAD VU
    a.mov_b_from_abs(LTAB, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('lbi_x')
    a.jsr('now_ms0'); a.mov_l_from_abs(LABT, 1); a.sub_l(1, 0); a.cmp_l_imm(40, 0); a.bcs16('lbi_x')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LABT)
    a.bra16('draw')
    a.label('lbi_x'); a.rts()
    a.label('lbi_vu')                                           # PAD VU: pads every 30 ms, the numbers every 150 ms
    a.jsr('now_ms0'); a.mov_l_from_abs(VUT, 1); a.sub_l(1, 0); a.cmp_l_imm(30, 0); a.bcs('lbi_vx')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, VUT)
    a.bsr16('vu_frame')
    a.jsr('now_ms0'); a.mov_l_from_abs(LABT, 1); a.sub_l(1, 0); a.cmp_l_imm(150, 0); a.bcs('lbi_vx')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LABT); a.bra16('draw')
    a.label('lbi_vx'); a.rts()
    a.label('row_str')                                          # copy the string at er2 to er1 (er1 ends at its end)
    a.mov_b_ldinc(2, 'r0l'); a.beq('rs_e'); a.mov_b_st('r0l', 1); a.adds1(1); a.bra('row_str')
    a.label('rs_e'); a.rts()
    for g_, i_ in MX_ROUTINES:                                  # ROUTING: the table byte -> Roland's mixer API
        a.label('mx_%d_%d' % (g_, i_))
        a.mov_b_from_abs(mx(g_, i_), 'r1l'); a.mov_b_imm(0, 'r1h'); a.mov_w_imm(i_, 8); a.mov_w_imm(g_, 0)
        a.jsr(MIXER_PARAM); a.rts()
    # ---- MFX ----
    fxfile.code(a, globals(), set_byte, wait_ms, FXF)
    a.label('mfx_onoff')
    a.mov_b_from_abs(MON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('mfx_off')
    a.cmp_b_imm(3, 'r0l'); a.bcs('mfo_nf'); a.bsr16('ff_pick'); a.bne16('mfo_x'); a.mov_b_from_abs(MON, 'r0l')      # v2.49 an effect file (none: MON is back where it was)
    a.label('mfo_nf')
    a.mov_b_from_abs(MPREV, 'r1l'); a.mov_b_to_abs('r0l', MPREV); a.cmp_b_imm(0, 'r1l'); a.bne('mfo_sv')   # v2.0:
    a.mov_b_from_abs(MIXER_LOC_IDX, 'r0l'); a.mov_b_to_abs('r0l', MSAVEIDX)      # remember the stock FX LOCATION
    a.mov_b_from_abs(MIXER_LOC_FLAGS, 'r0l'); a.mov_b_to_abs('r0l', MSAVEFLG)   #  (only when coming from OFF)
    a.label('mfo_sv')
    a.bset_abs(1, KGATE)                                                         # Roland's DSP1 writes stop here
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('mfo_x')     # (KEYS owns DSP1: the guard loads later)
    a.bsr16('mx2_engine'); a.bsr16('mfx_route')
    a.label('mfo_x'); a.rts()
    a.label('mx2_engine')                                       # v2.0: ENGINE 1 = MFX, 2 = VOICE program
    a.mov_b_from_abs(MON, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq16('mx2_load'); a.bcs16('mfx_load'); a.bra16('ff_load')
    a.label('mfx_off')
    set_byte(MPREV, 0)
    a.bclr_abs(1, KGATE)
    for k in (1, 2, 4, 5, 7, 8): a.mov_w_imm(0, 1); a.mov_w_imm(k, 8); a.mov_w_imm(7, 0); a.jsr(MIXER_PARAM)   # slots 2/3 out
    a.mov_b_from_abs(MSAVEIDX, 'r0l'); a.mov_b_to_abs('r0l', MIXER_LOC_IDX)      # the stock FX LOCATION back
    a.bclr_abs(7, MIXER_LOC_FLAGS); a.btst_abs(7, MSAVEFLG); a.beq('mff_nb'); a.bset_abs(7, MIXER_LOC_FLAGS)     # only bit 7 is ours: FILTER / ISOLATOR (bit 6) may have been switched meanwhile
    a.label('mff_nb'); a.jsr(FX_LOC_APPLY)
    a.mov_b_from_abs(FLOADED, 'r0l'); a.beq('mff_nf'); set_byte(FLOADED, 0); set_byte(VLOADED, 0); a.bra('mff_pt')      # v2.49: a file was
    a.label('mff_nf')
    a.mov_b_from_abs(VLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mff_nv')    # v2.0: VOICE was in
    set_byte(VLOADED, 0); a.bra('mff_pt')
    a.label('mff_nv')
    a.mov_b_from_abs(MLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mff_x')
    a.bsr16('mfx_eram_clear')                                                    # our delay-RAM groups off first
    set_byte(MLOADED, 0)
    a.label('mff_pt')
    fx_stock(a, 'mff_x')                                                         # Roland's effect or filter back
    a.label('mff_x'); a.rts()
    a.label('mfx_load')                                         # mute, our program in, levels, unmute
    for w in FX_MUTE_WORDS: a.mov_w_imm(0xF800, 8); a.mov_w_imm(0x1000 | (w << 2), 0); a.jsr('own_coef')
    wait_ms(15)
    a.mov_l_imm(MFX_BASE, 0); a.push_l(0)
    a.mov_w_imm(0x300 - 0x3C, 1); a.mov_w_imm(0x3C, 8); a.mov_w_imm(1, 0); a.jsr('own_load'); a.adds4(7)
    a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, FX_CUR)                            # (the stock reloads its algorithm later)
    set_byte(MLOADED, 1); set_byte(KLOADED, 0); set_byte(VLOADED, 0); set_byte(FLOADED, 0)            # KEYS' / VOICE's program is gone
    a.bsr16('mfx_eram_init')                                                     # every old group off, ours on
    a.mov_l_imm(MSHAD, 1); a.mov_w_imm(3 * MF_NENT, 2); a.mov_b_imm(0xFF, 'r0l')   # shadows invalid: write all
    a.label('mfl_sh'); a.mov_b_st('r0l', 1); a.adds1(1); a.mov_b_st('r0l', 1); a.adds1(1); a.dec_w1(2); a.bne('mfl_sh')
    a.bsr16('mfx_levels')
    for w in FX_MUTE_WORDS: a.mov_w_imm(0x0100, 8); a.mov_w_imm(0x1000 | (w << 2), 0); a.jsr('own_coef')
    a.rts()
    a.label('mfx_route')                                        # the three slots to their insert points
    a.mov_b_from_abs(MON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('mfr_x')
    a.mov_b_from_abs(MSLOT, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('mf_c2i', 1); a.add_l_rr(0, 1)
    a.mov_b_ld(1, 'r0l'); a.mov_b_to_abs('r0l', MIXER_LOC_IDX)                    # slot 1: the stock way
    a.bset_abs(7, MIXER_LOC_FLAGS); a.jsr(FX_LOC_APPLY)
    a.mov_b_from_abs(MON, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.bcs('mfr_nf'); set_byte(MRC, 0); set_byte(MRC + 1, 0); a.bra16('mfr_nw')      # v2.49: a file is one effect: slots 2 / 3 out
    a.label('mfr_nf')
    # v2.01 mfxdsp.chain(): slots at the same place run in series inside our program
    for i in range(3): set_byte(MCHN + i, 0)
    for k in (1, 2): a.mov_b_from_abs(MSLOT + k, 'r0l'); a.mov_b_to_abs('r0l', MRC + k - 1)
    a.mov_b_from_abs(MSLOT, 'r1h')
    a.mov_b_from_abs(MSLOT + 1, 'r0l'); a.beq('mfr_c2'); a.cmp_b_rr('r0l', 'r1h'); a.bne('mfr_c2')
    set_byte(MCHN, 1); set_byte(MCHN + 2, 1); set_byte(MRC, 0)
    a.label('mfr_c2')
    a.mov_b_from_abs(MSLOT + 2, 'r1l'); a.beq16('mfr_cx')
    a.mov_b_from_abs(MSLOT, 'r1h'); a.cmp_b_rr('r1l', 'r1h'); a.bne('mfr_c3')
    set_byte(MCHN + 1, 1); set_byte(MCHN + 2, 2); set_byte(MRC + 1, 0)
    a.label('mfr_c3')
    a.mov_b_from_abs(MSLOT + 1, 'r1h'); a.cmp_b_rr('r1l', 'r1h'); a.bne('mfr_cx')
    set_byte(MCHN + 1, 2)
    a.label('mfr_cx')
    a.mov_b_from_abs(MLOADED, 'r0l'); a.beq16('mfr_nw')                          # (VOICE: its slots 2 / 3 pass through)
    for var_, val_, nm_ in mfxdsp.CHAIN_WORDS:
        on_ = uniq('mfr')
        a.mov_w_imm(mfxdsp.coef_value(MFX_PROG, MFX_PARAMS, nm_, 64), 8)
        a.mov_b_from_abs(MCHN + var_, 'r0l'); a.cmp_b_imm(val_, 'r0l'); a.beq(on_)
        a.mov_w_imm(mfxdsp.coef_value(MFX_PROG, MFX_PARAMS, nm_, 0), 8)
        a.label(on_); a.mov_w_imm(0x1000 | (MFX_PARAMS[nm_][1] << 2), 0); a.jsr('own_coef')
    a.label('mfr_nw')
    for k in (1, 2):
        a.mov_b_from_abs(MRC + k - 1, 'r1l'); a.mov_b_imm(0, 'r1h'); a.mov_w_imm(k, 8); a.mov_w_imm(7, 0); a.jsr(MIXER_PARAM)
        for i in (3 + k, 6 + k):                                # send / return level: Roland's table (0x160B04) has 100 for
            z_ = uniq('mfr')                                    #  slot 1 but 0 for slots 2 / 3, which kept them silent
            a.mov_w_imm(0, 1); a.mov_b_from_abs(MRC + k - 1, 'r0l'); a.beq(z_); a.mov_w_imm(100, 1)
            a.label(z_); a.mov_w_imm(i, 8); a.mov_w_imm(7, 0); a.jsr(MIXER_PARAM)
    a.label('mfr_x'); a.rts()
    a.label('mfx_levels')                                       # every slot -> its program words
    a.mov_b_from_abs(FLOADED, 'r0l'); a.bne16('ff_level')        # v2.49
    a.bsr16('mfx_msync')                                        # (v1.99: a knob may have changed a MOD MODE)
    for k in range(3): set_byte(MAPS, k); a.bsr16('mfx_apply')
    a.rts()
    for k in range(3):                                          # row hooks: which slot
        a.label('mfx_type%d' % k); set_byte(MAPS, k); a.bra16('mfx_type')
        a.label('mfx_par%d' % k); set_byte(MAPS, k); a.bra16('mfx_par')

    def mf_ptr(table, idx_var, stride):                         # er3 = table + byte[idx_var] * stride
        a.mov_b_from_abs(idx_var, 'r0l'); a.extu_w(0)
        if stride in (2, 4): a.shll_w(0)
        if stride == 4: a.shll_w(0)
        if stride == 3: a.mov_w_rr(0, 1); a.shll_w(1); a.add_w_rr(1, 0)
        if stride == 5: a.mov_w_rr(0, 1); a.shll_w(1); a.shll_w(1); a.add_w_rr(1, 0)
        a.extu_l(0); a.mov_l_imm(table, 3); a.add_l_rr(0, 3)
    VI = mfxdsp.VI
    def mf_put(reg, name): a.mov_b_st_disp(reg, VI[name], 6)    # MVAL[name] = reg (er6 = MVAL)
    def mf_slotp(base, out):                                    # er1 = base + MAPS (byte table per slot)
        a.mov_b_from_abs(MAPS, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(base, 1); a.add_l_rr(0, 1)
    def mf_slot3(base):                                         # er1 = base + 3 MAPS (3 bytes per slot)
        a.mov_b_from_abs(MAPS, 'r0l'); a.mov_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r1l', 'r0l')
        a.extu_w(0); a.extu_l(0); a.mov_l_imm(base, 1); a.add_l_rr(0, 1)
    a.label('mfx_type')                                         # TYPE changed: its default params, delay RAM split
    a.mov_b_from_abs(MAPS, 'r0l'); a.beq16('mft_at')            # v2.01: an effect picked on a slot that sits nowhere
    mf_slotp(MTYPE, 1); a.mov_b_ld(1, 'r0l'); a.beq('mft_at')   #  (AT = OFF, the power-on state) goes after slot 1
    mf_slotp(MSLOT, 1); a.mov_b_ld(1, 'r0l'); a.bne('mft_at')
    a.mov_b_from_abs(MSLOT, 'r0l'); a.bne('mft_a1'); a.mov_b_imm(12, 'r0l')      # (slot 1 OFF too: MASTER)
    a.label('mft_a1'); a.mov_b_st('r0l', 1); a.bsr16('mfx_route')
    a.label('mft_at')
    a.push_l(2); a.push_l(3)
    mf_slotp(MTYPE, 1); a.mov_b_ld(1, 'r2l')                                       # r2l = type
    a.mov_b_from_abs(MAPS, 'r0l'); a.mov_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r1l', 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm(MP, 1); a.add_l_rr(0, 1)                 # er1 = MP + 3 s
    a.mov_b_rr('r2l', 'r0l'); a.mov_b_rr('r0l', 'r2h'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r2h', 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm('mf_pdef', 3); a.add_l_rr(0, 3)          # er3 = defaults of the type
    for j in range(3): a.mov_b_ld_disp(j, 3, 'r0l'); a.mov_b_st_disp('r0l', j, 1)
    mf_slot3(MPX)                                                                   # v1.99: P4-P6 defaults
    for n_ in range(3): a.mov_b_imm(mfxdsp.PX_DEFAULT[n_], 'r0l'); a.mov_b_st_disp('r0l', n_, 1)
    a.pop_l(3); a.pop_l(2)
    a.bsr16('mfx_mask')
    a.mov_b_from_abs(MREGM, 'r1l'); a.cmp_b_rr('r0l', 'r1l'); a.beq16('mfx_apply')
    a.mov_b_to_abs('r0l', MREGM)                                                    # the split changed:
    a.mov_b_from_abs(MLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mft_x')
    a.bsr16('mfx_eram_ew'); a.bra16('mfx_levels')                                  # new line bases, every slot again
    a.label('mft_x'); a.rts()
    a.label('mfx_mask')                                         # r0l = mfxdsp.regmask(MTYPE)
    a.mov_b_imm(0, 'r0l')
    for k in range(3):
        nx_ = uniq('mfm'); a.mov_b_from_abs(MTYPE + k, 'r1l'); a.cmp_b_imm(mfxdsp.T_DELAY, 'r1l'); a.bne(nx_)
        a.or_b_imm(1 << k, 'r0l'); a.label(nx_)
        nx_ = uniq('mfm'); a.cmp_b_imm(mfxdsp.T_MOD, 'r1l'); a.bne(nx_)            # MOD CHORUS / FLANGER
        a.mov_b_from_abs(MP + 3 * k, 'r1l')
        for t_ in mfxdsp.MODDLY:
            n2_ = uniq('mfm'); a.cmp_b_imm(t_ - 2, 'r1l'); a.bne(n2_); a.or_b_imm(8 << k, 'r0l'); a.label(n2_)
        a.label(nx_)
    a.rts()
    a.label('mfx_msync')                                        # r0l = 1 when the delay-RAM split changed
    a.bsr16('mfx_mask'); a.mov_b_from_abs(MREGM, 'r1l'); a.cmp_b_rr('r0l', 'r1l'); a.beq('mfa_sn')
    a.mov_b_to_abs('r0l', MREGM)
    a.mov_b_from_abs(MLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mfa_sy')
    a.bsr16('mfx_eram_ew')                                      # new WRITE bases
    a.label('mfa_sy'); a.mov_b_imm(1, 'r0l'); a.rts()
    a.label('mfa_sn'); a.mov_b_imm(0, 'r0l'); a.rts()
    a.label('mfx_par')                                          # a param changed: clamp to its TYPE's range, apply
    a.push_l(2); a.push_l(3)
    mf_slotp(MTYPE, 1); a.mov_b_ld(1, 'r2l')
    a.mov_b_rr('r2l', 'r0l'); a.mov_b_rr('r0l', 'r2h'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r2h', 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm('mf_pmax', 3); a.add_l_rr(0, 3)          # er3 = maxima of the type
    a.mov_b_from_abs(MAPS, 'r0l'); a.mov_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r1l', 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm(MP, 1); a.add_l_rr(0, 1)
    for j in range(3):
        ok_ = uniq('mpc')
        a.mov_b_ld_disp(j, 3, 'r2l'); a.mov_b_ld_disp(j, 1, 'r0l'); a.cmp_b_rr('r2l', 'r0l'); a.bls(ok_)
        a.mov_b_st_disp('r2l', j, 1)
        a.label(ok_)
    mf_slotp(MTYPE, 1); a.mov_b_ld(1, 'r0l'); a.cmp_b_imm(mfxdsp.T_MOD, 'r0l'); a.bne16('mfa_pmx')   # MOD: MODE changed?
    mf_slotp(MLM, 1); a.mov_b_ld(1, 'r2h')
    a.mov_b_from_abs(MAPS, 'r0l'); a.mov_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r1l', 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm(MP, 3); a.add_l_rr(0, 3); a.mov_b_ld(3, 'r2l')   # er3 = MP + 3 s, r2l = MODE
    a.cmp_b_rr('r2h', 'r2l'); a.beq16('mfa_pmx')
    a.mov_b_rr('r2l', 'r0l'); a.mov_b_imm(5, 'r1l'); a.mulxu_b('r1l', 0)            # 5 bytes per mode
    a.extu_l(0); a.mov_l_imm('mf_mdef', 1); a.add_l_rr(0, 1); a.mov_l_rr(1, 2)      # er2 = (RATE, DEPTH, P4-P6)
    a.mov_b_ld(2, 'r0l'); a.mov_b_st_disp('r0l', 1, 3)
    a.mov_b_ld_disp(1, 2, 'r0l'); a.mov_b_st_disp('r0l', 2, 3)
    mf_slot3(MPX)
    for n_ in range(3): a.mov_b_ld_disp(2 + n_, 2, 'r0l'); a.mov_b_st_disp('r0l', n_, 1)
    a.label('mfa_pmx')
    a.pop_l(3); a.pop_l(2)
    a.bsr16('mfx_msync'); a.cmp_b_imm(0, 'r0l'); a.bne16('mfx_levels')            # split changed: every slot
    a.label('mfx_apply')                                        # slot MAPS -> values -> the words that changed
    a.mov_b_from_abs(MLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('mfa_go'); a.rts()
    a.label('mfa_go')
    a.push_l(3); a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_l_imm(MVAL, 6)
    a.mov_l_imm('mf_vdef', 3)                                   # defaults: every block transparent
    for i in range(len(mfxdsp.VIDS)): a.mov_b_ld_disp(i, 3, 'r0l'); a.mov_b_st_disp('r0l', i, 6)
    a.mov_w_imm(2, 0); a.mov_w_to_abs(0, MDLY); set_byte(MDRY, 64); set_byte(MWET, 0)
    mf_slotp(MTYPE, 1); a.mov_b_ld(1, 'r0l'); a.mov_b_to_abs('r0l', MEFT)          # effective TYPE / level
    mf_slotp(MLVL, 1); a.mov_b_ld(1, 'r0l'); a.mov_b_to_abs('r0l', MEFL)
    a.mov_b_from_abs(MAPS, 'r1l'); a.mov_b_from_abs(MBYP, 'r0l')
    a.label('mfa_by'); a.cmp_b_imm(0, 'r1l'); a.beq('mfa_bt'); a.shlr_b('r0l'); a.dec_b('r1l'); a.bra('mfa_by')
    a.label('mfa_bt'); a.and_b_imm(1, 'r0l'); a.beq('mfa_nb')
    set_byte(MEFT, 0); set_byte(MEFL, 64)                                          # bypassed: transparent, x1
    a.label('mfa_nb')
    a.mov_b_from_abs(MAPS, 'r0l'); a.mov_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r1l', 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm(MP, 1); a.add_l_rr(0, 1)
    for j in range(3): a.mov_b_ld_disp(j, 1, 'r0l'); a.mov_b_to_abs('r0l', MPP + j)   # p1-p3
    mf_slot3(MPX)                                                                  # v1.99: P4-P6
    for n_ in range(3): a.mov_b_ld_disp(n_, 1, 'r0l'); a.mov_b_to_abs('r0l', MPPX + n_)
    mf_slotp(MLM, 1); a.mov_b_from_abs(MPP, 'r0l'); a.mov_b_st('r0l', 1)           # the MODE seen
    a.mov_b_imm(0, 'r2l')
    mf_slotp(MTYPE, 1); a.mov_b_ld(1, 'r0l'); a.cmp_b_imm(mfxdsp.T_MOD, 'r0l'); a.bne('mfa_l4')
    a.mov_b_from_abs(MPP, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.bcs('mfa_l4'); a.add_b_imm(-2 & 0xFF, 'r0l'); a.mov_b_rr('r0l', 'r2l')
    a.label('mfa_l4'); mf_slotp(ML4, 1); a.mov_b_st('r2l', 1)                      # rows P4-P6: their label set
    a.mov_b_from_abs(MEFT, 'r0l'); a.cmp_b_imm(mfxdsp.T_MOD, 'r0l'); a.bne('mfa_ne')   # MOD 3-5 = mfxdsp.eff_type:
    a.mov_b_from_abs(MPP, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.bcs('mfa_ne')           #  (RATE, DEPTH, P4) as p1-p3
    a.add_b_imm(mfxdsp.T_CHORUS - 3, 'r0l'); a.mov_b_to_abs('r0l', MEFT)
    for j in range(2): a.mov_b_from_abs(MPP + j + 1, 'r0l'); a.mov_b_to_abs('r0l', MPP + j)
    a.mov_b_from_abs(MPPX, 'r0l'); a.mov_b_to_abs('r0l', MPP + 2)                  # P5 / P6 stay in MPPX + 1 / 2
    a.label('mfa_ne')
    a.mov_b_from_abs(MREGM, 'r0l'); a.mov_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r1l', 'r0l')
    a.mov_b_from_abs(MAPS, 'r1l'); a.add_b_rr('r1l', 'r0l'); a.extu_w(0); a.shll_w(0); a.shll_w(0)
    a.extu_l(0); a.mov_l_imm('mf_regt', 3); a.add_l_rr(0, 3)                       # region (base, end) words
    a.mov_w_ld(3, 0); a.mov_w_to_abs(0, MRB); a.mov_w_disp(2, 3, 0); a.mov_w_to_abs(0, MRE)
    a.mov_b_from_abs(MEFT, 'r0l')
    a.cmp_b_imm(mfxdsp.T_FILTER, 'r0l'); a.beq16('mfa_flt')
    a.cmp_b_imm(mfxdsp.T_DRIVE, 'r0l'); a.beq16('mfa_drv')
    a.cmp_b_imm(mfxdsp.T_DELAY, 'r0l'); a.beq16('mfa_dly')
    a.cmp_b_imm(mfxdsp.T_MOD, 'r0l'); a.beq16('mfa_mod')
    a.cmp_b_imm(mfxdsp.T_CHORUS, 'r0l'); a.beq16('mfa_cho')
    a.cmp_b_imm(mfxdsp.T_FLANGER, 'r0l'); a.beq16('mfa_fla')
    a.cmp_b_imm(mfxdsp.T_PHASER, 'r0l'); a.beq16('mfa_pha')
    a.bra16('mfa_com')
    a.label('mfa_flt')
    mf_ptr('mf_cut', MPP + 1, 2); a.mov_b_ld(3, 'r0l'); mf_put('r0l', 'FH'); a.mov_b_ld_disp(1, 3, 'r0l'); mf_put('r0l', 'FL')
    mf_ptr('mf_q', MPP + 2, 2); a.mov_b_ld(3, 'r0l'); mf_put('r0l', 'QH'); a.mov_b_ld_disp(1, 3, 'r0l'); mf_put('r0l', 'QL')
    a.mov_b_imm(0, 'r0l'); mf_put('r0l', 'FDRY'); mf_put('r0l', 'FDRYR')
    a.mov_b_imm(64, 'r0l'); a.mov_b_from_abs(MPP, 'r1l')
    a.cmp_b_imm(0, 'r1l'); a.bne('mfa_f1'); mf_put('r0l', 'WL'); a.bra16('mfa_com')
    a.label('mfa_f1'); a.cmp_b_imm(1, 'r1l'); a.bne('mfa_f2')
    mf_ptr('mf_wb', MPP + 2, 1); a.mov_b_ld(3, 'r0l'); mf_put('r0l', 'WB'); mf_put('r0l', 'WBR'); a.bra16('mfa_com')
    a.label('mfa_f2'); mf_put('r0l', 'WH'); a.bra16('mfa_com')
    a.label('mfa_drv')
    mf_ptr('mf_gain', MPP, 5)
    for j, nm_ in enumerate(('G1C', 'G1S', 'G2C', 'G2S', 'DWET')): a.mov_b_ld_disp(j, 3, 'r0l'); mf_put('r0l', nm_)
    mf_ptr('mf_tone', MPP + 1, 1); a.mov_b_ld(3, 'r0l'); mf_put('r0l', 'T'); a.not_b('r0l'); a.inc_b('r0l'); mf_put('r0l', 'TN')
    a.mov_b_imm(0, 'r0l'); mf_put('r0l', 'DDRY'); mf_put('r0l', 'DDRYR')
    mf_ptr('mf_crush', MPP + 2, 3)
    for j, nm_ in enumerate(('KINC', 'KC', 'KS')): a.mov_b_ld_disp(j, 3, 'r0l'); mf_put('r0l', nm_)
    a.bra16('mfa_com')
    a.label('mfa_mod')
    a.mov_b_from_abs(MPP, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq('mfa_mr')
    mf_ptr('mf_lfo', MPP + 1, 3); a.bra('mfa_mo')
    a.label('mfa_mr'); mf_ptr('mf_ring', MPP + 1, 3)
    a.label('mfa_mo')
    for j, nm_ in enumerate(('MRA', 'MRB', 'MRC')): a.mov_b_ld_disp(j, 3, 'r0l'); mf_put('r0l', nm_)
    mf_ptr('mf_dq', MPP + 2, 1); a.mov_b_ld(3, 'r1l')                             # r1l = dq
    a.mov_b_from_abs(MPP, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('mfa_mt')
    a.add_b_rr('r1l', 'r1l')                                                       # RING: 64 - 2dq, +2dq
    a.mov_b_imm(64, 'r0l'); a.sub_b_rr('r1l', 'r0l'); mf_put('r0l', 'ML0'); mf_put('r0l', 'MR0')
    mf_put('r1l', 'ML1'); mf_put('r1l', 'MR1'); a.bra16('mfa_com')
    a.label('mfa_mt')                                                              # TREMOLO / AUTO-PAN: 64 - dq, -dq
    a.mov_b_imm(64, 'r0l'); a.sub_b_rr('r1l', 'r0l'); mf_put('r0l', 'ML0'); mf_put('r0l', 'MR0')
    a.mov_b_rr('r1l', 'r0l'); a.not_b('r0l'); a.inc_b('r0l'); mf_put('r0l', 'ML1'); mf_put('r0l', 'MR1')
    a.mov_b_from_abs(MPP, 'r0h'); a.cmp_b_imm(1, 'r0h'); a.bne16('mfa_com'); mf_put('r1l', 'MR1')   # PAN: R +dq
    a.bra16('mfa_com')
    M_ = mfxdsp                                                 # v1.98: CHORUS / FLANGER / PHASER (tables: mfxdsp)
    def mf_lfo_p1():
        mf_ptr('mf_lfo', MPP, 3)
        for j, nm_ in enumerate(('MRA', 'MRB', 'MRC')): a.mov_b_ld_disp(j, 3, 'r0l'); mf_put('r0l', nm_)
    def mf_depth():                                             # p2 -> CDH CDL CRH CRL
        mf_ptr('mf_dep', MPP + 1, 4)
        for j, nm_ in enumerate(('CDH', 'CDL', 'CRH', 'CRL')): a.mov_b_ld_disp(j, 3, 'r0l'); mf_put('r0l', nm_)
    a.label('mfa_cho')
    mf_lfo_p1(); mf_depth()
    a.mov_w_imm(M_.CH_CENTER, 0); a.mov_w_to_abs(0, MDLY)
    mf_ptr('mf_mix', MPP + 2, 2); a.mov_b_ld(3, 'r0l'); a.mov_b_to_abs('r0l', MDRY)
    a.mov_b_ld_disp(1, 3, 'r0l'); a.mov_b_to_abs('r0l', MWET)
    mf_ptr('mf_fb', MPPX + 1, 1); a.mov_b_ld(3, 'r0l'); mf_put('r0l', 'EFB'); a.bra16('mfa_com')   # P5 FEEDBACK
    a.label('mfa_fla')
    mf_lfo_p1(); mf_depth()
    mf_ptr('mf_fld', MPP + 1, 2); a.mov_w_ld(3, 4)                                 # r4 = 6 + depth samples
    mf_ptr('mf_fman', MPPX + 1, 2); a.mov_w_ld(3, 0); a.add_w_rr(4, 0); a.mov_w_to_abs(0, MDLY)   # + P5 MANUAL
    mf_ptr('mf_fb', MPP + 2, 1); a.mov_b_ld(3, 'r0l'); mf_put('r0l', 'EFB')
    mf_ptr('mf_fmix', MPPX + 2, 2); a.mov_b_ld(3, 'r0l'); a.mov_b_to_abs('r0l', MDRY)   # P6 MIX
    a.mov_b_ld_disp(1, 3, 'r0l'); a.mov_b_to_abs('r0l', MWET); a.bra16('mfa_com')
    a.label('mfa_pha')
    mf_lfo_p1()
    mf_ptr('mf_phm', MPPX + 1, 2); a.mov_w_ld(3, 5)                                # r5 = f (P5 MANUAL, x 2^14)
    a.mov_w_rr(5, 0); a.shll_w(0); mf_put('r0h', 'FH')
    a.mov_w_rr(5, 0); a.and_b_imm(0x7F, 'r0l'); mf_put('r0l', 'FL')
    mf_ptr('mf_phg', MPP + 1, 2); a.mov_w_ld(3, 1)                                 # span = f * G(DEPTH) / 16
    a.mov_w_rr(5, 0); a.mulxu_w(1, 0); a.shlr_l2(0); a.shlr_l2(0)
    a.extu_l(5); a.mov_l_imm(M_.PH_FCAP, 1); a.sub_l(5, 1)                         # <= cap - f
    a.cmp_l_rr(1, 0); a.bls('mfa_pc'); a.mov_l_rr(1, 0)
    a.label('mfa_pc')
    a.mov_w_rr(0, 1); a.shll_w(1); mf_put('r1h', 'FSH'); a.and_b_imm(0x7F, 'r0l'); mf_put('r0l', 'FSL')
    mf_ptr('mf_phq', MPP + 2, 3)
    for j, nm_ in enumerate(('QH', 'QL', 'WB')): a.mov_b_ld_disp(j, 3, 'r0l'); mf_put('r0l', nm_)
    a.not_b('r0l'); a.inc_b('r0l'); a.mov_b_rr('r0l', 'r4l')                       # r4l = -wb (64 q)
    mf_ptr('mf_phw', MPPX + 2, 1); a.mov_b_ld(3, 'r4h')                            # r4h = w (P6 MIX)
    a.mov_b_rr('r4h', 'r0l'); mf_put('r0l', 'FDRYR')
    a.mov_b_imm(64, 'r0l'); a.sub_b_rr('r4h', 'r0l'); mf_put('r0l', 'XDRY')
    a.mov_b_rr('r4h', 'r0l'); a.mulxu_b('r4l', 0)                                  # r0 = 64 q w
    for _ in range(6): a.shlr_w(0)
    a.not_b('r0l'); a.inc_b('r0l'); mf_put('r0l', 'WBR')
    for nm_, v_ in (('XIL', 32), ('XIR', 32), ('SR', 0), ('SF', 64), ('FDRY', 64), ('WBS', M_.SH5), ('WBSR', M_.SH5),
                    ('DDRY', 0), ('DDX', 64), ('DDRYR', 64)):
        a.mov_b_imm(v_ & 0xFF, 'r0l'); mf_put('r0l', nm_)
    a.bra16('mfa_com')
    a.label('mfa_dly')
    mf_ptr('mf_dtime', MPP, 2); a.mov_w_ld(3, 0)                                   # r0 = samples
    a.mov_w_from_abs(MRE, 1); a.mov_w_from_abs(MRB, 2); a.sub_w_rr(2, 1); a.add_w_imm(-2 & 0xFFFF, 1)   # r1 = room
    a.cmp_w_rr(1, 0); a.bls('mfa_d1'); a.mov_w_rr(1, 0)
    a.label('mfa_d1'); a.cmp_w_imm(2, 0); a.bcc('mfa_d2'); a.mov_w_imm(2, 0)
    a.label('mfa_d2'); a.mov_w_to_abs(0, MDLY)
    mf_ptr('mf_fb', MPP + 1, 1); a.mov_b_ld(3, 'r0l'); mf_put('r0l', 'EFB')
    mf_ptr('mf_mix', MPP + 2, 2); a.mov_b_ld(3, 'r0l'); a.mov_b_to_abs('r0l', MDRY)
    a.mov_b_ld_disp(1, 3, 'r0l'); a.mov_b_to_abs('r0l', MWET)
    a.label('mfa_com')                                                             # delay target, level -> dry / wet
    a.mov_w_from_abs(MRB, 0); a.mov_w_from_abs(MDLY, 1); a.add_w_rr(1, 0); a.shlr_w(0)   # r0 = half
    a.mov_b_rr('r0l', 'r2l'); a.and_b_imm(7, 'r2l'); a.shll_b('r2l'); a.shll_b('r2l'); a.shll_b('r2l')
    a.not_b('r2l'); a.inc_b('r2l'); mf_put('r2l', 'ETD')                          # v1.98: -8 (half & 7)
    a.mov_w_rr(0, 1); a.mov_b_rr('r1h', 'r1l'); a.shlr_b('r1l')                    # half >> 9
    a.not_b('r1l'); a.inc_b('r1l'); mf_put('r1l', 'ETB')
    a.and_w_imm(0x1FF, 0); a.shlr_w(0); a.shlr_w(0); a.shlr_w(0)                    # (half & 0x1FF) >> 3
    a.not_b('r0l'); a.inc_b('r0l'); mf_put('r0l', 'ETC')
    for src, nm_ in ((MDRY, 'OD'), (MWET, 'OW')):
        ok_ = uniq('mfo')
        a.mov_b_from_abs(src, 'r0l'); a.mov_b_from_abs(MEFL, 'r1l'); a.mulxu_b('r1l', 0)
        for _ in range(6): a.shlr_w(0)
        a.cmp_w_imm(127, 0); a.bls(ok_); a.mov_w_imm(127, 0)
        a.label(ok_); mf_put('r0l', nm_)
    # ---- write the words that changed: er4 = addresses, er5 = shadow, er3 = entries ----
    a.mov_b_from_abs(MAPS, 'r0l'); a.mov_b_imm(2 * MF_NENT, 'r1l'); a.mulxu_b('r1l', 0); a.extu_l(0)
    a.mov_l_imm('mf_atab', 4); a.add_l_rr(0, 4)
    a.mov_l_imm(MSHAD, 5); a.add_l_rr(0, 5)
    a.mov_l_imm('mf_ent', 3); a.mov_b_imm(MF_NENT, 'r2l')
    a.label('mfw_lp')
    a.mov_b_ld(3, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(MVAL, 1); a.add_l_rr(0, 1)
    a.mov_b_ld(1, 'r0h')                                                           # r0h = coef
    a.mov_b_ld_disp(1, 3, 'r0l'); a.cmp_b_imm(0xFF, 'r0l'); a.bne('mfw_vs')
    a.mov_b_ld_disp(2, 3, 'r0l'); a.bra('mfw_sh')                                  # the word's own shift
    a.label('mfw_vs'); a.mov_b_rr('r0h', 'r2h'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(MVAL, 1); a.add_l_rr(0, 1)
    a.mov_b_ld(1, 'r0l'); a.mov_b_rr('r2h', 'r0h')                                 # r0l = shift from a value
    a.label('mfw_sh')
    a.mov_w_ld(5, 1); a.cmp_w_rr(0, 1); a.beq('mfw_nx')                            # unchanged: skip
    a.mov_w_st(0, 5)
    a.push_l(2); a.push_l(3); a.push_l(4); a.push_l(5)
    a.mov_w_rr(0, 8); a.mov_w_ld(4, 0); a.jsr('own_coef')                          # e0 = coef << 8 | shift
    a.pop_l(5); a.pop_l(4); a.pop_l(3); a.pop_l(2)
    a.label('mfw_nx')
    a.adds1(3); a.adds1(3); a.adds1(3); a.adds1(4); a.adds1(4); a.adds1(5); a.adds1(5)
    a.dec_b('r2l'); a.bne16('mfw_lp')
    a.pop_l(6); a.pop_l(5); a.pop_l(4); a.pop_l(3)
    a.label('mfl_x'); a.rts()
    a.label('mfx_pscale')                                       # r0l = 0..127, r1l = target 4..12 -> MP[target - 4]
    a.push_l(1); a.push_l(2); a.push_l(3)                       # scaled to that param's range (by the slot's TYPE)
    a.mov_b_rr('r0l', 'r1h'); a.add_b_imm(-4 & 0xFF, 'r1l')     # r1h = value, r1l = idx = 3 k + j
    a.mov_b_imm(3, 'r0h'); a.mov_b_rr('r1l', 'r2l'); a.mov_b_imm(0, 'r2h'); a.divxu_b('r0h', 2)   # r2l = k, r2h = j
    a.mov_b_rr('r2l', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(MTYPE, 3); a.add_l_rr(0, 3); a.mov_b_ld(3, 'r0l')
    a.mov_b_rr('r0l', 'r0h'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r0h', 'r0l'); a.add_b_rr('r2h', 'r0l')
    a.extu_w(0); a.extu_l(0); a.mov_l_imm('mf_pmax', 3); a.add_l_rr(0, 3); a.mov_b_ld(3, 'r0l'); a.inc_b('r0l')
    a.mov_b_rr('r1h', 'r2l'); a.mulxu_b('r0l', 2); a.shll_w(2)                     # r2h = value * (max + 1) / 128
    a.mov_b_rr('r1l', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(MP, 3); a.add_l_rr(0, 3); a.mov_b_st('r2h', 3)
    a.pop_l(3); a.pop_l(2); a.pop_l(1); a.rts()
    # ---- delay-RAM groups (the loader can't write them) ----
    def mf_eram(w_, mode_, imm_):
        a.mov_l_imm(keysdsp.host_image_eram(mode_, imm_), 1); a.mov_w_imm(0x1000 | (w_ << 2), 0); a.jsr('own_eram')
    a.label('mfx_eram_clear')                                   # our groups off (KEYS load, MFX off)
    for s_ in range(3):
        for n_, _, _ in mfxdsp.eram_groups(s_): mf_eram(MFX_PARAMS[n_][1], 0, 0)
    a.rts()
    a.label('mfx_eram_init')                                    # after our load: every group off, then ours
    a.push_l(2)
    a.mov_w_imm(0x1000 | (0x3C << 2), 2)
    a.label('mfe_lp'); a.mov_l_imm(0, 1); a.mov_w_rr(2, 0); a.push_l(2); a.jsr('own_eram'); a.pop_l(2)
    a.add_w_imm(5 << 2, 2); a.cmp_w_imm(0x1000 | (0x2F0 << 2), 2); a.bcs('mfe_lp')
    a.pop_l(2)
    for s_ in range(3):
        for n_, mode_, imm_ in mfxdsp.eram_groups(s_):
            if not n_.endswith('_ew'): mf_eram(MFX_PARAMS[n_][1], mode_, imm_)
    a.bsr16('mfx_mask'); a.mov_b_to_abs('r0l', MREGM)
    a.label('mfx_eram_ew')                                      # the delay lines' WRITE bases for the split MREGM
    a.push_l(3)
    a.mov_b_from_abs(MREGM, 'r0l'); a.mov_b_rr('r0l', 'r1l'); a.add_b_rr('r0l', 'r0l'); a.add_b_rr('r1l', 'r0l')
    a.extu_w(0); a.shll_w(0); a.shll_w(0); a.extu_l(0); a.mov_l_imm('mf_regp', 3); a.add_l_rr(0, 3)
    for s_ in range(3):
        a.mov_l_ld_disp(4 * s_, 3, 1); a.mov_w_imm(0x1000 | (MFX_PARAMS['m%d_ew' % s_][1] << 2), 0)
        a.push_l(3); a.jsr('own_eram'); a.pop_l(3)
    a.pop_l(3); a.rts()

    def voice_code():                                           # ---- VOICE (v2.0): load, presets, vocdsp.values() ----
        V_ = vocdsp
        def vput(reg, name): a.mov_b_to_abs(reg, VVAL + VVI[name])
        def vconst(name, val): a.mov_b_imm(val & 0xFF, 'r0l'); vput('r0l', name)
        def vui(key, reg='r0l'): a.mov_b_from_abs(VX(key), reg)
        def vcopy(table, key, stride, names):                   # names[j] = table[ui[key] * stride + j]
            mf_ptr(table, VX(key), stride)
            for j, n_ in enumerate(names): a.mov_b_ld_disp(j, 3, 'r0l'); vput('r0l', n_)
        def vk4(table, key, pre): vcopy(table, key, 4, [pre + 'k', pre + 'kl', pre + 'n', pre + 'nl'])
        def vhl(name):                                          # r0 = t (-16384..16383) -> name (hi), name l (lo7)
            a.mov_w_rr(0, 1); a.shll_w(1); vput('r1h', name); a.and_b_imm(0x7F, 'r0l'); vput('r0l', name + 'l')
        def vneg(): a.mov_w_rr(0, 1); a.mov_w_imm(0, 0); a.sub_w_rr(1, 0)
        def vc8(name, neg):                                     # r0 = |t| -> name = c8(-+t)
            ok_ = uniq('mx2c'); a.add_w_imm(64, 0); a.shll_w(0); a.cmp_b_imm(127, 'r0h'); a.bls(ok_); a.mov_b_imm(127, 'r0h')
            a.label(ok_)
            if neg: a.not_b('r0h'); a.inc_b('r0h')
            vput('r0h', name)
        def vif(key, then, other):                              # ui[key] != 0 ? then() : other()
            el_, en_ = uniq('mx2e'), uniq('mx2f')
            vui(key); a.cmp_b_imm(0, 'r0l'); a.beq16(el_); then(); a.bra16(en_)
            a.label(el_); other(); a.label(en_)
        def vdiv(key, mul, name, neg=None):                     # name = (mul * ui[key]) // 100
            vui(key); a.mov_b_imm(mul, 'r1l'); a.mulxu_b('r1l', 0); a.mov_b_imm(100, 'r1l'); a.divxu_b('r1l', 0)
            vput('r0l', name)
            if neg: a.not_b('r0l'); a.inc_b('r0l'); vput('r0l', neg)
        def vtab2(table, k1, n2, k2):                           # r0l = table[ui[k1] * n2 + ui[k2]] (byte)
            vui(k1); a.mov_b_imm(n2, 'r1l'); a.mulxu_b('r1l', 0); vui(k2, 'r1l'); a.extu_w(1); a.add_w_rr(1, 0)
            a.extu_l(0); a.mov_l_imm(table, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l')
        def vfg(reg):                                           # r5 = TAB_FG[reg]
            a.mov_b_rr(reg, 'r0l'); a.extu_w(0); a.shll_w(0); a.extu_l(0); a.mov_l_imm('mx2_fg', 1); a.add_l_rr(0, 1)
            a.mov_w_ld(1, 5)
        a.label('mx2_load')                                     # mute, VOICE program in, every word, unmute
        for w in FX_MUTE_WORDS: a.mov_w_imm(0xF800, 8); a.mov_w_imm(0x1000 | (w << 2), 0); a.jsr('own_coef')
        wait_ms(15)
        a.mov_l_imm(VOX_BASE, 0); a.push_l(0)
        a.mov_w_imm(0x300 - 0x3C, 1); a.mov_w_imm(0x3C, 8); a.mov_w_imm(1, 0); a.jsr('own_load'); a.adds4(7)
        a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, FX_CUR)
        set_byte(VLOADED, 1); set_byte(MLOADED, 0); set_byte(KLOADED, 0); set_byte(FLOADED, 0)         # (MFX's / KEYS' program is gone)
        a.push_l(2)                                             # every ERAM group off (VOICE has none)
        a.mov_w_imm(0x1000 | (0x3C << 2), 2)
        a.label('mx2_elp'); a.mov_l_imm(0, 1); a.mov_w_rr(2, 0); a.push_l(2); a.jsr('own_eram'); a.pop_l(2)
        a.add_w_imm(5 << 2, 2); a.cmp_w_imm(0x1000 | (0x2F0 << 2), 2); a.bcs('mx2_elp')
        a.pop_l(2)
        a.bsr16('mx2_apply')
        for w in FX_MUTE_WORDS: a.mov_w_imm(0x0100, 8); a.mov_w_imm(0x1000 | (w << 2), 0); a.jsr('own_coef')
        a.rts()
        a.label('mx2_preset')                                   # PRESET row: its UI bytes, then every word
        a.push_l(2); a.push_l(3)
        vui('preset'); a.mov_b_imm(len(V_.UI_KEYS), 'r1l'); a.mulxu_b('r1l', 0); a.extu_l(0)
        a.mov_l_imm('mx2_pret', 3); a.add_l_rr(0, 3); a.mov_l_imm(VUI, 1); a.mov_b_imm(len(V_.UI_KEYS), 'r2l')
        a.label('mx2_plp'); a.mov_b_ld(3, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(3); a.adds1(1); a.dec_b('r2l'); a.bne('mx2_plp')
        a.pop_l(3); a.pop_l(2)
        a.label('mx2_apply')                                    # UI bytes -> VVAL (= vocdsp.values) -> every word
        a.mov_b_from_abs(VLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('mx2_a1'); a.rts()
        a.label('mx2_a1'); a.mov_b_from_abs(KLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mx2_a2'); a.rts()
        a.label('mx2_a2')
        a.push_l(2); a.push_l(3); a.push_l(4); a.push_l(5); a.push_l(6)
        vui('mic_sens'); vput('r0l', 'v_msens'); vui('synth_in'); vput('r0l', 'v_cin')
        # NS
        mf_ptr('mx2_nsr', VX('ns_rel'), 1); a.mov_b_ld(3, 'r0l'); vput('r0l', 'v_nsr')
        a.mov_b_rr('r0l', 'r1l'); a.mov_b_imm(127, 'r0l'); a.sub_b_rr('r1l', 'r0l'); vput('r0l', 'v_nsa')
        vconst('v_nsk', 127); vcopy('mx2_nst', 'ns_thr', 1, ['v_nst'])
        for j, n_ in enumerate(('v_nsgk', 'v_nsgkl', 'v_nsgn', 'v_nsgnl')): vconst(n_, V_.NSG4[j])
        vif('ns_sw', lambda: (vconst('v_nsoff', 32), vconst('v_nson', 0)), lambda: (vconst('v_nsoff', 0), vconst('v_nson', 64)))
        # limiter + de-esser
        vconst('v_lmr', -16)
        def lm_on():
            vcopy('mx2_lmt', 'lm_thr', 1, ['v_lmt']); vcopy('mx2_lmrel', 'lm_rel', 2, ['v_lmb', 'v_lmbl'])
            vcopy('mx2_lmv', 'lm_level', 1, ['v_lmv'])
            vif('ds_sens', lambda: vconst('v_dsoff', 32), lambda: vconst('v_dsoff', 0))
        def lm_off():
            vconst('v_lmt', -127); vconst('v_lmb', V_.LMOFF[0]); vconst('v_lmbl', V_.LMOFF[1])
            vconst('v_lmv', 32); vconst('v_dsoff', 0)
        vif('lm_sw', lm_on, lm_off)
        a.mov_b_from_abs(VVAL + VVI['v_lmb'], 'r0h'); a.mov_b_from_abs(VVAL + VVI['v_lmbl'], 'r0l')
        a.shll_b('r0l'); a.shlr_w(0); vneg(); vhl('v_lma')                          # lma = -(lmb hi << 7 | lo)
        vk4('mx2_dsl', 'ds_freq', 'v_dsl')
        for j, n_ in enumerate(('v_dsek', 'v_dsekl', 'v_dsen', 'v_dsenl')): vconst(n_, V_.DSE4[j])
        vconst('v_dsk', 127); vcopy('mx2_dst', 'ds_sens', 1, ['v_dst'])
        vif('en_sw', lambda: (vdiv('en_sens', 127, 'v_ens'), vdiv('en_mix', 64, 'v_enm')),
            lambda: (vconst('v_ens', 0), vconst('v_enm', 0)))
        # EQ
        vk4('mx2_e0', 'eq_lf', 'v_e0'); vk4('mx2_e2', 'eq_hf', 'v_e2')
        mf_ptr('mx2_mf', VX('eq_mf'), 2); a.mov_w_ld(3, 5)                          # r5 = F (mid)
        mf_ptr('mx2_qm8', VX('eq_mq'), 2); a.mov_w_ld(3, 4)                         # r4 = q8
        a.mov_w_rr(5, 0); vhl('v_e1f'); a.mov_w_rr(5, 0); vhl('v_e1a'); a.mov_w_rr(5, 0); vneg(); vhl('v_e1n')
        a.mov_w_rr(5, 0); a.mulxu_w(4, 0)
        for _ in range(4): a.shlr_l2(0)
        a.cmp_l_imm(16383, 0); a.bls('mx2_q1'); a.mov_w_imm(16383, 0)
        a.label('mx2_q1'); vneg(); vhl('v_e1g')
        def eq_on():
            vtab2('mx2_eqx', 'eq_out', 25, 'eq_hg'); vput('r0l', 'v_eqx')
            vtab2('mx2_eql', 'eq_out', 25, 'eq_lg'); vput('r0l', 'v_eql')
            vtab2('mx2_eqh', 'eq_out', 25, 'eq_hg'); vput('r0l', 'v_eqh')
            vui('eq_out'); a.mov_b_imm(25, 'r1l'); a.mulxu_b('r1l', 0); vui('eq_mg', 'r1l'); a.extu_w(1)
            a.add_w_rr(1, 0); a.shll_w(0); a.extu_l(0); a.mov_l_imm('mx2_eqm', 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 0)
            a.mov_b_imm(0, 'r6l'); a.cmp_w_imm(0x8000, 0); a.bcs('mx2_m1'); vneg(); a.mov_b_imm(1, 'r6l')
            a.label('mx2_m1'); a.mulxu_w(4, 0); a.add_l_imm(0x2000, 0)
            for _ in range(7): a.shlr_l2(0)
            a.cmp_w_imm(127, 0); a.bls('mx2_m2'); a.mov_w_imm(127, 0)
            a.label('mx2_m2'); a.cmp_b_imm(0, 'r6l'); a.beq('mx2_m3'); a.not_b('r0l'); a.inc_b('r0l')
            a.label('mx2_m3'); vput('r0l', 'v_eqm')
        vif('eq_sw', eq_on, lambda: (vconst('v_eqx', 32), vconst('v_eql', 0), vconst('v_eqh', 0), vconst('v_eqm', 0)))
        # vocoder: n, q, envelope rates
        vui('bands'); a.mov_b_rr('r0l', 'r2l'); a.cmp_b_imm(0, 'r2l'); a.bne('mx2_n0'); a.mov_b_imm(1, 'r2l')   # >= 1
        a.label('mx2_n0')
        vui('filt'); a.cmp_b_imm(0, 'r0l'); a.beq('mx2_n1'); a.cmp_b_imm(V_.NHB // 2, 'r2l'); a.bls('mx2_n1')
        a.mov_b_imm(V_.NHB // 2, 'r2l')
        a.label('mx2_n1'); a.mov_b_to_abs('r2l', VN)
        vui('filt'); a.mov_b_imm(V_.NHB, 'r1l'); a.mulxu_b('r1l', 0); a.mov_b_rr('r2l', 'r1l'); a.add_b_imm(0xFF, 'r1l')
        a.extu_w(1); a.add_w_rr(1, 0); a.shll_w(0); a.extu_l(0); a.mov_l_imm('mx2_qb', 1); a.add_l_rr(0, 1)
        a.mov_w_ld(1, 4)                                                            # r4 = QB[filt][n - 1]
        mf_ptr('mx2_qw', VX('reso'), 2); a.mov_w_ld(3, 0); a.mulxu_w(4, 0)          # * QW[reso] >> 14
        for _ in range(7): a.shlr_l2(0)
        a.cmp_l_imm(V_.QMAX, 0); a.bls('mx2_qm'); a.mov_w_imm(V_.QMAX, 0)
        a.label('mx2_qm'); a.mov_w_to_abs(0, VQ)
        def env_on():
            mf_ptr('mx2_kr', VX('release'), 1); a.mov_b_ld(3, 'r2l'); a.mov_b_to_abs('r2l', VKR)
            mf_ptr('mx2_ka', VX('attack'), 1); a.mov_b_ld(3, 'r0l'); a.sub_b_rr('r2l', 'r0l'); a.mov_b_to_abs('r0l', VKAR)
        vif('hold', lambda: (set_byte(VKR, 0), set_byte(VKAR, 0)), env_on)
        fb = V_.fine_hb(V_.NHB)
        for h in range(V_.NHB):                                 # VB_ = band, VF_ = 1 stage 2 | 2 sounds | 4 15-bit
            p4_, dn_ = uniq('mx2p'), uniq('mx2d')
            a.mov_l_imm(VVAL + VVI['v_h%d_lv' % h], 6)
            fine = 4 if h < fb else 0
            vui('filt'); a.cmp_b_imm(0, 'r0l'); a.bne(p4_)
            set_byte(VB_, h); set_byte(VF_, 2 | fine); a.bra(dn_)
            a.label(p4_); set_byte(VB_, h // 2); set_byte(VF_, (3 if h % 2 else 0) | fine)
            a.label(dn_); a.bsr16('mx2_band')
        # mic mix + outputs
        vk4('mx2_hpl', 'mm_hpf', 'v_hpl'); vdiv('mm_lev', 64, 'v_mml', 'v_mmln')
        vcopy('mx2_pan', 'mm_pan', 2, ['v_oml', 'v_omr'])
        def x2():                                               # 4-POLE: x 2 (<= 127)
            ok_ = uniq('mx2x'); vui('filt', 'r1l'); a.cmp_b_imm(0, 'r1l'); a.beq(ok_)
            a.mov_b_from_abs(VVAL + VVI['v_oll'], 'r0l'); a.add_b_rr('r0l', 'r0l'); a.bpl(ok_ + 'p'); a.mov_b_imm(127, 'r0l')
            a.label(ok_ + 'p'); vput('r0l', 'v_oll')
            a.label(ok_); a.mov_b_from_abs(VVAL + VVI['v_oll'], 'r0l')
        def st():
            vdiv('level', 64, 'v_oll'); x2(); vput('r0l', 'v_orr'); vconst('v_olr', 0); vconst('v_orl', 0)
        def mo():
            vdiv('level', 32, 'v_oll'); x2()
            for n_ in ('v_olr', 'v_orl', 'v_orr'): vput('r0l', n_)
        vif('out_mode', st, mo)
        # every word: e0 = coef << 8 | the word's shift, r0 = its address
        a.mov_l_imm('mx2_atab', 4); a.mov_l_imm('mx2_vix', 5); a.mov_l_imm('mx2_sh', 3); a.mov_w_imm(len(VOX_NAMES), 2)
        a.label('mx2_wl')
        a.mov_w_ld(5, 0); a.extu_l(0); a.mov_l_imm(VVAL, 1); a.add_l_rr(0, 1)        # its VVAL slot
        a.mov_b_ld(1, 'r0h'); a.mov_b_ld(3, 'r0l')
        a.push_l(2); a.push_l(3); a.push_l(4); a.push_l(5)
        a.mov_w_rr(0, 8); a.mov_w_ld(4, 0); a.jsr('own_coef')
        a.pop_l(5); a.pop_l(4); a.pop_l(3); a.pop_l(2)
        a.adds1(3); a.adds1(4); a.adds1(4); a.adds1(5); a.adds1(5)
        a.dec_w1(2); a.bne16('mx2_wl')
        a.pop_l(6); a.pop_l(5); a.pop_l(4); a.pop_l(3); a.pop_l(2)
        a.rts()
        S = {t_: j for j, t_ in enumerate(VHB_SLOTS)}           # ---- one half-band: er6 = its VVAL block ----
        def bput(reg, slot): a.mov_b_st_disp(reg, S[slot], 6)
        a.label('mx2_band')
        a.mov_b_from_abs(VN, 'r0l'); a.mov_b_from_abs(VB_, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.bls16('mx2_bi')
        a.add_b_imm(0xFF, 'r0l'); a.mov_b_imm(V_.NHB, 'r2h'); a.mulxu_b('r2h', 0); a.extu_w(1); a.add_w_rr(1, 0)
        a.extu_l(0); a.mov_l_imm('mx2_bidx', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r2l')   # r2l = k
        a.mov_b_imm(0, 'r0l'); a.mov_b_from_abs(VF_, 'r0h'); a.btst_imm(1, 'r0h'); a.beq('mx2_bs')   # sounds:
        a.mov_b_from_abs(VB_, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(VX('vchar0'), 1); a.add_l_rr(0, 1)
        a.mov_b_ld(1, 'r0l'); a.mov_b_imm(V_.LVG, 'r1l'); a.mulxu_b('r1l', 0); a.shll_w(0); a.mov_b_rr('r0h', 'r0l')
        a.label('mx2_bs'); bput('r0l', 'lv'); a.bra('mx2_bk')
        a.label('mx2_bi'); a.mov_b_imm(61, 'r2l'); a.mov_b_imm(0, 'r0l'); bput('r0l', 'lv')
        a.label('mx2_bk')
        a.mov_b_from_abs(VKR, 'r0l'); bput('r0l', 'kr'); a.mov_b_from_abs(VKAR, 'r0l'); bput('r0l', 'ka')
        vfg('r2l'); a.mov_b_imm(0, 'r3h'); a.bsr16('mx2_bt')                       # modulator terms
        vui('formant'); a.extu_w(0); a.mov_b_rr('r2l', 'r1l'); a.extu_w(1); a.add_w_rr(1, 0)
        a.add_w_imm(-24 & 0xFFFF, 0); a.cmp_w_imm(0x8000, 0); a.bcs('mx2_b1'); a.mov_w_imm(0, 0)
        a.label('mx2_b1'); a.cmp_w_imm(V_.KG - 1, 0); a.bls('mx2_b2'); a.mov_w_imm(V_.KG - 1, 0)
        a.label('mx2_b2'); vfg('r0l'); a.mov_b_imm(10, 'r3h')                      # carrier terms (slots + 10)
        a.label('mx2_bt')                                       # r5 = F, r3h = slot offset (0 m / 10 c)
        a.mov_w_from_abs(VQ, 1); a.mov_w_rr(5, 0); a.mulxu_w(1, 0)
        for _ in range(7): a.shlr_l2(0)
        a.cmp_w_imm(16383, 0); a.bls('mx2_b3'); a.mov_w_imm(16383, 0)
        a.label('mx2_b3'); a.mov_w_rr(0, 4)                                        # r4 = f q
        a.push_l(6); a.mov_b_rr('r3h', 'r0l'); a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 6)   # er6 += path offset
        def tput(slot, src, neg, zero_if=None):                 # one term: 15-bit pair or 8-bit, by VF_ bit 2
            z_, c_, e_ = uniq('mx2z'), uniq('mx2y'), uniq('mx2w')
            if zero_if is not None:
                a.mov_b_from_abs(VF_, 'r0l'); a.btst_imm(0, 'r0l'); (a.bne if zero_if else a.beq)(z_)
            a.mov_w_rr(src, 0)
            a.mov_b_from_abs(VF_, 'r1l'); a.btst_imm(2, 'r1l'); a.beq(c_)
            if neg: vneg()
            a.mov_w_rr(0, 1); a.shll_w(1); bput('r1h', 'm' + slot); a.and_b_imm(0x7F, 'r0l'); bput('r0l', 'm' + slot + 'l')
            a.bra(e_)
            a.label(c_); ok_ = uniq('mx2c'); a.add_w_imm(64, 0); a.shll_w(0); a.cmp_b_imm(127, 'r0h'); a.bls(ok_)
            a.mov_b_imm(127, 'r0h')
            a.label(ok_)
            if neg: a.not_b('r0h'); a.inc_b('r0h')
            bput('r0h', 'm' + slot)
            if zero_if is not None:
                a.bra(e_); a.label(z_); a.mov_b_imm(0, 'r0l'); bput('r0l', 'm' + slot); bput('r0l', 'm' + slot + 'l')
            a.label(e_)
        tput('f', 5, False); tput('g', 4, True); tput('a', 4, False, zero_if=True); tput('n', 5, True)
        tput('b', 4, False, zero_if=False)                     # (even half-bands: a scratch slot)
        a.pop_l(6); a.rts()
    a.label('mfx_guard')                                        # idle: MFX on -> our program in DSP1 (after KEYS too)
    a.mov_b_from_abs(MON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mfg_x')
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('mfg_x')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('mfg_x')
    a.mov_b_from_abs(MON, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bcs('mfg_m'); a.beq('mfg_vo')         # v2.0 VOICE: reload after KEYS
    a.mov_b_from_abs(FLOADED, 'r0l'); a.bne16('mfg_x'); a.bra16('ff_off')      # v2.49: KEYS took the DSP: a file is not read again by itself
    a.label('mfg_vo')
    a.mov_b_from_abs(KLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('mfg_v')
    a.mov_b_from_abs(VLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('mfg_x')
    a.label('mfg_v'); a.bsr16('mx2_load'); a.bra16('mfx_route')
    a.label('mfg_m')
    a.mov_b_from_abs(MLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('mfg_x')
    a.bsr16('mfx_load'); a.bsr16('mfx_route')
    a.label('mfg_x'); a.rts()
    voice_code()
    a.label('mfx_padleds')                                      # FX SWITCH shown: pads 1-3 lit = slot on
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_MFX, 'r0l'); a.bne('mfp_off')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('mfp_off')
    a.mov_b_from_abs(MON, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mfp_off')
    a.mov_b_from_abs(MPADS, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mfp_off')
    a.mov_b_from_abs(MPLIT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne('mfp_on')
    a.bsr16('bl_stop'); a.bsr16('pads_take'); set_byte(MPLIT, 1)
    a.label('mfp_on')
    a.mov_b_from_abs(MBYP, 'r0l'); a.not_b('r0l'); a.and_b_imm(7, 'r0l'); a.mov_b_imm(0, 'r0h')
    a.mov_w_to_abs(0, KPNEW); a.bra16('pads_apply')
    a.label('mfp_off'); a.mov_b_from_abs(MPLIT, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq('mfp_x')
    set_byte(MPLIT, 0); a.bra16('pads_give')
    a.label('mfp_x'); a.rts()
    a.label('mfx_ctrl_reset')                                   # a mapping changed: apply every source again
    a.mov_b_imm(0xFF, 'r0l')
    for i in range(len(MF_SRC)): a.mov_b_to_abs('r0l', MCLAST + i)
    a.rts()
    a.label('mfx_ctrl')                                         # idle: mapped controls -> their targets (on change)
    a.mov_b_from_abs(MLOADED, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('mfc_x')
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('mfc_x')
    a.mov_b_imm(0, 'r2h')                                       # r2h = something changed
    for i, (nm, ch) in enumerate(MF_SRC):
        nx = uniq('mfc')
        a.mov_b_from_abs(MCTRL + i, 'r1l'); a.cmp_b_imm(0, 'r1l'); a.beq16(nx)
        a.mov_b_from_abs(ADC_TAB + ch, 'r0l'); a.shlr_b('r0l')                   # 0..127
        a.mov_b_from_abs(MCLAST + i, 'r0h'); a.cmp_b_rr('r0l', 'r0h'); a.beq16(nx)
        a.mov_b_to_abs('r0l', MCLAST + i)
        for t in range(1, 4):                                                    # SLOT t LEVEL
            nt = uniq('mft'); a.cmp_b_imm(t, 'r1l'); a.bne(nt); a.mov_b_to_abs('r0l', MLVL + t - 1); a.label(nt)
        np_, p4_ = uniq('mfp'), uniq('mf4')
        a.cmp_b_imm(4, 'r1l'); a.bcs(np_); a.cmp_b_imm(13, 'r1l'); a.bcc(p4_)
        a.bsr16('mfx_pscale'); a.bra16(np_)                                      # SLOT k P j
        a.label(p4_)
        for i_ in range(9):                                                      # SLOT k P4-P6 (0..127 as is)
            n4_ = uniq('mf4'); a.cmp_b_imm(13 + i_, 'r1l'); a.bne(n4_); a.mov_b_to_abs('r0l', MPX + i_); a.label(n4_)
        a.label(np_)
        a.mov_b_imm(1, 'r2h')
        a.label(nx)
    a.cmp_b_imm(0, 'r2h'); a.beq('mfc_x')
    a.bsr16('mfx_levels')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_MFX, 'r0l'); a.bne('mfc_x')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.bne('mfc_x')
    a.bra16('draw')                                             # the MFX page shows the new level
    a.label('mfc_x'); a.rts()
    a.label('rt_sld')                                           # v2.48 MIC SLIDER MOVES: Roland's own switch (SHIFT + SCRUB), the level does not jump
    a.mov_b_from_abs(SLD_SONG, 'r0l'); a.shlr_b('r0l'); a.shlr_b('r0l'); a.and_b_imm(1, 'r0l'); a.mov_b_from_abs(SLDSEL, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.beq('rts_x'); a.jsr(SLD_SWAP)
    a.label('rts_x'); a.rts()
    a.label('rt_loc')                                           # FX LOCATION changed by hand: preset -> CUSTOM
    a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', RPRE)
    a.label('rt_loc2')                                          # the mixer's FX LOCATION on, apply it the stock way
    a.bset_abs(7, MIXER_LOC_FLAGS); a.jsr(FX_LOC_APPLY); a.rts()
    a.label('rt_preset')
    a.mov_b_from_abs(RPRE, 'r0l')
    for k_, (nm_, loc_) in enumerate(RT_PRESETS):
        if loc_ is None: continue
        nx_ = uniq('rtp')
        a.cmp_b_imm(k_, 'r0l'); a.bne16(nx_)
        if nm_ == 'LOOP FX':                                    # send/return: tracks send, the input stays dry
            for g_, v_ in ((0, 100), (1, 100), (2, 100), (3, 100), (4, 0)):
                a.mov_w_imm(v_, 1); a.mov_w_imm(17, 8); a.mov_w_imm(g_, 0); a.jsr(MIXER_PARAM)
            a.mov_w_imm(100, 1); a.mov_w_imm(6, 8); a.mov_w_imm(6, 0); a.jsr(MIXER_PARAM)
        if nm_ == 'VOCODER':                                    # voice (input) -> send L, pads (tracks) -> send R
            for g_ in range(5):
                a.mov_w_imm(100, 1); a.mov_w_imm(17, 8); a.mov_w_imm(g_, 0); a.jsr(MIXER_PARAM)
                a.mov_w_imm(0 if g_ == 4 else 127, 1); a.mov_w_imm(18, 8); a.mov_w_imm(g_, 0); a.jsr(MIXER_PARAM)
            a.mov_w_imm(100, 1); a.mov_w_imm(6, 8); a.mov_w_imm(6, 0); a.jsr(MIXER_PARAM)
        a.mov_b_imm(loc_, 'r0l'); a.mov_b_to_abs('r0l', MIXER_LOC_IDX); a.bra16('rt_loc2')
        a.label(nx_)
    a.rts()
    a.label('fmt_u')                                            # r0 -> decimal, no leading zeros
    a.push_l(3)
    a.mov_l_imm(NUMBUF + 6, 3); a.extu_l(0)
    a.label('fu_dig')
    a.mov_w_imm(10, 2); a.divxu_w(2, 0); a.mov_w_rr(8, 2)
    a.add_b_imm(0x30, 'r2l'); a.subs1(3); a.mov_b_st('r2l', 3)
    a.extu_l(0); a.mov_w_rr(0, 0); a.bne('fu_dig')
    a.label('fu_cp')
    a.mov_b_ldinc(3, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    a.cmp_l_imm(NUMBUF + 6, 3); a.bne('fu_cp')
    a.pop_l(3); a.rts()
    # er0 = ms -> r0 = whole seconds, r3l = tenths (ms capped at 99:59.9)
    a.label('ms_split')
    a.cmp_l_imm(6000000, 0); a.bcs('ms_ok'); a.mov_l_imm(5999999, 0)
    a.label('ms_ok')
    a.mov_w_imm(100, 2); a.divxu_w(2, 0); a.extu_l(0)
    a.mov_w_imm(10, 2); a.divxu_w(2, 0); a.mov_w_rr(8, 2); a.mov_b_rr('r2l', 'r3l'); a.extu_l(0)
    a.rts()
    a.label('fmt_time')                                         # er0 = ms -> "MM:SS.T"
    a.push_l(3)
    a.bsr16('ms_split')
    a.mov_w_imm(60, 2); a.divxu_w(2, 0); a.mov_w_rr(8, 2); a.mov_b_rr('r2l', 'r3h')
    a.bsr16('fmt2'); putc(':')
    a.mov_b_rr('r3h', 'r0l'); a.bsr16('fmt2'); putc('.')
    a.mov_b_rr('r3l', 'r0l'); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); putc('\0')
    a.pop_l(3); a.rts()
    a.label('fmt_len')                                          # er0 = ms -> "3.2" (r0l = 1) or "1:05" (r0l = 0)
    a.push_l(3)
    a.bsr16('ms_split')
    a.cmp_w_imm(100, 0); a.bcc('fl_min')
    a.bsr16('fmt_u'); putc('.')
    a.mov_b_rr('r3l', 'r0l'); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); putc('\0')
    a.mov_b_imm(1, 'r0l'); a.pop_l(3); a.rts()
    a.label('fl_min')
    a.extu_l(0); a.mov_w_imm(60, 2); a.divxu_w(2, 0); a.mov_w_rr(8, 2); a.mov_b_rr('r2l', 'r3h')
    a.bsr16('fmt_u'); putc(':'); a.mov_b_rr('r3h', 'r0l'); a.bsr16('fmt2'); putc('\0')
    a.mov_b_imm(0, 'r0l'); a.pop_l(3); a.rts()
    a.label('free_blk')                                         # r0 = free 32 KB blocks (as stock 0x14D90E - 3); uses r2
    a.mov_w_from_abs(FREE_BLK, 0); a.mov_w_from_abs(RSV_BLK, 2); a.sub_w_rr(2, 0)
    a.cmp_w_imm(3, 0); a.blt('fb_none')
    a.mov_w_imm(3, 2); a.sub_w_rr(2, 0); a.rts()
    a.label('fb_none'); a.mov_w_imm(0, 0); a.rts()
    a.label('fmt_remain')                                       # "24:31 LEFT"
    a.push_l(3)
    a.bsr16('free_blk')
    a.mov_w_imm(4953, 2); a.mulxu_w(2, 0); a.mov_w_imm(10000, 2); a.divxu_w(2, 0); a.extu_l(0)   # stereo s
    a.btst_abs(1, MONO_FLAG); a.beq('fr_st'); a.shll_l(0)
    a.label('fr_st')
    a.mov_w_imm(60, 2); a.divxu_w(2, 0); a.mov_w_rr(8, 2); a.mov_b_rr('r2l', 'r3l')
    a.bsr16('fmt_u'); putc(':'); a.mov_b_rr('r3l', 'r0l'); a.bsr16('fmt2'); puts_ram(' LEFT\0')
    a.pop_l(3); a.rts()

    # ================= 7-segment line: pages on digits 0-11 =================
    a.label('seg_tick')
    a.push_l(4); a.push_l(6)
    since(SEG_T); a.cmp_l_imm(SEG_PAGE_MS, 0); a.bcs('sg_show')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, SEG_T)
    a.mov_b_from_abs(SEG_PG, 'r0l'); a.inc_b('r0l'); a.cmp_b_imm(3, 'r0l'); a.bcs('sg_pg'); a.mov_b_imm(0, 'r0l')
    a.label('sg_pg'); a.mov_b_to_abs('r0l', SEG_PG)
    a.label('sg_show')
    a.mov_b_from_abs(KACTIVE, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.beq16('sg_tk')
    a.mov_b_from_abs(PAGE, 'r0l')
    a.cmp_b_imm(P_KEYS, 'r0l'); a.beq('sg_poly'); a.cmp_b_imm(P_KSET, 'r0l'); a.beq('sg_poly')
    a.cmp_b_imm(P_DDS, 'r0l'); a.bne16('sg_tk')
    a.label('sg_poly')                                          # KEYS pages: "POLY n" = voices sounding, live
    a.mov_l_imm(SEGTXT, 1); puts_ram(' POLY ')
    a.mov_b_imm(0, 'r0l')
    for v in range(NV):
        nx = uniq('sgv')
        a.mov_b_from_abs(VSTATE + v, 'r2l'); a.cmp_b_imm(0, 'r2l'); a.beq(nx); a.inc_b('r0l')
        a.label(nx)
    a.extu_w(0); a.bsr16('fmt_u'); putc('\0')
    a.mov_l_imm(SEGTXT, 4); a.bra16('sg_put')
    a.label('sg_tk')
    a.mov_b_from_abs(SEG_PG, 'r0l')
    a.cmp_b_imm(0, 'r0l'); a.bne('sg_p1'); a.mov_l_imm('s_seg0', 4); a.bra('sg_put')
    a.label('sg_p1')
    a.cmp_b_imm(1, 'r0l'); a.bne('sg_p2'); a.mov_l_imm('s_seg1', 4); a.bra('sg_put')
    a.label('sg_p2')                                            # "<n> MB LEFT", M = 2 digits ("MM" = wide M)
    a.mov_l_imm(SEGTXT, 1)
    a.bsr16('free_blk')
    for _ in range(5): a.shlr_w(0)                              # 32 blocks = 1 MB
    a.bsr16('fmt_u'); puts_ram(' MMB LEFT\0')
    a.mov_l_imm(SEGTXT, 4)
    a.label('sg_put')
    a.mov_b_imm(0, 'r0l'); a.jsr(SEG_POS)
    a.mov_b_imm(SEG_DIGITS, 'r6l')
    a.label('sg_ch')
    a.mov_b_ld(4, 'r0l'); a.beq('sg_blank')                     # end of text: blanks
    a.adds1(4)
    a.add_b_imm(0x100 - 0x20, 'r0l'); a.cmp_b_imm(0x5B - 0x20, 'r0l'); a.bcs('sg_ok')
    a.label('sg_blank')
    a.sub_l(0, 0); a.bra('sg_dp')
    a.label('sg_ok')
    a.extu_w(0); a.extu_l(0); a.shll_l2(0); a.mov_l_imm('seg_font', 1); a.add_l_rr(0, 1); a.mov_l_ind(1, 0)
    a.label('sg_dp')
    a.mov_b_ld(4, 'r1l'); a.cmp_b_imm(ord('.'), 'r1l'); a.bne('sg_wr')
    a.adds1(4); a.or_b_imm(SEG_DP >> 8, 'r0h')                  # "x." -> decimal point on x
    a.label('sg_wr')
    a.mov_l_imm(SEG_MASK, 1); a.jsr(SEG_PUT)
    a.dec_b('r6l'); a.bne('sg_ch')
    a.pop_l(6); a.pop_l(4); a.rts()

    # ================= LOOPER (see docstring) =================
    SETS = (PAD_PLAY_SET, LOOP_SET, AUTO_TRIM_SET, AUTO_DIV_SET, TRIG_MODE)
    def layer_idx(var, reg, base):                              # er1 = base + @var (byte index); @er1 -> reg
        a.mov_b_from_abs(var, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(base, 1); a.add_l_rr(0, 1)
        a.mov_b_ld(1, reg)

    # stock call sites that would stop the layers (patched in main())
    a.label('lp_vt')
    a.btst_abs(0, LOOPTAKE); a.bne('lpv_skip'); a.jmp(VT_SWITCH)
    a.label('lpv_skip'); a.rts()
    a.label('lp_off')
    a.btst_abs(0, LOOPTAKE); a.bne('lpv_skip'); a.jmp(ALL_PADS_OFF)
    a.label('blk_new')                                          # r6 = a block that is about to be written: no page in RAM has it any more
    a.mov_l_imm(PAGE_TAGS, 1); a.mov_w_imm(PAGE_TAG_N, 5); a.mov_w_imm(0xFFFF, 8 + 5)
    a.label('bn_l'); a.mov_w_ld(1, 0); a.cmp_w_rr(6, 0); a.bne('bn_n'); a.mov_w_st(8 + 5, 1)
    a.label('bn_n'); a.add_l_imm(2, 1); a.dec_w1(5); a.bne('bn_l')
    a.mov_w_rr(6, 0); a.extu_l(0); a.raw(b'\x1b\xf0'); a.rts()   # what stood at the site: er0 = r6 - 2

    a.label('lp_bus')                                           # v2.35, for Roland's "sampling? then pads -> REC bus" (resampling): not in a looper take. Z = pads stay on the MIX bus
    a.btst_abs(3, SAMPLING); a.beq('lpv_skip'); a.btst_abs(0, LOOPTAKE); a.beq('lpb_rec')
    a.raw(b'\x04\x04'); a.rts()                                 # orc #4,ccr: Z = 1
    a.label('lpb_rec'); a.raw(b'\x06\xfb'); a.rts()             # andc #fb,ccr: Z = 0, as stock

    for rn in (0, 1, 4):                                      # ern = the time in ms, nothing else changed (v2.15; every clock read goes here)
        m, k = [x for x in (0, 1, 2, 3) if x != rn][:2]
        a.label('now_ms%d' % rn); a.push_l(m); a.push_l(k)
        a.mov_l_from_abs(TICK_MS, rn); a.mov_w_rr(8 + rn, m); a.mov_w_imm(MS_TICK, k)
        a.mulxu_w(k, m); a.mulxu_w(k, rn); a.mov_w_rr(8 + rn, rn); a.extu_l(rn); a.add_l_rr(m, rn)
        a.pop_l(k); a.pop_l(m); a.rts()

    a.label('lp_rate')                                          # r2 = units per ms << 13 at the sample rate of now (uses er0, er1)
    a.mov_w_imm(LRATE_44, 1); a.mov_b_from_abs(SONG_44K, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('lpr_44'); a.mov_w_imm(LRATE_32, 1)
    a.label('lpr_44')
    a.mov_w_from_abs(VARI_PM, 2); a.mov_w_rr(1, 0); a.mov_w_rr(2, 2); a.beq('lpr_x')
    a.mulxu_w(2, 0); a.mov_w_imm(1000, 1); a.divxu_w(1, 0)
    a.label('lpr_x'); a.mov_w_rr(0, 2); a.rts()

    a.label('u2ms')                                             # er0 units (60 s at most) -> er0 ms; uses er1, r2
    a.push_l(0); a.bsr16('lp_rate'); a.pop_l(0)
    a.cmp_l_imm(16384, 0); a.bcs('u2_sm')                       # long ones in steps of 4 / 8 ms, else the quotient overflows
    a.cmp_l_imm(65536, 0); a.bcs('u2_md')
    a.shl32(0, 10); a.divxu_w(2, 0); a.extu_l(0); a.shl32(0, 3); a.rts()
    a.label('u2_md')
    a.shl32(0, 11); a.divxu_w(2, 0); a.extu_l(0); a.shl32(0, 2); a.rts()
    a.label('u2_sm')
    a.shl32(0, 13); a.divxu_w(2, 0); a.extu_l(0); a.rts()

    a.label('pad_units')                                        # er0 = pad entry -> er0 = its length, er1 = its start (units from the
    a.push_l(4); a.push_l(5); a.mov_l_rr(0, 5)                  # take's start); Z and er0 = 0: no such region
    a.mov_l_ind(5, 0); a.push_l(0); a.mov_w_disp(12, 5, 0); a.jsr(POS2UNITS); a.adds4(7)
    a.mov_l_rr(0, 4); a.bmi('pu_no')
    a.mov_l_ld_disp(4, 5, 0); a.push_l(0); a.mov_w_disp(12, 5, 0); a.jsr(POS2UNITS); a.adds4(7)
    a.mov_l_rr(0, 0); a.bmi('pu_no'); a.sub_l(4, 0); a.bpl('pu_ok')
    a.label('pu_no'); a.sub_l(0, 0)
    a.label('pu_ok'); a.mov_l_rr(4, 1); a.pop_l(5); a.pop_l(4); a.mov_l_rr(0, 0); a.rts()

    a.label('lp_clock')                                         # LPHASE += elapsed ms * units per ms, mod LLEN
    a.btst_abs(0, LRUN); a.bne('lc_go'); a.rts()
    a.label('lc_go'); a.push_l(2)
    a.label('lc_run')
    a.bsr16('lp_rate')
    a.jsr('now_ms0'); a.mov_l_from_abs(LCLK_LAST, 1)
    a.sub_l(1, 0)
    a.cmp_l_imm(20000, 0); a.bcs('lc_dt'); a.mov_l_imm(20000, 0)    # long away on a stock screen: in steps (v2.12, the rest was lost)
    a.label('lc_dt')
    a.add_l_rr(0, 1); a.mov_l_to_abs(1, LCLK_LAST)
    a.mulxu_w(2, 0)
    a.mov_w_from_abs(LACC, 1); a.extu_l(1); a.add_l_rr(1, 0)
    a.mov_w_rr(0, 1); a.and_w_imm(0x1FFF, 1); a.mov_w_to_abs(1, LACC)                # the part below one unit
    for _ in range(6): a.shlr_l2(0)
    a.shlr_l(0)
    a.mov_l_from_abs(LPHASE, 1); a.add_l_rr(0, 1)
    a.mov_l_from_abs(LLEN, 0)
    a.label('lc_wrap')
    a.cmp_l_rr(0, 1); a.bcs('lc_done'); a.sub_l(0, 1); a.bra('lc_wrap')
    a.label('lc_done')
    a.mov_l_to_abs(1, LPHASE)
    a.jsr('now_ms0'); a.mov_l_from_abs(LCLK_LAST, 1); a.sub_l(1, 0); a.bne16('lc_run')
    a.pop_l(2); a.rts()

    # start pending layers: layer 1 starts the clock; layer n starts when the clock reaches its phase
    a.label('lp_sched')
    a.push_l(4)
    a.mov_b_from_abs(LPEND, 'r0l'); a.beq16('ls_out')
    a.btst_abs(0, LRUN); a.bne16('ls_run')
    a.btst_imm(0, 'r0l'); a.beq16('ls_out')
    a.mov_b_imm(0, 'r0l'); a.bsr16('lj_ready'); a.mov_b_rr('r1l', 'r1l'); a.bne16('ls_out')      # Roland would start it late, the clock not
    a.sub_l(0, 0); a.mov_l_to_abs(0, LPHASE); a.mov_w_to_abs(0, LACC)
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LCLK_LAST)
    set_byte(LRUN, 1); a.bclr_abs(0, LPEND)
    a.mov_b_from_abs(LAYPAD, 'r0l'); a.extu_w(0); a.mov_b_imm(127, 'r1l'); a.jsr(PAD_NOTE_ON)
    trace('N', lambda: a.mov_w_imm(0, 0))                        # layer 1 note-on
    a.mov_b_imm(0, 'r0l'); a.bsr16('lp_twins'); a.bra16('ls_out')
    a.label('ls_run')
    for i in range(MAX_LAYERS):
        nx, ok, spin, nj, near, on, plain = (uniq(k) for k in ('ls', 'lo', 'lsp', 'lsj', 'lsr', 'lsg', 'lsn'))
        a.btst_abs(i, LPEND); a.beq16(nx)
        a.mov_l_from_abs(LAYPH + 4 * i, 0); a.mov_b_from_abs(LJLAY, 'r1l'); a.cmp_b_imm(i + 1, 'r1l'); a.bne(nj); a.mov_l_from_abs(LJPH, 0)
        a.label(nj)
        a.mov_l_from_abs(LPHASE, 1); a.sub_l(1, 0)               # units to go
        a.bcc(ok); a.mov_l_from_abs(LLEN, 1); a.add_l_rr(1, 0)
        a.label(ok)
        a.cmp_l_imm(TRIG_WIN, 0); a.bls16(near)
        a.mov_b_from_abs(LJLAY, 'r1l'); a.cmp_b_imm(i + 1, 'r1l'); a.bne16(nx); a.cmp_l_imm(JOIN_LOST, 0); a.bls16(nx)
        a.mov_b_imm(i, 'r0l'); a.bsr16('lj_try'); a.bra16('ls_out')                    # the moment went by (a slow pass): a later one
        a.label(near)
        a.push_l(0); a.mov_b_imm(i, 'r0l'); a.bsr16('lp_mine'); a.cmp_b_imm(2, 'r0l'); a.bne(own := uniq('lsm'))
        a.pop_l(0); a.bclr_abs(i, LPEND); a.mov_b_imm(i, 'r0l'); a.bsr16('lp_head1'); a.bra16('ls_out')      # its pad holds another sample now: not started
        a.label(own); a.mov_b_imm(i, 'r0l'); a.bsr16('lj_ready'); a.pop_l(0); a.mov_b_rr('r1l', 'r1l'); a.beq(on)
        a.mov_b_from_abs(LJLAY, 'r1l'); a.mov_b_imm(i, 'r0l'); a.cmp_b_imm(i + 1, 'r1l'); a.bne(plain); a.bsr16('lj_try'); a.bra16('ls_out')
        a.label(plain); a.bsr16('lp_join'); a.bra16('ls_out')
        a.label(on)
        a.bsr16('u2ms'); a.jsr('now_ms4'); a.add_l_rr(0, 4)              # er4 = start time
        a.btst_abs(0, LHAND); a.beq(spin); a.bsr16('lp_handa'); a.beq(spin)            # v2.38: room for it; too late for a loop that joins: another moment
        a.mov_b_from_abs(LJLAY, 'r1l'); a.cmp_b_imm(i + 1, 'r1l'); a.bne(spin); a.mov_b_imm(i, 'r0l'); a.bsr16('lj_try'); a.bra16('ls_out')
        a.label(spin)
        a.jsr('now_ms0'); a.sub_l(4, 0); a.bmi(spin)
        a.bclr_abs(i, LPEND); a.mov_b_from_abs(LJLAY, 'r1l'); a.cmp_b_imm(i + 1, 'r1l'); a.bne(uj := uniq('lsu'))
        a.mov_b_imm(i, 'r0l'); a.bsr16('lj_on'); a.bra(ud := uniq('lsd'))
        a.label(uj); a.mov_b_from_abs(LAYPAD + i, 'r0l'); a.extu_w(0); a.mov_b_imm(127, 'r1l'); a.jsr(PAD_NOTE_ON)
        a.mov_b_imm(i, 'r0l'); a.btst_abs(0, LHAND); a.bne(ud); a.bsr16('lp_twins')
        a.label(ud); a.btst_abs(0, LHAND); a.beq(hd := uniq('lsh')); a.mov_b_imm(MAX_LAYERS, 'r0l'); a.bsr16('lp_leave'); set_byte(LHAND, 0); a.label(hd)
        trace('N', lambda: a.mov_w_imm(i, 0))                    # layer i+1 note-on
        a.bsr16('lp_clock'); a.bra16('ls_out')                                         # one start per pass
        a.label(nx)
    a.label('ls_out')
    a.pop_l(4); a.bsr16('lp_next'); a.bsr16('lp_heads'); a.bra16('lp_levels')

    # v2.41: loops that start at the same place in the round (TOP) start together; one start per pass let only one of them in per round
    a.label('lp_twins')                                         # r0l = the loop that starts now
    a.push_l(4); a.mov_b_rr('r0l', 'r4l'); a.extu_w(0); a.extu_l(0); a.shll_l2(0); a.mov_l_imm(LAYPH, 1); a.add_l_rr(0, 1); a.mov_l_ind(1, 1); a.push_l(1)
    for j in range(MAX_LAYERS):
        nx = uniq('ltw')
        a.btst_abs(j, LPEND); a.beq16(nx); a.cmp_b_imm(j, 'r4l'); a.beq16(nx); a.mov_b_from_abs(LJLAY, 'r0l'); a.cmp_b_imm(j + 1, 'r0l'); a.beq16(nx)
        a.mov_l_ind(7, 1); a.mov_l_from_abs(LAYPH + 4 * j, 0); a.cmp_l_rr(1, 0); a.bne16(nx)
        a.mov_b_imm(j, 'r0l'); a.bsr16('lp_mine'); a.cmp_b_imm(2, 'r0l'); a.beq16(nx)
        a.mov_b_imm(j, 'r0l'); a.bsr16('lj_ready'); a.mov_b_rr('r1l', 'r1l'); a.bne16(nx)
        a.bclr_abs(j, LPEND); a.mov_b_from_abs(LAYPAD + j, 'r0l'); a.extu_w(0); a.mov_b_imm(127, 'r1l'); a.jsr(PAD_NOTE_ON); trace('N', lambda: a.mov_w_imm(j, 0))
        a.label(nx)
    a.pop_l(1); a.pop_l(4); a.rts()

    # ---- v2.28 join (see LJPH) ----
    def lj_pad(reg='r0l'): a.mov_b_rr(reg, 'r1l'); a.extu_w(1); a.extu_l(1); a.add_l_imm(LAYPAD, 1); a.mov_b_ld(1, 'r0l'); a.extu_w(0); a.extu_l(0)     # er0 = pad of loop reg
    def lj_bit(reg): a.mov_b_rr(reg, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('lp_masks', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0h'); a.inc_b('r0h')   # r0h = 1 << reg
    a.label('lj_ready')                                         # r0l = loop -> r1l: 0 = its first blocks are in RAM (and, if it joins, the right ones)
    a.push_l(2); a.mov_b_rr('r0l', 'r2l')
    lj_pad(); a.add_l_rr(0, 0); a.mov_l_imm(CUE_MASK, 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 1); a.mov_w_from_abs(CUE_DIRTY, 2 + 8); a.and_w_rr(2 + 8, 1); a.bne('ljr_no')
    a.inc_b('r2l'); a.mov_b_from_abs(LJLAY, 'r1l'); a.cmp_b_rr('r2l', 'r1l'); a.bne('ljr_ok')
    a.add_l_rr(0, 0); a.mov_l_from_abs(LJCUE, 2); a.push_l(0); a.add_l_imm(CUE_TAB, 0); a.mov_l_ind(0, 1); a.pop_l(0); a.cmp_l_rr(2, 1); a.bne('ljr_no')
    a.add_l_imm(CUE_LOADED, 0); a.mov_l_ind(0, 1); a.cmp_l_rr(2, 1); a.bne('ljr_no')
    a.label('ljr_ok'); a.mov_b_imm(0, 'r1l'); a.bra('ljr_x')
    a.label('ljr_no'); a.mov_b_imm(1, 'r1l')
    a.label('ljr_x'); a.pop_l(2); a.rts()

    a.label('lp_join')                                          # r0l = loop that waits (LPEND) while the clock runs: start it soon, in its middle
    a.btst_abs(0, LJOFF); a.bne('ljn_x'); a.btst_abs(0, LRUN); a.beq('ljn_x')
    a.mov_w_from_abs(LLEN_MS, 1); a.cmp_w_imm(JOIN_MIN_MS, 1); a.bcs('ljn_x')
    a.push_l(6); a.mov_b_rr('r0l', 'r6l'); a.mov_b_from_abs(LJLAY, 'r0l'); a.beq('ljn_go'); a.dec_b('r0l'); a.cmp_b_rr('r6l', 'r0l'); a.beq('ljn_go')
    a.bsr16('lp_head1')                                         # another one was about to: it waits for its start again
    a.label('ljn_go'); set_byte(LJTRY, 0); a.mov_b_rr('r6l', 'r0l'); a.pop_l(6); a.bra16('lj_try')
    a.label('ljn_x'); a.rts()

    a.label('lj_try')                                           # the next moment to start at, and the cue for it
    a.push_l(2); a.push_l(3); a.push_l(4); a.push_l(5); a.push_l(6); a.sub_l_imm(32, 7)
    a.mov_b_rr('r0l', 'r3l'); a.extu_w(3); a.extu_l(3); a.bsr16('lp_clock')
    a.mov_b_from_abs(LJTRY, 'r0l'); a.cmp_b_imm(len(JOIN_LEADS), 'r0l'); a.bcc16('ljt_no')
    a.mov_b_rr('r3l', 'r0l'); a.bsr16('lp_mine'); a.cmp_b_imm(2, 'r0l'); a.beq16('ljt_no')      # another bank or song by now
    a.mov_b_rr('r3l', 'r0l'); lj_pad(); a.mov_b_rr('r0l', 'r6h'); a.mov_b_from_abs(CUR_BANK, 'r6l')
    a.mov_w_rr(6, 0); a.mov_l_rr(7, 1); a.jsr(PAD_GET); a.mov_w_rr(0, 0); a.beq16('ljt_no')
    a.mov_b_rr('r3l', 'r3l'); a.bne('ljt_r'); a.mov_l_ld_disp(8, 7, 0); a.mov_l_st_disp(0, 0, 7); a.label('ljt_r')     # loop 1 may be a mix: its take starts at the loop point
    a.mov_l_rr(7, 0); a.bsr16('pad_units'); a.mov_l_rr(1, 4)    # er4 = its start
    a.mov_l_from_abs(LLEN, 1); a.cmp_l_rr(0, 1); a.bne16('ljt_no')                     # one whole loop only
    a.bsr16('lj_ph')
    a.mov_l_from_abs(LPHASE, 5); a.sub_l(1, 5); a.bcc('ljt_p'); a.mov_l_from_abs(LLEN, 0); a.add_l_rr(0, 5)
    a.label('ljt_p')                                            # er5 = where it would be by now
    a.bsr16('lp_rate'); a.mov_b_from_abs(LJTRY, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', LJTRY)
    a.extu_w(0); a.extu_l(0); a.add_l_rr(0, 0); a.mov_l_imm('lj_leads', 1); a.add_l_rr(0, 1); a.subs1(1); a.subs1(1); a.mov_w_ld(1, 0)
    a.mulxu_w(2, 0); a.shr32(0, 13); a.add_l_rr(0, 5)
    a.mov_w_imm(JOIN_TAIL_MS, 0); a.mulxu_w(2, 0); a.shr32(0, 13); a.add_l_rr(5, 0)
    a.mov_l_from_abs(LLEN, 1); a.cmp_l_rr(1, 0); a.bcc16('ljt_no')                     # so late that its start comes first
    a.bsr16('lj_ph'); a.mov_l_rr(1, 0); a.add_l_rr(5, 0)
    a.mov_l_from_abs(LLEN, 1); a.cmp_l_rr(1, 0); a.bcs('ljt_q'); a.sub_l(1, 0)
    a.label('ljt_q'); a.mov_l_to_abs(0, LJPH)
    a.mov_l_imm(LJENT, 1)                                       # the voice's entry: start in the middle, end, loop point = the real start, L-E
    a.mov_l_ld_disp(4, 7, 0); a.mov_l_st_disp(0, 4, 1); a.mov_l_ind(7, 0); a.mov_l_st_disp(0, 8, 1); a.mov_l_ld_disp(12, 7, 0)
    a.and_w_imm(0xF0FF, 0); a.or_b_imm(0x06, 'r0h'); a.mov_l_st_disp(0, 12, 1)
    a.push_l(1); a.mov_l_rr(4, 1); a.add_l_rr(5, 1); a.mov_w_disp(16, 7, 0); a.mov_w_rr(0, 8); a.mov_w_imm(0, 0); a.jsr(UNITS2POS); a.adds4(7)
    a.mov_w_from_abs(LJENT, 0); a.mov_w_from_abs(LJENT + 4, 1); a.cmp_w_rr(0, 1); a.beq('ljt_no')      # v2.38: start and end in one block = Roland plays a wrong one after it
    a.mov_b_rr('r3l', 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', LJLAY)
    lj_bit('r3l'); a.mov_b_from_abs(LHEAD, 'r0l'); a.or_b_rr('r0h', 'r0l'); a.mov_b_to_abs('r0l', LHEAD)
    a.mov_b_rr('r6h', 'r0l'); a.extu_w(0); a.mov_l_imm(LJENT, 1); a.jsr(PAD_CUE)
    a.mov_b_rr('r6h', 'r0l'); a.extu_w(0); a.extu_l(0); a.shll_l2(0); a.add_l_imm(CUE_TAB, 0); a.mov_l_ind(0, 1); a.mov_l_to_abs(1, LJCUE)
    a.bra('ljt_x')
    a.label('ljt_no'); a.mov_b_rr('r3l', 'r0l'); a.bsr16('lp_head1')                   # as before: it waits for its start
    a.label('ljt_x'); a.add_l_imm(32, 7); a.pop_l(6); a.pop_l(5); a.pop_l(4); a.pop_l(3); a.pop_l(2); a.rts()

    a.label('lj_ph')                                            # er3 = loop -> er1 = the phase its take starts at
    a.mov_l_rr(3, 0); a.bne('ljh_n'); a.mov_l_from_abs(LROT, 1); a.rts()
    a.label('ljh_n'); a.shll_l2(0); a.mov_l_imm(LAYPH, 1); a.add_l_rr(0, 1); a.mov_l_ind(1, 1); a.rts()

    a.label('lj_on')                                            # r0l = loop: start it now, in the middle
    a.push_l(4); a.push_l(5); a.push_l(6); a.sub_l_imm(16, 7)
    a.mov_b_rr('r0l', 'r6l'); lj_pad(); a.mov_l_rr(0, 4)
    a.shll_l2(0); a.shll_l2(0); a.add_l_rr(0, 0); a.mov_l_rr(0, 5); a.add_l_imm(PAD_TAB, 5)
    for k in (0, 4, 8, 12): a.mov_l_ld_disp(k, 5, 0); a.mov_l_st_disp(0, k, 7); a.mov_l_from_abs(LJENT + k, 0); a.mov_l_st_disp(0, k, 5)
    a.mov_w_rr(4, 0); a.mov_b_imm(127, 'r1l'); a.jsr(PAD_NOTE_ON)                      # the voice copies the 16 bytes at once
    for k in (0, 4, 8, 12): a.mov_l_ld_disp(k, 7, 0); a.mov_l_st_disp(0, k, 5)         # and the pad is as it was
    a.mov_w_imm(14, 0); a.mulxu_w(4, 0); a.mov_l_imm(PAD_STATE + 1, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l')
    a.btst_imm(1, 'r0l'); a.beq('ljo_no'); set_byte(LJLAY, 0); a.bra('ljo_x')
    a.label('ljo_no'); a.and_b_imm(0xFB, 'r0l'); a.mov_b_st('r0l', 1)                  # Roland put it off: take it back, it waits for its start
    lj_bit('r6l'); a.mov_b_from_abs(LPEND, 'r0l'); a.or_b_rr('r0h', 'r0l'); a.mov_b_to_abs('r0l', LPEND); a.mov_b_rr('r6l', 'r0l'); a.bsr16('lp_head1')
    a.label('ljo_x'); a.add_l_imm(16, 7); a.pop_l(6); a.pop_l(5); a.pop_l(4)
    trace('J', lambda: (a.mov_b_from_abs(LJTRY, 'r0l'), a.extu_w(0))); a.rts()

    a.label('lp_head1')                                         # r0l = loop: if its cue is not the real one, the real one
    a.push_l(6); a.mov_b_rr('r0l', 'r6l'); lj_bit('r6l'); a.mov_b_from_abs(LHEAD, 'r0l'); a.and_b_rr('r0l', 'r0h'); a.beq('lh1_x')
    a.xor_b_rr('r0h', 'r0l'); a.mov_b_to_abs('r0l', LHEAD)
    a.mov_b_from_abs(LJLAY, 'r0l'); a.dec_b('r0l'); a.cmp_b_rr('r6l', 'r0l'); a.bne('lh1_n'); set_byte(LJLAY, 0)
    a.label('lh1_n'); a.mov_b_rr('r6l', 'r0l'); a.bsr16('lp_cue')
    a.label('lh1_x'); a.pop_l(6); a.rts()

    a.label('lp_cue')                                           # r0l = loop: Roland loads the first two blocks of its pad again
    a.push_l(6); a.sub_l_imm(32, 7); lj_pad(); a.mov_b_rr('r0l', 'r6h'); a.mov_b_from_abs(CUR_BANK, 'r6l')
    a.mov_w_rr(6, 0); a.mov_l_rr(7, 1); a.jsr(PAD_GET); a.mov_w_rr(0, 0); a.beq('lcu_x')
    a.mov_b_rr('r6h', 'r0l'); a.extu_w(0); a.mov_l_rr(7, 1); a.jsr(PAD_CUE)
    a.label('lcu_x'); a.add_l_imm(32, 7); a.pop_l(6); a.rts()

    a.label('lp_hdnow')                                         # all pads are off: every cue back at once
    for i in range(MAX_LAYERS): a.mov_b_imm(i, 'r0l'); a.bsr16('lp_head1')
    a.rts()

    a.label('lp_heads')                                         # every pass: a loop that joined has left its first two blocks -> the real cue
    a.mov_b_from_abs(LHEAD, 'r0l'); a.bne('lhs_go'); a.rts()
    a.label('lhs_go'); a.push_l(4); a.push_l(5); a.push_l(6)
    for i in range(MAX_LAYERS):
        nx, cue = uniq('lhn'), uniq('lhc')
        a.btst_abs(i, LHEAD); a.beq16(nx); a.mov_b_from_abs(LJLAY, 'r0l'); a.cmp_b_imm(i + 1, 'r0l'); a.beq16(nx)
        a.mov_b_from_abs(LAYPAD + i, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 6)
        a.mov_l_imm(V_OF_PAD, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r4l'); a.cmp_b_imm(4, 'r4l'); a.bcc16(cue)
        a.extu_w(4); a.extu_l(4); a.mov_l_imm(V_OWNER, 1); a.add_l_rr(4, 1); a.mov_b_ld(1, 'r0h'); a.add_b_imm(0x10, 'r0l'); a.cmp_b_rr('r0h', 'r0l'); a.bne16(cue)
        a.mov_l_imm('lp_masks', 1); a.add_l_rr(4, 1); a.mov_b_ld(1, 'r0h'); a.inc_b('r0h'); a.mov_b_from_abs(CH_PLAY, 'r0l'); a.and_b_rr('r0h', 'r0l'); a.beq16(nx)
        a.mov_w_imm(0x30, 0); a.mulxu_w(4, 0); a.add_l_imm(CH_STATE, 0); a.add_w_imm(0x4C, 6)
        for k in (0, 0x10, 0x18, 0x20, 0x28): a.mov_w_disp(k, 0, 1); a.cmp_w_rr(6, 1); a.beq16(nx)      # play pointer, 4 ring blocks
        a.label(cue); a.mov_b_imm(i, 'r0l'); a.bsr16('lp_head1')
        a.label(nx)
    a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()
    a.label('lp_away')                                          # v2.30, every pass on another screen (lp_sched does not run there): the same, and a loop that was about to join waits for its start
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.beq('lpa_no'); a.btst_abs(0, LOOPTAKE); a.beq('lpa_go')
    a.label('lpa_no'); a.rts()
    a.label('lpa_go'); a.push_l(1); a.push_l(2); a.push_l(3)
    for i in range(MAX_LAYERS):
        nx, own = uniq('lpan'), uniq('lpao')
        a.btst_abs(i, LHEAD); a.beq(nx); a.mov_b_imm(i, 'r0l'); a.bsr16('lp_mine'); a.cmp_b_imm(2, 'r0l'); a.bne(own)
        a.bclr_abs(i, LHEAD); a.mov_b_from_abs(LJLAY, 'r0l'); a.cmp_b_imm(i + 1, 'r0l'); a.bne(nx); set_byte(LJLAY, 0); a.bra(nx)       # another bank or song: loading it cued its pads
        a.label(own); a.mov_b_from_abs(LJLAY, 'r0l'); a.cmp_b_imm(i + 1, 'r0l'); a.bne(nx); a.mov_b_imm(i, 'r0l'); a.bsr16('lp_head1'); a.label(nx)
    a.bsr16('lp_heads'); a.pop_l(3); a.pop_l(2); a.pop_l(1); a.rts()
    a.align2(); a.label('lj_leads'); a.raw(b''.join(v.to_bytes(2, 'big') for v in JOIN_LEADS))

    a.label('lp_idle')                                          # screen 5 idle
    a.bsr16('lp_clock'); a.bsr16('lp_sched'); a.bsr16('cnt_tick')
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LOOP, 'r0l'); a.beq('li_here'); a.cmp_b_imm(P_LSET, 'r0l'); a.beq('li_here'); set_byte(LMIXQ, 0); a.btst_abs(0, LTOPW); a.beq('li_ntw'); a.mov_b_to_abs('r0l', LTOPW)
    a.label('li_ntw'); a.bra16('lp_drop')
    a.label('li_here')
    a.mov_b_from_abs(LMIXQ, 'r0l'); a.beq('li_nq'); a.mov_b_from_abs(LHAND, 'r0l'); a.mov_b_from_abs(LPEND, 'r0h'); a.or_b_rr('r0h', 'r0l'); a.bne('li_nq')
    set_byte(LMIXQ, 0); set_byte(LMSG, 0); a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_PLAY, 'r0l'); a.beq16('lpp_go')
    a.label('li_nq'); a.btst_abs(0, LTOPW); a.beq('li_ntp'); a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_PLAY, 'r0l'); a.bne('li_ntp')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(MAX_LAYERS, 'r0l'); a.bcs('li_tpg')      # (a mix needs every loop to sound: else the next round)
    a.mov_b_from_abs(LHAND, 'r0l'); a.mov_b_from_abs(LPEND, 'r0h'); a.or_b_rr('r0h', 'r0l'); a.bne('li_ntp')
    a.label('li_tpg'); a.mov_w_imm(TOP_LEAD_MS, 0); a.bsr16('lp_totop'); a.bhi('li_ntp')
    set_byte(LTOPW, 2); a.bra16('lpp_go')
    a.label('li_ntp'); a.btst_abs(0, LRUN); a.beq('li_out'); a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LOOP, 'r0l'); a.bne('li_out')
    since(LDRAW_T); a.cmp_l_imm(LP_FRAME_MS, 0); a.bcs('li_out')
    a.bra16('lp_draw')
    a.label('li_out'); a.rts()

    a.label('cnt_ms')                                           # er0 = ms from beat 0 to beat CNK (60 s at most); uses er1
    a.mov_w_from_abs(CNK, 0); a.mov_w_imm(60000, 1); a.mulxu_w(1, 0); a.mov_b_from_abs(LBPM, 'r1l'); a.extu_w(1); a.divxu_w(1, 0); a.extu_l(0); a.rts()
    a.label('cnt_go')                                           # the button, loop 1, CLICK on: a bar of clicks first
    a.jsr(CLK_LEVEL); a.mov_w_imm(CNT_BEATS, 0); a.mov_w_to_abs(0, CNK); a.bsr16('cnt_ms'); a.push_l(0)
    a.jsr('now_ms0'); a.add_l_imm(50, 0); a.mov_l_to_abs(0, CNT0); a.pop_l(1); a.add_l_rr(1, 0); a.mov_l_to_abs(0, CNT1)
    a.sub_l(0, 0); a.mov_w_to_abs(0, CNK); set_byte(CNTST, 1); set_byte(PAGE, P_LOOP); a.bra16('lp_redraw')
    a.label('cnt_stop'); set_byte(CNTST, 0); a.bra16('lp_redraw')
    a.label('cnt_off'); set_byte(CNTST, 0); a.rts()
    a.label('cnt_tick')                                         # every idle pass on our screen
    a.mov_b_from_abs(CNTST, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.beq('cnt_on'); a.rts()
    a.label('cnt_on'); a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LOOP, 'r0l'); a.bne16('cnt_off'); a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_EMPTY, 'r0l'); a.bne16('cnt_off')
    a.mov_w_from_abs(CNK, 0); a.cmp_w_imm(CNT_BEATS, 0); a.bcc('cnt_take')
    a.push_l(4); a.bsr16('cnt_ms'); a.mov_l_from_abs(CNT0, 4); a.add_l_rr(0, 4); a.bsr16('cnt_beat'); a.pop_l(4); a.mov_b_rr('r0l', 'r0l'); a.beq('cnt_x')
    a.cmp_b_imm(2, 'r0l'); a.beq16('cnt_stop'); a.bra16('lp_redraw')
    a.label('cnt_x'); a.rts()
    a.label('cnt_take')                                         # after the 4th click: the take starts a little before the "1"
    a.jsr('now_ms0'); a.mov_l_from_abs(CNT1, 1); a.sub_l(1, 0); a.add_l_imm(TOP_LEAD_MS, 0); a.bmi('cnt_x'); a.cmp_l_imm(TOP_LEAD_MS + CNT_LATE, 0); a.bcc16('cnt_stop')
    set_byte(CNTST, 2); a.mov_b_imm(0, 'r0l'); a.bsr16('lp_take'); a.btst_abs(0, LOOPTAKE); a.beq16('cnt_off'); a.rts()
    a.label('cnt_beat')                                         # er4 = when: r0l = 0 not yet, 1 clicked, CNK is the next one; 2 = long past (no click, CNK is the next one)
    a.jsr('now_ms0'); a.sub_l(4, 0); a.add_l_imm(CNT_SPIN, 0); a.bpl('cnb_near'); a.mov_b_imm(0, 'r0l'); a.rts()
    a.label('cnb_near'); a.mov_w_from_abs(CNK, 1); a.inc_w1(1); a.mov_w_to_abs(1, CNK); a.cmp_l_imm(CNT_SPIN + CNT_LATE, 0); a.bcs('cnb_spin'); a.mov_b_imm(2, 'r0l'); a.rts()
    a.label('cnb_spin'); a.jsr('now_ms0'); a.sub_l(4, 0); a.bmi('cnb_spin')
    a.mov_w_from_abs(CNK, 0); a.and_b_imm(3, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne('cnb_lo'); a.jsr(CLK_HI); a.bra('cnb_1')
    a.label('cnb_lo'); a.jsr(CLK_LO)
    a.label('cnb_1'); a.mov_b_imm(1, 'r0l'); a.rts()
    a.label('cnt_lead')                                         # the take runs (Roland armed it just now): how far is the "1"?
    a.mov_b_from_abs(CNTST, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne16('cnl_x'); set_byte(CNTST, 0); a.bclr_abs(0, SIG_STAT); a.bclr_abs(2, SIG_WAIT_LO)      # (as an overdub: no waiting for a signal)
    a.mov_l_from_abs(CNT1, 0); a.mov_l_from_abs(REC_T0, 1); a.sub_l(1, 0); a.bmi('cnl_x'); a.cmp_l_imm(TOP_MAX_MS, 0); a.bcc('cnl_x')      # too late: from here on, as without a count-in
    a.push_l(2); a.push_w(0); a.bsr16('lp_rate'); a.pop_w(0); a.mulxu_w(2, 0); a.shr32(0, 13); a.pop_l(2); a.cmp_l_imm(BL_X, 0); a.bcs('cnl_x')
    a.mov_l_to_abs(0, LLEAD); a.mov_l_from_abs(CNT1, 0); a.mov_l_to_abs(0, REC_T0)
    a.label('cnl_x'); a.rts()
    a.label('rec_since')                                        # er0 = ms since REC_T0, 0 before it (count-in: it is the "1")
    since(REC_T0); a.bpl('rsn_x'); a.sub_l(0, 0)
    a.label('rsn_x'); a.rts()
    a.label('rec_click')                                        # COUNT+REC: the clicks go on while loop 1 records (by bars: to its last beat)
    a.mov_b_from_abs(LCLICK, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('rck_x')
    a.mov_w_from_abs(CNK, 0); a.mov_b_from_abs(LBPM, 'r1l'); a.extu_w(1); a.cmp_w_rr(1, 0); a.bcc('rck_x')      # 60 s
    a.mov_l_from_abs(LTGT, 1); a.beq('rck_go'); a.mov_b_from_abs(LBARN, 'r1l'); a.extu_w(1); a.add_w_rr(1, 1); a.add_w_rr(1, 1); a.cmp_w_rr(1, 0); a.bcc('rck_x')
    a.label('rck_go'); a.push_l(4); a.bsr16('cnt_ms'); a.mov_l_from_abs(REC_T0, 4); a.add_l_rr(0, 4); a.bsr16('cnt_beat'); a.mov_b_rr('r0l', 'r0l'); a.beq('rck_no')
    a.jsr('now_ms0'); a.sub_l_imm(LP_FRAME_MS, 0); a.mov_l_to_abs(0, LAST_DRAW); a.bra('rck_p')             # draw right after a click,
    a.label('rck_no'); a.jsr('now_ms0'); a.sub_l(4, 0); a.add_l_imm(CNT_QUIET, 0); a.bmi('rck_p'); a.jsr('now_ms0'); a.mov_l_to_abs(0, LAST_DRAW)      # never right before one: it would come late
    a.label('rck_p'); a.pop_l(4)
    a.label('rck_x'); a.rts()

    a.label('lp_target')                                        # the take starts: is it a loop 1 by bars, and how long?
    a.sub_l(0, 0); a.mov_l_to_abs(0, LTGT); a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_REC1, 'r0l'); a.bne('ltg_x')
    a.mov_b_from_abs(LSYNC, 'r0l'); a.beq('ltg_x'); a.mov_b_from_abs(LBARS, 'r0l'); a.mov_b_to_abs('r0l', LBARN); a.bra('ltg_go')
    a.label('ltg_x'); a.rts()
    a.label('ltg_go')                                           # LBARN bars: units = bars * 1875 * (units per ms << 13) / (64 * BPM), ms = bars * 240000 / BPM
    a.push_l(2); a.bsr16('lp_rate')
    a.mov_b_from_abs(LBARN, 'r0l'); a.extu_w(0); a.mov_w_imm(1875, 1); a.mulxu_w(1, 0); a.push_w(0); a.mulxu_w(2, 0)
    a.mov_b_from_abs(LBPM, 'r1l'); a.extu_w(1); a.extu_l(1)
    for _ in range(5): a.add_l_rr(1, 1)
    a.add_l_rr(1, 0); a.add_l_rr(1, 1); a.mov_l_rr(0, 2)        # + half the divisor
    a.mov_w_rr(8, 0); a.extu_l(0); a.divxu_w(1, 0); a.push_w(0); a.mov_w_rr(2, 0); a.divxu_w(1, 0); a.pop_w(1); a.mov_w_rr(1, 8); a.mov_l_to_abs(0, LTGT)
    a.pop_w(0); a.mov_w_imm(128, 1); a.mulxu_w(1, 0); a.mov_b_from_abs(LBPM, 'r1l'); a.extu_w(1); a.extu_l(1)
    a.mov_l_rr(1, 2); a.shlr_l(2); a.add_l_rr(2, 0); a.divxu_w(1, 0); a.extu_l(0); a.mov_l_to_abs(0, LTGMS)
    a.pop_l(2); a.rts()

    a.label('lp_totop')                                         # r0 = ms -> er0 = units to the top of the loop; HI: it is further away than that
    a.push_l(2); a.push_w(0); a.bsr16('lp_rate'); a.pop_w(0); a.mulxu_w(2, 0); a.shr32(0, 13); a.mov_l_rr(0, 1)
    a.mov_l_from_abs(LLEN, 0); a.mov_l_from_abs(LPHASE, 2); a.sub_l(2, 0); a.pop_l(2); a.cmp_l_rr(1, 0); a.rts()

    a.label('lp_redraw')                                        # after a state change
    a.mov_b_from_abs(PAGE, 'r0l'); a.cmp_b_imm(P_LOOP, 'r0l'); a.bne('lrd_x')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCREEN, 0); a.beq16('lp_draw')
    a.cmp_w_imm(SCR_RECORD, 0); a.beq16('lp_draw')
    a.label('lrd_x'); a.rts()

    a.label('lp_end_take')                                      # the user's sampling settings back, take over
    for k, s in enumerate(SETS): a.mov_b_from_abs(LSAVE + k, 'r0l'); a.mov_b_to_abs('r0l', s)
    a.btst_abs(0, LMIXT); a.beq('let_nm'); a.mov_b_imm(0, 'r0l'); a.bsr16('mx_bus'); a.bclr_abs(0, LMIXT)
    a.label('let_nm'); set_byte(LOOPTAKE, 0); a.rts()

    # r0l = 0: first layer, 1: overdub. Records into the first free pad.
    a.label('lp_take')
    a.push_l(6); a.bclr_abs(0, LCLOSED); a.bclr_abs(0, LXT); a.push_l(0); a.sub_l(0, 0); a.mov_w_to_abs(0, LXMS); a.mov_l_to_abs(0, LLEAD); a.mov_w_to_abs(0, CNK); a.pop_l(0)
    a.mov_b_rr('r0l', 'r6l')
    a.jsr(FIRST_FREE_PAD); a.cmp_w_imm(0xFFFF, 0); a.bne('lt_pad')
    a.bsr16('lp_drop'); a.jsr(FIRST_FREE_PAD); a.cmp_w_imm(0xFFFF, 0); a.bne('lt_pad')       # the undone loops make room
    a.bsr16('lp_snapdrop'); a.jsr(FIRST_FREE_PAD); a.cmp_w_imm(0xFFFF, 0); a.bne('lt_pad')   # then the loops from before the last mix
    trace('A', lambda: a.mov_w_imm(0xFFFF, 0))
    set_byte(LMSG, 1); a.bsr16('lp_redraw'); a.bra16('lt_out')
    a.label('lt_pad')
    a.mov_b_rr('r0l', 'r6h')
    trace('A', lambda: (a.mov_b_rr('r6l', 'r0l'), a.extu_w(0)))
    for k, s in enumerate(SETS): a.mov_b_from_abs(s, 'r0l'); a.mov_b_to_abs('r0l', LSAVE + k)
    set_byte(PAD_PLAY_SET, 1); set_byte(LOOP_SET, 1); set_byte(AUTO_TRIM_SET, 0); set_byte(AUTO_DIV_SET, 0)
    a.mov_b_from_abs(CNTST, 'r0l'); a.beq('lt_ncn'); set_byte(TRIG_MODE, 0); a.label('lt_ncn')      # counted in: no waiting for a signal
    a.mov_b_imm(LS_REC1, 'r0l'); a.mov_b_rr('r6l', 'r6l'); a.beq('lt_st')
    set_byte(TRIG_MODE, 0); a.mov_b_imm(LS_DUB, 'r0l')          # overdubs start at once
    a.label('lt_st'); a.mov_b_to_abs('r0l', LSTATE)
    set_byte(LOOPTAKE, 1); set_byte(PAGE, P_LOOP)
    a.mov_b_rr('r6h', 'r0l'); a.bsr16('start_rec')
    a.mov_b_from_abs(MSTATE, 'r0l'); a.cmp_b_imm(MS_REC, 'r0l'); a.beq('lt_out')
    a.bsr16('lp_end_take'); a.bsr16('lp_drop'); a.bsr16('lp_snapdrop'); set_byte(LMSG, 4)                   # no room on the disk
    a.mov_b_imm(LS_EMPTY, 'r0l'); a.mov_b_rr('r6l', 'r6l'); a.beq('lt_back'); a.mov_b_imm(LS_PLAY, 'r0l')
    a.label('lt_back'); a.mov_b_to_abs('r0l', LSTATE); a.bsr16('lp_redraw')
    a.label('lt_out')
    a.pop_l(6); a.rts()

    # PAD SAMPLING / footswitch pressed
    a.label('lp_press')
    a.push_l(0); a.jsr('now_ms0'); a.mov_l_to_abs(0, LV_T0); a.pop_l(0)   # trace ms count from here
    trace_b('R', LSTATE)
    a.btst_abs(0, LOOPTAKE); a.beq('lv_pnq')
    trace('Q', lambda: a.mov_w_from_abs(REC_MS + 2, 0))         # a press during a take: its record ms so far
    a.label('lv_pnq')
    set_byte(LMSG, 0); set_byte(MSG, 0); set_byte(LPRESSED, 1)
    a.mov_b_from_abs(LSTATE, 'r0l'); a.mov_b_to_abs('r0l', LST_AT_PRESS)
    since(LPRESS_T); a.jsr('now_ms1'); a.mov_l_to_abs(1, LPRESS_T)
    a.bra('lpp_single')                                         # v1.9: taps only (EXIT / LEFT / DOWN do the rest)
    a.cmp_l_imm(DTAP_MS, 0); a.bcc('lpp_single')
    a.mov_b_from_abs(LSTATE, 'r0l')                             # double tap
    a.cmp_b_imm(LS_DUB, 'r0l'); a.beq16('lp_stop_all'); a.cmp_b_imm(LS_PLAY, 'r0l'); a.beq16('lp_stop_all')
    a.cmp_b_imm(LS_REC1, 'r0l'); a.bne('lpp_single')
    a.bsr16('lp_cancel'); a.bra16('lp_redraw')
    a.label('lpp_single')
    a.mov_b_from_abs(LSTATE, 'r0l')
    a.cmp_b_imm(LS_EMPTY, 'r0l'); a.bne('lpp_n0'); a.mov_b_from_abs(CNTST, 'r0l'); a.bne16('cnt_stop')      # v2.48: a second tap takes the count-in back
    a.mov_b_from_abs(LCLICK, 'r0l'); a.bne16('cnt_go'); a.mov_b_imm(0, 'r0l'); a.bra16('lp_take')
    a.label('lpp_n0')
    a.cmp_b_imm(LS_REC1, 'r0l'); a.bne16('lpp_n1')
    a.mov_l_from_abs(LTGT, 0); a.beq('lpp_r1'); a.btst_abs(2, SIG_WAIT_LO); a.bne('lpp_r1')
    a.bsr16('rec_since'); a.mov_b_from_abs(LBARN, 'r1l'); a.extu_w(1); a.mulxu_w(1, 0); a.mov_l_from_abs(LTGMS, 1); a.push_l(1); a.shlr_l(1); a.add_l_rr(1, 0); a.pop_l(1)
    a.divxu_w(1, 0); a.mov_b_rr('r0l', 'r0l'); a.bne('lpp_r0'); a.mov_b_imm(1, 'r0l')      # by bars: the bar line next to the tap is the end
    a.label('lpp_r0'); a.mov_b_from_abs(LBARN, 'r1l'); a.cmp_b_rr('r1l', 'r0l'); a.bcc('lpp_rx'); a.mov_b_to_abs('r0l', LBARN); a.bsr16('ltg_go')
    a.label('lpp_rx'); a.bra16('lp_redraw')
    a.label('lpp_r1')
    set_byte(LSTATE, LS_BUSY); trace('S', lambda: a.mov_w_imm(1, 0)); a.bsr16('lp_redraw')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LCLOSE); set_byte(LCLOSED, 1)                # v2.28: the loop's time counts from here
    a.btst_abs(2, SIG_WAIT_LO); a.bne('lpp_r2'); set_byte(LXT, 1); a.rts()      # v2.42: ri_rec1 stops the take when there is enough for the blend
    a.label('lpp_r2')
    a.mov_w_imm(EV_STOCK_FINISH, 0); a.jmp(STOCK_SCR22)         # closes the loop: stock stops the take -> 0x23
    a.label('lpp_n1')
    a.cmp_b_imm(LS_STOP, 'r0l'); a.beq('lpp_ply')                # v2.12: stopped = all loops start, the next one records in sync
    a.cmp_b_imm(LS_PLAY, 'r0l'); a.bne16('lpp_n3')
    a.label('lpp_ply')
    a.bsr16('lp_same'); a.beq('lpp_own'); a.rts()
    a.label('lpp_own')
    a.btst_abs(0, LTOPW); a.beq('lpp_ntw'); set_byte(LTOPW, 0); a.bra16('lp_redraw')      # it waited for the top: a second tap = no take
    a.label('lpp_ntw')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(MAX_LAYERS, 'r0l'); a.bcs('lpp_dub')
    a.mov_b_from_abs(LMUTE, 'r0l'); a.cmp_b_imm((1 << MAX_LAYERS) - 1, 'r0l'); a.bne('lpp_dub'); set_byte(LMSG, 7); a.bra16('lp_redraw')     # nothing to mix
    a.label('lpp_dub')
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_STOP, 'r0l'); a.bne('lpp_dgo')
    a.bsr16('lp_restart'); a.bsr16('lp_sched')                  # the clock runs before the take asks for its phase
    a.label('lpp_dgo')
    set_byte(LTOPW, 0); a.mov_b_from_abs(LTOP, 'r0l'); a.beq('lpp_tap'); set_byte(LTOPW, 1); a.bra16('lp_redraw')
    a.label('lpp_tap')
    a.mov_b_from_abs(LHAND, 'r0l'); a.bne('lpp_q'); a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(MAX_LAYERS, 'r0l'); a.bcs('lpp_go')
    a.mov_b_from_abs(LPEND, 'r0l'); a.beq('lpp_go')             # a mix needs every loop to sound
    a.label('lpp_q'); set_byte(LMIXQ, 1); set_byte(LMSG, 8); a.bra16('lp_redraw')
    a.label('lpp_go')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(MAX_LAYERS, 'r0l'); a.bcs('lpp_gd'); a.bset_abs(0, LMIXT)
    a.label('lpp_gd'); a.mov_b_imm(1, 'r0l'); a.bsr16('lp_take')
    a.btst_abs(0, LOOPTAKE); a.bne16('lpp_n3'); a.bclr_abs(0, LMIXT)
    a.label('lpp_n3'); a.rts()

    # released: a hold (>= HOLD_MS) undoes the last layer, or clears all if it was stopped
    a.label('lp_release')
    a.btst_abs(0, LPRESSED); a.bne('lr_go'); a.rts()
    a.label('lr_go')
    set_byte(LPRESSED, 0); a.rts()                              # v1.9: no hold actions on PAD SAMPLING
    since(LPRESS_T); a.cmp_l_imm(HOLD_MS, 0); a.bcc('lr_hold'); a.rts()
    a.label('lr_hold')
    trace_b('H', LST_AT_PRESS)
    a.mov_b_from_abs(LST_AT_PRESS, 'r0l')
    a.cmp_b_imm(LS_STOP, 'r0l'); a.beq16('lp_clear')
    a.cmp_b_imm(LS_PLAY, 'r0l'); a.beq('lr_undo')
    a.cmp_b_imm(LS_EMPTY, 'r0l'); a.bne('lr_x')
    a.bsr16('lp_cancel'); a.bra16('lp_redraw')                  # from READY: drop the take the press started
    a.label('lr_undo')
    a.bsr16('lp_cancel'); a.bsr16('lp_undo'); a.bra16('lp_redraw')
    a.label('lr_x'); a.rts()

    # cancel the looper take that is recording (screen 0x22): leave without keeping, free its wave later
    a.label('lp_cancel')
    a.btst_abs(0, LOOPTAKE); a.beq('lk_x')
    a.mov_w_from_abs(CUR_SCREEN, 0); a.cmp_w_imm(SCR_RECORD, 0); a.bne('lk_x')
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_DUB, 'r0l'); a.beq('lk_dub')
    a.cmp_b_imm(LS_REC1, 'r0l'); a.bne('lk_x')
    set_byte(LSTATE, LS_EMPTY); a.bra('lk_go')
    a.label('lk_dub'); set_byte(LSTATE, LS_PLAY)
    a.label('lk_go')
    trace_b('C', LSTATE)
    set_byte(LP_DISCARD, 1); set_byte(MSTATE, MS_IDLE)
    a.bsr16('lp_end_take')
    a.bsr16('lp_go5')
    a.label('lk_x'); a.rts()

    a.label('lp_go5')                                           # back to screen 5: unlock first (stock 0x13FC8A
    a.jsr(SMPL_UNLOCK)                                          # does the same), or the jump is ignored
    a.mov_w_imm(SCREEN, 0); a.jsr(GOTO_SCREEN)
    trace('G', lambda: None)
    a.rts()

    a.label('lp_stop_all')
    trace_b('X', NLAYER)
    a.bsr16('lp_cancel')
    a.jsr(ALL_PADS_OFF); set_byte(LRUN, 0); set_byte(LPEND, 0); a.bsr16('lp_unq'); a.bsr16('lp_hdnow')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.beq('lsa_e')
    set_byte(LSTATE, LS_STOP); a.bra16('lp_redraw')
    a.label('lsa_e'); set_byte(LSTATE, LS_EMPTY); a.bra16('lp_redraw')

    a.label('lp_restart')                                       # all layers from the top
    a.jsr(ALL_PADS_OFF); set_byte(LRUN, 0); a.bsr16('lp_unq'); a.bsr16('lp_hdnow')
    a.push_l(4); a.push_l(5); a.jsr('now_ms0'); a.mov_l_rr(0, 5)                       # all of them ready in RAM (0.4 s at most), or loop 1 comes late
    a.label('lrs_w'); a.mov_b_from_abs(NLAYER, 'r4l')
    a.label('lrs_l'); a.dec_b('r4l'); a.bmi('lrs_ok'); a.mov_b_rr('r4l', 'r0l'); a.bsr16('lj_ready'); a.mov_b_rr('r1l', 'r1l'); a.beq('lrs_l')
    a.jsr('now_ms0'); a.sub_l(5, 0); a.cmp_l_imm(400, 0); a.bcc('lrs_ok'); a.jsr(DISK_SERVICE); a.bra('lrs_w')
    a.label('lrs_ok'); a.pop_l(5); a.pop_l(4)
    layer_idx(NLAYER, 'r0l', 'lp_masks'); a.mov_b_to_abs('r0l', LPEND); a.mov_b_to_abs('r0l', LJQ)         # v2.41: what does not start at the top joins in its middle
    set_byte(LSTATE, LS_PLAY); a.bra16('lp_redraw')

    a.label('lp_mute')                                          # r0l = loop 0-3: mute / unmute, heard at once
    a.mov_b_from_abs(NLAYER, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.bcc16('lm_out')
    for i in range(MAX_LAYERS):
        nx, on = uniq('lm'), uniq('lmo')
        a.cmp_b_imm(i, 'r0l'); a.bne16(nx)
        a.btst_abs(i, LMUTE); a.bne(on)
        a.bset_abs(i, LMUTE); a.bra16('lm_draw')
        a.label(on); a.bclr_abs(i, LMUTE); a.bra16('lm_draw')
        a.label(nx)
    a.label('lm_draw'); a.bsr16('lp_levels'); a.bra16('lp_redraw')
    a.label('lm_out'); a.rts()

    a.label('lp_levels')                                        # fader / mute of every loop -> its voice, if it changed
    a.btst_abs(0, LRUN); a.bne('lvl_go'); a.rts()
    a.label('lvl_go')
    a.push_l(5); a.push_l(6)
    set_byte(LMAGAIN, 0); since(LMSENT); a.cmp_l_imm(LMUTE_MS, 0); a.bcs('lvl_all')
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LMSENT); set_byte(LMAGAIN, 1)              # this pass sends every mute again
    a.label('lvl_all')
    for i in range(MAX_LAYERS):
        nx, live, go = uniq('lvn'), uniq('lvv'), uniq('lvg')
        a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(i, 'r0l'); a.bls16('lvl_out')
        a.mov_b_from_abs(ADC_TAB + i, 'r0l'); a.shlr_b('r0l')    # fader 0-127
        a.btst_abs(i, LFLIVE); a.bne(live)
        a.mov_b_imm(0x80, 'r6l')
        a.mov_b_from_abs(LFREF + i, 'r0h'); a.mov_b_rr('r0l', 'r1l'); a.sub_b_rr('r0h', 'r1l')
        a.add_b_imm(3, 'r1l'); a.cmp_b_imm(7, 'r1l'); a.bcs(go)  # not moved yet (+-3): full level
        a.bset_abs(i, LFLIVE)
        a.label(live)
        a.mov_b_rr('r0l', 'r6l'); a.beq(go); a.inc_b('r6l')      # 0 = off, 127 = full
        a.label(go)
        a.mov_b_from_abs(LGAIN + i, 'r0l'); a.mulxu_b('r0l', 6); a.add_w_imm(64, 6); a.shll_w(6); a.mov_b_rr('r6h', 'r6l')      # x the decay
        a.mov_b_to_abs('r6l', LLVL + i)
        a.btst_abs(i, LMUTE); a.beq(nx); a.mov_b_imm(0, 'r6l')
        a.label(nx)
        a.mov_b_from_abs(LAYPAD + i, 'r0l'); a.bsr16('lp_voice')
    a.label('lvl_out'); a.pop_l(6); a.pop_l(5); a.rts()

    a.label('lp_gains')                                         # LGAIN of every loop = the product of what the loops made after it took off
    a.push_l(4); a.mov_w_imm(0x8000, 4)
    for i in range(MAX_LAYERS - 1, -1, -1):
        nx = uniq('lgn')
        a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(i, 'r0l'); a.bls(nx)
        a.mov_w_rr(4, 0); a.add_w_imm(128, 0); a.mov_b_rr('r0h', 'r0l'); a.mov_b_from_abs(LBASE + i, 'r1l'); a.mulxu_b('r1l', 0); a.add_w_imm(64, 0); a.shll_w(0)
        a.mov_b_to_abs('r0h', LGAIN + i)
        a.mov_b_from_abs(LDSTP + i, 'r1l'); a.mov_b_imm(10, 'r0l'); a.sub_b_rr('r1l', 'r0l'); a.extu_w(0)
        a.mulxu_w(0, 4); a.mov_w_imm(10, 0); a.divxu_w(0, 4)
        a.label(nx)
    a.pop_l(4); a.rts()

    a.label('lp_dial')                                          # VALUE dial on the LOOP page (r0 = turn): the decay for the next overdubs
    a.mov_b_from_abs(LDEC, 'r1l'); a.mov_w_rr(0, 0); a.bpl('ldi_up')
    a.mov_b_rr('r1l', 'r1l'); a.beq('ldi_x'); a.dec_b('r1l'); a.bra('ldi_set')
    a.label('ldi_up'); a.cmp_b_imm(LDEC_MAX, 'r1l'); a.bcc('ldi_x'); a.inc_b('r1l')
    a.label('ldi_set'); a.mov_b_to_abs('r1l', LDEC); a.bsr16('lp_redraw')
    a.label('ldi_x'); a.jmp('done')

    a.label('lp_voice')                                         # r0l = pad, r6l = level 0-0x80 for the voice that plays it
    a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 5); a.mov_l_imm(V_OF_PAD, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l')
    a.cmp_b_imm(4, 'r0l'); a.bcc16('lpv_x')
    a.mov_l_imm(V_OWNER, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r1l')
    a.add_b_imm(0x10, 'r5l'); a.cmp_b_rr('r5l', 'r1l'); a.bne16('lpv_x')          # the voice went to something else
    a.mov_l_rr(0, 5)                                            # er5 = voice
    a.shll_l2(0); a.mov_l_imm(V_CB, 1); a.add_l_rr(0, 1); a.mov_l_ind(1, 0)
    a.cmp_l_imm(V_CB_NONE, 0); a.bne16('lpv_x')                   # fading out: Roland's
    a.mov_l_imm(V_MULT, 1); a.add_l_rr(5, 1); a.mov_b_ld(1, 'r0l'); a.cmp_b_rr('r6l', 'r0l'); a.bne('lpv_set')
    a.mov_b_rr('r6l', 'r6l'); a.bne16('lpv_x'); a.btst_abs(0, LMAGAIN); a.beq16('lpv_x')                       # muted already: once more now and then
    a.push_l(1); a.mov_l_imm(V_EFF, 1); a.add_l_rr(5, 1); a.mov_b_ld(1, 'r1l'); a.bne('lpv_slip')
    a.mov_w_imm(MIX_STEP, 0); a.mulxu_w(5, 0); a.add_l_imm(MIX_LEVEL, 0); a.mov_w_ld(0, 0); a.beq('lpv_ok')
    a.label('lpv_slip'); a.mov_b_from_abs(LMSLIP, 'r0l'); a.inc_b('r0l'); a.beq('lpv_ok'); a.mov_b_to_abs('r0l', LMSLIP)
    a.label('lpv_ok'); a.pop_l(1)
    a.label('lpv_set'); a.mov_b_st('r6l', 1)
    a.mov_l_rr(5, 0); a.jsr(V_CALC)
    a.mov_l_imm(V_STRIP, 1); a.add_l_rr(5, 1); a.mov_b_ld(1, 'r0l'); a.mov_b_rr('r5l', 'r0h')
    a.mov_w_imm(0x1000, 8); a.jsr(STRIP_PUSH)
    a.label('lpv_x'); a.rts()

    a.label('lp_mine')                                          # r0l = loop 0-3 -> r0l: its pad 0 = is as recorded, 1 = the same wave, but edited,
    a.push_l(4); a.push_l(5); a.push_l(6); a.sub_l_imm(32, 7)   # 2 = holds something else (another bank or song); Z = 0
    a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 5)
    a.mov_l_imm(LBNK, 1); a.add_l_rr(5, 1); a.mov_b_ld(1, 'r6l'); a.mov_b_from_abs(CUR_BANK, 'r0l'); a.cmp_b_rr('r6l', 'r0l'); a.bne('lpm_no')
    a.mov_l_imm(LAYPAD, 1); a.add_l_rr(5, 1); a.mov_b_ld(1, 'r6h')
    a.mov_w_rr(6, 0); a.mov_l_rr(7, 1); a.jsr(PAD_GET); a.mov_w_rr(0, 0); a.beq('lpm_no')
    a.add_l_rr(5, 5); a.mov_l_imm(LWAVE, 1); a.add_l_rr(5, 1); a.mov_w_ld(1, 0); a.mov_w_disp(12, 7, 4); a.cmp_w_rr(0, 4); a.bne('lpm_no')
    a.add_l_rr(5, 5); a.mov_l_imm(LEND, 1); a.add_l_rr(5, 1); a.mov_l_ind(1, 0); a.mov_l_ld_disp(20, 7, 4); a.cmp_l_rr(0, 4); a.beq('lpm_eq')
    a.mov_b_imm(1, 'r0l'); a.bra('lpm_x')
    a.label('lpm_eq'); a.mov_b_imm(0, 'r0l'); a.bra('lpm_x')
    a.label('lpm_no'); a.mov_b_imm(2, 'r0l')
    a.label('lpm_x'); a.add_l_imm(32, 7); a.pop_l(6); a.pop_l(5); a.pop_l(4); a.mov_b_rr('r0l', 'r0l'); a.rts()

    a.label('lp_same')                                          # Z = 1: all loops are where they were recorded, else the message
    for i in range(MAX_LAYERS):
        a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(i + 1, 'r0l'); a.bcs('lps_ok')
        a.mov_b_imm(i, 'r0l'); a.bsr16('lp_mine'); a.cmp_b_imm(2, 'r0l'); a.beq('lps_no')
    a.label('lps_ok'); a.sub_w_rr(0, 0); a.rts()
    a.label('lps_no'); set_byte(LMSG, 6); a.bsr16('lp_redraw'); a.mov_w_imm(1, 0); a.rts()

    a.label('lp_drop')                                          # free the undone loops for good
    a.mov_b_from_abs(LRED, 'r0l'); a.bne('lpd_go'); a.label('lpd_s'); a.mov_b_from_abs(LSNAP, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq16('lp_snapdrop'); a.rts()      # an undone mix too
    a.label('lpd_go'); a.push_l(6)
    a.label('lpd_l')
    a.mov_b_from_abs(LRED, 'r6l'); a.beq('lpd_x'); a.dec_b('r6l'); a.mov_b_to_abs('r6l', LRED)
    a.mov_b_from_abs(NLAYER, 'r0l'); a.add_b_rr('r0l', 'r6l'); a.mov_b_rr('r6l', 'r0l'); a.bsr16('lp_mine'); a.bne('lpd_l')
    a.extu_w(6); a.extu_l(6); a.mov_l_imm(LAYPAD, 1); a.add_l_rr(6, 1); a.mov_b_ld(1, 'r0l'); a.bsr16('lp_free_pad'); a.bra('lpd_l')
    a.label('lpd_x'); a.pop_l(6); a.bra('lpd_s')

    a.label('lp_redo')
    a.btst_abs(0, LOOPTAKE); a.bne('lrd_no'); a.mov_b_from_abs(LRED, 'r0l'); a.bne('lrd_go')
    a.mov_b_from_abs(LSNAP, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.bne('lrd_no'); a.bsr16('lp_setswap'); a.bra16('lp_redraw')       # the undone mix
    a.label('lrd_no'); a.rts()
    a.label('lrd_go')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.bsr16('lp_mine'); a.beq('lrd_own'); a.bsr16('lp_drop'); set_byte(LMSG, 6); a.bra16('lp_redraw')
    a.label('lrd_own')
    a.mov_b_from_abs(LRED, 'r0l'); a.dec_b('r0l'); a.mov_b_to_abs('r0l', LRED)
    a.mov_b_from_abs(NLAYER, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', NLAYER); a.bsr16('lp_gains')
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_EMPTY, 'r0l'); a.beq16('lp_restart')      # the first loop: from the top
    a.cmp_b_imm(LS_PLAY, 'r0l'); a.bne16('lp_redraw')
    for i in range(1, MAX_LAYERS):
        nx = uniq('lrn')
        a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(i + 1, 'r0l'); a.bne(nx); a.bset_abs(i, LPEND); a.mov_b_imm(i, 'r0l'); a.bsr16('lp_join'); a.label(nx)      # joins at its own place
    a.bra16('lp_redraw')

    a.label('lp_undo')                                          # stop the last layer and keep it for redo
    set_byte(LMIXQ, 0); a.mov_b_to_abs('r0l', LTOPW); a.mov_b_from_abs(LSNAP, 'r0l'); a.cmp_b_imm(1, 'r0l'); a.bne('lu_one')
    a.mov_b_from_abs(LMIXN, 'r0l'); a.mov_b_from_abs(NLAYER, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.beq16('lp_setswap')          # what is left is the mix: the loops from before it
    a.label('lu_one'); a.push_l(6)
    a.mov_b_from_abs(NLAYER, 'r6l'); a.beq16('lu_out')
    a.dec_b('r6l'); a.mov_b_rr('r6l', 'r0l'); a.bsr16('lp_mine'); a.mov_b_rr('r0l', 'r6h'); a.beq('lu_own')
    a.bsr16('lp_drop'); a.bra('lu_dec')                         # its pad holds something else now: only forgotten, nothing is freed
    a.label('lu_own'); a.mov_b_from_abs(LRED, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', LRED)      # kept for redo
    a.label('lu_dec'); a.mov_b_to_abs('r6l', NLAYER)
    a.cmp_b_imm(2, 'r6h'); a.bcc('lu_nst')
    layer_idx(NLAYER, 'r0l', LAYPAD); a.extu_w(0); a.mov_b_imm(0, 'r1l'); a.jsr(STOP_PAD)
    a.label('lu_nst'); a.mov_b_from_abs(NLAYER, 'r0l'); a.bsr16('lp_head1')
    layer_idx(NLAYER, 'r0h', 'lp_masks')
    a.mov_b_from_abs(LPEND, 'r0l'); a.and_b_rr('r0h', 'r0l'); a.mov_b_to_abs('r0l', LPEND)
    a.mov_b_from_abs(LMUTE, 'r0l'); a.and_b_rr('r0h', 'r0l'); a.mov_b_to_abs('r0l', LMUTE)
    a.bsr16('lp_gains')                                         # the loops under it come back up
    a.mov_b_from_abs(NLAYER, 'r0l'); a.bne('lu_out')
    a.jsr(ALL_PADS_OFF); set_byte(LRUN, 0); set_byte(LPEND, 0); set_byte(LSTATE, LS_EMPTY)
    a.label('lu_out')
    a.pop_l(6); a.rts()

    a.label('lp_clear'); a.bsr16('lp_snapdrop'); a.bsr16('lp_unq')
    a.label('lcl_loop')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.beq('lcl_done'); a.bsr16('lp_undo'); a.bra('lcl_loop')
    a.label('lcl_done'); a.bsr16('lp_drop')
    a.jsr(ALL_PADS_OFF); set_byte(LRUN, 0); set_byte(LPEND, 0); set_byte(LSTATE, LS_EMPTY)
    a.bra16('lp_redraw')

    a.label('lp_free_pad')                                      # r0l = pad: free its wave, empty the entry
    a.push_l(6)
    a.mov_b_rr('r0l', 'r6h'); a.mov_b_from_abs(CUR_BANK, 'r6l')
    a.sub_l_imm(32, 7)
    a.mov_w_rr(6, 0); a.mov_l_rr(7, 1); a.jsr(PAD_GET)
    a.mov_w_rr(0, 0); a.beq('lf_out')
    a.mov_w_disp(12, 7, 0); a.cmp_w_imm(0xFFFF, 0); a.beq('lf_nw'); a.jsr(WAVE_FREE)
    a.label('lf_nw')
    a.mov_l_rr(7, 0); a.jsr(ENTRY_EMPTY)
    a.mov_w_rr(6, 0); a.mov_l_rr(7, 1); a.jsr(PAD_SET)
    a.bsr16('lp_store')
    a.label('lf_out')
    a.add_l_imm(32, 7)
    a.pop_l(6); a.rts()

    # ================= the voices while a take is stored (v2.44, see SV_HOOKS) =================
    a.label('lp_store')                                         # the pads changed: to the disk
    a.mov_b_from_abs(SVON, 'r0l'); a.push_w(0); set_byte(SVON, SV_YES)
    a.mov_w_imm(0, 8); a.mov_b_imm(0, 'r0l'); a.jsr(PAD_SET_POST)
    a.mov_w_imm(1, 0); a.jsr(PAD_REFRESH)
    a.pop_w(0); a.mov_b_to_abs('r0l', SVON); a.rts()
    a.label('sv_go')                                            # keeps every register and Roland's disk error
    a.push_l(0); a.mov_b_from_abs(SVON, 'r0l'); a.cmp_b_imm(SV_YES, 'r0l'); a.bne('sv_x0')
    a.mov_b_from_abs(CH_PLAY, 'r0l'); a.beq('sv_x0'); a.mov_b_from_abs(REC_ON, 'r0l'); a.bne('sv_x0')
    set_byte(SVON, 1); a.push_l(1); a.push_l(2); a.mov_w_from_abs(0x40101E, 0); a.push_w(0); a.mov_b_imm(SV_MAX, 'r2l')
    a.label('sv_l'); a.jsr(DISK_SERVICE); a.mov_b_from_abs(DISK_CMD, 'r0l'); a.beq('sv_x')          # one block each time, until no voice wants any
    a.jsr(DISK_IDLE); a.dec_b('r2l'); a.bne('sv_l')
    a.label('sv_x'); a.pop_w(0); a.mov_w_to_abs(0, 0x40101E); a.pop_l(2); a.pop_l(1); set_byte(SVON, SV_YES)
    a.label('sv_x0'); a.pop_l(0); a.rts()
    a.label('sv_free'); a.mov_w_disp(4, 6, 0); a.and_w_imm(SV_N - 1, 0); a.bne('sv_f1'); a.bsr16('sv_go')                     # takes the free blocks' chain apart
    a.label('sv_f1'); a.mov_w_disp(4, 6, 0); a.rts()
    a.label('sv_pack'); a.mov_w_rr(12, 0); a.and_w_imm(SV_N - 1, 0); a.bne('sv_p1'); a.bsr16('sv_go')                         # the FAT, as the disk has it
    a.label('sv_p1'); a.raw(bytes.fromhex('0b5c792c8000')); a.rts()
    a.label('sv_count'); a.mov_w_rr(6, 0); a.and_w_imm(SV_N - 1, 0); a.bne('sv_c1'); a.bsr16('sv_go')                         # a new chain of the free blocks
    a.label('sv_c1'); a.raw(bytes.fromhex('0b5679267fff')); a.rts()
    a.label('sv_swap'); a.mov_w_rr(6, 0); a.and_w_imm(31, 0); a.bne('sv_s1'); a.bsr16('sv_go')                                # its bytes swapped, sector by sector
    a.label('sv_s1'); a.mov_w_disp(12, 4, 0); a.rts()
    a.label('sv_once'); a.mov_b_from_abs(SVON, 'r0l'); a.cmp_b_imm(SV_YES, 'r0l'); a.beq('sv_o1'); a.mov_w_imm(1, 0); a.rts()
    a.label('sv_o1'); a.mov_w_imm(0, 0); a.rts()
    a.label('sv_read'); a.bsr16('sv_go'); a.raw(bytes.fromhex('01106df4')); a.jmp(0x106212)
    a.label('sv_write'); a.bsr16('sv_go'); a.raw(bytes.fromhex('01106df4')); a.jmp(0x1062E6)

    a.label('lp_take_failed')                                   # empty take (0x23 event 0 -> 0x20)
    trace('F', lambda: a.mov_w_imm(0, 0))
    set_byte(MSTATE, MS_IDLE); set_byte(LP_WRITTEN, 0)
    a.bsr16('lp_end_take')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.beq('ltf_e'); set_byte(LSTATE, LS_PLAY); a.bra('ltf_go')
    a.label('ltf_e'); set_byte(LSTATE, LS_EMPTY)
    a.label('ltf_go'); set_byte(PAGE, P_LOOP)
    a.bra16('lp_go5')

    # 0x23 event 2, after stock wrote the take into its pad: trim to the loop, TRIG + loop, register the layer
    a.label('lp_layer_done')
    a.push_l(4); a.push_l(5); a.push_l(6)
    a.sub_l_imm(32, 7)
    a.mov_b_from_abs(SMP_PAD, 'r6h'); a.mov_b_from_abs(SMP_BANK, 'r6l')
    a.mov_w_rr(6, 0); a.mov_l_rr(7, 1); a.jsr(PAD_GET)
    a.mov_w_rr(0, 0); a.beq16('ld_fail')
    a.mov_w_disp(12, 7, 0); a.cmp_w_imm(0xFFFF, 0); a.beq16('ld_fail')   # no wave: nothing recorded
    a.mov_l_rr(7, 0); a.bsr16('pad_units'); a.mov_l_rr(0, 4); a.mov_l_rr(1, 5)       # er4 = length, er5 = start, in units
    trace('D', lambda: a.mov_w_rr(4, 0))
    a.mov_l_rr(4, 4); a.beq16('ld_short')
    a.push_l(4)                                                 # the length as recorded
    a.mov_b_from_abs(NLAYER, 'r0l'); a.bne16('ld_dub')
    a.mov_l_from_abs(LLEAD, 0); a.beq('ld_nld')                 # v2.48, counted in: the loop starts LLEAD later than its take
    a.mov_l_ind(7, 1); a.sub_l(0, 1); a.bhi('ld_ldk'); a.pop_l(0); a.bra16('ld_short')
    a.label('ld_ldk'); a.mov_l_st(1, 7); a.mov_l_rr(1, 4); a.add_l_rr(0, 5)
    a.mov_l_rr(7, 0); a.adds4(0); a.push_l(0); a.mov_l_rr(5, 1); a.mov_w_disp(20, 7, 0); a.mov_w_rr(0, 8); a.mov_w_imm(0, 0); a.jsr(UNITS2POS); a.adds4(7)
    a.label('ld_nld')
    a.bsr16('lp_rate'); a.mov_w_imm(MAX_MS2, 0); a.mulxu_w(2, 0)                   # 60 s at this sample rate
    for _ in range(6): a.shlr_l2(0)
    a.cmp_l_rr(0, 4); a.bcs('ld_l1'); a.mov_l_rr(0, 4)
    a.label('ld_l1')
    a.mov_w_from_abs(LXMS, 0); a.beq('ld_lx'); a.extu_l(0); a.push_l(0); a.bsr16('lp_rate'); a.pop_l(0); a.mulxu_w(2, 0); a.add_l_imm(4096, 0); a.shr32(0, 13)
    a.mov_l_ind(7, 1); a.sub_l(0, 1); a.bls('ld_lx'); a.cmp_l_rr(1, 4); a.bcs('ld_lx')      # as recorded, without what came after the tap (over 60 s: as before)
    a.mov_l_to_abs(1, LTGT); a.mov_l_rr(1, 0); a.bsr16('u2ms'); a.mov_l_to_abs(0, LTGMS)     # from here on it is a loop of a given length
    a.label('ld_lx')
    a.mov_l_from_abs(LTGT, 0); a.beq('ld_l1n'); a.cmp_l_rr(0, 4); a.bcc('ld_l1t'); a.pop_l(0); a.bra16('ld_short')      # by bars: exactly that long, or nothing
    a.label('ld_l1t'); a.mov_l_rr(0, 4)
    a.label('ld_l1n'); a.mov_l_from_abs(LLEAD, 0); a.bne('ld_l1b')                          # (its lead has what the blend needs)
    a.mov_l_ind(7, 0); a.sub_l(4, 0); a.cmp_l_imm(BL_X, 0); a.bcs('ld_l1b')                  # the loop starts BL_X later in its take: something to blend with
    a.mov_l_ind(7, 0); a.sub_l_imm(BL_X, 0); a.mov_l_st(0, 7); a.add_l_imm(BL_X, 5)
    a.mov_l_rr(7, 0); a.adds4(0); a.push_l(0); a.mov_l_rr(5, 1); a.mov_w_disp(20, 7, 0); a.mov_w_rr(0, 8); a.mov_w_imm(0, 0); a.jsr(UNITS2POS); a.adds4(7)
    a.label('ld_l1b')
    a.mov_l_rr(4, 0); a.bsr16('u2ms')                           # first layer sets the loop (100 ms .. 60 s)
    a.cmp_l_imm(MIN_MS, 0); a.bcc('ld_l2'); a.pop_l(0); a.bra16('ld_short')
    a.label('ld_l2')
    a.mov_l_from_abs(LTGT, 1); a.beq('ld_l2n'); a.mov_l_from_abs(LTGMS, 0)
    a.label('ld_l2n'); a.mov_w_to_abs(0, LLEN_MS); a.mov_l_to_abs(4, LLEN)
    a.sub_l(0, 0); a.mov_l_to_abs(0, LAYPH); a.mov_l_to_abs(0, LROT); set_byte(LRUN, 0)
    a.btst_abs(0, LCLOSED); a.beq16('ld_set'); a.mov_l_from_abs(LTGT, 1); a.bne('ld_l1c'); a.mov_l_ind(7, 1); a.cmp_l_rr(1, 4); a.bne16('ld_set')      # (cut to 60 s: from the top, as before)
    a.label('ld_l1c')
    a.mov_l_to_abs(0, LPHASE); a.mov_w_to_abs(0, LACC); a.mov_l_ind(7, 0); a.sub_l(4, 0); a.bsr16('u2ms'); a.mov_l_rr(0, 1)       # what was recorded after the end (by bars; else 0)
    a.mov_l_from_abs(LCLOSE, 0); a.sub_l(1, 0); a.mov_l_to_abs(0, LCLK_LAST); set_byte(LRUN, 1)   # it goes on since the tap
    a.bra16('ld_set')
    a.label('ld_dub')
    a.mov_l_from_abs(LMIXX, 0); a.beq('ld_nx')                  # a take that ran longer: its take starts LMIXX later
    a.mov_l_ind(7, 1); a.sub_l(0, 1); a.bls('ld_mxs'); a.mov_l_st(1, 7); a.mov_l_rr(1, 4); a.add_l_rr(0, 5)
    a.mov_l_from_abs(LTAKE_PH, 1); a.add_l_rr(0, 1); a.mov_l_from_abs(LLEN, 0); a.cmp_l_rr(0, 1); a.bcs('ld_mxp'); a.sub_l(0, 1)
    a.label('ld_mxp'); a.mov_l_to_abs(1, LTAKE_PH)
    a.mov_l_rr(7, 0); a.adds4(0); a.push_l(0); a.mov_l_rr(5, 1); a.mov_w_disp(20, 7, 0); a.mov_w_rr(0, 8); a.mov_w_imm(0, 0); a.jsr(UNITS2POS); a.adds4(7)
    a.bra('ld_nx'); a.label('ld_mxs'); a.pop_l(0); a.bra16('ld_short')
    a.label('ld_nx')
    a.mov_l_from_abs(LLEN, 0); a.cmp_l_rr(0, 4); a.bcc('ld_d1'); a.btst_abs(0, LMIXT); a.beq16('ld_set'); a.pop_l(0); a.bra16('ld_short')   # half a mix replaces nothing
    a.label('ld_d1'); a.mov_l_rr(0, 4)                          # exactly one loop
    a.label('ld_set')
    a.pop_l(0); a.cmp_l_rr(0, 4); a.beq('ld_keep')              # not cut: the end stays as Roland wrote it
    a.mov_l_rr(7, 0); a.add_l_imm(4, 0); a.push_l(0)            # end = start + length, as a disk position
    a.mov_l_rr(5, 1); a.add_l_rr(4, 1); a.mov_w_disp(16, 7, 0); a.mov_w_rr(0, 8); a.mov_w_imm(1, 0); a.jsr(UNITS2POS); a.adds4(7)
    a.label('ld_keep')
    a.mov_w_disp(12, 7, 0); a.bsr16('lp_blend')
    a.mov_l_ind(7, 0); a.mov_l_st_disp(0, 8, 7)                 # loop point = start
    a.mov_b_ld_disp(14, 7, 'r0l'); a.and_b_imm(0xF0, 'r0l'); a.or_b_imm(0x05, 'r0l')   # TRIG, loop S-E
    a.mov_b_st_disp('r0l', 14, 7)
    a.btst_abs(0, LMIXT); a.beq('ld_rot'); a.mov_l_from_abs(LTAKE_PH, 0); a.beq('ld_rot')      # a mix: the pad starts where the loop's clock is 0 (PLAY, the pad itself),
    a.mov_l_from_abs(LLEN, 1); a.sub_l(0, 1); a.add_l_rr(5, 1); a.mov_l_rr(7, 0); a.push_l(0)       # and goes on from the take's start (loop L-E)
    a.mov_w_disp(16, 7, 0); a.mov_w_rr(0, 8); a.mov_w_imm(0, 0); a.jsr(UNITS2POS); a.adds4(7)
    a.mov_b_ld_disp(14, 7, 'r0l'); a.and_b_imm(0xF0, 'r0l'); a.or_b_imm(0x06, 'r0l'); a.mov_b_st_disp('r0l', 14, 7)
    a.label('ld_rot')
    a.mov_w_rr(6, 0); a.mov_l_rr(7, 1); a.jsr(PAD_SET)
    a.bsr16('lp_store')
    a.bsr16('lp_drop')                                          # a new loop: what was undone is gone for good
    a.btst_abs(0, LMIXT); a.beq('ld_nms'); a.bsr16('lp_mixset'); a.label('ld_nms')
    a.mov_w_rr(6, 0); a.mov_l_rr(7, 1); a.jsr(PAD_GET); a.mov_w_disp(12, 7, 5); a.mov_l_ld_disp(20, 7, 4)       # how to know it again
    for li in range(MAX_LAYERS):                                # layer li = NLAYER: pad, phase, start pending
        nx = uniq('ldn')
        a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(li, 'r0l'); a.bne16(nx)
        a.mov_b_to_abs('r6h', LAYPAD + li); a.mov_b_to_abs('r6l', LBNK + li); a.mov_w_to_abs(5, LWAVE + 2 * li); a.mov_l_to_abs(4, LEND + 4 * li)
        if li: a.mov_l_from_abs(LTAKE_PH, 0); a.mov_l_to_abs(0, LAYPH + 4 * li)
        a.mov_b_from_abs(ADC_TAB + li, 'r0l'); a.shlr_b('r0l'); a.mov_b_to_abs('r0l', LFREF + li)
        a.mov_b_from_abs(LDEC, 'r0l'); a.mov_b_to_abs('r0l', LDSTP + li); set_byte(LBASE + li, 0x80)
        a.bclr_abs(li, LFLIVE); a.bclr_abs(li, LMUTE); a.bset_abs(li, LPEND); a.bra16('ld_reg')
        a.label(nx)
    a.label('ld_reg')
    a.btst_abs(0, LMIXT); a.beq('ld_reg1')
    a.mov_b_from_abs(LMIXN, 'r0l'); a.mov_b_to_abs('r0l', NLAYER); a.bsr16('lp_gains'); a.mov_b_imm(0, 'r0l'); a.bsr16('lp_cue'); a.mov_b_imm(0, 'r0l'); a.bsr16('lp_join')
    set_byte(LSTATE, LS_PLAY); a.bra16('ld_end')
    a.label('ld_reg1')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.inc_b('r0l'); a.mov_b_to_abs('r0l', NLAYER); a.bsr16('lp_gains')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.dec_b('r0l'); a.bsr16('lp_cue')                  # (the cue was made for the end before the cut)
    a.mov_b_from_abs(NLAYER, 'r0l'); a.dec_b('r0l'); a.bsr16('lp_join')
    set_byte(LSTATE, LS_PLAY); a.bra16('ld_end')
    a.label('ld_short')                                         # under 100 ms: drop it
    a.mov_b_rr('r6h', 'r0l'); a.bsr16('lp_free_pad'); set_byte(LMSG, 5)
    a.bra('ld_fl2')
    a.label('ld_fail'); a.bsr16('lp_store')                      # (Roland's store left the FAT to us)
    a.label('ld_fl2')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.beq('ld_fe'); set_byte(LSTATE, LS_PLAY); a.bra('ld_end')
    a.label('ld_fe'); set_byte(LSTATE, LS_EMPTY)
    a.label('ld_end')
    a.add_l_imm(32, 7)
    a.mov_w_from_abs(LXMS, 0); a.beq('ld_nox'); a.sub_l(0, 0); a.mov_l_to_abs(0, LTGT); a.mov_w_to_abs(0, LXMS); a.label('ld_nox')
    a.bclr_abs(6, SMP_FLAGS_LO)
    set_byte(MSTATE, MS_IDLE); a.bsr16('lp_end_take'); set_byte(PAGE, P_LOOP)
    a.bsr16('lp_go5')
    a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()

    # ================= BLEND (v2.42, see BL_X) =================
    def mulxs_w(s, d): a.raw(bytes((0x01, 0xC0, 0x52, s << 4 | d)))
    a.label('lp_blend')                                         # r0 = wave, er4 = length, er5 = start (units), r6h = its pad: nothing plays from its two pages yet
    for r in range(2, 7): a.push_l(r)
    a.mov_w_to_abs(0, BLW); a.jsr('now_ms0'); a.push_l(0); set_byte(BLDIRTY, 0)
    a.cmp_l_imm(BL_X, 5); a.bcs16('bl_no'); a.cmp_l_imm(4 * BL_X, 4); a.bcs16('bl_no')
    for ad, v in BL_SIG: a.mov_l_from_abs(ad, 0); a.cmp_l_imm(v, 0); a.bne16('bl_no')
    a.sub_l(0, 0); a.mov_l_to_abs(0, BLBK)
    a.mov_b_rr('r6h', 'r0l'); a.extu_w(0); a.mov_w_rr(0, 8); a.mov_w_imm(0, 0); a.add_l_imm(0x4C0000, 0); a.mov_l_to_abs(0, BLPG); a.add_l_imm(0x8000, 0); a.mov_l_to_abs(0, BLPG + 4)
    a.mov_b_rr('r6h', 'r0l'); a.extu_w(0); a.extu_l(0); a.shll_l(0); a.mov_l_imm(CUE_MASK, 1); a.add_l_rr(0, 1); a.mov_w_ld(1, 1)      # Roland must not load its cue now (lp_cue asks again)
    a.mov_w_from_abs(CUE_DIRTY, 0); a.or_w_rr(1, 0); a.sub_w_rr(1, 0); a.mov_w_to_abs(0, CUE_DIRTY)
    a.mov_l_rr(5, 0); a.sub_l_imm(BL_X + 1, 0); a.mov_l_to_abs(0, BLU + 4); a.add_l_rr(4, 0); a.mov_l_to_abs(0, BLU)       # one before the first, for the decoder's state
    a.mov_w_from_abs(BLW, 0); a.jsr(IS_MONO); a.mov_w_imm(1, 8); a.mov_w_rr(0, 0); a.bne('bl_mo'); a.mov_w_imm(2, 8)
    a.label('bl_mo'); a.mov_w_to_abs(8, BLN); a.mov_w_imm(0xFFFF, 0); a.mov_w_to_abs(0, BLK)
    a.sub_l(0, 0)
    for k in range(0, 12, 4): a.mov_l_to_abs(0, BLST + k)
    a.label('bl_unit')
    a.mov_b_imm(0, 'r0l'); a.bsr16('bl_map'); a.beq16('bl_no'); a.mov_l_to_abs(0, BLFR)
    a.sub_l(0, 0); a.mov_l_to_abs(0, BLFR + 4); a.mov_l_from_abs(BLU + 4, 0); a.bmi('bl_nop')         # (nothing before the take)
    a.mov_b_imm(1, 'r0l'); a.bsr16('bl_map'); a.beq16('bl_no'); a.mov_l_to_abs(0, BLFR + 4)
    a.label('bl_nop')
    for c in (0, 1):
        nx = uniq('blc')
        if c: a.mov_w_from_abs(BLN, 0); a.cmp_w_imm(2, 0); a.bne16(nx)
        for s in (0, 1):
            sk = uniq('bls')
            a.mov_l_from_abs(BLFR + 4 * s, 0); a.beq(sk)
            if c: a.add_l_imm(12, 0)
            a.mov_l_imm(BLDEC + 4 * c + 2 * s, 1); a.mov_w_from_abs(BLST + 4 * s + 2 * c, 2); a.jsr(RDAC_UNPACK); a.mov_w_to_abs(2, BLST + 4 * s + 2 * c)
            a.label(sk)
        a.mov_w_from_abs(BLK, 3); a.bpl(bmx_ := uniq('blm')); a.mov_w_from_abs(BLST + 2 * c, 0); a.mov_w_to_abs(0, BLST + 8 + 2 * c); a.bra16(nx)
        a.label(bmx_)
        for _ in range(4): a.shll_w(3)
        a.mov_w_imm(16 * BL_X, 0); a.sub_w_rr(3, 0); a.mov_w_rr(0, 11)                            # r3 = weight of the sound before the start, e3 = of the end
        a.mov_l_imm(BLDEC + 4 * c, 5); a.mov_l_imm(BLENC + 2 * c, 6); a.mov_b_imm(16, 'r4l')
        a.label(bml_ := uniq('bll'))
        a.mov_w_ld(5, 0); mulxs_w(11, 0); a.mov_w_disp(2, 5, 1); mulxs_w(3, 1); a.add_l_rr(1, 0)
        for _ in range(4): a.raw(b'\x11\xf0')                                                     # shar.l #2,er0
        a.raw(b'\x11\xb0'); a.mov_w_st(0, 6)                                                      # / 512
        a.add_l_imm(16, 5); a.adds4(6); a.inc_w1(3); a.dec_w1(11); a.dec_b('r4l'); a.bne(bml_)
        a.mov_l_imm(BLENC + 2 * c, 0); a.mov_l_from_abs(BLFR, 1)
        if c: a.add_l_imm(12, 1)
        a.mov_w_from_abs(BLST + 8 + 2 * c, 2); a.jsr(RDAC_PACK); a.mov_w_to_abs(2, BLST + 8 + 2 * c); set_byte(BLDIRTY, 1)
        a.label(nx)
    for k in (0, 4): a.mov_l_from_abs(BLU + k, 0); a.adds1(0); a.mov_l_to_abs(0, BLU + k)
    a.mov_w_from_abs(BLK, 0); a.inc_w1(0); a.mov_w_to_abs(0, BLK); a.cmp_w_imm(BL_X, 0); a.bne16('bl_unit')
    a.bsr16('bl_save'); a.mov_l_imm(BLDONE, 1); a.bra('bl_cnt')
    a.label('bl_no'); a.mov_l_imm(BLNOT, 1)                     # (what is changed so far stays in RAM: the card has the take as it was)
    a.label('bl_cnt'); a.mov_b_ld(1, 'r0l'); a.inc_b('r0l'); a.mov_b_st('r0l', 1)
    a.mov_l_from_abs(BLPG, 0); a.bsr16('bl_forget'); a.mov_l_from_abs(BLPG + 4, 0); a.bsr16('bl_forget')
    a.jsr('now_ms0'); a.mov_l_ind(7, 1); a.sub_l(1, 0); trace('Z', lambda: None); a.adds4(7)
    for r in range(6, 1, -1): a.pop_l(r)
    a.rts()
    a.label('bl_forget')                                        # er0 = a page: it holds no block any more
    a.mov_l_rr(0, 1); a.beq('bf_x'); a.push_l(1); a.mov_w_imm(0xFFFF, 0); a.jsr(BLK_READ); a.adds4(7)
    a.label('bf_x'); a.rts()
    a.label('bl_map')                                           # r0l = 0 the end, 1 before the start -> er0 = address of the unit in its page; Z = 1: no data
    a.push_l(6); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 6); a.shll_l2(0); a.mov_l_imm(BLU, 1); a.add_l_rr(0, 1); a.mov_l_ind(1, 1)
    a.mov_l_imm(BLPOS, 0); a.push_l(0); a.mov_w_from_abs(BLW, 0); a.mov_w_rr(0, 8); a.mov_w_imm(0, 0); a.jsr(UNITS2POS); a.adds4(7)
    a.mov_w_from_abs(BLPOS, 0); a.cmp_w_imm(0xFFFF, 0); a.beq16('bm_no')
    a.mov_l_rr(6, 1); a.shll_l(1); a.add_l_imm(BLBK, 1); a.mov_w_ld(1, 8 + 1); a.cmp_w_rr(8 + 1, 0); a.beq16('bm_ok')
    a.mov_w_rr(6, 6); a.bne('bm_rd'); a.bsr16('bl_save')        # the end goes over a block edge
    a.label('bm_rd'); a.jsr(DISK_SERVICE); a.jsr(DISK_IDLE)     # the voices first
    a.mov_l_rr(6, 1); a.shll_l2(1); a.add_l_imm(BLPG, 1); a.mov_l_ind(1, 1); a.push_l(1); a.mov_w_from_abs(BLPOS, 0); a.mov_w_imm(0x4000, 1); a.jsr(BLK_READ); a.adds4(7)
    a.mov_w_rr(0, 0); a.beq16('bm_no'); a.jsr(DISK_IDLE); a.mov_w_rr(0, 0); a.beq16('bm_no')
    a.mov_l_rr(6, 1); a.shll_l2(1); a.add_l_imm(BLPG, 1); a.mov_l_ind(1, 1); a.mov_w_imm(64, 8 + 0)
    a.label('bm_z'); a.mov_w_ld(1, 0); a.bne('bm_got'); a.adds4(1); a.dec_w1(8 + 0); a.bne('bm_z'); a.bra16('bm_no')     # all 0: the read guard gave up
    a.label('bm_got'); a.mov_l_rr(6, 1); a.shll_l(1); a.add_l_imm(BLBK, 1); a.mov_w_from_abs(BLPOS, 0); a.mov_w_st(0, 1)
    a.label('bm_ok')
    a.mov_l_rr(6, 1); a.shll_l2(1); a.add_l_imm(BLPG, 1); a.mov_l_ind(1, 1); a.sub_l(0, 0); a.mov_w_from_abs(BLPOS + 2, 0); a.add_l_rr(1, 0); a.pop_l(6); a.mov_l_rr(0, 0); a.rts()
    a.label('bm_no'); a.sub_l(0, 0); a.pop_l(6); a.sub_l(0, 0); a.rts()
    a.label('bl_save')                                          # the end's page goes back to the card (Roland's block writer: write guard, stale pages)
    a.btst_abs(0, BLDIRTY); a.beq('bs_x'); a.jsr(DISK_SERVICE); a.jsr(DISK_IDLE)
    a.mov_l_from_abs(BLPG, 1); a.mov_w_from_abs(BLBK, 0); a.jsr(BLK_WRITE); set_byte(BLDIRTY, 0); a.jsr(DISK_IDLE)
    a.label('bs_x'); a.rts()

    # ================= MIX (v2.38, see LMIXT) =================
    a.label('lp_unq'); set_byte(LHAND, 0); a.mov_b_to_abs('r0l', LJQ); a.mov_b_to_abs('r0l', LMIXQ); a.mov_b_to_abs('r0l', LTOPW); a.rts()

    a.label('lp_save'); a.push_l(2); a.mov_b_imm(0, 'r2h'); a.bra('lsw_go')            # SNAP = the loops as they are
    a.label('lp_swap'); a.push_l(2); a.mov_b_imm(1, 'r2h')                             # SNAP <-> the loops as they are
    a.label('lsw_go'); a.push_l(4); a.push_l(5); a.push_l(6)
    a.mov_l_imm('mix_set', 4); a.mov_l_imm(SNAP, 5)
    a.label('lsw_f'); a.mov_l_ind(4, 6); a.beq('lsw_x'); a.mov_w_disp(4, 4, 0); a.mov_b_rr('r0l', 'r2l'); a.add_l_imm(6, 4)
    a.label('lsw_b'); a.mov_b_ld(6, 'r0l'); a.mov_b_ld(5, 'r0h'); a.mov_b_st('r0l', 5); a.mov_b_rr('r2h', 'r2h'); a.beq('lsw_n'); a.mov_b_st('r0h', 6)
    a.label('lsw_n'); a.adds1(5); a.adds1(6); a.dec_b('r2l'); a.bne('lsw_b'); a.bra('lsw_f')
    a.label('lsw_x'); a.pop_l(6); a.pop_l(5); a.pop_l(4); a.pop_l(2); a.rts()

    a.label('lp_has')                                           # r0l = pad, er1 = pads, r0h = how many -> r0l 1 = it is one of them (Z = 0)
    a.push_l(2)
    a.label('lph_l'); a.dec_b('r0h'); a.bmi('lph_n'); a.mov_b_ld(1, 'r2l'); a.adds1(1); a.cmp_b_rr('r0l', 'r2l'); a.bne('lph_l'); a.mov_b_imm(1, 'r0l'); a.bra('lph_x')
    a.label('lph_n'); a.mov_b_imm(0, 'r0l')
    a.label('lph_x'); a.pop_l(2); a.mov_b_rr('r0l', 'r0l'); a.rts()

    a.label('lp_onair')                                         # r0l = pad -> r0l 1 = a voice plays it and is not fading out (Z = 0)
    a.push_l(2); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 2); a.mov_l_imm(V_OF_PAD, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l'); a.cmp_b_imm(4, 'r0l'); a.bcc('lpo_n')
    a.mov_l_imm(V_OWNER, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r1l'); a.add_b_imm(0x10, 'r2l'); a.cmp_b_rr('r2l', 'r1l'); a.bne('lpo_n')
    a.shll_l2(0); a.add_l_imm(V_CB, 0); a.mov_l_ind(0, 1); a.cmp_l_imm(V_CB_NONE, 1); a.bne('lpo_n'); a.mov_b_imm(1, 'r0l'); a.bra('lpo_x')
    a.label('lpo_n'); a.mov_b_imm(0, 'r0l')
    a.label('lpo_x'); a.pop_l(2); a.mov_b_rr('r0l', 'r0l'); a.rts()

    a.label('lp_leave')                                         # r0l = how many: pads of SNAP that sound and are not loops of ours now fade out
    a.push_l(5); a.push_l(6); a.mov_b_rr('r0l', 'r6h'); a.mov_b_imm(0, 'r6l')
    a.label('lle_l'); a.mov_b_from_abs(SNAPOF[NLAYER], 'r0l'); a.cmp_b_rr('r0l', 'r6l'); a.bcc('lle_x')
    a.mov_b_rr('r6l', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(SNAPOF[LAYPAD], 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r5l')
    a.mov_b_rr('r5l', 'r0l'); a.mov_b_from_abs(NLAYER, 'r0h'); a.mov_l_imm(LAYPAD, 1); a.bsr16('lp_has'); a.bne('lle_n')
    a.mov_b_rr('r5l', 'r0l'); a.bsr16('lp_onair'); a.beq('lle_n')
    a.mov_b_rr('r5l', 'r0l'); a.extu_w(0); a.mov_b_imm(0, 'r1l'); a.jsr(STOP_PAD); a.dec_b('r6h'); a.beq('lle_x')
    a.label('lle_n'); a.inc_b('r6l'); a.bra('lle_l')
    a.label('lle_x'); a.pop_l(6); a.pop_l(5); a.rts()

    a.label('lp_handa')                                         # er4 = when a loop will start: a voice for it, one old loop fades out just before
    a.push_l(5); a.bsr16('lha_free'); a.beq('lha_ok')           # -> Z = 0: too late for that
    a.jsr('now_ms0'); a.sub_l(4, 0); a.add_l_imm(HAND_MS - 2, 0); a.bmi('lha_w'); a.mov_b_from_abs(LJLAY, 'r0l'); a.bne('lha_no')
    a.label('lha_w'); a.jsr('now_ms0'); a.sub_l(4, 0); a.add_l_imm(HAND_MS, 0); a.bmi('lha_w')
    a.mov_b_imm(1, 'r0l'); a.bsr16('lp_leave'); a.jsr('now_ms0'); a.mov_l_rr(0, 5)
    a.label('lha_s'); a.jsr(V_SERVICE); a.bsr('lha_free'); a.beq('lha_ok'); a.jsr('now_ms0'); a.sub_l(5, 0); a.cmp_l_imm(40, 0); a.bcs('lha_s')
    a.label('lha_ok'); a.mov_b_imm(0, 'r0l'); a.bra('lha_x')
    a.label('lha_no'); a.mov_b_imm(1, 'r0l')
    a.label('lha_x'); a.pop_l(5); a.mov_b_rr('r0l', 'r0l'); a.rts()
    a.label('lha_free')                                         # Z = 1: a voice is free
    for v in range(4): a.mov_b_from_abs(V_OWNER + v, 'r0l'); a.beq('lhf_x')
    a.label('lhf_x'); a.rts()

    a.label('lp_next')                                          # every pass: the next loop of LJQ joins
    a.mov_b_from_abs(LJQ, 'r0l'); a.beq16('lnx_x'); a.btst_abs(0, LRUN); a.beq16('lnx_x'); a.mov_b_from_abs(LJLAY, 'r0l'); a.bne16('lnx_x')
    for i in range(MAX_LAYERS):
        nx = uniq('lnx')
        a.btst_abs(i, LJQ); a.beq(nx); a.bclr_abs(i, LJQ); a.btst_abs(i, LPEND); a.beq(nx); a.mov_b_imm(i, 'r0l'); a.bra16('lp_join'); a.label(nx)
    a.label('lnx_x'); a.rts()

    a.label('lp_setswap')                                       # undo / redo of a mix: the other set of loops
    a.mov_b_from_abs(SNAPOF[LBNK], 'r0l'); a.mov_b_from_abs(CUR_BANK, 'r0h'); a.cmp_b_rr('r0h', 'r0l'); a.beq('lss_ok'); set_byte(LMSG, 6); a.rts()
    a.label('lss_ok'); a.bsr16('lp_hdnow'); set_byte(LJLAY, 0); a.mov_b_to_abs('r0l', LPEND); a.bsr16('lp_unq'); a.bsr16('lp_swap')
    a.mov_b_from_abs(LSNAP, 'r0l'); a.xor_b_imm(3, 'r0l'); a.mov_b_to_abs('r0l', LSNAP)
    a.btst_abs(0, LRUN); a.beq16('lss_g')
    for i in range(MAX_LAYERS):                                 # what does not sound comes in, one after the other
        nx = uniq('lss')
        a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(i, 'r0l'); a.bls(nx); a.mov_b_from_abs(LAYPAD + i, 'r0l'); a.bsr16('lp_onair'); a.bne(nx)
        a.bset_abs(i, LPEND); a.bset_abs(i, LJQ); a.label(nx)
    a.mov_b_from_abs(LPEND, 'r0l'); a.bne('lss_h'); a.mov_b_imm(MAX_LAYERS, 'r0l'); a.bsr16('lp_leave'); a.bra('lss_g')        # (the mix had not come in yet)
    a.label('lss_h'); set_byte(LHAND, 1)                        # the other set sounds until the first one is there
    a.label('lss_g'); a.bra16('lp_gains')

    a.label('lp_snapdrop')                                      # free the pads of SNAP that are not loops of ours now
    a.mov_b_from_abs(LSNAP, 'r0l'); a.bne('lsd_go'); a.rts()
    a.label('lsd_go'); a.btst_abs(0, LHAND); a.beq('lsd_q'); a.mov_b_imm(MAX_LAYERS, 'r0l'); a.bsr16('lp_leave'); set_byte(LHAND, 0)
    a.label('lsd_q'); a.push_l(5); a.push_l(6); a.bsr16('lp_swap')
    a.mov_b_from_abs(NLAYER, 'r6l'); a.mov_b_from_abs(LRED, 'r0l'); a.add_b_rr('r0l', 'r6l')
    a.label('lsd_l'); a.dec_b('r6l'); a.bmi('lsd_x'); a.mov_b_rr('r6l', 'r0l'); a.bsr16('lp_mine'); a.bne('lsd_l')
    a.mov_b_rr('r6l', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(LAYPAD, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r5l')
    a.mov_b_from_abs(SNAPOF[NLAYER], 'r0h'); a.mov_b_from_abs(SNAPOF[LRED], 'r0l'); a.add_b_rr('r0l', 'r0h'); a.mov_b_rr('r5l', 'r0l'); a.mov_l_imm(SNAPOF[LAYPAD], 1)
    a.bsr16('lp_has'); a.bne('lsd_l'); a.mov_b_rr('r5l', 'r0l'); a.bsr16('lp_free_pad'); a.bra('lsd_l')
    a.label('lsd_x'); a.bsr16('lp_swap'); set_byte(LSNAP, 0); a.pop_l(6); a.pop_l(5); a.rts()

    a.label('lp_mixset')                                        # a mix take is on its pad: the loops go to SNAP, the muted ones stay as loops 2-4, loop 1 is free
    for r in (2, 3, 4, 5, 6): a.push_l(r)
    a.bsr16('lp_snapdrop'); a.bsr16('lp_hdnow'); a.bsr16('lp_save')
    a.mov_w_imm(0x0100, 3)                                      # r3l = old place, r3h = new one
    a.label('lms_i'); lj_bit('r3l'); a.mov_b_from_abs(SNAPOF[LMUTE], 'r0l'); a.and_b_rr('r0h', 'r0l'); a.beq16('lms_n')
    a.mov_l_imm('mix_slot', 4)
    a.label('lms_f'); a.mov_l_ind(4, 6); a.beq('lms_fx'); a.mov_l_ld_disp(4, 4, 5); a.mov_w_disp(8, 4, 2); a.add_l_imm(10, 4)
    a.mov_b_rr('r3l', 'r0l'); a.extu_w(0); a.mulxu_w(2, 0); a.add_l_rr(0, 5); a.mov_b_rr('r3h', 'r0l'); a.extu_w(0); a.mulxu_w(2, 0); a.add_l_rr(0, 6)
    a.label('lms_b'); a.mov_b_ldinc(5, 'r0l'); a.mov_b_st('r0l', 6); a.adds1(6); a.dec_w1(2); a.bne('lms_b'); a.bra('lms_f')
    a.label('lms_fx')
    a.mov_b_rr('r3h', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_rr(0, 5)                                   # er5 = new place
    a.mov_l_imm(LDSTP, 1); a.add_l_rr(5, 1); a.mov_b_imm(0, 'r0l'); a.mov_b_st('r0l', 1)
    a.mov_l_imm(ADC_TAB, 1); a.add_l_rr(5, 1); a.mov_b_ld(1, 'r0l'); a.shlr_b('r0l'); a.mov_l_imm(LFREF, 1); a.add_l_rr(5, 1); a.mov_b_st('r0l', 1)
    a.mov_b_rr('r3l', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm(LLVL, 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l')     # its level by now, x the decay
    a.mov_b_from_abs(LDEC, 'r1l'); a.mov_b_imm(10, 'r1h'); a.sub_b_rr('r1l', 'r1h'); a.mulxu_b('r1h', 0); a.mov_b_imm(10, 'r1l'); a.extu_w(1); a.extu_l(0); a.divxu_w(1, 0)
    a.mov_l_imm(LBASE, 1); a.add_l_rr(5, 1); a.mov_b_st('r0l', 1); a.inc_b('r3h')
    a.label('lms_n'); a.inc_b('r3l'); a.cmp_b_imm(MAX_LAYERS, 'r3l'); a.bne16('lms_i')
    a.mov_b_to_abs('r3h', LMIXN); a.mov_b_rr('r3h', 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('lp_masks', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r0l'); a.and_b_imm(0xFE, 'r0l')
    a.mov_b_to_abs('r0l', LMUTE); set_byte(NLAYER, 0)
    for v in (LFLIVE, LPEND, LJQ, LJLAY): a.mov_b_to_abs('r0l', v)
    a.sub_l(0, 0); a.mov_l_to_abs(0, LAYPH); a.mov_l_from_abs(LTAKE_PH, 0); a.mov_l_to_abs(0, LROT)
    set_byte(LSNAP, 1); a.mov_b_to_abs('r0l', LHAND)
    for r in (6, 5, 4, 3, 2): a.pop_l(r)
    a.rts()

    a.label('mx_extra')                                         # a take starts at LTAKE_PH: how much longer must it run (0 if it is no mix)?
    a.mov_l_imm(BL_X, 0); a.mov_l_to_abs(0, LMIXX)              # v2.42: every take, for the blend
    a.btst_abs(1, LTOPW); a.beq('mxx_nt'); set_byte(LTOPW, 0)    # v2.39: from the top on
    a.mov_w_imm(TOP_MAX_MS, 0); a.bsr16('lp_totop'); a.bhi('mxx_nt'); a.cmp_l_imm(BL_X, 0); a.bcs('mxx_x'); a.mov_l_to_abs(0, LMIXX); a.rts()
    a.label('mxx_nt'); a.btst_abs(0, LMIXT); a.beq('mxx_x')
    a.mov_l_imm(0x8000 // 24 + MIXX_KEEP, 1); a.btst_abs(1, MONO_FLAG); a.bne('mxx_m'); a.btst_abs(7, 0x4277E6); a.beq('mxx_s')      # (song setting, the take's own flag)
    a.label('mxx_m'); a.mov_l_imm(0x8000 // 12 + MIXX_KEEP, 1)
    a.label('mxx_s'); a.mov_l_from_abs(LLEN, 0); a.cmp_l_rr(1, 0); a.bcc('mxx_l'); a.mov_l_rr(0, 1)
    a.label('mxx_l'); a.mov_l_from_abs(LTAKE_PH, 0); a.sub_l(0, 1); a.bls('mxx_x'); a.cmp_l_imm(BL_X, 1); a.bcs('mxx_x'); a.mov_l_to_abs(1, LMIXX)
    a.label('mxx_x'); a.rts()

    a.label('mx_bus')                                           # r0l = 1: loops and input on both buses (the loops x the decay); 0: the loops off the REC bus
    a.push_l(4); a.push_l(5); a.push_l(6); a.mov_b_imm(0, 'r5l'); a.mov_b_rr('r0l', 'r0l'); a.beq('mxb_0')
    a.mov_w_imm(0x0420, 0); a.mov_w_rr(0, 1); a.jsr(COEF_MAKE); a.mov_l_rr(0, 1); a.mov_w_imm(MIXW_IN, 0); a.jsr(COEF_PUT)      # (Roland's sampling on / off sets the input)
    a.mov_b_from_abs(LDEC, 'r0l'); a.extu_w(0); a.extu_l(0); a.mov_l_imm('mx_dec', 1); a.add_l_rr(0, 1); a.mov_b_ld(1, 'r5l')
    a.label('mxb_0'); a.mov_b_rr('r5l', 'r0l'); a.mov_b_imm(4, 'r0h'); a.mov_b_rr('r5l', 'r5l'); a.bne('mxb_c'); a.mov_w_imm(0, 0)
    a.label('mxb_c'); a.mov_w_rr(0, 1); a.jsr(COEF_MAKE); a.mov_l_rr(0, 5)
    for w in RECW: a.mov_l_rr(5, 1); a.mov_w_imm(w, 0); a.jsr(COEF_PUT)
    a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()

    # Roland's four places that give the recorder a voice; a mix take goes round them
    a.label('mx_busy'); a.btst_abs(0, LMIXT); a.bne('mxh_x'); a.push_w(6); a.mov_w_rr(0, 6); a.jmp(0x14E6AA)
    a.label('mxh_x'); a.rts()
    a.label('mx_mon'); a.btst_abs(0, LMIXT); a.bne('mxh_x'); a.push_l(3); a.jmp(0x14EF96)
    a.label('mx_rec'); a.btst_abs(0, LMIXT); a.bne('mxr_go'); a.push_l(6); a.jmp(0x14F0CA)
    a.label('mxr_go')                                           # er0 = entry: as 0x1218CA, but channel 4 with pages of its own
    a.push_l(4); a.push_l(5); a.push_l(6); a.mov_l_rr(0, 4); a.mov_b_imm(1, 'r0l'); a.bsr16('mx_bus')
    a.jsr(0x122BDC); a.mov_l_to_abs(4, 0x422142); a.mov_l_imm(0x42213A, 0); a.jsr(0x109980)
    a.label('mxr_w'); a.btst_abs(5, CH_CTL); a.bne('mxr_w')
    a.mov_l_imm(0x5D0000, 5); a.btst_abs(1, 0x422139); a.beq('mxr_a'); a.mov_l_imm(0x460000, 5)
    a.label('mxr_a'); a.mov_l_imm(0x5E0000, 6); a.btst_abs(2, 0x422139); a.beq('mxr_b'); a.mov_l_imm(0x480000, 6)
    a.label('mxr_b')
    a.mov_l_to_abs(5, REC_SH); a.mov_l_to_abs(5, REC_SH + 16); a.mov_l_rr(5, 0); a.add_l_imm(0x7FF8, 0); a.mov_l_to_abs(0, REC_SH + 4); a.adds4(0); a.adds4(0); a.mov_l_to_abs(0, REC_SH + 20)
    a.mov_l_to_abs(6, REC_SH + 24); a.mov_l_rr(6, 0); a.add_l_imm(0x8000, 0); a.mov_l_to_abs(0, REC_SH + 28)
    a.sub_l(0, 0); a.mov_l_to_abs(0, REC_SH + 12); a.mov_b_to_abs('r0l', REC_SH + 8); a.mov_w_to_abs(0, 0xFFEEF8); a.mov_w_to_abs(0, 0xFFEEFA); a.mov_w_to_abs(0, 0xFFF0D6)
    a.mov_l_imm(0xFFFFFFFF, 1); a.mov_w_to_abs(1, 0x42212E)
    for r in (5, 6): a.mov_l_rr(r, 0); a.sub_l_imm(0x440000, 0); a.shr32(0, 14); a.add_l_imm(PAGE_TAGS, 0); a.mov_l_st(1, 0)      # what those pages held is gone
    a.mov_b_ld_disp(14, 4, 'r0l'); a.mov_b_to_abs('r0l', REC_SH + 9); a.bclr_abs(4, CH_MONO); a.btst_imm(7, 'r0l'); a.beq('mxr_s'); a.bset_abs(4, CH_MONO)
    a.label('mxr_s'); a.bclr_abs(7, 0x422138); set_byte(REC_NEW, 0x10); a.bset_abs(4, CH_NEW); a.bset_abs(5, CH_CTL); a.bset_abs(1, LMIXT)
    a.label('mxr_v'); a.btst_abs(5, CH_CTL); a.bne('mxr_v'); a.pop_l(6); a.pop_l(5); a.pop_l(4); a.rts()
    a.label('mx_stop'); a.btst_abs(1, LMIXT); a.bne('mxs_go'); a.push_l(6); a.jmp(0x14F12E)
    a.label('mxs_go'); a.bclr_abs(1, LMIXT)
    a.label('mxs_w'); a.btst_abs(5, CH_CTL); a.bne('mxs_w')
    set_byte(REC_NEW, 0); a.bset_abs(4, CH_NEW); a.bset_abs(5, CH_CTL)
    a.label('mxs_v'); a.btst_abs(5, CH_CTL); a.bne('mxs_v'); a.bclr_abs(4, CH_MONO); a.bset_abs(7, 0x422138); a.rts()                # and the last block goes to the disk (0x121964)
    a.align2()
    a.label('mix_set'); a.raw(b''.join(v.to_bytes(4, 'big') + n.to_bytes(2, 'big') for v, n in MIX_SET) + bytes(4))
    a.label('mix_slot'); a.raw(b''.join(v.to_bytes(4, 'big') + SNAPOF[v].to_bytes(4, 'big') + n.to_bytes(2, 'big') for v, n in ((LAYPAD, 1), (LAYPH, 4), (LWAVE, 2), (LEND, 4), (LBNK, 1))) + bytes(4))
    a.label('mx_dec'); a.raw(bytes(round(32 * (10 - d) / 10) for d in range(10))); a.align2()

    # ---- debug trace (ENTER on the LOOP page) ----
    a.label('tr_add')                                           # r1l letter, r0 value -> ring (keeps er0, er1)
    a.push_l(2)
    a.mov_b_from_abs(TR_POS, 'r2l'); a.mov_b_imm(3, 'r2h'); a.mulxu_b('r2h', 2); a.extu_l(2); a.add_l_imm(TRACE, 2)
    a.mov_b_st('r1l', 2); a.mov_b_st_disp('r0h', 1, 2); a.mov_b_st_disp('r0l', 2, 2)
    a.push_l(0)                                                 # + ms since the last looper press (max 0xFFFF)
    a.jsr('now_ms0'); a.mov_l_from_abs(LV_T0, 2); a.sub_l(2, 0)
    a.cmp_l_imm(0x10000, 0); a.bcs('lv_tra'); a.mov_l_imm(0xFFFF, 0)
    a.label('lv_tra')
    a.mov_b_from_abs(TR_POS, 'r2l'); a.mov_b_imm(2, 'r2h'); a.mulxu_b('r2h', 2); a.extu_l(2); a.add_l_imm(LV_TRT, 2)
    a.mov_w_st(0, 2)
    a.pop_l(0)
    a.mov_b_from_abs(TR_POS, 'r2l'); a.inc_b('r2l'); a.and_b_imm(TR_N - 1, 'r2l'); a.mov_b_to_abs('r2l', TR_POS)
    a.pop_l(2); a.rts()
    a.label('lv_trfmt_ms')                                      # entry r3l (mod 16) -> "Xdddd " @er1+ (ms, max 9999)
    a.mov_b_rr('r3l', 'r2l'); a.and_b_imm(TR_N - 1, 'r2l'); a.mov_b_imm(3, 'r2h'); a.mulxu_b('r2h', 2)
    a.extu_l(2); a.add_l_imm(TRACE, 2)
    a.mov_b_ld(2, 'r0l'); a.bne('lv_tfl'); a.mov_b_imm(ord('-'), 'r0l')
    a.label('lv_tfl'); a.mov_b_st('r0l', 1); a.adds1(1)
    a.mov_b_rr('r3l', 'r2l'); a.and_b_imm(TR_N - 1, 'r2l'); a.mov_b_imm(2, 'r2h'); a.mulxu_b('r2h', 2)
    a.extu_l(2); a.add_l_imm(LV_TRT, 2); a.mov_w_ld(2, 0)
    a.bsr16('lv_dec4'); putc(' '); a.rts()
    a.label('lv_dec4')                                          # r0 -> 4 decimal digits @er1+ (9999 max; uses er0, r2)
    a.extu_l(0); a.cmp_l_imm(10000, 0); a.bcs('lv_d4'); a.mov_l_imm(9999, 0)
    a.label('lv_d4')
    for d in (1000, 100, 10):
        a.mov_w_imm(d, 2); a.divxu_w(2, 0); a.mov_w_rr(8, 2)                         # r0 = digit, r2 = rest
        a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
        a.mov_w_rr(2, 0); a.extu_l(0)
    a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); a.rts()
    a.label('hex4')                                             # r0 -> 4 hex digits @er1+ (uses r2)
    a.push_l(0); a.mov_b_rr('r0h', 'r0l'); a.bsr16('hex2'); a.pop_l(0)
    a.label('hex2')                                             # r0l -> 2 hex digits @er1+
    a.mov_b_rr('r0l', 'r2l')
    for _ in range(4): a.shlr_b('r2l')
    a.bsr16('hexd')
    a.mov_b_rr('r0l', 'r2l'); a.and_b_imm(0x0F, 'r2l')
    a.label('hexd')
    a.add_b_imm(0x30, 'r2l'); a.cmp_b_imm(0x3A, 'r2l'); a.bcs('hd_ok'); a.add_b_imm(7, 'r2l')
    a.label('hd_ok'); a.mov_b_st('r2l', 1); a.adds1(1); a.rts()
    a.label('tr_fmt')                                           # entry r3l (mod 16) -> "Xhhhh " @er1+
    a.mov_b_rr('r3l', 'r2l'); a.and_b_imm(TR_N - 1, 'r2l'); a.mov_b_imm(3, 'r2h'); a.mulxu_b('r2h', 2)
    a.extu_l(2); a.add_l_imm(TRACE, 2)
    a.mov_b_ld(2, 'r0l'); a.bne('tf_l'); a.mov_b_imm(ord('-'), 'r0l')
    a.label('tf_l'); a.mov_b_st('r0l', 1); a.adds1(1)
    a.mov_b_ld_disp(1, 2, 'r0h'); a.mov_b_ld_disp(2, 2, 'r0l'); a.bsr16('hex4')
    putc(' '); a.rts()
    a.label('lv_vox')                                           # v2.36: "1* P00 V0 O10 M00 L00 D00 C0": loop, * = muted, pad, voice, its owner (10 + pad),
    a.push_l(2); a.push_l(3)                                    # multiplier, level x multiplier, level in the mixer, 1 = Roland fades it out
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LDRAW_T); a.bsr16('gfx_clear')
    a.mov_l_imm(DBGTXT, 1); puts_ram('LOOP VOICES  SLIP '); a.mov_b_from_abs(LMSLIP, 'r0l'); a.bsr16('hex2'); puts_ram(' ENT=SET\0')
    D.text(1, 1, DBGTXT, 'font_tiny')
    for i in range(MAX_LAYERS):
        on, st, nv, cb, ce = (uniq(k) for k in ('vxo', 'vxs', 'vxn', 'vxc', 'vxe'))
        a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(i, 'r0l'); a.bls16('vx_out')
        a.mov_l_imm(DBGTXT, 1); putc(str(i + 1)); a.btst_abs(i, LMUTE); a.bne(on); putc(' '); a.bra(st)
        a.label(on); putc('*'); a.label(st)
        puts_ram(' P'); a.mov_b_from_abs(LAYPAD + i, 'r0l'); a.bsr16('hex2')
        a.mov_b_from_abs(LAYPAD + i, 'r3l'); a.extu_w(3); a.extu_l(3); a.add_l_imm(V_OF_PAD, 3); a.mov_b_ld(3, 'r3l'); a.extu_w(3); a.extu_l(3)
        puts_ram(' V'); a.mov_b_rr('r3l', 'r0l'); a.bsr16('hex2'); a.cmp_b_imm(4, 'r3l'); a.bcc16(nv)
        for ch, base in ((' O', V_OWNER), (' M', V_MULT), (' L', V_EFF)):
            puts_ram(ch); a.mov_l_rr(3, 0); a.add_l_imm(base, 0); a.mov_b_ld(0, 'r0l'); a.bsr16('hex2')
        puts_ram(' D'); a.mov_w_imm(MIX_STEP, 0); a.mulxu_w(3, 0); a.add_l_imm(MIX_LEVEL, 0); a.mov_w_ld(0, 0); a.bsr16('hex2')
        puts_ram(' C'); a.mov_l_rr(3, 0); a.shll_l2(0); a.add_l_imm(V_CB, 0); a.mov_l_ind(0, 0); a.cmp_l_imm(V_CB_NONE, 0); a.beq(cb); putc('1'); a.bra(ce)
        a.label(cb); putc('0'); a.label(ce)
        a.label(nv); putc('\0'); D.text(1, 8 + 6 * i, DBGTXT, 'font_tiny')
    a.label('vx_out'); a.jmp('d_flush')
    a.label('lp_draw_dbg')
    a.mov_b_from_abs(LDEBUG, 'r0l'); a.cmp_b_imm(3, 'r0l'); a.beq16('lv_vox')
    a.push_l(2); a.push_l(3)
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LDRAW_T)
    a.bsr16('gfx_clear')
    a.mov_l_imm(DBGTXT, 1)
    for ch, var in (('M', MSTATE), ('T', LOOPTAKE), ('S', LSTATE), ('N', NLAYER)):
        putc(ch); a.mov_b_from_abs(var, 'r0l'); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); putc(' ')
    putc('L'); a.mov_b_from_abs(LOCK_BYTE, 'r0l'); a.bsr16('hex2'); putc(' ')
    putc('P'); a.mov_b_from_abs(LPEND, 'r0l'); a.bsr16('hex2'); putc('\0')
    D.text(1, 1, DBGTXT, 'font_tiny')
    for line in range(3):                                       # the last 15 events, oldest first
        a.mov_l_imm(DBGTXT, 1)
        for k in range(5):
            ms, nx = uniq('lv_dm'), uniq('lv_dn')
            a.mov_b_from_abs(TR_POS, 'r3l'); a.add_b_imm(1 + 5 * line + k, 'r3l')
            a.mov_b_from_abs(LDEBUG, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq(ms)
            a.bsr16('tr_fmt'); a.bra(nx)
            a.label(ms); a.bsr16('lv_trfmt_ms')
            a.label(nx)
        putc('\0')
        D.text(1, 8 + 6 * line, DBGTXT, 'font_tiny')
    a.mov_b_from_abs(LDEBUG, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq16('lv_dh2')    # help line: which page
    D.text(1, 27, 's_lv_dbg1', 'font_tiny'); a.bra16('lv_dh')
    a.label('lv_dh2'); D.text(1, 27, 's_lv_dbg2', 'font_tiny')
    a.label('lv_dh'); a.jmp('d_flush')

    # ---- LOOP page ----
    LP_STATES = [(LS_EMPTY, 'icon_recring', 's_ls0', 's_lh0'), (LS_REC1, 'icon_recdot', 's_ls1', None),
                 (LS_BUSY, 'icon_recring', 's_ls2', 's_lh2'), (LS_PLAY, 'icon_play', 's_ls3', 's_lh3'),
                 (LS_DUB, 'icon_recdot', 's_ls4', None), (LS_STOP, 'icon_stop', 's_ls5', 's_lh5')]
    a.label('lp_draw')
    a.mov_b_from_abs(LDEBUG, 'r0l'); a.cmp_b_imm(0, 'r0l'); a.bne16('lp_draw_dbg')
    a.push_l(2); a.push_l(3)
    a.jsr('now_ms0'); a.mov_l_to_abs(0, LDRAW_T)
    a.bsr16('gfx_clear')
    for st, icon, lbl, help_ in LP_STATES:                      # icon + state, help line (or meter)
        nx, nb = uniq('lws'), uniq('lwb')
        a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(st, 'r0l'); a.bne16(nx)
        if help_ is None:
            a.mov_l_from_abs(REC_MS, 0); a.btst_imm(1, 'r0h'); a.bne(nb)        # blinking dot
        D.bitmap(1, 1, icon)
        a.label(nb)
        if st == LS_DUB: ml, me = uniq('lwk'), uniq('lwj'); a.btst_abs(0, LMIXT); a.bne(ml); D.text(11, 1, lbl); a.bra(me); a.label(ml); D.text(11, 1, 's_ls6'); a.label(me)
        elif st == LS_PLAY: ml, me = uniq('lwk'), uniq('lwj'); a.btst_abs(0, LTOPW); a.bne(ml); D.text(11, 1, lbl); a.bra(me); a.label(ml); D.text(11, 1, 's_ls7'); a.label(me)
        elif st == LS_EMPTY: ml, me = uniq('lwk'), uniq('lwj'); a.mov_b_from_abs(CNTST, 'r0l'); a.bne(ml); D.text(11, 1, lbl); a.bra(me); a.label(ml); D.text(11, 1, 's_ls8'); a.label(me)
        else: D.text(11, 1, lbl)
        if help_ in ('s_lh0', 's_lh3', 's_lh5'):
            rd, rx = uniq('lwh'), uniq('lwg')
            def tap(one, four):                                 # with 4 loops the tap is a mix
                if one == four: D.text(1, 27, one, 'font_tiny'); return
                tm, te = uniq('lwy'), uniq('lwz'); a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(MAX_LAYERS, 'r0l'); a.bcc(tm); D.text(1, 27, one, 'font_tiny'); a.bra(te)
                a.label(tm); D.text(1, 27, four, 'font_tiny'); a.label(te)
            if help_ == 's_lh3': nt = uniq('lwt'); a.btst_abs(0, LTOPW); a.beq(nt); D.text(1, 27, 's_lht', 'font_tiny'); a.bra16(rx); a.label(nt)
            if help_ == 's_lh0': nt = uniq('lwt'); a.mov_b_from_abs(CNTST, 'r0l'); a.beq(nt); D.text(1, 27, 's_lhc', 'font_tiny'); a.bra16(rx); a.label(nt)
            a.mov_b_from_abs(LRED, 'r0l'); a.bne(rd); a.mov_b_from_abs(LSNAP, 'r0l'); a.cmp_b_imm(2, 'r0l'); a.beq(rd)
            tap(help_, {'s_lh3': 's_lx3', 's_lh5': 's_lx5'}.get(help_, help_)); a.bra(rx)
            a.label(rd); tap(*(('s_lhr0', 's_lhr0') if help_ == 's_lh0' else ('s_lhr', 's_lxr'))); a.label(rx)
        elif help_: D.text(1, 27, help_, 'font_tiny')
        else: emit_meter(27)
        a.label(nx)
    a.mov_l_imm(TXT, 1); puts_ram('DEC '); a.mov_b_from_abs(LDEC, 'r0l'); a.beq('lw_dz'); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)      # "DEC 10%"
    a.label('lw_dz'); puts_ram('0%\0'); D.text(42, 2, TXT, 'font_tiny')
    # big time: the take while recording layer 1, the loop position while running, else the loop length
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_REC1, 'r0l'); a.bne('lw_t1')
    a.mov_l_from_abs(REC_MS, 0); a.bra('lw_t')
    a.label('lw_t1')
    a.btst_abs(0, LRUN); a.beq('lw_t2'); a.mov_l_from_abs(LPHASE, 0); a.bsr16('u2ms'); a.bra('lw_t')
    a.label('lw_t2')
    a.sub_l(0, 0); a.mov_b_from_abs(NLAYER, 'r1l'); a.beq('lw_t'); a.mov_w_from_abs(LLEN_MS, 0)
    a.label('lw_t')
    a.mov_b_from_abs(CNTST, 'r1l'); a.beq('lw_tt'); a.mov_w_from_abs(CNK, 0); a.beq16('lw_td')      # counting: the beat
    a.mov_l_imm(TXT, 1); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); putc('\0'); D.text(112, 1, TXT, 'font_big'); a.bra('lw_td')
    a.label('lw_tt'); a.mov_l_imm(TXT, 1); a.bsr16('fmt_time'); D.text(72, 1, TXT, 'font_big')
    a.label('lw_td')
    # "LEN 4.2S  2/4"
    a.mov_b_from_abs(NLAYER, 'r0l'); a.beq16('lw_noinfo')
    a.mov_l_imm(TXT, 1); puts_ram('LEN ')
    a.mov_w_from_abs(LLEN_MS, 0); a.extu_l(0); a.bsr16('fmt_len'); a.subs1(1)
    a.mov_b_rr('r0l', 'r0l'); a.beq('lw_nos'); putc('S')
    a.label('lw_nos')
    puts_ram(' ')
    a.mov_b_from_abs(NLAYER, 'r0l'); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    puts_ram('/%d\0' % MAX_LAYERS)
    D.text(1, 10, TXT, 'font_tiny')
    a.bra16('lw_noinf2')
    a.label('lw_noinfo')                                        # no loop yet, by bars: "120BPM 4BARS", while it records "BAR 2.3/4"
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_REC1, 'r0l'); a.beq('lw_ibar'); a.mov_b_from_abs(LSYNC, 'r0l'); a.mov_b_from_abs(LCLICK, 'r1l'); a.or_b_rr('r1l', 'r0l'); a.beq16('lw_noinf2')
    a.mov_l_imm(TXT, 1); a.mov_b_from_abs(LBPM, 'r0l'); a.extu_w(0); a.bsr16('fmt_u'); puts_ram('BPM'); a.mov_b_from_abs(LSYNC, 'r0l'); a.beq16('lw_itz'); puts_ram(' '); a.mov_b_from_abs(LBARS, 'r0l'); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1)
    puts_ram('BARS'); a.label('lw_itz'); putc('\0'); a.bra16('lw_itxt')
    a.label('lw_ibar'); a.mov_l_from_abs(LTGT, 0); a.beq16('lw_noinf2')
    a.mov_l_from_abs(REC_MS, 0); a.mov_b_from_abs(LBARN, 'r1l'); a.extu_w(1); a.add_w_rr(1, 1); a.add_w_rr(1, 1); a.mov_w_rr(1, 2); a.mulxu_w(1, 0); a.mov_l_from_abs(LTGMS, 1); a.divxu_w(1, 0)      # beats so far
    a.cmp_w_rr(2, 0); a.bcs('lw_ib1'); a.mov_w_rr(2, 0); a.add_b_imm(0xFF, 'r0l')
    a.label('lw_ib1'); a.mov_b_rr('r0l', 'r2l'); a.mov_l_imm(TXT, 1); puts_ram('BAR '); a.mov_b_rr('r2l', 'r0l'); a.shlr_b('r0l'); a.shlr_b('r0l'); a.add_b_imm(0x31, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); putc('.')
    a.mov_b_rr('r2l', 'r0l'); a.and_b_imm(3, 'r0l'); a.add_b_imm(0x31, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); putc('/')
    a.mov_b_from_abs(LBARN, 'r0l'); a.add_b_imm(0x30, 'r0l'); a.mov_b_st('r0l', 1); a.adds1(1); puts_ram('\0')
    a.label('lw_itxt'); D.text(1, 10, TXT, 'font_tiny')
    a.label('lw_noinf2')
    a.mov_b_from_abs(LTOP, 'r0l'); a.beq('lw_ntop'); D.text(58, 10, 's_ltop', 'font_tiny'); a.label('lw_ntop')
    # layer boxes: running = filled, waiting to start / stopped = outline, recording = blinking
    for i in range(MAX_LAYERS):
        x, y, w, h = 1 + 32 * i, 15, 30, 9
        lbl = 's_L%d' % (i + 1)
        nl, pend, rec, emp, nx = uniq('lwn'), uniq('lwp'), uniq('lwr'), uniq('lwe'), uniq('lwx')
        a.mov_b_from_abs(NLAYER, 'r0l'); a.cmp_b_imm(i, 'r0l'); a.bls16(nl)
        mu = uniq('lwu')
        a.btst_abs(i, LMUTE); a.beq(mu)
        D.frame(x, y, w, h); D.text(x + 7, y + 2, 's_lmute', 'font_tiny'); a.bra16(nx)
        a.label(mu)
        a.btst_abs(i, LPEND); a.bne16(pend)
        a.btst_abs(0, LRUN); a.beq16(pend)
        D.fill(x, y, w, h); D.mode(gfxlib.M_CLR); D.text(x + 11, y + 2, lbl, 'font_tiny'); D.mode(gfxlib.M_SET)
        a.bra16(nx)
        a.label(pend)
        D.frame(x, y, w, h); D.text(x + 11, y + 2, lbl, 'font_tiny'); a.bra16(nx)
        a.label(nl)                                             # r0l = NLAYER
        a.cmp_b_imm(i, 'r0l'); a.bne16(emp)
        a.mov_b_from_abs(LSTATE, 'r0l')
        a.cmp_b_imm(LS_REC1, 'r0l'); a.beq(rec); a.cmp_b_imm(LS_DUB, 'r0l'); a.beq(rec)
        a.cmp_b_imm(LS_BUSY, 'r0l'); a.beq(pend); a.bra16(emp)
        a.label(rec)
        a.mov_l_from_abs(REC_MS, 0); a.btst_imm(1, 'r0h'); a.bne(pend)
        D.fill(x, y, w, h); D.mode(gfxlib.M_CLR); D.text(x + 11, y + 2, lbl, 'font_tiny'); D.mode(gfxlib.M_SET)
        a.bra16(nx)
        a.label(emp)
        D.fill(x, y + h - 1, w, 1); D.text(x + 11, y + 2, lbl, 'font_tiny')
        a.label(nx)
    # loop position bar under the boxes
    a.mov_b_from_abs(LSTATE, 'r0l'); a.cmp_b_imm(LS_REC1, 'r0l'); a.bne('lw_brun'); a.mov_l_from_abs(LTGT, 0); a.beq16('lw_nobar')      # (loop 1 by bars: how far the take is)
    a.mov_l_from_abs(REC_MS, 0); a.mov_l_from_abs(LTGMS, 1); a.cmp_l_rr(1, 0); a.bcs('lw_sh'); a.mov_l_rr(1, 0); a.bra('lw_sh')
    a.label('lw_brun'); a.btst_abs(0, LRUN); a.beq16('lw_nobar')
    a.mov_l_from_abs(LPHASE, 0); a.mov_l_from_abs(LLEN, 1)
    a.label('lw_sh')
    a.cmp_l_imm(0xFFFF, 1); a.bls('lw_div'); a.shlr_l(0); a.shlr_l(1); a.bra('lw_sh')
    a.label('lw_div')
    a.shl32(0, 7); a.divxu_w(1, 0)
    a.mov_b_rr('r0l', 'r2l'); a.beq('lw_nobar')
    a.mov_b_imm(0, 'r1l'); a.mov_b_imm(25, 'r1h'); a.mov_b_imm(1, 'r2h'); a.bsr16('gfx_fill')
    a.label('lw_nobar')
    a.mov_b_from_abs(MSG, 'r0l'); a.cmp_b_imm(4, 'r0l'); a.bcc16('lw_msg')     # a disk message goes before the looper's own
    for k, (plbl, s) in enumerate(LP_MSGS, 1):
        nx = uniq('lwm')
        a.mov_b_from_abs(LMSG, 'r0l'); a.cmp_b_imm(k, 'r0l'); a.bne16(nx)
        D.popup(plbl, len(s))
        a.label(nx)
    a.label('lw_msg'); a.jmp('d_flush')

    # ================= graphics engine + data =================
    gfxlib.emit(a, FB, GMODE)
    a.label('icon_play'); a.raw(gfxlib.bitmap(PLAY_ICON))
    a.label('icon_stop'); a.raw(gfxlib.bitmap(STOP_ICON))
    a.label('lp_masks'); a.raw(bytes([0, 1, 3, 7, 15, 31]))
    for lbl, s in (LP_MSGS + [('s_ls0', 'READY'), ('s_ls1', 'REC'), ('s_ls2', 'SAVE'), ('s_ls3', 'PLAY'),
                              ('s_ls4', 'DUB'), ('s_ls5', 'STOP'), ('s_ls6', 'MIX'), ('s_ls7', 'WAIT'), ('s_ls8', 'COUNT'), ('s_lhc', 'SMPL=CANCEL'), ('s_ltop', 'TOP'), ('s_lht', 'REC AT THE TOP  SMPL=CANCEL'), ('s_lx3', 'SMPL=MIX  A-D=MUTE  <=UNDO'), ('s_lx5', 'SMPL=MIX  <=UNDO  DN=CLEAR'), ('s_lxr', 'SMPL=MIX  <=UNDO  >=REDO'), ('s_lh0', 'SMPL=REC  DIAL=DECAY  ENTER=SET'),
                              ('s_lhr', 'SMPL=DUB  <=UNDO  >=REDO'), ('s_lhr0', 'SMPL=REC  >=REDO  DIAL=DECAY'), ('s_lh2', 'SAVING LAYER...'), ('s_lh3', 'SMPL=DUB  A-D=MUTE  <=UNDO'),
                              ('s_lh5', 'SMPL=DUB  <=UNDO  DN=CLEAR'), ('s_lmute', 'MUTE'), ('s_dbghelp', 'TRACE  ENTER=SETUP')] +
                       [('s_L%d' % (i + 1), 'L%d' % (i + 1)) for i in range(MAX_LAYERS)]):
        a.label(lbl); a.string(s)
    a.align2()
    a.align2()
    a.label('seg_font'); a.raw(seg_font())
    a.label('meter_pat'); a.raw(meter_pattern())
    a.label('meter_tab'); a.raw(meter_table())
    a.label('env_tab'); a.raw(env_table())
    a.label('grid_xy')
    for p in range(16): a.raw(bytes((GRID_X + (p % 4) * 7, GRID_Y + (3 - p // 4) * 7)))
    a.align2()
    a.label('ratio_tab')                                       # pad -> the 3 pitch coefficient values (e0 format)
    for c2, c1, c0 in RATIOS: a.raw(struct.pack('>HHH', c2 << 8, c1 << 8, c0 << 8))
    a.label('pw_pct'); a.raw(struct.pack('>16H', *[round(i * 100 / 16) for i in range(16)]))
    a.label('det_ct'); a.raw(struct.pack('>16H', *[round(i * 100 / OSC_STEPS) for i in range(16)]))
    a.label('osc_tab'); a.raw(OSC_TAB); a.align2()
    for tab in ('t', 'g', 'd2', 'd1', 'd0', 'sel', 'o2a', 'o1a', 'o0a', 'o2b', 'o1b', 'o0b', 'mxs'):   # voice -> DSP word of each field
        a.label('kt_' + tab); a.raw(struct.pack('>%dH' % NV, *[dsp_addr('v%d_%s' % (v, tab)) for v in range(NV)]))
    a.label('rel_ms'); a.raw(struct.pack('>%dH' % len(REL_MS), *REL_MS))
    a.label('inv_ratio'); a.raw(struct.pack('>%dH' % NKEYS, *INV_RATIO))
    a.label('cut_hz'); a.raw(struct.pack('>128H', *CUT_HZ))
    a.label('att_ms'); a.raw(struct.pack('>16H', *ATT_MS))
    for lb, tb in (('la_ms', LA_MS), ('laf_ms', LAF_MS), ('dec_ms', DEC_MS)): a.label(lb); a.raw(struct.pack('>16H', *tb))
    a.label('dec_per'); a.raw(DEC_PER); a.label('fdec_per'); a.raw(FDEC_PER); a.align2()
    def sb_table(lbl, n): a.label(lbl); a.raw(bytes(9 + round((22 - sb_thumb(n)) * top / (n - 3)) for top in range(n - 2)))
    # ---- v2.43 for the touch screen (touch_os.py): Rosetta's pages. 20 bytes a page: number, tabs, 1 = has a list of its tabs / 2 = is a list, 0, the tab's variable, the row's, its tabs, its name.
    # 12 bytes a tab: name, rows (0 = a page of its own kind), how many. 20 bytes a row: variable, name, what to do after a change, the value in words, lowest, highest,
    # bits (1 = the name depends on a variable: that one, then the names; 8 = not from the glass; 40h = only to read), 0
    PNO = dict(lo=P_LSET, ks=P_KSET, dd=P_DDS, rt=P_ROUTE, lb=P_LAB, mf=P_MFX)
    def dl0(v): a.dc_l(v) if v else a.raw(bytes(4))
    a.align2(); a.label('tm_pages')
    for P_ in MAC_PAGES: a.raw(bytes([PNO[P_['pid']], len(P_['tabs']), int(P_.get('menu', True)), 0])); a.dc_l(P_['tab']); a.dc_l(P_['cur']); a.dc_l('tm_t_' + P_['pid']); a.dc_l('s_%snm' % P_['pid'])
    a.raw(bytes([P_HOME, len(TILES), 2, 0])); a.dc_l(CUR); a.dc_l(CUR); a.dc_l('tm_t_home'); a.dc_l('tm_home')
    for no_, ic_ in ((P_MPC, 'mpc'), (P_LOOP, 'loop'), (P_KEYS, 'keys'), (P_TUNE, 'tuner')): a.raw(bytes([no_, 0, 0, 0])); a.dc_l(CUR); a.dc_l(CUR); a.raw(bytes(4)); a.dc_l('t_' + ic_)
    a.raw(b'\xFF\xFF')
    a.label('tm_t_home')
    for ic_, _ in TILES: a.dc_l('t_' + ic_); a.raw(bytes(8))
    for P_ in MAC_PAGES:
        pid = P_['pid']; a.label('tm_t_' + pid)
        for ti, (_, items) in enumerate(P_['tabs']):
            a.dc_l('s_%sd%d' % (pid, ti))
            if isinstance(items, str): a.raw(bytes(8))
            else: a.dc_l('tm_r_%s%d' % (pid, ti)); a.raw(bytes([0, len(items), 0, 0]))
        for ti, (_, items) in enumerate(P_['tabs']):
            if isinstance(items, str): continue
            a.label('tm_r_%s%d' % (pid, ti))
            for i, (lbl, var, lo, hi, ap, disp) in enumerate(items):
                dyn = isinstance(lbl, tuple); a.dc_l(var); a.dc_l(('tm_y_%s%d_%d' if dyn else 's_%si%d_%d') % (pid, ti, i)); dl0(ap if ap != 'ro' else None); a.dc_l(words_of(var, disp))
                if var == MON: hi = 2                            # effect files are for the knob on the unit: the glass keeps OFF / MFX / VOICE
                a.raw(bytes([lo, hi, dyn | (8 if ap in ('cd_go', 'sw_go', 'up_row') else 0x40 if ap == 'ro' else 0), 0]))
        for ti, (_, items) in enumerate(P_['tabs']):
            for i, it in enumerate(items if not isinstance(items, str) else []):
                if isinstance(it[0], tuple):
                    a.label('tm_y_%s%d_%d' % (pid, ti, i)); a.dc_l(it[0][1]); a.raw(bytes([0, len(it[0][2])]))
                    for t_ in range(len(it[0][2])): a.dc_l('s_%si%d_%d_%d' % (pid, ti, i, t_))
    a.label('tm_home'); a.string('ROSETTA'); a.align2()
    for P_ in MAC_PAGES:                                       # scroll thumb y per first row shown
        if len(P_['tabs']) > 3: sb_table('%s_sbm' % P_['pid'], len(P_['tabs']))
        for ti, (_, items) in enumerate(P_['tabs']):
            if not isinstance(items, str) and len(items) > 3: sb_table('%s_sb%d' % (P_['pid'], ti), len(items))
    a.align2()
    a.label('rt_locn')
    for i in range(len(RT_LOC_NAMES)): a.dc_l('s_rtl%d' % i)
    a.label('lse_ln'); a.dc_l('s_lsl0'); a.dc_l('s_lsl1')
    a.label('lse_ck'); [a.dc_l('s_lck%d' % i) for i in range(3)]
    a.label('rt_sldn'); a.dc_l('s_sld0'); a.dc_l('s_sld1')
    a.label('lse_tr'); [a.dc_l('s_lsr%d' % i) for i in range(4)]
    a.label('lse_dec'); a.raw(struct.pack('>%dH' % (LDEC_MAX + 1), *[10 * i for i in range(LDEC_MAX + 1)]))
    a.label('mf_offon'); a.dc_l('s_mfo0'); a.dc_l('s_mfo1')
    a.label('mf_codes')
    for i in range(len(MF_CODE_NAMES)): a.dc_l('s_mfc%d' % i)
    a.label('mf_tgts')
    for i in range(len(MF_TGTS)): a.dc_l('s_mfg%d' % i)
    a.label('mf_c2i'); a.raw(bytes(MF_C2I)); a.align2()
    M_ = mfxdsp
    a.label('mf_ty')
    for i in range(len(M_.TYPES)): a.dc_l('s_mfy%d' % i)
    a.label('mf_fm')
    for i in range(len(M_.FLT_MODES)): a.dc_l('s_mff%d' % i)
    a.label('mf_cr')
    for i in range(len(M_.CRUSH_NAMES)): a.dc_l('s_mfr%d' % i)
    a.label('mf_mm')
    for i in range(len(M_.MOD_MODES)): a.dc_l('s_mfm%d' % i)
    a.label('mf_hz'); a.raw(struct.pack('>128H', *[int(round(M_.cutoff_hz(v))) for v in range(128)]))
    a.label('mf_db'); a.raw(struct.pack('>128H', *[int(round(M_.gain_db(v))) for v in range(128)]))
    a.label('mf_ms'); a.raw(struct.pack('>128H', *[int(round(M_.delay_ms(v))) for v in range(128)]))
    a.label('mf_dtime'); a.raw(struct.pack('>128H', *M_.TAB_DTIME))
    a.label('mf_regt')                                          # [MREGM][slot] -> (base, end) words
    for m_ in range(64):
        for b_, e_ in M_.regions_mask(m_): a.raw(struct.pack('>HH', b_, e_))
    a.label('mf_regp')                                          # [MREGM][slot] -> the WRITE group (0x108B64 long)
    for m_ in range(64):
        for b_, e_ in M_.regions_mask(m_): a.raw(struct.pack('>I', keysdsp.host_image_eram(0x10, b_)))
    a.label('mf_atab')                                          # [slot][entry] -> word address for own_coef
    for s_ in range(3):
        for n_, _, _ in M_.ENTRIES: a.raw(struct.pack('>H', 0x1000 | (MFX_PARAMS['m%d_%s' % (s_, n_)][1] << 2)))
    a.label('mf_cut'); a.raw(bytes(x & 0xFF for hl in M_.TAB_CUT for x in hl))
    a.label('mf_q'); a.raw(bytes(x & 0xFF for hl in M_.TAB_Q for x in hl))
    a.label('mf_wb'); a.raw(bytes(M_.TAB_WB))
    a.label('mf_gain'); a.raw(bytes(x & 0xFF for g in M_.TAB_GAIN for x in g))
    a.label('mf_tone'); a.raw(bytes(M_.TAB_TONE))
    a.label('mf_crush'); a.raw(bytes(x & 0xFF for c in M_.TAB_CRUSH for x in c))
    a.label('mf_lfo'); a.raw(bytes(x for f in M_.TAB_LFO for x in f))
    a.label('mf_ring'); a.raw(bytes(x for f in M_.TAB_RING for x in f))
    a.label('mf_dq'); a.raw(bytes(M_.TAB_DQ))
    a.label('mf_fb'); a.raw(bytes(M_.TAB_FB))
    a.label('mf_mix'); a.raw(bytes(x for m in M_.TAB_MIX for x in m))
    a.label('mf_dep'); a.raw(bytes(x & 0xFF for d in M_.TAB_DEP for x in (d >> 7, d & 0x7F, (-d) >> 7, (-d) & 0x7F)))
    a.label('mf_phq'); a.raw(bytes(x & 0xFF for q in M_.TAB_PHQ for x in q)); a.align2()
    a.label('mf_fld'); a.raw(struct.pack('>128H', *[M_.FL_MIN + (d >> 3) for d in M_.TAB_DEP]))
    a.label('mf_vdef'); a.raw(bytes(M_.VDEF[n] & 0xFF for n in M_.VIDS))
    a.label('mf_ent')                                           # (value id, shift value id or FF, the word's shift)
    for n_, v_, sh_ in M_.ENTRIES:
        w_ = MFX_PARAMS['m0_%s' % n_][1]
        a.raw(bytes((M_.VI[v_], 0xFF if sh_ is None else M_.VI[sh_], (MFX_PROG[w_] >> 8) & 3)))
    a.label('mf_mdef'); a.raw(bytes(x for d in M_.MODE_DEFAULT for x in d))   # MOD MODE -> (RATE, DEPTH, P4-P6)
    V_ = vocdsp                                                 # ---- v2.0 VOICE tables (vocdsp) ----
    def b8(xs): a.raw(bytes(x & 0xFF for x in xs))
    a.align2()
    a.label('mf_eng')
    for i in range(3): a.dc_l('s_mfe%d' % i)
    for i in range(fxfile.MAXF): a.dc_l(FXF['name'])             # whichever it is: its name is the one in RAM
    a.label('mx2_pre')
    for i in range(len(V_.PRESET_NAMES)): a.dc_l('s_mfv%d' % i)
    a.label('mx2_flt'); a.dc_l('s_mfk0'); a.dc_l('s_mfk1')
    a.label('mx2_out'); a.dc_l('s_mfu0'); a.dc_l('s_mfu1')
    a.label('mx2_hz10'); a.raw(struct.pack('>201H', *[10 * v for v in range(201)]))
    a.label('mx2_hz100'); a.raw(struct.pack('>201H', *[100 * v for v in range(201)]))
    a.label('mx2_mfhz'); a.raw(struct.pack('>128H', *[int(round(V_.mf_hz(v))) for v in range(128)]))
    a.label('mx2_fg'); a.raw(struct.pack('>%dH' % V_.KG, *V_.TAB_FG))
    a.label('mx2_mf'); a.raw(struct.pack('>128H', *V_.TAB_MF))
    a.label('mx2_qm8'); a.raw(struct.pack('>161H', *V_.TAB_QM8))
    a.label('mx2_qb'); a.raw(struct.pack('>%dH' % (2 * V_.NHB), *[x for fo in V_.TAB_QB for x in fo]))
    a.label('mx2_qw'); a.raw(struct.pack('>101H', *V_.TAB_QW))
    a.label('mx2_vix'); a.raw(b''.join(struct.pack('>H', VVI[n_]) for n_ in VOX_NAMES))
    a.label('mx2_eqm'); a.raw(struct.pack('>625h', *[x for o in V_.TAB_EQM for x in o]))
    a.label('mx2_atab'); a.raw(b''.join(struct.pack('>H', 0x1000 | (VOX_PARAMS[n_][1] << 2)) for n_ in VOX_NAMES))
    a.label('mx2_sh'); a.raw(bytes((VOX_PROG[VOX_PARAMS[n_][1]] >> 8) & 3 for n_ in VOX_NAMES))
    a.label('mx2_bidx'); b8([x for row in V_.TAB_BIDX for x in row])
    a.label('mx2_ka'); b8(V_.TAB_KA)
    a.label('mx2_kr'); b8(V_.TAB_KR)
    a.label('mx2_nsr'); b8(V_.TAB_NSR)
    a.label('mx2_nst'); b8(V_.TAB_NST)
    a.label('mx2_lmt'); b8(V_.TAB_LMT)
    a.label('mx2_lmrel'); b8([x for t in V_.TAB_LMREL for x in t])
    a.label('mx2_lmv'); b8(V_.TAB_LMV)
    a.label('mx2_dsl'); b8([x for t in V_.TAB_DSL for x in t])
    a.label('mx2_dst'); b8(V_.TAB_DST)
    a.label('mx2_e0'); b8([x for t in V_.TAB_E0 for x in t])
    a.label('mx2_e2'); b8([x for t in V_.TAB_E2 for x in t])
    a.label('mx2_eqx'); b8([x for o in V_.TAB_EQX for x in o])
    a.label('mx2_eql'); b8([x for o in V_.TAB_EQL for x in o])
    a.label('mx2_eqh'); b8([x for o in V_.TAB_EQH for x in o])
    a.label('mx2_hpl'); b8([x for t in V_.TAB_HPL for x in t])
    a.label('mx2_pan'); b8([x for t in V_.TAB_PAN for x in t])
    a.label('mx2_pret'); b8([V_.preset_ui(i)[k] for i in range(len(V_.PRESET_NAMES)) for k in V_.UI_KEYS])
    a.align2()
    a.label('mf_fmix'); a.raw(bytes(x for m in M_.TAB_FMIX for x in m))
    a.label('mf_phw'); a.raw(bytes(M_.TAB_PHW)); a.align2()
    a.label('mf_fman'); a.raw(struct.pack('>128H', *M_.TAB_FMAN))
    a.label('mf_phm'); a.raw(struct.pack('>128H', *M_.TAB_PHM))
    a.label('mf_phg'); a.raw(struct.pack('>128H', *M_.TAB_PHG))
    a.label('mf_pdef'); a.raw(bytes(x for t in range(M_.NTYPES) for x in M_.P_DEFAULT[t]))
    a.label('mf_pmax'); a.raw(bytes(x for t in range(M_.NTYPES) for x in M_.P_MAX[t])); a.align2()
    a.label('mf_padm'); a.dc_l('s_mfp0'); a.dc_l('s_mfp1')
    a.label('led_codes'); a.raw(bytes(LED_CODES)); a.align2()
    a.label('lfo_inc'); a.raw(struct.pack('>16H', *LFO_INC))
    a.label('vib_ct'); a.raw(struct.pack('>17H', *VIB_CT))
    a.label('ratio_fine')                                      # key * 16 + 1/16 semitone -> the 3 pitch fields (e0 format)
    for c2, c1, c0 in RATIO_FINE: a.raw(struct.pack('>HHH', c2 << 8, c1 << 8, c0 << 8))
    a.label('arp_step'); a.raw(struct.pack('>%dH' % len(ARP_STEP), *ARP_STEP))
    a.label('arp_bpm'); a.raw(struct.pack('>%dH' % len(ARP_BPM), *ARP_BPM))
    a.label('arp_gt'); a.raw(struct.pack('>%dH' % len(ARP_GATE), *ARP_GATE))
    a.label('arp_mn')
    for i in range(len(ARP_MODES)): a.dc_l('s_arm%d' % i)
    a.label('us_tab'); a.raw(bytes(x & 0xFF for x in US_TAB)); a.align2()
    a.label('vm_nm')
    for i in range(len(VM_NAMES)): a.dc_l('s_vmn%d' % i)
    a.label('lfo_wn')
    for i in range(len(LFO_WAVES)): a.dc_l('s_lfw%d' % i)
    a.label('lfo_rn')
    for i in range(len(LFO_HZ)): a.dc_l('s_lfr%d' % i)
    a.label('bl_tab'); a.raw(struct.pack('>18H', *[(7 << n >> 2) & 0xFFFF for n in range(18)]))   # comet frames
    a.label('vu_map')                                           # level 0..127 -> lit pads (4.5 dB each) as bits
    a.raw(bytes(0 if v == 0 else (1 << max(0, min(8, round(8 + 20 * math.log10(v / 127) / 4.5)))) - 1 for v in range(128)))
    a.align2()
    a.label('sg_bits')                                          # per free bit: LCD RAM word address, bit mask
    for row, w, b in SEG_FREEBITS: a.raw(struct.pack('>IH', (SEG_ROW0 if row == 0 else SEG_ROW1) + 2 * w, 1 << b))
    a.label('sg_info')                                          # per free bit: row * 16 + word, bit, 0
    for row, w, b in SEG_FREEBITS: a.raw(bytes([row * 16 + w, b, 0]))
    a.align2()
    a.label('bit16'); a.raw(struct.pack('>16H', *[1 << i for i in range(16)]))
    a.label('lab_chn')
    for i in range(len(LAB_CH_NAMES)): a.dc_l('s_lbc%d' % i)
    a.label('rt_pren')
    for i in range(len(RT_PRESETS)): a.dc_l('s_rtp%d' % i)
    a.label('cd_ny'); a.dc_l('s_cdn'); a.dc_l('s_cdy')
    a.label('up_aa'); a.dc_l('s_upask'); a.dc_l('s_upaut')
    a.label('lb_onof'); a.dc_l('s_mfo0'); a.dc_l('s_mfo1')
    a.label('lb_dtyp'); a.dc_l('s_dty0'); a.dc_l('s_dty1')
    a.label('lb_cflt')
    for i in range(len(CF_FAULTS)): a.dc_l('s_cfl%d' % i)
    a.label('lb_crby')
    for i in range(len(CF_READERS)): a.dc_l('s_crb%d' % i)
    a.align2()
    a.label('f_hi'); a.raw(bytes(F_HI)); a.label('f_lo'); a.raw(bytes(F_LO))
    a.label('q_hi'); a.raw(bytes(Q_HI)); a.label('q_lo'); a.raw(bytes(Q_LO))
    a.label('att_per'); a.raw(ATT_PER); a.label('att_inc'); a.raw(ATT_INC)
    a.label('vel_tab'); a.raw(VEL_TAB)
    a.label('rel_step'); a.raw(REL_STEP)
    a.align2()
    for ic, label in TILES: a.label('t_' + ic); a.string(label)
    for i, s in enumerate(SMODE_NAMES): a.label('sm%d' % i); a.string(s)
    for lbl, s in POPUPS: a.label(lbl); a.string(s)
    for lbl, s in (('s_ramwarn', 'RAM!'),
                   ('s_wait4', 'WAIT'), ('s_rechelp', 'PAD=STOP  EXIT=CANCEL'),
                   ('s_waithelp', 'PLAY TO START  EXIT=CANCEL'), ('s_take', 'TAKE'), ('s_gt', '>'), ('s_S', 'S'),
                   ('s_donehelp', 'ENTER=KEEP PAD=MOVE EXIT=CANCEL'),
                   ('s_seg0', ' ROSETTA OS'), ('s_seg1', '  VER ' + VER_TXT),
                   ('s_pad', 'PAD'), ('s_rec', 'REC'), ('s_start', 'START'),
                   ('s_nextfree', 'NEXT FREE'), ('s_youhit', 'YOU HIT'), ('s_nopad', '--'),
                   ('s_used', ' USED'), ('s_empty', ' EMPTY'),
                   ('s_instant', 'INSTANT'), ('s_wait', 'ON SIGNAL'), ('s_mpchelp', 'ENTER/SAMPLE=REC'),
                   ('s_armed', 'HIT A PAD'), ('s_cancel', 'EXIT=CANCEL'),
                   ('s_looper', 'LOOPER'), ('s_keys', 'KEYBOARD'),
                   ('s_soon', 'COMING SOON'), ('s_exithelp', 'EXIT=HOME'),
                   ('s_kbank', 'BANK'), ('s_kpad', 'PAD'), ('s_kset', 'KEYS SOUND'), ('s_more', '>'), ('s_khelp', 'DIAL=BANK  HIT A PAD'), ('s_kbsel', 'PAD=BANK PAD BANK=+16'), *MAC_STRS, ('s_lbhelp', 'PRESS ANY BUTTON  EXIT=HOME'), ('s_ledall', 'ALL ON'), ('s_ledhelp', '</>=STEP UP=RUN/ALL DN=STOP'), ('s_ledchase', 'CHASE...'), ('s_sghelp1', '</>=NEXT BIT  UP=ALL  DOWN=ONE'), ('s_sghelp2', 'WATCH THE 7-SEGMENT LINE'), ('s_vuhelp1', 'PADS 1-8 = LEFT  9-16 = RIGHT'), ('s_vuhelp2', 'THE INPUT METER ON THE PADS'), ('s_ksamp', 'SAMPLING...'),
                   ('s_kwait', 'EXIT=CANCEL'), ('s_kplay', 'PLAY SRC'), ('s_kphelp', 'SHIFT+EXIT=PICK  UP/DN'), ('s_krel', 'REL')):
        a.label(lbl); a.string(s)
    for lbl, s in STRS_LEAD + STRS_MFX + STRS_LOOP: a.label(lbl); a.string(s)        # the lanes' strings
    a.label('sw_q1'); a.string('Save Current Song?'); a.label('sw_q2'); a.string('LEAVE THE CARD IN!')
    a.align2(); a.label('sw_qtab')                                                   # = SONG_Q with another second line
    a.raw(bytes.fromhex('5808000500780016000f0048')); a.dc_l('sw_q1'); a.raw(bytes.fromhex('000f0050')); a.dc_l('sw_q2'); a.raw(bytes.fromhex('78000002000000b1f800000000000000'))
    return a.assemble(), a.labels


def main(raw, outdir):
    img = bytearray(open(raw, 'rb').read()[:SIZE]); check(img)
    assert struct.unpack('>H', img[0x0E:0x10])[0] == 1050
    o = 0x626BE; assert img[o:o + 16] == b'System Edit Menu'; img[o:o + 16] = b'JunksmithWizard!'
    blob, labels = build()
    off = CODE_BASE - 0x100000
    assert not any(img[off:off + len(blob)]), 'target flash not empty'
    img[off:off + len(blob)] = blob
    tab = keysdsp.rom_table(DSP_PROG)                          # the DSP1 program, 708 words x 3 bytes
    o = DSP_BASE - 0x100000
    assert not any(img[o:o + len(tab)]), 'DSP table flash not empty'
    img[o:o + len(tab)] = tab
    assert DSP_BASE + len(tab) <= MFX_BASE
    tab = keysdsp.rom_table(MFX_PROG)                          # MFX: same layout (from word 0x3C)
    o = MFX_BASE - 0x100000
    assert not any(img[o:o + len(tab)]), 'MFX table flash not empty'
    img[o:o + len(tab)] = tab
    assert MFX_BASE + len(tab) <= VOX_BASE
    tab = keysdsp.rom_table(VOX_PROG)                          # v2.0 VOICE: same layout (MFX lane)
    o = VOX_BASE - 0x100000
    assert not any(img[o:o + len(tab)]), 'VOICE table flash not empty'
    assert VOX_BASE == 0x1B9200 and VOX_BASE + len(tab) <= 0x1B9B00 < 0x1C0000, 'VOICE table: 0x1B9200-0x1B9AFF (ledger)'
    img[o:o + len(tab)] = tab
    import types
    tuner.apply(img, types.SimpleNamespace(**globals()), labels)                         # v2.25: own code + its DSP program

    for w_, (old_, new_) in mfxdsp.DSP0_RET.items():            # v2.01: FX slot 2 / 3 returns (see mfxdsp)
        o = 0x51FE2 + 3 * w_; E_ = mfxdsp.esp
        assert bytes(img[o:o + 3]) == E_.dsp_to_rom(E_.encode(0x24, old_, 1, 64)).to_bytes(3, 'big'), 'DSP0 word %03X' % w_
        img[o:o + 3] = E_.dsp_to_rom(E_.encode(0x24, new_, 1, 64)).to_bytes(3, 'big')

    def patch_screen(idx, want_handler, new_handler, params=None, page=None):
        e = SCREEN_TABLE - 0x100000 + 22 * idx
        fl, h, pa, pg, x, par = struct.unpack('>IIIIIH', img[e:e + 22])
        assert h == want_handler, 'screen %x handler %x' % (idx, h)
        img[e:e + 22] = struct.pack('>IIIIIH', fl, new_handler,
                                    pa if params is None else params, pg if page is None else page, x, par)
    patch_screen(SCREEN, 0x13D224, labels['menu'], params=0xFFFFFFFF, page=0)
    patch_screen(MSG_SCREEN, MSG_HANDLER, labels['scr_msg'])          # v1.99b: EXIT leaves the disk message
    patch_screen(SCR_RECORD, STOCK_SCR22, labels['w22'])
    patch_screen(SCR_DONE, STOCK_SCR23, labels['w23'])
    for sites, target, ours in ((PATCH_VT, VT_SWITCH, 'lp_vt'), (PATCH_OFF, ALL_PADS_OFF, 'lp_off')):
        for s in sites:                         # looper takes must not stop the playing layers
            o = s - 0x100000
            assert img[o:o + 4] == bytes([0x5E]) + target.to_bytes(3, 'big'), 'site %X' % s
            img[o + 1:o + 4] = labels[ours].to_bytes(3, 'big')
    o = UPD_EJECT - 0x100000                    # v2.16: the updater ejects, then flashes and restarts; the drive did not come back from that
    assert bytes(img[o:o + 8]) == bytes.fromhex('5e4003985e4005bc'), 'update eject site'
    img[o:o + 4] = b'\x5e' + labels['drive_sig'].to_bytes(3, 'big')           # v2.21: back to its power-on registers instead
    o = SONG_Q_SITE - 0x100000                  # mov.l #SONG_Q,er1 -> jsr sw_quest; nop
    assert bytes(img[o:o + 6]) == b'\x7a\x01' + struct.pack('>I', SONG_Q), 'save question site'
    img[o:o + 6] = b'\x5e' + labels['sw_quest'].to_bytes(3, 'big') + bytes(2)
    for s, old, lbl, op in SV_HOOKS:            # v2.44: the voices' disk work while a take is stored
        o = bytes.fromhex(old); assert bytes(img[s - 0x100000:s - 0x100000 + len(o)]) == o, 'code at %06X changed?' % s
        img[s - 0x100000:s - 0x100000 + len(o)] = bytes([op]) + labels[lbl].to_bytes(3, 'big') + bytes(len(o) - 4)
    for s, old, lbl in MIX_HOOKS:               # v2.38: a mix take records without a voice
        o = s - 0x100000; assert bytes(img[o:o + 4]) == bytes.fromhex(old), 'mix hook %X' % s
        img[o:o + 4] = b'\x5a' + labels[lbl].to_bytes(3, 'big')
    o = STRIPS_SITE - 0x100000; assert bytes(img[o:o + 4]) == bytes.fromhex('790c1fff'), 'strips site'        # v2.46
    img[o:o + 4] = b'\x5e' + labels['pads_mid'].to_bytes(3, 'big')
    for s, tgt, lbl in ((BOOT_SITE, DISK_CHECK, 'boot_disk'), (MAIN_SITE, DRIVE_CHECK, 'cp_main'), (POLL_SITE, MEDIA_STATUS, 'cp_poll')):      # v2.45
        o = s - 0x100000; assert bytes(img[o:o + 4]) == b'\x5e' + tgt.to_bytes(3, 'big'), 'site %X' % s
        img[o:o + 4] = b'\x5e' + labels[lbl].to_bytes(3, 'big')
    o = BLKWR_SITE - 0x100000                   # mov.w r6,r0; extu.l er0; dec.l #2,er0 -> jsr blk_new; nop
    assert bytes(img[o:o + 6]) == bytes.fromhex('0d6017701bf0'), 'block writer site'
    img[o:o + 6] = b'\x5e' + labels['blk_new'].to_bytes(3, 'big') + bytes(2)
    o = PADBUS_SITE - 0x100000                  # btst #3,@SAMPLING -> jsr lp_bus; nop; nop (the beq after it stays)
    assert bytes(img[o:o + 10]) == bytes.fromhex('6a30004277d073304702'), 'pad bus site'
    img[o:o + 8] = b'\x5e' + labels['lp_bus'].to_bytes(3, 'big') + bytes(4)
    o = CD_SITE - 0x100000                      # mov.w @CD_FLAG,r0; bsr CD_SAVE_EJECT -> jsr cd_eject; nop; nop
    assert bytes(img[o:o + 8]) == bytes.fromhex('6b200042740c55bc'), 'eject site'
    img[o:o + 8] = b'\x5e' + labels['cd_eject'].to_bytes(3, 'big') + bytes(4)
    for grp, stock, lbl in ((1, STOCK_G1, 'g1'), (2, STOCK_G2, 'g2'), (3, STOCK_G3, 'g3'), (6, STOCK_G6, 'g6'), (8, STOCK_G8, 'g8')):
        k = KEYGROUP_TABLE - 0x100000 + 4 * grp
        assert struct.unpack('>I', img[k:k + 4])[0] == stock
        img[k:k + 4] = struct.pack('>I', labels[lbl])
    for addr, orig, gl, kind in GATES:          # Roland's DSP writers check our gate first
        o = addr - 0x100000
        assert bytes(img[o:o + 4]) == bytes.fromhex(orig), 'gate site %X' % addr
        img[o:o + 4] = bytes([0x5A]) + labels[gl].to_bytes(3, 'big')
    o = MIDI_TABLE - 0x100000                   # MIDI note-off / note-on handlers -> our trampolines
    assert struct.unpack('>II', img[o:o + 8]) == (STOCK_M_OFF, STOCK_M_ON), 'MIDI handler table'
    img[o:o + 8] = struct.pack('>II', labels['m_off_tr'], labels['m_on_tr'])
    o = MIDI_CC_SLOT - 0x100000                 # v1.99: control change -> m_cc_tr (channel 16 = talk-back)
    assert struct.unpack('>I', img[o:o + 4])[0] == STOCK_M_CC, 'MIDI CC slot'
    img[o:o + 4] = struct.pack('>I', labels['m_cc_tr'])
    o = GETKEY_CALL - 0x100000                  # v1.98 remote keys: the dispatcher asks rk_getkey first
    assert bytes(img[o:o + 4]) == bytes([0x5E]) + GETKEY.to_bytes(3, 'big'), 'key dispatcher call site'
    img[o:o + 4] = bytes([0x5E]) + labels['rk_getkey'].to_bytes(3, 'big')
    assert CODE_BASE + len(blob) < wu_os.BASE and wu_os.BASE + wu_os.ROOM <= ANIM_BASE
    wu_os.apply(img, dict(now=labels['now_ms0'], page=PAGE, home=P_HOME, cur=CUR_SCREEN, screen=SCREEN, busy=(MSTATE, LRUN, KACTIVE), cmd=DISK_CMD,
                          force=FORCE_SCREEN, state=DISK_STATE, check=DISK_CHECK, go=DISK_GO, sig=labels['drive_sig'], late=DLATE))
    TOUCH = touch_os.apply(img, dict(now=labels['now_ms0'], screen=SCREEN, reg=RM_REG, pages=labels['tm_pages'], page=PAGE, menu=KDMENU, menusel=KDMSEL, draw=labels['draw'], remkey=wu_os.REMKEY, msg=MSG, rkr=RKR, rkw=RKW, rkq=RKQ, busy=(MSTATE, DISK_CMD)))
    def ram_init(a):                        # once per power-on, before the animation
        a.mov_l_imm(MAGIC, 0); a.mov_l_to_abs(0, CANARY)
        a.mov_b_imm(0, 'r0l')
        for v in RAM_VARS: a.mov_b_to_abs('r0l', v)
        a.mov_b_imm(SM_CLASSIC, 'r0l'); a.mov_b_to_abs('r0l', SMODE)
        a.mov_b_imm(NO_PAD, 'r0l'); a.mov_b_to_abs('r0l', SELPAD)
        a.mov_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', HIST_DIV)
        a.mov_b_imm(0, 'r0l')
        for i in range(NV): a.mov_b_to_abs('r0l', VSTATE + i)
        a.mov_b_imm(0xFF, 'r0l'); a.mov_b_to_abs('r0l', KROUTE)
        for i in range(NV): a.mov_b_to_abs('r0l', VPAD + i)
        a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', MWR); a.mov_b_to_abs('r0l', MRD)
        a.mov_b_imm(KREL_DEFAULT, 'r0l'); a.mov_b_to_abs('r0l', KREL)
        a.mov_b_imm(0, 'r0l'); a.mov_b_to_abs('r0l', KACTIVE); a.mov_b_to_abs('r0l', KDIRTY)
        for v_ in (KATT, KREV, KSCUR, KAEP, KGATE, KLOOP, KBSEL): a.mov_b_to_abs('r0l', v_)
        a.mov_b_imm(1, 'r0l'); a.mov_b_to_abs('r0l', KTHRU)
        for v_, val_ in ((KMXS, 16), (KMXSAW, 0), (KMXPUL, 0), (KPW, 8), (KMXTRI, 0), (KMXUNI, 0), (KDET, 2), (KOCT, 2), (KDCUR, 0)):
            a.mov_b_imm(val_, 'r0l'); a.mov_b_to_abs('r0l', v_)
        for v_, val_ in ((KDTAB, 0), (KDEC, 0), (KSUS, 16), (KFENV, 0), (KFDEC, 6), (KLAA, 0), (KLAF, 6), (KFE_CUR, 0),
                         (KDMENU, 0), (KDMSEL, 0), (KDTOP, 0), (RTAB, 0), (RCUR, 0), (RPRE, 0), (KSTEP, 1), (LTAB, 0), (LCURX, 0), (LCH, 9), (MON, 0), (MLOADED, 0), (MTAB, 0), (MFCUR, 0), (LEDIX, 0), (LEDON, 0), (LEDAUTO, 0), (SGI, 0), (SGMODE, 0), (SGLIT, 0), (VULIT, 0), (KSTAB, 0), (BLSTEP, 0), (MPADS, 0), (MBYP, 0), (MPLIT, 0), (BTON, 0), (MTYPE, 0), (MTYPE + 1, 0), (MTYPE + 2, 0), (MREGM, 0),
                         *((MP + i_, 0) for i_ in range(9)),
                         (GOFF, 0), (GOFF + 1, 0), (KLFW, 0), (KLFR, 6), (KLFP, 0), (KLFF, 0), (KLFL, 0), (KLFD, 0), (TREMF, 64), (FLFO, 0),
                         (LFO_OFF, 0), (LFO_V, 0), (LFO_SH, 0), (LFO_PP, 0),
                         (KARP, 0), (KARR, 6), (KARG, 1), (KARO, 1), (AN, 0), (ACUR, 0xFF), (AOFF, 0),
                         (KVM, 0), (KGL, 0), (KUS, 6), (MV, 0xFF), (MHN, 0), *((VDET + i, 0) for i in range(NV)),
                         (MSLOT, 12), (MSLOT + 1, 0), (MSLOT + 2, 0), (MLVL, 64), (MLVL + 1, 64), (MLVL + 2, 64),
                         *((MCTRL + i, 0) for i in range(6)), *((MCLAST + i, 0xFF) for i in range(6))):
            a.mov_b_imm(val_, 'r0l'); a.mov_b_to_abs('r0l', v_)
        a.mov_b_imm(0, 'r0l')
        for v_ in range(NV): a.mov_b_to_abs('r0l', VLAS + v_)
        for v_, val_ in INIT_LEAD + INIT_MFX + INIT_LOOP:                           # the lanes' power-on values
            a.mov_b_imm(val_, 'r0l'); a.mov_b_to_abs('r0l', v_)
        a.mov_b_imm(0, 'r0l')
        for v_ in (wu_os.REMKEY, wu_os.SECS): a.mov_b_to_abs('r0l', v_)
        a.mov_b_from_abs(wu_os.AUTO_DEF, 'r0l'); a.jsr(labels['up_set'])            # v2.23
    # v2.45: a key pressed during the animation ends it. What is down in the first third of a second was held at power-on: it does not skip, it makes the start go Roland's way
    kt = [struct.unpack('>H', img[KEY_TABLE - 0x100000 + 2 * i:][:2])[0] for i in range(80)]
    kmask = bytes(sum(1 << b for b in range(8) if kt[8 * n + b]) for n in range(10))
    def key_base(a):
        ram_init(a); a.mov_b_imm(0, 'r0l')
        for i in range(10): a.mov_b_to_abs('r0l', BKPREV + i)
        a.mov_b_imm(KEY_HELD_LOOKS, 'r0l'); a.mov_b_to_abs('r0l', BKN)
    def key_poll(a, skip):                  # every 10 ms; uses r0-r3
        a.mov_l_from_abs(0xE00040, 0); a.mov_l_to_abs(0, BKCUR); a.mov_l_from_abs(0xE00044, 0); a.mov_l_to_abs(0, BKCUR + 4)      # as the boot ROM reads them (0x9B82)
        a.mov_b_from_abs(0xFFFF54, 'r0h'); a.mov_b_from_abs(0xFFFF5F, 'r0l'); a.not_b('r0h'); a.not_b('r0l'); a.mov_w_to_abs(0, BKCUR + 8)
        a.mov_l_imm(BKCUR, 1); a.mov_l_imm(BKPREV, 2); a.mov_l_imm('an_mask', 3);
        a.push_l(4); a.push_l(5); a.mov_b_imm(10, 'r4h'); a.mov_b_imm(0, 'r4l')
        a.label('ak_l'); a.mov_b_ldinc(1, 'r0l'); a.mov_b_ldinc(3, 'r0h'); a.and_b_rr('r0h', 'r0l'); a.mov_b_ld(2, 'r5l'); a.mov_b_st('r0l', 2); a.adds1(2)
        a.not_b('r5l'); a.and_b_rr('r5l', 'r0l'); a.or_b_rr('r0l', 'r4l'); a.dec_b('r4h'); a.bne('ak_l')
        a.mov_b_rr('r4l', 'r0l'); a.pop_l(5); a.pop_l(4)
        a.mov_b_from_abs(BKN, 'r0h'); a.beq('ak_late'); a.dec_b('r0h'); a.mov_b_to_abs('r0h', BKN)
        a.mov_b_from_abs(BOOTHELD, 'r0h'); a.or_b_rr('r0l', 'r0h'); a.mov_b_to_abs('r0h', BOOTHELD); a.bra('ak_x')
        a.label('ak_late'); a.mov_b_rr('r0l', 'r0l'); a.bne16(skip)
        a.label('ak_x')
    ablob, alabels = bootanim.patch(img, ANIM_BASE, key_base, key_poll, lambda a: (a.label('an_mask'), a.raw(kmask)))
    assert ANIM_BASE + len(ablob) < DSP_BASE
    p = SPLASH2_AT - 0x100000
    assert bytes(img[p:p + len(SPLASH2_WAS)]) == SPLASH2_WAS, 'splash 2 code changed?'
    img[p:p + len(SPLASH2_NEW)] = SPLASH2_NEW

    v = struct.pack('>H', VERSION)
    for o in VER_HDR: img[o:o + 2] = v
    img[VER_CODE:VER_CODE + 2] = v
    assert not any(img[0xBF400:0xBFFD9]), 'this flash is reserved for the Neo screen patch'
    check(img)
    os.makedirs(outdir, exist_ok=True)
    open(os.path.join(outdir, 'sp808_v10.bin'), 'wb').write(img)
    open(os.path.join(outdir, 'SP808.PRG'), 'wb').write(struct.pack('>II', 0x100000, 0x1C0000) + img)
    print('v1.0 built: %d bytes at 0x%X + boot anim %d bytes at 0x%X + DSP1 program %d bytes at 0x%X, version %d'
          % (len(blob), CODE_BASE, len(ablob), ANIM_BASE, len(tab), DSP_BASE, VERSION))
    for k in ('menu', 'draw', 'take_key', 'start_rec', 'g1', 'pick', 'assign', 'w22', 'w23', 'keep', 'g8', 'g2',
              'rec_idle', 'rec_draw', 'done_draw', 'seg_tick', 'lp_press', 'lp_layer_done', 'lp_draw',
              'keys_enter', 'keys_load', 'keys_sample', 'keys_idle', 'keys_note_on', 'd_keys'):
        print('  %-10s 0x%X' % (k, labels[k]))


if __name__ == '__main__':
    main(*sys.argv[1:3])
