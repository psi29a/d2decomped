# Cel placement (DC6 and DCC frames)

Where game.exe 1.14d puts a cel on screen, given an anchor (x, y).

## The cel header

A decoded cel is the DC6 frame header as game.exe keeps it
(`SRC/CelCmp.cpp` getters):

| Offset | Field | Getter |
|---|---|---|
| +0x04 | width | `FUN_006018c0` |
| +0x08 | height | `FUN_006018f0` |
| +0x0c | offset_x | `FUN_00601920` |
| +0x10 | offset_y | `FUN_00601950` |

DCC frames end up in the same header. The DCC direction decoder
`FUN_0060bff0` reads each frame's fields with the bit-width table at
0x6e5f70 into 0x2c-byte records at 0x969020 (variable0, width, height,
x_offset, y_offset, ...). It copies the first five into the output cel
unchanged (the `puVar9[0..4]` copy before `FUN_0060bdb0`). So a DCC
frame's y_offset is the cel's +0x10, with no box arithmetic in between.

## The anchor

The GDI and DirectDraw cel draws (GDI `FUN_006c84b0` / `FUN_006c85a0`,
DirectDraw `FUN_00511fb0` / `FUN_005120a0`: slots 0x84 / 0x88 of the
renderer table picked from 0x72da80) cull, then call `FUN_006014c0`
(asserts `SRC/CelCmp.cpp`). The Glide and Direct3D tables (0x72f178,
0x74bf28) aren't read here.

    left   = x + offset_x
    bottom = y + offset_y          // the cel's last row
    rows   = height
    if bottom - height < 0: rows = bottom + 1          // clipped at the top
    if bottom >= screen_h:                             // clipped at the bottom
        skipped = bottom - screen_h + 1; rows -= skipped; bottom = screen_h - 1
    if rows <= 0: draw nothing
    dest = surface + bottom * pitch + left             // EDX into the row writer

It then calls the row writer for the cel file's kind (table 0x6e3688;
kind 0 is `FUN_00608540`) with the left column, skipped and rows. The
writer draws upward from `dest`. The cel covers rows
`y + offset_y - height + 1` .. `y + offset_y`, which is
`blit_at_anchor`'s rule (apps/d2d/common.cpp). The cull in the renderer
slot (`y + offset_y >= 0` and `y + offset_y - height < screen_h`) is the
same box.

Not traced here: when arguments 4 and 5 are both zero, `FUN_006014c0`
also skips a cel whose left column is negative instead of clipping it.
The GDI path passes 0x98a168 / 0x98a16c there, and what sets those
isn't traced.

## Re-check it

```sh
cd tools/emu && uv run python cel_anchor.py | diff - ../../tests/cel_anchor_cases.inc
cmake --build build --target test_cel_anchor && build/tests/test_cel_anchor
```

`cel_anchor.py` runs `FUN_006014c0` on 399 anchors, offsets and heights,
including cels clipped at the top and bottom of an 800x600 screen. It
hooks only the row writer. `test_cel_anchor` draws the same cels with
`blit_at_anchor` and checks the left column and the first and last rows.

## DCC cell decode and DC6 RLE pack (`SRC/Codec.cpp`)

`FUN_0060bff0` decodes a DCC direction using the 16-entry bit-width table
at `0x6e5f70` (`0, 1, 2, 4, 6, 8, 10, 12, 14, 16, 20, 24, 26, 28, 30, 32`,
matching `components/dcc/dcc.hpp`), the LSB bit-mask table at `0x6e6030`,
and two helpers:

- **`FUN_0060b7b0`** (ESI = dst cell `{pb_entry, pixels, pitch, w, h}`,
  ECX = `&pb_ptr`, EDX = equal-cells bit reader or 0, stack =
  `(pixel_reader, prev_cell)`, `ret 8`): when the equal-cells reader is
  present, `prev_cell[0] != 0`, and its next bit is 1, copies `prev_cell`
  into `dst` through a 25-byte stack buffer (overlap-safe, no-op when
  `dst == src`) if `(w, h)` match, or zeroes `dst` if dimensions differ.
  Otherwise computes `bits_per_pixel` (`0` if `pb[1] == pb[0]`, `1` if
  `pb[2] == pb[1]`, else `2`), fills with `pb[0]` for 0-bit or reads
  `bits_per_pixel` LSB-first per pixel via `FUN_0060b200`, and advances
  `*pb_ptr += 4`.
- **`FUN_0060bdb0`** (ECX = frame record, EDX = cel header, stack =
  `out_buf`, `ret 4`): packs the decoded frame (`+4` width, `+8` height,
  `+0x20` pixels, `+0x24` pitch, `+0x28` bottom-up) into DC6-style RLE
  (flipping rows bottom-to-top when `bottom_up == 0`, transparent runs
  `0x80 | min(len, 0x7f)`, opaque runs `min(len, 0x7f)` + pixel bytes,
  row terminator `0x80`). Returns 1 if the end pointer equals
  `cel_hdr + 0x20 + *(cel_hdr + 0x1c)`, else logs `"Sprite Decompression
  Error"` (`0x6e6138`) via `FUN_00410610` and returns 0.

Re-check: `cd tools/emu && uv run python dcc_decode_helpers.py --exe /path/to/Game.exe --mutation-check` (13 synthetic cases, 6 mutations; `FUN_0060b200`, `memcpy` and `memset` run for real; `FUN_00410610` hooked).

## The DCC decoder as a whole (`FUN_0060bff0`)

The sprite cache's read callback (`FUN_005ff6e0`, the call at 0x5ff71e)
decodes one direction (a missile's or item's) or a group of them:
`__fastcall`, ECX the bytes read from the direction table's slice, EDX
the pool (0x89db60's value), then on the stack the byte count, the DCC's
header blob (+0x14 directions, +0x18 frames a direction, +0x1c the dword
offset table; `FUN_005ff760`), the layer record, the first direction,
the count, a slot for the output's size and the file name. It returns
one cel a frame: the 0x20-byte header above (+0x14 the frame's optional
bytes, +0x1c its packed length) and `FUN_0060bdb0`'s RLE, the next cel
0x23 + [+0x1c] + [+0x14] bytes on (`FUN_005fec90` walks them so). Each
direction, in the order read:

1. A dword (the output's size, summed into the slot), 2 bits of
   compression flags, then seven 4-bit codes through 0x6e5f70: the
   widths of variable0, width, height, x, y, optional bytes and packed
   length.
2. Each frame's seven fields and a bottom-up bit into a 0x2c-byte
   record at 0x969020. x and y are signed: the top bit (0x6e5fac by
   width) set, the rest filled in (0x6e60b8), so a 1-bit 1 is -1.
3. When any frame has optional bytes, they start at the next byte, each
   frame's in turn (its record +0x18 points at them), and the stream
   goes on after them.
4. With flag 2, 20 bits of equal-cells stream size; 20 bits of
   pixel-mask size; with flag 1, 20 bits each of encoding-type and
   raw-pixel size. Then 256 bits of palette mask (`FUN_0060b640`: the
   n-th set bit's index is entry n).
5. The direction's box (`FUN_0060b530`): each frame from x to x + width
   across, and down from y - height to y, or from y to y + height for a
   bottom-up frame; 4x4 cells from its corner (`FUN_0060b4b0`,
   `FUN_0060b2b0`, which passes over a frame with no width or height).
6. The cell table at 0x94d8a8 (0x14 bytes a cell) is cleared for the
   box's cells (0x60c51b) with no check: the frame records start at
   0x969020, so a direction of more than 5,625 cells zeroes their sizes,
   the walk finds no frame, and no cel comes out (bugs.md 152).
7. `FUN_0060b9a0` fills the pixel buffer (0x90d8a8, 0x40000 bytes, four
   an entry) cell by cell, frame by frame, also unchecked: past 65,536
   entries it writes over the cell table and then follows what it wrote
   (bugs.md 153). `FUN_0060b7b0` draws each cell onto the canvas at
   0x8f03e8; `FUN_0060bdb0` packs each frame, rows
   bottom first for a top-down frame and top first for a bottom-up one,
   and refuses one whose packed length isn't its header's ("Sprite
   Decompression Error", then a fatal error naming the file).

d2d's reader (`components/dcc/dcc.hpp`) does the same, the optional
bytes, bottom-up frames and the cell table's limit included. A
bottom-up frame comes out with its rows last first, so it draws as
game.exe's cel does.

**Checked against game.exe** (2026-12-08): `tools/emu/dcc_direction.py`
runs `FUN_0060bff0` on every direction of every DCC in d2exp, d2data and
d2char (the 1.14d patch's copies first), with only the pool allocator
and the log hooked, and prints each frame's size, offsets and a hash of
its pixels; `tools/dcc-dump` prints the same from d2d. 21,717 files, 3,305,132 frames:
every one is the same, but the one direction of
`missiles/Expansion/baaldeathmushroom.dcc` (101 frames), whose pixel
buffer overruns (bugs.md 153). The GargoyleTrap's NU and A1 directions
come out empty in both.
No shipped file has optional bytes or a bottom-up frame, so
`tools/emu/dcc_variants.py` rewrites a file's first direction with them
(the box kept, the packed lengths measured): 14 sources, 56 files, 636
frames, all the same.
`test_dcc_synthetic` keeps game.exe's answers for a 4x4 frame built bit
by bit in the four forms, and runs in CI.

Re-check (the DCCs extracted with `mpq-cat -d`, their paths in a list):

```sh
build/tools/dcc-dump/dcc-dump < list > d2d.txt
(cd tools/emu && uv run python dcc_direction.py --jobs 14 DIR < list) > game.txt
diff d2d.txt game.txt
```
