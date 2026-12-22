# D2Net: Locked packet queue free (`FUN_0052b8b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052b8b0` (62 bytes; cited in
`docs/research/re/net-join.md` and `docs/research/re/packet-split-enqueue.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052b8b0` | `net_queue_free` | 62 bytes (`0x0052b8b0..0x0052b8ed`), `__fastcall int(ECX=crit_sec, EDX=head_ptr)`, `RET`, one internal callee (`FUN_0040b3c0`) and two Win32 IAT calls (`EnterCriticalSection`, `LeaveCriticalSection`). Enters `crit_sec`, pops every node from `*head_ptr` (next pointer at `+0x20c`), frees each with `FUN_0040b3c0(node, ".\SRC\D2Net.cpp", 0x5d, 0)`, leaves `crit_sec`, and returns `1`. Verified by `tools/emu/net_queue_free.py --mutation-check` | not ported |

## `FUN_0052b8b0` (`net_queue_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052b8b0..0x0052b8bc` | `EnterCriticalSection(ECX)` | acquire queue lock |
| `0x0052b8bd..0x0052b8de` | `while (*head_ptr) { n=*head_ptr; *head_ptr=n->next_20c; FUN_0040b3c0(n, file, 0x5d, 0); }` | pop and free every queued packet node |
| `0x0052b8df..0x0052b8ed` | `LeaveCriticalSection(ECX); mov eax, 1; ret` | release lock and return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python net_queue_free.py --exe /path/to/game.exe --mutation-check
```
