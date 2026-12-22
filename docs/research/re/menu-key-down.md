# MENU: Escape-menu Down-key handler (`FUN_0047d8a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d8a0` (118 bytes; cited in
`menu.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d8a0` | `menu_key_down` | 118 bytes (`0x0047d8a0..0x0047d915`), stdcall (`msg`), `RET 4`, two direct callees (`FUN_004b9a00`, `FUN_00420290`) and optional row predicate `[row+0x110]`. Increments selected row `[0x7bc938]` (wrapping past `*[0x7bc93c] - 1` to `0`), skipping rows in `[0x7bc940]` (stride `0x550`) whose type `[row] == -1` or whose predicate `[row+0x110]()` returns `0`. Plays sound `1` via `FUN_004b9a00(1, 0, 0, 0, 0)`, writes `[msg+0x18] = 1` and `[msg+0x1c] = 0`, and calls `FUN_00420290(msg)`. Verified by `tools/emu/menu_key_down.py --mutation-check` | not ported |

## `FUN_0047d8a0` (`menu_key_down`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d8a0..0x0047d8ea` | increment `[0x7bc938]` (wrap to `0` past `*[0x7bc93c]-1`), loop past `[row]==-1` or `[row+0x110]()==0` | move selection down to next enabled row |
| `0x0047d8eb..0x0047d8fa` | `CALL 0x4b9a00(ECX=1, EDX=0, 0, 0, 0)` | play menu click sound 1 |
| `0x0047d8fb..0x0047d915` | set `[msg+0x18]=1`, `[msg+0x1c]=0`; `CALL 0x420290(msg)`; `RET 4` | mark message handled and dispatch |

## Verification

```sh
cd tools/emu
.venv/bin/python menu_key_down.py --exe /path/to/game.exe --mutation-check
```
