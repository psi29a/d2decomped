# GAME: apply join-info strings and scalar globals — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044d5f0` (96 bytes, `GAME/GAME/Game.cpp`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044d5f0` | `game_apply_join_info` | 96 bytes (`0x0044d5f0..0x0044d64f`), fastcall (`ECX=info`), plain `RET`, one callee (`FUN_004135d0`). Compares 2 bytes at `[ECX+0x37]` against `"0\0"` (`0x6d5d64`); when not equal, copies `[ECX+0x37]` to `0x70ef20` via `FUN_004135d0(..., 0x7fffffff)`. Unconditionally copies `[ECX+0x1f]` to `0x7a05dc`, stores `[ECX+0x19] -> [0x7a0610]`, `u16 [ECX+0x1d] -> [0x7a0520]`, `[ECX+0x229] -> [0x7a05c0]`, and returns `[ECX+0x229]`. Verified by `tools/emu/game_apply_join_info.py --mutation-check` | not ported |

## `FUN_0044d5f0` (`game_apply_join_info`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044d5f0..0x0044d619` | `REPE CMPSB` 2 bytes against `0x6d5d64` (`"0\0"`) / `CALL 0x4135d0` | conditionally copy `[ECX+0x37]` to `0x70ef20` |
| `0x0044d61a..0x0044d62c` | `PUSH 0x7fffffff` / `LEA EAX,[EBX+0x1f]` / `PUSH 0x7a05dc` / `CALL 0x4135d0` | unconditionally copy `[ECX+0x1f]` to `0x7a05dc` |
| `0x0044d62d..0x0044d64f` | `MOV [0x7a0610],ECX` / `MOV [0x7a0520],DX` / `MOV [0x7a05c0],EAX` / `RET` | store scalar fields and return `[ECX+0x229]` |

## Verification

```sh
cd tools/emu
.venv/bin/python game_apply_join_info.py --exe /path/to/game.exe --mutation-check
```
