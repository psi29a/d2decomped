# UI: HUD mini-panel row hit test (`FUN_0047f190`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047f190` (57 bytes; cited in
`docs/research/re/npc-menu.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047f190` | `hud_mini_panel_hit_test` | 57 bytes (`0x0047f190..0x0047f1c8`), fastcall (`ECX` x, `EDX` y), plain `RET`, leaf function. Reads screen width `W = [0x71146c]` and height `H = [0x711470]`, computes `half_w = W / 2` (signed truncation toward zero), and returns `1` iff `half_w - 0x4a < x < half_w + 0x47` and `H - 0x45 < y < H - 0x32` (the strict signed comparisons), else `0`. Verified by `tools/emu/hud_mini_panel_hit_test.py --mutation-check` | not ported |

## `FUN_0047f190` (`hud_mini_panel_hit_test`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047f190..0x0047f19c` | `eax = [0x71146c]; cdq; sub eax, edx; sar eax, 1` | signed `W / 2` toward zero |
| `0x0047f19d..0x0047f1aa` | `x > half_w - 0x4a` and `x < half_w + 0x47` | horizontal open-interval check |
| `0x0047f1ab..0x0047f1c8` | `y < H - 0x32` and `y > H - 0x45`; return `1` or `0` | vertical open-interval check |

## Verification

```sh
cd tools/emu
.venv/bin/python hud_mini_panel_hit_test.py --exe /path/to/game.exe --mutation-check
```
