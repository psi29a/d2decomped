# UI: Panel rectangle mouse hit-test dispatcher (`FUN_00489060`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00489060` (78 bytes; cited in
`docs/research/re/act1-end.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00489060` | `panel_rect_hit_dispatch` | 78 bytes (`0x00489060..0x004890ad`), stdcall (`[ebp+8] = msg`, `ret 4`). Reads `x = u16([msg+0xc])` and `y = u16([msg+0xe])`, stores them to `DAT_007bca4c` and `DAT_007bcbd8` before testing, and tests signed `DAT_007bcaa0 <= x < DAT_007bcaa4` and `DAT_007bcaa8 <= y <= DAT_007bcaac`. If inside, calls `FUN_004873a0(msg)` and returns `1`; otherwise returns `0`. Verified by `tools/emu/panel_rect_hit_dispatch.py --mutation-check` | not ported |

## `FUN_00489060` (`panel_rect_hit_dispatch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00489060..0x0048907e` | extract `x`/`y` from `msg+0xc/+0xe`; store to `0x7bca4c`/`0x7bcbd8` | latch pointer coordinates |
| `0x0048907f..0x00489098` | signed bounds check `[left, right)` x `[top, bottom]` | asymmetric rect hit test |
| `0x00489099..0x004890ad` | hit: `FUN_004873a0(msg)` + return `1`; miss: return `0` | dispatch or pass through |

## Verification

```sh
cd tools/emu
.venv/bin/python panel_rect_hit_dispatch.py --exe /path/to/game.exe --mutation-check
```
