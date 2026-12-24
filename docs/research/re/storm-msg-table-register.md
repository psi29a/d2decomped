# STORM: Message-table registration list append (`FUN_0041c0f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041c0f0` (78 bytes; cited in
`docs/research/re/storm-file.md`, `docs/research/re/win32.tsv`, `tools/emu/source_storm.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041c0f0` | `storm_msg_table_register` | 78 bytes (`0x0041c0f0..0x0041c13d`), stdcall (`[ebp+8] = u16 id`, `ret 4`). Walks the singly-linked list rooted at `DAT_007790e8` (next link at `+8`) to its tail slot, allocates a 12-byte node via `HeapAlloc(GetProcessHeap(), 4, 0xc)`, stores `u16 id` at `+0`, initializes `+4` via `FUN_0041bef0()`, and zeroes `+8`. Verified by `tools/emu/storm_msg_table_register.py --mutation-check` | not ported |

## `FUN_0041c0f0` (`storm_msg_table_register`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041c0f0..0x0041c10b` | walk `esi = &0x7790e8` while `[esi] != 0` via `[esi]+8` | find tail pointer slot |
| `0x0041c10c..0x0041c11c` | `HeapAlloc(GetProcessHeap(), 4, 0xc)` | allocate 12-byte entry |
| `0x0041c11d..0x0041c13d` | link at `[esi]`; `*(u16*)node = id`; `[node+4] = FUN_0041bef0()`; `[node+8] = 0`; `ret 4` | populate and terminate entry |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_msg_table_register.py --exe /path/to/game.exe --mutation-check
```
