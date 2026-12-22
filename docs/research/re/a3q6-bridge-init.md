# QUESTS: Act 3 Q6 bridge object InitFn 45 (`FUN_005bcb90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005bcb90` (93 bytes, `QUESTS/Quests/a3q6.cpp`;
cited in `docs/research/re/quests-act3.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005bcb90` | `a3q6_bridge_init` | 93 bytes (`0x005bcb90..0x005bcbec`), `__thiscall (ECX=init_ctx)`, plain `RET`, three callees (`FUN_00543640`, `FUN_00624690`, `FUN_005417d0`). Looks up quest `0x14` via `FUN_00543640([ctx+0], 0x14)`; if null returns immediately. Otherwise loads `data = [quest+0x18]`, writes `byte [data+2] = 1` and `dword [data+8] = (obj ? [obj+0xc] : -1)`, applies mode `[data+0x10]` via `FUN_00624690(obj, [data+0x10])`, and if `[data+0x10] != 2` schedules event `7` at `[game+0xa8] + 0x14` via `FUN_005417d0(game, obj, 7, frame, 0, 0)`. Verified by `tools/emu/a3q6_bridge_init.py --mutation-check` | not ported |

## `FUN_005bcb90` (`a3q6_bridge_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005bcb90..0x005bcba2` | `FUN_00543640(ECX=[ctx+0], EDX=0x14)`; if null return | fetch Act 3 Q6 quest record |
| `0x005bcba3..0x005bcbc9` | `[data+2]=1`, `[data+8]=obj?[obj+0xc]:-1`, `FUN_00624690(obj, [data+0x10])` | mark bridge spawned, record unit id, set object mode |
| `0x005bcbca..0x005bcbec` | if `[data+0x10] != 2`: `FUN_005417d0(game, obj, 7, [game+0xa8]+0x14, 0, 0)` | schedule bridge raise timer event 7 twenty frames out |

## Verification

```sh
cd tools/emu
.venv/bin/python a3q6_bridge_init.py --exe /path/to/game.exe --mutation-check
```
