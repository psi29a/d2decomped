# GAME: Disconnect client if present and send (`FUN_0052c570`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052c570` (53 bytes; cited in
`docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052c570` | `server_client_disconnect_and_send` | 53 bytes (`0x0052c570..0x0052c5a4`), `__fastcall(ECX=game, EDX=client_id, arg1, arg2)`, `RET 8`. When `game` is non-null and `FUN_005381c0(game, client_id)` returns non-zero, calls `FUN_00539da0(game, client_id, 1)`. Unconditionally calls `FUN_0052b4f0(client_id, arg1, arg2)` and returns its `EAX`. Verified by `tools/emu/server_client_disconnect_and_send.py --mutation-check` | not ported (orphan) |

## `FUN_0052c570` (`server_client_disconnect_and_send`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052c570..0x0052c590` | if `ECX != 0` and `FUN_005381c0(ECX, EDX) != 0`: `FUN_00539da0(ECX, EDX, 1)` | drop client from game list when listed |
| `0x0052c591..0x0052c5a4` | `FUN_0052b4f0(EDX, arg1, arg2); ret 8` | forward send and return result |

## Verification

```sh
cd tools/emu
.venv/bin/python server_client_disconnect_and_send.py --exe /path/to/game.exe --mutation-check
```
