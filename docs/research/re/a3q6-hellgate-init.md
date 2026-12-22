# QUESTS: Act 3 Q6 hellgate object InitFn 44 (`FUN_005bcbf0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005bcbf0` (108 bytes, `QUESTS/Quests/a3q6.cpp`;
cited in `docs/research/re/quests-act3.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005bcbf0` | `a3q6_hellgate_init` | 108 bytes (`0x005bcbf0..0x005bcc5b`), `__thiscall (ECX=init_ctx)`, plain `RET`, three callees (`FUN_00543640`, `room_level_id`, `FUN_00624690`). Fetches quest `0x14` via `FUN_00543640([ctx+0], 0x14)` and `room_level_id([ctx+8])`. If level is `0x68` (104), sets mode `2` via `FUN_00624690([ctx+4], 2)` and returns without touching quest data. Otherwise, if quest is non-null, loads `data = [quest+0x18]`, writes `byte [data+1] = 1` and `dword [data+4] = (obj ? [obj+0xc] : -1)`, and applies mode `[data+0xc]` via `FUN_00624690(obj, [data+0xc])`. Verified by `tools/emu/a3q6_hellgate_init.py --mutation-check` | not ported |

## `FUN_005bcbf0` (`a3q6_hellgate_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005bcbf0..0x005bcc0a` | `FUN_00543640([ctx+0], 0x14)`, `room_level_id([ctx+8])` | fetch Act 3 Q6 quest record and room level id |
| `0x005bcc0b..0x005bcc1d` | if `level == 0x68`: `FUN_00624690([ctx+4], 2)`; `ret` | level 104 forces mode 2 immediately |
| `0x005bcc1e..0x005bcc5b` | if `quest != 0`: `[data+1]=1`, `[data+4]=obj?[obj+0xc]:-1`, `FUN_00624690(obj, [data+0xc])` | record hellgate id and apply stored quest mode |

## Verification

```sh
cd tools/emu
.venv/bin/python a3q6_hellgate_init.py --exe /path/to/game.exe --mutation-check
```
