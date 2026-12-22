# MENU: Escape-menu Up-key handler (`FUN_0047d920`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d920` (113 bytes; cited in
`menu.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d920` | `menu_key_up` | 113 bytes (`0x0047d920..0x0047d990`), stdcall (`msg`), `RET 4`, two direct callees (`FUN_004b9a00`, `FUN_00420290`) and optional row predicate `[row+0x110]`. Decrements selected row `[0x7bc938]` (wrapping from `< 0` to `*[0x7bc93c] - 1`), skipping rows in `[0x7bc940]` (stride `0x550`) whose type `[row] == -1` or whose predicate `[row+0x110]()` returns `0`. Plays sound `1` via `FUN_004b9a00(1, 0, 0, 0, 0)`, writes `[msg+0x18] = 1` and `[msg+0x1c] = 0`, and calls `FUN_00420290(msg)`. Verified by `tools/emu/menu_key_up.py --mutation-check` | not ported |

## `FUN_0047d920` (`menu_key_up`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d920..0x0047d965` | decrement `[0x7bc938]` (wrap to `*[0x7bc93c]-1`), loop past `[row]==-1` or `[row+0x110]()==0` | move selection up to previous enabled row |
| `0x0047d966..0x0047d975` | `CALL 0x4b9a00(ECX=1, EDX=0, 0, 0, 0)` | play menu click sound 1 |
| `0x0047d976..0x0047d990` | set `[msg+0x18]=1`, `[msg+0x1c]=0`; `CALL 0x420290(msg)`; `RET 4` | mark message handled and dispatch |

## Verification

```sh
cd tools/emu
.venv/bin/python menu_key_up.py --exe /path/to/game.exe --mutation-check
```
