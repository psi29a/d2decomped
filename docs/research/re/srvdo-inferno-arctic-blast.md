# Skills: srvdo 19 Inferno / Arctic Blast (`FUN_005c9640`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005c9640` (83 bytes; cited in
`docs/research/re/skill-functions.md` and `docs/research/re/srvdo-quick-strike.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005c9640` | `srvdo_inferno_arctic_blast` | 83 bytes (`0x005c9640..0x005c9692`), stdcall `(skill_id, level)` (`RET 8`): checks `0 <= skill_id < [sgptDataTables+0xba0]`, indexes `skills.txt` row (`stride 0x23c` at `[sgptDataTables+0xb98]`), sign-extends `srvmissilea` (`word [row+0x48]`), checks `0 <= missile < [sgptDataTables+0xb6c]`, and returns `FUN_005c8ca0(skill_id, level, missile)` else 0. Verified by `tools/emu/srvdo_inferno_arctic_blast.py --mutation-check` | not ported |

## `FUN_005c9640` (`srvdo_inferno_arctic_blast`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005c9640..0x005c9659` | `test esi, esi; jl; cmp esi, [edi+0xba0]; jge` | validate skill index against `skills.txt` count |
| `0x005c965a..0x005c9669` | `imul eax, esi, 0x23c; add eax, [edi+0xb98]; je` | compute `skills.txt` row pointer |
| `0x005c966a..0x005c9679` | `movsx eax, word [eax+0x48]; check 0 <= eax < [edi+0xb6c]` | validate `srvmissilea` against `missiles.txt` count |
| `0x005c967a..0x005c9692` | `call 0x5c8ca0(skill, level, missile)` or return `0` (`ret 8`) | dispatch stream missile or fail |

## Verification

```sh
cd tools/emu
.venv/bin/python srvdo_inferno_arctic_blast.py --exe /path/to/game.exe --mutation-check
```
