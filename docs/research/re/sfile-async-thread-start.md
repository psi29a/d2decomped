# Storm SFile async worker thread start (`FUN_0041a880`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041a880` (67 bytes; cited in `docs/research/re/storm-file.md`, `docs/research/re/sfile-open-wave-stream.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041a880` | `sfile_async_thread_start` | 67 bytes (`0x0041a880..0x0041a8c2`), no arguments, plain `RET`. If `DAT_00779034 == 0`, creates an auto-reset event (`CreateEventA(0,0,0,0)` -> `DAT_00779054`), spawns worker thread `FUN_0041a550` (`CreateThread(..., &DAT_00779040)` -> `DAT_00779034`), and raises its priority to `1` (`THREAD_PRIORITY_ABOVE_NORMAL`). Verified by `tools/emu/sfile_async_thread_start.py --mutation-check` | not ported |

## `FUN_0041a880` (`sfile_async_thread_start`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041a880..0x0041a888` | `cmp [0x779034], 0`; `jne 0x41a8c2` | return immediately if thread already started |
| `0x0041a889..0x0041a8ae` | `CreateEventA(0,0,0,0)` -> `[0x779054]`; `CreateThread(0,0,0x41a550,0,0,0x779040)` | create wake event and async reader thread |
| `0x0041a8b4..0x0041a8c2` | store handle in `[0x779034]`; `SetThreadPriority(h, 1)`; `ret` | save handle and set above-normal priority |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_async_thread_start.py --exe /path/to/game.exe --mutation-check
```
