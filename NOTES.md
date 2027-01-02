# SP-808 OS v1.050 reverse engineering

Source: SP808v1050.zip (Roland) → upd/ (8 SMFs + README).
Output: `sp808_v1050_raw.bin`, the decoded flash image (0xC0004 bytes, including a 4-byte overhang).
Scripts are in the session scratchpad (msgs.py, build.py). Move them here if we keep going.

## Container (solved)
- SMF type 0, 2260 Roland DT1 SysEx messages: `F0 41 00 7C 12 <a0 a1 a2 a3> <body> <ck> F7`. All checksums OK.
- Control addresses:
  - `01 02 00 00` = file start/end marker (`00 00 00 00 nn 07 00` start / `.. 7F` end, nn = file index 0-7)
  - `01 03 00 00` = version string "SP-808 Ver 1.050 ..."
  - `01 00 00 00` = 20-byte block header
  - `01 01 00 00` = end of the whole transfer, body `00 00 00 00 23`; meaning of 0x23 unknown
- Data address `00 00 01 PP`, where PP = 64 KB page.
  - Body = 4 nibbles of offset within the page + 224 bytes of 7-bit data.
  - The 7-bit data is in groups of 8: 7 data bytes then 1 MSB byte. The MSB byte's bit6 belongs to the 1st byte, down to bit0 for the 7th.
  - Each message decodes to 196 bytes.
- **NOT compressed, NOT encrypted.** My first "looks compressed" read was wrong; it came from unpacking with the wrong bit order.

## Image layout
| image off | CPU addr (inferred) | what |
|---|---|---|
| 0x00000 | 0x100000 | header: `5A126616 "TS25ESYS" 004C041A 61040F00 000C0000 "RolandEC"` |
| 0x00020 | 0x100020 | code starts right away (stm/mov.l...) |
| ..0x6B000 | ..0x16B000 | end of code + data (~428 KB) |
| 0xBFFDA | 0x1BFFDA | `FF x6`, then a copy of the header at 0xBFFE0 (end-of-region marker) |

- Load base is 0x100000: JSR @aa:24 targets cluster at 0x10xxxx-0x16xxxx.
- The OS region is 0x100000-0x1BFFFF (768 KB, the 0x000C0000 in the header).
- The boot block / MIDI updater is NOT in this file. It is probably 0x000000-0x0FFFFF (internal ROM or a protected flash block), and survives updates.
- RAM refs are at 0x40xxxx-0x43xxxx (external RAM at 0x400000). 0xFFFFxx = on-chip I/O.

## CPU
- **Hitachi H8S/2xxx family.**
  - STM/LDM opcodes (`01 10 6D F2`, `01 20 6D F4`) exist only on H8S.
  - 24-bit absolute addressing.
  - `54 70` rts, `5E` jsr, `7A 0r` mov.l #imm.
- The exact part is unknown; read the chip on the board.
- Ghidra: stock may not have H8S. Use a community H8/H8S SLEIGH module, or IDA (it has H8S).

## Interesting strings
- Internal codename **TS25** ("TS25ESYSTEMPRMxxBAK", "TS25ESYS  Saving...").
- FX names/params live in the OS: Isolator, Filter, Reverb (Garage...), Step, Slicer, Dist, St. Chorus, Analog Delay, Dust, LFO, Tempo Sync...
  - So FX parameter tables are editable here. Whether the DSP microcode is in here too is still unknown.
- Hidden test mode: "ENCORDER CHECK", "ANALOG CHECK", "DEVEICE CHECK", "SEQ TEST", "MIDI THRU", "GRAM -- ERAM --".

## SOLVED 2026-10-12: no checksum. The OS self-updates from a FAT disk file
- Header +0 `5A 12 66 16` = `jmp 0x126616` (the OS entry: zero BSS 0x403000-0x42BFFC, copy .data → RAM 0x400000+).
- +0x0C `004C 041A`: 0x041A = 1050 = version 1.050. The running version comes from a code immediate at 0x12666E (`mov.w #0x041a,r0`), not from the header.
- Disks are **FAT12/FAT16** (OEM "Roland", label "SP-808TS25E").
- The OS looks for **`SP808.PRG`** (dir entry "SP808   PRG").
  - 0x127544: load the file to RAM 0x43FFF8. Size must be 0xC0008, and the first u32 must be 0x100000.
  - 0x127770 validate: byte0 0x5A, "TS25ESYS" at +4, first 32 bytes == last 32 bytes. **No checksum.**
  - 0x14865C: compares versions (0x426CB4 running vs 0x426CBC file). If the file is newer, or the update is forced, it shows "SYSTEM UPDATE / Update System?(Y/N) Ver x -> y". YES → RAM flasher 0x4005BC (runs from RAM, from the *current* OS).
  - Force path (0x148010): key 0x23 (= HOLD) held + disk → update even if the version isn't newer.
- The MIDI updater ("Waiting MIDI", "Receiving") is NOT in the OS image, so it lives in a boot block → recovery path = re-send the stock SMFs.

## Hidden power-on combos (OS init 0x11F0AC, key check 0x1313A6)
Logical key codes come from the table at 0x16414C, aligned with the SW CHECK name table at 0x15F9E8.

| hold at power-on | does |
|---|---|
| CLEAR + LOC 1 | SAVE SYSPROG **IMAGE**: raw-writes the OS to disk LBA 0x20000+ (64 MB offset, 12×128 sectors). **Overwrites disk data!** |
| CLEAR + LOC 2 | SAVE SYSPROG **FILE**: writes SP808.PRG to disk |
| ST D + EFX D | 0x11BDE6 (unknown; probably test mode) |
| HOLD (+disk) | force system update from SP808.PRG |
| STATUS + EFFECTS (Track A) | MIDI update (boot block, per Roland README) |

Logical key codes:
- pads 0x10-0x1F; ST A-D 0x60-63
- HOLD 23, PAD S 22, CLIP 21, BANK 20
- LOC1-4 40-43, CLEAR 44, PLAY F2
- TO-> A0, SCRUB A1
- SONG 80, SYS 81, SAMP 82
- TRIM 90, LEVEL 91, UNDO F0, REGIO 92, MARK 93
- EFX A-D 50-53, MICFX 54, MUTE F3
- CUR ^ 70, CUR v 71, CUR < 72, CUR > 73
- ROW C2, S.MOD C1, INFO C0, EXIT B0, ENTER B1
- S.TRI D0, PITCH D1, EFX D2, ONOFF C3, SHIFT 101, VARI F1
- transport: O 30, |> 31, STOP 32, >> 33, << 34, I<< 35

## Trial mod (built, NOT yet run on hardware)
- `tools/make_prg.py` → `build/SP808.PRG` + `build/sp808_mod.bin`
  - version 1050→1051 (header, trailer, code immediate)
  - "System Edit Menu" → "JunksmithWizard!"
- `tools/inject_prg.py disk.img sp808_v1050_raw.bin build/SP808.PRG` swaps a stock SP808.PRG (made with CLEAR+LOC 2) for the patched one in place. It makes a .bak first and refuses unless it finds exactly one contiguous stock copy.

- **ZuluIDE route (the user's unit, 2026-10-12):** `tools/fat_add.py disk.img build/SP808.PRG [--replace]` writes SP808.PRG straight into an SP-808 FAT12/16 .img (bare volume or MBR), with no on-unit save step.
  - It allocates contiguously, makes a .bak, and reads the file back to check it.
  - `--info` lists the volume and root directory.
  - Tested on synthetic FAT16 (MBR + flat) and FAT12 images only. Not yet tested on a real SP-808-formatted image.

## NEXT (after v0.9): hw test of the looper; then MIDI control for it; then keyboard mode (must be poly)

## Keyboard (piano) mode + max polyphony: research (2026-10-13)
- **Max poly = 4.** The kernel voice allocator 0x1000A6(pad flags) hands out 4 playback channels:
  state 0x403302 + ch (0x96 = idle), flags 0x40330A + ch (bits 4-6 = voice group, same group steals:
  pad flags bits 4-6), busy masks 0x40330E | 0x40330F; full: steal by priority (0x1002A6). Mono or stereo,
  a sample takes one channel. DSP0's 10 stream blocks = 4 stereo playback pairs + 2 record, so 8 mono
  voices would need kernel streaming + DSP0 microcode work (DSP0 is 757/768 words, ISA undocumented).
- **No per-voice pitch.** VARI (key 0xF1, params BPM TUNE / BPM RATE / VARI PITCH, table 0x166CF0) is a
  global rate: 0x14603C -> rate per mille @0x43B326 (1000 = normal) -> kernel 0x100630 turns it into a
  period (587000 / rate at 44.1 kHz, 625000 / rate at 32 kHz, clamped) at 0x403310 and sets 0xFFFEA4
  bit 0: the whole unit's sample clock changes (song, pads, recording). The DSP plays every channel 1:1.
- **CHANGE PITCH (screen 0x58, SHIFT+LEVEL) can make pitched copies:** source bank/pad 0x42769C/D ->
  to 0x42769E/F, params at 0x42774A grade 0-4, 0x42774B semitones -12..+12, 0x42774C fine -100..+100
  (descriptors 0x165B28..). Core 0x123810(er0 source entry, er1 dest entry, stack: grade, semis, fine)
  sets up DSP1 (0x11B6C0 loads the pitch shifter, 0x11F2AE mixer params) and bounces the pad through it in
  real time: length kept, DSP pitch-shifter quality. semis = fine = 0 just copies the entry (0x13AFF2).
  Callback 0x13AFA2 then writes the result pad.
- **So poly keyboard = 16 pre-pitched copies on 16 pads, 4 notes at once.** True resampled pitch exists
  only as the global VARI clock (mono use only).
- **VARI range:** 0x100630 clamps the period to 0x248..0xCA4 at 44.1 kHz (587000 / rate): rate
  181..1005 per mille, i.e. it can only slow the clock (to about -29.6 semitones), +0.5 % up. At 32 kHz
  (625000 / rate, clamp 0x1C6..0x9C4) it can go up to about +5.5 semitones. A mono true-pitch mode
  would bend everything that plays (loops, input, FX) and mostly pitch down.
- **Per-voice level, for a release:** per channel ch (0-3): 0x43B6C0 level, 0x43B6C4 multiplier
  (0x80 = unity), 0x43B629 effective = level * mult * 2 >> 8 (0x14F56E), pushed to the DSP by
  0x135882(r0h ch, r0l strip @0x43B649 + ch, e0 = param mask, 0x1000 = level; table 0x164C54).
  0x43B631 + ch = owner (0x10 + pad for pads). 0x43B6DC + 4 ch = per-voice callback run by the voice
  service (0x14F228; non-zero return = recompute + push the level). Stock de-click stop 0x14F4AC: mult 0,
  push, callback 0x14F436 waits @0x43B6D8 ticks of 0xFFF0E0, then 0x14F504 stops the voice.
  A release = our callback stepping the multiplier down, then the stock stop.
- **8 voices: dead end (dug 2026-10-13).** DSP0 is organised per kernel channel, 5 channels (4 playback +
  1 record): per channel one 12-word control block (DSP0 bytes 0x64, 0x98, 0xC8, 0xF8, 0x128 = table
  0x160058, the "5 x 12" section; 0x120768(ch) writes 0x8003 there on refill via 0x1089C6), two 28-word
  stream blocks (L/R, the "10 x 28" section) and one 18-word mixer strip (0x5C4 + 0x48 * ch, table 0x1601DE).
  Stereo is built into each channel; a mono sample still uses the whole channel. Two mono voices per
  channel would need new control/stream microcode in DSP0 (11 free words, ISA undocumented).
  Data path: the DSP reads the compressed audio itself; kernel channel records 0x4032DA + 10 ch, request
  bits 0xFFF0DE, on-chip channel state 0xFFEF34 + 0x30 ch, refill service 0x1225C2 (boot table 0x40036C).
  TPU5 (0xFFFEA0..) makes the audio clock: TGRA5 = period - 1 (0x11BC7E, from 0x403310 = VARI).
- **Banks:** 64 (params 0x42769C/E: 0..0x3F). Current bank @0x40323C; switch = 0x137AFA(bank) (state
  machine 0x137BF4 saves the old bank if dirty via 0x1220BC, clears the table, loads 0x1220FC from the
  song's PADBANK_VS2 file). PAD_GET/PAD_SET on another bank go through the disk buffer 0x421B80
  (0x122B26 read), so a scratch bank can be filled without switching.

## v1.0 (2026-10-13, built + emulator-tested, NOT on hw): KEYS = 8-voice pitched sampler running in the FX chip

The "4 voices" wall was DSP0's. The effects core (DSP1) is free to reprogram, so KEYS mode loads **our own DSP
program** there: the pads play one sample held in the FX delay RAM, 8 voices, pad 8 = root, -7..+8 semitones.
Files: `tools/esp.py` (decoder, disassembler, cycle simulator), `tools/dspdump.py` (programs out of the image),
`tools/fxcapture.py` (runs the stock FX loader in the H8S emulator, dumps the live programs with all runtime writes),
`tools/keysdsp.py` (our DSP1 program + model test), `tools/build_v10.py`, `tools/test_v10.py` (firmware driving the
DSP model end to end). Dumps live in `work/dsp/` (Roland data, not committed).

### The chip: Roland/Toshiba ESP2 (TC170C140 class), two cores
- DSP0 (window 0xC00000) = core 0, DSP1 (0xC01000) = core 1. Only core 1 reaches the external delay RAM.
- Instruction set decoded publicly by The Usual Suspects for their JP-8000 emulator (gearmulator, GPL; we only read
  it, our tools are independent): 768 words per core, **28-bit words** `EEEEE PPPPP MMMMMMMM SS CCCCCCCC`:
  E = ERAM slot (bits 27-23), P = opcode (`(w >> 16) & 0x7C`), M = IRAM/GRAM address (256 words, relative to a
  pointer that decrements once per sample: a value written at m is read next sample at m+1), S = shift after the
  24x8 multiply (0->7 1->6 2->5 3->3), C = signed 8-bit coefficient. Two 30-bit accumulators (A/B); a store sees the
  accumulator value from **3 instructions earlier**. op 0x30 multiplies by one of 8 24-bit `mulcoeff` registers
  (mc6 = the ERAM variable-offset fraction); op 0x34 is the special group (mem 0xA0.. `mcN = acc`, 0xC6 DMAC = the
  low 7 coefficient bits of a 15-bit pair, 0xC7 `eramvar = acc`, 0xCA `hostreg = acc`, 0xCB `eramwr = acc`,
  0xCC-0xCF `i[0xFC..0xFF] = eramrd`, 0xD0-0xD3 jumps). Full semantics: `esp.py`.
- In the OS image a word is 3 bytes **coefficient byte first**; the loader (0x1096D2) writes `b0<<24|b1<<16|b2<<8`
  to the host port, so bits 27-24 (ERAM slot high bits) can only be set with the host's ERAM-group write.
- Host port modes = latch byte 0x411B65 -> 0xC02003, bits 1-0: 0 raw word write (0x1088C0 / loader), 1 coefficient
  pair (0x108A5C: one 32-bit write updates a 15-bit coefficient split over two words), 2 ERAM group (0x108B64: one
  write sets the 5-bit E fields of 5 words = mode + 20-bit offset; 0x109696 packs a WRITE, 0x10965A a READ),
  3 readback (0x1098DA). 0x108936 = coefficient byte + shift of one word (e0 = coef << 8 | shift sel). Bit 4 = run.
- Readback: **not through the host port.** 0xC00000-7 never showed anything our DSP program sent (0x109964 reads flags there). The way out is Roland's level meters, see v2.30.
- **Delay RAM = 128K words** (the OS's clear routine 0x10861E writes 115 blocks spaced 1140 words), 16-bit
  block-float compressed. Transactions: the slot word starts it (0x10 write at pos+imm, 0x08 read at pos+imm, 0x18
  read at pos + (eramvar >> 12) + imm bit 1), the next 4 words carry the 20-bit offset in 5-bit pieces, the data is
  latched at start+10; a new transaction may start every 6 words. `pos` decrements once per sample (a delay line).
- I/O of the DSP1 program: Roland's 58-word base reads the FX send in g[0x71]/g[0x75], feeds the algorithm through
  i[0x12]/i[0x18] (after the wet ramp i[0x10]/i[0x16]: words 0x1D/0x2B are the OS's mute, 0xF800/0x0100), takes
  its output from i[0x13]/i[0x19] and writes g[0x72]/g[0x76]. The algorithm sits at word 0x3C. After every load the
  OS puts `JMP 0xF1` at word 0x2F2 (DSP0's own program has it too): we keep words 0xF1-0xFF as nops to be safe.
- The 20 FX algorithms (order 0 = Isolator&Filter .. 19 = Analog Synth) decode cleanly; the pitch shifter (12)
  uses exactly the variable-offset read pairs (+0/+1, fraction = crossfade) our sampler needs.

### Our DSP1 program (keysdsp.py), 0x3C-0x4F globals + 0x100-0x26E voices and mixer
- AGE += 256 per sample (16.8 fixed point, wraps at 65536 samples). Recording writes (inL+inR)/2 at offsets 0
  **and 0x10000** every sample (two copies make the 16-bit wrap consistent); the host switches the two write groups.
- Voice: PHI += DELTA (= 256 * ratio, three coefficient fields: *512, *8, /8), X = AGE - PHI (raw, wrapping),
  eramvar = 16 X, two reads (+0/+1) interpolated with the fraction, level one-pole smoothed from a target
  coefficient (zipper-free, ~1.5 ms), OUT = sample * level. Host resets a phase by writing its gain field 0 for a pass.
- Detector: leaky peak of |input|, saturated, to hostreg (all ones while the pad sounds) -> the host starts the
  age/recording at the real onset instead of at note-on (the disk start latency would otherwise be recorded).
- Limits of v1: sample <= 65536 samples (1.49 s at 44.1 kHz), pitch step 1/256 sample/sample (<= 7 cents at -7),
  8 voices (11-12 would fit), release = the level smoothing only.

### Host (build_v10.py): KEYS page (SYSTEM / KEYS tile)
- Entering: load our program (0x1096D2 chip 1 from 0x3C, 708 words from the table at 0x1B8000), set the ERAM groups
  and coefficients, `@0x403000 = 0xFFFF` so the stock FX engine reloads its algorithm later, then route the master
  through the FX: `0x11F2AE(r0 = 7, e0 = 0, r1 = 0x0C)` (= FX LOCATION "INS MASTER"; codes from the table at
  0x164D38: 0x01 send/return, 0x0C master, 0x0D record, 0x0E aux, 0x0A/0x0B mic, 0x02-0x09 track A-D pre/post,
  0x00 off; the current code is @0x4031B6). Restored on EXIT.
- IDLE: LEFT/RIGHT or a pad picks the source pad (it plays through, `thru` fields on). ENTER: pad length from the
  pad entry (capped 1480 ms + 40), both write groups on, pad note-on; WAIT polls the readback bytes for the onset,
  then age reset (one pass), REC until the length is up, writes off, pad stopped -> PLAY.
- PLAY: pad press = next voice round robin (pitch table `ratio_tab`, 3 values per pad), gain 0 + level 0, and a ms
  later gain 1 + level 48 (`keys_idle`); release = level 0. Pad map shows sounding pads.
- Boot animation moved to 0x1A0000 (our code is 23.5 KB now); DSP table at 0x1B8000.
- Build 1101 (2026-10-13): **DSP monitor line** on the KEYS page, tiny font at y = 20: `S<state> R<fx route code>
  <readback bytes 0xC00004..7>`, e.g. `S4 R0C 7F 7F 7F 7F`; redrawn 4x a second (not while waiting for the onset,
  so the onset latency stays one main-loop pass). On the first hardware test read it off the screen: R must be 0C
  on the page (01 after EXIT), the readback should move with the pads' audio (0F low nibbles = sound).

### v1.4-v1.6 (2026-10-14)
- **v1.4 (1140):** KEYS releases DSP1 + the master routing on every way out (keys_guard each idle pass: active <=>
  page KEYS or EDIT; screen-5 leave event 1); re-entry reloads our program when FX_CUR != 0xFFFF (stock FX loaded).
- **v1.5 (1150):** dry master through DSP1 at unity (THRU 64) = 4 disk voices + 8 KEYS voices together; one-shot
  notes stop at the sample end (VEND per voice = take ms * 4096/ratio >> 12); capture cap 1440 + 40 ms (< 65536
  samples, the 2nd copy's head was overwritten before).
- **v1.6 (1160), emulator-tested:**
  - Home: 5 tiles MPC LOOP KEYS **S-EDIT** SYS, 4 shown, the view scrolls one right for SYS (a '>' hints it).
  - S-EDIT page (P_KSET = 4) = the KEYS sound: CUTOFF/RESO (knobs PARA-A/B, ADC ch 6/7 via 0x1277E8 -> 0..127,
    A = 127 = filter off), ATTACK (PARA-C / 8 -> 0..2000 ms), RELEASE (dial), REVERSE (ENTER/dial). KEYS stays
    live on the EDIT page (pads and MIDI play the keyboard).
  - **Filter (DSP):** Chamberlin state-variable low-pass on the previous sample's voice sum (1 sample latency), in
    the free block 0x50-0xF0; f and q are 15-bit coefficients = an op (8 bits) + the DMAC `lo7` word (op 0x34 mem
    0xC6/0xE6), the same trick as Roland's base EQ; cutoff 30 Hz - 7 kHz exponential; model: -2.6 dB at fc,
    12 dB/oct, +11.8 dB peak at high resonance. out = lp * wet + voices * dry + input * thru.
  - **Reverse (DSP):** AGE_E counter reset by the host at the end of the take; REF = AGE * ref_f + AGE_E * ref_r;
    voices compute -X = PHI * dir - REF (dir +64 fwd, -64 rev) -> reverse reads from the take's end backwards.
  - **Attack/release ramps** count steps from the clock (elapsed / period), so a slow main-loop pass (a draw costs
    ms) doesn't stretch them. Voice states: 1 waiting, 2 held, 3 releasing, 4 attacking.
  - **Gate:** Roland's DSP writers 0x108936 (coef), 0x1088C0 (raw), 0x108A5C (pair), 0x108B64 (ERAM group),
    0x1096D2 (loader) start with `jmp gate_x`: chip-1 writes are dropped while KGATE (KEYS owns DSP1). The main loop
    turns PARA knob moves into FX parameter writes on any screen; without the gate they'd land in our program.
    Our own writes use own_coef / own_eram / own_load (straight into the routine after its first instruction).
  - Assembler: jsr/jmp accept labels (abs24 relocation).
  - **Phase fix (all KEYS builds before were affected):** PHI was stored saturating (B, op 0x0C) and froze at
    0x7FFFFF = 32767 source samples = 0.74 s: longer captures stopped advancing and turned into a DC level. The phase
    now lives in A and is stored raw (op 0x44, wraps mod 2^24 like AGE), the level moved to B (0x14/0x10, stored
    with 0x5C, mc2 written from B with 0x34 0xA5). Model: a 1.3 s take plays clean to the end.
  - Assembler rejects duplicate labels (the knob routine's `kn_out` exit had silently jumped into the note-on
    routine's `kn_out`, popping 4 registers: a crash on hardware).

### v1.7 (1170, 2026-10-14, emulator-tested, NOT on hw): LOOP (sustain while held)
- S-EDIT row 3 = LOOP on/off (KLOOP). Region from the take length L: loop end LE = L - L/16, loop start LS = 3L/8,
  crossfade XF = min(40 ms, (LE - LS)/2). Held notes play to LE, then cycle LS..LE; release ramps as before.
- **Why not two read heads per voice:** READvar = `pos + (eramvar >> 12) + ((imm >> 1) & 1)` (+ the bit-8 hiflag):
  only bit 1 of imm counts, so a second head at an arbitrary offset can't be read with the same eramvar.
- **Voice handoff instead:** 3 ms before LE - XF a free voice is prepared as a continuation (state 7, `v_sel` on:
  X gets `+ SOFF * sel`, SOFF = LS - XF in 16.8 from three coefficient fields soff_a/b/c at words 0x5A-0x5C, raw store
  at 0x5F), same pitch, level 0. At LE - XF it starts (phase reset) and the host ramps the two levels across XF
  (old voice state 5 fade-out, new state 6 fade-in), then the new voice is held (2) and links on again.
  VKEY/VLINK/VXF/VXL0/VXD/VLX/VXS track it per voice. Note-off on a link: 2/4/6 release, 7 is cancelled.
- Voice block back to 44 words (one head); SVF filter moved to word 0x60 (G1 + 16).
- **Mixer change:** out = voices + thru + lp * wet + voices * (wet ? -1 : 0), i.e. `flt_dry` now means dry - 1.
  keys_set_cut writes 0/0 (off) and 64/-64 (on). A stale 64 here doubled every level (0.187 instead of 0.094).
- Model: 0.44 s take held 1.5 s -> constant peak 0.094 per 100 ms, f 1001 Hz across 4 handoffs, clean release,
  no stuck links. Reverse + loop: same (peak 0.094 constant, 1002 Hz, 4 handoffs, clean release).
- Program end 0x2F1 of 0x2F2 words: DSP1 is now full.

### Lanes (2026-10-15 on): parallel sessions, each writes notes only under its own heading
Rules, space ledger and owners: `PARALLEL.md` (local, not in git). Newest note first under each heading.

#### Lane LEAD: KEYS / synth, merges, versions, the card
- **CF card support: research (2026-10-24, the user has testers). CF BETA BUILT, emulator-verified, hardware-untested:**
  - **Result (`tools/cf_patch.py`, Rosetta Patcher "CF card support (beta)", also on stock 1.05 / EX 1.001):**
    - The boot ROM driver handles a plain ATA CF card fully: detect (type 0), IDENTIFY, READ (0x20) and WRITE (0x30) of 1-64 sectors, byte-exact against `ide_model.CFCard` (`tools/test_cf.py`). The OS disk check gives state 2 (OK) on an SP-808 image (1.05 `@0x40F937`, EX `@0x40FA8B`).
    - **The only Zip-only calls:** RAM vectors `0x4005A0` (ROM 0x29C8, MODE SELECT page 0x1E; every disk check, 1.05 0x105810 / EX 0x105524) and `0x4003BC` (ROM 0x279E, Iomega CDB 0x0D; twice in 0x148406 / EX 0x14F866, which 11 places call). They send an ATAPI PACKET (A0) whatever the drive. A CF card aborts it and the driver polls `@0x40107A` bit 8 for 0xFFFF0 loops (~1 s on hw), then sets error 0002 and clears `@0x401081`. That fits the testers' "boots but slow, won't sample" report.
    - **Patch:** those 3 jsr sites -> stub at **flash 0x1BF000** (free in 1.05 / EX / Rosetta; tag "CF beta"): `@0x401014 == 0` -> `r0 = 1; rts`, else `jmp` to the real vector (so a Zip behaves exactly as before). Stock builds bump the version (1050 -> 1051, EX 1001 -> 1002; EX running-version immediate at 0x12CCAE).
    - Other vectors with no type check (0x400390 / 0x400394 -> 0x115C / 0x11C2, 0x4003B0 -> 0x1C14) are plain ATA task-file commands, fine on CF. The 0x4005BC / C4 / D4 vectors are update / flash routines, not disk.
    - **Writes:** ROM 0x1940 issues 0x30, waits for DRQ, then 0x1EC0 starts DTC record word@ROM 0x458 (= 0xFFF974; CRA 0x0202, CRB 0x40 = 256 bytes) via DTCE 0xFFFF32 bit 7 + timer bit 0xFFFFC0 bit 2. It returns at once; the end ISR (vector 44 -> 0xE26) runs the second half, and the IDE IRQ (0xB44) runs the next sector. The OS waits in 0x106142 for `@0x401000 == 0`. The emulator models the burst with a delay (`DTC_DELAY`), because the code moves its buffer pointer while the burst runs.
    - **Drive init and mount fallbacks (2026-12-26, emulator only):** `cf_patch.py` also wraps the 4 init calls (odd power-mode
      answers, `tools/test_cf_init.py`) and the mount call (stub 0x1BF100). The disk check (1.05 0x10570C, EX 0x105420) mounts once
      without retries, and any failed read ends as state 1 = "not formatted", so the screen offers FORMAT on a good card; 1-3 failed
      reads lose partitions silently, and the OS works on the FIRST partition that mounts, so it then records to the wrong one
      (3 failed reads = the LAST of 4). Now sector 0 is read until it is good (10 tries), the mount is repeated (up to 4 times) while
      fewer partitions came up than the table lists, and a card that only errors is "no disk". ERROR 80xx = the OS's own "not
      formatted" (empty card: FORMAT is still offered). Trigger: tester reports 2026-12-26, SD adapter SD35VC0 with v1.99: records and
      plays, asks to format after a power cycle, and the songs sit on the last of four partitions (photo). Failed first reads give
      exactly that in the emulator; that the adapter does this is NOT confirmed.
    - **v2.02 (2026-12-27, emulator only):** tester on v2.01 + SD adapter: now on the first partition, records and saves, but FORMAT
      is still offered at every power-on. Reproduced in the emulator (cause on his unit NOT confirmed): a card that is not ready answers
      without an error, with empty sectors or a wrong IDENTIFY (size / geometry; the ROM then refuses reads itself with 800E).
      Roland's init resets a drive (SRST) only while `@0x401001` = 0, and v2.01's retries never sent IDENTIFY again. Now: up to 7
      rounds of read + mount, before every other one present = 0 + the whole init again. A truly empty card waits longer before
      FORMAT (about 16000 delay units). First bad round -> log at 0x401022 (LAB > CARD LOG): fault 1 hangs, 2 read error,
      3 empty, 4 partitions missing; tries, ERROR, size, bytes 0 / 510 of sector 0, listed, mounted.
    - **v2.03 (2026-12-27, emulator only):** the tester's CARD LOG on v2.02 (SD35VC0, 483 MB card): fault EMPTY, 7 tries, code 0000, the
      right size, bytes **5A..AD** in sector 0 where FA..55 belongs. So the v2.02 theory (card not ready) does not explain it. Best
      guess, NOT confirmed: the adapter hands out its old IDENTIFY block (word 0 is often 045A = first byte 5A). A model that does
      so until the first WRITE gives his exact pattern: FORMAT offered, same log, format works, offered again after a power cycle.
      - After 2 bad rounds READ (a `jmp` in RAM at 0x4003A8, used by all of the OS) points to `PREAD` 0x1BE600: nIEN set, IRQ2
        off, status polled, words moved by the CPU. It stays for the session unless the ROM's read then gets the first boot
        sector right: a file table loaded through a read that lies would be written back over the good one. Cost: it blocks
        while it reads (playback from the card with PREAD is not measured). No LBA in IDENTIFY = no PREAD.
      - It cannot help if the adapter gives wrong data to every reader (test case `oldall`: still FORMAT, but logged).
      - CARD LOG is longer: READ BY (ROM / CPU / ROM AGAIN), ID FIRST / ID LAST (IDENTIFY words 0 and 255), TRY 1-7 = bytes 0 and
        510 per round. The buffer is set to EE first: EEEE = no data came at all.
      - Second bug found on the way: the mount wants FFh in byte 3 of both FATs (1.05 0x10A194, EX 0x10A164). On FAT16 that byte
        holds the PC's clean-shutdown / no-error bits, so a card pulled without eject was "not formatted". The check is skipped.
      - Stubs moved: mount 0x1BE800 (0x400), PREAD 0x1BE600 (0x200).
    - **v2.04 (2026-12-27, emulator only):** the tester's log on v2.03, card with songs, at the FORMAT question: tries 7, every TRY 5A..DD
      (row 5 missing in his list), ID FIRST 045A, ID LAST 0000, but MOUNTED 1 and READ BY **ROM AGAIN**. So the CPU read got the same
      wrong data (v2.03's idea does not help him), and a LATER check found the card, with the ROM's own read. The check after NO
      fits: NO = EDh (0x400398), then init without a reset (the reset is only sent while PRESENT is 0). Our rounds never did that.
      ID FIRST 045A = first byte 5A supports the old-IDENTIFY-block guess. After a format: READ BY CPU, rest the same. (Later: this was
      misread, see v2.05.)
      - Now between the bad rounds: DAh + init, EDh + init, reset, EDh + init, reset + EDh + init (twice), and 6000 delay units (a few s) before the last
        one (not when sector 0 is really blank: 0000). ATA only: a Zip (type 1) jumps to Roland's mount before all this.
      - NOT known which part helps: EDh, the init without a reset, or just time. The TRY row that shows FA55 will tell.
      - Models in `test_cf_format.py`: `uneject`, `unmedia`, `uninit` (v2.03 fails all three, v2.04 opens them), `untime`.
    - **v2.05 (2026-12-27, emulator only); the v2.04 theory below / above was WRONG.** Tester on v2.04: same question, 7 x 5ADD. NO and
      straight to the log: MOUNTED 0, READ BY CPU, no songs. A whole-OS boot in the emulator agrees: after NO nothing checks the
      card again (Rosetta skips the polling message screen 3). MOUNTED 1 + ROM AGAIN most likely came
      from runs after a FORMAT (a guess: his first v2.04 log, noted as NO only, had it too, and that does not fit).
      - So on that adapter the eject, the init without a reset, waiting and the CPU read do not help; a format seems to.
      - Blind spot: v2.02-v2.04 only ever read sector 0, count 1. The format touches sectors 64-217, 63, then 0.
      - v2.05: sector 0 with data but no 55 AA -> read sector 1, 64, the middle of the card, (reset) 1, 64, the middle, with sector
        0 again after each. The CPU read (PREAD) only for the last two rounds. Log: OTHER 1-4 = bytes 0 + 510 of the first four.
      - NOT known if a read is enough. If OTHER 1-4 are all 5ADD, only a write clears it (test model `unwrite`: still FORMAT).
    - **v2.06 (2026-12-27, emulator only).** Tester on v2.05: FORMAT again, 7 x 5ADD and OTHER 1-4 = 5ADD too, so EVERY sector reads as the
      same wrong data. Reading other sectors is out (removed again).
      - DISK INFO "error 4" after NO is only the EDh of the NO key, which the adapter refuses. Not a clue.
      - Blind spot: every reset went through Roland's init, which sends E1 (idle), E5, EC, EF, 10 before the first read.
      - Now, before the last round, WAKE (0x1B9B00) tries nine ways and checks each with a plain read (table WAY in cf_patch.py): reset +
        read at once, + 91h and CHS, + EC only, + EF 03/00, then READ VERIFY, READ MULTIPLE, 8 sectors, FLUSH CACHE, SEEK. No writes.
      - Log: WOKE BY WAY, WAY 1-9 (EExx = no data came, xx = error register), SAME AS ID (words of the wrong data equal to the IDENTIFY
        block, 0100h = all), DATA 1-4 = its words 0, 1, 128, 255. A WAY with FA55 but WOKE 0 = that kind of read works but does
        not wake the adapter: then the OS could read that way.
      - Open: the wrong data has DD at byte 510, IDENTIFY has 00 there (ID LAST 0000). So "old IDENTIFY block" is not proven.
      - All WAYs wrong = only a write helps (not done: it needs the user's OK and a sector that is safe to write).
    - **v2.07 (2026-12-27, emulator only): FORMAT marks the first partition active.** Tester on v2.06: FORMAT again, all nine WAYs wrong,
      SAME AS ID = 0100h: all 256 words of the wrong data are the IDENTIFY block. That is now proven.
      - The "DD" at byte 510 never existed: 0 and D look alike on the LCD (two corner dots), 5ADD = 5A00.
      - Known bug of the FC1307A chip family (SD35VC0 and others): zenn.dev/mctek/articles/306d1afc153c0b names the board, a broken first
        sector at power-on, and a table that does not look like a PC's as the trigger. A VOGONS post (seen only as a search
        summary) says: it goes wrong at an IDE reset if it finds no ACTIVE FAT16/32 partition.
      - Roland's FORMAT writes a normal table (type 06, start 63, 16 x 63) but the active byte is 00.
      - Hook: right before the write of sector 0 (1.05 0x105EFE, EX 0x105C44) -> stub 0x1BEE00: byte 1BEh = 80h, ATA only, a Zip stays as is.
        Stock 1.05 / EX mount such a card too. Test model `unactive` gives the tester's exact symptoms with v2.06's format.
      - Not known: is the active byte all the chip wants? If not, next: the rest of the table / boot sector, compared with a PC's.
      - **Result on hardware: no help.** Formatted with v2.07, still the ID block for every read after a power cycle. Removed in v2.08.
    - **v2.08 (2026-12-27, emulator only): FORMAT changes the partition type.** Forum reports on the FC1307A (VCFed XTIDE thread, VOGONS,
      VS-Planet on the Roland VS-880EX; read as search summaries only): first partition FAT12 / FAT16 = after a power cycle sector 0 reads
      as the IDENTIFY block, exactly our symptom; FAT32, NTFS and Linux are fine. One report has a type 06 partition that works.
      - Rosetta, stock 1.05 (and the EX by the format test) mount a card whatever the type byte says.
      - Stub 0x1BEEC0 (replaces ACTIVE): if this power-on showed the ID block (SAME >= 250), all used entries get the next type of
        07, 0C, 0E, 83; else a type of ours on the card stays, else 06. SAME is cleared, so a second FORMAT keeps the type. ATA only.
      - So a tester can repeat "format, power cycle" up to four times without a new build. CARD LOG: new row CARD TYPE (DATA 4 gone).
      - Test: work/bob_cmp/v208.py, models `unt:01,04,06` / `unt:06,07` / `unt:06,07,0c`: opens after 1 / 2 / 3 formats.
      - Emulator trap again: a FORMAT after a mount hangs (v2.07 too) unless 0xFFF0DF bit 0 is cleared first.
      - **Result on hardware: no help.** Four rounds of format + power cycle, same fault. CARD TYPE was 0007 after every format, so only 07 was
        ever tried (0C, 0E, 83 are untested): the stub's read of the old sector 0, after FORMAT's ordinary writes, was still wrong.
        So a plain write does not wake the adapter at once. The type stub is removed in v2.09; the cylinder fix stays.
      - Also: FORMAT dropped bits 8-9 of the cylinder in the table's CHS fields. 483 MB card: end
        cylinder 214 (D6) where 982 (3D6) belongs. A 100 MB Zip never gets past 255, a card over about 129 MB does. Everything else in
        the table + boot sector agrees with itself (start 63, 16 x 63, size, hidden 63, 55AA), checked with work/bob_cmp/table.py.
        Fix: stubs at 0x1BEE40 for the two stores (1.05 0x105DA4 + 0x105E80, EX 0x105AE2 + 0x105BCC): bits 8-9 go in the top of the
        sector byte, 1023 at most, ATA only. work/bob_cmp/chs.py: 0.1 / 0.5 / 2 / 4 GB, all fields right, stock 1.05 / EX mount them.
    - **v2.09 (2026-12-27, emulator only): wake the adapter with a write.** On hardware no read ever got real data after a power cycle, and
      after a FORMAT everything reads right until the next one. Only if SAME >= 250 (sector 0 = the drive's own ID block), after WAYs 1-9:
      - Way 10: reset, Roland's init (E1 E5 EC EF 10), WRITE of 512 zeros to sector 62, read sector 0. Way 11: the init again, read.
        Way 12: reset + init, read. Sector 62 is in the gap before the first partition (63 when formatted here); FORMAT leaves 1-62 empty.
      - Way 13, RETAB (0x1B9F00, room 0x400): write sector 0 blind, the table FORMAT makes for this capacity (start 63, at most 0FFF7E sectors
        each, four at most). If sector 0 then reads right, walk the partitions' boot sectors (E9, 55 AA, size at 13h / 20h) and write
        the table again if the sizes differ (FORMAT's 1 GB option, r0h = 1).
      - Risk: a card partitioned elsewhere loses its table (first partition not at 63); an adapter that puts a write elsewhere.
      - CARD LOG: WRITE + THEN 1-3 = ways 10-12, TABLE + THEN 4 = way 13. 5000 = the write was fine, FA55 = sector 0 reads right. Gone:
        DATA, CARD TYPE, ID FIRST / LAST.
      - Models: `unwrite` (any write), `unwinit` (write + init), `unw0` (only sector 0) all open now. work/bob_cmp/v209c.py: 9 models x 3
        systems, healthy / slow / other odd cards get no write. work/bob_cmp/retab.py: table identical to FORMAT's at 0.1 - 4 GB.
      - **WORKS ON HARDWARE (tester, 2026-12-27, SD35VC0):** no format question, samples there after 3 power cycles, 512 MB and 4 GB card.
        WOKE BY WAY 13, WRITE 5000, THEN 1 0000, THEN 2-3 5A00, TABLE 5000, THEN 4 FA55, SAME 0100: a write to another sector does nothing,
        with or without an init; sector 0 written = awake at once. Complaint: slow, all other tries come first.
    - **v2.11 (2026-12-27, WORKS ON HARDWARE: all four opened, recorded on, kept over power off, 268 min 45 s per 1 GB): LAB > PARTITIONS opens partition 2-4.** Tester on v2.10: 4 partitions, but the unit only opens the first.
      - The OS works on entry 0 of its partition list (1.05 0x40F426, EX 0x40F57A, 36 bytes each: +2 size, +6 LBA, +14 / +18 FATs, +22 root, +28 data). Our mount
        stub swaps entry 0 with the one in PSEL (0x40106A = B1 + 0-3; RAM only: after power off it is the first again). PNOW 0x40106E = open now, PCNT = how many.
      - SWITCH goes to Roland's eject screen (screen 2, 0x1484E4) with its save question. The last step of its popup (0x1484D2) is ours: cd_eject saves
        like the eject (0x14845A), mounts with the new PSEL instead of ejecting, and the stock code goes on to the load screen (0x14807E -> 0x147F12).
        With SongSave Confirm (0x43B3F3) off the stock eject drops the song's changes without asking: a switch sets it to 1 and puts it back after.
      - **FORMAT makes SONGLIST / SONG0000 on the first partition only** (0x1482EA on). An empty one loads "fine", up to our home, but books clusters that no
        file owns: takes there would be lost. cd_empty reads the root directory; readable and no name starting with SONG -> cd_make = that part of FORMAT.
      - Trap: 0x427426 = "song list of this disk is in the buffer" (0x4C0000 + 0x25 * 0x8000 = 0x5E8000). Every screen change clears it (0x13FAC2 -> 0x13405E), but
        cd_make runs before one: save + switch to an empty partition wrote a VSNGLIST full of FF (62 ghost songs). cd_eject calls 0x13405E before the mount.
      - A new FORMAT clears PSEL (cyl_stub), so the files land on partition 1.
      - Tests: tools/test_partitions.py; work/bob_cmp/sel.py (which entry, 1.05 / EX / ros), sw.py (the real OS from reset, keys, switch, card compared), fb.py = that harness.
    - **v2.10 (2026-12-27, WORKS ON HARDWARE: faster start, 3 x 1 GB + 780 MB, samples kept, 4 h 28 min; only partition 1 can be opened):**
      - RETAB right after the FIRST bad round, only if all 256 words are the ID block three times (the round's own read, a CPU read, a CPU
        read after reset + init). The old order (WAYs 1-9, then RETAB from 250 words on) stays as the last resort. Ways 10-12 are gone;
        WOKE 10 = RETAB. Model `unwinit` (a write + an init) is not covered any more: the hardware is not like that.
      - **FORMAT: 1 GB partitions.** The format screen calls the table code 0x105BA8 with r0h = 0 = 512 MB (0FFF80 sectors); r0h = 1 = 1 GB
        (1FFF80), used by 0x107398 and 0x107516. The patch sets r0h = 1 at 0x1482C8 (EX 0x14F72A). A 4 GB card: 3 x 1073 MB + 744 MB.
        Why 1 GB is the limit: 32 KB clusters, 32761 of them; the file table in RAM is 0x10000 bytes (0x411B7E-0x421B7D, EX 0x411CDE-
        0x421CDD), loader and saver stop at 0x8000 entries. 2 GB would need a table twice as big, so new RAM and new code.
      - **FORMAT could be offered on a good card (also in v2.02-v2.09):** larger reads fail + fewer than 4 partitions (any card under ~2 GB):
        Roland's code ends with 8017 = "not formatted" over the read error. Now PREAD notes a failed read (RERR 0x40105E) and the mount
        then says "no disk". Found by test_cf_format (2 GB, `big` 60), which only has 2 partitions now.
      - Checked past 512 MB, up to the last cluster of partitions 1, 3, 4 (work/bob_cmp/full.py): load the table, take free clusters, write,
        read, save, nothing written elsewhere. Play / record streaming (0x10475A, 0x104858): 312 sector numbers right (stream.py).
      - In RAM, free entries are not 0 but a chain: each holds the next free cluster (0x109F7E), first / last / count at 0x411B6A.
    - **Format screen (screen 4, 0x14839E):** opens on state 1, or on state 2 if key 0x22 is held at power-on (0x1480C4). NO (key B0) =
      eject command, state 0, screen 3 -> Rosetta home. The mount only accepts a sector 0 starting with FA and ending 55 AA.
    - **Roland's FORMAT works in the emulator** on empty 0.1-32 GB cards (`tools/test_cf_format.py`): up to 4 partitions of ~512 MB,
      so ~2 GB is the most the OS uses (1 GB each and ~4 GB since v2.10); a cold start mounts them all.
    - **Adapters reported by testers:** StarTech 35BAYCF2IDE and CF-101 (made in Taiwan, 2026-12-27: "exactly the same as the StarTech") work; the Addonics AEIUDMD also ran, but it is a rare ATAPI card reader, not a plain IDE adapter (tester, 2026-12-30), so it is not in the README any more, nor is the black look-alike reported with it; SD35VC0 (SD) works but asks to format at every power-on up to v2.03; CF-IDE40 V.E0 did not work.
    - **Still open / for testers:** real cards on the StarTech 35BAYCF2IDE (card = master, 5 V), PIO timing, formatting a CF in the unit (not modelled: clone an SP-808 image onto the card first), and Zip 250 sizes on the EX.
    - **Power-mode risk (boot ROM ATA init, 0x1076-0x10BE):** after E1 IDLE IMMEDIATE (0x115C, up to 15 tries) it sends E5 CHECK POWER MODE (0x10F6) up to 16 times and needs the sector count to read **0xFF**. Anything else (ATA-8 cards may say 0x80 = idle, 0x00 = standby) -> 0x2054: present 0, error 0001, "no disk" (`work/dbg_cf_variants.py`). Testers' cards "launched", so theirs say FF. Fix if a card hits it: wrap the OS's 4 `jsr 0x400380` sites (1.05 0x105766 / 0x10616E / 0x1268D8 / 0x1276FC), and on ATA + not present redo SRST, signature 0x1FA4, IDENTIFY 0x15F4, 0x1348, 0x12D2 without the FF check. IDENTIFY word 0 (0x848A / 0x045A / 0x0040) and a working GET MEDIA STATUS make no difference.
  - **Correction:** the vector map below (0x4003A0 -> 0x1228 ...) came from reading `BOOTRAM.BIN` without its 8-byte header. The real one: 0x400380 -> 0xF30 init, 0x40038C -> 0x10F6, 0x4003A4 -> 0x15F4 IDENTIFY, 0x4003A8 -> 0x16E8 read, 0x4003AC -> 0x1940 write, 0x4003B4 -> 0x1C8C media status, 0x4003BC -> 0x279E, 0x4005A0 -> 0x29C8.
  - **EX update:** its SysEx header is `41 10 00 2B 12` (1.05: `41 00 7C 12`); `decode_upd.py` reads both.
  - **Why:** the Roland/Edirol **A-6 Video Canvas** shares the SP-808 platform. Same SysEx model ID 0x7C, OS "1.010", header "RolandEC", about 39% of its bytes equal to 1.05. Its update is in `upd_a6/` -> `sp808_a6_raw.bin` (git-ignored). It records to an internal hard disk, so plain ATA. CF in True-IDE mode looks like an ATA disk, hence "the A-6 takes regular CF".
  - **The OS does no IDE I/O itself.** It calls boot ROM disk functions through RAM vectors:
    - `0x4003A0` -> ROM 0x1228, `0x4003A4` -> 0x12D2, `0x4003A8` -> 0x13C2, `0x4003AC` -> 0x15F4.
    - The A-6 OS calls them far less (0x4003A8: 2x vs 8x), so it may carry its own driver.
  - **The boot ROM already speaks ATA.**
    - 0x13C2 checks the drive type `@0x401014`: 1 -> 0x2B52 (the other path, likely ATAPI / Zip).
    - Else it writes ATA task registers at `0x600000 + 2n`: sector count `0x600004`, device/head `0x60000C` = 0xA0 | (head - 1), command `0x60000E` = 0x91 INITIALIZE DEVICE PARAMETERS (CHS from `@0x401006` heads / `@0x401008` sectors).
  - **Drive struct `0x401000`:** +0 busy, +1 present, +6 heads, +8 sectors per track, +0x0A capacity (sectors), +0x14 type, +0x1E error word. The OS self-test 0x1268AA writes / reads a block at capacity - 0x40.
  - **The OS side:** 0x124978 compares the INQUIRY vendor (+8, 8 bytes) with "IOMEGA  " / "iomega  " (table 0x160920) and the model (+0x10) with "ZIP"; no match skips the device. Device kinds "SELF / ZIP / HD / CD" (0x1608F0).
  - **Next:** find where the boot ROM sets `@0x401014` (ATA vs ATAPI detect) and where the OS insists on Zip. Then make the internal IDE accept an ATA disk = a CF card. Compare with the A-6's code.
  - **Boot ROM detect (done):**
    - IDE init `0x400388` -> ROM 0xF30: SRST via device control `0x60001C` (0x0C00 then 0x0800), wait for BSY.
    - Signature `0x1FA4`: sector count / number = 1/1, then cylinder lo / hi:
      - 00 / 00 with status 0x50 -> **type 0 = ATA** (a CF card / hard disk)
      - 14 / EB -> **type 1 = ATAPI** (the Zip)
    - It stores `@0x401014`. The same detect code is copied into the A-6 OS (0x1012E0), so the A-6 drives IDE itself.
  - **OS disk state:** `0x10570C` (1.05) computes `@0x40F937`: 0 = no disk, 2 = OK, 3 = error 0xFFFF, 4 = ... `0x14807E` turns it into screen 3 message 0 / 1 / 2 ("Please Insert / Zip Disk.", "Wrong Disk.", "(Write Protected.)").
  - **Type-0 handling:** the OS reads `@0x401014` in 3 places (0x105F76: type 0 -> `0x40039C`; 0x105FE8 / 0x106012: type 1 -> `0x400398` else `0x400394`). So it has an ATA branch.
  - **The EX 1.001 has the identical structure:** type reads at 0x105CBA / 0x105D2C / 0x105D56, IOMEGA table 0x171AF0 (refs 0x12AFB8 / D0 / EE), the same boot ROM call counts. So a CF patch for the stock EX = the same design at shifted addresses (the user wants it on the stock EX, not only Rosetta).
  - **Fastest next fact:** a tester puts a True-IDE CF card on the stock EX and reports the screen (Format offer? Wrong Disk? Insert Zip?). With Rosetta 2.00: LAB > DISK INFO.
- **MIDI remote keys + hardware-in-the-loop (2026-10-15, user: "looper trigger via MIDI so the loop lane can fix the
  loop logic itself"; PC = Focusrite 6i6 audio + MIDI):** a note on MIDI channel 16 = key code <note>, channel 15 =
  0x80 + note, velocity 64+ = SHIFT, note-off / velocity 0 = release. `m_on_tr` / `m_off_tr` queue them (channels
  15/16 never reach KEYS or the stock pad handlers) into an 8-word ring; the OS key dispatcher's `jsr 0x1311C6` (next
  key from the scanner, at 0x13F2FC) now calls `rk_getkey`, which returns a queued raw key first. So the key goes
  through the whole stock path (0x131556 group info, KEYMASK, group handlers g1 / g2 / g8, the screen) like a press.
  Test: `test_remote.py` runs the stock dispatcher: a remote PAD SAMPLING tap arrives at g2 as 0x0022 / 0x4022.
  PC side: `tools/sp808_midi.py` (winmm via ctypes, no packages): `ports`, `key PADSMPL`, `run "PADSMPL 120; wait
  4000; ..." --rec out.wav` records "Analogue 1 + 2 (Focusrite)" and logs each event's sample index (device counter).
- **Synth only (2026-10-15, user: "needs me to press a sample pad to get any sound"):** with SAMPLE 0, keys_enter goes
  straight to PLAY with no source (`keys_synth_only`, KNOSMP = 1). The page shows SYNTH ONLY; the sample layer is
  muted and voices hold while held, so the stale delay RAM is never heard. Raising SAMPLE while KNOSMP is set =
  `keys_need_src`: back to IDLE, and the next pad hit picks the source as before. A real take clears KNOSMP. Test:
  `test_synth.py` (out 261.5 Hz for C4, held 1.8 s, the source kept when SAMPLE goes back to 0).
- **Cursor bug:** the MFX block redefined `MCUR` (0x433), so the MPC page cursor shared the MFX cursor byte. Renamed
  MFX's to `MFCUR`; MPC's MCUR is RAM_BASE + 12 again. test_arp / test_voice now enter KEYS with SAMPLE 16, so their
  pad hit still picks a source.

#### Lane MFX: effect modes and sound
- **2026-10-22: VOICE = Narrator voice chain + vocoder (ENGINE row OFF / MFX / VOICE).** User: "open ex os and grab how
  they did theirs and make one thats better"; Narrator chain rebuilt + vocoder, "separate fx working together".
  Emulator-tested, NOT on hw.
  - **EX 1.001 findings** (sp808ex_v1001_raw.bin): FX pointer table 0x17C456 (25 algorithms), lengths 0x161EDE;
    algorithm -> block table 0x16D618 (8 bytes each: count + block indices); block records 0x16D6F8 + 0x18 (i - 1)
    (short / long name, param count, param list pointer); param records 0x1E bytes (name, min / max at +18).
    fx20 VoiceTrans + EQ + SimpleDelay, fx21 MicSim, **fx22 Vocal Multi** (NS, Limiter / de-esser, Enhancer, 3-band EQ,
    PitchShifter, Delay, Chorus), fx23 Guitar Multi, **fx24 Vocoder(10) + Stereo Delay** (vocoder params: Envelope,
    Pan, Hold, Mic Sens, Synth In, V.Char 1-10, MicMix Lev / Pan / HPF). Presets 0xB2 bytes, last word = algorithm,
    block switches = the 7 header words before the params. **"VO:Narrat." is a Vocal Multi preset** (only Limiter
    +12 / -24 dB / rel 90 / DES 30 @ 50 and EQ low -3 @10, mid +6 @20 Q 20, high +3 @50 on), not a vocoder one; the
    only vocoder presets are VC:Mono / VC:Stereo (Mic 80, Synth 80, all bands 70). Roland's vocoder DSP: 10 bands,
    ~55 words each, cascaded 2-pole band-passes (15-bit coefs), abs -> attack / release via op 0x50 skip -> mc0 VCA.
  - **Ours (tools/vocdsp.py, own program, words 0x3C-0x2E6):** modulator = FX send L (mic / LINE L), carrier = FX
    send R (pads / LINE R; the lead's ROUTING preset "VOCODER" sets the send pans). Chain: NS (fast-attack / RELEASE
    detector, de-clicked gate), limiter (feedback AGC, 15-bit release) + de-esser and enhancer sharing one high band,
    EQ = low / high one-pole shelves + mid SVF peak. Vocoder: 14 half-bands = 14 bands 2-POLE or 7 bands 4-POLE (pairs
    in series by parity), formant shift (carrier band index + semitones), RESO, ATTACK / RELEASE / HOLD, a level per
    band, mic mix with HPF, MONO / STEREO (bands L R R L ..). Slots 2 / 3 pass through (no routing change).
  - Fit: DSP1 = 678 words; chain ~117 + ~40 per half-band (15-bit pairs) -> 12; 8-bit coefficients for the upper
    half-bands (>= ~1.2 kHz, < 1 semitone error) -> 14 (10 words left). Band input scaled by q (unity peak gain) so
    BAND n is just a level; envelope at 1/64 scale so 8-bit rates reach k = 1/8192.
  - Host: vocdsp.values() is integer table math the H8 mirrors exactly (mx2_apply writes all 286 words; band math in
    one routine over a 23-slot VVAL block per half-band). VVAL reuses MFX's MSHAD / MVAL area (never both loaded),
    UI bytes VUI 0xDC0. VOICE program table 0x1B9200 (ledger). Blob +24 KB (138.6 KB).
  - Shared engine touched: `a.jmp('d_flush')` instead of bra16 (the Mac page draw code passed 32 KB), and a new row
    display 'sgn' (signed dB / semitones).
  - Model tests (vocdsp.py --test): mod 300 Hz -> 330 Hz harmonic 47x the 2530 Hz one; formant +12 moves it to 660;
    4-POLE as selective; release ~40 ms; HOLD keeps the level; NARRATOR EQ +6 dB @ 200 Hz; limiter -12 dB in -> ~thr;
    de-esser 8 kHz 0.39 vs 1 kHz 0.9; NS gates -60 dB to 0.1.
  - Queued after this (user): visual MFX page (chain drawn as boxes), "seriously advanced" reverse delay.
- **2026-10-21: CHORUS / FLANGER / PHASER moved into MOD** (user on v1.98: "those can be in the mod tab"; "add as
  many rows as you need, scrolling is fine"; old TYPEs removed; the Rosetta rule: a row per real param, nothing
  hard-wired). MODE = TREMOLO AUTO-PAN RING CHORUS FLANGER PHASER, rows RATE / DEPTH + P4-P6, labels by mode (ML4):
  CHORUS MIX / FEEDBACK / -, FLANGER FEEDBACK / MANUAL / MIX, PHASER RESO / MANUAL / MIX (user's picks). All
  host values, DSP unchanged: chorus FEEDBACK = efb, flanger MANUAL = + 0..10 ms (squared) on the centre, flanger MIX
  = TAB_MIX x 44/64, phaser MANUAL = sweep bottom 50 Hz..1.5 kHz with span = f * G(DEPTH) / 16 capped at 4 kHz
  (mulxu.w in mfa_pha; the v1.98 span table was for a fixed 150 Hz), phaser MIX = ap2 share w: R = x (64-w) +
  ap2 w, WBR = -(64q w >> 6) at SH5. Mode defaults reproduce v1.98 (phaser MANUAL 41 = 150 Hz, MIX 64 = 50/50).
  mfx_apply remaps MOD 3-5 to effective types 5-7 with (RATE, DEPTH, P4) as p1-p3 and P5 / P6 in MPPX + 1 / 2, as
  mfxdsp.values / eff_type. A MODE change on the tab loads (RATE, DEPTH, P4-P6) from mf_mdef (MLM = MODE seen last).
  The delay-RAM split depends on the MODE: mfx_msync (mfx_par and mfx_levels, so knobs too) re-splits on a MREGM
  change. CONTROLS + SLOT k P4-P6 (targets 13-21, 0..127 as is). RAM MPX / ML4 / MLM / MPPX at 0xDA0-0xDB1 (lane
  block). Gotcha: a `for n in ...` inside build() shadows uniq's counter `n` (TypeError in uniq): use n_.
- **2026-10-15: CHORUS / FLANGER / PHASER as own TYPEs (5-7)** (user chose: own TYPEs, stereo chorus/flanger, 2-notch
  mono phaser). Emulator-tested, NOT on hw.
  - **Scheduler (mfxdsp.Seq/schedule):** the old one-after-another placement left 216 nops in 581 words. Now the words
    are recorded in dataflow order and list-scheduled with the decoded ESP dependencies (acc read sees t-3, so a new
    chain may start under a pending store; IRAM/GRAM/mulcoeff/eramvar RAW/WAR/WAW; ERAM starts >= 6 apart, eramrd
    window; dmac adjacent). Roland's own FX code does the same overlap (316 of 715 A-stores have A macs in the 2 words
    before), so it's hw behaviour. The v1.97 selftest gave bit-identical numbers after the reschedule.
  - **SVF f through mc2** (`op30(2)` + dmac instead of coef pairs, same 15-bit precision): mc2 = fbase + span * u^2,
    u = the slot's MOD triangle (last sample) mapped to 0..1. FILTER = span 0, exact as before.
  - **CHORUS / FLANGER:** the DELAY read offset += tri * depth (coef + dmac pair, 1/8-sample steps); a second
    READvar pair (`es0`/`es1`, landing FE/FF) at offset - tri * depth = R. mc6 is read LIVE from eramvar, so the L
    interpolation must finish before the R eramvar (B accumulator) is written. In DELAY R reads the same offset, R = L.
    Each such slot gets MODLINE = 1024 words at the top of the delay RAM (MREGM bit 3+k), DELAY slots split the rest.
  - **Delay target resolution:** etb/etc only gave 16-sample steps (that was the v1.97 "echo 13264 for 13272" and the
    -5 in the DELAY selftest), which put the flanger's 4-sample minimum below zero = no wet. New word `etd` =
    -8 (half & 7): 2-sample steps (the accumulator is integer and the glide is NV = 128 T', so 1 sample needs T' 0.5).
  - **PHASER:** input (L+R)/2 (`xil`/`xir`), L SVF = ap1 = x - 2q bp (wb at SH5), R SVF input = ap1 (`sr`/`sf`), out
    = (x + ap1 - 2q bp)/2 (`xdry`), DRIVE dry L takes FR (`ddx`) so L = R. Model: notches at 62 / 362 Hz for f 150 Hz
    (theory 0.414 f / 2.414 f), ~1250 Hz at the 3 kHz top (the 2nd notch fades there: Chamberlin at f 0.43).
  - Program end 0x2D0 (32 words left). Host: MVAL (49) / MSHAD (58 x 3 x 2) moved to the MFX lane RAM 0xC00-0xD90.
  - Test: tools/test_mfx_mod.py (firmware words vs model, mask / WRITE bases / R groups, taps, feedback, phaser sweep,
    KEYS round trip).

#### Lane LOOP: Looper v2
- **DUB never ends / layer lost: likely cause + fix (2026-12-27, emulator only).** ARM_TRIGGER (0x13C30E) always sets 0xFFF0DC
  bit 0 ("no signal yet"); only the record start 0x13CAEC clears it (INSTANT), and it returns early when 0x4277D0 bit 1 is set. While
  bit 0 stays set, our record idle moves REC_T0 along (the take never reaches one loop) and stock's stop (0x13CBB4) drops the take.
  Fix: after the stock enter, a DUB clears 0xFFF0DC bit 0 and the wait flag itself. Test: `test_loop_timing.py` with the bit stuck
  (old build: DUB for ever). WHY the bit would stay set on hw is not known: trace K now holds 0xFFF0DC in its high byte. A tap
  during DUB is ignored since v1.9. Still open: the gap between the closing tap and loop 1.
- **Timing debug build (2026-10-15, for one hw run):** each trace entry also stores ms since the last looper press
  (LV_TRT 16 words, LV_T0 = tick of the press, both in the LOOP RAM block). ENTER on the LOOP page cycles
  OFF -> VALUES ("Xhhhh") -> MS ("Xdddd", 9999 max) -> OFF. New trace points: K = take armed (0x22 enter, value
  LSTATE), I = first record idle (value = 0x4277D1 byte << 8 | trigger mode 0x4277C9), Q = a press during a take
  (value = REC_MS), B = stock write begins (0x23 event 2), N = layer note-on (value = layer). Close-tap pipeline:
  R Q S E P B W D G N. Emulator (stock faked, so near-zero cost): note-on 105 ms after the press; DUB arms at 0,
  I at 19, auto stop at loop + 150 ms. Test: tools/test_loop_timing.py.
- **v0.9b HW TEST (2026-10-15, v1.97 on the card, PAD SAMPLING):** layer 1 records and loops OK; **loop 1 keeps
  playing during DUB** and the screen shows DUB (overdub-while-playing works on hw). Bugs: (1) DUB never ends by itself
  after one loop; (2) a tap during DUB ends it but the layer is lost; (3) lag = a gap between the closing tap and
  loop 1 starting. Emulator (test_v09 + build_v10, unknown stock calls 0x132880 / 0x132866 as no-ops): DUB auto-ends
  after one loop and layer 2 is kept, so the hw difference sits in stock behaviour the sim fakes. Waiting for a
  repro + trace photo from the user.
- **RE pass 2 (2026-10-15, emulator): voice slot n = mixer group n = fader n. PROVEN, with one catch.**
  - Fader poll **0x13570E**: table 0x164C42 = (ADC, strip) pairs 0/0 1/1 2/2 3/3 5/6; ADC 4 -> strip 4 (MIC/LINE) or 5
    (if 0x1364BC != 0). Strip records 0x426DDE + 0x12 * strip (+2 last raw, +4 value). Change -> 0x135806(strip, flags)
    -> 0x135882 -> function table 0x164C54 (10 B: mixer idx, idx for strip 6, fn, arg); LEVEL = entry 12 -> 0x13593E.
  - Strip -> group table **0x164C4C = 00 01 02 03 04 FF 06** (strip 5 = "pads": FF = applied to every slot in 0x43B627).
  - Groups 0-3 skip 0x11F2AE: 0x13593E reads status 0x14E83A(group) (bit 7 -> level 100, bit 0 -> fader value
    (strip +4) * 0x43B629[group] via 0x14E476, else 0), then **0x120790(group, e0 level, r1 pan)**: stores mixer
    params idx 11/12 (0x422018 + 0x2A * g + 22/24) and writes the DSP0 word from table 0x1601DE = w171 / w183 / w195 /
    w1A7 / w1B9: the channel LEVEL words of the mixer map. 0x1207D6 = a coefficient pair from 0x1601E8.
  - Emulator (fader poll with 0x11F2AE / 0x120790 / 0x1207D6 stubbed to log): ADC0 -> LVL(g0), ADC1 -> LVL(g1);
    ADC4 -> MP(g4, 11), ADC5 -> MP(g6, 0) (master).
  - **Catch: 0x43B627 = "pad plays on slot n" mask** (set by 0x14E9F4(slot) from the pad voice start at 0x14ECF4,
    cleared by 0x14E9C0 at voice stop; bits from 0x16A18A = 1/2/4/8; 0x43B628 gets the same bits). With bit n set,
    fader n is **ignored** for group n (emulator: ADC0 -> nothing) and strip 5's level goes there instead.
    Roland's own pad-level code writes group = slot, which also proves slot n's stream comes out of channel block n.
  - **v2 recipe:** (1) 0x14EC7E `jsr 0x1000A6` -> `lv_alloc` (loop pad k -> slot k); (2) 0x14ECF4 `bsr 0x14E9F4`
    (4 bytes, room for a jsr) -> `lv_mask`: stock, then for a loop slot clear its bit in 0x43B627 and call
    0x135806(k, 0x1000) so fader k applies at once. Still to check: status 0x14E83A for a pad slot (bit 0 set?),
    what 0x43B629[n] holds for pads, and the other 0x14E9F4 callers (0x14EDB0, 0x14F072, 0x14F368) re-setting the bit.
  - **Other allocator caller 0x14EEB8** = 0x14EEAA, a one-voice special start (class 0, owner 0x40, slot kept in
    0x43B652, stop 0x14EF38). Installed by 0x138438 (from 0x137EBA, flags 0x427578 bit 1 / 0x4278E2 bit 3) as the
    0x4275AA hook for pad @0x403242 (first free pad, else 15). Not identified yet (a monitor / preview voice?).
    Risk for v2: when all 4 slots are busy it steals one through 0x1002A6, so it could take a loop's slot.
- **2026-10-15, user decisions for v2:** faders = loop n pinned to the Tr.n voice (stock faders); the 4 loops = fixed
  pads in their own pad bank; loop select = simple first (an on-screen selector, maybe "move a fader to select" or
  "next loop at the wrap" later). v0.9b hw test list handed to the user (runs through the lead). RE only until the
  plan is OK'd and the hw test is in.
- **RE: where a pad gets its voice (= the pin point).** Pad note-on 0x13749E queues (bit 2 of +1, 0x150CEE) only
  when busy, else 0x137534 -> **0x14EC5E(r0l = pad, er1 = params)**. At **0x14EC7E `jsr 0x1000A6`** (flags +14) picks
  the voice slot **0-3** (only 4 stream voices for pads and tracks together):
  1. 0x100278: a slot whose class byte 0x40330A[s] & 0x70 equals flags & 0x70 (same group retriggers its slot);
  2. else the first s with 0x403302[s] == 0x96 (idle) and not in busy mask @0x40330E | @0x40330F;
  3. else 0x1002A6 steals (busy | 0x43B626 | slots with 0x40330A[s] & 3).
  Then 0x43B62D[slot] = param +2, voice setup 0x14EA28(slot), 0x43B635[pad] = slot, 0x43B631[slot] = pad + 0x10;
  a pad that owned the slot before is stopped (0x1375A8). Other 0x1000A6 caller: 0x14EEB8 (not looked at).
  **Plan:** patch that jsr to `lv_alloc`: looper bank + loop pad k -> slot k, else jmp 0x1000A6. Still to prove in
  the emulator: slot n = the mixer channel that fader n (LEVEL index 11) drives.
  **Limit:** 4 loops = all 4 voices, so no other pads / tracks while 4 loops play (8 mono = the voice hack, later).

### v1.97 (1197, 2026-10-15): MFX effects (user: per-slot TYPE; FILTER, DRIVE/LO-FI, DELAY, MOD; tested via line in)
- **DSP1 program (tools/mfxdsp.py, 0x3C..0x28F of 0x2F1):** every slot runs FILTER -> DRIVE+CRUSH -> MOD -> DELAY;
  the TYPE switches one block on, the others are transparent by coefficients (OFF = exact x1, checked).
  FILTER = Chamberlin SVF per channel (15-bit f / q, LP / BP / HP), DRIVE = 2 gain stages into saturation (to 48 dB)
  + one-pole TONE + CRUSH (sample & hold through delay RAM: write every sample, READvar at n mod 2^k), MOD = triangle
  LFO into mc0 / mc1 gains (tremolo / auto-pan / ring), DELAY = one mono line, READvar + interpolation, offset glides
  (1/128 per sample), feedback, MIX; slot LEVEL folded into the output dry / wet.
- **Host:** mfx_apply -> MVAL (31 values from tables, mfxdsp.values is the Python twin) -> mfx_write sends only the
  words whose (coef, shift) changed (MSHAD shadow; a CUTOFF step = 4 writes). TYPE change loads that type's default
  params (P_DEFAULT) and re-splits the delay RAM between the DELAY slots (mf_regt / mf_regp by mask, MREGM).
  CONTROLS: 13 targets (levels + SLOT k P j, scaled to the param's range by TYPE). UI: MFX tabs FX CHAIN, SLOT 1-3
  (rows TYPE + 3 params whose labels / displays follow the TYPE: Mac engine 'dyn' rows), CONTROLS.
- **Delay RAM rules learned (all in the model, KEYS-proven ranges):**
  - READvar offsets kept < 65536 (KEYS proved that range on hw): crush regions 8..472, dummy lines 480 / 488 / 496,
    delay lines 512..65520 split 1 / 2 / 3 ways (max 1480 / 740 / 490 ms).
  - Data written at offset w moves up one offset per sample and is overwritten by the next writer above it after
    (w_next - w) samples: a line's room is the gap to the next WRITE offset above (all three slots wrote at 512
    once -> no echo).
  - The loader can't write E fields: after our load every word's E field is cleared (stride-5 group writes) and ours
    are set; KEYS load and MFX OFF clear ours (stale groups would start transactions in the other program).
  - The delay line records in every TYPE: switching to DELAY plays what passed ~D ago (fine, like trails).
- **ESP facts found on the way:** op 0x60/0x64 input `~x & 0x7FFFFF` is 1 - x, not -x (my first offset math was off
  by -2^29); keep negative states and multiply by -128 (KEYS' -X trick). A multiply and its lo7 / mulcoeff dmac must be
  adjacent: Seq.pair() keeps them out of the 0xF1-0xFF gap.
- **Emulator:** mfxdsp selftest (all blocks), tools/test_fx.py through the firmware: LP 200 Hz 1.08 / 4 kHz 0.018,
  HP 0.16 / 1.05, param clamp, 4 writes per CUTOFF step, DRIVE clips, DELAY echo 13264 for 13272 (16-sample steps),
  split regions + WRITE bases rewritten, tremolo 0.22..1.0, bypass x1, knobs -> params, KEYS round trip clean, no odd
  accesses. **Not on hw yet:** slots 2/3 (GRAM path) and everything by ear.

### v1.96 (1196, 2026-10-15): LAB BUTTONS sees every key
- **hw v1.95:** menus OK (names back). LAB BUTTONS stayed empty: the key dispatcher 0x13F2F0 gives each key to
  its group handler first (KEYGROUP_TABLE, 16 groups) and only sends it to the screen (event 9) when the handler
  returns 0; most stock groups eat their keys. Only arrows (group 7) and EXIT / ENTER (group 11) got through.
  The test harness skipped unhooked groups (r = 0), so the BUTTONS test passed with keys hw never delivers.
- **Fix:** `bt_mask` (idle): while LAB BUTTONS is shown, KEYMASK 0x427906 = FFFF (every group skipped -> every key
  to our screen); the old mask comes back on ENTER (menu), EXIT, any other tab and the leave event (BTMASK / BTON).
  Harness: KeysSim honours KEYMASK, and `stock_eats = True` makes unhooked groups eat keys like hw.
- **hw LCD ICONS (v1.95, photo):** all 184 free 7-seg bits on -> nothing new lights. The same LCD RAM words show
  our VER / POLY digits, so the writes do reach the glass: those bits drive no segments. No hidden icons.

### v1.95 (1195, 2026-10-15): data tables word-aligned (v1.94 hw bug)
- **hw v1.94:** MFX / ROUTING pages show numbers (64, 100) but every name value is blank (ENGINE, SLOT AT, PRESET,
  FX AT). Slot select itself works.
- **Cause:** h8asm `align2` guessed the current length and counted `abs24` items (jsr / jmp to a label, 3 bytes)
  as 0. From the first such jmp on (the v1.91 trampolines) every "aligned" table landed on an odd address
  (mf_offon 0x17ECE9, rt_locn, lfo_inc, ratio_fine, arp_bpm, bit16 ... all odd).
- **Why the emulator passed:** the H8S ignores address bit 0 on word / long accesses (reads the even address, no
  address error); h8emu read the odd address exactly. On hw `mov.l @er2` from the name table built pointers like
  0x001817 -> empty strings. The same hits every word table read: LFO rates, pitch ratios, ARP tempo, bit masks.
- **Fix:** `align2` is now a layout-time item (pads by the real pc); h8emu masks bit 0 on word / long accesses like
  the chip and logs each odd one in `Emu.odd` (test_v10 prints it). v1.94 under the strict emulator reproduces
  the hw failure (row_str reads 0x001817 on the MFX page); v1.95 renders OFF / MASTER / 64 with no odd accesses.

### v1.94 (1194, 2026-10-15, emulator-tested, NOT on hw): voice modes MONO / GLIDE / UNISON
- **Validated (2026-10-15 ~03:15):** build staged in work/v194 (source 74978c7, also has the MFX pad switches and the
  boot sweep): the full test_v10 suite passes (same results as v1.91) and so do test_route / kset / padled / lfo /
  arp / voice / mfx.
- **VOICE tab** (DDS-DSP, 6th: VOICE MODE): MODE POLY / MONO / UNISON, GLIDE (OFF, 10-2000 ms), SPREAD (unison
  detune 0-15).
- Notes flow pads / MIDI -> ARP (if on) -> voice mode (vm_on / vm_off) -> keys_note_on / off, so MONO + ARP = a mono
  arp with glide.
- Every pitch write (keys_osc_note, voice_repitch) adds `pitch_off` = LFO_OFF (vibrato) + GOFF (glide) + VDET[voice]
  (unison), in 1/16 semitones; the sample's fields come from `ratio_fine` with the same offset.
- MONO: one voice (MV), a held stack (MHELD, last note wins). A new key while it sounds = legato: VKEY / VPAD move to the
  new key and GOFF = (old - new) x 16 + where the glide was; glide_tick takes GOFF linearly to 0 over GLIDE. Releasing
  the sounding key glides back to the last held one; the last release ends the note.
- UNISON: each note starts 4 voices (VDET = -3 / -1 / +1 / +3 x SPREAD / 4), half level each; POLY clears VDET.
- MODE changes release every held voice and clear the offsets (no stuck or detuned voices).
- ARP step clock now advances by exactly one step (AT += step, catch up if more than a step late): no tempo drift.
- Emulator (`tools/test_voice.py`): POLY C+E = 261.6 / 329.6 Hz; UNISON SPREAD 8 = 4 voices at 256.0 / 259.7 / 263.5 /
  267.3 Hz, level 24 each (half); MONO C then E on the same voice glides 261.6 -> 329.6 Hz in ~150 ms (GLIDE 150),
  E up glides back to C, C up releases (MV FF); GLIDE OFF jumps; MONO + ARP = one voice at a time.
- Fixed while testing v1.93: the ARP list shifts loaded the data byte into r1h while er1 was the pointer (insert /
  remove in the middle of the list wrote the wrong cell, a released key stayed and its note hung); now r2l (saved).
- Boot: a 3-pad light comet sweeps pads 1 -> 16 (30 ms a step) with the boot sound, then the stock pad LEDs come back
  (pads_take / pads_give; KEYS starting meanwhile stops it cleanly).

### v1.93 (1193, 2026-10-15, emulator-tested, NOT on hw): arpeggiator
- **ARP tab** (DDS-DSP menu, 5th: ARPEGGIATOR): MODE OFF / UP / DOWN / UP+DOWN / RANDOM, TEMPO 60-240 BPM (1/16 steps),
  GATE 25 / 50 / 75 / 100 % (100 = legato), OCTAVES 1-3.
- Pads and MIDI notes go through arp_on / arp_off: ARP off = straight to keys_note_on / off; on = a sorted held list
  (up to 8, repeats ignored). arp_tick (every KEYS pass) steps every 1/16, ends the note at GATE, plays held[i] + 12 x
  octave (above the top key: a rest). UP+DOWN turns without repeating the ends; RANDOM = 16-bit LCG.
- Changing MODE stops the arp note, empties the list and releases notes held before (no stuck voices).

### v1.92 (1192, 2026-10-15, emulator-tested, NOT on hw): DDS-DSP LFO
- **LFO tab** (DDS-DSP menu: OSCILLATORS / SAMPLE ATTACK / ENVELOPES / MODULATION): WAVE (TRIANGLE / SQUARE / SAW /
  RANDOM = sample & hold per cycle), RATE (0.2-15 Hz), PITCH (0-16 = up to a semitone, shown in cents), FILTER (0-16 =
  up to +-64 knob units on the cutoff), LEVEL (0-16 = tremolo depth), DELAY (fade-in after each note-on, 50-8000 ms).
- One global LFO on the host (no DSP words: DSP1 is full), phase from the 1 ms clock, applied at most every 15 ms:
  - vibrato: LFO_OFF (signed 1/16 semitones) is added in keys_osc_note (osc table index) and picks the sample's pitch
    fields from `ratio_fine` (61 keys x 16 steps); only sounding voices are rewritten, only when the offset changes.
  - tremolo: TREMF (1..64) scales every level write (`trem_scale`: 2 x level x TREMF / 64), so the envelopes and the
    LFO never fight over the level coefficient.
  - filter: FLFO is added after knob A + filter env in kv_env (clamped 0..126).
  - Signed math stays unsigned with u = v + 64: offset = (u x depth >> 6) - depth.
- Back to rest when every depth is 0 (offset 0, TREMF 64, FLFO 0 written once).
- Emulator (`tools/test_lfo.py`): vibrato TRIANGLE 2 Hz PITCH 16 swings the saw 246.9-276.2 Hz around C4 (one
  semitone each way), the sample's pitch fields by 1.116 (2^(2/12) = 1.12); PITCH 0 -> 261.6 Hz again; tremolo SQUARE
  4 Hz LEVEL 16 = level target 96 <-> 1; FILTER 16 SAW 2 Hz = cutoff offset +63 .. -64; DELAY 500 ms fades in.

### v1.91 (1191, 2026-10-15, emulator-tested, NOT on hw): ROUTING + LAB tiles, Mac page engine
- **Mac page engine** (build_v10 `MAC_PAGES`): one table-driven generator for every Classic Mac page (window, 3-row
  list, submode menu with full names and `>`, scroll bars for lists and menus > 3). DDS-DSP moved onto it. Item =
  (label, RAM byte, min, max, apply routine, display: number / table / OFF / name list / pan); a tab can also be a
  routine name (own body: `<name>_d` draws inside the window, `<name>_k` gets the keys, EXIT home, ENTER = menu).
  Wide values (range > 31) step with the dial's speed (1..8 per pass, KSTEP), buttons step 1.
- **ROUTING tile** (Roland's own mixer, so the stock screens agree with it; NOTES "DSP0 mixer map"):
  QUICK SETUP (PRESET: DRY / INPUT FX / LOOP FX / MASTER FX / REC FX / FX PATCH, FX AT = the 16 FX LOCATIONs,
  FX RETURN, MASTER), LEVELS (tracks A-D, input, REC BUS), PAN, FX SENDS (+ send master), AUX SENDS (+ AUX master).
  FX AT writes the stock setting (0x426DD1, bit 7 of 0x426DD0) and calls Roland's apply (0x1361CE), because the OS
  re-applies the location on pad playback (0x14E8B0 -> 0x1361FE): a bare MIXER_PARAM(7, 0, code) would not stick.
  LOOP FX = SEND/RETURN with tracks A-D sending 100, the input 0, send master 100.
- **LAB tile** (hidden hardware): ANALOG INPUTS = the 14 raw ADC bytes (0x426CBE) as live bars (40 ms), the selected
  channel inverted with its name and value (names from CONTROLS.md: 0-3 faders A-D, 4/5 fader 5/6?, 6-8 PARA-A..C,
  9/10 BEAM L/R, 11 FOOT SW; 4/5/12/13 to confirm on hw);
  BUTTONS = the last key event, its name from the factory SW CHECK table, the code, UP on release.
  LED SHOW = every LED one at a time (</> step, UP = chase every 90 ms, DOWN = stop) with its factory name and code;
  each LED's own state is put back when it is left (and on leaving the tab / page).
  LCD ICONS = the 7-segment line's 184 bits that no digit uses, one at a time (</>, with row / word / bit) or all at
  once (UP): if the glass has hidden icons they light up; the line is put back on leaving.
  PAD VU METER = the input meter (LVL_L / LVL_R 0x427838 / 0x42783E) on the pad LEDs, pads 1-8 left, 9-16 right,
  4.5 dB per pad; the stock pad LEDs are kept and put back (shared with KEYS: pads_take / pads_give).
- **KEYS: sample + oscillators**: with SAMPLE and any oscillator on (LA off, loop off) a held note no longer stops at
  the sample end: the sample is cut there (the LA cut, VLAT = VSEND) and the oscillators hold the note. (Found by the
  suite: ENV DECAY/SUSTAIN with SAW + SAMPLE ended at the 439 ms take.)
- **Validated (2026-10-15 ~02:00):** the full `test_v10.py` suite passes on the v1.91 build staged in work/v191
  (source commit 4e1cf7d): KEYS, PAD BANK, S-EDIT keys, REVERSE / LOOP, DDS OSC / LA / ENV (decay to half and holding,
  filter env), routing on enter / exit / mode keys; plus test_route / test_mfx / test_kset / test_padled.
- Tests: `tools/test_route.py` (ROUTING presets / FX AT / mixer calls / dial step, LAB bars / channel / key names).
- **S-EDIT on the Mac engine**: same rows and keys as before (RELEASE, THRU / REVERSE / LOOP with ENTER = toggle), then
  CUTOFF / RESO / ATTACK (knobs A / B / C) as read-only rows; no submode menu (engine option `menu=False`, read-only
  rows = apply 'ro'). `tools/test_kset.py` replays the old key sequences.
- **MFX tile (interface + hooks; the sound blocks wait for ears + an audio loop):** our DSP1 program
  (`tools/mfxdsp.py`, table at DSP_BASE + 0x900) serves all **three** DSP0 insert slots; each slot is a stereo LEVEL
  block for now (64 = x1, 127 = x2, 0 = silent), which is enough to prove the slots on the unit by ear.
  - FX CHAIN: ENGINE OFF/ON, SLOT 1-3 AT (OFF + the 14 insert points), SLOT 1-3 LEVEL. CONTROLS: KNOB A/B/C, BEAM L/R,
    FOOT SW -> OFF / SLOT n LEVEL (raw ADC >> 1, applied on change).
  - ON: saves the stock FX LOCATION, closes the write gate (KGATE bit 1; KEYS uses bit 0), loads our program (mute,
    load, FX_CUR = 0xFFFF, levels, unmute), routes: slot 1 the stock way (index + bit 7 + 0x1361CE, so EFFECTS off =
    slot 1 off, and the OS's re-apply on pad playback agrees), slots 2/3 straight MIXER_PARAM(7, 1/2, code).
  - OFF: gate open, slots 2/3 to code 0, the stock location back, and the stock FX patch reloaded with Roland's
    0x1081D6(0x42235E) if its algorithm word is < 20 (**wrong up to v2.46**: 0x42235E is FILTER & ISOLATOR, the effect patch is 0x42225E, see v2.47).
  - KEYS and MFX share DSP1: each load clears the other's "loaded" flag; mfx_guard (idle, our screens only) reloads
    MFX after KEYS gives DSP1 back.
  - Emulator (`tools/test_mfx.py`, DSP1 model): load through the flash table, all slots x1.0, slot 2 at 32 -> x0.5,
    knob A -> slot 3 level 100 -> x1.56, Roland's writes dropped while on, passed after OFF, KEYS round trip reloads.
  - Hw test idea: ENGINE ON, SLOT 2 AT TR.A POST-EQ, SLOT 2 LEVEL 0 -> track A (the pad voice on channel A) silent.
  - v1.94: CONTROLS row PADS 1-3 = PLAY / FX SWITCH: on the MFX page pads 1-3 bypass / enable slots 1-3 (a bypassed
    slot = x1), their LEDs show the slots that are on (pads_take / pads_give), pads 4-16 still play.

### Hidden stuff (log of finds, 2026-10-15)
- **3 FX insert slots in DSP0, Roland uses 1** (mixer group 7 index 0/1/2): slots 1/2 send on GRAM D0-D6 and return on
  64-6F; no Roland DSP1 program reads them. Our own DSP1 programs can run 3 effects at 3 mix points.
- **AUX bus** (send 1 per channel + AUX master) feeds INS AUX-OUT / the AUX jacks; **REC bus** (per channel MIX or REC).
- **Direct outs**: DSP0 writes every track's signal to GRAM g[E0]-g[EE] (+ g[88]/g[8A]); a second tap selector
  (mixer group 6 index 11) picks any of the 15 tap points for g[EA]/g[EC].
- **14 peak meters** computed in DSP0 (0x27E-0x2ED) into GRAM g[84]-g[C6].
- **Factory test mode** (power-on combo ST D + EFX D -> 0x11BDE6, see the combo table; CONTROLS.md had most of it): LCD / ENCODER / SW / LCD
  CONTRAST / FADER / POT / **BEAM CHECK (L + R sensors)** / FOOT SW / MIDI / Zip / IDE / **SCSI + DIGITAL (coax / optical)
  CHECK for an "SP808-OP1" option board** / ANALOG CHECK (Fs 44.1 / 32 kHz, LINE / PHONE, MASTER / AUX / M+A outputs,
  AUX IN) / LED CHECK / DEVICE CHECK (CPU, DRAM).
- The factory DEVICE CHECK also runs an **ESP CHECK** (0x126C02, strings 0x160B1C): PRAM / IRAM / GRAM / ERAM of both
  DSP cores, NG / OK each. The OS was built **Sep 20 1999 11:03:14** (string right after it).
- D-Beam = ADC 9 / 10 read through curve tables (0x127A66 -> 0x426D12 pointers); 0x12780E = raw ADC n + 9.
- **System parameters live in flash, not on disk** (save routine around 0x122E40): a 0x6500-byte image of the flash
  sector at 0x1F0000 is rebuilt in RAM (er6): 0x1F0000-0x1F63FF copied back as it was (unknown contents, kept), the
  33-byte system params from RAM 0x43B3D8 at +0x6400, the tag "TS25ESYSTEMPRMxxBAK" (0x1608D0) at +0x64F0; then the
  boot APIs 0x4005C4 (erase) / 0x4005D4 (program) write it back. Load (0x122F7C) checks the tag first.
  **+0x6421 .. +0x64EF (207 bytes) are free**: room to make our settings (DDS patch, ROUTING, MFX, LFO / ARP / VOICE)
  survive power-off by hooking the save after the image is built (copy our block in) and reading 0x1F6430 at boot.
  NOT done: it writes flash, so it waits for the user's OK.
- **LEDs: 65, driven by code** (the same codes as the keys: pads 10-1F, LOC 40-43, EFX 50-54, STATUS 60-67 = A-D x 2
  colours?, F4 / C4-C9 / 30-31 = LED-only). API: 0x132866(code) on, 0x132880(code) off, 0x13289A / 0x1328E0 /
  0x1328FC / 0x132934 / 0x132944 = blink variants (masks 0x4273B0 / 0x4273D0); state bits 0x427390 + 2 * (code >> 4),
  bit mask table 0x16464E[code & 15]; 0x13268C + 0x132564 push a row to the hardware. Factory list: 0x15F91E.
  Ideas: KEYS voices on the pad LEDs (done in v1.91), a VU meter on the pads, MFX slots on the EFX LEDs, a boot
  light show.
- **7-segment line = 2 rows x 12 LCD words** (row 0 at 0x40187A, row 1 at 0x401892, cleared by boot 0xA258, written
  by boot 0xA27C = API 0x4003E4). 25 digits in 4-bit groups: type 0 bits 13-10, type 1 bits 9-8 + 5-4, type 2 bits
  3-0 (types 0xA226, word offsets 0xA23F). Word 11 of both rows and bits 15-14 / 7-6 / 3-0 elsewhere are never
  written by a digit: 184 free bits = candidate icons (LAB LCD ICONS lights them on the unit).
- Mixer levels: 100 = the OS's nominal level (it writes 100 for master / input / tracks), 127 = about +6 dB over it
  (coefficient 63>>3 vs ~4.0), 64 = about -10 dB.

### v1.9 (1190, 2026-10-14): DDS-DSP tabs OSC / LA / ENV (host only, no DSP words)
- User picked LA + ENV and LFO first, DDS before Looper v2 (and will test the old looper meanwhile).
- **Tabs:** ENTER cycles OSC / LA / ENV (title row, current tab inverted), UP/DOWN pick, dial / LEFT / RIGHT change.
- **LA** (D-50 style, sampled attack + synth sustain): TIME (sample time after the note start, 0 = off), FADE (fade-out
  length), SAMPLE. With LA on a note never ends with the sample (VEND = never, no loop handoff): after TIME the
  voice's own mxs coefficient ramps SAMPLE x 4 -> 0 over FADE (host, written when the value changes); at the sample's
  end (VSEND, the old VEND) it is cut to 0 anyway, so the oscillators carry the note. VLAS per voice (1 fading, 2 out);
  la_reset restores mxs when a voice is reused (note-on, loop continuation); dds_ap0 skips voices LA owns.
- **ENV:** ATTACK (= S-EDIT knob C), DECAY (0 = off, time for a full-scale drop), SUSTAIN 0-16 (VSUS = velocity level x
  SUSTAIN / 16), RELEASE (= S-EDIT), FLT ENV 0-16 (x 8 cutoff-knob units on top of knob A), FLT DEC. Decay steps
  VTGT (and VLVL in state 2) down to VSUS every DEC_PER ms (states 2 and 6, so a loop handoff fades in to the decayed
  level; kl_prep carries VSUS). The filter is one SVF on the voice sum, so its envelope restarts on every note-on
  (paraphonic): cutoff = knob A + env, written through keys_cut_env (frequency words only) when it changes; knob A
  127 (filter off) disables it.
- Code passed 32 KB: h8asm now turns an out-of-range bsr16 / bra16 into jsr / jmp @aa:24 (same 4 bytes); the draw
  dispatcher's conditional branch to lp_draw goes through a jmp.

### v1.82 (1182, 2026-10-14): DDS-DSP labels, POLY on the 7-segment line
- User: keep the mixer (every wave its own level) and the DDS-DSP name, clearer labels: PULSE -> SQUARE, PW -> WIDTH,
  UNISON -> SAW2 (the page is a per-voice source mixer, not slots).
- 7-segment line on the KEYS / S-EDIT / DDS-DSP pages while KEYS owns DSP1: " POLY n" = voices with VSTATE != 0
  (playing, starting or releasing), live every idle pass, instead of the ROSETTA / VER / MB ticker (user: "POLY reads
  well in numeric").

### v1.81 (1181, 2026-10-14): idle oscillators frozen, 7-seg R / M
- **Confirmed on hw 2026-10-14:** "works now no back noise".
- **Hw report on v1.8:** synth notes play with the right envelope, but a background drone of the same wave sounds
  under them ("similar issue to earlier with the sample keys mode", i.e. v1.71's idle voices). The model is silent
  there. Reading: v1.72's hard mute (lvlk 0 + g 0) may have worked on hw through g = 0 alone (the sample read frozen
  = DC), so idle voices may keep a level on hw; v1.8's oscillators don't stop with g, so they drone at the last notes.
- **Fix 1:** the idle mute also writes og / og2 (phase feedback) = 0: phase = increment = constant (DC); unmute
  writes 64 back (before the voice starts, same pass).
- **Fix 2 (belt and braces):** TRI / PUL / JUNK moved 0xC0-0xC4 -> 0x9A-0x9E. No Roland DSP1 program (base + 20 FX)
  uses IRAM 0xB0-0xEF (only DSP0 does; fx18 reaches 0xAF), so that range is unproven on DSP1. Voices 4-7 still keep
  OPH1/OPH2 at 0xB0-0xBF: next suspect if the drone stays.
- Shared mulcoeffs: DSP0's program writes only mc3 / mc4, the DSP1 base and FX only mc0-mc2: Roland partitions them,
  which fits "DSP1 has no mc3" (DSP0 owns it). mc2 (our level) is safe.
- **7-segment line:** R = Γ (segments a e f) instead of the small r; "MB LEFT" -> "MMB LEFT" (M = two digits, wide
  M), the leading space dropped so 3-digit sizes still fit the 12 digits.

### v1.8 (1180, 2026-10-14): DDS-DSP, oscillators in every KEYS voice
- v1.72 confirmed on hw ("works now"; one hang once after fast chords, didn't come back). Pushed (90ab838).
- **New home tile DDS-DSP** (page P_DDS = 5, after S-EDIT; 6 tiles, the home view scrolls so the cursor stays on
  screen). KEYS stays live there (pads, MIDI, PAD BANK, knobs). Items, 2 columns x 4 rows, UP/DOWN + dial:
  SAMPLE 0-16, SAW 0-16, PULSE 0-16, PW 6-94 %, TRI 0-16, UNISON 0-16 (detuned 2nd saw), DETUNE 0-94 cents
  (1/16 semitone steps), OCT -2..+2. Levels x4 -> SH6 coefficients (16 = 1.0). SAMPLE 0 = synth only: notes hold
  while the key is held (no sample end, no loop handoffs).
- **DSP voice block 44 -> 57 words** (voices 0x100-0x2C7). Oscillator 1 = a raw 24-bit phase (the saw itself):
  increment = o2 * 32768 + o1 * 512 + o0 * 8 per sample (constants 0x400000 / 0x10000 / 0x400 with SH7), host
  table osc_tab (MIDI 12-121 in 1/16 semitones, 3 bytes). Pulse = sat(sat((saw + pw) * 15.9) * 15.9), edge
  1/252 of a cycle; triangle = 2|saw| - 1 (op 0x7C abs). Oscillator 2 = the unison saw, detuned by DETUNE steps.
  The sample interpolation moved from A to B (op30 acc_b) so A could run the oscillators; the mix is in B:
  B = sat(sample) * SAMPLE (op 0x1C store + reload) + saw + pulse + tri + unison, then SMP -> x level (mc2).
  An 'fm' word (unison saw of the last sample into osc 1's phase) is in place, coefficient 0 (FM = v2.0).
  Shared temps TRI/PUL/JUNK at 0xC0/0xC2/0xC4, OPH1/OPH2 per voice at 0xA0 + 4v. ERAM reads unchanged (rdA +17,
  rdB +23); the FC/FD latches are read at +31/+36 (any time before the next commit).
- Model: saw / pulse 50 % / pulse 75 % / triangle all at 261.6 Hz (C4 on pad 8), unison +12.5 c beats at the right
  rate, the sample path gives the same numbers as before.
- Host: keys_osc_note (note-on and loop continuations) writes both oscillators' 3 fields; dds_apN write one item to
  all 8 voices (only while KEYS owns DSP1); keys_load re-applies them after a program load.

### v1.72 (1172, 2026-10-14): PAD BANK inside KEYS, idle voices hard-muted, keys +6 dB
- **Hw v1.71:** background much lower but still there; it's "a mix of notes" looping every 1-3 s, THRU off doesn't
  change it -> not the pass-through. Roland's DSP1 base (58 words) has no ERAM access, the loader writes all 708
  words (no stale FX code). Explanation that fits: idle voices keep running at their last pitch (X drifts at 1 - r,
  the read address moves at speed r) and replay the whole ERAM ring (the take, at that pitch) every 1.5/3 s; audible
  only if their level isn't exactly 0 on hw (the model decays it to 0; cause on hw unknown).
- **Fix:** idle voices hard-muted per pass (VMUTE): 'lvlk' = 0 (L = t * 512 = 0 exactly, no smoothing residue) and
  'g' = 0 (phase held: X = REF - delta, the read address stays fixed = one word, DC). Back to lvlk 63 as soon as
  the voice is busy (note-on state 1, loop continuation state 7), before kv_tick starts it. keys_load clears VMUTE.
- Checked: Roland's coef writer 0x108936 skips writes while @0x411B65 & 3 == 3, but that is only set inside the DSP
  word read 0x1098DA (used by the DSP RAM self-test), so no dropped writes in normal play.
- **Keys +6 dB:** the level coefficient is 2 * VLVL (0..126; one voice at the default 48 = 0.375 of the sample).
- **PAD BANK (0x20 / SHIFT 0x120) on KEYS / S-EDIT** never reaches the stock: the stock opens the bank screen 0x0B
  (0x13797A -> 0x140016), our screen gets the leave event (KEYS lets go of DSP1) and the stock switches banks
  behind KEYS' back (hw: pads went back to the old bank / silent, reset needed). Now: playing -> back to picking with
  bank mode on; picking: PAD BANK = bank mode, again = next 16 banks (1-16 .. 49-64); a pad = that bank (no
  sampling), EXIT cancels; the map lights the bank's pad. Group 2 also has 0x23 = HOLD (0x1377C8), 0x21 eaten.

### v1.71 (1171, 2026-10-14): background "oscillation" on hw, pass-through per channel, THRU toggle
- **Hw report (v1.7):** keys work, but a constant background "like the sample" on the KEYS page: forever, same
  level, filter (knob A) makes no difference, gone on EXIT.
- Ruled out in the models: stuck voices (stress test: 600 random pad events with chords, loop on/off, no idle voice
  ever has a level), SVF ringing (decays to ~-110 dB even at full resonance), the 0x34 0xA5 mc-from-B form (Roland's
  fx02/fx10/fx15 use it the same way, with B computed 4 words before).
- **Found:** the v1.5+ mixer added inL AND inR into one sum and stored it to both outputs (i[13] = i[19]): each
  side got the other side's input at unity, pads/tracks became mono +6 dB. If the master feeds back into the FX
  input at -6 dB, that is a loop of gain exactly 1: everything played circulates forever at the same level.
- **Fix:** the mixer moved to the free block before the voices (0x60-0x85): VS = sum of last sample's OUT (read at
  out + 1, one sample latency), SVF on VS, F = lp * wet + VS * dry (plain semantics again: off 0/64, on 64/0),
  i[13] = F + inL * thru, i[19] = F + inR * thru (B side via MIXF 0x98). Program end now 0x260: 0x92 words free.
- **S-EDIT THRU on/off** (KTHRU, row next to RELEASE; cursor order RELEASE THRU / REVERSE LOOP): PLAY passes the
  pads/tracks through or not. Diagnostic: if the background stays with THRU off, it is not the pass-through.
- **Zombie voices (loop mode):** a key released while its voice was still at level 0 (attack start, fade-in start)
  left the voice in state 3 at level 0 forever; with LOOP on it kept handing over at level 0 and stole voices from
  held notes. The release ramp now also idles voices already at 0, and RELEASE 0 ms (period 0) drops released
  voices at once: before, the ramp skipped period 0 entirely, so with REL 0 every released voice stayed in state 3.
- Tests: the sim doesn't run the boot RAM init; test_v10 sets KTHRU = 1 like the unit (KREL stays 0 in the sim).
- Not done: idle-first voice allocation (round robin still steals the oldest voice, also for loop continuations).

### Hardware results 2026-10-14 (v1.1 / v1.2) and v1.3
- **KEYS works on the unit:** pitched across the pads, fast chords "sound great". Our own DSP1 program, on hw.
- **mc3 does not exist as a general register on the FX core (DSP1).** Odd voices used mc3 for their level
  (mc2/mc3 alternated): on hw their volume was wrong and ignored velocity, so velocity felt "opposite", staggered
  notes came and went, only struck-together chords sounded right. Roland's 20 FX programs only ever write mc0-mc2
  (mc0 88x, mc1 36x, mc2 33x); DSP0's voice engine does use mc3. v1.3 (1130): every voice on mc2. Rule: on DSP1
  use mc0-mc2 (+ mc6 = the ERAM variable-offset fraction) only. The emulator models mc3 as generic, so it can't
  catch this.
- v1.2 fixes (emulator): recapture left used voices silent/DC (g = 0 and g = 64 on the same DSP sample; start now
  waits >= 2 ms ticks); notes no longer redraw (a draw costs ms; dirty flag, redraw after the voices, max every 30 ms);
  pick screen BANK/PAD, pad hit = capture via stock bank switch 0x137B5A; SHIFT+EXIT = re-pick.

### v1.1 (build 1110, 2026-10-13, emulator-tested, NOT on hw): MIDI keyboard, velocity, release
- **Stock MIDI path found:** SCI0 is MIDI (0x1356D2 echoes RDR 0xFFFF7D to TDR = THRU). Byte parser 0x134B58:
  status -> handler pointer @0x427504 from the table at **0x164B88** (note-off 0x134D0C, note-on 0x134D46, poly AT
  ignore 0x13EFF0, CC 0x134F7A, PC 0x134FB4, ch AT / bend ignore) + data-byte counts at 0x164BA4 (2 2 0 2 1 0 0);
  data bytes land at 0x42743B (note) / 0x42743C (velocity), count @0x427439, running status @0x42743A; handler called
  with r0l = channel. Stock note -> pad: 0x134C72 (note - base note @0x43B3F8, 16 pads, pad channel @0x43B3E3 - 1),
  0x134C9C = pad note-on with the MIDI velocity, 0x134CCE = note-off, pad mask @0x427512.
- **Hook:** the two table entries now point to `m_off_tr` / `m_on_tr`: while the KEYS page is in PLAY they queue
  (key, velocity) into a 16-entry ring (RAM +0x290, MWR/MRD) and return; otherwise `jmp` to the stock handler.
  The ring is drained in `ki_voices` (main loop), so the DSP host port is never touched from the parser's context.
- **Keys:** key id 0..60 = root - 24 .. root + 36 semitones (`ratio_tab` 61 x 3 coefs); pad p = key p + 17, MIDI
  note n = key n - 36 (C4 = pad 8 = the sample's own pitch), notes outside C2..C7 are ignored.
- **Velocity:** `vel_tab` (128 bytes) -> level target 1..48 (linear), stored per voice in VLVL (+0x258) and written
  to the voice's `t` coefficient when the voice starts; pads play at 48.
- **Release:** setting KREL 0-9 = 0 / 50 / 100 / 200 / 300 / 500 / 750 / 1000 / 1500 / 2000 ms (default 200): the
  host drops a released voice's level one step every `rel_step[KREL]` ms (48 steps), the DSP's 1.5 ms one-pole
  smooths each step; 0 = cut as in v1.0. Dial / LEFT / RIGHT set it while playing ("PLAY REL 200MS"); UP / DOWN
  (and LEFT / RIGHT while idle) pick the source pad.
- Tests (`test_v10.py`): note 72 -> 2004.5 Hz, velocity 40 -> peak 0.029 (= 0.094 x 15/48), 500 ms release ->
  0.091 0.078 0.059 0.041 0.025 0.008 per 100 ms, out-of-range notes ignored, pads unchanged.
- Unknowns on hw: the MIDI parser's context (interrupt or main loop: the ring makes both safe); the pad MIDI channel
  setting is ignored while KEYS plays (any channel); the stock sequencer still gets CC/PC.
- Tests: `keysdsp.py` (model: 1 kHz recorded, ratios 1 / 1.498 / 0.5 / 1.5 -> 1002 / 1498 / 504 / 1500 Hz, detector
  fires 1 sample after onset), `test_v10.py` (firmware + model: load 46 writes, routing 7/0/12, onset, 639 ms take,
  root 1000.4 Hz, +7 1499.7 Hz, -7 664.5 Hz, release, chord, exit restores routing 1).
- Hardware unknowns: the ESP model itself (from a published bit-exact emulator of another product), the readback
  byte layout (we test the low nibble of all 4 bytes), whether the master insert really carries the pads, the
  JMP 0x2F2 cycle budget. If KEYS stays silent: check FX LOCATION / FX on, then the readback.
- Sources: gearmulator `source/ronaldo/custom_chips/esp/esp.hpp` (dsp56300/gearmulator), the A to Synth blog
  "A deepdive into the JP8000 and TC170C140 ESP" (2026-02), 39C3 talk "From Silicon to Darude Sand-storm".

## v0.9b (2026-10-13): looper fixes after the first hw test, debug trace
- **v0.9 on hw:** layer 1 fine; at the end of layer 2 it fell into Roland's SAMPLING setup (0x20),
  loop 1 stopped, "Finished." popped up, everything felt slow.
- **Cause (reproduced in the emulator once the lock was modelled):** 0x13FC0E (go to screen) is ignored
  while 0x42790E bit 1 (sampling lock) is set. Lock: 0x13F2D0 sets bit 1, 0x13F2C2 sets bits 1-2,
  0x13F2DA clears them; 0x22 event 0 locks, its leave and the r5=1 epilogue unlock. Stock forces a jump
  with 0x13FC8A (unlock, switch, relock). Our looper cancel (double tap / hold / EXIT on 0x22) used the
  plain call: the jump was dropped after our state was reset, so stock carried on.
- **Commit 0x13F9C2:** loops while current != pending (event 1 old, event 0 new), then CLS, event 5
  (0x13FBB6), event 2 (0x13F18E). A jump asked for in event 0 is followed in the same commit.
- Fixes in tools/build_v09b.py (unlock before every looper jump; layer processed on the next 0x23 idle;
  LOOPTAKE checked first; LOOP page 4 fps). ENTER on the LOOP page shows a trace (see its docstring).

## v0.9 (2026-10-13, built + emulator-tested, not on hw yet): LOOPER v1 (pad layers)
- **User chose:** layer looper; control = PAD SAMPLING (their footswitch is wired to it) + a MIDI backend
  (MIDI still to do); keyboard mode later, poly.
- **Behaviour and engine:** see the docstring of tools/build_v09.py. Emulator session test:
  `python -I tools/test_v09.py build_v09/sp808_v09.bin art/v09_emu.png` (fakes the screen engine, the pad
  table and the stock 0x22/0x23 handlers; checks trim, start phases, double tap, hold, clear).
- **Pad entry (32 bytes):** +0 start, +4 end, +8 loop point (longs, PACKED DISK POSITIONS in RAM: 32 KB block << 16 |
  byte offset, not units, see v2.15; position -> units 0x14D584, units -> position 0x14D498), +12 wave (table 0x4227B6, 8 bytes per
  wave: +0 flags (0x80 mono), +2 first block), +14 flags, +15 level, +16/+20 recorded start/end
  (0x13CC64 copies them at the end of a take). Only +0..+15 go to the voice (0x14EA28 -> 0x43B670 + 16 * ch).
- **Flags +14:** bits 0-1 loop OFF / ON(S-E) / ON(L-E), bits 2-3 pad play GATE 0 / TRIG 4 / DRUM 8 (DRUM
  disables the loop), bit 7 mono. Built at arm time (0x13C30E) from 0x4277CB / 0x4277CC via table 0x166012.
- **Pad play:** note-on 0x13735E -> 0x13749E -> voice 0x14EC5E (channel from 0x1000A6(flags)); note-off
  0x13743A -> 0x137448(pad, r1l): r1l 0xFF = by mode (TRIG/DRUM ignore it), 0 = stop. All off 0x1371F4
  (also kills TRIG voices via 0x1375A8). Pad state 16 x 14 bytes at 0x4275AE (+0 flags copy, +1 bit 1 voice).
- **Vtables** (+0 event, +4 note-on, +8 note-off): normal 0x1653E8, sampling 0x1662D6 (= normal + "pad press
  starts an armed take" when 0x4277D0 bit 3), take preview 0x166342, select pad 0x165FFE. 0x13704A switches
  and stops all pads when the vtable changes.
- **Take:** 0x13CAEC arms/starts (0x14F0C6 record channel @0x4032D4), 0x13CB54 stops and finalizes the take
  entry 0x4277D8 (wave @0x4277E4); waiting/empty take: 0x122C1A frees the wave, 0x122642 empties the entry.
  0x137B5A(bank) at the stop reloads pads only if the bank changed.
- **Timing:** 8-bit timer 1 at phi/64, TCORA 0xEE -> one count per 0.7648 ms (0x40185E), NOT 1 ms, see v2.15. Loop clock in
  16-sample units: ms * 441 / 160 at 44.1 kHz with VARI off.

## v0.8 (2026-10-13, WORKS on hw: "real awesome"): own record / take-done screens, 7-seg ticker
- **User asked:** record/result screens in our graphics (big timer, live meter, waveform); the 7-segment
  "time keeping" part of the LCD to read "Rosetta OS", the version and megs left.
- **Record screen 0x22 (stock handler 0x13C938):**
  - Events: 0 enter (arms the take), 1 leave (0x13CB54 stops it), 5 redraw, 6 idle, 9 key, 0x19 = finish.
    Return value unused; when r5 = 1 the epilogue 0x13CACA stops the take, CLS, unlocks, goes to 0x23.
  - Event 6 logic: 0x14D91E(0) == 0 (disk full) -> finish. "Waiting Signal..." text 0x166288 ->
    "Now Sampling..." 0x166298 (pointer 0x427910) when 0x4277D0 bit 2 is set and 0xFFF0DC bit 0 is clear.
  - **Level meter:** 0x13D0DE (every main-loop pass from 0x13F048) reads 14 meter channels round-robin via
    API 0x400354/0x400358 into records of 6 bytes at 0x4277FC + 6*ch: word +0 = DSP peak (high byte = level
    0-127), +2 bit 0 = dirty, +3 = peak, word +4 = peak hold (100). Input L = ch 10 (0x427838), R = ch 11
    (0x42783E). Stock draw 0x131EF0: 21-row vertical bar, level -> top row via table 0x1643A4 (128 entries,
    log). 0x13C236 places the trigger-level icon with the same table (@0xFFF0D4 = trigger level).
  - **Remaining:** free 32 KB blocks = @0x411B6E - @0x42741A - 3 (0x14D90E). 0x14D948 turns it into time:
    frames per block = 0x8000 / (24 stereo, 12 mono: 0x426E29 bit 1) * 16, / 44100 (or 32000, 0x14DB06),
    * 1000 / @0x43B326. 100 MB Zip ~ 3000 blocks ~ 24:46 stereo.
  - **Ticks:** boot ROM 8-bit timer 1 IRQ 0x93F0 (TCR1 0x0A, TCORA1 0xEE) increments the long 0x40185E
    (~1 ms) and runs 8 timer slots (12 bytes each at 0x4017FE, API 0x4002E4(r0l slot, e0 period, er1 func)).
    The OS's slot 7 (period 10) increments 0x4278B4 (10 ms) and 0x4278B6 (every 128 ticks).
- **Take-done screen 0x23 (0x13CE1C):** 0 enter (empty take -> 0x20 "Cenceled."; auto trim -> 0x24),
  2 shown ("Now Working...", writes the take into the pad, sets 0x4277D0 bit 6, CLS, redraw),
  5 "Finished." / "Disk Full." + meter, 6 meter, 9 ENTER -> 0x1F / EXIT -> 0x20 "Try Again.".
- **7-segment line** (LCD RAM rows 0-1): 25 digit positions; type and word offset per digit in the boot ROM
  tables 0xA226 / 0xA23F. Type 0 bits: row 0 a 0x2000 g 0x1000 c 0x0800 b 0x0400, row 1 f 0x2000 e 0x1000
  d 0x0800 dp 0x0400; types 1 and 2 are the same bits shifted (0xA2A0). APIs (the BOOTRAM dump is 8 bytes
  off: API X is the dump's entry X + 8): 0x4003D8 clear the line, 0x4003DC set digit (r0l), 0x4003E0 write
  pattern er0 (mask 0x3C003800), 0x4003E4 pattern er0 under mask er1, 0x4003E8 char code r0l (font 0xB3F2:
  0 blank, 1 '-', 2-11 digits, 0x0C-0x11 A-F), 0x4003EC number, 0x4003F4 two digits (r0l digit, r0h value).
  OS: 0x132480 prints ASCII (letters from table 0x163F26). Digits 0-11 = the time counter: 0x1441FE writes
  "HH-MM-SS-FF" (two-digit fields at 0, 3, 6, 9; '-' at 2, 5, 8), measure mode "MMM-BB-TT". 12-15 tempo
  (0x144244), 17-18 sample rate "44"/"32" (0x14DAE0).
- **v0.8 build (tools/build_v08.py, version 1080):** see its docstring. Our screens draw only in MPC take
  flows (SHIFT+PAD SAMPLING keeps the stock screens). ~39k instructions per 100 ms record frame.
  Emulator test: `python -I tools/test_v08.py build_v08/sp808_v08.bin art/v08_emu.png`.
  LOOP page = "coming soon"; the LCD test page and the boot ROM dump are gone.

## v0.7-v0.7f (2026-10-13): own graphics engine, pixel-exact LCD (v0.7f WORKS on hw)
- **Engine:** tools/gfxlib.py, with fonts and icons in tools/ui_gfx.py. Mockups in art/ (not in the repo) were approved.
- **Test tools:** tools/h8emu.py (small H8S emulator) and tools/test_ui.py run our draw code on the PC.
- **On hw, v0.7-v0.7e drew broken pixels:**
  - 32 px blits sheared.
  - 22/24 px blits lost every 8th pixel and left stray dots at the seams.
  - Flag 0x80 is a compressed format.
  - Stack: in on-chip RAM (SP ≈ 0xFFF914), not near our RAM.
- **v0.7e dumped the boot ROM** with Roland's own file save:
  - memcpy API 0x400224 into 0x440000, then save-file 0x10B61A(r0h 0x13, e0 0xFFFF, r0l 0, er1 = 8.3 name, stack: buffer, size).
  - Output: dump/BOOTROM.BIN (0x000000-0x0FFFFF) and dump/BOOTRAM.BIN (0x400000-0x402FFF). These are Roland data and are never committed.
  - The SP-808 wrote the directory entry and the data but not the FAT; extract them contiguously.
- **Boot ROM, LCD side:**
  - The API jump table at 0x400200 is `jmp` entries into the ROM; the blit is at 0xB074.
  - **The blit reads its source as 7 px per byte** (bits 7-1; `and.w #0x1FE` into an expand table at 0xAE34). Rows are ceil(w/7) bytes.
  - Blit flags: rows-byte bit 7 = compressed source (unpacked to 0x401BAA via 0xB2AA); y bit 6 = invert (@0x401EF8); y bit 7 = op 0xB1E6 instead of 0xB1CE.
- **LCD RAM:**
  - 0x40187A, 34 rows × 24 bytes, **6 px per byte in bits 5-0** (bit 5 = left; x tables 0xACF4 = x/6, 0xAD7C = 5 - x%6).
  - Rows 0-1 are the 7-segment / icon line. The dot rows start at @0x401EC4 = 0x4018AA, stride @0x401EBC = 24.
  - LCD init 0x9DA8; full copy 0xA046; port 0xA00000 = command/status (bit 7 busy), 0xA00001 = data.
  - The interrupt at 0x9C58 streams the whole image continuously (state machine via @0x401EAE, row counter @0x401EB6 0x80-0xA1, restart @0x401EB8).
  - So **writing the LCD RAM shows up on its own.**
- **v0.7f:**
  - gfx_flush packs the 128 px canvas (LCD x 4-131) into the LCD RAM: 22 bytes per row via nibble shift plus 3-bytes-to-4 six-bit groups; bytes 22-23 are cleared.
  - Roland-chan frames are stored pre-packed and copied in, so she no longer loses columns.
  - Boot sound: the first screen-5 idle event plays pad 16 (note-on 0x13735E, r0 = 15, r1l = 127).

## v0.6j (2026-10-13, on hw): EXIT cancels a take
- **User:** EXIT while sampling should stop, not save, and go back to the menu.
- **Stock 0x22 (record):** event 9 only handles PAD SAMPLING, and only while word bit 3 of 0x42790C is clear (it's set at enter). Event 0x19 also stops. Leave (event 1, 0x13CAB6) calls stop 0x13CB54, unlock 0x13F2DA and 0x14D1C6, then flags &= 0xFF86.
- **Our EXIT on 0x22:** MSTATE idle, then go to screen 5. The leave stops the recording, 0x23 never runs, and the take is never written to a pad.
- **Stock 0x23 EXIT:** 0x14D136 + 0x14D078 (stop the take preview, object 0x43B5A6), unlock, then go to 0x20 with the toast "Try Again." via 0x14D30E(0x16632A). The empty-take toast is "Cenceled." (0x166312, Roland's typo). Toast = message pointer 0x43B5E0, frames 0x43B5E4.
- **Our EXIT on 0x23 (was RETRY):** stop the preview, put the take pad back to its saved entry, KEEP to screen 5, "take canceled".
- The take pad's entry is now saved in start_rec for every mode.

## v0.6i (2026-10-13, WORKS on hw): encoder in our menu, CLASSIC records into the selected pad
- **v0.6h on hw:** "it seems to sample now". But ENTER in CLASSIC recorded into a pad the user couldn't see ("show what pad you selected, or say pick one"). The debug line hasn't been reported yet.
- **Encoder:**
  - Main loop 0x13F0F2: keys 0x13F2F0 → dial 0x13139A (delta → 0x427058) → param edit 0x129260 (via the current param object @0x426D3C, nothing for screen 5) → commit 0x13F9C2.
  - The commit sends event 6 (idle) to the screen on every pass without a screen change.
  - Screen 5 maps event 6 + delta to RIGHT/LEFT (HOME page: DOWN/UP).
- **MPC page rows:** Pad / Rec / Start / help.
  - Hitting a pad on the MPC page selects it (SELPAD, RAM +0x13), and stock still plays it.
  - Power-on: no pad selected. ENTER then says "hit a pad first!".
- **CLASSIC:** records straight into the selected pad S, after saving S's entry. A pad hit P on the result screen does P ← take, S ← saved entry, then SELPAD = P.
- **Pad used test:** 0x14D8AA(pad) = entry word 0 != 0xFFFF (current bank, 0x4225B4).

## v0.6h (2026-10-13, ran on hw): MPC page rework, CLASSIC = replace, pad-pick debug
- **v0.6g on hw:** the CLASSIC take stayed on the take pad T (pad 1) after hitting pad 13. "BANK FULL" after one take is real: the bank was full of old test takes.
- **Swap code checked:** the bytes match the design, and PAD_GET/SET for the current bank (@0x40323C) are plain 32-byte copies to/from 0x4225B4 + 32·pad. So either the pad hit never reached g1, or something rewrote T afterwards.
- **Key dispatcher 0x13F2F0:** it skips a group handler when the group's bit is set in the mask 0x427906 (setter 0x13F2E8), and the key then goes to the screen as event 9. 0x13AC1C sets 0x0002 (pads masked). The sampling screens don't touch the mask.
- **Screen events:** 0 = enter, 1 = leave, 2 = shown (sent once at the end of the commit, 0x13FB32 → 0x13F18E), 9 = key, 6 = idle. 0x23 event 2 writes the take into T = 0x4277C8 (bank 0x4277C7).
- **Take-preview vtable 0x166342:** a pad press plays pad 0x4277C8 (0x13735E), whichever pad you hit.
- **CLASSIC now:** T = first free pad, or pad 16 when the bank is full. T's entry is saved (RAM +0x20) before the take. On a pad hit P: P ← take, T ← saved entry. P == T means it stays.
- **Pad hits are caught in both g1 and w23 event 9.** Debug line on the MPC page: `<G|W|E> T<t0>/<t> P<p> <K|k|S|F|N|C|->`.
- **MPC page:** UP/DOWN picks the line, </> changes it, ENTER = take. SAMPLE on the MPC page = take, anywhere else = open the MPC page.
- **Guards:** our mode keys and PAD SAMPLING do nothing during our take. Before this, PAD SAMPLING on 0x22 (flags 0x0800, bit 7 clear) started a second take. PAD SAMPLING on screens 0x1F-0x24 goes to stock.

## v0.6g (2026-10-13, on the SD): CLASSIC MPC at power-on
- **v0.6f on hw:** lands on the MPC page after every take, no "RAM!", so the RAM move works.
- But the clean boot init made NEXT FREE (mode 0) the default. The old builds only started in CLASSIC because pool record #445's prev link (0x01BC) left 0x01 in SMODE.
- **Change:** the boot init and the ramcheck reset set SMODE = CLASSIC. Version 1063.
- **Stock RAM clear (OS entry 0x126616):** zeroes 0x403000..0x42BFFF, copies .data, sets 0x426CB2, calls 0x126686 and boot 0x11F0AC, then jmp 0x400200. SP is not set in the OS (the boot ROM does it).

## v0.6f (2026-10-13): our RAM moved out of the stock event pool (IMPORTANT)
- **v0.6e on hw:** still dropped to "mode select" after a take.
- **Real bug since v0.4:** our block lived at 0x42BFF0.
  - Pool 0x427A6E is 2000 × 40-byte records (init 0x143566: count 0x7D0 → 0x427A4A; per record: prev word +0, next word +2, type byte +4, 0x10 = free). It runs to 0x43B2EE.
  - The startup zero loop only goes to 0x42BFFF, which misled us.
  - Our bytes sat inside records #444/#445:
    - The OS overwrote our canary, so ramcheck reset everything to the HOME page and NEXT FREE.
    - We overwrote #445's links and type byte (corrupt free list).
- **C runtime section table at 0x12670E:**
  - .data: ROM 0x16A9E6 → RAM 0x403000, size 0x2D9.
  - .bss: 0x4032DA, size 0x38826, so it **ends at 0x43BB00**.
  - No stock code references 0x43BB00..0x43FFF7. The PRG loader starts at 0x43FFF8, and sample RAM is 0x440000+.
- **New block:** 0x43C000 (canary + 8 vars).
  - Not cleared at boot, so the boot-anim player initialises it (bootanim.patch(..., prologue)).
  - The stack location is still unknown (set by the boot ROM). If it sits just under 0x440000 it would need to be 16 KB deep to reach us; the canary is the tripwire.
- If a song acts strangely, suspect pool damage from v0.4-v0.6e and use the SD backups.

## v0.6e (2026-10-13, on the SD): second-take fix
- **v0.6d on hw:** the first CLASSIC take + pad swap worked. After that it looped through the menus and never reached the record screen.
- **Cause:** word bit 6 of 0x4277D0 ("take done", set by 0x23 event 2) stays set.
  - Screen 0x22 enter calls 0x1404F8(3) (transport mode 3 = sampling).
  - On a group change, sampling-group handler 0x141232 event 2 calls 0x13659A (enter sampling mode) only while bit 6 is clear.
  - Stock never needs the reset, because its 0x1F/0x20 screens call 0x13659A themselves.
- **Fix:** bclr #6,@0x4277D1 in start_rec and in KEEP.
- **Transport modes:** 0x1404F8(mode) moves to the mode's default state (per-idx record bytes at 0x1677B6 + 12·idx).
  - Mode 0 → state 2 (STOP); mode 3 → state 0x15.
  - On a screen change the engine clears 0x42790F, then runs hooks from 0x166C24 for every bit still clear:
    1. 0x1404DC: restore the transport mode. Screen flags bit 12 → base mode @0x42792C, else mode 4.
    2. 0x137042: normal pad vtable.
    3. 0x142EB8
    4. 0x1440FA
- **Transport state setter:** 0x140572(state); records at 0x1676BC + 10·state.
  - Leaving a group sends event 1 to that group's handler. Entering a group sends events 0 and 2.
  - A new state without flag bit 2 calls 0x136534 (leave sampling mode).

## v0.6d (built 2026-10-13): CLASSIC = real MPC flow
- `tools/build_v06d.py`, version 1060. v0.6c was never flashed.
- **CLASSIC:** PAD SAMPLING records at once into the first free pad T.
  - On the result screen, hit pad P: the entries of T and P are swapped, then KEEP. ENTER = keep on T, EXIT = retry.
- **Pad entry API** (32-byte entries; r0 = pad<<8 | bank):
  - get 0x122946(r0, er1 = dst)
  - set 0x1229C2(r0, er1 = src). Current bank: copy into 0x4225B4 + 32·pad, then 0x123070 updates 0x4221DE[bank]. Other banks go through disk buffer 0x421B80.
  - memcpy 0x1230A2(er0 = src, er1 = dst, n word on stack), done with eepmov.
- **Stock screen 0x23 writes the take at event 2:** 0x1229C2(@0x4277C8<<8 | @0x4277C7, &0x4277D8). Then 0x10B8DC(e0 = 0, r0l = 0) and 0x137BC4(1).
  - 0x137BC4 = refresh bank pads: 0x137B66, then 0x10BA9A(current bank), then 0x10AEDA.
- **0x122000 is the disk-stream cue, not the pad write.**
  - Table 0x422176 holds 20 slots of 4 bytes: 16 pads + 4 tracks.
  - Dirty masks: 0x422130 = pads, 0x422136 = tracks.
- 0x13C1E8 only stores the take's wave number in 0x4277C4.

## v0.6c (built 2026-10-13): take-flow fix + no second splash
- v0.6b confirmed on hw: Roland-chan boots. The user saw the stock Groove Sampler slide disappear.
- Bug (CLASSIC, INSTANT): hitting another pad before closing the take-result screen jams it.
- Fix (`tools/build_v06c.py`, version 1059):
  - While MSTATE == REC, pads never reach the stock handler.
    - On screen 0x22, only the stop pad acts.
    - On any other screen, a pad press = KEEP.
  - KEEP and cancel call 0x137042 (normal pad vtable). Stock 0x23 leaves the preview vtable 0x166342 active.
- Second splash 0x1487FE (called from boot 0x11F0F2):
  - Draws the compressed layout 0x1687E6 (via 0x13177C), then 8 frames of 4 tiles 24x24 from resource 7 (blit 0x400480) with 0x1480EA(87500) per frame.
  - Patched at 0x148812 to: jsr 0x11F15C; jsr 0x4003CC; jmp 0x148886 (epilogue).
- Layout bitmaps (0x16864F etc.) are compressed. Only the S-P/8/0/8 raw format is known.

## v0.6b: Roland-chan boot animation (built 2026-10-13, CONFIRMED on hw)
- `tools/build_v06b.py` = v0.6 unchanged + `tools/bootanim.py`, version 1058. SP808.PRG sha256 67A26692…
- The art is the user's Hex Wizard line drawing, converted by `tools/roland_chan.py`:
  - Option 5 conversion: lanczos + sharpen + dither.
  - Legs erased. Picture is 48 px tall: she slides up from below, scalp intact.
  - Then a blink, a closed-eye smile, "JSW OS" typed in, then "ROSETTA" (2x bold 5x7 font on a cleared box over her mouth).
  - Preview: `art/roland_chan_boot.gif`.
- Hook: 0x14874A `mov.l #0x1684BA,er1` → `jmp 0x170000`. The player ends with `jmp 0x1487F0` (stock epilogue).
- Blit API 0x400478 (from the stock usage):
  - r0h = y, r0l = x, er1 = rows, e0 = (width<<8)|rows; push.l 0 as a stack arg.
  - Rows padded to 4 bytes, MSB = left, 1 = dark. er2-er6 preserved.
  - Another caller (0x132452) uses e0 = 0x14A0: lo-byte bit 7 is probably a mode flag, so 32 rows = 0x20.
- Frames are drawn as 6 strips of 22 px at x = 2..134: the proven stock digit format, centred if the LCD is 136 wide (the stock logo spans x 3..133).
- Size and timing: 45 steps, 40 unique frames, 31 KB at 0x170000-0x177A3A.
  - Delay 0x1480EA(50000) per tick; the stock uses 62500 per frame, probably µs. 112 ticks ≈ 5.6 s.
- Risk: if the blit misbehaves at boot, recover with the boot-ROM MIDI updater (stock OS).

## v0.5b / v0.6 (built 2026-10-13, not yet on hw)
- **v0.5b:** screen-5 params = -1. The default param table 0x166B08 mapped CURSOR up/down to LCD contrast (0x403126) and the encoder to the top-bar counter.
- **v0.6** (`tools/build_v06.py`, 2.7 KB, version 1057): MPC flow modelled on VMPC2000XL SampleScreen / KeepOrRetryScreen.
  - Hooks: key groups 1 (pads), 2 (PAD SAMPLING), 8 (mode keys); screens 5, 0x22 (record), 0x23 (take done).
  - Key word 0x4278BA: +0x4000 = release, +0x0100 = SHIFT; pad index = code & 0x0F.
  - Stock record end:
    - 0x13CB54 stops the recorder, applies the pre-trigger, and calls 0x122000 / 0x1229C2, which assigns the wave to the pad.
    - Screen 0x23 = "done": ENTER → 0x1F, EXIT → discard (0x14D136 + 0x14D078) → 0x20.
  - Stop-by-pad: rewrite the key to 0x22 and return 0, so the record screen sees PAD SAMPLING (the stock stop).
  - Unknown: recording into a used pad skips stock "Overwrite?" (old wave may be orphaned; stock CLEANUP DISK).

## v0.4 CONFIRMED on hw (2026-10-13), v0.5 built
- v0.4: PAD SAMPLING one-press record into the first free pad worked on the unit.
- **LCD = 4 text rows (0-3), about 136x32 px.** v0.4's rows 5/6 were off screen.
- v0.5 (`tools/build_v05.py`, 1.7 KB, version 1055):
  - Key group 8 hook (table 0x166C04): SONG=Looper, SAMPLE=MPC, SYSTEM=Keys, SHIFT+SYSTEM=stock system menu (0x41).
  - Screen 5 page engine: HOME list / MPC / LOOPER / KEYS / SAMPLE MODES.
  - MPC sample modes: NEXT FREE (one-press) and CLASSIC (stock flow); TAP/HOLD come in v0.6 via SHIFT+pad.
- Our RAM: 0x42BFF0 canary 'JSW!' + vars at 0x42BFF4.. (end of the BSS zero range).
  - Canary 0 = init; wrong value = "RAM!" warning on HOME.
  - The tempo-map array at 0x427A6E (40-byte records) has unknown capacity. If "RAM!" ever shows, suspect it.
- Key routing: dispatcher 0x13F2F0 → key-group table 0x166BE4 (index = key>>4). A handler returns 0 → the key goes to the screen as event 9. Screens mask groups via 0x427906 (0x13F2D0 etc.).
- Boot animation is in the OS at 0x14871A:
  - It slides S-P / 8 / 0 / 8 bitmaps (0x168539, 0x1685C3, 0x168609) up for 17 frames via boot API 0x400478.
  - Bitmap format: [w][h], then rows padded to 4 bytes, MSB first.
  - 0x400470 draws the 0x1684BA image (probably the "Groove Sampler" graphic, compressed?).
  - Replaceable with Roland-chan.

## v0.3: CONFIRMED on hardware 2026-10-13
- The unit boots to "JSW LOOPER v0.3" with no meters. ENTER opens the stock sampling flow.
- Built with `tools/build_v03.py` → `build_v03/SP808.PRG`. It is v0.2 plus:
  - screen 5 page set to 0
  - redraw on event 5
- **v0.2 lesson:** a screen's *page* field (+12) is a widget layout the OS draws itself. The stock meter page drew the CH meters over our text.
  - page 0 means no widgets; screens 0-3 and 0x0E use it.
- Update flow notes:
  - The disk is usually ejected after loading SP808.PRG, so the unit asks for a Zip. Power-cycle with the SD in.
  - The update check runs from the disk/boot screens (0x147F12, via screen 1-4 handlers), not from screen 5. So replacing screen 5 keeps disk updates working.
  - To force the update: hold HOLD at power-on (0x14800C).

## v0.2: own home menu (built 2026-10-13; worked on hw, but meters drew over the text)
- `tools/build_v02.py` → `build_v02/SP808.PRG` (version 1052). Uses `tools/h8asm.py` (a mini assembler, round-trip checked with h8sdis).
- Screen 5 (the boot/home METER screen) handler → our code at 0x16B000 (216 bytes).
  - On enter: sets home=5, runs the stock meter-tap setup (0x120332, 0x11F2AE), clears the LCD, prints 3 lines.
  - ENTER → screen 0x1F (the stock PAD SAMPLING flow).
  - Key 0xF2 → AUX meter, as stock.
- The changed bytes are only: the version (3 places), the JSW string, 3 bytes of the screen 5 entry, and the new code.
- Screen handler protocol: `handler(r0.w = event)`. 0 = enter, 5/6 = refresh/tick, 9 = key (code in 0x4278BA).
- Home screen id lives at 0x403256 (initial 5); EXIT goes home via 0x13FD12.

## DSP0 mixer map (2026-10-15, emulator: tools/mixmap.py -> work/dsp/mixmap.txt)
`tools/mixmap.py` runs Roland's own mixer API 0x11F2AE(r0 = group, e0 = index, r1 = value) in the H8S emulator
(boot ROM math library + dump/BOOTRAM.BIN loaded, DSP shadows prefilled with the ROM programs) and diffs the DSP0
shadow (0x410362, 4 bytes per word: bytes 0-2 = ROM order, coef first) for values 0..127. Values land in RAM tables
0x422018 + 0x2A * group (channels), 0x4220EA (group 5), 0x4220F0 (group 6), 0x422108 (group 7).

**Channels** (groups 0-3 = Tr.A-D = the 4 stream channels, group 4 = MIC/LINE input), per channel:
| idx | what (DSP0 words for Tr.A) |
|---|---|
| 0 | input on (word 0/2 coef 0 vs 32) |
| 1 | input source: GRAM g[09]/g[0B] vs IRAM i[0F]/i[12] (rewrites the whole word) |
| 2 | stereo / mono (0 = L+R summed: cross terms 0x21/0x22) |
| 3 | stream block word 0x6E/0x8A on (0) / nop (1+) |
| 8 | stream block 0x58-0x60 / 0x74-0x7C coefficient set (interpolator? 0 = all zero) |
| 4-7, 9, 10 | no DSP write on their own (stored only; probably EQ, applied with other params) |
| 11 | **LEVEL**: word 0x171 (Tr.A), 0x183, 0x195, 0x1A7, 0x1B9 (input): exponential, 0 = off, 100 = the OS's nominal, 127 = about +6 dB, 64 = about -10 dB |
| 12 | **PAN**: L word / R word, 0 = L, 64 = both full, 127 = R |
| 13/14/15 | **send 1 (AUX)**: pre/post tap select (i[2E] vs i[2F]), level, pan (words 0x1D5/0x1D6 ...) |
| 16/17/18 | **send 2 (FX send)**: same, words 0x1E8/0x1E9 ... |
| 19 | output: 0 = MIX bus (0x1FB..), 1+ = REC bus (0x221..) |
| 20 | 1 = direct out on GRAM g[88]/g[8A]... (words 0x26C/0x26E) |

**Buses** (DSP0 0x1D5-0x237): send-1 sum -> i[13]/i[16] (= AUX OUT), send-2 sum -> i[19]/i[1B] (= FX SEND), MIX sum
(+ group 5, + i[1E] = the FX return) -> i[07]/i[0A] -> master level 0x20D (group 6 idx 0/1) -> i[08]/i[0B], REC bus
-> i[0D]/i[10] (level 0x233 = group 6 idx 2/3). Group 5 = a fifth stereo input,
g[61]/g[69] (words 0x14/0x16; level 0x1CD, pan, 2 = MIX / REC). Power-on level 0 (table 0x160AE6), and no call of Roland's sets it. Its six calls
with group 5 use index 11, which 0x11F4EE ignores (they only write 0x422100 = group 6 idx 8 in RAM). **Corrected in v2.46:** this was called FX RETURN here.
Roland's SEND/RETURN effect comes back through i[1D]/i[1F] (words 0x252/0x254) = i[1E]/i[20] one sample later = **group 6 idx 8/9**. ROUTING's FX RETURN
row set group 5 up to v2.46, so it did nothing for Roland's effects; v2.47: FX RETURN = (6,8), ESP RETURN = (5,0).
Group 6: 0/1 master, 2/3 REC bus, 4/5 send-1 master, 6/7 send-2 master, 8/9 i[1E] channel, 10 i[1E] to MIX / REC,
11 = a second tap selector (words 0x278/0x27A -> g[EA]/g[EC], same codes as below).
DSP0 0x27E-0x2ED: 14 peak meters (abs + decay) -> GRAM g[84]...g[C6].

**FX LOCATION codes** (string table 0x164D38, 18-byte entries: name, code, channel): mixer group 7 idx 0 = code.
| code | tap | name |
|---|---|---|
| 0 | - | OFF |
| 1 | i[19] | SEND/RETURN (send-2 bus) |
| 2/3, 4/5, 6/7, 8/9 | i[2C]/i[2D], i[3E]/i[3F], i[50]/i[51], i[62]/i[63] | Tr.A..D PRE-EQ / POST-EQ |
| 0x0A/0x0B | i[70]/i[71] | MIC/LINE PRE-EQ / POST |
| 0x0C | i[07] | INS MASTER (what KEYS uses) |
| 0x0D | i[0D] | INS RECORD |
| 0x0E | i[13] | INS AUX-OUT |
An insert = the tap goes out on GRAM, the return is stored back into the same IRAM cell (words 0x252/0x254).

**THREE insert slots, Roland uses one** (group 7 idx 0/1/2, each takes the codes above):
| slot | DSP0 -> DSP1 (DSP1 reads +1) | DSP1 -> DSP0 (DSP1 writes -1) | used by |
|---|---|---|---|
| 0 | g[70]/g[74] (DSP1 reads g[71]/g[75]) | g[73]/g[77] (DSP1 writes g[72]/g[76]) | every Roland FX + KEYS |
| 1 | g[D0]/g[D2] (read g[D1]/g[D3]) | g[65]/g[6D] (write g[64]/g[6C]) | **nothing** |
| 2 | g[D4]/g[D6] (read g[D5]/g[D7]) | g[67]/g[6F] (write g[66]/g[6E]) | **nothing** |

**Group 7 has levels too (2026-12-26): idx 3 / 4 / 5 = send level, idx 6 / 7 / 8 = return level of slot 0 / 1 / 2** (level
table 0x1607D0, 100 = unity). Roland's power-on table 0x160B04 is `1 0 0 | 100 0 0 | 100 0 0`, so slots 1 / 2 are muted both ways
until someone sets them. That was the "MFX slot 2 makes no difference" report. v2.01: `mfx_route` sets 100 / 100 with the insert
point, 0 when off. DSP0 runs its inserts in parallel (all taps are read before the first return is stored), so two slots at the
same point overwrite each other: v2.01 chains those inside our DSP1 program (`mfxdsp.chain`), leaving through the first slot's
return. Precaution, not proven necessary: returns of slots 1 / 2 moved from g[65..6F] (never written by Roland, possibly hardware
inputs) to g[D9..DF]. Test: `tools/test_chain.py` (Roland's DSP0 mixer + our DSP1 program side by side, 12 placements).
No Roland DSP1 program touches slots 1/2 (they only use g[71]/g[75] in, g[72]/g[76]/g[78] out). A DSP1 program of our
own can run **three effects at three different mix points at once** (e.g. input FX + loop FX + master FX), each slot
placed with MIXER_PARAM(7, slot, code). Avoid g[68] (DSP0 reads g[69] as an input at word 0x16).

**Pads -> channels (for loop faders, Looper v2):** the pad note-on 0x13735E goes through the object at @0x43B300
(methods 0x13761C / 0x1375A8 / 0x13749E); a playing voice id gets its stream channel from 0x43B635[id], the
channel's owner is 0x43B631[ch] (= id + 0x10), and the pad level lands per channel at 0x43B6C0[ch] (0x14EAA4).
Pad starts do not write the mixer's channel LEVEL (index 11), so a fader on Tr.A-D (stock faders or ROUTING) keeps
working while pads play; to give each loop its own fader the looper has to pin its layers to channels.
The binding happens in 0x14ED46(r6l = voice, r6h = channel; er1 = params): 0x43B62D[voice] = param +2, voice setup
0x14EA28, then 0x43B635[ch] = voice, 0x43B631[voice] = ch + 0x10. The channel comes from its caller in the pad path
(object method 0x13749E): the place to pin a layer to Tr.A-D for Looper v2 (per-loop faders / per-loop FX slots).
0x13749E itself only queues: it sets bit 2 of byte +1 in the pad's play record (0x4275AE + 14 * pad) and calls
0x150CEE; the stream engine binds a channel later. 0x14ED46's direct callers are 0x138CAC (sample preview: channel
from @0x42769D, voice 0) and 0x13AD3C. Next step for Looper v2: find where the queued pad request gets its channel
(the 0x4275AE records' consumer) and hook it so loop layers keep fixed channels.

## Hardware buses
| addr | what |
|---|---|
| 0xC00000-0xC00BFF | DSP0 program/param RAM, 0x300 × 32-bit (shadowed in RAM at 0x410362) |
| 0xC01000-0xC01BFF | DSP1, same layout (shadow at 0x410F62) |
| 0xC02000-5 | DSP control latches (shadow at 0x411B62); 0xC00003 bit7 = busy |
| 0xE00040-47 | IDE task file (0x47 = status) |

- The DSP loader is 0x1096D2(chip, start, count, src). Program words are 3 bytes (24-bit), and each chip holds at most 0x300 = 768 words.
- **DSP0 = voice/mix engine:** 0x2F5 = **757 of 768 words**, from 0x151FE2. Mode patches are loaded at 0x126D90.
- **DSP1 = effects:** a 58-word base from 0x1528C1, then the FX algorithm is swapped in at word 0x3C (0x108274, length table at 0x157860).
- **Voice count verdict:** DSP0 is 98.6% full. More voices would mean rewriting undocumented Roland DSP microcode with almost no spare instruction budget. Changing a constant in the OS can't do it.

## Strip analysis (2026-10-13)
The disk-flash mod is CONFIRMED on hardware: the user's unit booted with "JunksmithWizard!" in the SYS menu.

### OS (H8S): no need to strip anything for space
- Code and data end at 0x16ACC3. 0x16B000-0x1BFFD9 is **all zero: 0x54FDA = ~340 KB free flash** for new code.
- So stripping OS features only matters for CPU time or RAM. Neither is measured yet.

### DSP1 (effects): one algorithm loaded at a time
- A 58-word base, plus the selected algorithm at word 0x3C (708 slots available).
- There are 20 algorithms, 155-689 words each (length table at 0x157860).
- Stripping effects frees nothing for voices; they are swapped in and out, not resident.

### DSP0 (voice / mix engine): 757 of 768 slots, the real limit
Repeat structure, found by comparing opcode bytes:

| words | shape | guess |
|---|---|---|
| 0x000-0x017 | 6 × 4 | I/O moves (ADC/DAC/serial ports?) |
| 0x018-0x053 | 5 × 12 | ? (5 channels of something: input / rec?) |
| 0x057-0x16E | **10 × 28** | **per-channel stream engine** = 280 words (37%) |
| 0x171-0x1B8 | 4 × 18 | per-track (4 tracks): EQ / level / pan? |
| 0x1B9-0x27F | mixed | buses / sends / master |
| 0x280-0x2B7 | 7 × 8 | filters (master filter / isolator?) |
| 0x2B8-0x2D7 | 4 × 8 | ? |
| 0x2D8-0x2F4 | tail | outputs |

- 10 channel blocks = probably 8 playback (4 stereo tracks) + 2 record (stereo in).
- Each channel block: 3 reads (`7exx5a`), ~7 external writes (`00xx02/06`), and **8 filler words `001837`**. All 80 `001837` in the program are inside these blocks, so they are likely memory-latency waits.
  - 3 reads per channel suggests **interpolation for VARI/PITCH (varispeed)**.
- Strip candidates for more voices, best first:
  1. **VARI/pitch interpolation.** Fixed 1:1 playback would shrink each channel block a lot. Biggest possible win, if the guess is right.
  2. **Interleave two channels** so one channel's ops fill the other's `001837` waits: saves up to 80 words.
  3. Master filter / isolator, mic FX input path, track EQ: whichever sections they turn out to be.
- Unknowns that could still block more voices:
  - the external memory bandwidth (the streaming buffer)
  - whether the OS's disk streaming can feed more channels
  - the DSP ISA itself (undocumented)
- Next: bisect on hardware. Build test PRGs that each blank one DSP0 section (assuming `000000` = NOP) and listen for what dies. **Volume low**: a blanked section could output junk.

## SD card (ZuluIDE, I:)
- Holds one image, "ZIPD 100MB empty description goes here.img". It's FAT12 with 32 KB clusters, inside an MBR partition at sector 32. It contains SONG0000.
- Backup: `sd_backup_2026-10-13/` (sha256 06e8001e…).
- 2026-10-13: SP808.PRG (test mod) was added to it, at clusters 1698-1722. It was verified that only the FAT, one root entry and previously free clusters changed. The new sha256 is 8f0ac214….
- The zululog shows a supply voltage drop warning (2999 mV).

## Tools
- `tools/h8sdis.py` is a homemade H8S disassembler. Usage: `python -I tools/h8sdis.py sp808_v1050_raw.bin 100000 START END`.
- `tools/xref.py` → `tools/xref.pkl` (calls / immediates / per-address insns).

## Function map (so far)
| addr | what |
|---|---|
| 0x100000 | header / `jmp 0x126616` |
| 0x126616 | C startup → 0x126686, 0x11F0AC (init, boot combos) |
| 0x11F1BA | SAVE SYSPROG screen (arg 0 = IMAGE, 1 = FILE) |
| 0x127544 | load SP808.PRG from disk + validate |
| 0x127670 | save SP808.PRG |
| 0x1276E2 | raw IMAGE write to LBA 0x20000 |
| 0x127770 | validate image header/trailer |
| 0x14865C | version compare + Update System prompt |
| 0x1313A6 | is-key-held(logical code) |
| 0x131198 | logical key → matrix index |
| 0x400224 / 0x400228 | memcpy / memcmp (RAM-resident, copied from .data) |
| 0x4003AC | disk sector write (LBA, count, src) |
| 0x4005BC | flash program from RAM image (RAM-resident) |

## Old: checksum hunt (superseded by the above)
- `5A126616` at +0 is probably a checksum the boot loader checks.
- None of these matched over any range tried: 8/16/32-bit sums (plain, negated, inverted), or CRC32 over +4..end.
- The end-of-transfer byte 0x23 also didn't match simple sums.
- Next steps:
  - Find the routine in the OS that writes "TS25ESYS" (backup/save code probably shares the checksum function).
  - Try CRC16 variants and word-sum-with-carry.
  - Last resort: a trial flash with a 1-byte text change, since the boot updater should survive a bad image.

## Next
1. Load raw.bin at 0x100000 in Ghidra/IDA as H8S/2xxx (big-endian).
2. Find string xrefs → menu/UI code → map the button, LCD and MIDI handlers.
3. Solve the checksum, then a harmless test mod (e.g. a boot string) to flash over MIDI.

### v2.12 (1212, 2026-12-29): looper keys and loop levels (emulator only, not on a unit yet)
- **LOOP page keys** (hooks g3 = group 3 transport, g6 = group 6 STATUS): PLAY 0x31 = all loops from the top, also while
  playing; STOP 0x32 = stop all (on other Rosetta pages too, stock gets the key as well), in a take = cancel + stop;
  STATUS A-D 0x60-0x63 = mute loop 1-4; PAD SAMPLING when stopped = start all + record the next loop; EXIT = home, the
  loops keep playing. LEFT = undo, DOWN = clear when stopped (as before).
- **Loop level = Roland's per-voice multiplier** 0x43B6C4 + voice (0x80 = full), recomputed by 0x14F56E and pushed with
  0x135882(voice, strip @0x43B649 + voice, e0 = 0x1000). It scales the pad's own level and fader 5, and the effect send
  (0x135B10) reads the same byte 0x43B629. No pinning of voices to mixer groups is needed (the older plan).
  `lp_levels` runs at the end of every `lp_sched` and writes only on a change. A voice is left alone when its owner
  (0x43B631) is not our pad, or when its callback is not 0x14F432 (Roland's click-free stop is fading it).
- A voice start sets the multiplier back to 0x80 (0x14F3F4), so it is set again right after each PLAY (the pads loop by
  themselves, a loop is started only once). Clock, mutes and faders work only on screen 5 and the looper's take screen;
  on stock screens the loops play on with the last levels.
- A fader counts only after it moved more than 3 of 127 since the loop was made, so a new loop always starts at full level.
- RAM (loop lane): 0x43D025 mute bits, 0x43D026-29 fader at the start, 0x43D02A "fader moved" bits.
- Tests: `tools/test_loop_keys.py`. The level path also ran in Roland's own code from a memory snapshot, with a voice set
  up by hand: mute -> mixer level 0, unmute -> 99, fader 30 -> 23, fader 0 -> 0.
- **Loop clock fix:** `lp_clock` clamps a step to 20 s (16-bit divide) and threw the rest away, so after a longer stay on a
  stock screen the position was wrong and the next overdub would land off. Now it takes as many steps as it needs. In v2.11
  and older too.
- **To check on a unit:** a blip when PLAY restarts a muted loop, clicks on mute, and the direction of the faders.

### OS update without the card, over Wi-Fi or MIDI (2026-12-29, yuyoi's idea; the receiver is in v2.17, emulator only)
- **v2.17 refuses every update while a disk is mounted (BUSY), seen on the unit; fixed in v2.18.** It checked 0x40F447 for a running disk command, but that is the low byte of the volume's
  cluster count (0x40F446 = 0C7E on the unit). The right one is 0x401000. The tests had set that byte to 0; now they use a mounted disk's real values and a booted unit's RAM as it is.
  A unit with v2.17 takes one when it is started without a disk.
- **First update over Wi-Fi on the unit: v2.17 -> v2.18, 3 frames, 104 bytes, no card in the ZuluIDE.** From YES: state 3 at 0 s, 4 at 1 s, 5 at 5 s, restart at about 21 s, home menu at about 50 s.
  The question stood for 4 minutes, no problem. One frame was sent twice, no error. Not run on hardware: with a disk in (song save, does the disk stay), over a MIDI cable, a large update.
- **v2.19:** without a card the drive leaves 0x401000 = A0 (read on the unit: present 1, error word 1, volume 0), so v2.18 would refuse as BUSY there. The byte counts only while a disk is mounted now.
- `tools/wu_pack.py` = format, packer and a reference receiver in one file, `--test old.PRG new.PRG` checks it. Only what changed is sent: v2.15 -> v2.16 = 54 frames, 11.5 KB;
  v2.14 -> v2.17 = 93 frames, 20 KB; a whole OS without an old file 2131 frames, 460 KB. Frames are at most 231 bytes: the boot ROM's MIDI queue holds 256.
- The new image is built at 0x440000 (sample RAM) from the running flash + the blocks, then its CRC-32 is checked. Nothing goes to flash before that. YES is pressed on the unit.
- **The receiver, `tools/wu_os.py`:** own code at 0x19C000 (room 0x1000), RAM 0x43D800-0x43DDFF (CRC table, frame) and 0x43DFE0-0x43DFEB (status). Bytes are picked up at the OS's
  one read of the MIDI queue (0x1349AA -> `midi`); rk_getkey calls 0x19C000 when a frame is complete. Then the main loop stands still until the end: CRC-32 of the flash, Roland's
  question with both versions (0x168462, keys at 0xE00046), notes off, song saved (0x14845A, only with a disk), blocks, CRC-32 + signature + head = tail, Roland's steps from 0x1486AC.
- **The flash routine 0x4005BC is only reached by a plain jmp / jsr** (0x1486C2 from the card, 0x19C3A4 here), the build checks it. Neo's patch leads each of them over a step that takes
  its LCD interrupt out of the flash first; without that the unit crashes with the first 64 KB erased (found by Neo in the emulator).
- Refused as BUSY unless the unit is on our home menu, stopped, no loops, KEYS off, no disk command running. NO works while receiving too.
- It stops after YES (link lost, NO, a wrong block): the samples in RAM are gone, so the disk is mounted again and the song loaded, as saved at YES.
- `tools/test_wu.py` (6 parts at once, about a minute) runs it against the reference. Its part `unit` is a whole unit with the real boot ROM and a model of the flash (needs
  your own dumps, else skipped), also with the power cut while the flash is written: the boot ROM's check fails, so it is not started. NOT covered: a real disk, the timing on the unit.
- An older SP808.PRG on the card does no harm: the start-up check (0x14865C) asks only if the card's version (0x426CBC) is higher than the running one (0x426CB4), or with HOLD.
- Still a risk, as with a card update: a power cut WHILE the flash is written. The way back is the boot ROM's MIDI update.

### v2.16 (2026-12-29): the disk after an update, second try (emulator only)
- **Cause, likely but not proven:** the updater's eject (0x1486BE -> ROM 0x1228: allow removal, START STOP UNIT eject), then flash and restart. The ZuluIDE stays "ready" with
  that command's registers and answers no bus reset (see v2.14, "ran its full minute"). After a power-off its signature is there at once (00, 01 01 14 EB).
- The ZuluIDE's own log (firmware 2026.12.28) of the v2.14 -> v2.15 update: "Device ejecting media", then nothing at all until the power went off 9 minutes later, no reset either
  (not checked if it logs resets). The same firmware logged no "stuck at busy" in the next 50 minutes; the old one 70 and 27 times in two sessions. So those stalls were the ZuluIDE's.
- **No eject:** the call at 0x1486BE is gone. The RUNNING OS does the update, so this helps updates started from v2.16 on. A real Zip keeps its disk in.
- **Disk watch:** ready without a signature = at every 2nd look (4 s) ATAPI DEVICE RESET (60000C = A000, 60000E = 0800, words) and a bus reset in turns; busy = a bus reset
  at every 4th look, as before. This helps right after an update TO v2.16. 60000E is only written, never read.
- **On the unit (v2.15 -> v2.17, so still with the eject): the disk did NOT come back, the watch ran to its end.** 60001C 50 -> 41 about 2.6 s after the home menu (time of the first 08h),
  then no change for 8 minutes; 600004-0A stayed 03 01 FE FF. Off and on is still needed once after an update from v2.15 or older.
  By the ZuluIDE's source (tag v2026.12.28) 08h writes the signature and status 0, and so does a bus reset. 41 (ready + error, no DSC) comes from one place, its answer to command 00h.
  Not explained. Next to look at, only if the disk is also missing after an update without the eject: the error register 0x600002, and the ZuluIDE's debug log.
- Tests: `test_disk_watch.py` has the registers read on the unit, a drive that hears only one of the two resets, one that hears none, and a card that refuses the command.
- **v2.15 on the unit (44.1 kHz, VARI on):** tap / LLEN_MS / clock / heard, in s: 1.21 / 1.372 / 1.374 / 1.377, 2.51 / 2.625 / 2.625 / 2.627, 6.01 / 6.140 / 6.139 / 6.144,
  22.01 / 22.104 / 22.104 / 22.098. Two loops locked the same at 20 s and 55 s. Not tried: VARI off, 32 kHz, faders, 3 and 4 loops, arp and LFO speed by ear.

### "Change the Card?" on Roland's stock OS (2026-12-29, `tools/cf_menu.py`, emulator only)
- Asked for by a tester on 1.05 + an SD adapter (no eject button on a card adapter, so no safe swap without a power-off; asked for a key combination). It is a menu row: EX item 16, 1.05 item 15. Versions 1.004 / 1.053.
- Same way as a partition switch (4E05, PEND 5204): Roland's eject screen asks about the song and saves, the disk is closed. Then text, and Roland's YES/NO routine (EX 0x14FA4A,
  1.05 0x1485DE) until YES. Nothing touches the drive in between: without the wait Roland's Insert screen would open the old card again at once.
- After YES: 0x401001 = 0 (no drive known), PSEL = B100, mount: the boot ROM resets the bus and identifies the card from the start. No card = Roland's Insert screen, which goes on looking.
  It never makes files on the new card. A real Zip or a ZuluIDE (type 1) is refused, those have their own eject.
- **The SP can eject by software:** ROM 0x1228 (0x400398) sends allow removal + START STOP UNIT; the ZuluIDE's log showed "Device ejecting media" for it.
- Tests: `test_cf_menu.py` (menu, order of the steps), `test_cf_change.py` (two card models swapped while it waits, a blank one, an empty adapter; both OSes, 12 cases).
  Not known: which adapters stand a swap with the power on, and what an empty one does to the interrupt line.

### Partitions on Roland's stock OS (2026-12-29, `tools/cf_menu.py`; EX 1.001: items 12-15 work on a tester's unit, 2026-12-30; 1.05: emulator only)
- Asked for by a tester on EX 1.001 + CF. `cf_patch.stock()` adds four rows to the System Edit Menu; Rosetta builds are not touched (they have LAB > PARTITIONS).
  Versions are now 1.003 (EX) and 1.052 (1.05), so a unit on 1.002 / 1.051 offers the update by itself.
- **Menu list:** record 0x41 of the screen table (EX 0x178690, 1.05 0x166D74, 22 bytes each), list pointer at +12; rows of 6 bytes (word, text pointer), FFFF ends it.
  Word = number of the screen to open; with flag 4000 the choice goes to the menu's handler as event 14h (chosen word in EX 0x427C5C / 1.05 0x4278DE).
  Ours are 4E01-4E04. The number tiles (font at EX 0x175272 / 1.05 0x163CE6, chars 80h + 2 x row) go to 16 at least.
- **Switch:** as in v2.11: Roland's eject screen (screen 2), its last step (EX 0x14F93C, 1.05 0x1484D2) saves, sets PSEL and mounts instead of ejecting. The
  menu sets ARM, the eject screen turns it into PEND when it comes up (hook on its read of SongSave Confirm), so a cancelled switch can't catch a later real eject.
- **EX addresses (1.05 in brackets):** open screen 0x1470B4 (0x13FC0E), force screen 0x147134 (0x13FC8A), save 0x14F8CA (0x14845A), eject 0x14F87A (0x14841A),
  mount 0x105420 (0x10570C), wait for the drive 0x105E80 (0x106142), forget song list 0x13ADAC (0x13405E), disk state 0x40FA8B (0x40F937),
  FORMAT's second half 0x14F74C (0x1482EA), partition list 0x40F57A (0x40F426), message box 0x1543B4 (0x14D1F4), SongSave Confirm 0x43B7C7 (0x43B3F3).
- Tests: `test_cf_menu.py` (both OSes, Roland's menu, eject screen and popup code run for real).
- Open request: swap cards without power off (a card adapter has no eject button). Roland's eject would save, but the "insert disk" screen mounts the same card again at
  its first look, so it has to wait for a key; and whether a plain adapter survives a swap with the power on is not known.

### v2.15 (2026-12-29): the loop length is right, and a millisecond is a millisecond
Found on the real unit with Neo's screen board (v2.14, mono takes, VARI at 70 %): 9 of 9 takes got a wrong length (2.5 s became 34 s,
4 s and more became 60 s). Two separate faults, both ours, both in since v0.9:
- **A pad's start / end / loop point in RAM are packed disk positions**: high word = 32 KB block number, low word = byte offset in it. We
  subtracted them as if they were units. (On the disk, in the VS2 files, they ARE units.) Roland's converters, now used in both directions:
  - 0x14D584 (r0 = wave, long on the stack = position) -> er0 = units from the start of the wave, 0xFFFFFFFF if it is not in it. Walks the
    block chain at 0x411B7E (word per block, 0xFFFF = end). 2730 units per block mono (12 bytes each), 1365 stereo (24 bytes).
  - 0x14D498 (r0 = 0 for a start / 1 for an end, e0 = wave, er1 = units, long on the stack = pointer to the result). An end exactly on a
    block edge stays in the block before it.
  - Check: end - start of three takes was 29831 / 81855 / 93939 -> 2485 / 4089 / 5096 units = 1.29 / 2.12 / 2.64 s; the last one was
    heard repeating every 2.65 s.
  - The old 60 s limit then wrote an end position that does not exist for takes over about 2.5 blocks. That may be the silent 6 s take.
  - KEYS read the source pad's length the same wrong way: a source over one block recorded for too long (up to the full 1.48 s).
- **The counter at 0x40185E counts every 0.7648 ms, not every 1 ms** (20 MHz / 64 / 239 = 1307.5 per second). Measured: the loop position
  of a "60 s" loop took 45.88 s. So everything we timed ran 31 % fast: record time, looper clock, arp, LFO, envelopes, glide, KEYS
  crossfades. All reads now go through `now_msN` (count * 50122 >> 16 = real ms). Roland's own code reads the raw counter as before.
  The disk watch of v2.14 looked every 1.5 s for 46 s on the unit; it is 2 s and 60 s now.
- **Song rate and VARI:** the looper clock and all length <-> ms conversions use the real sample rate: 44.1 or 32 kHz (0x4225B2) times the
  word at 0x403312 (per mille, 1000 = VARI off; the one the clock routine 0x100630 uses). 0x43B326 holds the same number as a LONG.
- **Why the tests missed it:** the fake pads held units too, and the fake clock was 1 ms. The looper sims now build real block chains, run
  Roland's converters, and drive the counter at its real speed. New: `tools/test_loop_len.py`.
- **Known limit:** change VARI while loops run and the loops and the clock both follow it, but only from the next pass of the main loop on.
- **Not explained:** 1 of 9 closing taps did nothing. The looper changes state at once when a press reaches it and it did not, so that press
  was lost before our code (it was sent over Wi-Fi and MIDI).

### v2.14 (2026-12-29): a disk that comes up late is found without a power cycle
- **Seen on hardware (2 of 2 updates, Zip-type ZuluIDE):** after the OS's own restart at the end of an update there is no disk. Read
  with no pad touched: 0x40F446 = 0, 0x401000 = 0, 0x401001 (drive present) = 0, 0x40101E = 0, and 1 about 5 s later. That 1 with
  present = 0 comes from the boot ROM's detection (0xF30: 16 resets, one look each): it did not see the signature of a drive.
- For comparison, a cold start of the same v2.13 (times from the screen board's power-on): 4.5 s present 0, error 0; 10.0 s present 1;
  12.8 s volume 0x0C7E; 14.2 s bank loaded, pads lit. The error word stays 0 all the way.
- **What the update does:** 0x1486BE sends an eject to the drive, 0x1486C2 flashes, then the ROM jumps to its reset entry (0x8DF6). The
  adapter keeps its power and its state. Its log also shows "STATUS stuck at busy for 16 seconds, resetting to zero" at other times.
- **Corrected after the first run of v2.14 on the unit:** the detection does NOT take 5 s. One try = 3400 delay units (0x946C) with one look
  80 ms or so after the reset; 16 tries come to roughly 15-25 s (calculated, not measured). The error word turns 1 at the first look
  that finds BSY clear and no signature (0x1FA4), the tries go on after that. This fits Neo's log: error 1 at most 5.5 s after the first
  reading, menu code (screen FF) about 20 s later; on a cold start that part takes about 1.4 s. So the start screens are not idle, the
  ROM is resetting the drive all that time, and "the adapter is just busy for a few seconds" does not explain it.
- Not explained: by its source (read 2026-12-29, tag v2024.08.20) the ZuluIDE writes the signature after every SRST, eject or not.
  Needed: the registers themselves (0x60001C, 0x600004-0A) while the disk is missing.
- **v2.14 on the unit, run 1: not proven.** Home menu for about 8-10 s, then power off by hand. The watch does its first drive reset at its
  3rd look (6 s) and reads the result at the 4th (8 s).
- **v2.15 on the unit, watch ran its full minute: still no disk.** Registers from the restart to 80 s after the home menu, never changed: 60001C = 50, 600004 = 03,
  06 = 01, 08 = FE, 0A = FF. Ready, not busy, and what the last ATAPI command left (reason 3, byte count FFFE), probably the eject at 0x1486BE. So no reset
  (the ROM's 16, then ours) was ever answered with a signature. See v2.16.
- **Why it stayed lost is ours:** Roland's "Please Insert Zip Disk" screen (0x14821A, event 6) runs the whole check again and again until a
  disk is there. Rosetta skips that screen since v1.99b, so nobody looked again.
- **Fix, `disk_watch`** (from `keys_idle`): on the home menu, every 2 s for one minute, it reads the drive's registers (0x60001C, 0x600004-0A).
  Signature 01 01 14 EB, or 01 01 00 00 with status 5x -> Roland's check 0x10570C, then 0x14807E (load screen), as his screen does.
  No signature: a drive reset at every 4th look. No waiting, so the menu stays quick, also with no drive at all.
- It ends for good when the user leaves the home menu, so a late disk never loads a song over pads sampled without one.
- A real Zip drive without a disk has present = 1: not watched. Putting a disk in later still needs a power cycle there (as before).
- **Tested in the emulator only:** `tools/test_disk_watch.py` (9 cases), and the real OS + boot ROM with a card that comes up late, up to the
  loaded bank; v2.13 stays without a disk in the same test. The card model is ATA, the Zip signature is only faked.
- **To check on the unit:** after an update TO v2.14, wait on the home menu for a minute without touching anything.

### v2.13 (2026-12-29): KEYS no longer hangs on a bank that can't be loaded
- **Seen on hardware** (v2.12 + Neo's patch): dead for minutes after a pad hit on the DDS-DSP pages, LCD interrupt still running.
  About 100 sampled PCs: 0x137CC2-137DD6, 0x120C30-120F76, 0x1221A6-12220E, 0x122B2A-66, 0x104640-1046BA; stack 0x179D44 (our
  `keys_sample`) <- 0x137B62 <- 0x137B70.
- **Cause:** a pad pick whose bank is not the loaded one called Roland's "switch bank and wait" (0x137B5A). It has no time limit, and
  a read that fails is simply asked again. With no bank loaded (0x40323C = 0xFF) KEYS picks bank 0, so EVERY pad hit went there.
- **Which failure it was on the unit:** the read call 0x104640 was seen, but never the disk routine under it (0x106198). So it gave up
  before touching the drive: no volume mounted (0x40F446 = 0) or no valid start cluster for the bank file. The emulator with no
  volume loops through the same addresses; a drive that hangs in the middle of a read does not (0x401000 stays 0x20 there and
  the service returns at once). It was the OS's own restart right after an update
  (seen once); after a normal power-on the disk, the bank and the pads were there. Why that restart misses the disk is open:
  read 0x40F446, 0x401000, 0x401001, 0x40101E right after the next one, before a power cycle.
- **Fix:** `bank_load` = the same Roland steps (0x137AFA, then 0x120C30 + 0x137D9E until done) with: no volume = NO DISK at once;
  4 s = BANK NOT LOADED; EXIT leaves; LOADING BANK after 0.3 s. On the way out the request is taken back (0x427578 bit 7, 0x422138
  bit 1, state 0x4275A6 = idle) and the bank becomes "none", so a later pad hit loads it again. If Roland is still SAVING the
  old bank at that moment, that part is left alone.
- **Tested in the emulator:** `tools/test_bank_load.py`, and Roland's own code on a card image: good disk 12 ms with the same pad table
  as before, no disk, failing reads, a drive that hangs, EXIT. Full suite clean too; Neo's patch and update tests pass on it.
  On the unit (no disk, DDS-DSP > OSCILLATORS): two pad hits, the picture came within 0.05 s and the buttons worked. The 4 s
  limit and EXIT are not tried there yet. With the disk in: 0 stalls in 51 rounds (middle 52 ms, slowest 641 ms).
- 0x401000 = the disk command that is running (0x20 read, 0x30 write, 0xEC identify; 0 = none).
- **A second, different stall, with the disk in** (v2.13 + Neo's patch, 303 rounds on VOICES / OSC / ENVELOPE / S-EDIT): 2 stalls, 6.5 and
  3.5 s, both on VOICES, both ended by themselves (v2.11: 6 in 299, 1.9-14 s). 31 of 32 PCs = 0x2090-0x20A4, the boot ROM's wait for BSY
  (0x2076, up to 0xFFFF0 polls). The unit's ZuluIDE has firmware 2024.08.20 and logs "STATUS stuck at busy for 16 seconds". ZuluIDE's
  PR 164 (2025-01) describes such a state after a DATA read without DRQ and cuts the time to 10 ms. Test: newer Zulu firmware, same rounds.
- Read in the ROM, no DATA read without DRQ in the normal Zip path: READ(12) with 512 bytes per block (0x2A7A), the interrupt 0xB44 tests DRQ,
  the DTC moves 2 x 256 bytes. The second half starts without a new look at DRQ, and with 0xFFF0DF bit 0 the audio interrupt starts the
  armed DTC later. Those are the weak spots if a drive drops DRQ early.
- Other waits: 0x10985A (busy up to 0x40000 polls, plus the stream service), 0x1089C6, 0x108A5C, 0x108B64 (no limit). 0x1089C6 can write DSP1
  (r0 bit 12) and is NOT in our GATES list.
- Tools for the next one: Neo's patch sends the interrupted PC, `tools/pcwhere.py` names it (SYSCR = 0x31: EXR, spare byte, CCR, PC).
- **Reserved for Neo's patch:** flash 0x1BF400-0x1BF697 and DSP0's IRAM cells F2 and F5 while its insert is on (since 2027-01-02: no DSP0 word reads, writes or passes them on; the insert rewrites DSP0 words 0x1FB-0x204 and the even ones of 0x26C-0x276), flash 0x1BF800-0x1BFFD9 (0x1BFFDA on = Roland's end mark; used up to 0x1BFD3B on 2026-12-29: 1340 bytes, "COLOUR 6"), RAM 0x43DFF0-0x43DFFF.

## v2.20: another card with the power on (2026-12-29; v2.23 works on hardware with the same card)
- LAB > CARD > SWAP CARD. `sw_go` opens Roland's eject screen (song question), `cd_eject` ends in `sw_eject`: save, disk closed, song list forgotten, **no START STOP eject**
  (a ZuluIDE takes that as "next image" and opens the old card again at the next TEST UNIT READY). Then "no disk" -> our home menu, where `sw_watch` does the rest.
- **One command at a time, never waited for:** `sw_tx` sends the packet as the boot ROM does (0x2BE0), the ROM's interrupt leaves the status in 0x40107A, `sw_run` picks it up at a later
  main loop pass. A ZuluIDE without a card is deaf for a second at a time while it tries to open one; the menus keep running (longest pass 0.1 ms).
- **READ CAPACITY every 0.4 s** is the question. Error register / 16 = sense key: 2 = no medium, 6 = changed, 0 = in. TEST UNIT READY is not used: it makes a ZuluIDE load an image.
  First until it says 0 (an old "changed" is out of the way), then ALLOW MEDIUM REMOVAL, then 2 or 6 must be seen once before 0 counts. So a card changed within the 5 s
  between two looks of the ZuluIDE is not missed, and the old card is not opened again.
- ALLOW MEDIUM REMOVAL matters: with the lock on, the ZuluIDE (2026.12.28, `load_image` -> `set_load_deferred`) puts off the image of the new card, and a real Zip's button does nothing.
- **Plain CF / SD adapters:** nothing to ask. The registers are filled with 55h; 1 1 0 0 + status 50h for a second = a card that has just got power. Bridges that do not reset when the
  SD card changes: choose the row again (bus resets, as at power-on).
- Leaving the home menu ends it (nothing is loaded over a take); the row works without a disk too and then looks at once.
- Not covered: a card pulled WITHOUT the row. Roland's driver takes "medium changed" for "fine", so the next write would go to the new card with the old FAT.
- `tools/ide_model.py` ZuluZip = the ZuluIDE written after its source, or a real Zip (lock, spin-up). `tools/test_swap.py`: 12 cases on Roland's and the boot ROM's own code.
- 0x401015 / 0x401081 / 0x40107A-7D / 0x401082-8D = the boot ROM's packet state. Roland's own drive check (0x1060C6, every 250 ticks) runs only with a disk open.

## v2.21: the disk after an update, third try (2026-12-29, works on the unit)
- **On the unit, v2.20 -> v2.21 over Wi-Fi from exactly that fault: the disk came back by itself.** 63 blocks, 4 sent again. The log at 0x43C880: `1D 41 04 03 01 FE FF 41`, `1C 00 00 01 01 14 EB 41`:
  one 08h with the bit set and the signature was there. Drive found about 5 s after the home menu, bank and song loaded at about 10 s. So the theory below holds for 08h.
  Not seen on hardware yet: `drive_sig`, which needs an update started FROM v2.21. The bus resets with the bit were not needed, so not tried.
- **On the unit (v2.18 -> v2.20 over Wi-Fi, disk in, no eject): update right (91 blocks in 56 s, 10 frames sent again, YES to done 76 s, home menu some 30 s later), disk NOT back.** Same picture as with the
  eject: 60001C 50 -> 41 about 3 s after the home menu, 600004-0A = 03 01 FE FF, present 0, error word 1. So the eject (v2.16) was not the cause.
- **Cause (a theory until the run above):** while bit 3 of the high byte of the gate array's mode register 0x200010 is clear, writes to the ZuluIDE arrive as 0. The ROM clears it at every start
  (0x8E92: 41F1), sets it only after it has SEEN an ATAPI signature (0x1002) and clears it for ATA (0x1078). So its 16 bus resets (0xF30) always run with it clear. After a power-off the ZuluIDE
  shows 01 01 14 EB by itself and nobody notices; after an update the last command's registers are there and stay. Our retries (v2.14-v2.20) ran with it clear too: 08h taken for command 00h = the 41.
- **The restart is a plain jump** (0x99DA ... 0x9A0C -> 0x8DF6), no watchdog reset. The start code sets bus control, port directions, DMAC, DTC and timers again.
- **`drive_sig`**, right before both ways into the flash routine (0x1486BE, and the jmp in wu_os.py), still in ATAPI mode: 08h, wait for 01 01 14 EB, else a bus reset. The ROM then only has to look.
  Works for updates started FROM v2.21. Waits by counting (no clock there), a few seconds at most with a drive that does not answer. A plain card or no drive: skipped.
- **`disk_watch`** sets the bit for its own writes and puts it back: 08h with it, bus resets in turns without and with it (a card has it clear). First 08h about 2 s after the home menu.
- **To read over Wi-Fi: 0x43C880, 8 looks of 8 bytes** (2 s apart): looks left, 60001C, 600002, 600004, 06, 08, 0A, high byte of 0x200010, each as seen BEFORE that look's action.
  1D = then 08h with the bit, 1B = bus reset without it, 19 = 08h, 17 = bus reset with it. If 1C shows 01 01 14 EB, the theory holds.
- `tools/test_upd_drive.py` runs the ROM's own detection against the ZuluIDE model, with and without the theory: it shows the unit's exact registers for v2.20 and finds the disk with v2.21.
  `tools/test_wu.py` (part `unit`) checks that the drive is back at its power-on registers before the first write to the flash.

## v2.22: SWAP CARD saves only to the card that was in at the question (2026-12-29, emulator only)
- **First try on the unit (v2.21): the card was pulled at Roland's save question, before YES.** Nothing written so far. An easy mistake, and v2.20 / v2.21 have no check in front of the save.
- **The drive's status is not enough** (first draft, never released). "Changed" is reported once, and Roland's main loop asks the drive all the time (0x1060C6, TEST UNIT READY), so it is used up
  before YES. And a ZuluIDE (source v2026.12.28, `sd_card_inserted()`, read by the Neo lane) loads the image of a newly inserted SD card even while removal is prevented, about a second later.
  With several images on the card it can be another one than before. Test without the contents check: the old song goes to the other card.
- **`sw_sum`** = two 32-bit sums over the boot sector, the first FAT and the root directory, read from the card (entry 0 of the partition list: +6, +14, +18, +22, +28). Taken when the row is chosen and
  again after YES; different or unreadable = `sw_lost`. `sw_here` (READ CAPACITY, 3 s at most) comes first, for "no card". The same card pulled and put back is saved to as usual.
- **`sw_lost`:** closes the disk without saving, SONG NOT SAVED (message 11) for 4 s by the clock (a drive without a card can take many seconds per answer), then PUT THE NEW ONE IN, or the card that is in already is opened.
- **Not caught:** two identical copies of one card, a card changed BEFORE the row is chosen, a card pulled while the save is writing.
- What Roland's save itself does without a card is NOT known: `ide_model.py` has no working data-out phase for his write code. It is no longer reached.
- Unlock always: v2.21 skipped ALLOW MEDIUM REMOVAL when the medium was already gone.
- **A plain card adapter:** the row also writes 55h into the registers; 1 1 0 0 at YES = pulled and back, status not ready = gone. A left-over ERR bit is fine (51 after a refused command).
- The question's second line is LEAVE THE CARD IN! during a swap (`sw_quest`, called from 0x14855A), Roland's (Overwrite Only.) otherwise.
- RAM: 0x43C8C0 / C8 = the sums (question / last), 0x43C8D0 = 2 while SONG NOT SAVED is up, 1 after it, 0x43C8D4 = since when.

## v2.23: LAB > UPDATE: ASK / AUTO, and an update saves the song (2026-12-29, emulator only)
- **Bug since v2.17: an update did not save the song's changes.** After YES `wu_os` called Roland's save 0x14845A with the word at 0x42740C. Only a value other than 0 writes the song (0x133C26), and only
  Roland's own questions set that word (0x12AECC, 0x1484E4); after power-on it is 0. Now r0 = 1 if a song is open (0x42790D bit 7) and not protected (bit 2). Found by reading. It saves whatever SongSave Confirm says.
- **AUTO** (LAB > UPDATE > OVER WI-FI): the question shows YES IN 10 S, NO=STOP, counts down and goes on as if YES was pressed. YES = at once, NO = stop. Every check is as before.
  It only counts with a disk open and the song not protected. Else it asks.
- **The switch is `wu_os.AUTO` = 0x43BF00, below our 0x43C000 on purpose:** the remote POKE cannot reach it. A key that came over MIDI / Wi-Fi (REMKEY, set in `rk_getkey`) does not change the row either.
- **At power-on it is what the byte 0x1BFFD9 of the OS file says:** 1 = AUTO, anything else = ASK. Our build has 0. Settings are not saved anywhere else.
- **The save fails** (error word 0x40101E after it, or the drive hangs) and nobody pressed YES: stop with error 9 SAVE, before the sample RAM is given up. With a finger on YES it goes on as before; the word is
  kept at 0x43DFEE. What Roland's save leaves there on hardware is not known yet. **Not testable in the emulator: his whole song save.** A changed song has to be checked on the unit before AUTO is trusted.
- **To read:** 0x43DFEC = 80h with AUTO on, + seconds left. In STATUS, NEXT = seconds left while the state is 2 (0 = waits for a finger), one answer per second.
- The question shows our versions right: Roland's number code made 1.22 of 1222 and of 1223. From 1110 on it gets (n - 1000) x 10.
- **On hardware (SP-808EX, ZuluIDE, 2026-12-29): v2.21 -> v2.23 over Wi-Fi with the card in, YES by hand.** 95 blocks, 6 sent again, about 65 s of sending. The disk was there straight after the restart: 60001C = 00,
  signature 01 01 14 EB, volume open about 10 s later, no error, bank 4 with 16 pads, and the watch's log (0x43C880) stayed empty. So **`drive_sig`, the wake-up before the restart (v2.21), works on the real drive.**
  The byte 0x1BFFD9 = 1 gave AUTO at power-on (0x43BF00 = 01, 0x43DFEC = 80). RAM does not survive the restart (4 test bytes at 0x43C8F0 were 00 after it). Not tried yet: the countdown, the song save.
  It came through a power cut too.
- **SWAP CARD on hardware (v2.23, ZuluIDE, the same card out and back in, by hand):** the question stood for 7 minutes, both checksums the same (59151E87 007BA702), Roland's save fine right after our reads, card out,
  back in, open again about 20 s after the wait for it began, volume 0C7E, no error, bank 4 with all pads. Not tried yet: a different card.
- `tools/test_auto.py` (row, remote keys, POKE, power-on, the question drawn by Roland's own code) and more cases in `tools/test_wu.py`.

## v2.24: CARD tile on the home menu (2026-12-30, emulator only)
- Tenth tile `card`, index 9, after SYS so that 0-8 keep their numbers (Neo's page and the tests use them). ENTER = LAB with the CARD tab and the cursor on SWAP CARD; it starts nothing. EXIT, EXIT = back on the tile.
- LEFT on the first tile = the last one, RIGHT on the last = the first. UP / DOWN and the VALUE dial still stop at the ends. So SWAP CARD from MPC = LEFT, ENTER, RIGHT (v2.25: LEFT twice, the tuner is last now).
- Test: `screens` in `tools/test_swap.py`.

## v2.25: guitar tuner page (2026-12-30, emulator only)
- Eleventh tile `tuner`, index 10, page 11 (`P_TUNE`). Host code `tools/tuner.py` at 0x1BA800 (four jumps first: idle, off, draw, key), its DSP1 program `tools/tundsp.py` as a table at 0x1BC000.
- **Input:** insert slot 0 on MIC/LINE PRE-EQ. DSP1 low-passes (L + R) / 2 (four one-poles, 1 kHz) into its delay RAM, one word per sample, and counts samples. The CPU asks for a sample by its number
  and gets it through the host readback, so nothing has to run in real time on the H8S: 512 samples, every 8th = 93 ms.
- **Readback:** 0xC00004-7, only the low 4 bits of each byte are used by Roland's code. Which DSP bit arrives where is not known from the ROM, so `tn_on` sends 24 single bits and learns it. Log: 24 words at
  0x43D710, bit 23 first. If the upper 16 don't come back on one line each: NO DSP READBACK (TERR 0x43D742 = 1; 2 = the sample counter stands still). **This is the first thing to look at on hardware.**
- **Pitch:** normalised autocorrelation (McLeod) over lags 0-192, first peak at 13/16 of the best, parabola, then again at 2, 4, 8.. periods. `measure()` in tuner.py is the same sum in Python and the test wants them
  equal to the bit. Made-up strings from B0 to A5: error at most 2.5 cents at the bottom, under 1 from E2 up. The song's sample rate and VARI are taken into account.
- **Mute:** slots 1 / 2 are inserted on MASTER (0x0C) and AUX OUT (0x0E) with return level 0, so those buses get nothing back. Measured with Roland's own DSP0 mixer program: input 1.0, MASTER 0, AUX 0.
- KGATE bit 2 holds off Roland's DSP1 writes. Leaving (EXIT, SYSTEM, any other screen) gives the routes back and loads MFX / VOICE or the stock effect again. The KEYS sample is overwritten: KSTATE = idle.
- **For another screen (Neo):** 0x43D740 page runs, 0x43D742 error, 0x43D746 a note is there, 0x43D747 note 0-11 from C (FF = none), 0x43D748 octave + 1, 0x43D749 A4 - 430, 0x43D764 cents x 4 (signed word), 0x43D766 peak.
- Test: `tools/test_tuner.py` (20 strings, 32 kHz, VARI, shuffled readback lines, no readback, mute, leaving in every way, and one string through the DSP chip model).

## v2.26: overdub decay (2026-12-30, emulator only)
- lvk's request. LOOP page: VALUE dial = `LDEC` 0-9 (x 10 %, 0x43D030), shown as DEC n % next to the state. LEFT stays undo, so the dial has its own way in (`lp_dial`), not the arrow keys.
- An overdub here is exactly one round, so one overdub = one step. Each loop keeps the setting it was made with (`LDSTP`), and `lp_gains` works out `LGAIN` (0-0x80) = the product of (1 - decay) of all loops made after it.
  Nothing is stored that undo would have to take back: it just works the levels out again.
- The level goes on top of the fader through Roland's per-voice multiplier (as in v2.12); mute still wins. A pad played outside the looper has its full level: the wave is not touched.
- Test: `tools/test_loop_decay.py`.

## v2.27: redo, and undo that can't hit a foreign pad (2026-12-30, emulator only)
- **Bug, since the first looper (v0.9):** `lp_undo` / `lp_clear` emptied pad `LAYPAD[n]` of the *current* bank. After a bank or song change that is another sample. Now each loop remembers its bank (`LBNK`), wave (`LWAVE`)
  and recorded end (`LEND`, pad entry +20). `lp_mine`: 0 = exactly ours, 1 = same wave number but another end (edited, or another song with the same numbers), 2 = something else. Only 0 is ever freed.
- PLAY and overdub ask `lp_same` first (0 or 1 is fine for playing), else message 6 OTHER BANK / SONG. Back in the right bank everything works again.
- Undo keeps the loop: `LRED` counts the undone ones, they sit behind the live ones in the same tables. RIGHT = `lp_redo`: starts at the loop's own phase, from empty it starts everything from the top.
- `lp_drop` frees them: when a new loop is registered (not when it starts, a cancelled take keeps redo alive), on clear, when no pad or no disk space is free, on leaving the LOOP page and for any stock screen, so a saved song
  has no leftovers.
- To check on hardware: that pad entry +20 stays as it is when Roland's own menus change the pad's level or play mode. If it doesn't, undo leaves such a pad alone (nothing gets lost, the sample just stays).
- Test: `tools/test_loop_redo.py`.

## v2.28: a new loop comes in at once (2026-12-30, emulator only)
- **How Roland starts a pad:** every pad has its first two 32 KB blocks in RAM (0x4C0000 + pad * 0x10000). `0x122000`(r0 = slot, er1 = pad entry) asks for them: block pair at 0x422176 + 4 * slot, dirty bit in 0x422130; the disk
  service 0x120C30 loads them (loaded pair at 0x403340 + 4 * pad) and clears the bit. Note-on 0x13735E copies 16 bytes of the pad entry to 0x43B670 + 16 * voice; with the dirty bit set it is only queued (bit 2 of 0x4275AE + 14 * pad + 1).
  A channel is 0x30 bytes at 0xFFEF34: read pointer, end pointer, ring index, 4 ring entries (buffer, start / end offset). The boot ROM's audio interrupt (0x82C) walks it, 0x120F78 refills it.
- **Join:** loop mode L-E = start anywhere, then loop from the loop point. `lj_try` makes such an entry in RAM (`LJENT`: start = where the loop will be in 300 / 700 / 1500 ms, loop point = the real start) and has it cued.
  `lp_sched` starts it at that moment (`LJPH`): `lj_on` swaps the 16 bytes in the pad table around the note-on and puts them back at once. The song and the pad never change. Not loaded in time or a slow pass: the next lead, then the
  old way (its own start, one round later). `lp_heads` cues the real start again as soon as the voice has left those two blocks (`LHEAD`), stop / undo / restart do it at once.
- **Loop 1:** the clock runs from the closing tap (`LCLOSE`), not from the moment the take was written. A take cut at 60 s starts from the top as before.
- **Restart** waits until all pads are loaded (0.4 s at most). Before, Roland could queue loop 1 while our clock already ran.
- A loop that waits for its start is dropped if its pad holds another sample by then (bank or song change).
- `LJOFF` (0x43D07C) = 1 switches joining off without a new build.
- **KEYS bug fixed:** after MFX or VOICE had used DSP1, KEYS still believed its sample was there and played what was left in the delay RAM. It asks for a pad again now.
- To check on hardware: a click or a wrong bit at the join, the disk time per pad (LAB trace, letter J = tries), whether loop 1 sits right after the closing tap (the take ends a little after it).
- Test: `tools/test_loop_join.py`. Its `engine` part runs Roland's own note-on, cue, disk service and refill code; the audio interrupt, the disk and the mixer are modelled. `tools/h8emu.py` knows `eepmov` and the on-chip RAM from 0xFFDC00 now.

## v2.29: the tuner finds the DSP's number (2026-12-30, emulator only)
- **First hardware result (tester, v2.28):** the OS runs, the tuner page says NO DSP READBACK (TERR 1). So the lower halves of 0xC00004-7 do not carry `hostreg` one bit per line.
- **What Roland's code says:** 0x109964 reads those bytes in one place only, 0x10FEAC (effect 5, delay time change): byte 6, bits 1-0, wait for 1 or 2 = which end the cross-fade has reached. No Roland DSP1 program ever
  writes `hostreg` (op 0x34, mem 0xCA); effect 5 has the only op 0x34 with mem 0xB0, next to the multiplier register it fades with. So 0xC00004-7 look like flags of those registers, not like a number. Not proven.
- **Where the number probably is:** the open emulator of a sister chip has one 4-byte register for program readback (0x1098DA reads it at 0xC00000) and for `hostreg`, low byte first. That would be 0xC00000-2.
- **The fix does not depend on that guess:** `tn_on` sends 24 patterns (all bits off, then bit 22..0), keeps all 8 bytes 0xC00000-7 for each at 0x43D100 (`TPRB`, 8 bytes each), and picks for each of the bits 22..7 a line that is 1 for that
  bit only. `TMAP` 0x43D690: 16 x (address low word, mask), bit 22 first. A bit without a line: TERR 1.
- **Never negative:** the DSP program clamps at 0 before `hostreg` (op 0x48). Bit 7 of 0xC00003 is the busy flag every host write waits for, and in the sister chip's register that is where the sign would show up.
  Clock = AGE / 2 + half scale, sample = half scale + sample: both in bits 22..7 now.
- **Error page:** rows of 16 hex digits = 0xC00000..7: all bits off, 22 / 19, 16 / 15, 11 / 8, 7. One photo tells how the register is laid out. The page is overwritten by samples only when it works.
- **KEYS uses the same wrong bytes** (`keys_signal`: is there sound yet). It samples on hardware, so some half byte there is probably always F and it starts at once instead of at the onset. Left as it is until the real place is known.
- Test: `tools/test_tuner.py` has the number at 0xC00000, at 0xC00004 and on shuffled lines, and flags only. In that model v2.28 gives exactly the tester's screen.

## v2.30: the tuner's number comes in as a level meter (2026-12-30, emulator only)
- **Hardware result (tester, v2.29):** NO DSP READBACK, and the error page showed `00 04 00 00 0F 0F 0F 00` for all 8 patterns shown. Nothing in 0xC00000-7 follows `hostreg`. Those bytes are no way out for a number.
- **How Roland gets numbers out of the DSP:** the 14 level meters. DSP0 words 0x27E-0x2F0 end each meter with a store into a shared cell: g[84] @28D, 86 @295, 90 @29D, 92 @2A5, 94 @2AD, 96 @2B5, 9C @2BD, B4 @2C5, B6 @2CD, C0 @2D5, C2 @2DD, C4 @2E5,
  C6 @2ED, CC @2F0. The CPU chooses one with boot call 0x400354 (r0l = 0-13, bits 7-4 of 0x200010) and reads 16 bits at 0x200008 (boot call 0x400358). Roland's reader 0x13D0DE runs every main-loop pass: reads, then chooses the next
  (index 0x4277FA, records 0x4277FC + 6 * channel; 10 / 11 = input L / R). This path works on every unit: the meters on the screen come from it. That the 16 bits are the top 16 of the 24-bit cell is assumed.
- **What we do:** `tundsp.py` puts the number into g[78] (Roland's third insert return, unused by us). While the page is open five DSP0 words are ours (`DSP0_PATCH`): 0x28A-0x28D end meter 1 with a copy of g[79] into g[84]; 0x25D (Roland's use of g[79]) is off;
  0x295 (meter 2) is off, because the DSP1 program also writes the number straight into g[86]: a second way that needs no copy. They go in through 0x1088C0, and Roland's words (from the copy at 0x410362) go back on EXIT.
- **Which channel is ours is not assumed:** `tn_on` sends four numbers (`PROBE`), reads all 14 channels each time and takes the first that follows all four (`TCH`, 0x43D6D0). None: TERR 1.
- Every pass: our channel, wait 8 samples, read, then the channel Roland's reader wants next. 32 samples a pass now (was 64), 15 bits of the number instead of 16.
- **Error page:** 2 rows = the 14 channels while 0x4000 was sent, 2 rows = while 0x2A80 was sent.
- **KEYS** (`keys_signal`) still reads 0xC00004-7: always F there, so on hardware it starts at once, not at the onset. It listens to a pad on MASTER, so the input meter would be the wrong source. To do the same way once the tuner is proven.
- **Loop start fixed:** a loop that joined in the middle leaves its pad cued for the middle until the voice has left the first two blocks (`LHEAD`). That was only looked after on our own screens: on another screen the pad kept the wrong start
  (a hand-played pad began 0.5 s in, stereo, or 1 s, mono, at most). `lp_away`, from the dispatcher's "next key" (`rk_getkey`), does it on every screen; another bank's pads are left alone.
- Tests: `tools/test_tuner.py` models the meters (either way dead, channels shuffled, both dead) and runs both DSP halves with Roland's mixer program for one string; it also wants Roland's program back word for word after EXIT. `tools/test_loop_join.py` group 5.
- To check on hardware: the tuner; whether the headphones or outputs make any sound when the page opens or closes.

## v2.31: a slow card leaves holes in a take (2026-12-30, emulator only)
- **Report (tester, v2.28 / v2.29, SD card on an adapter):** with loops playing, the third loop comes back with very loud scrambled sound about 2 s in, also when its pad plays alone, so it is in the recording. While a take is saved the playing loops stutter (half a second repeats once or twice).
  Four stereo samples made elsewhere play fine together.
- **Found:** boot ROM write 0x1940, ATA part: after command 0x30 it looks at most 65535 times (loop 0x1B0A-0x1B4A, estimated a few tenths of a second, not measured) for DRQ. Then ERROR 0x40101E = 2, BUSY 0x401000 = 0, back. 0x104856 returns 1 whatever happened,
  and the recorder (0x1216A0 every block, 0x121964 the last ones) links the block with 0x109E72. The block keeps the card's old content: half a second (stereo) of old files read as sound. The Zip (ATAPI) has its own path, 0x2AE6.
- **Same picture in the looper model** (`realrec.py`, one write of the third take stalled 0.6 s, limit 0.2 s): block 3, about 1.5 s into loop 3, is old card content, no message, loops 1 and 2 fine. With the long wait: all blocks right, no voice late, no input lost.
- **Proven:** the boot ROM's own code against a card that stays busy for 200000 looks: error 2, old content (`tools/test_cf_write.py`, case 0). **Not proven:** that this is what the tester hears. The counters below will tell.
- **Fix (card patch, 1.05 / EX / Rosetta):** `PWRITE` 0x1BE400 (room 512): the ROM's start of a write with 0x200000 looks; an error is asked again (three tries), a card that says nothing gets one wait. Then `jmp 0x1B4C`, the ROM's own code from the first sector on (same stack frame). The mount stub turns the jump at 0x4003AC to it, only if that jump
  is `5A001940` and the ROM has `5C000370` at 0x1B4C (= the boot ROM we have a dump of). A Zip, no drive, no LBA: Roland's write.
- **LAB > CARD WRITES** (`WLOG` 0x401070, zero at power-on): SLOW = waits beyond Roland's limit (each one would have been a hole), LOST = given up even so, BROKEN OFF = an error was still there when the next write came, LONGEST = longest wait in 256 looks, hex (Roland's limit is about 0150).
- An error in the middle of a write (after the first sector) still ends it; it only shows up in BROKEN OFF.
- **Where the sound sits in RAM:** 0x440000-0x5FFFFF = 56 blocks of 32 KB, what each one holds is in the word table 0x403320. Voice n plays from the ring 0x440000 + n * 0x20000 (4 blocks). **The recorder uses the ring of the voice it takes over** (the highest free one, normally 3: 0x4A0000);
  pads are cued at 0x4C0000 + pad * 0x10000. Roland's file code uses 0x480000-0x4BFFFF only for a second drive (r0l >= 1), for the main one RAM below 0x440000 and 0x5D0000 / 0x5E0000, so it does not hit a playing voice.
- `work/exp/realrec.py` (not in the repo) runs Roland's recorder for real in the looper model: 3-4 loops, mono and stereo, slower card, 0.6 s of file work after each take: every block right, none late. So the looper itself is not the cause in the model.
- Open: the stutter while a take is saved (the file work does not serve the voices), and clicks when a fourth loop is started by its pad.

## v2.32: the tuner page shows its levels (2026-12-30, emulator only)
- **Hardware result (tester, v2.30):** no NO DSP READBACK any more: the way through the level meters works on a real unit, and the sample clock could be counted (else error 2). But it stays on PLAY A STRING with a guitar at the MIC input, level up. So the samples it reads back are silent, or nearly.
  Gain goes up to 127 before it gives up, so it is not a matter of a weak pickup.
- Under PLAY A STRING: `IN llll rrrr` = Roland's own input meters (words 0x4277FC + 6 * 10 / 11, their loop goes on while the page is open), `TUNER pppp` = the peak in the samples the tuner got. IN moves, TUNER 0000: the insert point or the delay RAM. Both 0: nothing comes in.
  The numbers are renewed after every measurement (about 0.4 s with a noisy input).
- **v2.31 and the tester's noise:** the picture of the take shows about 0.5 s of full-level noise with hard edges in a quiet stereo recording = one 32 KB block. Disk Studio couldn't decode that take either (a clipped recording would decode). Both fit a block that was never written. Whether v2.31 cures it: open.

## v2.33: a read that never arrived (2026-12-30, emulator only)
- **Tester, real SP-808, v2.31 card build:** a random click in a recording; after DOWN (clear) and a new take, the first sample still played for about half a second, about 0.2 s into the new one. After a power cycle: four layers, a click where the recording of each starts; LAB > CARD WRITES all 0, LONGEST 0000. (The counters start at 0 at power-on,
  and 0000 also shows when the hook is not set, so that said little: hence the GUARD row.)
- **Ruled out in the model:** the new take getting the blocks of the cleared one while the SP still counts the old content as loaded. The free list is first in, first out (0x109E72 appends, 0x109EF0 takes from the front), and even with a nearly full card, where blocks do come back, every take plays its own sound.
- **Found:** the block reader 0x104756 writes cluster / offset / count into the tables of loaded blocks (0x403320, 0x403390, 0x4033C8) **before** it calls READ (0x10483E), and returns 1 whatever happens. If READ fails, the buffer keeps its old sound and counts as loaded. Three ways to fail:
  the boot ROM's wait before the command (0x2076, 0xFFFF0 looks) runs out: back without even an error; an error during the transfer (ISR 0x18B8): ERROR 0x40101E, BUSY 0; our own PREAD gave up at once when the card was neither busy nor offering data.
- **In the model** (one read of the second take fails): the pad's second block fails = 37 ms of the new take, 495 ms of the old one, then the new one again. Any other block: the same half second somewhere else. That fits the report. **Not proven** that this is what happened there.
- **Fix (card patch, 1.05 / Rosetta):** `RGUARD` 0x1BE200 (room 512) takes over the reader's READ and the three "is the card done?" looks of the voices (0x120C62, 0x1217A4, 0x1217C8). It puts a mark (0x9B3C5A00 + tries left) in the last long of the buffer; still there when the card is done = the data never came = read again, three in all, then zeros
  (= silence for the R-DAC). If another read comes before anybody looked, the failed block's entry in 0x403320 is set to FFFF. RAM 0x4010D0-0x4010E3 (nothing in 1.05 / EX / the boot ROM names it). EX has another reader (0x1045B6) and other looks: not guarded yet.
- PREAD now waits for data or an error after BSY = 0 instead of giving up.
- **LAB > CARD READS:** READS (hex), AGAIN = blocks that did not arrive and were asked for again, LOST = given up (silence). **CARD WRITES** got GUARD (ON = our write is in use; OFF = another boot ROM or no card opened) and WRITES (hex).
- Tests: `tools/test_cf_read.py` (the OS's reader and the ROM's read against a virtual card: busy too long, errors at the start / half way / in the last sector, only errors, no card, a pause without data, both kinds of read).
- Open: the click where each layer starts; the stutter while a take is saved.

## v2.34: a write that stops half way (2026-12-30, emulator only)
- **Tester, real SP-808, v2.33 card build:** three layers fine, the fourth with the same loud noise as before, right at the beginning. LAB > CARD READS: AGAIN 0, CARD WRITES: GUARD ON. Layers deleted, four more recorded: all fine. So it comes and goes, and the read guard of v2.33 saw nothing.
- **Found:** PWRITE (v2.31) only looks after the start of a write. The other 63 sectors run in the boot ROM's interrupt (0x1B6C). It stops when the card reports an error (0x2146), or when the card doesn't ask for the next sector within 65535 looks (0x1BB2-0x1BF4): ERROR 0x40101E set, BUSY 0, and the rest of the 32 KB block keeps what was on the card before.
  Nobody in the recorder looks at that. Every READ clears ERROR, and in the looper there is nearly always a read before the next write, so BROKEN OFF (v2.31) stays 0.
- **In the model** (first block of layer 4 stops after sector 20 while three loops play): v2.33 plays the old content of the card there, all counters 0. That fits the report. **Not proven** that this is what happened there. Another way to the same sound: an adapter that says yes but didn't keep the data, or brings back wrong data on a read.
- **Fix (card patch, 1.05 / Rosetta):** `WGUARD` 0x1BDE00 (830 of 1024 bytes) takes over the block writer's WRITE (0x1048D4), the voices' reader (0x10483E, then on to RGUARD), the three looks of the voices and the wait of the file code (0x10617E). It notes card address, buffer, count and a sum over the first 32 bytes of the buffer. Before the next command, or as soon as somebody looks:
  sectors left (0x401003) not 0 = written again. All taken = the block is read back and compared with the buffer; different = written again. Three writes in all. If the sum has changed the recorder is filling that buffer again: nothing is written any more, and it counts as given up if sectors were missing.
- It costs one extra read per recorded block. In the model (4 layers, 0.8 and 2 KB/ms, up to 250 ms of waiting per check) no loop came late.
- It compares with what the card says it has. A card that answers from its own memory and loses the data later can't be caught this way.
- **LAB > CARD CHECK:** CHECKED (hex) = blocks compared, AGAIN = written again, DIFFERENT = of those, the card had said yes but had something else, GAVE UP, STOPPED AT = the sector where the last one stopped, CODE = its error (0002 = the card stopped asking, else the card's status / error). RAM 0x4010E4-0x4010FB.
- Tests: `tools/test_cf_wguard.py` (a card that stops at 1 / 20 / 63 sectors, twice in a row, always; one that says yes and keeps the old content; can't be read back; buffer already in use again; a read, a write or the file code before anybody looked; a Zip).
- Open: EX has neither guard; the click where each layer starts; the stutter while a take is saved.

## v2.35: a new layer had the older loops in it (2026-12-30, emulator only)
- **Tester, real SP-808, v2.33:** mute layers 1 and 2, and layer 3 still plays what is on 1 and 2; the later layers sound like a delay runs over them.
- **Why:** the recorder takes the REC bus (DSP0 i[0D]/i[10]). `0x13659A` (sampling on, bit 3 of 0x4277D0) puts the input there, and `0x14E706` also sets bit 5 in the flags of pad channels (0x43B654, kinds 8 and 9); `0x135ED8` -> `0x120A3E` then switches every pad **that starts** while sampling to the REC bus. That is Roland's resampling.
  Our loops are pads and start again every round, so they went into every new layer from their next start on.
- **Fix:** 0x14E7E0 (the test of bit 3) calls `lp_bus`: in a looper take (LOOPTAKE) the pads stay on the MIX bus, so you still hear them. Pad sampling and the MPC pages are as before. `0x136534` (sampling off) sets everything back as in stock.
- **Not covered:** an effect in SEND/RETURN whose return goes to the REC bus can still bring the effect sound of the loops into a take. A microphone hears the speakers, of course.
- Test: `tools/test_loop_bus.py` (Roland's own code: looper take, normal pad take, after a take).

## v2.36: muted loops that come back (2026-12-31, emulator only)
- **Tester, real SP-808, v2.35 card build:** LAB > CARD CHECK: AGAIN 2, DIFFERENT 2 = two blocks were not on the card as recorded and were written again. So the fault v2.34 looks for is real on that unit.
- Same session: loops 2-4 muted, after 15-20 s they came back one after the other, at random. The screen still says MUTE, the sound stays on, LAB > BUTTONS shows no key. Also after PLAY with loops muted: the pads start to flash and the loops are heard.
- **Not found in the code or the model:** every way Roland sets the level of a voice (0x135882, fader poll 0x13570E, voice start 0x14E85E, voice service 0x14F16C, bulk refresh 0x11FB6E) uses level x multiplier (0x43B629), and our multiplier is 0. A voice start sets it to 0x80, and the next pass of the looper mutes it again.
  `work/exp/mutesim.py` (not in the repo) runs Roland's stop / fade, voice service and level push with 4 loops: silent through 6 rounds, PLAY and STOP / PLAY.
- What was left open: the mute went to the DSP **once**, when the multiplier changed. If that write is lost, or something sets the level behind the multiplier, nobody looked again.
- **Now:** a muted loop's level is sent again every 200 ms (`LMSENT` 0x43D080, `LMAGAIN` 0x43D084). `LMSLIP` 0x43D085 counts the times Roland's own values said "not silent" although the multiplier was 0.
- **LOOP page, ENTER three times = VOICES:** a line per loop, `2* P01 V01 O11 M00 L00 D00 C0`: * = muted, P pad, V voice, O the voice's owner (10 + pad), M multiplier, L level x multiplier, D level in the mixer (0x42202E + 0x2A * voice), C1 = Roland is fading it out. SLIP = the counter.
  Heard although muted, with M, L and D all 00 = the DSP doesn't have what Roland's OS thinks it has. M80 = the looper doesn't reach the voice. O not 10 + pad = the voice plays something else.
- **Old sound in a new loop 1:** the tester hears it from about 0.5 to 1 s, every round, CARD READS says AGAIN 0, LOST 0. A stereo block is 0.495 s at 44.1 kHz, so that is exactly block 2 of a stereo take. A loop of that length reads block 2 from the card every round (model: `work/exp/clearsim.py`, not in the repo), so it is the card that has the old sound there, not the pad's start buffer.
  **Not a lost write** (tester, v2.35, after 4 loops of 5 s stereo, STOP, DOWN and a new loop 1 with the fault in it): CHECKED 0038 = 56 blocks, about all of the 5 loops, AGAIN 0, DIFFERENT 0, GAVE UP 0. The card has what the recorder's buffer had. Left: the old sound is in the recording buffer (or was really recorded), or the new take's chain of blocks holds a wrong one. **Found: see v2.37** (it was the pad's start buffer after all).
- **Two holes in WGUARD (v2.34), closed now:** a block that could not be read back, and one whose buffer was in use again before anybody looked, both counted as good and no number showed it. Now a failed read-back is tried 3 times, and LAB > CARD CHECK has NOT READ (0x4010FC) and TOO LATE (0x4010FD). They are not what the tester hears (see above).
- Tests: `tools/test_loop_keys.py` (sent again, slip caught within 0.2 s, voice started again), `tools/test_loop_timing.py` (ENTER goes round four pages).

## v2.37: old sound in a new loop after a clear (2026-12-31, works on a real SP-808)
- **Tester, real SP-808, v2.35 card build:** empty bank, four loops of 5 s stereo with "a", "b", "c", "d", STOP, DOWN, 10 s wait, four new loops with "1" to "4", START on INSTANT. New loop 1 plays "11aa1111...", loop 2 "bbb222...", loop 3 "3ccc333...", loop 4 "4ddd444...": every pad has its **own** old sound, about half a second in, every round.
- **Why:** Roland keeps 32 KB pages of the disk in RAM from 0x440000. A table at 0x403320 (56 words) has the number of the block on every page, and the block reader 0x104756 skips the read when the number is right. A pad's first two blocks stay at 0x4C0000 + 64 KB * pad, and a looping pad voice takes them from there every round (0x120F78, bit 0 of byte 9 of the voice's entry at 0x4032DA + 10 * voice; all four pad starts set it).
  The block writer 0x104856 marks only the page it writes from. After a clear, PAD_REFRESH(1) -> 0x10AEDA -> 0x109F7E builds the free list again from the lowest block, so the new loop on pad n gets the blocks the old loop on pad n had. Right number, old sound, no read.
  Roland's own delete routines (0x137E08, 0x137CC0) set the pads' numbers to FFFF; our DOWN = clear doesn't use them.
- **Fix:** 0x1048AA in the block writer calls `blk_new`: every page with the block that is about to be written gets the number FFFF. That covers all recordings, also on stock pages, and the recorder's and the voices' ring pages.
- It was never the card: the notes of v2.33-v2.36 on this fault blame reads and writes that got lost. Those guards stay (AGAIN 2 / DIFFERENT 2 was real), but they could not cure this.
- Tests: `tools/test_block_tags.py` (Roland's loader, reader and writer; it also checks that Roland's own bytes show the fault). `work/exp/freesort.py` (not in the repo): 4 loops, STOP, DOWN, new loops, with the free list built as above: old sound in new loops 1 and 2 without the fix (stereo and mono), none with it.
- **Tester, real SP-808, v2.37 card build:** same test again: the new loops have only the new sound, no glitches. Muted loops stay muted until their key is pressed (VOICES: owners 10-13, SLIP 00). No click at the start of a layer any more.
- The D-Beam can play pads while you loop: **PAD TRIG** in the D BEAM section switches that on and off (key 0xD0, S.TRI in these notes; a tester confirmed it on a real SP-808).

## v2.38: the mix after loop 4 (2026-12-31, emulator only)
- **What:** with 4 loops a tap records one round of the loops + the input. That take is the new loop 1; the old set goes to SNAP (0x43D098, 68 bytes) for undo / redo. `LMIXT` 0x43D086 bit 0 = this take is a mix, bit 1 = its recorder runs.
- **Recorder without a voice:** Roland's recorder takes one of the 4 voices, and here all 4 play. The boot ROM's audio interrupt (0x6B6) doesn't need one: it records if 0xFFF0D9 is not 0, and copies the new record state 0xFFEFF4 -> 0xFFEF14 at a commit (0xFFF0DC bit 5) if F0DB & F0DE is not 0.
  So the take runs as channel **4** (mask 0x10), which no voice has. Hooks: `mx_busy` 0x14E6A6, `mx_mon` 0x14EF92, `mx_rec` 0x14F0C6, `mx_stop` 0x14F12A. Time in the interrupt for 4 stereo voices + stereo record: 48-58 % (counted in the emulator; Roland's own most is 3 + record).
- **Its buffer:** the spare ring pages of voices 1 and 2 (0x5D0000-0x5EFFFF at power-on, else 0x460000 / 0x480000 and up, bits of 0x422139). A walk through Roland's code finds nothing else there while pads play and record.
- **Levels:** the loops are switched to MIX and REC for the take (`mx_bus`, DSP words 0884 088C 0894 089C, input on MIX 080C). 0x0420 on a switch = level 100, so they go into the mix as loud as you hear them. DEC turns them down there.
- **The pad:** start = the top of the round inside the take, loop point = the take's start, end = one round later, L-E. So PLAY and the pad itself begin at the top. `LROT` 0x43D08C = where in the round the take began.
- **The change:** 12 ms before the mix comes in one old loop fades (a voice for the mix), the others go quiet when it starts. In the model: 0.5 ms before its first sample, mix within 1.1 ms of its place.
- **Start and end in one block:** Roland's voice plays the wrong block after the end of an L-E pad whose start and end lie in the same 32 KB block (0.5 s stereo, 1 s mono at 44.1 kHz). So `mx_extra` lets the take run longer (`LMIXX` 0x43D0DC, units) when the round's start would be
  that close to the pad's end, and the loop point moves on by as much. Loops shorter than a block get a plain S-E pad.
  The same fault was in the joins since v2.28: a loop that came in (redo, undo) with less than a block to go. `lj_try` lets it wait for its own start now. Shown in the emulator with the check switched off.
- **Muted loops** are not in the mix, their voices never stop, they become loops 2 and up. A tap while a loop is still waiting to come in is kept (MIX STARTS SOON) and starts by itself.
- **Limits:** stereo or mono as Roland's sampling page is set; an effect on REC is recorded onto the older loops again; not tried on a real unit: the 5th stream itself, and the load on a slow Zip.
- Tests: `tools/test_loop_mix.py`, 9 parts with a model of the voices, 9 with Roland's recorder, block writer, disk service and voice fades (`tools/loop_engine.py`).

## v2.39: start at the top (2026-12-31, emulator only)
- `LTOP` 0x43D0E0 = 1: on (UP on the LOOP page). `LTOPW` 0x43D0E1: 1 = a tap waits, 2 = this take was started for the top.
- `lp_idle` starts the take when loop 1 has `TOP_LEAD_MS` = 150 ms to go. Roland's recorder needs a moment to start (the unit's own time is not known; the emulator says about 25 ms), and the beginning must not get lost.
  `mx_extra` then writes the rest up to the top into `LMIXX`: the take runs that much longer, and `lp_layer_done` cuts it off at the front. So the pad starts exactly at the top (`LAYPH` = 0), and a mix is a plain S-E pad.
- If the recorder is up only after the top (more than 150 ms), it is an ordinary take from there on, played at its own place.
- A mix also waits until all four loops sound. A second tap, UP, LEFT, STOP or leaving the page takes the waiting tap back.
- Test: `tools/test_loop_top.py`.

## v2.40: LOOP SETUP, loop 1 by BPM and bars (2026-12-31, emulator only)
- Page `P_LSET` 0x20, a Mac page (`pid` lo) without a tile: ENTER on the LOOP page opens it, EXIT goes back. For the looper it counts as the LOOP page (redo, waiting taps, PLAY / STOP, STATUS A-D);
  PAD SAMPLING goes to the LOOP page and records.
- RAM 0x43D0E2: `LSYNC` (1 = by bars), `LBPM`, `LBARS`, `LSCUR`, `LSTAB`, `LBARN` (bars of this take), `LTGT` 0x43D0E8 (long, units of 16 samples, 0 = by taps), `LTGMS` 0x43D0EC (long, ms). 0xF0-0xFF are free.
- `lp_target` (take starts): units = bars x 1875 x (units per ms << 13) / (64 x BPM), rounded; the VARI speed is in the rate. The error is half a unit (0.18 ms) per round, plus up to 0.004 % from the rate table.
- `rec_idle` stops the take 150 ms after the last bar, `lp_layer_done` cuts it to `LTGT`. A take that is too short (disk full) is refused.
- The loop's clock is set from the end of the recording, minus what was recorded too much. Counting from `REC_T0` was 18 ms late: it starts with the first idle pass, not with the recorder.
- A tap during the take: bars = round(time / bar), at least 1.
- Test: `tools/test_loop_bars.py`.

## v2.41: PLAY starts all loops together (2026-12-31, emulator only)
- **Tester, real SP-808, v2.39 card build, loop of 5.4 s, TOP on:** takes start at the top, pads played by hand start there, the mix records and undo / redo switch between it and the 4 loops. SLIP 00, owners 10-13.
  Faults: after STOP and PLAY one more loop per round; loop 2 a soft click, loop 4 a click at about 1.8 s, loop 3 silent for its first 1.5 s; the mix clicks at its beginning.
- **PLAY:** `lp_sched` starts one loop per pass, and by the next pass the top was over for the others. `lp_twins` now starts every waiting loop with the same `LAYPH` in the same pass (within 3 ms).
  `lp_restart` puts the rest on `LJQ`: they join in their middle one after the other (loops under 2 s wait for their place, as before).
- **The clicks and the silence are open.** Not seen in the model with TOP, 4 loops, stereo and mono, 0.8 and 1.5 KB/ms. A stereo block is 0.495 s and a TOP take is cut about 0.14 s after its start, so its block
  limits are near 0.35, 0.85, 1.35 and 1.85 s: that fits 1.5 and 1.8 s roughly, so a block that is missing or late is the first suspect. With TOP all 4 loops need their next block at nearly the same moment.
  Asked for: do the pads have it when played alone (then it is in the recording), and LAB > CARD READS / WRITES / CHECK.

## v2.42: no click where a loop starts again (2026-12-31, emulator only)
- **Tester, real SP-808, v2.39, soft synth pad, loops of 5.9 s:** a click at the start of loops 2-4 and of the mix, every round, also when the pad plays alone; the louder the sound, the louder the click ("the start and end waveforms clash").
  CARD READS: LOST 0; CARD CHECK: 1 block written again. So it is the hard cut from the end to the start, not the card. (The model with Roland's code has no wrong unit there, down to a card with 0.5 KB/ms.)
- **The fix:** the loop starts `BL_X` = 32 units (512 samples, 11.6 ms at 44.1 kHz) into its take, and its last 32 units go over, linearly, into the 32 units before its start. At the end the sound is what came right before the start, so it runs on through the jump.
  - Overdubs and mixes record 32 units more (`LMIXX` is never less). With TOP there is enough before the top anyway.
  - Loop 1: the closing tap no longer stops the take at once. `LXT` = 1, `ri_rec1` stops it 32 units + 4 ms later, `LXMS` = how much later. The length is still from tap to tap, and the clock counts back from the end of the recording, as for a loop by bars.
  - So a pad played by hand starts 11.6 ms after the tap that started its take (with TOP: at the top, as before).
- **`lp_blend`** works on the card, before the pad is written: the pad's own two pages (0x4C0000 + 64 KB * pad) hold the end's block and the block before the start. Roland's block reader and block writer are used, so the read and write guards of the card build cover it.
  It also works over a block edge. The voices' disk work runs between the steps. A read error, a block of zeros (the read guard gave up) or an unknown boot ROM (`BL_SIG`) = no blend, and nothing is written.
- **R-DAC in the boot ROM** (the audio interrupt uses the same two routines; they write nothing but their output and the stack):
  - `0x309C` packs: er0 = 16 samples, one every 4 bytes, er1 = 12 bytes out (moves on), r2 = last sample of the frame before (in and out).
  - `0x55B2` unpacks: er0 = 12 bytes, er1 = 16 samples out, one every 16 bytes, r2 as above.
- RAM: 0x43CA00-0x43CA39 (`BLDONE` 0x43CA38 / `BLNOT` 0x43CA39 = blends done / not done), 0x43CA80-0x43CABF and 0x43CB00-0x43CBFF buffers. Trace letter Z = the blend, with its time in ms. It takes about 85000 instructions, two block reads and one write.
- Test: `tools/test_loop_blend.py` (real sound through the boot ROM's routines, needs the dump): roughness at the jump 1775 -> 29, elsewhere 30. The model with Roland's recorder runs the blend, too (`tools/loop_engine.py`).
- **Still open:** loop 3 was silent for its first 1.5 s in the tester's first v2.39 test, not in the second.
- To check on a unit: is the click gone, does the blend make other loops stutter while a take is saved, and how much later a new loop comes in.

## v2.43: the OS knows that a touch screen is there (2027-01-01, emulator only)
- Up to now a touch screen could only press keys and look at the picture. Now it says "I am here", and the OS keeps a table of the open page for it: every setting with name, value, limits, words, locked or not. It sets or chooses any of them directly.
- **The whole protocol is at the top of `tools/touch_os.py`.** Short: MIDI channel 16 (over the slot or the MIDI plug), controller 30 = 4 "I am here" (once a second, gone after 3 s), 5 set, 6 choose, 7 answer a window (YES / NO), 8 open a screen by number; controllers 20-27 = value, setting, page number, order number, check.
  The table is at RAM 0x43F100. PG in it changes with every new page, and an order with an old PG is refused, so a late touch can't change the wrong thing. A window ("ARE YOU SURE?") has its own PG, and its words are in the table.
- **Nothing leaks to MIDI OUT** (read in the code, not measured): with System > MIDI > Out/Thru on THRU (0x43B3EB) Roland hangs 0x1356BC into the receive interrupt (vector 0x144). It copies the byte straight from the MIDI plug's register to MIDI OUT. The bytes from the slot go into the boot ROM's MIDI queue behind that, so THRU never sees them, and channel 16's controllers stop at `rmc_16`. Orders that come in at the MIDI plug are passed on by THRU like everything else there.
- **A lost controller** is always noticed: an order needs all eight of 20-27 anew (the registers hold 80h after each order), else it is ignored without an answer. The 7-bit check alone let values through that differ by 16 or 64 (found by the Neo side).
- **Names** (handler 0x14C874): one letter is the value, 0x4032D2 = the cursor in the name, LEFT / RIGHT (FA / F9 in the setting) move it. Their words come from the memory, because in a box Roland draws the letter under the cursor once more at another place.
- **Pages next door:** LEFT / RIGHT at the edge (FC / FB in a setting) go to the screens at 0x4278CE / 0x4278D0, which Roland's title line puts there. Command 8 takes those two as well.
- **For the slot:** the table also goes out in blocks of 136 bytes, changed settings first. Two blocks with `READY` / `TAKEN`, so the patch never sends a half-written one, and a check for each part, because about 1 % of the lines arrive damaged.
  In the emulator, with that damage and a line at any moment, a change was complete on the other side after 2.7 blocks on average, 4 at most.
- Roland's windows all share the record 0x166C60. The open one is at 0x42791E: flags (word; 2 or 4 = the engine adds "ARE YOU SURE?"), picture list, settings, handler. Messages (`0x14D210`): handler 0x14D284, picture list at 0x43B5C0.
- **Roland's pages:** the settings come from Roland's own lists (`tools/ui_map.py` prints them for your OS file: 67 lists, 338 settings). Choosing and setting go through Roland's own functions, 0x128A92 and 0x12907C, the same way as the dial. The words are caught letter by letter while Roland draws the value.
- **Rosetta's pages:** from the same tables that draw them (`tm_pages` in build_v10). Home and the tab lists are lists to choose from (kind 3: choose, then ENTER). LOOP, MPC, KEYS and TUNER have no rows, only a title (N = 0).
  SWITCH, SWAP CARD and OVER WI-FI can be seen and chosen, but not set from afar. CARD LOG has more rows than the table (24 of 28, `+9` says so).
- Cost: 6 instructions a pass without a touch screen; with one about 170 on LOOP, about 400 on a page with rows, 1500-2000 more for each block; once 3000-8000 when a page opens.
- **Reserved:** flash 0x19D000-0x19EFFF, RAM 0x43F100-0x43F7FF.
- Tests: `tools/test_touch_pages.py` (Rosetta's pages: every row that can be set, against the same step with the unit's own key; memory, picture and what the DSP gets are the same) and
  `tools/test_touch.py` (Roland's pages against Roland's dial code, 628 values; needs your own boot ROM). Not reachable in the emulator: Roland's pages 0D, 12-16, 18, 4A, 59 and some settings that wait for hardware.
- To check on a unit: does a page with many settings slow anything down while four loops play.

## v2.44: the loops get their sound while a take is stored (2027-01-01, emulator only)
- **Tester, real SP-808, v2.42 card build:** loops blend with no click, PLAY brings all of them back at once. Still: when a recording ends, the other loops stutter.
- **Found:** storing a take ends in `0x137BC4`(1) -> `0x10AEDA`: take the chain of free blocks apart (`0x10A038`), pack the whole FAT (`0x109C5E`, 32768 entries) and write both copies, then build the chain of free blocks again (`0x109F7E`).
  Counted in the emulator: 2.2 million instructions after loop 1, 2.8 million after later ones, without one call of the disk service `0x120C30`. Roland does it at the end of screen 0x23 event 2 (`0x13CEF0`), our `lp_layer_done` did it again.
  A stereo block lasts 0.495 s, so a voice runs dry after about a second and repeats old blocks. In the model (1500 instructions per ms, stereo, 3 loops): 23 blocks late. How many instructions a real unit does per ms with four voices is not known.
- **Fix, `SV_HOOKS`:** `sv_go` runs the disk service until no voice wants a block (8 at most), and waits for the drive each time, so Roland's code finds the drive idle and its own error word (0x40101E). It is called every 1024 rounds of the three long loops
  (`0x10A0C8`, `0x109D52`, `0x10A022`), every 32 sectors of the byte swap (`0x10A334`), and before every command of the file code (`0x10620E` read, `0x1062E2` write).
  Only while `SVON` (0x43CA3A) = 5Ah: set around Roland's store of a looper take and in `lp_store` (our own stores, also when a loop is cleared); never while recording, never without a voice.
- **Once instead of twice:** `sv_once` at `0x13CEF0` leaves the FAT out of Roland's store of a looper take; `lp_layer_done` stores it right after (also when it gives up, `ld_fail`).
- Memory: Roland's file code works in 0x5D0000-0x5FFFFF here, the voices in 0x440000-0x4BFFFF, pad cues from 0x4C0000.
- Model: no block late with 1000 to 3000 instructions per ms, stereo and mono, 0.8 and 1.5 KB/ms; longest wait 0.13 s (was 2.9 s). One store takes 30-55 % longer because of the reads, but there is only one.
- Test: `tools/test_loop_save.py` (also without the hooks: then it has to stutter; and a card formatted by Roland's code: the same bytes on the card, the same free blocks with 196 reads in between).
- To check on a unit: is the stutter gone, and how long until a new loop comes in.

## External SCSI drives, SP808-OP1 (1.05, read in the code 2026-12-31, never tried)
- Drive table: entry 0 = internal, 1 + ID for SCSI (0x40F426, 36 bytes each). `0x124140` starts the SCSI chip (0x800000), `0x106438` goes through the IDs, the SP itself is ID 7 (0x43B3F0).
- `0x124294` mounts an ID only if INQUIRY says device type 0 **and** vendor "IOMEGA  " / "iomega  " **and** the model starts with "ZIP" (kind 1 in 0x426C66). Other IOMEGA models get kind 2 / 3 (their own commands) but are not mounted. `0x106438` wants 512-byte sectors (0x426C46). The removable bit (0x426C1E bit 7) only matters for the eject command (0x124588).
- Size comes from READ CAPACITY (0x124B1C -> 0x426C26). No 100 MB check at the mount; up to 4 partitions per drive; `0x106B70` works out a geometry up to 1024 x 255 x 64. `0x106D94` (whole-disk copy) refuses with 0x8020 unless internal and external have the same number of sectors.
- Playing and recording use the internal drive only (0x104756 / 0x104856 -> boot ROM IDE). Our patches don't touch 0x124000-0x126000; the card build's FORMAT change (1 GB partitions) is in shared code.

- **On the unit, v2.23 -> v2.44 over Wi-Fi with AUTO (2027-01-01, SP-808EX):** it starts normally, version word 04DC, a song open, same tempo as before. 260 blocks in about 130 s, 32 sent again.
  The first try wrote nothing: a logger on the PC shared the status window the sender listens to, so the sender gave up. The receiver had saved the song, waited, stopped with error 3, and v2.23 stayed as it was.
  After the start: 0x43DFEC = 80, 0x43DFEE = 0000, 0x43C880 empty (12 zero bytes), 0x43BF00 = 01. READY / TAKEN alternate, and page, titles and number of settings are right on the home and SYSTEM pages.
  Not tried yet: whether a song with unsaved changes survives AUTO, a value set by touch, loops that play while a take is stored.

## v2.45: starts without the disk, and a pulled card is noticed (2027-01-01, emulator only)
- **Start:** `boot_disk` at `0x11F0E6` in place of `0x10570C` leaves what that leaves without a drive (state 0x40F937 = 0), sets `DLATE` (0x43C8DA) = 1 and never talks to the drive. `late_open` (MPC, LOOP, CARD; `late_key` for the key groups 1, 2, 3; `smsg_go` when a stock page asks for a disk)
  starts the watch of v2.21 at once (8 looks) or, when the drive is known, the card question of v2.20 (`SW_IN`). DLATE bit 1 = nothing found: only CARD looks again. The version check for SP808.PRG (0x14865C) is in the load screen (0x147F12), so it comes with the first load.
- **Animation:** the key matrix is read as the boot ROM does it (0xE00040 long, 0xE00044 long, ports 0xFFFF54 / 0xFFFF5F inverted; 1 = pressed; codes 0x16414C, 80 words) every 10 ms. Down in the first 0.3 s = held at power-on (`BOOTHELD`): no skip, and `boot_disk` goes to 0x10570C.
- **The boot ROM's fault behind the freezes:** a failed stream read / write (A8 / AA) raises the drive's interrupt; the handler (0xB44) asks for the sense data (0x2670) **inside the interrupt** with IRQ2 off, waits FFFF0h rounds (0x20FA) for an interrupt that cannot come, and leaves DISK_CMD (0x401000) = A0 for good.
  The next `0x106142` waits 15 s and starts the drive again, which takes the drive's "medium changed" away: then Roland's code writes to the new card. `tools/test_pull.py` has this as its control case.
- **`cp_isr`** at the boot ROM's jump table entry 0x400048 (IRQ2, vector 18; BOOTRAM.BIN has an 8-byte header, so it is at 0x50 in the file): ends failed stream commands itself. Sense key = upper half of the error register (0x600002): 2 or 6 = the card is gone / changed (`CPBAD`), others are counted (`CPERR`). Everything else goes to 0xB44.
- **`cp_read` / `cp_write`** at 0x4003A8 / AC: with CPBAD or 3 errors they return error 2, nothing goes to the drive. 3 errors = pads off, the drive is asked every 256 ms for 7 s (a ZuluIDE looks at its SD card every 5 s). INIT / EJECT (0x400380 / 98) switch the watch off, so Roland's disk copy works as before.
- **`cp_main`** at 0x11F154 calls Roland's check 0x1060C6; its question to the drive (0x10611C) goes through `cp_poll`: media status, its sense answer in 0x5C0000 (block 48 of the sample cache, kept if the ROM did not write there), then READ CAPACITY, because a ZuluIDE without a card answers the media status as if all was fine.
- **Plain card:** status 7F / FF / 0 for 4 looks of 50 ms. Or its power-on registers 1 1 0 0: only if our marks (55h) were seen to stay on this adapter before, and the drive register has no LBA bit (our own reads leave it). The vectors stay with `cf_patch`. An empty adapter is not asked by Roland's check any more (it waits 5 s).
- **`cp_gone`:** take dropped, looper empty, pads off, `sw_shut` without leaving the page, then `SW_IN` / `SW_PLAIN` on any page (`CPOUT`). The card is opened when KACTIVE, MSTATE and LRUN are 0.
- Messages 12 LOADING DISK, 13 PUT A DISK IN, 14 DISK IS OUT. Drawn in `d_flush`. The LOOP page and its TRACE pages had their own end and never showed 4-14 (also BANK / SONG messages of older versions): they end in `d_flush` now, and PLAY, STOP and a looper tap close the message. `tools/test_pull.py` compares the picture on every page. Wi-Fi update: AUTO counts down without a disk when DLATE = 1. RAM 0x43C8DA-0x43C8FF.
- To check on a unit: how long the first load takes, whether a pull with the ZuluIDE is clean while pads and loops play, a different card, HOLD at power-on.

## v2.46: pads on the left output only (2027-01-01, emulator only; the cause was read on a real SP-808EX)

- Symptom on a real unit: pads play on the left output only, tracks on both. Cause: the song. The strips are 18 bytes each from `0x426DDE` (A, B, C, D, MIC/LINE, pads, master), in `VSNGnnnn.VS2` from 0x6E: +2 fader raw, +4 level, **+5 pan**, +7 AUX send, +9 FX send, +10 EQ.
- The pads' strip (`0x426E38`) had pan 0, +6 0, +7 0, +9 0. In a normal song: 0x40, 0, 0, 0x50. Two songs of the same owner have it, one from 2024. What wrote it first is not known.
- Way of the value: pad starts on channel n -> `0x135806(5, 0x1000)` -> `0x13593E` -> `0x120790(n, level, strip pan)` -> mixer `0x422018 + 0x2A * n`, index 11 / 12.
- Where it can be set by hand: Roland's mix page (screen 0x2B, SHIFT + CLEAR), row 15, 0 to 127. The pads' own page (screen 0x27) only goes down to 1.
- Fix: `0x1357CC` sends all seven strips to the mixer after a song load (`0x1436EE`, `0x13B05E`). Its `mov.w #1FFF,e4` at `0x1357D0` is now `jsr pads_mid`: pan 0 and FX 0 -> pan 64. The song on the disk changes only when it is saved.
- Test: `tools/test_padpan.py` runs Roland's two routines for real.

## v2.47: Roland's effects: which one is on, how to load one (2027-01-02, emulator only)

- **Two buffers of 0x100 bytes:** `0x42225E` = the effect patch, `0x42235E` = FILTER & ISOLATOR. Word +0 = algorithm (0-19), +2 = name, 10 letters. **Word `0x426FEC`: 0 = the effect patch is on, 1 = FILTER / ISOLATOR** (`0x426FE8` points to
  the buffer). `0x426DD0` bit 6: 0 FILTER, 1 ISOLATOR; its bit 7 also means "use the FX LOCATION setting", ROUTING and MFX set it too, so it does not tell which one is on. `0x426DD4` word = patch number, `0x426D98` bit 1 = effect on.
- **Patches:** 1-99 presets (pointers at `0x1576BC` + 4 n), 101-199 the user's, in flash at `0x1F0000` + 0x100 (n - 100); the place of number 100 keeps the FILTER & ISOLATOR settings. Nothing is read from the disk.
- **Load one:** `0x12DB48`(r0l = 1-99, 101-199, 200 FILTER, 201 ISOLATOR). Roland calls it for a **program change on MIDI channel 11** (`0x134FB4`): CC 0 = 0, then program n - 1 = preset n; CC 0 = 64, then program n - 101 = user patch n;
  program 99 / 100 = FILTER / ISOLATOR (these also set the patch number back to 1). The bank is forgotten after each program change. Run in the emulator for presets and FILTER / ISOLATOR.
- **Keys:** SHIFT + C2 = effect <-> FILTER / ISOLATOR (`0x12EC0C`), C2 = FILTER <-> ISOLATOR or the effect's other settings, C0 = its page (screens 61-64, table at `0x163414`, 28 bytes each), C3 = on / off, SHIFT + C3 = load again what was saved, SHIFT + C0 = screen 5A.
- **While it loads** (`0x1081D6`): both inputs of the effect muted, 20 ms of waiting (the song is fed meanwhile), the program only if the algorithm changed, the delay memory cleared, the settings. Roland loads a patch twice.
- **Algorithms:** blocks per algorithm at `0x15D4BA` (8 bytes: how many, which), names at `0x15D55A` (24 bytes each). 2 = compressor, enhancer, EQ, noise suppressor; 4 = tape echo.
- **Fixed:** MFX off and the tuner's exit loaded `0x42235E` whatever was on. `fx_stock` picks by `0x426FEC`. MFX off gives back only bit 7 of `0x426DD0`, so a FILTER / ISOLATOR switch made meanwhile stays.
- **Open:** Roland writes 0 and then 100 to group 5 index 11 when a recording starts or ends; that only changes the byte `0x422101`, which FX RETURN shows. So the row can show 100 while the sound has the old value, until it is moved.
- Test: `tools/test_fxback.py`.

## v2.48: Roland's metronome as count-in and click (2027-01-02, emulator only)

- **The sound:** DSP1's fixed 58 words (`0x1528C1`). Words 0 and 1 are two constants, each into a two-pole filter that rings when the constant jumps. `0x120404` = the higher click (about 2 kHz), `0x120430` = the lower one (1.4 kHz); both are down to a tenth after 15 ms. Each call flips its constant (`0x42212A` / `0x42212C`: which way) with one `0x1089C6` write.
- **Levels:** mixer group 7 index 10 / 11 -> words 0x17 / 0x18. `0x142D38` sets both from `0x43B3DE` (System > Metro.Level, 0-100) x 0.7. `0x43B3DD` = Metro. on / off / internal / MIDI, `0x43B3E6-EA` = the notes for MIDI.
- **Where it goes:** DSP1 `g[78]` -> DSP0 word 0x25D `g[79]` -> added at 0x260 / 0x262, after the master level, into the four master outputs only. Not on the REC bus, so a take never has it. KEYS, MFX, VOICE and the tuner keep those 58 words, so it works with them too.
- **Count-in:** `cnt_go` -> `cnt_tick` every idle pass: four clicks (it waits for the exact ms in the last 12), then `lp_take` 150 ms before the "1". `cnt_lead` runs when Roland has armed the take: LLEAD = units from there to the "1", and REC_T0 = the "1", so the display, the bars and the taps count from it. `lp_layer_done` cuts LLEAD off the front; the blend uses what was there.
- Roland sets "waiting for the signal" (`SIG_WAIT_LO` bit 2) for a moment on every take; `rec_idle` restarts the clock while it is set. A counted take clears it, as an overdub does.
- COUNT+REC: `rec_click`; the page is drawn right after a click and never in the 60 ms before one.
- **The fifth slider:** ADC 4 (`0x426CC2`) moves strip 4 (MIC/LINE) or 5 (pads), song byte `0x426D98` bit 2, `0x1364D2` = switch without a jump (SHIFT + SCRUB, key 0x1A1). `sld_tick`: a move of 3 or more = message 15 / 16 for 1.5 s.
- RAM: `0x43CA3B-0x43CA77`. Test: `tools/test_click.py`.
- **To check on a unit:** is the loop really on the "1" (the time between Roland's "armed" and the first recorded sample is not known; TOP uses the same point), Metro.Level at 0 = no click.

## v2.49: effect files, .RFX (2027-01-02, emulator only)

- **Where:** `tools/rfx.py` = text -> file, its checker and a preview; `tools/fxfile.py` = the OS side, hooked into the ENGINE row (MON 3-18 = the n-th file). The user's rule: nothing may show without a file. The glass keeps OFF / MFX / VOICE (its table says 2 as the highest).
- **Reading:** straight from the root directory of the open volume (`0x40F426` +22 / +28, as the card check of v2.22), not with Roland's open (`0x10BDA8` -> `0x10A670`, block read `0x104640`, close `0x10AAC2`; that is how `0x127544` reads SP808.PRG). A file is at most 2608 bytes, so one cluster (64 sectors) always holds it. Buffers: `0x5E0000` directory, `0x5E4000` file, `0x5E5000` the program.
- **Only while nothing plays or records** (MSTATE, LRUN, KACTIVE, `0xFFF0D8`).
- **The program:** 6 words in, the file's with its cells moved from 0x10 to 0x20, 6 words out; the first two of those are SLOT 1 LEVEL. Input i[12] / i[18], output i[13] / i[19] of Roland's 58 fixed words, which fade it in over about 256 samples. Words 0xF1-0xFF stay empty (the loader puts a jump to 0xF1 at 0x2F2).
- KEYS and the tuner overwrite it. It is not read again by itself: ENGINE goes to OFF and Roland's effect comes back (`ff_off`).
- **Trap in `mfxdsp.schedule`:** a multiply with an upper half of 0 and no name counts as an empty word, and its pair can be moved in front of the line it belongs to (0.001 in one of the examples gave an output wrong by 0.66). `rfx.py` gives each of them a name. MFX and VOICE have no such pair.
- RAM: `0x43CE10-0x43CE30`. Test: `tools/test_rfx.py` (menu, sound, 440 broken files: the same verdict as the PC tool).
- **To check on a unit:** the sound, a click when it is switched, and the time the directory takes on a Zip drive.

### v2.50 (2027-01-02, emulator only)

- **Empty cells:** IRAM cells move on by one each sample and keep their values over a program load, so a new file started with the last effect's numbers. LIMIT was off by 0.12 and OCTUP by 0.48 when loaded after others. Now `ff_load` first loads a program of two words (A = 0, A -> i[20]) from `0x5E6000` for 10 ms (441 samples, 176 cells), then the file.
- MFX and VOICE are loaded as before, without that step.
- **Overflow:** the accumulators have 30 bits = 64 x full scale and wrap round. A file made with `rfx.py` stays under 60 x. `check()` and the OS do not test this: a hand-made file can still wrap, which is loud and nothing worse.
- `test_rfx.py` runs every file in `rfx/` through the whole DSP program, one after the other.
