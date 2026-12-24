# Act 4 Q2 Pandemonium init and quest-state packet (`FUN_005b4a30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005b4a30` (69 bytes; cited in `docs/research/re/quests-act4.md`, `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005b4a30` | `a4q2_init_pandemonium_send_state` | 69 bytes (`0x005b4a30..0x005b4a74`), custom register (`ECX` = game, `ESI` = player), plain `RET`. Calls `FUN_0053aec0(game, player, 0x67, 0)` to initialize Pandemonium Fortress, fetches the player's client via `FUN_005531c0(player, 0x6e2da4, 0x1b8)`, and sends the 6-byte packet `5d 17 01 00 00 00` via `FUN_0053d710`. Verified by `tools/emu/a4q2_init_pandemonium_send_state.py --mutation-check` | not ported |

## `FUN_005b4a30` (`a4q2_init_pandemonium_send_state`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005b4a30..0x005b4a40` | `push 0`; `push 0x67`; `mov edx, esi`; `call 0x53aec0` | initialize level `0x67` (Pandemonium Fortress) |
| `0x005b4a41..0x005b4a51` | `push 0x1b8`; `mov edx, 0x6e2da4`; `mov ecx, esi`; `call 0x5531c0` | resolve player client pointer |
| `0x005b4a52..0x005b4a74` | build `[0x5d, 0x17, 1, 0, 0, 0]` on stack; `call 0x53d710(client, &pkt)`; `ret` | send quest `0x17` state `1` packet |

## Verification

```sh
cd tools/emu
.venv/bin/python a4q2_init_pandemonium_send_state.py --exe /path/to/game.exe --mutation-check
```
