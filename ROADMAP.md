# Rosetta for the SP-808: where it is going

Goal (yuyoi): as complete as Rosetta on the Akai S2000, but built around what an SP-808 is good at: **looping, sampling and playing with effects.**

One OS, two ways to use it. **Legacy** = the stock screen and buttons. **[Neo](https://github.com/yuyoi/sp-808-rosetta-neo)** = the same OS plus a colour touch screen and Wi-Fi.
Every feature has to work with the stock buttons first. Neo then gives it a bigger, faster page.

Marks: `[x]` works on a real SP-808, `[e]` built and tested in the emulator, `[ ]` not built.

## 1. A real looper
- [x] Loop 1: record, close, play
- [e] Overdub that ends by itself after one loop
- [x] A new layer records only the input, not the loops that play (v2.35)
- [x] A new loop after a clear has no old sound in it (v2.37)
- [x] Endless: with 4 loops the next tap mixes them and the input into loop 1 (v2.38)
- [x] No click where a loop or a mix starts again (v2.42)
- [e] Starts without the disk, and a card can simply be pulled (v2.45)
- [e] Pads panned hard left by an old song go to the middle (v2.46)
- [e] The MIC/LINE slider says what it moves, ROUTING switches it (v2.48)
- [e] ROUTING: FX RETURN moves the effect's real return, ESP RETURN for the Neo boards (v2.47)
- [e] The other loops don't stutter when a recording ends (v2.44; heard on a real unit up to v2.42)
- [ ] **Open:** a loop recorded with TOP was silent for its first 1.5 s, once (real unit, v2.39)
- [x] PLAY: all loops sound from the start (v2.41)
- [ ] Muted loops come back by themselves on a real unit (v2.36 sends the mute again and shows the voices, cause open; they stayed muted in a tester's session with v2.37)
- [e] PLAY / STOP keys, STATUS A-D mute a loop while it keeps its place, EXIT goes home while the loops play (v2.12)
- [e] A new loop is heard about 0.3 s after its take ends, in time; loop 1 keeps the time of the closing tap (v2.28)
- [ ] Loop 1 with no gap at all after the closing tap (needs timing on the unit)
- [e] Faders A-D = levels of loops 1-4 (v2.12)
- [e] Redo after undo (v2.27)
- [ ] Replace one loop
- [e] Overdub decay (v2.26): 0 % = off, 10 % = every overdub turns the loops under it down to 0.9 x their level, 20 % = 0.8 x, and so on (lvk's request)
- [ ] Endless overdub: record round after round without a new tap, the oldest loop makes room (with the decay = the long fading loops of the big loopers)
- [ ] Loops of 2x and 4x the length
- [ ] Bounce with fewer than 4 loops (with 4 it is the mix of v2.38)
- [x] A new layer waits for the start of loop 1 before it records (v2.39, UP on the LOOP page; a tester's idea)
- [ ] Four sounds per layer: pads 1 / 5 / 9 / 13 for loop 1, 2 / 6 / 10 / 14 for loop 2 and so on, swapped while the loop plays (a tester's idea)
- [ ] Four sets of loops: after loop 4 the next recording starts a new set on pads 5-8, then 9-12 and 13-16, with nothing mixed in and the old set silent from the start; LEFT / RIGHT picks the set that plays (a tester's idea; a second looper mode next to the mix, undo / redo need another place then)
- [e] Loop length in whole bars: BPM + 1 to 8 bars in LOOP SETUP (v2.40, lvk's idea)
- [e] Count-in and click for loop 1 (v2.48)
- [ ] Tempo from the loop, other time signatures
- [ ] Each control assignable, footswitch included

## 2. Effects as an instrument
- [x] MFX slot 1: filter, delay, mod
- [e] Three slots in a row, drive, chorus, flanger, phaser, vocoder, narrator
- [ ] Hold a pad = effect on, let go = off
- [ ] An effect printed into one loop while it records
- [ ] Stock effects always come back after KEYS
- [e] A slow CF / SD card no longer leaves old card content in a take (v2.31, card builds); LAB > CARD WRITES counts it. A read that never arrives no longer plays half a second of an older take (v2.33), LAB > CARD READS. Every recorded block is compared with the card and written again if needed (v2.34), LAB > CARD CHECK. To do: the same for EX; click when a fourth loop starts by its pad
- [e] Guitar tuner page (v2.25; on hardware v2.25-v2.29 said NO DSP READBACK; v2.30 sends the number as a level meter: that works on hardware, but it hears no string; v2.32 shows input and tuner level): string letter over a centre mark, left = flat, right = sharp, outputs muted while it is open (tester's request; later maybe as an effect in Roland's EX OS, if there is room)

## 3. Sampling
- [x] MPC page: record to a pad, 4 record modes
- [x] KEYS: one sound over 16 pads and MIDI
- [ ] Resample: what you hear goes to a pad
- [ ] Chop a take over the pads

## 4. Settings that stay
- [ ] Rosetta settings kept after power-off

## 5. Neo pages
- [x] Live picture, pads over Wi-Fi, tracks A and B over Wi-Fi
- [e] The OS knows that the screen is there: every setting of the open page with name, value and limits, set by touch (OS side v2.43; the screen side is being built)
- [ ] Live values from the OS to the screen: tempo, loops, meters, mutes
- [ ] Looper page: four big loops with position, mute and level
- [ ] Effects page: XY pad
- [ ] Samples in and out over Wi-Fi
