# SRC: Frontend Battle.net poll callback B (`FUN_0043b940`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043b940` (88 bytes, `SRC/SRC/?`; cited in
`frontend-mainmenus.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043b940` | `frontend_bnet_poll_b` | 88 bytes (`0x0043b940..0x0043b997`), stdcall (1 unused arg), `RET 4`, returns `1`. Direct callees `FUN_004f9190` and `read_dword_779974` (`FUN_0042f6d0`); indirect calls through `[0x77abf0]` at `+0xa0`, `+0x68`, and `+0x10`. Calls `[vtbl+0xa0](ECX=&local)` and invokes `FUN_004f9190()` when nonzero. Then calls `[vtbl+0x10]()` followed by `FUN_004f9190()` unless `[0x77ac04] == 0`, `[vtbl+0x68]() != 0`, and `read_dword_779974() == 0`. Verified by `tools/emu/frontend_bnet_poll_b.py --mutation-check` | not ported |

## `FUN_0043b940` (`frontend_bnet_poll_b`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043b940..0x0043b95c` | `CALL [vtbl+0xa0](&local)`; if nonzero `CALL 0x4f9190` | poll slot `+0xa0` and flush on nonzero |
| `0x0043b95d..0x0043b97c` | check `[0x77ac04] == 0`, `[vtbl+0x68]() != 0`, `read_dword_779974() == 0` | skip slot `+0x10` only when idle gate holds |
| `0x0043b97d..0x0043b997` | `CALL [vtbl+0x10]`; `CALL 0x4f9190`; return `1` (`RET 4`) | run slot `+0x10`, flush, return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python frontend_bnet_poll_b.py --exe /path/to/game.exe --mutation-check
```
