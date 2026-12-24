# SERVER: Server subsystem shutdown (`FUN_0052c030`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052c030` (48 bytes; cited in
`docs/research/re/collision.md` and `docs/research/re/frontier-ring.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052c030` | `server_subsystem_shutdown` | 48 bytes (`0x0052c030..0x0052c05f`), no-arg plain `RET`: calls `server_locks_delete` (`FUN_00537730`), `DeleteCriticalSection(0x882d18)` via IAT `0x006cc1fc`, and `FUN_00537120`; clears `DAT_00883d38` and `DAT_00883d44`, sets word `[0x731000] = 1`, and returns 1. Verified by `tools/emu/server_subsystem_shutdown.py --mutation-check` | not ported |

## `FUN_0052c030` (`server_subsystem_shutdown`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052c030..0x0052c044` | `call 0x537730; push 0x882d18; call [0x6cc1fc]; call 0x537120` | tear down locks, critical section, and server tables |
| `0x0052c045..0x0052c059` | `xor eax, eax; mov [0x883d38], eax; mov [0x883d44], eax; mov word [0x731000], 1` | reset server pointers and set word flag |
| `0x0052c05a..0x0052c05f` | `mov eax, 1; ret` | return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python server_subsystem_shutdown.py --exe /path/to/game.exe --mutation-check
```
