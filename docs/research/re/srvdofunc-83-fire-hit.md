# COMBAT: Fire Hit srvdofunc 83 (`FUN_005caf30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005caf30` (78 bytes; cited in
`docs/research/re/combat.md`, `docs/research/re/monster-ai.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005caf30` | `srvdofunc_83_fire_hit` | 78 bytes (`0x005caf30..0x005caf7d`), fastcall (`ECX = game`, `EDX = unit`, `[ebp+8] = skill_id`, `[ebp+0xc] = skill_lvl`, `ret 8`). Resolves the target via `FUN_00553540(game, unit)`; returns immediately if null. Otherwise calls `FUN_0057d4f0(game, unit, target, 0)`, `FUN_0057c9f0(game, unit, target)`, and `FUN_0056f640(game, unit, skill_id, skill_lvl, 0)`. Verified by `tools/emu/srvdofunc_83_fire_hit.py --mutation-check` | not ported |

## `FUN_005caf30` (`srvdofunc_83_fire_hit`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005caf30..0x005caf4d` | `ebx = FUN_00553540(edi, esi)`; if null return (`ret 8`) | resolve attack target |
| `0x005caf4e..0x005caf63` | `FUN_0057d4f0(edi, esi, ebx, 0)`; `FUN_0057c9f0(edi, esi, ebx)` | apply target hit/damage steps |
| `0x005caf64..0x005caf7d` | `FUN_0056f640(edi, esi, arg0, arg1, 0)`; `ret 8` | finalize skill execution |

## Verification

```sh
cd tools/emu
.venv/bin/python srvdofunc_83_fire_hit.py --exe /path/to/game.exe --mutation-check
```
