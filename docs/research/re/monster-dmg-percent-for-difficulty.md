# Combat: Monster damage percent by difficulty (`FUN_0057c3e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0057c3e0` (61 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0057c3e0` | `monster_dmg_percent_for_difficulty` | 61 bytes (`0x0057c3e0..0x0057c41c`), `__thiscall int(ECX=unit, stack game)`, `RET 4`, leaf function. Returns `100` (`0x64`) for a null unit or non-monster unit (`[unit] != 1`), `0` if monster data (`[unit+0x14]`) or its `monstats` record pointer (`[[unit+0x14]]`) is null, and otherwise zero-extends the byte at `monstats + 0xa0 + u8[game+0x6d]`. Verified by `tools/emu/monster_dmg_percent_for_difficulty.py --mutation-check` | not ported |

## `FUN_0057c3e0` (`monster_dmg_percent_for_difficulty`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0057c3e0..0x0057c3f6` | `test ecx, ecx; cmp [ecx], 1 -> mov eax, 0x64` | return 100 for null or non-monster unit |
| `0x0057c3f7..0x0057c409` | `eax=[ecx+0x14]; eax=[eax]; null -> xor eax, eax` | return 0 when monster data or monstats ptr is null |
| `0x0057c40a..0x0057c41c` | `edx=u8[game+0x6d]; movzx eax, byte ptr [edx+eax+0xa0]` | read unsigned per-difficulty damage percent byte |

## Verification

```sh
cd tools/emu
.venv/bin/python monster_dmg_percent_for_difficulty.py --exe /path/to/game.exe --mutation-check
```
