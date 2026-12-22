# SRC: DirectDraw 8-bit clipped line drawer (`FUN_00512930`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00512930` (281 bytes, `SRC/SRC/?`; cited in
`docs/research/re/stars.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00512930` | `ddraw_draw_line` | 281 bytes (`0x00512930..0x00512a48`), fastcall (`ECX=x0`, `EDX=y0`, stack `x1`, `y1`, `color`, `unused`), `RET 0x10`, leaf. Clips and plots an 8-bit line into `DAT_007c9154` with stride `DAT_007c9138` and bounds `[0, DAT_007c9138) x [0, DAT_007c913c)`. Plots `(x0, y0)` first, then steps `abs(dy)` iterations (Y-major when `abs(dx) < abs(dy)`) or `abs(dx)` iterations (X-major otherwise), advancing the minor axis when `err > major`. Verified by `tools/emu/ddraw_draw_line.py --mutation-check` | not ported |

## `FUN_00512930` (`ddraw_draw_line`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00512930..0x00512976` | compute `dx = x1 - x0`, `dy = y1 - y0`, sign steps `+/-1`, magnitudes `abs(dx)`, `abs(dy)` | line deltas and step directions |
| `0x00512977..0x0051299e` | clip `(x0, y0)` against `DAT_007c9138`/`DAT_007c913c`; write `color` to `DAT_007c9154 + y0*w + x0` | plot start pixel |
| `0x0051299f..0x005129f8` | Y-major loop (`abs(dx) < abs(dy)`): step `y`, accumulate `err += abs(dx)`, step `x` if `err > abs(dy)` | vertical-dominant raster loop |
| `0x005129f9..0x00512a48` | X-major loop (`abs(dx) >= abs(dy)`): step `x`, accumulate `err += abs(dy)`, step `y` if `err > abs(dx)`; `RET 0x10` | horizontal-dominant raster loop |

## Verification

```sh
cd tools/emu
.venv/bin/python ddraw_draw_line.py --exe /path/to/game.exe --mutation-check
```
