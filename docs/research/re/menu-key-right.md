# MENU: Escape-menu Right-key handler (`FUN_0047da90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047da90` (233 bytes; cited in
`menu.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047da90` | `menu_key_right` | 233 bytes (`0x0047da90..0x0047db78`), stdcall (`msg`), `RET 4`, two direct callees (`FUN_004b9a00`, `FUN_00420290`) and two row callbacks (`[row+0x110]` enabled predicate, `[row+0x114]` select callback). Checks `[row+0x110]()` on the selected row (`[0x7bc938]` in `[0x7bc940]`, stride `0x550`). When enabled, increments `[row+0x124]`: type `1` (choice) wraps unsigned values above `[row+0x120]-1` to `0`; type `2` (slider) clamps unsigned values above `[row+0x120]-1` to `[row+0x120]-1`. On change, invokes `[row+0x114](ECX=row, EDX=0)` if non-null and plays sound `1`. Sets `[msg+0x18]=1`, `[msg+0x1c]=0`, and calls `FUN_00420290(msg)`. Verified by `tools/emu/menu_key_right.py --mutation-check` | not ported |

## `FUN_0047da90` (`menu_key_right`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047da90..0x0047dac6` | load selected row, save old `[row+0x124]`, check optional `[row+0x110]()` | gate on row enabled predicate |
| `0x0047dac7..0x0047db28` | dispatch `[row]` == `1` (increment with wrap to `0`) or `2` (increment with clamp to `[row+0x120]-1`) | update choice or slider value |
| `0x0047db29..0x0047db78` | on value change call `[row+0x114](row, 0)` and sound `1`; mark `msg` and call `0x420290(msg)` | notify change and dispatch message |

## Verification

```sh
cd tools/emu
.venv/bin/python menu_key_right.py --exe /path/to/game.exe --mutation-check
```
