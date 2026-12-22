# SKILLS: Skill calc rand(lo, hi) builtin (`FUN_00643700`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00643700` (51 bytes; cited in `docs/research/re/skills.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00643700` | `skill_calc_rand` | 51 bytes (`0x00643700..0x00643732`), `__fastcall int(ECX=lo, EDX=hi, unused, ctx)`, `RET 8`. Returns `0` when `ctx == 0`. If signed `lo >= hi`, returns `lo`. Otherwise calls `seed_rand_below([ctx]+0x20, hi - lo + 1)` and returns `lo + r`. Verified by `tools/emu/skill_calc_rand.py --mutation-check` | not ported |

## `FUN_00643700` (`skill_calc_rand`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00643700..0x00643711` | if `ctx == 0`: return `0` | null context guard |
| `0x00643712..0x00643721` | `ecx = [ctx] + 0x20`; if signed `lo >= hi`: return `lo` | seed pointer and degenerate range guard |
| `0x00643722..0x00643732` | `seed_rand_below(ecx, hi - lo + 1) + lo` | inclusive random draw in `[lo, hi]` |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_calc_rand.py --exe /path/to/game.exe --mutation-check
```
