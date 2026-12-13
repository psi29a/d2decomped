# FUN_0047e770 — `minipanel_anchor_draw`

One selector in ESI and no callers: XrefsTo for the entry came back empty (measured
2026-12-10). The function computes one anchored position near the centre of the screen
and hands it, plus a zeroed scratch buffer, to the cel draw relay `FUN_004f6480`, which
passes six stack arguments to slot +0x84 of the driver table at `DAT_007c8cc0`
(video-drivers.md). The two flag-selected anchors match the mini-panel row description
in frontier-ring.md (`W/2 + 0x38` single player and `+ 0x23` otherwise, `W/2 − 0x4a − 3`
and `− 0x54 − 3`), which ties the function to the mini-panel family around it.

## The disassembly (0x47e770..0x47e853)

| Address  | Instruction                            | Role                                        |
|----------|----------------------------------------|---------------------------------------------|
| 0x47e776 | `TEST ESI,ESI` / `JZ`                  | a null selector returns immediately         |
| 0x47e786 | `CALL FUN_00681ef0` with 0x48 and 0    | zeroes the frame scratch before anything else (each non-null selector pays for it) |
| 0x47e799 | `MOV [EBP-0x14],ECX`                   | dead store: `[0x7bc960]`, the panel pointer, lands over scratch offsets 52..55 |
| 0x47e79c..0x47e7aa | selector chain on ESI−1          | only 1, 2 and 3 continue; anything else returns after the fill |
| 0x47e7b0 / 0x47e7ec / 0x47e828 | three anchor blocks (selectors 3 / 2 / 1) | x = mid(W) + (flag ? 0x38 : 0x23) − 2; mid(W) − (flag ? 0x4a : 0x54) − 3; mid(W) − 0xcd, each with y = H − 0x2f |
| 0x47e7b0..0x47e84b | pushes into `CALL FUN_004f6480` | scratch pointer, x, y, −1, 5, 0 |

The midpoint comes from a `CDQ`/`SUB`/`SAR 1` chain on `[0x71146c]`, so a negative width
biases it by one; the flag is `DAT_007bc978`, the single-player marker minipanel_cels_load
sets (ui-module-frontier.md).

## The oracle

`tools/emu/minipanel_anchor_draw.py` runs the body for real and hooks two callees.
`FUN_00681ef0` is hooked because unicorn leaves its `STOSD.REP` unrolled — one dword
stored where eighteen belong (measured 2026-12-10) — so the hook performs the fill in
Python with the same dst / val / n reading. `FUN_004f6480` is hooked with its six stack
arguments recorded, since slot +0x84 would start drawing textures otherwise. Each case
sets W, H and the flag (both signs of each), calls with one selector — null, 1..3 and
out-of-range values included — and checks: no call and no fill for a null selector; the
fill's shape for each other selector; the anchor x / y against a Python model of the
midpoint rule including its sign behaviour; the relayed constants −1 / 5 / 0; and the
scratch as zeroes with the dead store's panel pointer at offsets 52..55. Mutants
`flag_ignored`, `swap_selectors`, `scratch_half_zeroed` and `anchor_off_by_two` plant
the flag-blind offsets, selectors 2 and 3 swapped, a half-size fill and a two-pixel slip;
each is caught at the default count and at `--count 1`.