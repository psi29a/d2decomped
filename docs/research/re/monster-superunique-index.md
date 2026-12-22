# MONSTERS: Monster SuperUnique index getter (`FUN_005a03a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005a03a0` (51 bytes; cited in `docs/research/re/drops.md`,
`docs/research/re/quests-act1.md`, and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005a03a0` | `monster_superunique_index` | 51 bytes (`0x005a03a0..0x005a03d2`), custom `int(EDX=unit)`, `RET`. Returns `-1` when `unit == 0`, `[unit] != 1`, `data = [unit+0x14]` is null, or `(byte [data+0x16] & 2) == 0`. Otherwise returns sign-extended `int16_t [data+0x26]`. Verified by `tools/emu/monster_superunique_index.py --mutation-check` | not ported |

## `FUN_005a03a0` (`monster_superunique_index`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005a03a0..0x005a03b7` | require `unit != 0`, `[unit] == 1`, `data != 0`, `(byte [data+0x16] & 2) != 0` | validate superunique monster |
| `0x005a03c7..0x005a03d2` | `movzx eax, word [eax+0x26]; movsx eax, ax` / `or eax, -1` | return signed 16-bit SuperUniques index or `-1` |

## Verification

```sh
cd tools/emu
.venv/bin/python monster_superunique_index.py --exe /path/to/game.exe --mutation-check
```
