# QUESTS: Act 1 Q4 Cain send quest-state packet (`FUN_00592880`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00592880` (56 bytes; cited in
`docs/research/re/quests-act1.md`, `docs/research/re/town-npcs.md`, and `components/game/world/setup.cpp`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00592880` | `quest_a1_cain_send_state_pkt` | 56 bytes (`0x00592880..0x005928b7`), `__thiscall(ECX=unit)`, bare `RET`. Builds the 6-byte S->C `0x5d` packet `{0x5d, 0x04, 0x01, 0x00, 0x00, 0x00}` on the stack, resolves the unit's client via `FUN_005531c0(unit, 0x6e1c48, 0x265)` (`a1q4.cpp`), and sends it with `FUN_0053d710(client, &pkt)`, returning its `EAX`. Verified by `tools/emu/quest_a1_cain_send_state_pkt.py --mutation-check` | not ported |

## `FUN_00592880` (`quest_a1_cain_send_state_pkt`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00592880..0x005928a9` | pack `{0x5d, 0x04, 0x01, 0, 0, 0}`; `FUN_005531c0(ECX, 0x6e1c48, 0x265)` | build S->C 0x5D packet and resolve client |
| `0x005928aa..0x005928b7` | `FUN_0053d710(eax, [ebp-8]); ret` | send quest-state packet |

## Verification

```sh
cd tools/emu
.venv/bin/python quest_a1_cain_send_state_pkt.py --exe /path/to/game.exe --mutation-check
```
