# Net: TCP socket send helper (`FUN_0052ae00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052ae00` (70 bytes; cited in `docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052ae00` | `tcp_socket_send` | 70 bytes (0x0052ae00..0x0052ae45), custom regcall uint32(EAX=len, ECX=buf), RET. Calls send([0x730ae0], buf, len, 0); if result != -1 returns it. On -1 queries WSAGetLastError -> FUN_0052b7e0; if 0, acquires CS 0x882ce8, clears [0x882d04]=0, releases CS, and returns 0. Verified by tools/emu/tcp_socket_send.py --mutation-check | not ported |

## `FUN_0052ae00` (`tcp_socket_send`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052ae00..0x0052ae14` | `send([0x730ae0], ecx, eax, 0); if (eax != -1) ret` | send over active TCP socket |
| `0x0052ae15..0x0052ae22` | `WSAGetLastError(); FUN_0052b7e0(); if (eax) return 0` | check whether socket error is retryable |
| `0x0052ae23..0x0052ae45` | `EnterCS(0x882ce8); [0x882d04]=0; LeaveCS(0x882ce8); return 0` | mark connection closed under critical section |

## Verification

```sh
cd tools/emu
.venv/bin/python tcp_socket_send.py --exe /path/to/game.exe --mutation-check
```
