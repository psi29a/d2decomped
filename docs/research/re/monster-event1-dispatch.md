# MONSTER: Unit event 1 handler (`FUN_005a7be0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005a7be0` (62 bytes; cited in
`monster-ai.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005a7be0` | `monster_event1_dispatch` | 62 bytes (`0x005a7be0..0x005a7c1d`), fastcall (`ECX=game`, `EDX=unit`) with 2 unused stack words (`RET 8`), two direct callees (`FUN_005a78a0`, `FUN_005a7b30`) and one indirect callback `[entry+8]`. Reads `mode = [unit+0x10]` (or `0` when `unit == 0`), queries `entry = FUN_005a78a0(unit, mode)`, and calls `monster_skill_reset(game)` (`FUN_005a7b30`) when `entry == 0` or `[entry+8] == 0`; otherwise invokes `[entry+8](ECX=game, EDX=unit)`. Verified by `tools/emu/monster_event1_dispatch.py --mutation-check` | not ported |

## `FUN_005a7be0` (`monster_event1_dispatch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005a7be0..0x005a7bfa` | test `EDX`; load `[EDX+0x10]` or `0`; `CALL 0x5a78a0(unit, mode)` | look up monster mode descriptor |
| `0x005a7bfb..0x005a7c0a` | on null entry or null `[entry+8]`, `PUSH game; CALL 0x5a7b30; RET 8` | fall back to `monster_skill_reset` |
| `0x005a7c0b..0x005a7c1d` | load `[entry+8]`; `ECX=game, EDX=unit; CALL eax; RET 8` | invoke mode event-1 callback |

## Verification

```sh
cd tools/emu
.venv/bin/python monster_event1_dispatch.py --exe /path/to/game.exe --mutation-check
```
