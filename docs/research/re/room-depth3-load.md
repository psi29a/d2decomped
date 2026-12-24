# DRLG: Room depth-3 loader callback (`FUN_0061b320`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0061b320` (57 bytes; cited in
`docs/research/re/drlg.md`, `docs/research/re/monsters.md`, and
`docs/research/re/room-depth-visit.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0061b320` | `room_depth3_load` | 57 bytes (`0x0061b320..0x0061b358`), `__thiscall void(ECX=room)`, `RET`, three callees (`FUN_0066f240`, `FUN_00667890`, `FUN_0061b210`). Calls `FUN_0066f240(room)` when `([room+0x28] & 0x01000000) == 0`. Calls `FUN_00667890(room)` when `[room+0x48] == 2` and `([room+0x28] & 0x02000000) == 0`. Calls `FUN_0061b210(EAX=room, BL=3)` when unsigned `byte [room+0x44] > 3`. Verified by `tools/emu/room_depth3_load.py --mutation-check` | not ported |

## `FUN_0061b320` (`room_depth3_load`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0061b320..0x0061b331` | test `[esi+0x28], 0x1000000`; `call 0x66f240` | load room DT1 list if not loaded |
| `0x0061b332..0x0061b347` | `[esi+0x48] == 2` and `([esi+0x28] & 0x2000000) == 0`; `call 0x667890` | load preset units for preset room |
| `0x0061b348..0x0061b358` | `bl = 3; cmp byte [esi+0x44], bl; jbe`; `FUN_0061b210(EAX=esi, BL=3)` | clamp depth byte down to 3 if above 3 |

## Verification

```sh
cd tools/emu
.venv/bin/python room_depth3_load.py --exe /path/to/game.exe --mutation-check
```
