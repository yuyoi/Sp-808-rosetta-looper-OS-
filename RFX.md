# Effect files (.RFX)

Make your own effect on a computer, put the file on the SP-808's disk, pick it on the SP-808. Idea by lvk.

**State: needs v2.50, tested in the emulator only.** (v2.49 has a first version with a bug.) No effect file has run on a real SP-808 yet, and the file format can still change until one has.
Start with the volume low.

- No extra board is needed: the effect runs on the SP-808's own effects chip, in place of Roland's effect.
- **Without such files nothing in the OS looks different.** There is no extra page or tile.

## Try one

1. Take a file from [`rfx/`](rfx), for example `WARM.RFX`.
2. Copy it to the **main folder** of the SP-808 disk, not into a folder.
   - A Zip disk or card your computer can open: just copy it.
   - A disk image (ZuluIDE): `python -I tools/fat_add.py disk.img rfx/WARM.RFX --name "WARM    RFX"`. The name is 8 letters filled up with spaces, then RFX. It makes a backup of the image first.
3. On the SP-808: stop everything, then **MFX > FX CHAIN > ENGINE**, and RIGHT past VOICE. The row shows the name of the effect. RIGHT again = the next file, LEFT = back.
4. SLOT 1 AT = where it sits (MASTER at first). SLOT 1 LEVEL = how loud it comes out, 64 = as it is.

Good to know:

- One effect at a time. Slots 2 and 3 are off while it is on.
- KEYS and the tuner use the same chip. After them the file is out and Roland's effect is back: pick it again.
- It is not saved with the song, and it is gone after a power cycle.
- The first 16 files on the disk are offered.

The row can also say why a file is not used. The sound then goes through unchanged:

| Row | Why |
|---|---|
| NOT AN RFX | something else with that ending |
| TOO BIG | more than the SP-808 has room for |
| DAMAGED | the checksum is wrong: copy it again |
| NOT ALLOWED | it has a DSP word that an effect may not use |
| CANT READ | the disk could not be read |

## Make one

You need Python 3, nothing else. Write a text file, for example `warm.fx`:

```
name = 'Warm'
y = tanh(x * 1.5 + 0.1)
low = prev(low) + 0.25 * (y - prev(low))
out = 0.3 * x + 0.7 * low
```

- The lines run once per sample, 44100 times a second, for left and right on their own. `x` is the input, `out` the output, 1.0 is full scale.
- You can use `+`, `-`, `*`, numbers up to 16, and your own names.
- `prev(low)` = what `low` was one sample ago. That is how filters are made.
- `tanh(...)` = soft saturation, `clip(...)` = hard. Every value stops at full scale by itself.
- `name` has up to 24 letters, digits and ` + - . /`. The SP-808 shows the first 12.
- There is no division, no delay or reverb (no delay memory yet) and no knobs yet.

Then:

```
python -I tools/rfx.py warm.fx
python -I tools/rfx.py warm.fx --wav in.wav out.wav
```

The first line makes `WARM.RFX`. The second also plays a 16 bit WAV through it, so you can listen before it goes near the SP-808.
The tool says how much of the chip it uses (640 words at most; one `tanh` is about 100), and it warns when an effect is very loud, off centre, or makes a sound out of silence.

**With an AI:** give it this page and say what you want to hear. It can write the text file, and the tool tells it what is wrong.

Good to know when you write one:

- Only the positive part of something, with two lines: `c = clip(2 * y - 1)` and then `pos = 0.5 + 0.5 * c`. The same with `-2 * y` gives the negative part. That is enough to follow how loud a sound is, see `limit.fx`.
- Left and right can't see each other, so a limiter works on each side by itself.
- A line may add up to 60 times full scale on the way. Above that the chip would wrap round into loud noise, so the tool refuses it.

The examples in [`rfx/`](rfx):

| File | What | Words |
|---|---|---|
| `softclip` | the cheapest soft clipper: dry plus hard clip | 12 |
| `cubic` | the classic cubic soft clipper | 44 |
| `tanh11`, `tanh13`, `tanh15` | tanh in three strengths | 87-101 |
| `warm` | tanh, a little off centre, low-pass, some dry | 136 |
| `fuzz` | a lot of tanh, low-pass | 127 |
| `trifold` | wavefolder: folds like a triangle, twice | 22 |
| `fold5` | wavefolder with five stages side by side, Buchla-style | 56 |
| `limit` | limiter at half of full scale, and a soft clip for what is too fast for it | 74 |
| `octup` | octave-up (square) | 40 |

## Is it safe?

- The OS looks at every word before it loads a file. An effect can't jump, can't touch the mixer or the delay memory, and can't hang the chip.
- It is only ever in RAM. Nothing is written to the OS or to the disk. Pick another ENGINE or switch off, and it is gone.
- **It can still be loud.** No check can rule that out, so try new files with the volume down.

## The file

48 bytes, big-endian, then 4 bytes for each DSP word:

| Bytes | What |
|---|---|
| 0-3 | `RFX1` |
| 4, 5 | version (1), flags (0) |
| 6-7 | number of words |
| 8-9 | memory cells it uses |
| 10-11 | delay memory in 1024 words (0 for now) |
| 12-15 | sample rate (44100) |
| 16-39 | name, filled up with spaces |
| 40-43 | 0 |
| 44-47 | CRC-32 of everything else |

The words are ESP2 words with the file's own cells from 0x10 on: input 0x10 / 0x12, output 0x14 / 0x16. The machine moves the cells to a free place and adds the words that bring the sound in and out.
There is no Roland code in a file. In a simulator the same file also ran on the DSP programs of the VS-840EX and VS-880, but there is no loader for those.
The rules are in `check()` in `tools/rfx.py`, the same ones are in `tools/fxfile.py` for the SP-808, and `tools/test_rfx.py` compares the two.
