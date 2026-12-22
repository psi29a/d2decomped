# QUESTS: Act 2 Quest 4 object mode sync (`FUN_0059b7d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0059b7d0` (74 bytes, `QUESTS/Quests/a2q4.cpp`;
cited in `docs/research/re/quests-act2.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0059b7d0` | `a2q4_quest_obj_sync` | 74 bytes (`0x0059b7d0..0x0059b819`), `__fastcall void(void *ctx)`, plain `RET`, three callees (`FUN_00543640`, `FUN_00624690`, `FUN_00623830`). Fetches quest record `q = FUN_00543640([ctx+0], 0xb)`; returns early if null. Loads `qdata = [q+0x18]`, calls `FUN_00624690([ctx+4], *(uint16_t*)(qdata+0x40))`, stores `[unit+0xc]` (or `0xffffffff` when `[ctx+4] == NULL`) at `[qdata+0x38]`, and calls `FUN_00623830([ctx+4])` when `*(uint16_t*)(qdata+0x40) == 2`. Verified by `tools/emu/a2q4_quest_obj_sync.py --mutation-check` | not ported |

## `FUN_0059b7d0` (`a2q4_quest_obj_sync`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0059b7d0..0x0059b7e2` | `q = FUN_00543640([ctx+0], 0xb)`; return if null | look up Act 2 Quest 4 record |
| `0x0059b7e3..0x0059b7f4` | `qdata = [q+0x18]`, `FUN_00624690([ctx+4], u16[qdata+0x40])` | apply quest object mode |
| `0x0059b7f5..0x0059b819` | store `unit ? [unit+0xc] : -1` at `[qdata+0x38]`; if `u16[qdata+0x40] == 2` call `FUN_00623830(unit)`; `RET` | record unit id and trigger mode-2 update |

## Verification

```sh
cd tools/emu
.venv/bin/python a2q4_quest_obj_sync.py --exe /path/to/game.exe --mutation-check
```
