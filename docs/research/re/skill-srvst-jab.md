# Jab server start handler (`FUN_005da8f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005da8f0` (66 bytes; cited in `docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005da8f0` | `skill_srvst_jab` | 66 bytes (`0x005da8f0..0x005da931`), `__fastcall` (`ECX` = game, `EDX` = unit, `[ESP+4]` = `skill_id`, `[ESP+8]` = `slvl` unused), `RET 8`. Validates `0 <= skill_id < sgptDataTables->nSkills` (`[DAT_00744304 + 0xba0]`) and non-null `skills.txt` record (`base + skill_id * 0x23c`), then calls `FUN_00553540(game, unit)` and returns `1` if a target exists else `0`. Verified by `tools/emu/skill_srvst_jab.py --mutation-check` | not ported |

## `FUN_005da8f0` (`skill_srvst_jab`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005da8f0..0x005da91d` | bounds check `skill_id`, compute `[esi+0xb98] + skill_id * 0x23c`, return `0` if invalid or null | validate `skills.txt` record |
| `0x005da920..0x005da931` | `push edx`; `push ecx`; `call 0x553540`; `neg eax; sbb eax, eax; neg eax`; `ret 8` | resolve target and normalize to `0`/`1` |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_srvst_jab.py --exe /path/to/game.exe --mutation-check
```
