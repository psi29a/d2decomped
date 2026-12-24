# CLIENT: Unregister three main-window handler tables (`FUN_0044dce0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044dce0` (58 bytes; sibling of
`handler_tables_install` at `0x0044dd20`, cited in
`docs/research/re/handler-tables-install.md` and `docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044dce0` | `handler_tables_remove` | 58 bytes (`0x0044dce0..0x0044dd19`), `void()`, `RET`, two callees (`window_handle_get` at `0x004f59a0`, `FUN_00451e10`). For the three pairs `(1, 0x0070f2c4)`, `(2, 0x0070f348)`, and `(2, 0x0070f360)`, fetches `hwnd = window_handle_get()` (bare `RET`) and calls `FUN_00451e10(ECX=hwnd, EDX=table, count)` (`RET 4`). Verified by `tools/emu/handler_tables_remove.py --mutation-check` | not ported |

## `FUN_0044dce0` (`handler_tables_remove`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044dce0..0x0044dcf2` | `push 1`; `window_handle_get()`; `FUN_00451e10(hwnd, 0x70f2c4, 1)` | remove first handler table |
| `0x0044dcf3..0x0044dd05` | `push 2`; `window_handle_get()`; `FUN_00451e10(hwnd, 0x70f348, 2)` | remove second handler table |
| `0x0044dd06..0x0044dd19` | `push 2`; `window_handle_get()`; `FUN_00451e10(hwnd, 0x70f360, 2)`; `ret` | remove third handler table |

## Verification

```sh
cd tools/emu
.venv/bin/python handler_tables_remove.py --exe /path/to/game.exe --mutation-check
```
