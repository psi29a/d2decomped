# MONSTERS: MonUMod 41 always_run_ai init (`FUN_005a1330`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005a1330` (50 bytes; cited in `docs/research/re/monsters.md`
and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005a1330` | `mon_umod_41_always_run_ai_init` | 50 bytes (`0x005a1330..0x005a1361`), `__thiscall void(ECX=unit, unused)`, `RET 4`. Returns if `unit == 0`, `[unit] != 1`, or `game = unit_game(unit)` is null. Otherwise calls `FUN_005417d0(ECX=game, EDX=unit, 7, [game+0xa8]+0x4b, 0, 0)` (`RET 0x10`) to schedule event `7` 75 frames ahead. Verified by `tools/emu/mon_umod_41_always_run_ai_init.py --mutation-check` | not ported |

## `FUN_005a1330` (`mon_umod_41_always_run_ai_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005a1330..0x005a1344` | require `unit != 0`, `[unit] == 1`, `game = unit_game(unit) != 0` | guard monster unit and active game pointer |
| `0x005a1345..0x005a1361` | `FUN_005417d0(game, unit, 7, [game+0xa8]+0x4b, 0, 0)` | queue event `7` at `frame + 75` |

## Verification

```sh
cd tools/emu
.venv/bin/python mon_umod_41_always_run_ai_init.py --exe /path/to/game.exe --mutation-check
```
