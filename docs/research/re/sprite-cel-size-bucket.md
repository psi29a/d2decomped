# FUN_006b5cf0 — `sprite_cel_size_bucket`

video-drivers.md's sprite-driver table reads it: "The texture's size: square, 32
when both sides fit, else 128, else 256 (a larger cel leaves it unset)", and adds that its s and t floats
span 0..1; the quad-blit row next to it names it again as "the size
bucket" on its way through `FUN_006b9860`'s corners. The blitters call it with
the texture record in EAX right before drawing: `FUN_006b6730` (sprite_quad_cull_blit),
`FUN_006b6b40`, `FUN_006b6bf0`, `FUN_006b6c90`, `FUN_006b6ee0`, `FUN_006b7000`
and `FUN_006b7090` — the same seven names.tsv lists as callers of the texture
cache entry function at 006b5d40.

## The disassembly (0x6b5cf0..0x6b5d3d, EAX the record, plain RET)

| Address   | Instruction                              | Reading                                                |
|-----------|------------------------------------------|--------------------------------------------------------|
| 0x6b5cf8  | `CMP ECX,EDX` / `JG`, then `JLE`         | signed bucket tests: 32 needs both sides at or below it |
| 0x6b5d01  | the same pair for 128                    | the next bucket up                                     |
| 0x6b5d0f  | the same pair for 256, `JG` past the store | larger than that leaves the fields unset               |
| 0x6b5d1d  | `MOV [EAX+0x14],EDX` / `[EAX+0x18]`      | the bucket lands in both size fields                   |
| 0x6b5d23  | `MOV ECX,[EAX+0x18]`, `IMUL [EAX+0x14]`  | the product of the two fields, current or old values   |
| 0x6b5d26  | `FLDZ`, `FST [+0x20]`, `FLD1`, `FST [+0x24]` | 0.0 then 1.0 into +0x20 and +0x24                    |
| 0x6b5d34  | `FSTP [+0x2c]`, `FSTP [+0x28]`           | 1.0 then 0.0 into +0x2c and +0x28 — the s/t span       |
| 0x6b5d3a  | `MOV [EAX+0x1c],ECX`                     | the product's home                                     |

The comparisons are signed, so a side with its top bit set fits each bucket;
the float writes and the product run on both paths — stored or not. EAX keeps
the record pointer; nothing else is touched.

## The oracle

`tools/emu/sprite_cel_size_bucket.py` scripts records whose size fields start
as sentinels and whose float slots hold junk, then models the bucket chain, the
product and the four floats. Fixed cases cover both sides small, the equality
boundary, one side past its bucket, a mid-range pair, an oversized pair leaving
the fields unset and a negative side; random cases mix signed sides around zero
with oversized values. Run `cd tools/emu && .venv/bin/python sprite_cel_size_bucket.py --exe /path/to/game.exe --mutation-check --count 60` and `--count 1` (2026-12-17): six planted defects — unsigned comparisons, only the
first side checked, strict boundaries, the largest bucket winning, the product
taken from the old fields and the floats skipped on the unset path — each
diverge on a fixed case. Checks game.exe
only.