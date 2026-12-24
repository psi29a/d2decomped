# QUESTS: Act 5 Ancients' Altar object init (`FUN_0058d240`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0058d240` (58 bytes; cited in
`docs/research/re/quests-act5.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0058d240` | `objects_init_fn72_ancients_altar` | 58 bytes (`0x0058d240..0x0058d279`), `__thiscall void(ECX=init_arg)`, `RET`, two callees (`FUN_00543640`, `FUN_00624690`). Looks up quest `0x23` via `FUN_00543640([init_arg], 0x23)`; returns if null. Writes `[obj+0xc]` (or `-1` if `obj == NULL`, where `obj = [init_arg+4]`) to `[[quest+0x18]+0x50]`, then calls `FUN_00624690(obj, [[quest+0x18]+0x4c])`. Verified by `tools/emu/objects_init_fn72_ancients_altar.py --mutation-check` | not ported |

## `FUN_0058d240` (`objects_init_fn72_ancients_altar`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0058d240..0x0058d252` | `FUN_00543640([esi], 0x23)`; return if null | fetch Act 5 Ancients quest record |
| `0x0058d253..0x0058d267` | `ecx = obj ? [obj+0xc] : -1`; `[[eax+0x18]+0x50] = ecx` | record altar object GUID (or `-1`) |
| `0x0058d268..0x0058d279` | `FUN_00624690([esi+4], [[eax+0x18]+0x4c])`; `ret` | apply stored altar mode to object |

## Verification

```sh
cd tools/emu
.venv/bin/python objects_init_fn72_ancients_altar.py --exe /path/to/game.exe --mutation-check
```
