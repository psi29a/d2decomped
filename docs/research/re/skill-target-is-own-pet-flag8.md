# SKILLS: Skill target own-pet flag-0x08 predicate (`FUN_004c5fa0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004c5fa0` (113 bytes, `SKILLS/SKILLS/Skills.cpp`;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c5fa0` | `skill_target_is_own_pet_flag8` | 113 bytes (`0x004c5fa0..0x004c6010`), `__thiscall int(ECX=owner, unused)`, `RET 4`, three callees (`unit_target_checked`, `FUN_00479150`, `pet_type_of`). Calls `target = unit_target_checked(owner)`; returns `0` if null or `[target] != 1`. Compares `FUN_00479150([target+0xc])` against `owner ? [owner+0xc] : -1`; returns `0` on mismatch. Calls `row_id = pet_type_of([target+0xc])`, validates `0 <= row_id < [tbl+0xbf0]` (`tbl = DAT_00744304`) and `row = [tbl+0xbe8] + row_id * 0xe0`, and returns `1` iff `(byte [row+4] & byte [0x6ce274]) != 0` (`0x08` in `game.exe`), else `0`. Verified by `tools/emu/skill_target_is_own_pet_flag8.py --mutation-check` | not ported |

## `FUN_004c5fa0` (`skill_target_is_own_pet_flag8`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c5fa0..0x004c5fba` | `unit_target_checked(ECX)`; require non-null and `[target] == 1` | fetch target unit and require monster type |
| `0x004c5fbb..0x004c5fd2` | `FUN_00479150([target+0xc]) == (owner ? [owner+0xc] : -1)` | verify target belongs to `owner` |
| `0x004c5fd3..0x004c6010` | `pet_type_of([target+0xc])`, PetType row `[tbl+0xbe8]+id*0xe0`, `(byte [row+4] & 0x08) != 0` | test PetType flag byte bit 3 (`0x08`) |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_target_is_own_pet_flag8.py --exe /path/to/game.exe --mutation-check
```
