# Skills: client target test for Psychic Hammer / Dragon Flight (`FUN_004f2010`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004f2010` (79 bytes; cited in
`docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f2010` | `skill_cltst_psychic_dflight` | 79 bytes (`0x004f2010..0x004f205e`), `int __fastcall(void *unit, uint32_t unused, uint32_t arg)`, `RET 4`. Fetches target via `FUN_004648f0(unit)`; requires non-null target, neither room in town (`FUN_00620bb0` + `FUN_0061ab00`), `target->type <= 1`, and returns `FUN_00465c60(unit, target) != 0 ? 1 : 0`. Verified by `tools/emu/skill_cltst_psychic_dflight.py --mutation-check` | not ported |

## `FUN_004f2010` (`skill_cltst_psychic_dflight`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004f2010..0x004f201e` | `call 0x4648f0; test esi, esi; je fail` | get target unit |
| `0x004f201f..0x004f203e` | `0x620bb0` + `0x61ab00` on `unit` and `target` | reject if either room is in town |
| `0x004f203f..0x004f205e` | `cmp [esi], 1; ja fail; call 0x465c60; neg/sbb/neg; ret 4` | require player/monster and normalize to 0/1 |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_cltst_psychic_dflight.py --exe /path/to/game.exe --mutation-check
```
