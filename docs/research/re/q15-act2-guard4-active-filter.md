# QUESTS: Act 2 Guard 4 gossip Q15_ActiveFilter — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0059e2c0` (103 bytes, `QUESTS/QUESTS/?`; cited in
`quests-act2.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0059e2c0` | `q15_act2_guard4_active_filter` | 103 bytes (`0x0059e2c0..0x0059e326`), fastcall (`ECX=quest`, `EDX=npc_id`, stack `player, a1, a2`, `RET 0xc`), two callees (`FUN_006221a0`, `FUN_0065c310`). Returns `0` unless `npc_id == 0x179`. Loads `qflags = [player_data(player) + 0x10 + 4 * u8 [game+0x6d]]` (`game = [quest+4]`). Returns `1` when `FUN_0065c310(qflags, 0x1e, 0) == 0` and `FUN_0065c310(qflags, 0x1e, 0xd) == 0`, or when `FUN_0065c310(qflags, 9, 0xd) == 1` and `FUN_0065c310(qflags, 0x1e, 0) == 0`; otherwise `0`. Verified by `tools/emu/q15_act2_guard4_active_filter.py --mutation-check` | not ported |

## `FUN_0059e2c0` (`q15_act2_guard4_active_filter`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0059e2c0..0x0059e2df` | `CMP EDX,0x179` / `CALL 0x6221a0(player)` / `MOVZX ECX,[ESI+0x6d]` / `MOV ESI,[EAX+ECX*4+0x10]` | gate on NPC `0x179` and select difficulty quest-flag table |
| `0x0059e2e0..0x0059e302` | `CALL 0x65c310(qflags, 0x1e, 0)` / `CALL 0x65c310(qflags, 0x1e, 0xd)` / `MOV AL,1` | active when slot `0x1e` is neither Completed nor JustCompleted |
| `0x0059e303..0x0059e326` | `CALL 0x65c310(qflags, 9, 0xd)` / `CMP EAX,1` / `CALL 0x65c310(qflags, 0x1e, 0)` / `XOR AL,AL` | fallback: active when Radament (`9`) JustCompleted equals 1 and slot `0x1e` bit 0 is 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python q15_act2_guard4_active_filter.py --exe /path/to/game.exe --mutation-check
```
