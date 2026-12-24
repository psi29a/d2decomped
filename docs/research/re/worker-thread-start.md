# Win32 Thread: Start worker thread (`FUN_006bc620`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`006bc620` (82 bytes; cited in docs/research/re/win32.tsv).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006bc620` | `worker_thread_start` | 82 bytes (0x006bc620..0x006bc671), stdcall (obj) (RET 4): returns 0 if obj==0 or [obj]!=0; clears [obj+0x124], creates event via CreateEventA(0,0,0,0) into [obj+0x114], starts thread via CreateThread(0,0,0x6bc560,obj,0,obj+4) into [obj], and returns thread handle. Verified by `tools/emu/worker_thread_start.py --mutation-check` | not ported |

## `FUN_006bc620` (`worker_thread_start`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006bc620..0x006bc636` | `test esi, esi; cmp [esi], 0 -> return 0` | guard null or already started |
| `0x006bc637..0x006bc654` | `[esi+0x124]=0; [esi+0x114]=CreateEventA(0,0,0,0)` | clear flag and create event |
| `0x006bc655..0x006bc671` | `[esi]=CreateThread(0,0,0x6bc560,esi,0,esi+4); ret 4` | launch worker thread |

## Verification

```sh
cd tools/emu
.venv/bin/python worker_thread_start.py --exe /path/to/game.exe --mutation-check
```
