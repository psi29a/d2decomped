# UNIT: Monster unique mod 26 callback (`FUN_004acd70`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004acd70` (62 bytes, `UNIT/UNIT/MonUnique.cpp`;
cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004acd70` | `mon_unique_mod26` | 62 bytes (`0x004acd70..0x004acdad`), `__fastcall void(void *unit, int unused, int flag)`, `RET 4`, three callees (`FUN_00647280`, `FUN_006439f0`, `FUN_00644340`). When `flag != 0`, calls `FUN_00647280(unit, 0xb8, 1, 1, 0x6da4b0, 0x157)` (`.\UNIT\MonUnique.cpp` line `0x157`), fetches `p = FUN_006439f0(ECX=unit, EDX=0xb8)`, and calls `FUN_00644340(p, 4)`. When `flag == 0`, returns without calling any helper. Verified by `tools/emu/mon_unique_mod26.py --mutation-check` | not ported |

## `FUN_004acd70` (`mon_unique_mod26`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004acd70..0x004acd7b` | test `[ebp+8] != 0`; branch to epilogue if zero | guard on unique flag |
| `0x004acd7c..0x004acd94` | `FUN_00647280(unit, 0xb8, 1, 1, 0x6da4b0, 0x157)` | attach state 0xb8 stat list |
| `0x004acd95..0x004acdad` | `FUN_00644340(FUN_006439f0(unit, 0xb8), 4)`; `RET 4` | apply mod value 4 |

## Verification

```sh
cd tools/emu
.venv/bin/python mon_unique_mod26.py --exe /path/to/game.exe --mutation-check
```
