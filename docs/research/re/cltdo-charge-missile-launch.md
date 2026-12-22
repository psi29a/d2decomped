# SKILLS: Charge-up missile launcher (`FUN_004e3a30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004e3a30` (113 bytes; cited in
`docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e3a30` | `cltdo_charge_missile_launch` | 113 bytes (`0x004e3a30..0x004e3aa0`), fastcall (`ECX=unit`, `EDX=skill_id`, stack `level`), `RET 0x4`, two callees (`skill_charge_missile_pick`, `missile_make_default_point`). Validates `skill_id` against `DAT_00744304+0xba0` and computes the `Skills.txt` row (`+0xb98`, stride `0x23c`), returning 0 on out-of-range. Calls `skill_charge_missile_pick(ECX=unit, EAX=row)` and validates the returned `missile_id` against `[0, +0xb6c)`. Sets bit `0x40` in `[unit+0xc4]` when `unit != 0`, calls `missile_make_default_point(unit, missile_id, skill_id, level)`, and returns `1` if nonzero else `0`. Verified by `tools/emu/cltdo_charge_missile_launch.py --mutation-check` | not ported |

## `FUN_004e3a30` (`cltdo_charge_missile_launch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004e3a30..0x004e3a5a` | bounds-check `skill_id` against `DAT_00744304+0xba0`; compute `Skills` row | resolve skill table entry |
| `0x004e3a5b..0x004e3a73` | `CALL skill_charge_missile_pick(ECX=unit, EAX=row)`; validate against `+0xb6c` | select missile for current charge count |
| `0x004e3a74..0x004e3aa0` | if `unit != 0` `or [unit+0xc4], 0x40`; `CALL missile_make_default_point`; normalize to `0/1`; `RET 0x4` | flag unit and spawn missile |

## Verification

```sh
cd tools/emu
.venv/bin/python cltdo_charge_missile_launch.py --exe /path/to/game.exe --mutation-check
```
