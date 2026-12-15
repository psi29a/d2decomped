# FUN_004f6bb0 — `tile_iso_light_blit`

Blits fifteen tile rows through the light tables for iso blocks. lighting.md places it on
the iso path ("Iso blocks go through `FUN_004f6bb0`, RLE ones `FUN_004f71a0`"); its one
caller is `FUN_004f8850` (unnamed in names.tsv), which picks it against the RLE blitter on
flag bit 2 at +8 of the block record.

## Calling shape

`RET 0x10`, four stack dwords plus fastcall registers: ECX = p1, the mask-buffer base;
EDX = p2, the destination-row base; then s1, d1, s2, d2 on the stack (pushed right to
left). No meaningful return value — EAX is whatever the last group block left in it.

## Row tables and per-row arithmetic

| Address  | Meaning                                                        |
|----------|----------------------------------------------------------------|
| 0x72db48 + c | row offset A, shared by source and destination            |
| 0x72db84 + c | width selector w in bytes                                    |
| 0x72dbc0 + c | mask-buffer offset B, added to p1                           |
| 0x7d544c     | destination row stride (0 in the static image)               |

`c` runs 0, 4, ..., 0x38 — fifteen rows. Only widths from 4 up to 0x20 that are multiples
of 4 write anything: `w - 4` unsigned must be ≤ 0x1c and the byte table at 0x4f6f3c must
map it to a fall-through block (entries outside the multiples of 4 hold index 8, the loop
tail). Within a writing row the bytes go out high to low.

The source ramp term is two-stage and asymmetric: `T = (((s1 >> 7) << 5) + (s2 >> 7)) << 5`
— the s1 term scales by 32 first, joins the unscaled s2 term, then scales by 32 again;
arithmetic shifts, wrapped mod 2^32. Source byte j sits at `0x7ca320 + A + T + j`; each
written dst byte is `palette[(src << 8) | mask]` from the table at 0x7d2348 (a 16-bit
index by construction), with the destination accumulator advancing by the stride global
after each row's writes.

## A signedness slip stays invisible

A port that treats s1 as unsigned where the binary uses SAR would differ from the
traced model by 2^25 per negative selector; s1 passes through both `<< 5` stages, so
the difference lands as 2^35 ≡ 0 (mod 2^32) and changes nothing observable. The
same slip on s2 passes through only the final `<< 5`: with `s1=0, s2=-1` the
arithmetic shift gives T = 0xffffffe0 and the logical shift gives 0x3fffffe0, a
difference of 2^30, so it is visible. The oracle's model notes the s1 case at its
shift site instead of carrying a decoy for it.

## Verification

tools/emu/tile_iso_light_blit.py runs the function on game.exe 1.14d against a model
transcribed from 0x4f6bb0..0x4f6f14: baseline 60 cases (measured 2026-12-15 with `cd tools/emu && .venv/bin/python tile_iso_light_blit.py --exe <game.exe> --mutation-check`; the case count on the run) plus seed sweeps 7/999/31415,
`--mutation-check` with nine planted defects (selector_preupdate, term_scale_half,
palette_index_swap, width_table_wrong_source, stride_dropped, row_limit_short,
first_row_skipped, src_off_by_one, width_clamp_fallback), each caught at the default
count and at `--count 1`. One oracle-side quirk worth knowing: DAT_007d544c sits inside
the palette span the rig fills, so its stamped four bytes override the palette fill for
lookups there (`pal_byte_at`).

| Address   | Name                | Kind    |
|-----------|---------------------|---------|
| 0x4f6bb0  | tile_iso_light_blit | oracle  |