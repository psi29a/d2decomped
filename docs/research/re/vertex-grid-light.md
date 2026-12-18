# SOURCE: vertex grid light — game.exe 1.14d

`FUN_004de070` is the flat-tile vertex filler of the 3D draw path: for a floor
or roof without a height it fills a 6 × 6 grid of 12-byte vertices with the
iso position pair and a light head — sampled from the light grid, or taken
from the level environment. The gaps row (`build/gaps/functions.tsv`,
regenerated 2026-12-18) reads 279 bytes, status cited, two call sites and
three callees, both callers ported; the queue file attributes it to
GAME/Wall2.cpp. Its status flips to oracle with this document's companion
`tools/emu/vertex_grid_light.py`. Related rows: `lighting.md:299` gives the
3D path rule (`DAT_00712ccc` 4 or more) and the raised-roof light rule,
`lighting.md:255` lists `FUN_0061c0e0` among the intensity readers,
`gdi-driver.md:91` splits the software light table (`FUN_004ddef0`,
`light_table_8x8`) from the 3D vertex fill at the driver option, and the
names.tsv rows of `lighting_vertex_grid` (`FUN_004ddfd0`) and
`vertex_grid_project` (`FUN_004de190`) cover the sibling fillers.

Re-check the disassembly with:

```sh
H="${GHIDRA_INSTALL_DIR:+$GHIDRA_INSTALL_DIR/support/analyzeHeadless}"
if [ ! -x "$H" ]; then H=$(command -v ghidra-analyzeHeadless || command -v analyzeHeadless || echo "$(brew --prefix ghidra)/libexec/support/analyzeHeadless"); fi
"$H" tools/ghidra/project D2Decomp \
  -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts \
  -postScript Disasm 0x4de070 0x4de190 /tmp/bk756-d.txt
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004de070` | `vertex_grid_light` | plain call, RET 0x20, eight stack words w0..w7: w0 a 432-byte buffer of thirty-six 12-byte vertices, w1 the x-origin, w2 the y-origin, w3/w4 the lookup origins, w5 the environment flag, w6 the offset-sign selector, w7 the corner flag. At entry the level pointer at `[0x7a0634]` goes to `FUN_0061c0e0` (the intensity byte at `[ebp-1]`) and, once w1 has gained a signed `DAT_0071146c` offset (negated for selector 1, kept for selector 2, zero otherwise), to `FUN_0061c0b0` (red, green, blue). Rows 0..5 outer, columns 0..5 inner, the corner flag filling only (0,0), (0,5), (5,0) and (5,5): +4 = (col − row) × 16 + adjusted w1, +8 = w2 + (row + col) × 8; with flag 0 `FUN_00475aa0` runs with ECX = (col + w3) × 8, EDX = (w4 + row) × 8 and vert+0..vert+3 as its four output bytes, otherwise the head bytes are the intensity then red, green, blue | no counterpart: the 3D path stays cited; d2d draws floors and roofs through the software light table (`tile_blit.cpp`), roofs taking `Lighting::environment` (`lighting.md:261`) |

The name follows the sibling fillers of the same group (`lighting.md:299`,
"The 3D path"): `vertex_grid_project` (`FUN_004de190`) projects through
`FUN_004f6760` and `lighting_vertex_grid` (`FUN_004ddfd0`) shifts the words
by a mode; this one fills the grid's light head itself, from the grid sampler
or the environment, and computes the position pair directly.

## FUN_004de070

Head bytes at `0x4de070`:
`55 8b ec 51 a1 34 06 7a 00 53 56 57 50 e8 5e e0` — PUSH EBP; MOV EBP,ESP;
PUSH ECX; MOV EAX,[0x7a0634]; PUSH EBX/ESI/EDI; PUSH EAX; CALL FUN_0061c0e0.

```text
004de07d  CALL 0x61c0e0             ; the level's intensity byte -> [ebp-1]
004de088  MOV EAX,[ebp+0x20]        ; selector w6: 1 negates, 2 keeps, else 0
004de095  MOV EAX,[0x71146c] ; CDQ ; AND EDX,3 ; ADD EAX,EDX ; SAR EAX,2
004de0b5  ADD [ebp+0xc],EAX         ; w1 += the signed offset, in the caller's slot
004de0cb  CALL 0x61c0b0             ; (level, &ebp-2, &ebp-4, &ebp-3) -> red/green/blue
004de0e2  CMP [ebp+0x24],0          ; corner flag w7: zero fills the thirty-six
004de0ff  ADD ECX,[ebp+0xc]         ; +4 = (col-row)*16 + adjusted w1
004de10c  LEA ECX,[EAX+EDX*8]      ; +8 = w2 + (row+col)*8
004de114  MOV [ESI],DL ; +1..+3     ; env head: intensity, red, green, blue
004de15a  CALL 0x475aa0             ; ECX (col+w3)*8, EDX (w4+row)*8, vert+0..3 outs
004de184  RET 0x20
```

The corner test (0x4de0e2..0x4de13c) fills a vertex when w7 is zero, and when
w7 is nonzero only for column 0 with row 0 or 5 and column 5 with row 0 or 5 —
the four corners. Skipped vertices keep their buffer content; the drawn ones
take the two position dwords before the head is written, so both paths leave
+4 and +8 defined. The ADD at 0x4de0b5 rewrites the caller's w1 slot: the
oracle reads it back after the call and sees the adjusted word.

## Callees

- `FUN_0061c0e0` (`lighting.md:103`): `(game)` returns environment +0xc, the
  intensity, or 0 with no environment record. Hooked in the oracle: it records
  the level pointer and returns the case byte; the function stores AL at
  `[ebp-1]`.
- `FUN_0061c0b0` (`lighting.md:99`): `(game, &red, &green, &blue)` copies the
  ambient RGB from environment +0x18..+0x1a, leaving the three destinations
  unchanged with no environment record. Hooked: it writes the case's bytes
  through the pointers the call passes — `[ebp-2]`, `[ebp-4]`, `[ebp-3]` — so
  red lands at vertex +1, green at +2, blue at +3.
- `FUN_00475aa0` (the ported grid sampler; `lighting.md:114-116`): shifts ECX
  and EDX right by 3, subtracts the view origins at `[0x7b0a54]`/`[0x7b0a58]`
  (the player's subtile − 24), clamps each to 0..0x2f, then reads the 48 × 48
  grid at `0x7b0e68` — 8 bytes per subtile, the intensity at +4 and R, G, B at
  +5..+7 — and writes the intensity through argument 0 and the three colour
  bytes through arguments 1..3 when `DAT_00712b8c` is nonzero (RET 0x10, read
  from the disassembly 0x475aa0..0x475b1b). Hooked: the clamps and the colour
  toggle stay unrun; the hook records ECX, EDX and the four pointers and
  writes the case's four bytes, which become the vertex head.

## Callers

XrefsTo on `0x4de070` (2026-12-18) gives two sites:

- `0x4de588` in `FUN_004de410`, the floor drawer (`gdi-driver.md`'s
  `FUN_004de630` row; `tile-drawn-mark-and-extent.md` cites `0x4de61f`).
  Reached with the driver option (`FUN_00477730`) at 4 or more, the tile
  record's height word `[ESI+4]` zero, and the material word at +6 of the
  record at the drawer's stack argument 0 +0x18 (the act's own record)
  without bit 0x100. It passes w0 its local 432-byte grid at `[EBP-0x1b4]`;
  w1 = EBX and w2 = EDI, the drawer's two coordinate arguments
  (`[EBP+0x10]`/`[EBP+0x14]`, range-checked against the tile rect first);
  w3 = `[EBP+0x18]` and w4 = `[EBP+0x1c]`, the cell pair the software path
  hands `FUN_004ddef0` as x and y; w5 = 0, the grid-sampled head; w6 =
  `[ESI+0x20]`; w7 = `[ESI]`.
- `0x4dec77` in `FUN_004dea70`, the roof drawer (d2d's `world_view.cpp:141`
  and `:672` cite it). Reached with the driver option at 4 or more and
  `[EBP-0x40]` — the prologue's `FUN_004f51d0()` result — zero; a nonzero
  `[EBP-0x40]` takes `FUN_004de260` instead. It passes w0 its local grid at
  `[EBP-0x1f4]`; w1 = `[EBP-0x14]`, the tile record's +0 word plus
  `[EBP-0x30]` (0x50 − state +0x24); w2 = EDI, the tile's +4 word minus the
  material word at +4 plus `[EBP-0x44]` (−0x50 − state +0x28); w3 =
  `[[EBP-8]+4] >> 3` and w4 = `[[EBP-8]+8] >> 3`, the cell pair; w5 = the
  material word at +4 of the tile's +0x18 record — the same word the software
  path hands `FUN_004ddef0` as its roof flag, so a raised roof takes the
  environment head here as there; w6 = `[EBP-0xc]`, the prologue's
  `FUN_0045ae90()` result; w7 = `[EBP-0x20]`, the prologue's `FUN_004f5210()`
  result.

## Reproducing

```sh
cd tools/emu
.venv/bin/python vertex_grid_light.py --exe /path/to/game.exe --mutation-check
```

200 cases and 20 planted defects, 10 of the cases fixed: the selector across
0..3 with DAT 640, a negative DAT and the two signed-divide extremes
(0x7FFFFFFF and 0x80000000); the environment flag and the corner flag pinned
both ways; the seven words distinct within a case. The mutants:
offset_sign_flip, offset_selector_ignored, offset_not_in_vertices,
row_col_swap, height_shift_32, sum_to_diff, stride_16, corner_ignored,
corner_flag_inverted, corner_main_diag, env_flag_ignored, env_no_intensity,
env_first_two_swapped, env_gb_swapped, env_calls_per_vertex,
sampler_ptr_reversed, sampler_x_from_row, sampler_y_from_col,
sampler_x_drops_origin, sampler_y_drops_origin. `--count 1` runs the ten
fixed cases and catches the same twenty.