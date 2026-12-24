# BNET: disconnect active Battle.net client (`FUN_0043b9a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043b9a0` (71 bytes; cited in `docs/research/re/bnet-login-screen.md` and `docs/research/re/frontend-menu-table.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043b9a0` | `bnet_client_disconnect` | 71 bytes (0x0043b9a0..0x0043b9e6), void(), RET / tail-JMP. If [0x77abf0]!=0, sets [0x779da4]=1, clears bytes +0x361 and +0x381 on [0x7795d4], logs 'Disconnect from BNET\n' via OutputDebugStringA, calls FUN_00449ad0, and tail-jumps to [[0x77abf0]+0x10]. Verified by tools/emu/bnet_client_disconnect.py --mutation-check | not ported |

## `FUN_0043b9a0` (`bnet_client_disconnect`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043b9a0..0x0043b9a9` | `if ([0x77abf0] == 0) ret` | no-op if no Battle.net client is active |
| `0x0043b9aa..0x0043b9d6` | `[0x779da4]=1; clear +0x361/+0x381; OutputDebugStringA` | flag disconnect, clear buffers, log debug string |
| `0x0043b9d7..0x0043b9e6` | `FUN_00449ad0(); jmp [[0x77abf0]+0x10]` | run cleanup and tail-call client disconnect method |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_client_disconnect.py --exe /path/to/game.exe --mutation-check
```
