<p align="center"><a href="https://yuyoi.github.io/"><img src="https://yuyoi.github.io/img/rosetta-os-banner.png" width="100%" alt="Rosetta OS, new firmware for old gear: pixel art of the Hex Girl in a dragon hoodie"></a></p>

<p align="center"><img src="assets/roland_chan_boot.gif" width="560" alt="Roland-chan boot animation"></p>

<p align="center"><a href="https://discord.gg/R3CQkFdRtf"><img src="https://img.shields.io/badge/Discord-join%20the%20server-5865F2?logo=discord&logoColor=white" alt="Join the Discord"></a> <a href="https://www.facebook.com/profile.php?id=61598448387037"><img src="https://img.shields.io/badge/Facebook-follow%20Rosetta%20OS-0866FF?logo=facebook&logoColor=white" alt="Follow Rosetta OS on Facebook"></a></p>

# SP-808 Rosetta Legacy OS

Custom firmware for the Roland SP-808 / SP-808EX: an MPC-style sampler, an 8-voice keyboard sampler and synth, a looper, new menus, and
SD / CF cards instead of the Zip drive. **It runs on real hardware**, and it is still work in progress.

**Newest: v2.49** (January 2027, emulator only so far): the same as v2.48, and it can load [effect files](RFX.md) if you put some on the disk.

**v2.48** (January 2027, starts and runs on a real SP-808EX; the count-in has not been tried there yet): **a count-in and a click for the looper.**
- ENTER on the LOOP page > **CLICK**: OFF, COUNT IN or COUNT+REC. COUNT IN gives you four clicks, and loop 1 starts exactly on the "1". COUNT+REC keeps clicking while loop 1 records. The tempo is the BPM row.
- It is Roland's own metronome. It only goes to MASTER OUT and PHONES, never into the recording. Use headphones with a mic.
- **The slider next to the track faders** moves MIC/LINE or the pads. Now the screen says which one when you move it, and ROUTING > MIC SLIDER MOVES switches it.
- LAB > LED SHOW: UP = running light, UP again = every light on.

**v2.47** (January 2027, emulator only so far): **your effect is still there after MFX or the tuner.**
- After MFX off, or after the tuner, the OS always loaded Roland's filter back, also when one of Roland's effects was on. Now it loads back what was on.
- **ROUTING > FX RETURN** did nothing for Roland's effects. Now it sets how loud the SEND/RETURN effect comes back.
- New row **ROUTING > LEVELS > ESP RETURN**: only for an SP with the [Neo](https://github.com/yuyoi/sp-808-rosetta-neo) boards inside, the volume of the effects that run there.

**v2.46** (January 2027, emulator only so far): **pads that only play on the left output are put in the middle.**
- Some songs are saved with the pads' own pan at 0, which is hard left, while the tracks are in the middle. Found on a real SP-808EX, in a song from 2024. From v2.46 on such a song plays its pads in the middle when it is loaded.
- It only does that when the pads' pan **and** their effect send are both 0. Any other pan stays as you set it.
- Older version, or you want to set it yourself: SHIFT + CLEAR opens Roland's mix page with the pan of the pads. Save the song after.

**v2.45** (January 2027, emulator only so far): **it starts without waiting for the disk, and you can just pull the card.**
- **Start:** straight to the home menu. The disk is loaded when you open CARD, MPC or LOOP, or hit a pad. Any key skips the start animation.
- **Pulling the card:** the sounds from it stop, the page stays, the next card you put in is loaded by itself. Nothing is ever written to a card that is not the one you had open. **What you had not saved is gone**, also when the same card comes back.
- More: [Start and cards](#start-and-cards-v245).

**v2.44** (January 2027, starts and runs on a real SP-808EX; the fix itself has not been heard there yet): **the loops keep playing cleanly while a take is saved.** On a real SP the other loops stuttered each time a recording ended.
Now they get their sound from the card during the save, too, and the new loop comes in sooner.

<details><summary><b>v2.38 to v2.43</b>: loops without a click, loop 1 by BPM and bars, start at the top, the mix after loop 4, ready for a touch screen</summary>

**v2.43** (the page table is alive on a real SP-808EX; setting a value by touch is not tried there yet): **the OS knows a touch screen is there**, and hands it every setting of the open page ([Neo](https://github.com/yuyoi/sp-808-rosetta-neo)).
Without a screen nothing changes.

**v2.42** (works on a real SP-808): **no more click where a loop starts again.** A loop used to be cut hard at its end, and on a real SP you could hear that every round.
Now its last 12 milliseconds are blended into the sound from just before its start, so it runs on through the jump. This happens by itself for every loop and every mix.

**v2.41** (works on a real SP-808): **PLAY starts all loops together.** With TOP on, v2.39 brought back only one more loop per round after STOP and PLAY (found on a real SP).

**v2.40** (emulator only so far): **loop 1 by BPM and bars.** ENTER on the LOOP page opens LOOP SETUP. Pick a tempo and 1 to 8 bars, and loop 1 ends by itself at exactly
that length. Off by default. More: [Loop 1 by BPM and bars](#loop-1-by-bpm-and-bars-v240).

**v2.39** (tried on a real SP-808: it works, the loops had a small click there, see v2.42): **press early, record from the top.** UP on the LOOP page switches TOP on: a tap for loop 2, 3, 4 or the mix then waits until loop 1 is
back at its start, so you have time to get ready. Off by default. More: [Start at the top](#start-at-the-top-v239).

**v2.38** (tried on a real SP-808: the mix and its undo work): **the looper goes on after loop 4.** Tap 1 to 4 records loops 1 to 4 as before. The next tap records one round of
everything you hear plus what you play, and that becomes the new loop 1. The other three places are free again, as often as you like. Undo (LEFT) brings the four loops back. More: [The mix after loop 4](#the-mix-after-loop-4-v238).

</details>

- **v2.37 works on a real SP-808** (tester, CF / SD build): new loops after a clear have no old sound in them any more, and muted loops stay muted.
- **Still have an older version?** Update before you record anything important on a CF / SD card: up to v2.33 a recording can have half a second of very loud noise in it, up to v2.36 a new loop can have old sound in it.
  With v2.17 to v2.22, save your song yourself before you start the update.
- **Not working yet:** the guitar tuner hears no string on a real unit.
- What each version changed: [CHANGELOG.md](CHANGELOG.md).

**New**
- **SD and CF cards work instead of the Zip drive**, on hardware. CF works with Roland's own OS too. How to: [CF cards](#cf-cards-no-zip-needed).
- **Up to four 1 GB partitions** (LAB > PARTITIONS), about 16.5 hours of samples on a 4 GB card. Works on hardware.
- **WAVs from the PC onto the pads:** [SP-808 Disk Studio](https://github.com/yuyoi/sp-808-disk-studio). Works on hardware.

**Two versions:**
- **Legacy (this page):** the OS for a stock SP-808 with its stock screen. No soldering.
- **[Neo](https://github.com/yuyoi/sp-808-rosetta-neo):** the same OS plus a colour touch screen, Wi-Fi and separate track outputs, with two ESP32-S3 boards inside the unit.
  Idea and hardware design by yuyoi. Early days, one unit exists: a real SP-808EX with both boards and the colour touch screen inside. The picture, touch, pads and three track outputs over Wi-Fi run there,
  and so do effects on the second board (reverb, delay, chorus, tape echo and more; so far only the reverb on the input was judged by ear). Its page is made for v2.48.

> **Keep a copy of your songs.** If your unit suddenly asks to format a card that worked, don't: copy the card first. Formatting erases it.

Questions, hardware reports and ideas: **[Discord](https://discord.gg/R3CQkFdRtf)**. Want to work on it? Start with [Use](#use), `NOTES.md` and
`tools/build_v10.py`. The code is working-state: one patch script per version, long notes.

Goal: turn the Roland SP-808 Groove Sampler into a **guitar looper / MPC-style sampler**. The groove/song UI comes
out, the sampler stays, and three modes get their own buttons: **MPC** (pad sampling), **Looper** (layers, overdub,
footswitch + MIDI) and **Keyboard** (one sound pitched across the 16 pads and a MIDI keyboard). Stretch goal: Doom.

Part of the Rosetta family, after [Rosetta ROM](https://github.com/yuyoi/Rompler-RosettaRom) (D-110 sample swap and OS mod).

## What works

- **Decode Roland's update** (`SP808v1050.zip`, 8 SMF files of SysEx) into the plain OS image: 7-bit packed data,
  no compression, no encryption. `decode_upd.py` is bit-exact.
- **Install from disk:** the OS updates itself from `SP808.PRG` on a FAT12/16 Zip disk. The only checks are a magic
  byte, a tag and a header copy, **no checksum**. `fat_add.py` puts the file on a Zip / ZuluIDE disk image.
- **Reverse-engineered H8S OS:** homemade disassembler, xref builder and a small label assembler. UI engine (screen
  table, key groups), LCD/boot-ROM API, buttons, faders, knobs, D-Beam and footswitch ADC channels are mapped in the docs.
- **Roland-chan boot animation** (replaces the S-P-8-0-8 slide and the second Groove Sampler splash): she slides up,
  blinks, smiles, then "JSW OS" and "ROSETTA" type in.
- **Own home menu** (SAMPLE = MPC, SONG = Looper, SYSTEM = Keyboard, SHIFT+SYSTEM = stock system menu). The VALUE
  dial and the cursor keys both work in it.
- **MPC mode** (MPC page: Pad / Rec / Start):
  - **CLASSIC (default), like a real MPC:** hit a pad to select it (the page shows its number and whether it's used),
    then ENTER, SAMPLE or PAD SAMPLING records into it.
  - Any pad stops the take.
  - On the result screen: ENTER keeps the take, another pad moves it there (the selected pad goes back to how it was).
  - Other modes: NEXT FREE (first empty pad), TAP / HOLD (SHIFT+pad records into that pad). Start INSTANT or WAIT
    SIGNAL.
- **KEYS mode (v1.72, works on hardware):** hit any pad from any bank (PAD BANK or the dial picks the bank) and it is
  captured into the FX DSP's delay RAM, then played pitched across the 16 pads and a MIDI keyboard:
  - 8 voices of our own DSP1 program **plus** the 4 stock disk voices: pads and tracks keep playing through KEYS.
  - Live pitch per note: each voice reads the RAM with its own fractional phase and interpolates (`keysdsp.py`).
  - MIDI keyboard C2-C7 (C4 = pad 8), velocity, release on the dial, SHIFT+EXIT or PAD BANK = pick another sample.
  - **S-EDIT** page: resonant low-pass (knob A cutoff, B resonance), attack (knob C), release, reverse, loop
    (sustain while held, crossfaded voice handoff), THRU on/off.
  - The 7-segment line shows **POLY n**, the voices sounding right now.
- **DDS-DSP page (v1.8-v1.81, works on hardware):** every KEYS voice also runs its own oscillators in the DSP, mixed
  with the sample, each with its own level: SAMPLE, SAW, SQUARE + WIDTH (pulse width), TRI, SAW2 (a second saw,
  DETUNE in 1/16 semitones), OCT. SAMPLE 0 =
  pure synth, notes hold while the key is held. The oscillator is a raw 24-bit phase (DDS); pulse and triangle are
  shaped from it with saturation and abs, all in the same DSP instructions per voice.
- **Built and emulator-tested (v1.9-v1.97); the menus and LAB pages are confirmed on the unit (v1.95-v1.96),
  the rest waits for the hardware test:**
  - Every text page in a **Classic Mac** style: window, pinstriped title, scrolling list, ENTER = a full-screen
    submode menu with full names.
  - **DDS-DSP** tabs: OSCILLATORS, SAMPLE ATTACK (LA: the sample's attack, then the oscillators), ENVELOPES (decay,
    sustain, filter envelope), MODULATION (LFO: vibrato, tremolo, filter, 4 waves, delay), ARPEGGIATOR (up / down /
    up+down / random, 60-240 BPM, gate, 1-3 octaves), VOICE MODE (poly, mono with glide, unison).
  - **ROUTING** tile: Roland's own mixer with presets (DRY, INPUT FX, LOOP FX, MASTER FX, REC FX), the 16 FX
    locations, levels, pans, FX / AUX sends.
  - **MFX** tile: the three FX insert slots DSP0 has (Roland uses one), each placeable at 14 mix points, with knobs /
    D-Beam / footswitch mapping. Each slot picks an effect (v1.97): **FILTER** (LP / BP / HP, cutoff, resonance),
    **DRIVE** (gain, tone, bit / rate crush), **DELAY** (up to 1.48 s, feedback, mix; slots on DELAY share the delay
    RAM), **MOD** (tremolo, auto-pan, ring). The knobs can drive any slot's params. Tested in the emulator, waiting
    for ears on the unit.
  - **LAB** tile (hidden hardware): live bars of all 14 analog inputs, any button's factory name, a light show over
    all 65 LEDs, the 184 unused bits of the 7-segment line (checked on the unit: no hidden icons), the input meter on the pads.
  - KEYS lights the pads of the notes that sound.

## State in one look

| part | state |
|---|---|
| decode Roland's update, build, install from disk, recovery | works on hardware |
| Roland-chan boot, home menu, MPC page, record / take-done screens, 7-seg ticker (v0.8) | works on hardware |
| KEYS: 8 + 4 voices, MIDI keyboard, velocity, S-EDIT filter / attack / release / reverse / loop, PAD BANK (v1.72) | works on hardware |
| DDS-DSP: saw / pulse + PW / triangle / detuned unison per voice, layered with the sample (v1.81) | works on hardware |
| SD / CF cards, up to four 1 GB partitions (v2.09-v2.11) | works on hardware |
| looper: pad layers, overdub, PLAY / STOP keys, STATUS A-D = mute, faders A-D = loop levels, undo, clear | works on hardware, 4 loops and mute with v2.37 (not tried yet: faders, 32 kHz); the mix after loop 4 and TOP work with v2.39, no click and PLAY starts all loops together with v2.42; the other loops stuttered when a recording ended, v2.44 should fix that (emulator only); once a loop had a silent start: open |
| DDS-DSP tabs LA / ENV, Classic Mac menus, looper stopgap keys (v1.9) | emulator-tested, not on hw yet |
| ROUTING (Roland's mixer + FX location, presets), LAB (live ADC bars, buttons, LED show), MFX (3 FX insert slots, engine, controls), held keys on the pad LEDs (v1.91) | emulator-tested; menus, LAB BUTTONS / LED SHOW / LCD ICONS / PAD VU and MFX slot select work on hardware (v1.96) |
| MFX effects per slot: FILTER / DRIVE + CRUSH / DELAY / MOD (v1.97) | slot 1 FILTER / DELAY / MOD **work on hardware**; slots 2 / 3 were silent, fixed in v2.01, emulator-tested |
| KEYS synth only: SAMPLE 0 plays at once, no source pad (v1.98) | emulator-tested, not on hw yet |
| H8S disassembler / xref / assembler / emulator, ESP2 DSP decoder and simulator | work, used for all of the above |

Open points for whoever picks it up:
- **Looper engine:** the song engine has no loop/cycle play at all. Pads loop seamlessly, so layers = looping pads
  (stock sampling stops all pads; that call is hooked out). Notes: `LOOPER_DESIGN.md`.
- **KEYS:** one rare hang seen once after fast chords (gone after that). Stock FX stay silent after KEYS until an FX is
  loaded again. Samples up to ~1.4 s. Resampling the keys' output isn't done.
- Voices: DSP0 (the voice engine) is full, so the 4 disk voices stay 4; extra voices live in **DSP1, the effects
  core** (Roland/Toshiba ESP2, instruction set public since The Usual Suspects' JP-8000 work). Its 128K-word
  delay RAM is ~3 s of audio: short samples only.
- Recording into a used pad skips the stock "Overwrite?", so the old wave may be orphaned (stock CLEANUP DISK).
- LCD width: 132 or 136 px (the stock logo is centred on 136).

## Use

You must supply Roland's **own update file** (`SP808v1050.zip`, SP-808 OS v1.05). It is Roland's copyrighted code
and is not in this repo.

<p align="center"><img src="assets/hexgirl_icon.png" width="96" alt="Rosetta Patcher icon"></p>

**Get the newest version (Windows):**
1. On this page: green **Code** button > **Download ZIP**. Unpack it.
2. Install [Python 3](https://www.python.org/downloads/) (tick "Add python.exe to PATH"), then type `pip install numpy pillow` in a command window.
3. Double-click `tools/Rosetta_Patcher.bat`. Pick your `SP808v1050.zip`, an output folder and, if you like, your Zip / ZuluIDE disk image.

**Don't use the old `RosettaPatcher.exe` from the Releases page.** It makes v1.99 or v2.00 from October 2026. On a CF / SD card those can put loud noise into recordings, and their loop times are off.
There is no newer exe yet.

It builds `SP808.PRG` and can put it straight into the image
(a `.bak` is made first, and the file is read back to check it). Command line:
`python -I tools/rosetta_patcher.py --upd SP808v1050.zip --out outdir [--img disk.img]`.
CF beta: add `--cf`, or `--stock --cf` with `SP808v1050.zip` or `SP808EXv1001.zip` for Roland's own OS + CF only
(the EX build is made for the SP-808EX; a tester also runs it on a normal SP-808. It calls itself 1.004, so coming from Rosetta hold HOLD at power-on). See [CF cards](#cf-cards-no-zip-needed).
**Change the card without switching off** (Roland's own OS + card support, not on hardware yet): System Edit Menu > "Change the Card?" saves the song, closes the card and waits.
Swap it, press YES, and the new one opens. No eject button needed. CF and SD adapters are not all made for a swap with the power on, so **try it with cards you have a copy of**.

### CF cards (no Zip needed)

A cheap IDE-to-CF adapter replaces the Zip drive and is faster than a ZuluIDE. The boot ROM already drives ATA cards; the OS only stalled on
two Zip-only commands, and `tools/cf_patch.py` skips them on a card (a Zip behaves as before).

- **SD adapter SD35VC0 (v2.09 and later): only use cards formatted in the SP-808.** The adapter gives out its own ID data after every power-on
  until sector 0 is written. When Rosetta sees exactly that fault, it writes the partition table back as the unit's own FORMAT makes it, so a
  card partitioned on a PC would lose its table. Other cards and Zip disks never get that write.
- **Partitions:** since v2.10 FORMAT makes partitions of 1 GB, four at most, about 4 h 28 min of samples each. LAB > PARTITIONS (v2.11) opens
  partition 2, 3 or 4: it asks to save the song, loads the other partition like a new disk, and makes the song files on an empty one. After
  power off the unit starts on partition 1. Roland's own OS with the CF option has the same as new rows at the end of the System Edit Menu
  (items 12-15 on the EX OS, works on a real SP-808; 11-14 on 1.05, tested in the emulator only). Cards you already have stay as they are until you format them.
- **Updates over Wi-Fi or MIDI, ASK or AUTO (v2.23, the countdown is emulator only so far):** LAB > UPDATE > OVER WI-FI. ASK = you press YES on the unit, as before. AUTO = the question counts
  down 10 seconds and then starts by itself; NO stops it. With no disk in, or with a protected song, it always asks; if the song can not be saved, it stops. **With AUTO on, anyone on the same Wi-Fi can put another OS on
  your unit:** the page has no password. So it is off by default, goes back to that at power-off, and only the unit's own buttons can change it.
### The mix after loop 4 (v2.38)

Tried on a real SP-808: the mix, undo and redo work. It had a small click at its beginning there; v2.42 should fix that (emulator only so far).

1. Record loops 1 to 4 as always, one tap each.
2. Tap again: all four go on, and the looper records them together with your playing for one round. The screen says MIX.
3. After that round you have one loop with everything in it. The next tap records loop 2 on top of it, and so on.

- **Undo (LEFT)** brings the four loops back, **RIGHT** goes to the mix again. That works until the next mix. The old samples stay on their pads until then, too.
- **A muted loop is not in the mix.** It stays a loop of its own (still muted) and moves up to place 2. With all four muted nothing is recorded.
- In the mix the loops can't be muted one by one any more, only the whole mix.
- With DEC (overdub decay) on, the older loops go into the mix that much quieter, every time.
- An effect in the REC position, or one whose return goes to REC, gets recorded onto the older loops again with every mix.
- If you tap in the first half second of the round (a second in mono), the mix take runs up to that much longer.
- EXIT or STOP during the mix take: nothing changes, the four loops are still there.

### Start at the top (v2.39)

A tester's idea. On a real SP-808 the recording starts at the top and every pad starts there, too.

In that test every loop had a small click at its start, each round. That was the hard cut between its end and its start; v2.42 blends the two, and on the same SP the click is gone.
**Still open:** once, one loop was silent for its first 1.5 seconds. It didn't happen again in the next test, and we don't know why it did.

1. On the LOOP page press **UP**. The screen shows TOP.
2. Tap whenever you like. The screen says WAIT, and nothing is recorded yet.
3. When loop 1 starts again, the new loop is recorded, for exactly one round. So every pad starts at the top of the loop, which also helps when you play the pads by hand.

- Changed your mind while it waits? Tap again.
- If the loops are stopped, the tap starts them, and the recording starts one round later.
- Loop 1 itself always starts right at the tap.
- UP again = off. It is off after power-on.

### Loop 1 by BPM and bars (v2.40)

Emulator only so far. lvk's idea: loops that fit a tempo, so they can run next to a drum machine or a song.

1. On the LOOP page press **ENTER**: LOOP SETUP. Up / down picks a row, the VALUE dial changes it.
2. Set LOOP 1 LENGTH to BARS, then BPM (40 to 240) and BARS (1 to 8, in 4/4). EXIT goes back.
3. Press PAD SAMPLING and play. The screen counts bars and beats (BAR 2.3/4), and the loop closes by itself after the last bar.

- Loops 2 to 4 and the mix always get the length of loop 1, as before.
- Want fewer bars? Tap while it records: the bar line nearest to your tap becomes the end.
- For a silent loop to play over, record loop 1 with nothing playing.
- Want to hear the tempo? Turn CLICK on (v2.48, below). The SP doesn't follow MIDI clock here.
- A new BPM counts for the next loop 1. Loops you already have don't change.

**CLICK** (v2.48) works with BARS and with TAP. A second tap, STOP or EXIT during the count takes it back. CLICK LEVEL is Roland's own setting, the same as Metro.Level in the SYSTEM menu.

LOOP SETUP also has START AT THE TOP, DECAY and TRACE (the numbers for a bug report; until v2.39 ENTER went through them). Everything is back to its default after power-on.

### More about the looper, the tuner and changing cards

- **New loops come in at once (v2.28; 4 loops play together on a tester's SP-808, but there is still a click about 2.5 s after starting another loop by its pad, being looked into):** loop 1 and every overdub start about 0.3 s after the take ends, from the middle, at the place where they belong. Before, a new loop stayed silent until its own
  start came round again, and loop 1 started late. With a slow disk it takes the next chance (0.7 or 1.5 s). Loops under 2 s still wait for their start.
- **Undo and redo (v2.27, emulator only so far):** on the LOOP page LEFT takes the last loop away, RIGHT brings it back at its own place, up to all four. A new overdub or leaving the page deletes the undone ones for good.
  The loops belong to the bank and song they were recorded in: anywhere else PLAY and overdub say OTHER BANK / SONG, and undo or clear only forget the loops and leave the pads alone.
- **Overdub decay (v2.26, emulator only so far):** turn the VALUE dial on the LOOP page, 0 to 90 %, shown as DEC. At 10 % every overdub plays the loops under it at 0.9 x their level from then on, at 20 % at 0.8 x, and so on
  round after round. 0 % = off, as at power-on. Playing without recording fades nothing, and undo brings the older loops back up. The samples themselves are not changed.
- **Guitar tuner (does not work on a real unit yet: v2.30 gets past NO DSP READBACK there but hears no string):** home menu > TUNER, play one string. It shows the note, the octave and the cents, with a marker on a scale: left = flat, right = sharp,
  in the middle with the letter inverted = in tune (within 3 cents). It hears what comes in at the MIC / LINE inputs, from about B0 (31 Hz) to A5. LEFT / RIGHT or the dial set A = 430 to 450.
  **MASTER and AUX OUT are silent while the page is open.** EXIT = back, and the effect you had is loaded again. A sound on KEYS has to be picked again after it.
- **Another card with the power on (v2.22 or newer; works on a real SP-808EX with a ZuluIDE and the same card, a different card is emulator only so far):** LAB > CARD > SWAP CARD = YES (v2.24: the CARD tile on the home menu opens that page). The unit asks to save the song (**leave the card in
  until it says TAKE THE CARD OUT**; if it is out, or another card is in, nothing is saved and it says SONG NOT SAVED. It cannot tell two identical copies of a card apart), closes the disk and says
  TAKE THE CARD OUT, then PUT THE NEW ONE IN. The new card opens by itself while the home menu is open: a ZuluIDE needs up to about 10 seconds to notice it, a
  real Zip drive about 3. With a CF or SD card on a plain adapter it says SWAP THE CARD NOW; an SD adapter that does not notice the new card needs SWAP CARD = YES
  once more. No card at hand: go on without a disk, and choose SWAP CARD later. A real Zip drive that was empty at power-on is opened the same way.
  **Up to v2.44: never pull a card without it.** The unit would go on writing the old song's data, and that would land on the next card. From v2.45 on it is only needed to save the song first.

### Start and cards (v2.45)
Tested in the emulator against models of a ZuluIDE, a real Zip drive and a plain CF card, not on a real unit yet.
- **The disk is loaded when it is needed:** the CARD tile, MPC, LOOP, a pad, PAD SAMPLING or PLAY on those pages and the home menu, or a page of Roland's that asks for a disk. LOADING DISK, then you are where you were. KEYS, MFX, ROUTING and the rest work without it.
- **No disk in:** PUT A DISK IN, and it is loaded when it comes. No drive at all: NO DISK, and it does not ask again until you open CARD.
- **Start animation:** full length, any key ends it. A key that is **held while you switch on** makes the unit start Roland's way, with the disk: HOLD = install the update from the disk, PAD SAMPLING = format. Keep it held until the animation is over.
- **Update from a disk:** "Update System?" now comes when the disk is loaded for the first time (open CARD), or right away with HOLD held at power-on.
- **A card is pulled while it is open:** DISK IS OUT. Pads, song and loops stop, a take that is running is dropped, KEYS and the effects go on. The next card is loaded by itself, but not while KEYS plays or you record.
  A CF card on a plain adapter is noticed in a fraction of a second. A ZuluIDE looks at its card only every 5 seconds, so it can take that long; sounds that read from the card stop earlier.
- **Want to keep the changes?** Save first, or use SWAP CARD: it asks.

1. **Card:** write an SP-808 disk image raw onto the CF card (Win32 Disk Imager / HDD Raw Copy, not a Windows
   format), or format it in the unit once the patch is in.
2. **Adapter:** a passive IDE-to-CF adapter in place of the Zip drive, card as **master**, 5 V connected. Reported by
   testers so far: StarTech 35BAYCF2IDE works; a near-identical board marked **CF-101** (made in Taiwan) works; the SD adapter **SD35VC0** (also written SD35VCO)
   works from v2.09 on, with cards formatted in the SP-808 (older versions ask to format after every power cycle); a board
   marked CF-IDE40 V.E0 did not work.
   **It must have the big 40-pin plug, and a power plug that fits the SP-808's white 4-pin one.** Small 44-pin laptop adapters (marked CF-IDE44, 2.0 mm pins) don't fit the SP-808's cable.

   <img src="assets/adapter_sd35vc0.jpg" height="280" alt="SD35VC0: SD card to IDE adapter, works from v2.09 on"> <img src="assets/adapter_cf101.jpg" height="280" alt="CF-101: CompactFlash to IDE adapter made in Taiwan, works">

   Left: SD35VC0 (SD card). Right: CF-101 (CF card). Photos by a tester.
3. **Install the CF build**, either way:
   - **From a Zip / ZuluIDE:** Rosetta Patcher with "CF card support (beta)" -> `SP808.PRG`, install as usual.
   - **Over MIDI (no Zip drive):** unzip Roland's update into `upd/` (SP808v1050.zip, or SP808EXv1001.zip for the
     EX OS), then `python -I tools/rosetta_patcher.py --upd upd --out out --stock --cf` and
     `python -I tools/encode_upd.py upd out/SP808.PRG out/midi`. This makes Roland-format `SP808#1-8.MID` with the patch
     inside (checked with the boot ROM's own MIDI receiver in an emulator). Power on holding **STATUS + EFFECTS above
     fader A** ("Waiting MIDI..."), play the 8 files in order from any sequencer (or
     `python -I tools/sp808_midi.py update out/midi --midi <your MIDI out> --no-check`), answer YES to
     "Update System?". Both ways worked on hardware. Our unit's boot ROM only takes the SP-808 header (model 7C), so the
     encoder relabels the EX files to it (the checksum does not cover the header). Roland's own EX files carry model
     00 2B, which that boot ROM's receiver skips.
4. **Check:** with Rosetta, LAB > DISK INFO shows TYPE ATA (CF/HD), the size and any error.

By hand: unzip `SP808#1.MID` .. `SP808#8.MID` into `upd/`, then:

```
pip install numpy pillow
python -I tools/decode_upd.py upd sp808_v1050_raw.bin                  # Roland update -> OS image
python -I tools/build_v10.py sp808_v1050_raw.bin build_v10             # -> build_v10/SP808.PRG
python -I tools/fat_add.py disk.img build_v10/SP808.PRG --replace      # put it on your Zip / ZuluIDE image
```

On the SP-808: power on with the disk in (coming from v2.45 or newer: then open CARD), answer **YES** to "Update System?", then power-cycle when it asks for
the Zip. Hold **HOLD** at power-on to force the prompt. **Back up your disk image first.**
**With a ZuluIDE: update its own firmware first.** On our unit 2024.08.20 froze the drive for seconds now and then; with 2026.12.28 that has not come back so far.
**If it restarts by itself after an update:** the disk can be missing at first (no sounds on the pads). Switch it off and on once more.
That was needed with a ZuluIDE after every update to v2.20 or older. From v2.21 on the disk comes back by itself, some 10 seconds after the home menu (seen on hardware with v2.20 -> v2.21).

**Recovery** (built into the boot ROM, the OS can't break it): power on holding [STATUS] + [EFFECTS] above fader A,
then play Roland's `SP808#1-8.MID` into MIDI IN.

**Legal:** this repo contains no Roland code. The build scripts patch **your own** decoded image. Please don't share
the built `SP808.PRG`: share this repo instead.

Note: the builds are based on the SP-808 (non-EX) OS v1.05. Installing one on an SP-808EX turns it into a non-EX.

## Files

| File | |
|---|---|
| `tools/decode_upd.py` | Roland SMF update -> OS image |
| `tools/h8sdis.py`, `tools/xref.py`, `tools/q.py` | H8S disassembler, xref builder (`xref.py image.bin tools/xref.pkl`), "who references this address" |
| `tools/h8asm.py` | small H8S assembler with labels (only the instructions the patches use) |
| `tools/make_prg.py` | SP808.PRG format + header checks (first trial mod) |
| `tools/test_pull.py` | Start without the disk, keys during the start animation, a card pulled at any moment (ZuluIDE, Zip, plain card) |
| `tools/test_auto.py` | The ASK / AUTO switch: own and remote keys, power-on, the question on the screen |
| `tools/touch_os.py`, `tools/ui_map.py` | The OS side of a touch screen (protocol at the top of the file) with `tools/test_touch.py` and `tools/test_touch_pages.py`; every screen's settings, read from your own Roland OS file |
| `tools/wu_pack.py` | OS updates over Wi-Fi or a MIDI cable, no card needed: format and packer. `tools/wu_os.py` = the receiver, in the OS from v2.17, works with a disk in from v2.18 and both ways from v2.19 (works on hardware over Wi-Fi, without a disk so far; the sender is part of Neo, still in the works) |
| `tools/build_v02.py` .. `tools/build_v10.py` | each firmware version as a patch script (`build_v10.py` = current, builds v2.23; v0.7b-e are LCD diagnostics) |
| `tools/esp.py`, `tools/dspdump.py`, `tools/fxcapture.py` | ESP2 DSP decoder / disassembler / cycle simulator; DSP programs out of the image; live FX programs captured by running the stock loader in the emulator |
| `tools/keysdsp.py`, `tools/test_v10.py` | our DSP1 sampler program (+ model test) and the KEYS end-to-end test |
| `tools/mixmap.py` | runs Roland's mixer API in the emulator and maps every parameter onto DSP0 words |
| `tools/mfxdsp.py`, `tools/test_mfx.py`, `tools/test_fx.py`, `tools/test_route.py`, `tools/test_padled.py` | the MFX DSP1 program (3 insert slots, 4 effects, model + self test) and its tests (MFX engine, effects through the firmware, ROUTING / LAB, pad LEDs) |
| `RFX.md`, `rfx/`, `tools/rfx.py`, `tools/fxfile.py`, `tools/test_rfx.py` | effect files: the guide, examples, the PC tool, the OS side, the test |
| `tools/gfxlib.py`, `tools/ui_gfx.py` | graphics engine (framebuffer, fonts, icons, LCD packing) and the mockup renderer |
| `tools/run_all.py`, `tools/test_synth.py` | the whole emulator suite at once with a diff against a baseline; the v1.98 synth-only test |
| `tools/h8emu.py`, `tools/test_ui.py`, `tools/test_v08.py`, `tools/test_v09.py` | small H8S emulator that runs our code on the PC; screen and looper-session tests |
| `tools/bootanim.py` | boot animation player + hook; frames from `assets/roland_chan_frames.npz` |
| `tools/roland_chan.py` | turns the line art into LCD frames (needs the drawing, not included) |
| `tools/fat_add.py`, `tools/inject_prg.py` | put SP808.PRG on a FAT12/16 disk image (bare volume or MBR) |
| `NOTES.md` | working notes: update format, flashing, boot combos, function map, every version |
| `MENU_MAP.md`, `CONTROLS.md` | screen table / key routing map, all buttons, ADC channels, LCD and boot-ROM API |
| `LOOPER_DESIGN.md` | looper design (BOSS RC-style) and the engine findings |

## Credits and legal

- **Contributors:** [@MrSpoon85](https://github.com/MrSpoon85): hardware testing of the CF / SD card support on a real
  SP-808, bug reports and card logs.
- **Made by JunkSmithWizard (JSW) together with Claude (Anthropic's AI).**
- Roland-chan is JSW's own drawing (from the Hex Wizard project).
- Roland, SP-808 and Groove Sampler are trademarks of Roland Corporation. This project is not affiliated with Roland.
  No Roland code or data is distributed here.
- MIT licensed (see `LICENSE`).

## History (v0.3 to v1.98, October 2026)

Confirmed on a real SP-808EX with a ZuluIDE (Zip drive emulator):
- Disk install of a modified OS.
- Own home menu (v0.3).
- One-press PAD SAMPLING (v0.4).
- Roland-chan boot animation (v0.6b), with the second splash removed (v0.6c).
- MPC mode with the select-pad flow and the VALUE dial in the menu (v0.6i).

Also fixed on the way: since v0.4 our RAM sat inside the stock 2000-record event pool, and v0.6f moved it.

- **v0.7f: our own graphics engine, pixel-exact on the LCD.**
  - Icon home screen; MPC page with a 4×4 pad map and pop-ups.
  - Roland-chan in full detail, plus a boot sound (pad 16).
  - Everything is drawn into the boot ROM's LCD RAM (6 px per byte, streamed by interrupt). The details came from a dump of the boot ROM taken on the unit with Roland's own file-save routine. See `NOTES.md`.
- **v0.8: own record and take-done screens, 7-segment ticker.**
  - Record: big MM:SS.T timer, dB level meter with peak hold, remaining time, WAIT / REC.
  - Take done: length, pad and the take's level envelope.
  - The time-counter digits cycle "ROSETTA OS", the version and the MB left on the disk.

- **v1.0-v1.72 KEYS, confirmed on the unit 2026-10-14** ("works now"): the FX DSP (DSP1) runs our own sampler
  program (`tools/keysdsp.py`), Roland's DSP1 writes are gated while it owns the chip, the master runs through it
  so pads/tracks and 8 KEYS voices play together. MIDI keyboard through the stock MIDI parser's handler table.
  Hardware fixes on the way: no general mc3 on DSP1 (all voices on mc2), phase stored raw (notes froze after 0.74 s),
  per-channel pass-through, idle voices hard-muted (they replayed the delay RAM quietly), PAD BANK handled inside KEYS.

- **v1.8-v1.81 DDS-DSP, confirmed on the unit 2026-10-14** ("works now, no back noise"): oscillators in every voice
  (the voice block grew from 44 to 57 DSP words). On the unit idle voices droned their last notes' oscillators,
  silent in the model: idle voices now also freeze their oscillators, and the synth's scratch cells moved out of IRAM
  0xB0-0xEF, which no Roland DSP1 program uses. 7-segment R and M redrawn.

Not tested at the time:
- **v0.9b looper:** PAD SAMPLING tap = REC / PLAY / DUB, double tap = stop, hold = undo / clear; layers are pads.

Built and emulator-tested first:
- **v1.9:** DDS-DSP in a Classic Mac style (submode menu with full names), LA sampled attack, decay / sustain,
  filter envelope; looper stopgap keys on the LOOP page.
- **v1.91:** `tools/mixmap.py` mapped Roland's whole mixer onto DSP0 (NOTES "DSP0 mixer map"), which turned up
  **three FX insert slots where Roland uses one**. New tiles: **ROUTING** (presets DRY / INPUT FX / LOOP FX /
  MASTER FX / REC FX, the 16 FX locations, levels, pans, FX and AUX sends), **LAB** (live bars of all 14 analog
  inputs, the last button with its factory name, a light show over all 65 LEDs), **MFX** (our DSP1 program on all
  three slots, each placeable at any of 14 mix points; level blocks for now, knobs / D-Beam / footswitch mappable).
  KEYS lights the pads of the held keys.
- **v1.92:** DDS-DSP LFO tab (vibrato on oscillators + sample, tremolo, filter; TRIANGLE / SQUARE / SAW / RANDOM,
  0.2-15 Hz, fade-in delay).
- **v1.93:** arpeggiator (UP / DOWN / UP+DOWN / RANDOM, 60-240 BPM 1/16 steps, gate, 1-3 octaves).
- **v1.94:** voice modes POLY / MONO (legato, last-note priority, glide) / UNISON (4 detuned voices a note).

Then on the unit:
- **v1.95, menus confirmed on the unit 2026-10-15:** v1.94 showed blank values in every menu. The H8S ignores
  address bit 0 on word reads, and a string table had landed on an odd address. The assembler now aligns tables at
  layout time, and the emulator models the H8S (it reproduced the bug and logs any odd access).
- **v1.96, LAB confirmed on the unit 2026-10-15:** BUTTONS showed nothing because Roland's key handlers ate the keys;
  all key groups are masked while BUTTONS shows. LED SHOW lights every LED; LCD ICONS: the 7-segment line's free bits
  drive no segments.
- **v1.97, MFX effects (ear test pending):** each slot runs FILTER -> DRIVE + CRUSH -> MOD -> DELAY, TYPE enables one
  block, the others are transparent. 3 params per type with their own names and units, defaults on a TYPE change,
  only changed DSP words written. The delay RAM is split between the slots set to DELAY. Emulator: low-pass 200 Hz
  1.08 / 4 kHz 0.02, echo at the set time, two DELAY slots split the RAM, tremolo 0.22..1.0, KEYS round trip clean.
  **On the unit 2026-10-15:** slot 1 FILTER, DELAY and MOD work ("FX work"; a 6-minute jam through LINE IN), the synth
  "sounds amazing, like virtual analog, fatter than hell". Slot 2 made no difference (fixed in v2.01).

Last of October:
- **v1.98:** KEYS synth only: with DDS-DSP SAMPLE 0 the KEYS page plays at once (no source pad to pick first); raising
  SAMPLE then picks one with the next pad. The MPC and MFX pages no longer share a cursor byte. MFX gains CHORUS /
  FLANGER / PHASER (the DSP program list-scheduled to fit). MIDI remote keys: a note on channel 16 = an SP-808 key
  press through the OS's own key dispatcher, so the PC can drive the unit (`tools/sp808_midi.py`, with audio capture
  for hardware-in-the-loop tests). Looper timing trace (ms per step) to find the loop-start lag.

## TODO

- [x] Record / result screens in the new graphics (live level meter, timer, take waveform) - v0.8.
- [x] 7-segment line: "ROSETTA OS", version, MB left - v0.8.
- [ ] Assignable record button (sampling and looper).
- [x] Looper v1 (v0.9/v0.9b, hw test pending): pad layers, overdub + undo/clear, all on PAD SAMPLING (footswitch).
- [ ] Looper next: see [ROADMAP.md](ROADMAP.md).
- [x] Keyboard mode (v1.0-v1.72, works on hw): 8 + 4 voices, MIDI keyboard, velocity, S-EDIT filter / attack /
  release / reverse / loop / THRU, PAD BANK.
- [ ] Keyboard next: resample the keys' output, stock FX back after KEYS, longer samples, MIDI channel setting.
- [x] DDS-DSP (v1.8-v1.81, works on hw): saw / pulse + PW / triangle / unison + detune / octave, sample layer.
- [x] DDS: LA + ENV tabs (v1.9), LFO tab (v1.92: vibrato / tremolo / filter, 4 waves, delay), emulator-tested.
- [x] DDS: ARP (v1.93), voice modes MONO / GLIDE / UNISON (v1.94), emulator-tested.
- [ ] DDS next: 2-op FM + wavetable from a sample, VARI PITCH screen rebuild, patch memory (save / load DDS settings).
- [x] ROUTING / LAB / MFX tiles (v1.91, emulator): Roland's mixer, hidden hardware pages, 3 insert slots.
- [x] MFX sound (v1.97, emulator): FILTER / DRIVE + CRUSH / DELAY / MOD per slot, knob-mappable.
- [ ] MFX next: tune by ear on the unit (levels, resonance, rates), scenes.
- [ ] Stretch: an animation page with Hex Girl dancing, an uwu face mode and adjustable glitches.
- [ ] Looper v2: 4 loops synced to loop 1, faders A-D, ASSIGN menu (single-switch mode), per-loop FX
  (plan in `LOOPER_DESIGN.md`).
- [x] **Plain CF cards (cheap IDE-to-CF adapters, e.g. StarTech 35BAYCF2IDE): CF beta, WORKS on hardware with stock
  1.05 + CF and with SP-808EX 1.001 + CF (both flashed over MIDI); Rosetta + CF works too, also with the SD adapter SD35VC0 (v2.09).** The
  SP-808 boot ROM already has an ATA driver: in the emulator, a virtual CF card (`tools/ide_model.py`,
  `tools/test_cf.py`) is detected, read and written sector-exact through Roland's own driver (interrupts + both DTC
  channels modelled), and the OS disk check accepts it. The OS only trips on two Zip-only calls (an ATAPI MODE SELECT
  in every disk check, an Iomega vendor command after many disk operations): a CF card rejects them and the driver
  waits about a second each time. `tools/cf_patch.py` makes them return at once on a CF card (a Zip behaves as
  before). It works on Rosetta and on Roland's stock OS 1.05 / SP-808EX 1.001 (Rosetta Patcher option).
  To try it: write an SP-808 disk image raw onto the card, install from the Zip / ZuluIDE first, then swap in the
  adapter (card as master). LAB > DISK INFO shows what the unit detected. Hardware: stock 1.05 + CF boots, samples, saves and survives a
  power-cycle, and so does EX 1.001 + CF (on an SP-808EX with the first card version; with the v2.11 card code on a normal SP-808: boots and formats 1 GB partitions, SD35VC0 with an SD card and StarTech with a CF card). New on Roland's own OS (both, emulator-tested only): "Open Partition 1?" to "4?" and "Change the Card?" at the end of the System Edit Menu; please report other cards and adapters on Discord.
- [ ] Strip the groove/song screens.
- [ ] Doom.
