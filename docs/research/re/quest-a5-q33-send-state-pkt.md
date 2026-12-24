# QUESTS: Act 5 Q33 send quest-state packet (`FUN_00589070`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00589070` (56 bytes; cited in
`docs/research/re/quests-act5.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00589070` | `quest_a5_q33_send_state_pkt` | 56 bytes (`0x00589070..0x005890a7`), `__thiscall(ECX=unit)`, bare `RET`. Builds the 6-byte S->C `0x5d` packet `{0x5d, 0x21, 0x20, 0x00, 0x00, 0x00}` on the stack, resolves the unit's client via `FUN_005531c0(unit, 0x6e1a54, 0x11e)` (`a5q3.cpp`), and sends it with `FUN_0053d710(client, &pkt)`, returning its `EAX`. Verified by `tools/emu/quest_a5_q33_send_state_pkt.py --mutation-check` | not ported |

## `FUN_00589070` (`quest_a5_q33_send_state_pkt`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00589070..0x00589099` | pack `{0x5d, 0x21, 0x20, 0, 0, 0}`; `FUN_005531c0(ECX, 0x6e1a54, 0x11e)` | build S->C 0x5D packet and resolve client |
| `0x0058909a..0x005890a7` | `FUN_0053d710(eax, [ebp-8]); ret` | send quest-state packet |

## Verification

```sh
cd tools/emu
.venv/bin/python quest_a5_q33_send_state_pkt.py --exe /path/to/game.exe --mutation-check
```
