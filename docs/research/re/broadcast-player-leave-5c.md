# GAME: Broadcast SCMD 0x5c to state-4 clients (`FUN_0052c500`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052c500` (67 bytes;
cited in `docs/research/re/frontier-ring.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052c500` | `broadcast_player_leave_5c` | 67 bytes (`0x0052c500..0x0052c542`), `__fastcall void(void *game, void *client)`, plain `RET`, three callees (`client_player_unit`, `FUN_00451f50`, `scmd_send_5c`). Looks up `unit = client_player_unit(client, 0)`; returns early if null. Walks the client list at `[game+0x88]` via next pointer `+0x4a8`; for each client with `[node+4] == 4`, fetches `id = FUN_00451f50(unit)` and sends `scmd_send_5c(node, id)`. Verified by `tools/emu/broadcast_player_leave_5c.py --mutation-check` | not ported |

## `FUN_0052c500` (`broadcast_player_leave_5c`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052c500..0x0052c511` | `unit = client_player_unit(client, 0)`; return if null | resolve leaving player unit |
| `0x0052c512..0x0052c53f` | walk `[game+0x88]` via `+0x4a8`: if `[node+4] == 4`, call `scmd_send_5c(node, FUN_00451f50(unit))` | broadcast 0x5c to state-4 clients |
| `0x0052c540..0x0052c542` | epilogue, `RET` | return |

## Verification

```sh
cd tools/emu
.venv/bin/python broadcast_player_leave_5c.py --exe /path/to/game.exe --mutation-check
```
