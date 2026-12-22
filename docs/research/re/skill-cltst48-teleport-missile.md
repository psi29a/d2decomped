# Skill cltst 48 teleport missile starter (`FUN_004f0350`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004f0350` (108 bytes;
cited in `docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f0350` | `skill_cltst48_teleport_missile` | 108 bytes (`0x004f0350..0x004f03bb`), `__fastcall int(unit, skill_id, level)`, `RET 4`, three callees (`FUN_0045ae20`, `FUN_0045adf0`, `FUN_004cdb40`). Validates `0 <= skill_id < [tbl+0xba0]` (`tbl = DAT_00744304`) and computes `row = [tbl+0xb98] + skill_id * 0x23c`, returning `0` on out-of-range or null row. Otherwise reads `missile = sext16([row+0xea])` (`cltmissilea`); if `0 <= missile < [tbl+0xb6c]`, fetches coordinates via `FUN_0045ae20(unit)` and `FUN_0045adf0(unit)` and calls `FUN_004cdb40(ECX=unit, EDX=missile, x, y, skill_id, level)`. Returns `1`. Verified by `tools/emu/skill_cltst48_teleport_missile.py --mutation-check` | not ported |

## `FUN_004f0350` (`skill_cltst48_teleport_missile`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004f0350..0x004f037e` | check `0 <= skill_id < [tbl+0xba0]`, `row = [tbl+0xb98] + skill_id * 0x23c`; else return `0` | look up skills.txt row |
| `0x004f037f..0x004f0392` | `esi = sext16([row+0xea])`; skip spawn if `esi < 0` or `esi >= [tbl+0xb6c]` | validate `cltmissilea` index |
| `0x004f0393..0x004f03bb` | `y = FUN_0045ae20(unit)`, `x = FUN_0045adf0(unit)`, `FUN_004cdb40(unit, esi, x, y, skill_id, level)`; return `1` | spawn teleport missile and return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_cltst48_teleport_missile.py --exe /path/to/game.exe --mutation-check
```
