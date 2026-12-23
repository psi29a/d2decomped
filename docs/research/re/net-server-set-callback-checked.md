# D2Net/Server: Checked callback setter (`FUN_0052c0a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052c0a0` (63 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052c0a0` | `net_server_set_callback_checked` | 63 bytes (`0x0052c0a0..0x0052c0de`), `__stdcall void(cb, guard)`, `RET 8`, three callees (`assert_caller_address`, `FUN_00408a60`, `FUN_00681e09`). Asserts fatally at line `0x15b` when `cb == 0`; otherwise stores `cb` in `DAT_00883d38` and asserts fatally at line `0x15d` when `guard == 0`. Verified by `tools/emu/net_server_set_callback_checked.py --mutation-check` | not ported |

## `FUN_0052c0a0` (`net_server_set_callback_checked`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052c0a0..0x0052c0c8` | `if (!cb) assert(line 0x15b) + exit(-1)` | require non-null callback |
| `0x0052c0c9..0x0052c0da` | `[0x883d38]=cb; if (!guard) assert(line 0x15d) + exit(-1)` | store callback and require non-null second argument |
| `0x0052c0db..0x0052c0de` | `pop ebp; ret 8` | return after storing callback |

## Verification

```sh
cd tools/emu
.venv/bin/python net_server_set_callback_checked.py --exe /path/to/game.exe --mutation-check
```
