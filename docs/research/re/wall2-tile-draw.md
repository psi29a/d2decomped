# GAME: Wall-2 tile draw (`FUN_004def80`) — game.exe 1.14d

The `build/gaps/functions.tsv` row for `004def80` (569 bytes) was cited from `gdi-driver.md`
("`FUN_004def80` tests `3 <` it"), the `video-drivers.md` driver table (wall tiles at `+0x9c` / `+0xa0`)
and walls.md's fade sections; d2d cites the address in a comment above `RoofPops::hidden`
(`components/game/roof_pops.cpp:124`, matching its 0x408 rule against this draw). It is now checked
against a model by `tools/emu/wall2_tile_draw.py`, which moves the row from `ported` to `verified`
(`python3 tools/gaps.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004def80` | `wall2_tile_draw` | 569 bytes (`0x004def80..0x004df1ac`), three stack words (`RET 0xc`): a wall-2 record whose `+0x14` is a tile list, a selector word (0 or 1), and the view's coordinate word. Only caller `FUN_004df510` (the push sequence at 0x4df608..0x4df60c passes the record when `[record+0x14]` is non-null, 1, and `ECX`). | not compared; oracle against a model (`wall2_tile_draw.py`) |

## Measured reading

- Prologue (0x4def87..0x4def9c): four answers kept in locals — `FUN_0045ae90` (panel state),
  `FUN_004f51d0` (perspective on), `FUN_00477730` (the driver option, gdi-driver.md) and the clock called
  through `[0x6cc260]`. `has4 = driver >= 4` signed (`CMP esi,4 / SETGE`, 0x4defa9..0x4defaf).
- The selector word (0x4defb2..0x4defbc): anything other than 0 or 1 takes the internal error — line
  0xf3 pushed, `FUN_00408090` called, its answer and `DAT_006cc837` to `FUN_00408a60`
  (0x4defbe..0x4defd3), then exit(-1) through 0x681e09.
- Per node of `[record + 0x14]` (next at `+0x10`, its tile at `+0xc`; a null head returns at once; the
  node's `+4` and `+8` are coordinate bases): the tile word `+0x1c` equal to 0xf takes the same internal
  error with line 0xf9 (0x4defe8, 0x4deff8, the push at 0x4df1af jumps into 0x4defc3).
- The tile's word `+0x24` bit 1 steps its alpha byte (`+0x28`, from `+0x29` toward `+0x2a`, deadline
  `+0x2c`). Both deadline comparisons read the deadline as an unsigned dword (`JNC` at 0x4df015, `JC` at
  0x4df077). With `has4` and the clock below it, the stored byte is the high word of the signed product
  `(to − from) × (tick − deadline + 500) × 0x10624dd3` shifted right five places arithmetically, plus one
  when that quotient is negative, then `+ from` (a two-operand `IMUL` forms the first product in one
  dword, a one-operand `IMUL EDX` at 0x4df035 forms the signed product in EDX:EAX with `EDX` keeping its
  high word;
  0x4df017..0x4df043). Otherwise the byte snaps to `to` and bit 1 clears (0x4df048..0x4df051). That same
  block sets `[tile+0x14]`'s 0x400 while the alpha byte is 0 and clears it otherwise; a tile whose bit 1
  was clear keeps whatever that flag held (the `JZ` at 0x4df007 skips the block). Bit 2 of `+0x24` with
  the clock at or past the deadline clears bit 2 and sets flag 8 (0x4df06a..0x4df080).
- Skipping: a node whose flags now hold 0x408 is not drawn (0x4df083..0x4df08b), and neither is one whose
  bits 0x1c000 disagree with the selector word — one when any of them is set (`NEG / SBB`, 0x4df091..0x4df098;
  `CMP [ebp+0xc],eax` at 0x4df09c skips when they are equal).
- A node that reaches 0x4df0a5 lights and draws. The id is `*([tile+0x18])`; the count is
  `[id*4 + 0x6db9d8]` (the per-direction light table of direction_spot_lookup, names.tsv); the entry table
  is `0x72abc8` or `0x72a9e8`, picked by bit 0 of `+0x24`, entries at `base + id*0x30`. Each entry is
  eight bytes: two consecutive dwords at `+0` and `+4`. Per entry, `FUN_00475aa0` (four stack words) is
  called with the node's `+4`/`+8` bases plus each
  dword times 8 and four output-byte pointers; its four bytes become one dword, the fourth kept highest,
  and the counter increments before each store (`ADD edi,1` at 0x4df10c precedes the store), so the first
  packed dword sits exactly where the draw call's pointer points.
- Coordinates: under perspective-on the node's `+4`/`+8`; otherwise the tile's `+0`/`+4` with the third
  word's `+4 − +0x24` and `+8 − +0x28` added (0x4df131..0x4df156). An alpha of 0xff goes to the renderer's
  wall tile `FUN_004f6920` (five words), any other to `FUN_004f6950` with the saved alpha as its sixth
  word (driver slots `+0x9c` / `+0xa0`, video-drivers.md). An answer of nonzero sets flag 0x20000 in
  `[tile+0x14]` (0x4df18a..0x4df191).

The alpha step above is the one walls.md describes for `FUN_004df1c0` as "(to − from) × (t − end + 500) /
500 + from"; measured here it divides by the magic instead of exactly 500 and rounds a negative quotient up.

## Verification

```sh
cd tools/emu
.venv/bin/python wall2_tile_draw.py --exe /path/to/game.exe --mutation-check
```

The four setup answers, the light sampler and both renderer calls are hooked, so no view, light table or
screen is touched: each hook records what it was handed and answers from a planted case; the internal
error's two helpers record their words and `exit(-1)` stops the run as the real exit does not return.
A case plants the list (nodes, tiles, their id words), both entry tables and the counts, the third word's
fields and the sampler's answer bytes; what is observed is the ordered event log, each tile's final
`+0x14`, `+0x24` and alpha byte, and whether the body returned or reached exit. Named cases cover the null
list, both renderer calls, the alpha flag, the timer expiry and its boundary, both pass selectors, a
mid-list fatal, the bad selector word, the signed driver test, perspective and offset coordinates, an
empty light count and negative steps. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.