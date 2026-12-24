# SKILLS: Skill target flag-0x40 and blood trail (`FUN_004c7cb0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004c7cb0` (50 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c7cb0` | `skill_target_blood_trail` | 50 bytes (`0x004c7cb0..0x004c7cdf`), `__thiscall int(ECX=unit, unused)`, `RET 4`. Calls `target = unit_target_checked(unit)`; returns `0` if null. Otherwise sets `[unit+0xc4] |= 0x40` when `unit != 0`, calls `monster_blood_trail(ECX=target, EDX=5, 0)` (`RET 4`), and returns `1`. Verified by `tools/emu/skill_target_blood_trail.py --mutation-check` | not ported |

## `FUN_004c7cb0` (`skill_target_blood_trail`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c7cb0..0x004c7cbf` | `target = unit_target_checked(ECX)`; return `0` if null | resolve skill target unit |
| `0x004c7cc0..0x004c7cca` | if `unit != 0`: `[unit+0xc4] |= 0x40` | set bit `0x40` in unit flag field `+0xc4` |
| `0x004c7ccb..0x004c7cdf` | `monster_blood_trail(target, 5, 0)`; return `1` | emit 5 blood trail particles (flag `0`) and return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_target_blood_trail.py --exe /path/to/game.exe --mutation-check
```
