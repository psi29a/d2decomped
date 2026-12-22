# QUESTS: Act 4 Tyrael gossip Q30_ActiveFilter — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005b69f0` (115 bytes, `QUESTS/QUESTS/?`; cited in
`quests-act4.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005b69f0` | `q30_tyrael_gossip_active_filter` | 115 bytes (`0x005b69f0..0x005b6a62`), fastcall (`ECX=quest`, `EDX=npc_id`, stack `player, a1, a2`, `RET 0xc`), two callees (`FUN_006221a0`, `FUN_0065c310`). Returns `0` unless `npc_id == 0x198`. Loads `qflags = [player_data(player) + 0x10 + 4 * u8 [game+0x6d]]` (`game = [quest+4]`). Returns `1` when Hellforge (slot `0x1b`) has bits `0`, `1`, and `0xd` clear; otherwise checks Terror's End (slot `0x1a`) bits `0xd` and `0` and returns `1` only when both are clear, else `0`. Verified by `tools/emu/q30_tyrael_gossip_active_filter.py --mutation-check` | not ported |

## `FUN_005b69f0` (`q30_tyrael_gossip_active_filter`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005b69f0..0x005b6a0f` | `CMP EDX,0x198` / `CALL 0x6221a0(player)` / `MOVZX ECX,[ESI+0x6d]` / `MOV ESI,[EAX+ECX*4+0x10]` | gate on NPC `0x198` (Tyrael) and load difficulty quest flags |
| `0x005b6a10..0x005b6a40` | `CALL 0x65c310(qflags, 0x1b, 0/1/0xd)` / `MOV AL,1` | active when Hellforge has none of bits 0, 1, 0xd set |
| `0x005b6a41..0x005b6a62` | `CALL 0x65c310(qflags, 0x1a, 0xd/0)` / `XOR AL,AL` | once Hellforge is done, active while Terror's End bits 0xd and 0 are clear |

## Verification

```sh
cd tools/emu
.venv/bin/python q30_tyrael_gossip_active_filter.py --exe /path/to/game.exe --mutation-check
```
