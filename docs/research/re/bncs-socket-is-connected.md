# Battle.net: Socket connection check (`FUN_0052a640`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052a640` (60 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a640` | `bncs_socket_is_connected` | 60 bytes (`0x0052a640..0x0052a67b`), no arguments, plain `RET`, calls `FUN_0052b7e0` and `KERNEL32!EnterCriticalSection`/`LeaveCriticalSection`. Returns `1` immediately if `FUN_0052b7e0()` is non-zero; returns `0` if `DAT_00882b34 == 0`; otherwise reads and returns `DAT_00882d04` under critical section `0x00882ce8`. Verified by `tools/emu/bncs_socket_is_connected.py --mutation-check` | not ported |

## `FUN_0052a640` (`bncs_socket_is_connected`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052a640..0x0052a64e` | `call 0x52b7e0; test eax, eax; je +6; mov eax, 1; ret` | fast-path active check returning normalized `1` |
| `0x0052a64f..0x0052a65a` | `cmp dword ptr [0x882b34], 0; jne +3; xor eax, eax; ret` | return `0` when socket state is uninitialized |
| `0x0052a65b..0x0052a67b` | `EnterCriticalSection(0x882ce8); esi=[0x882d04]; LeaveCriticalSection(0x882ce8); return esi` | synchronized read of connection state |

## Verification

```sh
cd tools/emu
.venv/bin/python bncs_socket_is_connected.py --exe /path/to/game.exe --mutation-check
```
