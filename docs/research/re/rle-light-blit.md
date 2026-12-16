# FUN_004f71a0 — `tile_rle_light_blit`

The RLE half of the block light blit, sibling to `FUN_004f6bb0` (`tile_iso_light_blit`).
lighting.md places it on the same path ("Iso blocks go through FUN_004f6bb0, RLE ones
FUN_004f71a0"); its two callers are `FUN_004f8120` (wall block: 32 columns) and
`FUN_004f8850` (block corner rows — the site that picks FUN_004f6bb0 on flag bit 2 of +8).

## Shape

One register pair plus six stack dwords (`RET 0x18`): EDX = destination base,
ECX = control-stream pointer, then a1..a6. No meaningful return value. The ramp
pointer starts at `((a1 >> s) << 5 + (a3 >> s)) << 5 + 0x7ca320`, s = a6 with the
count masked to five bits; both callers pass 7 or 8, matching lighting.md's
left-light >> 3 ramps on their side of the split.

Each outer iteration (counter a5, checked at entry and only at the tail) reads two
control bytes from the stream:

- **zero pair** — one row done: `t1 += a2`, `t2 += a4` in the two 32-bit slots
  seeded with a1/a3; EDX advances by the stride global (0x7d544c) and ESI snaps to
  it, so a run's dst progress does not carry across rows; counter decrements. The ramp
  pointer is rebuilt from the new slots.
- **run** — ESI moves by b0 first, then n = b1 pixels go out high to low: pixel i
  (n−1 down to 0) takes the ramp byte at ptr+i and the mask byte from the stream
  right after the pair, writing `palette[(ramp << 8) | mask]` from the 64 KiB table
  at 0x7d2348. Then dst/stream/ramp pointer advance by n. A run with b1 − 1 > 0x1f
  writes nothing (the indirect jump table at 0x4f74f4 has entries only up to index
  31) but still advances by n.

## The oracle

`tools/emu/rle_light_blit.py` runs FUN_004f71a0 against game.exe 1.14d with the ramp
window, the palette span and the control stream filled from deterministic formulas
shared by rig and model; the function makes no helper calls of its own, so the
observable is the ordered byte-write trace (dst offsets and values captured through
a write callback) plus dirty checks on the three read-only regions and the stride
global. Fixed case 0 carries three rows spanning both sides of the 32-byte gate plus
a long-run skip; it fires each of the eight model mutants (`pal_index_swapped`,
`entry_pointer_shift_dropped`, `pixel_order_reversed`, `stride_dropped_row_advance`,
`mask_base_offset`, `src_advance_dropped`, `long_run_written`, `stride_sign_flip`) on
its own, so `--count 1` carries the whole mutation set. Trace date: 2026-12-13. Runs
at default count and at `--count 1`, both green; seeds 7, 42 and 1337 pass too.

The two transcriptions that took a while to pin down are worth recording: ESI is a
single cursor (run offsets accumulate inside a row but reset to the stride-advanced
row origin at each zero pair), and a run consumes the two-byte pair followed by n mask bytes
(`b0` advances the destination and ramp pointers, not the stream), so later rows
read past where naive pair-by-pair layouts stop.