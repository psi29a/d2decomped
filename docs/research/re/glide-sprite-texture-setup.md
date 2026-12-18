# The sprite texture setup sizes a record's texture and its s / t extents `FUN_0050a2d0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x50a2d0..0x50a44a`, 2026-12-18. video-drivers.md's "Src/glSprite.cpp" section records the record
layout and names this routine's job in one line; this page re-reads the body byte by byte, ties the
two aspect-index tables and the perspective query to their addresses, and ties the routine to its
oracle.

```text
0050a2d0  EAX = [EDI+4] (width) / CMP 0x80, 0x40, 0x20, 0x10 down  ; EDX = 0x100/0x80/0x40/0x20
0050a305  else: EDX = (width > 8) * 8 + 8                          ; signed compares, floor 8
0050a31c  [EDI+0x14] = EDX                                         ; the texture width
0050a314..0050a35b  the same ladder on [EDI+8] (height) -> EAX
0050a360  [EDI+0x18] = EAX                                         ; the texture height
0050a363  ESI = max(tw, th)                                         ; log2 of the larger:
0050a369  0x100 -> 8 / 0x80 -> 7 / 0x40 -> 6 / 0x20 -> 5 / 0x10 -> 4 / 8 -> 3
0050a3a6  [EDI+0x30] = ESI's log2
0050a3aa  tw == th: [EDI+0x34] = 0, jump to the perspective query
tw < th (taller):                                                    ; 0x50a3b7..0x50a3dd
0050a3c0  loop: EDX (tw) doubled; stop when it is above th or k = 3
0050a3ce  [EDI+0x14] = th >> k   / [EDI+0x34] = [k*4 + 0x72f258]    ; 0, -1, -2, -3
tw > th (wider):                                                     ; 0x50a3df..0x50a3fb
0050a3e1  loop: EAX (th) doubled; stop when it is above tw or k = 3
0050a3ef  [EDI+0x18] = tw >> k   / [EDI+0x34] = [k*4 + 0x72f268]    ; 0, 1, 2, 3
0050a3fe  CALL FUN_0050dd30                                         ; the perspective query
0050a403  FLDZ / TEST EAX,EAX / JNZ
answer 0:                                                            ; 0x50a409..0x50a431
0050a409  [EDI+0x20] = 0.0 / [EDI+0x1c] = th_final * tw_final
0050a40f  [EDI+0x24] = float(width / tw_final)                       ; the record's input width
0050a41f  [EDI+0x28] = 1.0 - float(height / th_final)                ; the record's input height
0050a42c  [EDI+0x2c] = 1.0 / RET
answer != 0:                                                         ; 0x50a432..0x50a44a
0050a435  [EDI+0x20] = 0.0 / [EDI+0x24] = 1.0
0050a441  [EDI+0x2c] = 1.0 / [EDI+0x28] = 0.0                        ; the second FSTP pops the FLDZ zero
0050a447  [EDI+0x1c] = th_final * tw_final / RET
```

EDI is the sprite record and there are no stack words; the body pushes and pops ESI around the
sizing and returns with a plain RET, EAX carrying the perspective query's answer. The ladder clamps
each side into 8..256 with signed compares: at most 8 gives 8, then 9..16 gives 16, 17..32 gives 32,
33..64 gives 64, 65..128 gives 128 and anything above 128 gives 256, so a negative width or height
lands on 8 and large sides cap at 256. When the two ladder results differ, the smaller side is doubled up to
three times toward the larger and the count k selects the aspect index from the table of its shape:
`0x72f258` (taller: 0, −1, −2, −3) or `0x72f268` (wider: 0, 1, 2, 3), measured at those addresses
2026-12-18. The shrunk larger side — `th >> k` when taller, `tw >> k` when wider — then overwrites
the field of the smaller side, so the two stored sizes end within a factor of eight of each other
and `+0x1c` holds their product. The perspective query `FUN_0050dd30` (0x50dd30..0x50dd46, seven
instructions) reads the link pointer at `0x7c9148` and answers its `+0` when the link's `+4` is
set, else 0. Without it the s extent runs from 0 to `width / tw` and the t extent from
`1 − height / th` to 1; with it the extents span 0..1. The float divides are by powers of two of
values below 2^21 in the oracle's range, so the x87 results are exact and a float32 rounding
reproduces them.

```sh
cd tools/emu
.venv/bin/python glide_sprite_texture_setup.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050a2d0` | `glide_sprite_texture_setup` | EDI the sprite record, no stack words, plain RET. Clamps the record's `+4` width and `+8` height to the 8..256 ladder steps (8, 16, 32, 64, 128, 256) into `+0x14` / `+0x18`, stores the larger side's log2 (3..8) at `+0x30`, and for unequal sides doubles the smaller side up to three times toward the larger, overwrites the smaller side's field with `larger >> k` and stores the aspect index `0x72f258[k]` (taller) or `0x72f268[k]` (wider) at `+0x34`, 0 when square. Calls `FUN_0050dd30` (the perspective query on the link at 0x7c9148): without it `+0x20..+0x2c` are 0, `width / tw`, `1 − height / th`, 1; with it 0, 1, 0, 1. `+0x1c` is the product of the two final stored sizes; EAX is the query's answer. XrefsTo: seven call sites — `FUN_0050acc0` (`glide_unit_cel_draw`) at 0x50ace5, then `FUN_0050b0d0` 0x50b126, `FUN_0050b190` 0x50b1e6, `FUN_0050b230` 0x50b258, `FUN_0050b500` 0x50b528, `FUN_0050b690` 0x50b6a9, `FUN_0050b720` 0x50b75e (measured 2026-12-18) | no counterpart found in the tree (measured 2026-12-18) |

## What belongs to it

video-drivers.md's "Src/glSprite.cpp" section describes the record the caller keeps on its stack:
`+0` the cel, `+4` width, `+8` height, `+0xc` / `+0x10` the cel's offsets, `+0x14` / `+0x18` the
texture's size, `+0x1c` its area, `+0x20..+0x2c` the s / t extents, `+0x30` the larger side's log2
and `+0x34` the aspect index. The record is filled by `FUN_0050a260` from the cel before this
routine sizes it, and the draw helpers then project the four corners through `FUN_0050dd60` on the
offsets `FUN_0050dd30` picks. The seven callers are the unit-cel draw
`glide_unit_cel_draw` (`FUN_0050acc0`, slot `+0x80`, run by
`tools/emu/glide_unit_cel_draw.py`) and the slot helpers of the same section: `FUN_0050b0d0`
(slot `+0x84`), `FUN_0050b190` (the fonts, slot `+0x88`), `FUN_0050b230` (slot `+0x8c`),
`FUN_0050b500` (the automap, slot `+0x98`), `FUN_0050b690` (a unit's shadow, slot `+0x90`) and
`FUN_0050b720`. None of those six carries a names.tsv row yet.

## Oracle

`tools/emu/glide_sprite_texture_setup.py` maps the PE image, hooks the perspective query
(answering a configured value and logging the call), reads the two aspect-index tables once from
the image, fills a sentinel record block with the width and height and calls the real function with
EDI at it. The model predicts the hook log, the six integer fields (`+0x14`, `+0x18`, `+0x1c`,
`+0x30`, `+0x34`), the four float fields as raw dwords (`+0x20..+0x2c`), the result and ESP. 18
fixed cases cover the ladder rungs and their edges, the square shapes, the k = 1..3 doublings on
both sides, the negative inputs of the signed compares and the perspective split; 26 planted model
defects are each caught by a fixed case at the default count and at `--count 1` (run 2026-12-18).