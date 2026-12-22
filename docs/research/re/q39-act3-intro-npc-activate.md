# QUESTS: Act 3 intro Q39_Callback00_NpcActivate — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005b6d30` (157 bytes, `QUESTS/QUESTS/?`; cited in
`quests.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005b6d30` | `q39_act3_intro_npc_activate` | 157 bytes (`0x005b6d30..0x005b6dcc`), fastcall (`ECX=quest`, `EDX=ev_ctx`), plain `RET`, two callees (`FUN_005723c0`, `FUN_00543790`) plus jump table at `0x005b6dd0` / `0x005b6de8`. Reads `npc_id = [npc+4]` (`-1` if `[ev+8] == 0`) and `pclass = [player+4]` (`-1` if `[ev+0xc] == 0`). Accepts six Act 3 NPCs with matched player class: `0xf5` -> `7`, `0xfc` -> `0`, `0xfe` -> `2`, `0xff` -> `3`, `0x108` -> `4`, `0x129` -> `7`. When `FUN_005723c0(player, [ev+0], npc_id) == 0`, calls `FUN_00543790(quest, [ev+0x14], npc_id, 1 if pclass == match_class else 0)`. Verified by `tools/emu/q39_act3_intro_npc_activate.py --mutation-check` | not ported |

## `FUN_005b6d30` (`q39_act3_intro_npc_activate`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005b6d30..0x005b6d62` | extract `npc_id` from `[ev+8]+4` and `pclass` from `[ev+0xc]+4` (or `-1` when null) | load NPC and player class ids |
| `0x005b6d63..0x005b6d97` | range `0xf5..0x129` / index table `0x5b6de8` / jump table `0x5b6dd0` | select matched class for the 6 Act 3 NPCs; exit for others |
| `0x005b6d98..0x005b6dcc` | `CALL 0x5723c0(player, game, npc_id)` / `CMP pclass,EBX` / `CALL 0x543790(quest, msg, npc_id, 1 or 0)` | queue first-talk gossip variant 1 on class match else 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python q39_act3_intro_npc_activate.py --exe /path/to/game.exe --mutation-check
```
