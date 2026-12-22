# SKILLS: Client skill blood-trail hit (`FUN_004c7f00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004c7f00` (67 bytes, `SKILLS/SKILLS/?`;
cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c7f00` | `clt_skill_blood_trail_hit` | 67 bytes (`0x004c7f00..0x004c7f42`), `__fastcall int(void *unit, int unused_edx, int unused_arg)`, `RET 4`, three callees (`unit_target_checked`, `monster_flag_4638a0`, `monster_blood_trail`). Calls `target = unit_target_checked(unit)`; returns `0` if `target == NULL` or `monster_flag_4638a0(target) == 0`. Otherwise sets bit `0x40` in `[unit+0xc4]` when `unit != NULL`, calls `monster_blood_trail(ECX=target, EDX=5, flag=0)`, and returns `1`. Verified by `tools/emu/clt_skill_blood_trail_hit.py --mutation-check` | not ported |

## `FUN_004c7f00` (`clt_skill_blood_trail_hit`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c7f00..0x004c7f1f` | `target = unit_target_checked(unit)`; if null or `monster_flag_4638a0(target) == 0` return `0` | validate target and monster flag |
| `0x004c7f20..0x004c7f2a` | if `unit != 0`: `[unit+0xc4] |= 0x40` | set unit flag 0x40 |
| `0x004c7f2b..0x004c7f42` | `monster_blood_trail(target, 5, 0)`; return `1` (`RET 4`) | spawn blood trail and return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python clt_skill_blood_trail_hit.py --exe /path/to/game.exe --mutation-check
```
