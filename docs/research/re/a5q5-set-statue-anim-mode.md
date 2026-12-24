# QUESTS: Act 5 Q5 Ancient statue animation mode — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0058d0c0` (80 bytes, `QUESTS/Quests/a5q5.cpp`; cited
in `quests-act5.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0058d0c0` | `a5q5_set_statue_anim_mode` | 80 bytes (`0x0058d0c0..0x0058d10f`), custom regcall (`EAX=init_ctx`, `EDX=quest_state`), plain `RET`, one callee (`FUN_00624690`). Reads `obj = [EAX+4]` and `classId = obj ? [obj+4] : -1`, then calls `FUN_00624690(obj, mode)` with `[EDX+0x34]` for `0x1da` (Korlic), `[EDX+0x30]` for `0x1db` (Talic), or `[EDX+0x38]` for `0x1dc` (Madawc). Verified by `tools/emu/a5q5_set_statue_anim_mode.py --mutation-check` | not ported |

## `FUN_0058d0c0` (`a5q5_set_statue_anim_mode`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0058d0c0..0x0058d0ce` | `MOV ECX,[EAX+4]` / `TEST ECX,ECX` / `OR EAX,-1` or `MOV EAX,[ECX+4]` | extract statue unit and its class ID (`-1` if null) |
| `0x0058d0cf..0x0058d10f` | `SUB EAX,0x1da` / `SUB EAX,1` / `SUB EAX,1` / `MOV EAX,[EDX+EAX*4+0x30]` / `CALL 0x624690` | map `0x1da -> slot 1`, `0x1db -> slot 0`, `0x1dc -> slot 2`; return without calling otherwise |

## Verification

```sh
cd tools/emu
.venv/bin/python a5q5_set_statue_anim_mode.py --exe /path/to/game.exe --mutation-check
```
